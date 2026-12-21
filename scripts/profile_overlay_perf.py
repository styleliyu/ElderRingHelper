"""Detailed startup & query stage profiler for v0.3.1 Plan B performance optimization.

Runs `3ds_v1c` and `3ds_ov1` (explicitly targeting R2 release-ov1) in isolated
subprocesses with full ONNX enabled, capturing:
1. Workspace input fingerprint.
2. Per-stage startup latency, RSS/peak memory, file SHA-256 call counts & bytes,
   and whether ServingReads / Fuzzy / Structured / Vector caches are active.
3. Per-query channel & method breakdown (vector filter/matmul/topk, ONNX encode,
   SQLite repository calls, ServingReads calls, lock/concurrency amplification)
   under both serial (w=1) and concurrent-2 (w=2) workloads.
4. Business response fingerprints for eldenring, convergence, and the-hollow-throne
   (verifying zero degradation and zero drift before/after optimization).
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import functools
import json
from pathlib import Path
import subprocess
import sys
import threading
from time import perf_counter
from typing import Any

from fastapi.testclient import TestClient

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from compare_search_responses import business  # noqa: E402
from elden_rag.evaluation.baseline.inputs import CONFIG, DATASETS, current, read, root, service, write  # noqa: E402
from elden_rag.evaluation.baseline.performance import QUERIES, distribution, memory  # noqa: E402
from elden_rag.evaluation.baseline.suite import fingerprint  # noqa: E402
from elden_rag.ingest.tht_audit import DATASET_ID  # noqa: E402
from verify_overlay_regression_suite import collect_workspace_fingerprint  # noqa: E402
from verify_tht_integration import make_three_dataset_registry  # noqa: E402


THT_QUERIES = ("风暴王剑", "化身护符", "Longsword", "梅琳娜", "贝勒的灾暴")


def _install_startup_probes() -> dict[str, Any]:
    """Attach lightweight read-only timing/count wrappers around startup I/O & hashing."""
    lock = threading.Lock()
    state: dict[str, Any] = {
        "file_hashes": [],
        "component_opens": [],
        "vector_opens": [],
    }

    def _wrap_hash(mod: Any, attr: str, label: str) -> None:
        orig = getattr(mod, attr)

        @functools.wraps(orig)
        def wrapped(path: Any, *args: Any, **kwargs: Any) -> Any:
            t0 = perf_counter()
            res = orig(path, *args, **kwargs)
            dt = (perf_counter() - t0) * 1000.0
            p = Path(path)
            sz = p.stat().st_size if p.is_file() else 0
            with lock:
                state["file_hashes"].append({
                    "fn": label,
                    "path": p.resolve().as_posix(),
                    "bytes": sz,
                    "ms": round(dt, 2),
                })
            return res

        setattr(mod, attr, wrapped)

    import elden_rag.storage.overlay as ov_mod
    import elden_rag.storage.repository as repo_mod
    import elden_rag.storage.vector_store as vs_mod
    import elden_rag.storage.serving_reads as sr_mod
    import elden_rag.retrieval.fuzzy as fz_mod
    import elden_rag.retrieval.structured as st_mod
    import elden_rag.application.catalog as cat_mod

    _wrap_hash(ov_mod, "sha256_file", "overlay.sha256_file")
    _wrap_hash(repo_mod, "_hash_file", "repository._hash_file")
    _wrap_hash(vs_mod, "_file_sha256", "vector_store._file_sha256")

    def _wrap_classmethod(cls: Any, attr: str, bucket: str, label: str) -> None:
        orig = getattr(cls, attr).__func__

        @classmethod
        def wrapped(c: Any, *args: Any, **kwargs: Any) -> Any:
            t0 = perf_counter()
            mem0 = memory()["rss"]
            res = orig(c, *args, **kwargs)
            dt = (perf_counter() - t0) * 1000.0
            mem1 = memory()["rss"]
            info: dict[str, Any] = {
                "label": label,
                "ms": round(dt, 2),
                "rss_delta_mib": round((mem1 - mem0) / 2**20, 2),
                "rss_after_mib": round(mem1 / 2**20, 1),
                "peak_after_mib": round(memory()["peak"] / 2**20, 1),
            }
            if args:
                info["arg0"] = str(args[0])
            if label == "ServingReads.open":
                info["loaded"] = res is not None
                if res is not None:
                    info["kind"] = res.kind
                    info["overlay"] = res.overlay
            with lock:
                state[bucket].append(info)
            return res

        setattr(cls, attr, wrapped)

    _wrap_classmethod(vs_mod.NumpyVectorStore, "open", "vector_opens", "NumpyVectorStore.open")
    _wrap_classmethod(vs_mod.OverlayNumpyVectorStore, "open", "vector_opens", "OverlayNumpyVectorStore.open")
    _wrap_classmethod(sr_mod.ServingReads, "open", "component_opens", "ServingReads.open")

    orig_attach = ov_mod.attach_overlay_runtime_db

    @functools.wraps(orig_attach)
    def wrapped_attach(*args: Any, **kwargs: Any) -> Any:
        t0 = perf_counter()
        res = orig_attach(*args, **kwargs)
        dt = (perf_counter() - t0) * 1000.0
        with lock:
            state["component_opens"].append({
                "label": f"attach_overlay_runtime_db(v{kwargs.get('schema_version')})",
                "build_id": kwargs.get("build_id"),
                "ms": round(dt, 2),
                "rss_after_mib": round(memory()["rss"] / 2**20, 1),
                "peak_after_mib": round(memory()["peak"] / 2**20, 1),
            })
        return res

    ov_mod.attach_overlay_runtime_db = wrapped_attach

    orig_fz_init = fz_mod.FuzzyRetriever.__init__

    @functools.wraps(orig_fz_init)
    def wrapped_fz_init(self: Any, *args: Any, **kwargs: Any) -> Any:
        t0 = perf_counter()
        orig_fz_init(self, *args, **kwargs)
        dt = (perf_counter() - t0) * 1000.0
        with lock:
            state["component_opens"].append({
                "label": "FuzzyRetriever.__init__",
                "build_id": getattr(self.repository, "build_id", None),
                "loaded_from_cache": getattr(self, "loaded_from_cache", None),
                "overlay_fuzzy": getattr(self, "_overlay_fuzzy", False),
                "ms": round(dt, 2),
                "rss_after_mib": round(memory()["rss"] / 2**20, 1),
            })

    fz_mod.FuzzyRetriever.__init__ = wrapped_fz_init

    orig_st_init = st_mod.StructuredRetriever.__init__

    @functools.wraps(orig_st_init)
    def wrapped_st_init(self: Any, *args: Any, **kwargs: Any) -> Any:
        t0 = perf_counter()
        orig_st_init(self, *args, **kwargs)
        dt = (perf_counter() - t0) * 1000.0
        with lock:
            state["component_opens"].append({
                "label": "StructuredRetriever.__init__",
                "build_id": getattr(self.repository, "build_id", None),
                "loaded_from_projection": getattr(self, "loaded_from_projection", None),
                "ms": round(dt, 2),
                "rss_after_mib": round(memory()["rss"] / 2**20, 1),
            })

    st_mod.StructuredRetriever.__init__ = wrapped_st_init

    orig_cat_init = cat_mod.CatalogService.__init__

    @functools.wraps(orig_cat_init)
    def wrapped_cat_init(self: Any, *args: Any, **kwargs: Any) -> Any:
        t0 = perf_counter()
        orig_cat_init(self, *args, **kwargs)
        dt = (perf_counter() - t0) * 1000.0
        with lock:
            state["component_opens"].append({
                "label": "CatalogService.__init__",
                "build_id": getattr(self.repository, "build_id", None),
                "ms": round(dt, 2),
                "rss_after_mib": round(memory()["rss"] / 2**20, 1),
            })

    cat_mod.CatalogService.__init__ = wrapped_cat_init
    return state


def _instrument_tht_service(tht_service: Any) -> dict[str, Any]:
    """Wrap key query methods on the THT SearchService instance to attribute latency."""
    lock = threading.Lock()
    stats: dict[str, Any] = {
        "enabled": False,
        "calls": defaultdict(int),
        "ms": defaultdict(float),
        "max_ms": defaultdict(float),
    }

    def _wrap_obj(obj: Any, attr: str, label: str) -> None:
        if obj is None or not hasattr(obj, attr):
            return
        orig = getattr(obj, attr)

        @functools.wraps(orig)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            if not stats["enabled"]:
                return orig(*args, **kwargs)
            t0 = perf_counter()
            try:
                return orig(*args, **kwargs)
            finally:
                dt = (perf_counter() - t0) * 1000.0
                with lock:
                    stats["calls"][label] += 1
                    stats["ms"][label] += dt
                    if dt > stats["max_ms"][label]:
                        stats["max_ms"][label] = dt

        setattr(obj, attr, wrapped)

    repo = tht_service.repository
    for m in (
        "get_entity",
        "get_entities_many",
        "find_alias_matches",
        "find_alias_mentions",
        "find_entities_by_name",
        "search_chunks_fts",
        "acquisitions_for_entities",
        "stats_for_entities",
        "chunks_for_entities",
        "chunks_by_ids",
        "aliases_for_entity",
        "skills_for_weapon",
    ):
        _wrap_obj(repo, m, f"repo.{m}")

    sr = getattr(repo, "_serving_reads", None)
    if sr is not None:
        for m in ("chunks", "chunk_rows", "evidence_selection", "fts_links"):
            _wrap_obj(sr, m, f"serving_reads.{m}")

    vr = getattr(tht_service, "vector_retriever", None)
    if vr is not None:
        _wrap_obj(vr, "_retrieve", "vector._retrieve")
        _wrap_obj(vr.adapter, "encode_with_fallback", "onnx.encode")
        _wrap_obj(vr.store, "search", "vector_store.search")
        if hasattr(vr.store, "_reused_filter"):
            _wrap_obj(vr.store._reused_filter, "select", "vec_filter.reused_select")
        if hasattr(vr.store, "_delta_filter"):
            _wrap_obj(vr.store._delta_filter, "select", "vec_filter.delta_select")
        if hasattr(vr.store, "_filter"):
            _wrap_obj(vr.store._filter, "select", "vec_filter.base_select")

    for ch_name, retriever in (getattr(tht_service, "retrievers", None) or {}).items():
        _wrap_obj(retriever, "retrieve", f"channel.{ch_name}")
    he = getattr(tht_service, "hybrid_engine", None)
    if he is not None:
        fz = getattr(he, "fuzzy_retriever", None)
        if fz is not None:
            _wrap_obj(fz, "find", "channel.fuzzy")
            _wrap_obj(fz, "retrieve", "channel.fuzzy_retrieve")
    hyd = getattr(tht_service, "evidence_hydrator", None)
    if hyd is not None:
        _wrap_obj(hyd, "hydrate", "evidence_hydrator.hydrate")

    return stats


def _snapshot_stats(stats: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in sorted(stats["calls"]):
        c = stats["calls"][k]
        total = stats["ms"][k]
        out[k] = {
            "calls": c,
            "total_ms": round(total, 2),
            "avg_ms": round(total / max(c, 1), 3),
            "max_ms": round(stats["max_ms"][k], 2),
        }
    return out


def _reset_stats(stats: dict[str, Any]) -> None:
    stats["calls"].clear()
    stats["ms"].clear()
    stats["max_ms"].clear()


def run_worker(out: Path, release_dir: Path, label: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    work_dir = out / f"work-{label}"
    work_dir.mkdir(parents=True, exist_ok=False)
    reg_path = make_three_dataset_registry(work_dir, release_dir, include_images=True)
    startup_probes = _install_startup_probes()

    from elden_rag.interfaces.api import create_app

    stages: list[dict[str, Any]] = []
    before = memory()
    t_total = perf_counter()

    t0 = perf_counter()
    main_svc = service("eldenring")
    stages.append({
        "stage": "service('eldenring')",
        "ms": round((perf_counter() - t0) * 1000.0, 2),
        "rss_mib": round(memory()["rss"] / 2**20, 1),
        "peak_mib": round(memory()["peak"] / 2**20, 1),
    })

    try:
        t1 = perf_counter()
        app = create_app(
            main_svc,
            output_root=root("eldenring", "rag"),
            detail_output_root=root("eldenring", "detail"),
            config_path=CONFIG,
            ui_enabled=False,
            ui_default_entry=False,
            datasets_config_path=reg_path,
        )
        stages.append({
            "stage": "create_app(3ds)",
            "ms": round((perf_counter() - t1) * 1000.0, 2),
            "rss_mib": round(memory()["rss"] / 2**20, 1),
            "peak_mib": round(memory()["peak"] / 2**20, 1),
        })

        with TestClient(app, base_url="https://testserver") as client:
            startup_ms = round((perf_counter() - t_total) * 1000.0, 2)
            loaded = memory()

            tht_app = app.state.dataset_apps[DATASET_ID]
            tht_svc = tht_app.state.search_service
            tht_det_svc = tht_app.state.detail_projection_service
            runtime_state = {
                "tht_rag_serving_reads_active": getattr(tht_svc.repository, "_serving_reads", None) is not None,
                "tht_rag_serving_reads_overlay": getattr(getattr(tht_svc.repository, "_serving_reads", None), "overlay", None),
                "tht_det_serving_reads_active": getattr(tht_det_svc.repository, "_serving_reads", None) is not None if tht_det_svc else None,
                "tht_vector_backend": getattr(getattr(tht_svc.vector_retriever, "store", None), "collection_name", None),
                "eldenring_rag_serving_reads_active": getattr(main_svc.repository, "_serving_reads", None) is not None,
                "convergence_rag_serving_reads_active": getattr(app.state.dataset_apps["convergence"].state.search_service.repository, "_serving_reads", None) is not None,
            }

            prefixes = {c["id"]: c["api_prefix"] + "/v1/" for c in client.get("/v1/datasets").json()["datasets"]}

            def do_search(job: tuple[str, str]) -> dict[str, Any]:
                name, query = job
                begin = perf_counter()
                resp = client.post(prefixes[name] + "search", json={"query": query})
                elapsed = (perf_counter() - begin) * 1000.0
                resp.raise_for_status()
                res = resp.json()
                assert not res.get("degraded_reason"), f"degraded: {name}/{query}: {res.get('degraded_reason')}"
                data = business(res)
                cache = (data["query_plan"]["diagnostics"].get("evidence_hydration") or {}).get("diagnostics") or {}
                for counter in ("cache_misses", "cache_hits", "rows_read", "evidence_batch_calls", "prefetched_evidence_count"):
                    cache.pop(counter, None)
                return {
                    "name": name,
                    "query": query,
                    "ms": round(elapsed, 2),
                    "channel_latency_ms": res.get("channel_latency_ms") or {},
                    "response": fingerprint(data),
                }

            # First queries & warmup (matching benchmark_tht_datasets.py)
            first = [do_search((n, "风暴王剑" if n == DATASET_ID else "名刀月隐")) for n in ("eldenring", "convergence", DATASET_ID)]
            first.append(do_search(("eldenring", "名刀月隐")))
            jobs = [(n, q) for q in [*QUERIES.values(), "Moonveil"] for n in DATASETS]
            jobs += [(DATASET_ID, q) for q in THT_QUERIES]
            warm = [do_search(j) for j in jobs]

            # Instrument THT service AFTER warmup so counts reflect steady-state serial & concurrent-2
            qstats = _instrument_tht_service(tht_svc)

            profile_batches: dict[str, Any] = {}
            for workers in (1, 2):
                _reset_stats(qstats)
                qstats["enabled"] = True
                with ThreadPoolExecutor(workers) as pool:
                    t_b = perf_counter()
                    rows = list(pool.map(do_search, jobs * 4))
                    dur = perf_counter() - t_b
                qstats["enabled"] = False
                tht_rows = [r for r in rows if r["name"] == DATASET_ID]
                by_query: dict[str, Any] = {}
                for q in THT_QUERIES:
                    q_ms = [r["ms"] for r in tht_rows if r["query"] == q]
                    ch_agg: dict[str, list[float]] = defaultdict(list)
                    for r in tht_rows:
                        if r["query"] == q:
                            for ck, cv in r["channel_latency_ms"].items():
                                ch_agg[ck].append(float(cv))
                    by_query[q] = {
                        "latency": distribution(q_ms),
                        "channel_avg_ms": {ck: round(sum(vs) / len(vs), 2) for ck, vs in sorted(ch_agg.items())},
                    }
                profile_batches[f"w{workers}"] = {
                    "qps": round(len(rows) / dur, 3),
                    "tht_latency": distribution([r["ms"] for r in tht_rows]),
                    "by_tht_query": by_query,
                    "method_breakdown_80_tht_queries": _snapshot_stats(qstats),
                    "memory": memory(),
                }

            # Summarize repeated file hashing during startup
            hash_by_file: dict[str, dict[str, Any]] = {}
            for h in startup_probes["file_hashes"]:
                fp = h["path"]
                rec = hash_by_file.setdefault(fp, {"count": 0, "bytes_each": h["bytes"], "total_bytes_hashed": 0, "total_ms": 0.0, "callers": []})
                rec["count"] += 1
                rec["total_bytes_hashed"] += h["bytes"]
                rec["total_ms"] = round(rec["total_ms"] + h["ms"], 2)
                rec["callers"].append(h["fn"])

            report = {
                "label": label,
                "release_dir": release_dir.as_posix(),
                "startup_ms": startup_ms,
                "before_mib": round(before["rss"] / 2**20, 1),
                "ready_mib": round(loaded["rss"] / 2**20, 1),
                "peak_mib": round(memory()["peak"] / 2**20, 1),
                "end_mib": round(memory()["rss"] / 2**20, 1),
                "runtime_state": runtime_state,
                "startup_stages": stages,
                "startup_vector_opens": startup_probes["vector_opens"],
                "startup_component_opens": startup_probes["component_opens"],
                "startup_file_hashes_summary": {
                    "total_hash_calls": len(startup_probes["file_hashes"]),
                    "total_bytes_hashed": sum(h["bytes"] for h in startup_probes["file_hashes"]),
                    "total_hash_ms": round(sum(h["ms"] for h in startup_probes["file_hashes"]), 2),
                    "by_file": dict(sorted(hash_by_file.items(), key=lambda x: -x[1]["total_ms"])),
                },
                "first_queries": first,
                "warm_fingerprints": [{"name": r["name"], "query": r["query"], "response": r["response"]} for r in warm],
                "batches": profile_batches,
            }
            write(out / f"profile-{label}.json", report)
    finally:
        main_svc.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--v1c", type=Path, default=Path("artifacts/rag/v031-tht/release-v1c"))
    parser.add_argument("--ov1", type=Path, default=Path("artifacts/rag/v031-overlay-r2/release-ov1"))
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--label", type=str)
    parser.add_argument("--release", type=Path)
    args = parser.parse_args()

    if args.worker:
        assert args.label and args.release
        run_worker(args.out, args.release, args.label)
        return 0

    args.out.mkdir(parents=True, exist_ok=True)
    ws_fp = collect_workspace_fingerprint()
    write(args.out / "workspace-fingerprint.json", ws_fp)

    for label, rel in (("v1c", args.v1c), ("ov1_r2", args.ov1)):
        print(f"[profile] running isolated worker: {label} ({rel})", flush=True)
        subprocess.run(
            [sys.executable, __file__, "--worker", "--out", str(args.out), "--label", label, "--release", str(rel)],
            check=True,
            timeout=300,
        )

    p_v1c = read(args.out / "profile-v1c.json")
    p_ov1 = read(args.out / "profile-ov1_r2.json")
    summary = {
        "workspace_fingerprint_sha256": ws_fp["workspace_fingerprint_sha256"],
        "v1c": {
            "startup_ms": p_v1c["startup_ms"],
            "ready_mib": p_v1c["ready_mib"],
            "peak_mib": p_v1c["peak_mib"],
            "total_hash_ms": p_v1c["startup_file_hashes_summary"]["total_hash_ms"],
            "total_bytes_hashed_mib": round(p_v1c["startup_file_hashes_summary"]["total_bytes_hashed"] / 2**20, 1),
            "runtime_state": p_v1c["runtime_state"],
            "w1_tht_p50_p95": (round(p_v1c["batches"]["w1"]["tht_latency"]["p50"], 2), round(p_v1c["batches"]["w1"]["tht_latency"]["p95"], 2)),
            "w2_tht_p50_p95": (round(p_v1c["batches"]["w2"]["tht_latency"]["p50"], 2), round(p_v1c["batches"]["w2"]["tht_latency"]["p95"], 2)),
        },
        "ov1_r2": {
            "startup_ms": p_ov1["startup_ms"],
            "ready_mib": p_ov1["ready_mib"],
            "peak_mib": p_ov1["peak_mib"],
            "total_hash_ms": p_ov1["startup_file_hashes_summary"]["total_hash_ms"],
            "total_bytes_hashed_mib": round(p_ov1["startup_file_hashes_summary"]["total_bytes_hashed"] / 2**20, 1),
            "runtime_state": p_ov1["runtime_state"],
            "w1_tht_p50_p95": (round(p_ov1["batches"]["w1"]["tht_latency"]["p50"], 2), round(p_ov1["batches"]["w1"]["tht_latency"]["p95"], 2)),
            "w2_tht_p50_p95": (round(p_ov1["batches"]["w2"]["tht_latency"]["p50"], 2), round(p_ov1["batches"]["w2"]["tht_latency"]["p95"], 2)),
        },
        "old_dataset_fingerprints_identical": (
            [r for r in p_v1c["warm_fingerprints"] if r["name"] in DATASETS]
            == [r for r in p_ov1["warm_fingerprints"] if r["name"] in DATASETS]
        ),
    }
    write(args.out / "profile-summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Stage-6 benchmark: 2-dataset baseline vs real 3-dataset (eldenring + convergence + the-hollow-throne).

Uses 4 alternating independent worker processes: (2,3), (3,2), (2,3), (3,2).
Does NOT modify or replace the existing scripts/benchmark_datasets.py sample benchmark.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from typing import Any

from fastapi.testclient import TestClient

from compare_search_responses import business
from elden_rag.evaluation.baseline.inputs import CONFIG, DATASETS, current, read, root, service, write
from elden_rag.evaluation.baseline.performance import QUERIES, distribution, memory, start_run
from elden_rag.evaluation.baseline.suite import fingerprint
from elden_rag.ingest.tht_audit import DATASET_ID
from elden_rag.interfaces.api import create_app
from verify_tht_integration import make_three_dataset_registry

from elden_rag.evaluation.baseline.http import registry as base_registry


def _make_two_dataset_registry(work_dir: Path) -> Path:
    entry = read(base_registry(work_dir))["datasets"][0]
    from verify_tht_integration import _pub

    entry.update(publication=_pub("convergence"))
    path = work_dir / "two-datasets-v2.json"
    write(path, {"schema_version": 2, "base": _pub("eldenring"), "datasets": [entry]})
    return path


def _check(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def run_worker(out: Path, tht_release: Path | None) -> None:
    out.mkdir(parents=True, exist_ok=False)
    reg_path = make_three_dataset_registry(out, tht_release, include_images=True) if tht_release else _make_two_dataset_registry(out)
    entries = read(reg_path)["datasets"]
    builds = {
        "eldenring": current("eldenring", "rag")["active_build_id"],
        **{e["id"]: e["rag_build_id"] for e in entries},
    }
    before = memory()
    t0 = perf_counter()
    with closing(service("eldenring")) as main_svc:
        app = create_app(
            main_svc,
            output_root=root("eldenring", "rag"),
            detail_output_root=root("eldenring", "detail"),
            config_path=CONFIG,
            ui_enabled=False,
            ui_default_entry=False,
            datasets_config_path=reg_path,
        )
        with TestClient(app, base_url="https://testserver") as client:
            startup_ms = (perf_counter() - t0) * 1000.0
            loaded = memory()
            choices = client.get("/v1/datasets").json()["datasets"]
            _check([c["id"] for c in choices] == list(builds), f"unexpected registry: {choices}")
            _check(all(all(c["capabilities"].values()) for c in choices), "missing capability")
            prefixes = {c["id"]: c["api_prefix"] + "/v1/" for c in choices}

            def do_search(job: tuple[str, str]) -> dict[str, Any]:
                name, query = job
                begin = perf_counter()
                resp = client.post(prefixes[name] + "search", json={"query": query})
                elapsed = (perf_counter() - begin) * 1000.0
                resp.raise_for_status()
                res = resp.json()
                _check(resp.headers["x-elden-dataset"] == name and res["build_id"] == builds[name], "wrong dataset")
                _check(not res.get("degraded_reason"), f"degraded retrieval on {name}/{query}")
                ids = [r["entity_id"] for g in res["groups"] for r in g["results"]]
                if name == DATASET_ID and query == "风暴王剑":
                    _check(ids[:1] == ["er:weapon:3120000"], f"tht top1 miss: {ids[:3]}")
                if name != DATASET_ID:
                    _check(not any("tombstone" in eid for eid in ids), "unexpected tombstone")
                data = business(res)
                cache = (data["query_plan"]["diagnostics"].get("evidence_hydration") or {}).get("diagnostics") or {}
                for counter in ("cache_misses", "cache_hits", "rows_read", "evidence_batch_calls", "prefetched_evidence_count"):
                    cache.pop(counter, None)
                return {"name": name, "query": query, "ms": elapsed, "response": fingerprint(data)}

            first = [do_search((n, "风暴王剑" if n == DATASET_ID else "名刀月隐")) for n in builds]
            first.append(do_search(("eldenring", "名刀月隐")))
            _check(first[0]["response"] == first[-1]["response"], "return to base changed results")

            if tht_release:
                tht_prefix = prefixes[DATASET_ID]
                cat = client.post(tht_prefix + "catalog", json={}).json()
                _check(cat["total"] == 4479, f"unexpected tht catalog total: {cat['total']}")
                det = client.get(tht_prefix + "entries/er:weapon:3120000/detail")
                det.raise_for_status()
                _check(det.json()["entry"]["entity_id"] == "er:weapon:3120000", "wrong tht detail")
            else:
                _check(client.get(f"/datasets/{DATASET_ID}/v1/health").status_code == 404, "tht still mounted")

            jobs = [(n, q) for q in [*QUERIES.values(), "Moonveil"] for n in DATASETS]
            if tht_release:
                jobs += [(DATASET_ID, q) for q in ("风暴王剑", "化身护符", "Longsword", "梅琳娜", "贝勒的灾暴")]
            warm = [do_search(job) for job in jobs]
            batches: dict[str, Any] = {}
            for workers in (1, 2):
                with ThreadPoolExecutor(workers) as pool:
                    started = perf_counter()
                    rows = list(pool.map(do_search, jobs * 4))
                    duration = perf_counter() - started
                _check([r["response"] for r in rows] == [r["response"] for r in warm] * 4, "unstable response")
                batches[str(workers)] = {"rows": rows, "qps": len(rows) / duration, "memory": memory()}

            write(
                out / "result.json",
                {
                    "startup": startup_ms,
                    "before": before,
                    "loaded": loaded,
                    "first": first,
                    "warm": warm,
                    "batches": batches,
                    "end": memory(),
                },
            )


def summarize(out: Path, rounds: int) -> dict[str, Any]:
    results: dict[str, Any] = {}
    reference = None
    for k in (2, 3):
        runs = [read(out / f"{k}-{i}/result.json") for i in range(rounds)]
        for result in runs:
            old = [r["response"] for r in result["warm"] if r["name"] in DATASETS]
            reference = reference or old
            _check(reference == old, "old dataset responses drifted across 2-vs-3 benchmark")
        ds_names = (*DATASETS, DATASET_ID) if k == 3 else DATASETS
        results[str(k)] = {
            "startup_ms": distribution([r["startup"] for r in runs]),
            "ready_mib": [round(r["loaded"]["rss"] / 2**20, 1) for r in runs],
            "peak_mib": [round(r["end"]["peak"] / 2**20, 1) for r in runs],
            "peak_max_mib": round(max(r["end"]["peak"] for r in runs) / 2**20, 1),
            "end_mib": [round(r["end"]["rss"] / 2**20, 1) for r in runs],
            "page_fault_delta": [r["end"]["page_faults"] - r["before"]["page_faults"] for r in runs],
            "first_ms": [[round(v["ms"], 1) for v in r["first"]] for r in runs],
            "latency_ms": {
                w: {
                    n: distribution([v["ms"] for r in runs for v in r["batches"][w]["rows"] if v["name"] == n])
                    for n in ds_names
                }
                for w in ("1", "2")
            },
        }

    delta_peak = round(results["3"]["peak_max_mib"] - results["2"]["peak_max_mib"], 1)
    return {
        "schema_version": 1,
        "rounds": rounds,
        "old_datasets_zero_drift": True,
        "results": results,
        "delta_peak_mib": delta_peak,
        "capacity_assessment": {
            "linux_container_hard_limit_mib": 1200,
            "linux_swap_mib": 848,
            "windows_3ds_peak_mib": results["3"]["peak_max_mib"],
            "windows_2ds_peak_mib": results["2"]["peak_max_mib"],
            "delta_3_minus_2_mib": delta_peak,
            "warning": (
                "Measured on Windows host (working set & page faults). "
                "Cannot be treated directly as Linux cgroup RSS/PSS capacity guarantee; "
                "must verify Linux container RSS under 1200 MiB hard limit prior to production rollout."
            ),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--release", type=Path)
    parser.add_argument("--worker", action="store_true")
    args = parser.parse_args()

    if args.worker:
        run_worker(args.out, args.release)
        return 0

    if not args.release:
        parser.error("--release required")
    start_run(args.out)
    for i, order in enumerate(((2, 3), (3, 2), (2, 3), (3, 2))):
        for k in order:
            cmd = [sys.executable, __file__, str(args.out / f"{k}-{i}"), "--worker"]
            if k == 3:
                cmd.extend(["--release", str(args.release)])
            subprocess.run(cmd, check=True)
    summary = summarize(args.out, 4)
    write(args.out / "summary.json", summary)
    import json

    print(json.dumps(summary["capacity_assessment"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

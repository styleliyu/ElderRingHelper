"""Measure only the current three-dataset release in isolated processes."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from elden_rag.evaluation.catalog_release import available_versions, catalog_total
import subprocess
import sys
from time import perf_counter
from typing import Any

from fastapi.testclient import TestClient

from compare_search_responses import business
from elden_rag.evaluation.baseline.inputs import CONFIG, DATASETS, current, read, root, service, write
from elden_rag.evaluation.baseline.performance import QUERIES, distribution, memory, verify_inputs
from elden_rag.evaluation.baseline.suite import fingerprint
from elden_rag.ingest.tht_audit import DATASET_ID
from elden_rag.interfaces.api import create_app
from verify_tht_integration import RELEASE, make_three_dataset_registry


def _check(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def run_worker(out: Path, tht_release: Path, *, catalog_version: str = "player-v3") -> None:
    out.mkdir(parents=True, exist_ok=False)
    reg_path = make_three_dataset_registry(out, tht_release, include_images=True)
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

            tht_prefix = prefixes[DATASET_ID]
            cat = client.post(tht_prefix + "catalog", json={}).json()
            _check(cat["total"] == catalog_total(catalog_version), f"unexpected tht catalog total: {cat['total']}")
            det = client.get(tht_prefix + "entries/er:weapon:3120000/detail")
            det.raise_for_status()
            _check(det.json()["entry"]["entity_id"] == "er:weapon:3120000", "wrong tht detail")

            jobs = [(n, q) for q in [*QUERIES.values(), "Moonveil"] for n in DATASETS]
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
    runs = [read(out / f"run-{i}/result.json") for i in range(rounds)]
    reference = [row["response"] for row in runs[0]["warm"]]
    for run in runs:
        _check([row["response"] for row in run["warm"]] == reference, "response drift across rounds")
    ds_names = (*DATASETS, DATASET_ID)
    first_slots = {}
    for idx, sname in enumerate((*ds_names, "eldenring_return")):
        first_slots[sname] = distribution([r["first"][idx]["ms"] for r in runs])

    stats = {
        "startup_ms": distribution([r["startup"] for r in runs]),
        "first_query_ms": first_slots,
        "first_query_raw_ms": [[round(v["ms"], 1) for v in r["first"]] for r in runs],
        "ready_mib": [round(r["loaded"]["rss"] / 2**20, 1) for r in runs],
        "ready_max_mib": round(max(r["loaded"]["rss"] for r in runs) / 2**20, 1),
        "peak_mib": [round(r["end"]["peak"] / 2**20, 1) for r in runs],
        "peak_max_mib": round(max(r["end"]["peak"] for r in runs) / 2**20, 1),
        "peak_median_mib": round(distribution([r["end"]["peak"] / 2**20 for r in runs])["p50"], 1),
        "end_mib": [round(r["end"]["rss"] / 2**20, 1) for r in runs],
        "page_fault_delta": [r["end"]["page_faults"] - r["before"]["page_faults"] for r in runs],
        "latency_ms": {
            w: {
                n: distribution([v["ms"] for r in runs for v in r["batches"][w]["rows"] if v["name"] == n])
                for n in ds_names
            }
            for w in ("1", "2")
        },
        "qps": {
            w: distribution([r["batches"][w]["qps"] for r in runs])
            for w in ("1", "2")
        },
    }
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--release", type=Path, default=RELEASE)
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--worker-timeout", type=int, default=300)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--catalog-version", choices=available_versions(), default="player-v3")
    args = parser.parse_args()
    if args.worker:
        run_worker(args.out, args.release, catalog_version=args.catalog_version)
        return 0
    if args.rounds < 1 or args.worker_timeout < 1:
        parser.error("rounds and worker timeout must be positive")
    verify_inputs()
    args.out.mkdir(parents=True, exist_ok=False)
    for i in range(args.rounds):
        subprocess.run(
            [sys.executable, __file__, str(args.out / f"run-{i}"), "--worker", "--release", str(args.release), "--catalog-version", args.catalog_version],
            check=True, timeout=args.worker_timeout,
        )
    result = summarize(args.out, args.rounds)
    result["platform"] = sys.platform
    result["build"] = read(args.release / "rag/current-manifest.json")["active_build_id"]
    write(args.out / "summary.json", result)
    print(args.out / "summary.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

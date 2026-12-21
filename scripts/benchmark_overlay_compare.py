"""Same-protocol 4-round alternating benchmark:
2-dataset (eldenring + convergence) vs 3-dataset legacy full (release-v1c) vs 3-dataset sparse overlay (release-ov1).

Reuses benchmark_tht_datasets.run_worker verbatim in isolated worker processes so cold startup,
first query, peak working set, serial (workers=1) and concurrent-2 (workers=2) P50/P95 are measured
under identical query workloads and thread settings. Preserves dirty workspace while recording exact
workspace input fingerprint.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from benchmark_tht_datasets import _check, run_worker  # noqa: E402
from elden_rag.evaluation.baseline.inputs import DATASETS, read, write  # noqa: E402
from elden_rag.evaluation.baseline.performance import distribution, verify_inputs  # noqa: E402
from elden_rag.ingest.tht_audit import DATASET_ID  # noqa: E402
from verify_overlay_regression_suite import collect_workspace_fingerprint  # noqa: E402


MODES = ("2ds", "3ds_v1c", "3ds_ov1")
ORDERS = (
    ("2ds", "3ds_v1c", "3ds_ov1"),
    ("3ds_ov1", "3ds_v1c", "2ds"),
    ("3ds_v1c", "2ds", "3ds_ov1"),
    ("3ds_ov1", "2ds", "3ds_v1c"),
)


def _summarize_mode(out: Path, mode: str, rounds: int) -> tuple[dict[str, Any], list[str]]:
    runs = [read(out / f"{mode}-{i}/result.json") for i in range(rounds)]
    ref_old: list[str] | None = None
    for r in runs:
        old = [row["response"] for row in r["warm"] if row["name"] in DATASETS]
        ref_old = ref_old or old
        _check(ref_old == old, f"old dataset drift within {mode}")
    assert ref_old is not None
    ds_names = DATASETS if mode == "2ds" else (*DATASETS, DATASET_ID)
    # First query latencies grouped by slot: [eldenring, convergence, (tht), return_to_eldenring]
    first_slots: dict[str, dict[str, Any]] = {}
    slot_names = ["eldenring", "convergence", "eldenring_return"] if mode == "2ds" else [
        "eldenring", "convergence", DATASET_ID, "eldenring_return"
    ]
    for idx, sname in enumerate(slot_names):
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
    return stats, ref_old


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("artifacts/rag/v031-overlay/reports/bench-compare"))
    parser.add_argument("--legacy-release", type=Path, default=Path("artifacts/rag/v031-tht/release-v1c"))
    parser.add_argument("--overlay-release", type=Path, default=Path("artifacts/rag/v031-overlay/release-ov1"))
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--worker-timeout", type=int, default=180, help="Hard timeout in seconds per worker subprocess")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--release", type=Path)
    args = parser.parse_args()

    if args.worker:
        run_worker(args.out, args.release)
        return 0

    verify_inputs()
    ws_fp = collect_workspace_fingerprint()
    args.out.mkdir(parents=True, exist_ok=False)
    write(args.out / "workspace-fingerprint.json", ws_fp)

    releases: dict[str, Path | None] = {
        "2ds": None,
        "3ds_v1c": args.legacy_release,
        "3ds_ov1": args.overlay_release,
    }
    for i in range(args.rounds):
        order = ORDERS[i % len(ORDERS)]
        for mode in order:
            worker_out = args.out / f"{mode}-{i}"
            cmd = [sys.executable, __file__, "--worker", "--out", str(worker_out)]
            if releases[mode] is not None:
                cmd.extend(["--release", str(releases[mode])])
            print(f"[bench] round {i+1}/{args.rounds} mode={mode}", flush=True)
            subprocess.run(cmd, check=True, timeout=args.worker_timeout)

    mode_stats: dict[str, Any] = {}
    ref_old_all: list[str] | None = None
    for mode in MODES:
        st, ref_old = _summarize_mode(args.out, mode, args.rounds)
        if ref_old_all is None:
            ref_old_all = ref_old
        else:
            _check(ref_old_all == ref_old, f"old dataset drift between modes ({mode})")
        mode_stats[mode] = st

    v1c = mode_stats["3ds_v1c"]
    ov1 = mode_stats["3ds_ov1"]
    b2 = mode_stats["2ds"]

    def _diff(a: float, b: float) -> dict[str, float]:
        delta = round(a - b, 2)
        pct = round(((a - b) / b) * 100.0, 2) if b else 0.0
        return {"overlay": round(a, 2), "legacy": round(b, 2), "delta": delta, "delta_pct": pct}

    comparison = {
        "startup_p50_ms": _diff(ov1["startup_ms"]["p50"], v1c["startup_ms"]["p50"]),
        "startup_p95_ms": _diff(ov1["startup_ms"]["p95"], v1c["startup_ms"]["p95"]),
        "first_tht_p50_ms": _diff(ov1["first_query_ms"][DATASET_ID]["p50"], v1c["first_query_ms"][DATASET_ID]["p50"]),
        "peak_max_mib": _diff(ov1["peak_max_mib"], v1c["peak_max_mib"]),
        "peak_median_mib": _diff(ov1["peak_median_mib"], v1c["peak_median_mib"]),
        "ready_max_mib": _diff(ov1["ready_max_mib"], v1c["ready_max_mib"]),
        "serial_tht_p50_ms": _diff(ov1["latency_ms"]["1"][DATASET_ID]["p50"], v1c["latency_ms"]["1"][DATASET_ID]["p50"]),
        "serial_tht_p95_ms": _diff(ov1["latency_ms"]["1"][DATASET_ID]["p95"], v1c["latency_ms"]["1"][DATASET_ID]["p95"]),
        "conc2_tht_p50_ms": _diff(ov1["latency_ms"]["2"][DATASET_ID]["p50"], v1c["latency_ms"]["2"][DATASET_ID]["p50"]),
        "conc2_tht_p95_ms": _diff(ov1["latency_ms"]["2"][DATASET_ID]["p95"], v1c["latency_ms"]["2"][DATASET_ID]["p95"]),
        "serial_qps": _diff(ov1["qps"]["1"]["p50"], v1c["qps"]["1"]["p50"]),
        "conc2_qps": _diff(ov1["qps"]["2"]["p50"], v1c["qps"]["2"]["p50"]),
        "delta_peak_3ds_ov1_minus_2ds_mib": round(ov1["peak_max_mib"] - b2["peak_max_mib"], 1),
        "delta_peak_3ds_v1c_minus_2ds_mib": round(v1c["peak_max_mib"] - b2["peak_max_mib"], 1),
    }

    summary = {
        "schema_version": 1,
        "rounds": args.rounds,
        "workspace_fingerprint_sha256": ws_fp["workspace_fingerprint_sha256"],
        "git_head": ws_fp["git_head"],
        "old_datasets_zero_drift": True,
        "modes": mode_stats,
        "overlay_vs_legacy": comparison,
        "capacity_disclaimer": (
            "Linux process RSS, high-water RSS and page faults. Check cgroup counters separately for container limits."
            if sys.platform == "linux" else
            "Measured on Windows host (Working Set & Page Faults). "
            "Windows metrics MUST NOT replace Linux container cgroup RSS/PSS admission under 1200 MiB hard limit / 848 MiB swap."
        ),
    }
    write(args.out / "summary.json", summary)
    print(json.dumps({"overlay_vs_legacy": comparison, "capacity_disclaimer": summary["capacity_disclaimer"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

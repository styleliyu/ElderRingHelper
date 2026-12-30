"""Verify paired sample benchmark runs and summarize memory without exporting queries."""
import hashlib
import json
from pathlib import Path
import sys
from statistics import median

from benchmark_datasets import check, summarize_runs
from elden_rag.evaluation.baseline.inputs import read, write


def signatures(result: dict) -> list:
    groups = [result["first"], result["warm"], *(result["batches"][w]["rows"] for w in ("1", "2"))]
    return [[(r["name"], r["query"], r["response"]) for r in rows] for rows in groups]


def _bindings(config: dict, size: int) -> list:
    entries = config["datasets"]
    check(config["schema_version"] == 2 and config["base"]["identity"]["dataset"] == "eldenring",
          "invalid base publication")
    check([e["id"] for e in entries] == ["convergence", "sample"][:size-1], "invalid registered datasets")
    check(all(e["publication"]["identity"]["dataset"] == e["id"] for e in entries),
          "wrong publication owner")
    return [config["base"], *[(e["publication"], e["rag_build_id"], e["detail_build_id"]) for e in entries]]


def compare(before: Path, after: Path) -> dict:
    directories = before, after
    check(not before.samefile(after) and len({before.name, after.name, "2", "3"}) == 4,
          "expected distinct benchmark inputs and report keys")
    runs = [read(d / "run.json") for d in directories]
    for key in ("inputs", "threads_env", "lock", "platform", "cpu", "python"):
        check(runs[0][key] == runs[1][key], f"changed benchmark environment: {key}")
    report = {}
    evidence = {}
    for d, metadata in zip(directories, runs, strict=True):
        evidence[d] = {k: [read(d / f"{k}-{i}/result.json") for i in range(4)] for k in (2, 3)}
        summary = summarize_runs(evidence[d])
        raw = (d / "summary.json").read_bytes()
        report[d.name] = dict(commit=metadata["commit"], summary=summary, summary_sha256=hashlib.sha256(raw).hexdigest())
        check({str(k): v for k, v in summary.items()} == json.loads(raw), "invalid summary")
    for size in (2, 3):
        compared = 0
        for i in range(4):
            folders = [d / f"{size}-{i}" for d in directories]
            registries = [read(f / "v2.json") for f in folders]
            check(_bindings(registries[0], size) == _bindings(registries[1], size), "changed dataset bindings")
            first, second = [signatures(evidence[d][size][i]) for d in directories]
            check(first == second, f"business drift in {size}-{i}")
            compared += sum(map(len, first))
        report[str(size)] = dict(compared=compared)
        for d in directories:
            results = evidence[d][size]
            report[str(size)][d.name] = dict(
                peak_mib=[round(r["end"]["peak"] / 2**20, 1) for r in results],
                end_mib=[round(r["end"]["rss"] / 2**20, 1) for r in results],
                first_ms=[round(median(v["ms"] for v in row), 1)
                          for row in zip(*(r["first"] for r in results), strict=True)])
    return report


if __name__ == "__main__":
    root = Path(sys.argv[1])
    result = compare(root / "bench", root / "bench-indexed")
    write(root / "performance.json", result)
    print(result["2"], result["3"])

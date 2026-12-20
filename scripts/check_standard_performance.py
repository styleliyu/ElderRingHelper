"""Verify paired sample benchmark runs and summarize memory without exporting queries."""
from pathlib import Path
import sys
from statistics import median

from benchmark_datasets import check, summarize
from elden_rag.evaluation.baseline.inputs import digest, read, write


def signatures(result: dict) -> list:
    groups = [result["first"], result["warm"], *(result["batches"][w]["rows"] for w in ("1", "2"))]
    return [[(r["name"], r["query"], r["response"]) for r in rows] for rows in groups]


def compare(before: Path, after: Path) -> dict:
    directories = before, after
    runs = [read(d / "run.json") for d in directories]
    for key in ("inputs", "threads_env", "lock", "platform", "cpu", "python"):
        check(runs[0][key] == runs[1][key], f"changed benchmark environment: {key}")
    report = {}
    for d in directories:
        summary = summarize(d, 4)
        report[d.name] = dict(commit=read(d / "run.json")["commit"], summary=summary,
                              summary_sha256=digest(d / "summary.json"))
        check({str(k): v for k, v in summary.items()} == read(d / "summary.json"), "invalid summary")
    for size in (2, 3):
        compared = 0
        for i in range(4):
            folders = [d / f"{size}-{i}" for d in directories]
            registries = [read(f / "v2.json") for f in folders]
            def bindings(config):
                return [config["base"], *[(e["publication"], e["rag_build_id"], e["detail_build_id"])
                                          for e in config["datasets"]]]
            check(bindings(registries[0]) == bindings(registries[1]), "changed dataset bindings")
            first, second = [signatures(read(f / "result.json")) for f in folders]
            check(first == second, f"business drift in {size}-{i}")
            compared += sum(map(len, first))
        report[str(size)] = dict(compared=compared)
        for d in directories:
            results = [read(d / f"{size}-{i}/result.json") for i in range(4)]
            report[str(size)][d.name] = dict(
                peak_mib=[round(r["end"]["peak"] / 2**20, 1) for r in results],
                end_mib=[round(r["end"]["rss"] / 2**20, 1) for r in results],
                first_ms=[round(median(v["ms"] for v in row), 1) for row in zip(*(r["first"] for r in results))])
    return report


if __name__ == "__main__":
    root = Path(sys.argv[1])
    result = compare(root / "bench", root / "bench-indexed")
    write(root / "performance.json", result)
    print(result["2"], result["3"])

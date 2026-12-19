"""Replay the exposed suite and supplemental probes, retaining business response hashes."""
from __future__ import annotations

import argparse
from contextlib import closing
from pathlib import Path
from time import perf_counter

from elden_rag.evaluation.baseline.inputs import DATASETS, read, service, write
from elden_rag.evaluation.baseline.performance import QUERIES, memory, start_run
from elden_rag.evaluation.baseline.probes import probes
from elden_rag.evaluation.baseline.quality import locked_cases
from elden_rag.evaluation.baseline.suite import fingerprint, load_entities
from elden_rag.retrieval import SearchRequest


def business(value):
    if isinstance(value, dict):
        return {k: business(v) for k, v in value.items() if k not in {
            "stage_timings_ms", "substage_timings_ms", "timing_integrity", "channel_latency_ms"}}
    if isinstance(value, list):
        return [business(v) for v in value]
    return value


def replay(out: Path, reference: Path | None) -> None:
    start_run(out)
    cases, meta = locked_cases({n: load_entities(n) for n in DATASETS})
    rows = {}
    for name in DATASETS:
        with closing(service(name)) as s:
            jobs = {case["id"]: SearchRequest(case["query"], entity_types=tuple(case["types"]),
                                             limit_per_group=20, **case["scope"])
                    for case in cases if case["dataset"] == name}
            for key, query in {**QUERIES, **probes(name, True)}.items():
                jobs[f"probe-{name}-{key}"] = SearchRequest(query, limit_per_group=20)
            for key, request in jobs.items():
                start = perf_counter()
                response = s.search(request)
                ms = (perf_counter() - start) * 1000
                data = business(response.model_dump(mode="json"))
                rows[key] = dict(dataset=name, ms=ms, response=fingerprint(data),
                                 fields={k: fingerprint(v) for k, v in data.items()},
                                 status=response.status, degraded=response.degraded_reason)
            write(out / f"{name}-memory.json", memory())
    write(out / "results.json", dict(suite=meta["fingerprint"], rows=rows))
    if reference:
        old = read(reference / "results.json")
        if old["suite"] != meta["fingerprint"] or old["rows"].keys() != rows.keys():
            raise ValueError("different replay suite")
        changes = {}
        for key, row in rows.items():
            prior = old["rows"][key]
            if row["response"] != prior["response"]:
                changes[key] = sorted(k for k in row["fields"].keys() | prior["fields"].keys()
                                      if row["fields"].get(k) != prior["fields"].get(k))
        write(out / "changes.json", changes)
        if changes:
            raise SystemExit(f"{len(changes)} differing responses")
    print(f"{len(rows)} responses")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    replay(args.output, args.reference)

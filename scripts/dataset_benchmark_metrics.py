"""Shared schedules and independent raw-report checks for the local ASGI benchmarks."""
from __future__ import annotations

import math
import re

from elden_rag.evaluation.baseline.inputs import DATASETS
from elden_rag.evaluation.baseline.performance import QUERIES, distribution

THT = "the-hollow-throne"
SAMPLE_QUERY = "雾港试验剑0000"
# TestClient only. The application still enforces public-only releases and public mode.
DIRECT = {"base_url": "http://127.0.0.1", "client": ("127.0.0.1", 3210), "follow_redirects": False}


def check(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def prefixes_for(choices: list[dict], builds: dict, extra: str | None) -> dict[str, str]:
    expected = [*DATASETS, *([extra] if extra else [])]
    check(list(builds) == [c["id"] for c in choices] == expected, "unexpected registry")
    prefixes = {}
    for choice in choices:
        name = choice["id"]
        prefix = "" if name == "eldenring" else f"/datasets/{name}"
        check(choice.get("available") is True and choice.get("api_prefix") == prefix, "invalid mount")
        caps = choice.get("capabilities")
        check(isinstance(caps, dict) and all(caps.values())
              and all(caps.get(k) is True for k in ("catalog", "detail", "hybrid")), "missing capability")
        prefixes[name] = prefix + "/v1/"
    return prefixes


def check_search(result: dict) -> None:
    plan = result.get("query_plan")
    diagnostics = plan.get("diagnostics") if isinstance(plan, dict) else None
    check(isinstance(diagnostics, dict) and bool(diagnostics), "local search diagnostics required")
    check(not result.get("degraded_reason"), "degraded retrieval")
    status, total = result.get("status"), result.get("total")
    check(type(total) is int and total >= 0, "invalid result count")
    check(status == "ambiguous" or status == ("ok" if total else "no_results"), "invalid result status")


def schedule(extra: str | None) -> tuple[list[tuple[str, str]], list[tuple[str, str]], int]:
    check(extra in (None, "sample", THT), "unknown benchmark")
    first = [(n, "名刀月隐") for n in DATASETS]
    queries = [*QUERIES.values(), "Moonveil"]
    if extra != THT:
        queries.append(SAMPLE_QUERY)
    warm = [(n, q) for q in queries for n in DATASETS]
    if extra:
        terms = (("风暴王剑", "化身护符", "Longsword", "梅琳娜", "贝勒的灾暴") if extra == THT
                 else (SAMPLE_QUERY, "Mistport Blade 0000", "名刀月隐", "试验台"))
        first.append((extra, terms[0]))
        warm.extend((extra, q) for q in terms)
    first.append(first[0])
    return first, warm, 4 if extra == THT else 5


def _time(value: object, field: str, *, positive: bool = False) -> None:
    check(type(value) in (int, float) and math.isfinite(value) and (value > 0 if positive else value >= 0),
          f"invalid {field}")


def _responses(rows: list[dict], jobs: list[tuple[str, str]]) -> list[str]:
    check(isinstance(rows, list) and len(rows) == len(jobs), "wrong search count")
    result = []
    for row, job in zip(rows, jobs, strict=True):
        check((row["name"], row["query"]) == job, "wrong search schedule")
        _time(row["ms"], "latency")
        digest = row["response"]
        check(isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest) is not None, "invalid fingerprint")
        result.append(digest)
    return result


def _memory(samples: list[dict]) -> None:
    last_peak = last_faults = 0
    for sample in samples:
        peak, rss, faults = (sample[k] for k in ("peak", "rss", "page_faults"))
        check(all(type(x) is int for x in (peak, rss, faults)) and peak >= last_peak
              and 0 < rss <= peak and faults >= last_faults, "invalid process memory counters")
        last_peak, last_faults = peak, faults


def validate_run(run: dict, extra: str | None) -> int:
    """Reconstruct every request, including both concurrent batches and the return to base."""
    first, warm, repeats = schedule(extra)
    try:
        _time(run["startup"], "startup", positive=True)
        _time(run["shutdown_ms"], "shutdown")
        first_hashes = _responses(run["first"], first)
        reference = _responses(run["warm"], warm)
        # A first read can perform chunk prefetches that a warm read avoids.
        # Retain the exact return-to-base check and compare like phases across runs.
        check(first_hashes[0] == first_hashes[-1], "return to base changed results")
        batches = run["batches"]
        check(set(batches) == {"1", "2"}, "expected both worker counts")
        samples = [run["before"], run["loaded"]]
        for workers in ("1", "2"):
            batch = batches[workers]
            rows = batch["rows"]
            check(_responses(rows, warm * repeats) == reference * repeats, "unstable batch response")
            _time(batch["elapsed_s"], "elapsed", positive=True)
            _time(batch["qps"], "qps", positive=True)
            check(math.isclose(batch["qps"], len(rows) / batch["elapsed_s"]), "invalid throughput")
            check(sum(row["ms"] for row in rows) <= int(workers) * batch["elapsed_s"] * 1000 + 1e-6,
                  "request durations exceed worker time")
            samples.append(batch["memory"])
        _memory([*samples, run["end"], run["closed"]])
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError("incomplete benchmark evidence") from exc
    return len(first) + len(warm) * (1 + 2 * repeats)


def measurements(runs: list[dict], extra: str | None) -> dict:
    check(bool(runs), "no benchmark rounds")
    for run in runs:
        count = validate_run(run, extra)
        for phase in ("first", "warm"):
            check([r["response"] for r in run[phase]] == [r["response"] for r in runs[0][phase]],
                  f"{phase} response drift across rounds")
    return dict(
        searches_per_round=count,
        shutdown_ms=distribution([r["shutdown_ms"] for r in runs]),
        closed_mib=[round(r["closed"]["rss"] / 2**20, 1) for r in runs],
        elapsed_s={w: distribution([r["batches"][w]["elapsed_s"] for r in runs]) for w in ("1", "2")},
        qps={w: distribution([r["batches"][w]["qps"] for r in runs]) for w in ("1", "2")},
    )

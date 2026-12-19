from __future__ import annotations

from collections import defaultdict
from statistics import mean

from .performance import distribution


def score(case: dict, ids: list[str], status: str) -> dict:
    required = set(case["required"])
    targets = required | set(case["acceptable"])
    first = next((i for i, eid in enumerate(ids[:20], 1) if eid in targets), None)
    failed = status == "error"
    result = dict(first=first, forbidden=sorted(set(ids) & set(case["forbidden"])),
                  failed=failed, status_match=status == {"empty": "no_results", "results": "ok",
                                                         "ambiguous": "ambiguous"}[case["expected"]])
    if required:
        for k in (5, 20):
            result[f"recall{k}"] = len(required.intersection(ids[:k])) / len(required)
        result.update(hit1=int(first == 1), rr20=1 / first if first else 0)
    else:
        result.update(rejected=int(not failed and not ids and status == "no_results"),
                      false_return=int(bool(ids)))
    if case["expected"] == "ambiguous":
        result["complete_choices"] = int(required.issubset(ids[:20]))
    return result


def summarize(rows: list[dict]) -> dict:
    summary = dict(n=len(rows), failed=sum(r["failed"] for r in rows),
                   forbidden=sum(bool(r["forbidden"]) for r in rows),
                   degraded=sum(bool(r.get("degraded")) for r in rows),
                   status_mismatch=sum(not r["status_match"] for r in rows),
                   positive=sum("hit1" in r for r in rows), negative=sum("rejected" in r for r in rows),
                   ambiguous=sum("complete_choices" in r for r in rows),
                   latency_ms=distribution([r["ms"] for r in rows if not r["failed"]]))
    for key in ("hit1", "rr20", "recall5", "recall20", "rejected", "false_return", "complete_choices",
                "with_evidence", "with_source", "located_chunk"):
        values = [row[key] for row in rows if key in row]
        if values:
            summary[key] = mean(values)
            summary[key + "_n"] = len(values)
    return summary


def groups(rows: list[dict]) -> dict:
    grouped = defaultdict(list)
    for row in rows:
        prefix = f"{row['mode']}/{row['split']}"
        for key in (prefix, f"{prefix}/{row['dataset']}", f"{prefix}/{row['dataset']}/{row['language']}",
                    f"{prefix}/{row['dataset']}/kind/{row['kind']}", f"{prefix}/source/{row['source']}"):
            grouped[key].append(row)
    return {key: summarize(group) for key, group in grouped.items()}

"""Measure guide evidence filtering on a read-only local guide, outside the running API.

Run once per source tree with the same --database path and interpreter. Compare
the result and passage digests before comparing times. No guide text is output.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from statistics import median
import time
from types import SimpleNamespace
import unicodedata

from elden_rag.application import search_projection as projection
from elden_rag.retrieval import guide_evidence, guide_text


def read_guide(path: Path) -> tuple[dict, dict, dict]:
    if not path.is_file():
        raise ValueError("expected a local P1 guide database")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.row_factory = sqlite3.Row
        count, other = db.execute(
            "SELECT COUNT(*), SUM(subcategory IS NOT 'mod_guide') FROM entities"
        ).fetchone()
        if not 0 < count <= 5000 or other:
            raise ValueError("expected one small guide")
        entities = {
            row["entity_id"]: dict(row)
            for row in db.execute("SELECT entity_id,name_zh,name_en,description FROM entities ORDER BY entity_id")
        }
        candidates = {key: SimpleNamespace(entity_id=key, evidence_ids=[], diagnostics={}) for key in entities}
        evidence = {}
        for row in db.execute("SELECT evidence_id,entity_ids_json,title,text,content_type FROM chunks ORDER BY chunk_id"):
            record = dict(row, entity_ids=json.loads(row["entity_ids_json"]), evidence_type="chunk")
            evidence[row["evidence_id"]] = record
            for eid in record["entity_ids"]:
                candidates[eid].evidence_ids.append(row["evidence_id"])
    return entities, candidates, evidence


def probe(entities: dict, candidates: dict, evidence: dict) -> list[list[str]]:
    """Exercise no-hit, positive and qualified clues on the same candidate union."""
    results = []
    for query in ("Meteoric Ore Blade", "weapon skill damage strength", "weapon costs 12 FP",
                  "如何释放战技", "攻击和精力消耗", "不用盾怎么格挡"):
        clues = guide_text.english_clues(query)
        diagnostics = {
            "guide_description": True, "guide_english_clues": clues,
            "description_match_terms": clues or tuple(query[i:i + 2] for i in range(len(query) - 1)),
        }
        plan = SimpleNamespace(original_query=query, diagnostics=diagnostics, entity_anchor_ids=(),
                               identity_anchor_ids=())
        options = {}
        if prepare := getattr(projection, "prepare_guide_query", None):
            options["guide_query"] = prepare(plan)
        results.append([
            eid for eid, row in entities.items()
            if projection.description_has_subject_support(plan, candidates[eid], evidence, entity=row, **options)
        ])
    return results


def measure(path: Path, runs: int) -> dict:
    entities, candidates, evidence = read_guide(path)
    samples = {"cold_cpu_ms": [], "warm_cpu_ms": [], "cold_wall_ms": [], "warm_wall_ms": []}
    signature = None
    for _ in range(runs):
        for cache in (projection._normalized_passage, guide_text._passage_forms,
                      guide_text._passage_concepts, guide_evidence._passage_facts):
            cache.cache_clear()
        for state in ("cold", "warm"):
            start = time.perf_counter()
            cpu = time.thread_time()
            results = probe(entities, candidates, evidence)
            samples[state + "_cpu_ms"].append(round((time.thread_time() - cpu) * 1000, 2))
            samples[state + "_wall_ms"].append(round((time.perf_counter() - start) * 1000, 2))
            digest = sha256(json.dumps(results).encode()).hexdigest()
            if signature is not None and signature != digest:
                raise ValueError("inconsistent results across runs")
            signature = digest
    passages = [projection.description_text(unicodedata.normalize("NFKC", row["text"]).casefold())
                for row in evidence.values()]
    return {
        "workload": "guide-subject-support-v1", "runs": runs, "articles": len(entities),
        "passages": len(evidence), "hits": list(map(len, results)), "result_sha256": signature,
        "normalized_sha256": sha256(json.dumps(passages).encode()).hexdigest(),
        "median": {key: round(median(values), 2) for key, values in samples.items()},
        "samples": samples,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.runs <= 25:
        parser.error("Expected --runs 1 to 25")
    print(json.dumps(measure(args.database, args.runs)))


if __name__ == "__main__":
    main()

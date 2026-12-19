from __future__ import annotations

import json
import time
from contextlib import closing
from pathlib import Path

from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.base import content_scope_allows

from . import scoring
from .inputs import DATASETS, database, inventory, lf_digest, read, service, write
from .performance import start_run
from .suite import assemble, load_entities


def locked_cases(entities: dict) -> tuple[list[dict], dict]:
    cases, meta = assemble(entities)
    locked = read(Path("evals/v0.2.8/suite.json"))
    scorer = Path(scoring.__file__)
    if any(locked[k] != value for k, value in meta.items()) or lf_digest(scorer) != locked["scorer_lf"]:
        raise ValueError("suite or scoring drift")
    return cases, locked


def evaluate(s, case: dict, mode: str, entities: dict, chunks: set[str]) -> dict:
    req = SearchRequest(case["query"], entity_types=tuple(case["types"]), **case["scope"],
                        limit=20, limit_per_group=20, automatic_conditions=mode != "no_auto")
    row = dict(case, mode=mode)
    start = time.perf_counter()
    try:
        if mode in ("bm25", "vector"):
            channel = s.retrievers["bm25"] if mode == "bm25" else s.vector_retriever
            candidates = channel.retrieve(req)
            elapsed = time.perf_counter() - start
            ids = list(dict.fromkeys(c.entity_id for c in candidates))[:20]
            status = "ok" if ids else "no_results"
            if any(c.build_id != s.repository.build_id for c in candidates):
                raise ValueError("foreign channel build")
        else:
            response = s.search(req)
            elapsed = time.perf_counter() - start
            if response.build_id != s.repository.build_id:
                raise ValueError("foreign response build")
            results = {r.entity_id: r for group in response.groups for r in group.results}
            if response.ordered_result_ids is not None and set(response.ordered_result_ids) != set(results):
                raise ValueError("incomplete display order")
            ids = list(response.ordered_result_ids or results)[:20]
            status = response.status
            diag = response.query_plan["diagnostics"]
            row.update(profile=response.retrieval_profile, degraded=response.degraded_reason,
                       stages=diag.get("stage_timings_ms"), sub=diag.get("substage_timings_ms"),
                       conditions=response.query_conditions, weak=[r.entity_id for r in response.weak_results],
                       configurations={eid: results[eid].matching_configurations for eid in ids
                                       if results[eid].matching_configurations})
            hit = next((eid for eid in ids if eid in case["required"] + case["acceptable"]), None)
            if hit:
                evidence = results[hit].evidence
                row.update(with_evidence=int(bool(evidence)), with_source=int(any(e.source_refs for e in evidence)),
                           located_chunk=int(any(e.chunk_id in chunks for e in evidence)),
                           evidence_refs=[(e.evidence_id, e.chunk_id, e.evidence_type) for e in evidence])
        if set(ids) - entities.keys():
            raise ValueError("unknown returned entity")
        row["scope_errors"] = [eid for eid in ids if (req.entity_types and entities[eid][2] not in req.entity_types)
                               or not content_scope_allows(entities[eid][5], req.content_scope)]
    except Exception as error:
        elapsed = time.perf_counter() - start
        ids, status = [], "error"
        row["error"] = repr(error)
    return dict(row, ids=ids, status=status, ms=1000 * elapsed, **scoring.score(case, ids, status))


def quality(out: Path) -> None:
    start_run(out)
    entities = {n: load_entities(n) for n in DATASETS}
    cases, meta = locked_cases(entities)
    write(out / "suite.json", meta)
    write(out / "cases.json", cases)
    rows = []
    with (out / "rows.jsonl").open("x", encoding="utf8") as stream:
        for name in DATASETS:
            with closing(database(name)) as db:
                write(out / f"{name}.json", inventory(db, name))
                chunks = {r[0] for r in db.execute("SELECT chunk_id FROM chunks")}
            for hybrid, modes in ((True, ("serving", "no_auto", "vector", "bm25")), (False, ("p1",))):
                with closing(service(name, hybrid)) as instance:
                    for mode in modes:
                        for case in cases:
                            if case["dataset"] != name or (case["split"] == "independent" and mode != "serving"):
                                continue
                            row = evaluate(instance, case, mode, entities[name], chunks)
                            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                            rows.append(row)
                        stream.flush()
                        print(name, mode, len(rows), flush=True)
    write(out / "summary.json", scoring.groups(rows))
    if any(r["failed"] or r.get("scope_errors") for r in rows):
        raise SystemExit("inspect failed requests or scope violations")

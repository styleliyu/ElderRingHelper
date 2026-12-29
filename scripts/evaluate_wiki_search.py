"""Replay public development questions on the registered Wiki base game, without models."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from statistics import fmean
from time import perf_counter
from typing import Any

from elden_rag.application import SearchResponse, SearchService
from elden_rag.application.article_intents import confirmed_relation, verified_quest_step
from elden_rag.application.catalog import CatalogService
from elden_rag.domain.search import ResultView
from elden_rag.evaluation import atlas_release, p21_benchmark
from elden_rag.evaluation.acceptance import request_from_record
from elden_rag.evaluation.catalog_release import expectations
from elden_rag.evaluation.metrics import evaluate_query
from elden_rag.evaluation.search_sources import SEARCH_CODE_PATHS
from elden_rag.evaluation.vector_benchmark import _load_dev
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.evidence_hydrator import evidence_contract_type
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/rag/wiki-dev-8288"
REGISTRY = ROOT / "artifacts/rag/v080-codex/run-8768/registry.json"
SUITES = ("p1", "p2_1", "p2_5")
Json = dict[str, Any]


def load_questions(suite: str) -> tuple[Json, tuple[Json, ...]]:
    if suite not in SUITES:
        raise ValueError("unregistered_dev_suite")
    directory = ROOT / "evals" / suite
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    spec = manifest.get("files", manifest)["dev"]
    path = directory / "dev.jsonl"
    if spec["path"] != path.relative_to(ROOT).as_posix() or path.resolve() != path:
        raise ValueError("unexpected_dev_path")
    records = _load_dev(path, expected_sha256=spec["sha256"])
    if len(records) != spec["records"] or len({r["query_id"] for r in records}) != len(records):
        raise ValueError("incomplete_dev_suite")
    return spec, records


def game_root(registry: Path) -> Path:
    # Resolve the same base game as the ten-library inventory without opening Mod data.
    raw = atlas_release.read_object(atlas_release.regular(registry.absolute()))
    atlas_release.check_game_identity("eldenring", raw["base"])
    roots = [Path(row["rag_root"]) for row in raw["datasets"] if row["id"] == "convergence"]
    if raw["schema_version"] != 2 or len(roots) != 1 or not roots[0].is_absolute():
        raise ValueError("invalid_registry")
    base = roots[0].parents[1] / "eldenring"
    expected = expectations("player-v5")["eldenring"]
    for layer in ("rag", "detail"):
        if raw["base"][layer + "_sha256"] != expected[layer][1]:
            raise ValueError("wrong_base_digest")
        atlas_release.check_game_layer(base / layer, expected[layer], None)
    return base


def fingerprint() -> str:
    files = (
        *SEARCH_CODE_PATHS, "scripts/evaluate_wiki_search.py", "config/rag/lexical.toml",
        "src/elden_rag/application/catalog.py", "src/elden_rag/application/catalog_builder.py",
        "src/elden_rag/application/catalog_binding.py", "src/elden_rag/storage/repository.py",
        "src/elden_rag/evaluation/acceptance.py", "src/elden_rag/evaluation/p21_benchmark.py",
        "src/elden_rag/evaluation/metrics.py", "src/elden_rag/evaluation/vector_benchmark.py",
    )
    digest = hashlib.sha256()
    for name in sorted(set(files)):
        digest.update(name.encode() + b"\0" + hashlib.sha256((ROOT / name).read_bytes()).digest())
    return digest.hexdigest()


def display_rows(response: SearchResponse) -> list[ResultView]:
    rows = {row.entity_id: row for group in response.groups for row in group.results}
    order = response.ordered_result_ids or []
    if len(rows) != sum(len(g.results) for g in response.groups) or len(order) != len(rows) or set(order) != rows.keys():
        raise ValueError("inconsistent_display_order")
    return [rows[key] for key in order]


def trace(response: SearchResponse) -> Json:
    return {
        "total": response.total, "has_next_page": bool(response.next_cursor),
        "weak_ids": [item.entity_id for item in response.weak_results],
        "display": [
            {"id": item.entity_id, "article_id": item.article_entity_id or item.entity_id, "channels": item.hit_channels,
             "has_source_refs": bool(item.source_refs), "has_evidence": bool(item.evidence)}
            for item in display_rows(response)
        ],
    }


def category(record: Json) -> str:
    if record["expected_status"] != "results":
        return record["expected_status"]
    if record["primary_stratum"] == "exact_name_alias" and record.get("challenge_type") == "semantic_entity_description":
        return "description"
    if record["primary_stratum"] == "base_dlc_identity_pve_boundary":
        return "boundary"
    return record["intent"]


def counts(rows: list[Json]) -> Json:
    retrieval = [r for r in rows if r["metrics_at_20"]["recall_at_k"] is not None]
    contracts = [r for r in rows if r["contract"]["applicable"]]
    displayed = [item for r in rows for item in r["display"]]
    return {
        "questions": len(rows), "retrieval": len(retrieval),
        "all_required_at_5": sum(r["metrics_at_5"]["recall_at_k"] == 1 for r in retrieval),
        "all_required_at_20": sum(r["metrics_at_20"]["recall_at_k"] == 1 for r in retrieval),
        "correct_status": sum(r["expected_status"] == r["actual_status"] for r in rows),
        "contract_passed": sum(r["contract"]["passed"] for r in contracts), "contracts": len(contracts),
        "boundary_violations": sum(sum(r["boundaries"].values()) for r in rows),
        "questions_with_forbidden_ids": sum(bool(r["forbidden_entity_ids"]) for r in rows),
        "forbidden_hits": sum(r["metrics_at_20"]["forbidden_hits"] for r in rows),
        "expanded_entities": sum(len(r["expanded_order"]) for r in rows),
        "expanded_with_evidence": sum(
            bool(r["evidence_ids"].get(key)) for r in rows for key in r["expanded_order"]
        ),
        "displayed": len(displayed),
        "displayed_with_source_refs": sum(item["has_source_refs"] for item in displayed),
        "displayed_without_evidence_or_sources": sum(
            not (item["has_evidence"] or item["has_source_refs"]) for item in displayed
        ),
    }


def issues(row: Json) -> list[str]:
    failed = [key for key, value in row["boundaries"].items() if value]
    if row["expected_status"] != row["actual_status"]:
        failed.append("status")
    if row["metrics_at_20"]["recall_at_k"] not in (None, 1):
        failed.append("missing_required_at_20")
    if row["metrics_at_20"]["forbidden_hits"]:
        failed.append("forbidden_at_20")
    if row["contract"]["applicable"] and not row["contract"]["passed"]:
        failed.append("evidence_contract")
    if any(not (item["has_evidence"] or item["has_source_refs"]) for item in row["display"]):
        failed.append("missing_display_source")
    return failed


def evidence_diagnostics(repository: ReadOnlyRepository, row: Json) -> Json:
    facts = {eid: repository.get_evidence(eid) or {} for ids in row["evidence_ids"].values() for eid in ids}
    recorded = {fact.get("relationship_id") for fact in facts.values() if fact.get("evidence_type") == "relation"}
    required = row["evidence_requirements"].get("required_relationship_ids", [])
    return {
        "missing_relationships": sorted(set(required) - recorded),
        "unconfirmed_relationships": sorted(
            eid for eid, fact in facts.items() if fact.get("evidence_type") == "relation"
            and fact.get("certainty") != "confirmed"
        ),
        "observed_types_for_failed_entities": {
            key: sorted({evidence_contract_type(facts[eid]) or "untyped" for eid in row["evidence_ids"].get(key, [])})
            for key in row["contract"]["failed_entity_ids"]
        },
    }


def display_ranking(row: Json, catalog: CatalogService | None) -> Json:
    # Match the first card per article in web/src/search/page.ts. A different
    # member of the same article cannot satisfy an exact entity requirement.
    order: list[str] = []
    unlisted: list[str] = []
    seen: set[str] = set()
    for hit in row["display"]:
        entity = hit["id"]
        article = hit["article_id"]
        if catalog is not None:
            if not catalog.article_for_member(entity):
                unlisted.append(entity)
                continue
            article = catalog.article_links.get(entity) or article
        if article not in seen:
            order.append(entity)
            seen.add(article)
    required = set(row["required_entity_ids"])
    relevant = required.union(row["acceptable_entity_ids"])
    at_5, at_20 = (
        evaluate_query(query_id=row["query_id"], ranked_entity_ids=order, required_entity_ids=required,
                       acceptable_entity_ids=row["acceptable_entity_ids"], k=k)
        for k in (5, 20)
    )
    return {
        "ranked_entity_ids": order, "unlisted_ids": unlisted,
        "first_relevant_rank": next((i for i, eid in enumerate(order, 1) if eid in relevant), None),
        "reciprocal_rank": at_20.reciprocal_rank,
        "recall_at_5": at_5.recall_at_k, "recall_at_20": at_20.recall_at_k,
        "missing_required_at_20": sorted(required.difference(order[:20])),
        "folded_required": sorted(required.intersection(row["expanded_order"]).difference(order, unlisted)),
        "forbidden_at_20": sorted(set(row["forbidden_entity_ids"]).intersection(order[:20])),
    }


def display_metrics(rows: list[Json]) -> Json:
    ranks = [row["display_ranking"] for row in rows]
    positives = [rank for rank in ranks if rank["reciprocal_rank"] is not None]
    required = [rank for rank in positives if rank["recall_at_20"] is not None]
    top = sum(rank["first_relevant_rank"] == 1 for rank in positives)
    return {
        "retrieval_queries": len(positives), "recall_queries": len(required),
        "top_1_hits": top, "top_1_rate": top / len(positives) if positives else None,
        "mrr": fmean(rank["reciprocal_rank"] for rank in positives) if positives else None,
        "recall_at_5": fmean(rank["recall_at_5"] for rank in required) if required else None,
        "recall_at_20": fmean(rank["recall_at_20"] for rank in required) if required else None,
        "queries_with_folded_required": sum(bool(rank["folded_required"]) for rank in ranks),
        "unlisted_hits": sum(len(rank["unlisted_ids"]) for rank in ranks),
        "forbidden_hits": sum(len(rank["forbidden_at_20"]) for rank in ranks),
    }


def replay(
    service: SearchService, records: tuple[Json, ...], *, catalog: CatalogService | None = None,
    allow_original_topics: bool = False,
) -> Json:
    inputs, traces = {}, {}
    for record in records:
        key = record["query_id"]
        request = replace(request_from_record(record), allow_original_topics=allow_original_topics)
        started = perf_counter()
        response = service.search(request)
        elapsed = (perf_counter() - started) * 1000
        if response.build_id != service.build_id or response.retrieval_profile != "p1":
            raise ValueError("unexpected_search_runtime")
        # Historical scoring unfolds members by score. Also keep the actual
        # article order, which may differ after Wiki grouping and quest ranking.
        inputs[key] = p21_benchmark._response_row(response, elapsed_ms=elapsed)
        traces[key] = trace(response)
    graded = p21_benchmark._evaluate_rows(records, inputs, repository=service.repository)
    groups: dict[str, list[Json]] = defaultdict(list)
    rows = graded["per_query"]
    for record, row in zip(records, rows, strict=True):
        key = row["query_id"]
        row.update(
            traces[key], query=record["query"], category=category(record),
            sample_class=record.get("sample_class"), data_scope=record.get("data_scope"),
            entity_type_filters=record.get("entity_type_filters", []),
            evidence_requirements=record["evidence_requirements"],
            expanded_order=inputs[key]["ranked_entity_ids"],
            missing_required_at_20=sorted(set(row["required_entity_ids"]) - set(row["ranked_entity_ids"])),
            forbidden_at_20=sorted(set(row["forbidden_entity_ids"]) & set(row["ranked_entity_ids"])),
            absent_in_build=[eid for eid in row["required_entity_ids"] if not service.repository.get_entity(eid)],
        )
        row["display_ranking"] = display_ranking(row, catalog)
        row["issues"] = issues(row)
        if row["issues"]:
            row["evidence_diagnostics"] = evidence_diagnostics(service.repository, row)
        groups[row["category"]].append(row)
    return {
        "metrics": graded["metrics"], "counts": counts(rows),
        "categories": {group: counts(items) for group, items in groups.items()},
        "display_metrics": display_metrics(rows),
        "display_categories": {group: display_metrics(items) for group, items in groups.items()},
        "flagged_queries": [r["query_id"] for r in rows if r["issues"]], "rows": rows,
    }


# These examples are exposed product checks. Keep them out of the historical scores.
PROBES = {
    "name": ("黑刀",),
    "acquisition": ("黑刀在哪里",),
    "followers": ("菈妮的追随者", "Ranni's followers"),
    "quest_step": ("米莉森支线第6步", "Millicent quest step 6"),
    "heavy_12": ("厚重 大剑 +12", "Heavy Greatswords +12"),
    "weight_without_bleed": ("重量小于5并且不带出血的武器",),
    "contradiction": ("武器，有出血积累但不要带出血", "Weapons with bleed but no bleed buildup"),
    "unconfirmed_relation": ("玛莲妮亚的手足",),
    "missing_step": ("米莉森支线第99步",),
}
FOLLOWERS = {"er:npc:121600": "rel:blaidd:serves:ranni", "er:npc:122401": "rel:iji:serves:ranni"}


def supported_configuration(kind: str, row: ResultView, config: Json) -> bool:
    if row.entity_type != "weapon" or config.get("entity_id") != row.entity_id:
        return False
    values = config.get("values") or {}
    if kind == "heavy_12":
        if (config.get("affinity"), config.get("upgrade_level"), config.get("context")) != ("heavy", 12, "shared"):
            return False
    else:
        weight = values.get("weight")
        if weight is None or weight >= 5 or (values.get("status_buildup") or {}).get("bleed") != 0:
            return False
    for evidence in row.evidence:
        if evidence.entity_id != row.entity_id or evidence.evidence_type != "stat" or not evidence.source_refs:
            continue
        fact = evidence.structured_fact or {}
        if (fact.get("configuration_id") == evidence.evidence_id
                and all(fact.get(k) == config.get(k) for k in ("affinity", "upgrade_level", "context"))
                and all(fact.get(k) == values.get(k) for k in ("weight", "status_buildup"))):
            return True
    return False


def probe(service: SearchService, kind: str, query: str, *, allow_original_topics: bool = False) -> Json:
    request = SearchRequest(query, limit=20, limit_per_group=20, allow_original_topics=allow_original_topics)
    response = service.search(request)
    rows = display_rows(response)
    ids = [r.entity_id for r in rows]
    out = dict(trace(response), kind=kind, query=query, status=response.status)
    if kind in {"name", "acquisition"}:
        ok = ids[:1] == ["er:weapon:1010000"] and "exact" in rows[0].hit_channels
        if kind == "acquisition" and ok:
            out["acquisition_ids"] = [
                e.evidence_id for e in rows[0].evidence
                if e.evidence_type == "acquisition" and e.entity_id == ids[0] and e.source_refs
            ]
            ok = bool(out["acquisition_ids"])
    elif kind == "followers":
        out["relations"] = {}
        ok = response.total == 2 and set(ids) == FOLLOWERS.keys()
        for row in rows:
            edges = [e for e in row.evidence if e.evidence_type == "relation"]
            out["relations"][row.entity_id] = [e.evidence_id for e in edges]
            if len(edges) != 1 or not edges[0].source_refs:
                ok = False
                continue
            fact = edges[0].structured_fact or {}
            ok = (ok and confirmed_relation(fact)
                  and edges[0].evidence_id == fact["relationship_id"] == FOLLOWERS.get(row.entity_id)
                  and fact["source_entity_id"] == row.entity_id and fact["target_entity_id"] == "er:npc:110600"
                  and fact.get("relationship_type") == "serves" and fact.get("directionality") == "directed")
    elif kind == "quest_step":
        actor = "er:npc:134800"
        out["step"] = response.query_plan["diagnostics"].get("quest_step_match")
        step = verified_quest_step(service.quest_projection_repository, actor, 6, request.content_scope)
        ok = (response.total == 1 and ids == [actor] and step is not None
              and out["step"] == {"entity_id": actor, "stage_id": step.stage_id}
              and "quest_stage.title" in rows[0].matched_fields
              and step.sources <= {(s.get("source_id"), s.get("revision")) for s in rows[0].source_refs})
    elif kind in {"heavy_12", "weight_without_bleed"}:
        pairs = [(r, c) for r in rows for c in r.matching_configurations]
        out["checked_configurations"] = len(pairs)
        out["unsupported"] = [
            [r.entity_id, c.get("affinity"), c.get("upgrade_level")] for r, c in pairs
            if not supported_configuration(kind, r, c)
        ]
        ok = bool(pairs) and all(r.matching_configurations for r in rows) and not out["unsupported"]
        if kind == "heavy_12":
            ok = ok and len(rows) == response.total == 10 and "er:weapon:3000000" in ids
    elif kind in {"contradiction", "unconfirmed_relation", "missing_step"}:
        expected = "ambiguous" if kind == "contradiction" else "no_results"
        ok = response.status == expected and not (ids or response.total or response.weak_total or response.next_cursor)
        return dict(out, passed=ok)
    else:
        raise ValueError("unknown_product_check")
    return dict(out, passed=response.status == "ok" and ok)


def evaluate(registry: Path) -> Json:
    code = fingerprint()
    base = game_root(registry)
    inputs = {suite: load_questions(suite) for suite in SUITES}
    with ReadOnlyRepository.open_current(base / "rag") as rag, (
        DetailReadOnlyRepository.open_current(base / "detail")
    ) as detail, closing(CatalogService(detail)) as catalog:
        binding = detail.manifest["rag_baseline"]
        if binding["build_id"] != rag.build_id or binding["database_sha256"] != rag.manifest["database_sha256"]:
            raise ValueError("inconsistent_detail_binding")
        membership = sorted((member, catalog.article_for_member(member), catalog.article_links.get(member))
                            for members in catalog.member_ids.values() for member in members)
        display_catalog = {
            "build_id": catalog.build_id, "prepared": catalog.prepared, "articles": len(catalog.article_names),
            "membership_sha256": hashlib.sha256(json.dumps(membership).encode()).hexdigest(),
        }
        layers = {
            name: {"build_id": repo.build_id, "database_sha256": repo.manifest["database_sha256"]}
            for name, repo in (("rag", rag), ("detail", detail))
        }
        with SearchService(
            rag, quest_enabled=True, quest_search_enabled=True, quest_projection_repository=detail
        ) as service:
            suites = {name: dict(replay(service, records, catalog=catalog, allow_original_topics=True), source=spec)
                      for name, (spec, records) in inputs.items()}
            probes = [probe(service, kind, query, allow_original_topics=True)
                      for kind, queries in PROBES.items() for query in queries]
    if code != fingerprint():
        raise ValueError("search_code_changed_during_replay")
    return {
        "schema": "wiki-search-dev-v1", "completed_utc": datetime.now(timezone.utc).isoformat(),
        "dataset": "eldenring", "layers": layers, "display_catalog": display_catalog, "search_and_scorer_sha256": code,
        "profile": "local-full", "retrieval_profile": "p1", "quest_search": True, "models": False,
        "independent_evaluation": "incomplete", "suites": suites, "product_checks": probes,
    }


def write_report(registry: Path, run: str) -> int:
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", run) or OUTPUT.resolve() != OUTPUT:
        raise ValueError("invalid_report_name")
    target = OUTPUT / f"search-{run}.json"
    if target.exists() or target.is_symlink():
        raise FileExistsError("report_exists")
    report = evaluate(registry)
    data = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(data + "\n")
    flagged = {name: len(s["flagged_queries"]) for name, s in report["suites"].items()}
    failed = sum(not row["passed"] for row in report["product_checks"])
    print(json.dumps({"report": target.name, "flagged_queries": flagged, "failed_product_checks": failed}))
    return int(any(flagged.values()) or bool(failed))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    parser.add_argument("--run", default=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"))
    args = parser.parse_args(argv)
    try:
        return write_report(args.registry, args.run)
    except (KeyError, ValueError, TypeError, RuntimeError, OSError, sqlite3.Error) as exc:
        print(json.dumps({"error": "wiki_search_check_incomplete", "reason": type(exc).__name__}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

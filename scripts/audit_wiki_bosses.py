"""Recompute Q01 from an approved local vanilla pair, without starting a service.

    uv run --offline --no-sync python -m scripts.audit_wiki_bosses --release VANILLA_DIR

Use --run NAME to create an ignored private review file or --check-run NAME to
compare the entire file with a new computation. No result changes classification.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from elden_rag.application import SearchService
from elden_rag.application.boss_encounters import attach_encounters
from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.domain.detail_mechanics import DETAIL_GAME_VERSION, ENEMY_PROJECTION_VERSION
from elden_rag.domain.entry_detail import EntryDetailRequest
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.provider_audit import digest, pinned_manifest
from scripts.wiki_boss_audit import load_inputs, review_bars


ROOT = Path(__file__).resolve().parents[1]


def variants_for(repo: DetailReadOnlyRepository, actors: dict) -> dict:
    variants = {}
    for eid, kind, raw in repo._ro_conn().execute("""
        SELECT entity_id,detail_kind,computed_json FROM detail_records WHERE build_id=? AND context='pve'
          AND game_version=? AND visibility='local_only' AND detail_kind IN ('boss','creature')
        ORDER BY entity_id,detail_record_id
    """, (repo.build_id, DETAIL_GAME_VERSION)):
        block = json.loads(raw)["enemy"]
        if block["schema_version"] != ENEMY_PROJECTION_VERSION or actors[eid]["entity_type"] != kind:
            raise ValueError("unexpected enemy record")
        for stat in block["rows"]:
            key = eid, stat["variant_id"]
            if key in variants or stat["value_scope"] != "npc_base":
                raise ValueError("ambiguous or non-base variant")
            refs = {(r["source_id"], r["table"], r["record_id"], r["revision"]) for r in stat["source_refs"]
                    if r["game_version"] == DETAIL_GAME_VERSION and r.get("visibility", "local_only") == "local_only"}
            variants[key] = stat, refs
    return variants


def enumerate_response(repo: DetailReadOnlyRepository, catalog: CatalogService,
                       articles: dict, variants: dict, checked: list) -> list:
    expected = {(line["member_id"], line["variant"]) for line in checked
                if line["status"] in ("healthbar", "phase_record")}
    service = EntryDetailService(SearchService(repo))
    emitted, results = set(), []
    for article in sorted({articles[eid] for eid, _ in variants}):
        detail = service.get_detail(EntryDetailRequest(entity_id=article, include=("enemy",)))
        section, = (s for s in detail.sections if s.kind == "enemy")
        if not section.data or any(row.encounter is not None or "encounter" in row.model_dump()
                                   for row in section.data.stats):
            raise ValueError("unexpected unscoped response")
        decorated = attach_encounters(detail, catalog)
        current, = (s for s in decorated.sections if s.kind == "enemy")
        for index, row in enumerate(current.data.stats):
            proof = row.encounter
            if proof:
                key = proof.member_id, row.variant_id
                if key not in expected or key in emitted or articles[proof.member_id] != article:
                    raise ValueError("unexpected or duplicated member annotation")
                source, _ = variants[key]
                if (source["phase"] != row.phase or source["damage_negation"] != row.damage_negation
                        or source["hp"] != row.hp or source["stance"] != row.stance or source["resistances"] != {
                            k: v.model_dump() for k, v in row.resistances.items()
                        }):
                    raise ValueError("displayed stats differ from the exact member")
                emitted.add(key)
            results.append({"article_id": article, "position": index, "variant": row.variant_id,
                            "member_id": proof.member_id if proof else None,
                            "type": proof.member_type if proof else None,
                            "basis": proof.basis if proof else "base_only"})
    if expected != emitted or len(results) != len(variants):
        raise ValueError("incomplete response coverage")
    return results


def coverage(entries: list, variants: dict) -> dict:
    keys = {(r["member_id"], r["variant"]) for r in entries}
    rows = [variants[k][0] for k in keys]
    resistances = [cell for row in rows for cell in row["resistances"].values()]
    reductions = [value for row in rows for value in row["damage_negation"].values()]
    return {
        "articles": len({r["article_id"] for r in entries}), "members": len({k[0] for k in keys}),
        "rows": len(rows), "with_phase": sum(bool(r["phase"]) for r in rows),
        "phase_record": sum(r["basis"] == "phase_record" for r in entries),
        "shared_health": sum(bool(r.get("hp_shared")) for r in rows),
        "stance_unknown": sum(r["stance"] is None for r in rows),
        "cycle_known": sum(r["cycle"] is not None for r in rows),
        "multiplayer_known": sum(r["multiplayer"] is not None for r in rows),
        "negation": Counter("unknown" if x is None else "zero" if x == 0 else "positive" if x > 0 else "negative"
                            for x in reductions),
        "resistances": Counter(r["state"] for r in resistances),
        "threshold_999": sum(r["state"] == "known" and r["threshold"] == 999 for r in resistances),
    }


def audit(release: Path) -> dict:
    if release.drive.startswith("\\\\"):
        raise ValueError("local release required")
    pins = json.loads((ROOT / "config/rag/catalog-release.json").read_bytes())["player-v5"]["eldenring"]
    with (DetailReadOnlyRepository.open_current(release / "detail") as repo,
          ReadOnlyRepository.open_current(release / "rag") as rag):
        manifest = pinned_manifest(repo, rag, pins)
        inputs = load_inputs(ROOT, manifest)
        actors = {r["entity_id"]: dict(r) for r in repo._ro_conn().execute("""
            SELECT entity_id,entity_type,form_id FROM entities WHERE build_id=?
              AND entity_type IN ('character','boss','creature') ORDER BY entity_id
        """, (repo.build_id,))}
        variants = variants_for(repo, actors)
        with closing(CatalogService(repo)) as catalog:
            articles = {member: catalog.article_for_member(member) for member in actors}
            checked, gaps = review_bars(inputs, actors, articles, variants)
            results = enumerate_response(repo, catalog, articles, variants, checked)
    labeled = [r for r in results if r["member_id"]]
    boss = [r for r in labeled if r["type"] == "boss"]
    creature = [r for r in labeled if r["type"] == "creature"]
    duplicates = Counter((r["article_id"], r["variant"]) for r in results)
    summary = {
        "dataset": "eldenring", "version": DETAIL_GAME_VERSION, "npc_rows": len(inputs.npc),
        "instances": len(inputs.instances), "bars": len(checked), "caller_rows": sum(r["caller"] for r in checked),
        "bar_status": Counter(f"{r['type'] or 'absent'}.{r['status']}" for r in checked),
        "all_articles": len({r["article_id"] for r in results}), "all_rows": len(results),
        "base_only_rows": len(results) - len(labeled), "bound_articles": len({r["article_id"] for r in labeled}),
        "missing_members": Counter(gaps.values()), "duplicate_variant_groups": sum(n > 1 for n in duplicates.values()),
        "boss": coverage(boss, variants), "creature_with_healthbar": coverage(creature, variants),
        "boss_article_types": Counter(actors[eid]["entity_type"] for eid in {r["article_id"] for r in boss}),
        "npc_instance_counts": {kind: len({r["instance"] for r in checked
                                          if r["status"] == "healthbar" and r["type"] == kind})
                                for kind in ("boss", "creature")},
    }
    return {
        "schema": "wiki-boss-review-v1", "status": "review_only", "release": pins, "inputs": inputs.identity,
        "summary": summary, "bars": checked, "response": results,
        "missing_members": [{"member_id": member, "article_id": articles.get(member), "reason": reason}
                            for member, reason in sorted(gaps.items())],
        "projection_sha256": digest([{"member_id": key[0], "stat": value[0]} for key, value in variants.items()]),
    }


def report(run: str, value: dict, *, check: bool) -> None:
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", run) or Path(run).is_reserved():
        raise ValueError("invalid run")
    path = ROOT / "artifacts/rag/wiki-bosses" / f"{run}.json"
    if path.resolve() != path or path.is_symlink():
        raise ValueError("unsafe output")
    require_ignored(path, ROOT)
    content = (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    if check:
        if not path.is_file() or path.read_bytes() != content:
            raise ValueError("review file differs")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(content)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--release", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run")
    mode.add_argument("--check-run")
    args = parser.parse_args(argv)
    try:
        result = audit(args.release)
        if args.run is not None or args.check_run is not None:
            report(args.run if args.run is not None else args.check_run, result, check=args.check_run is not None)
    except (ValueError, OSError, TypeError, KeyError, RuntimeError, sqlite3.Error) as exc:
        print(json.dumps({"error": "boss_review_incomplete", "reason": type(exc).__name__}))
        return 1
    print(json.dumps(result["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

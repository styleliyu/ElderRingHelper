from __future__ import annotations

from collections import Counter
from pathlib import Path

from elden_rag.domain.p0 import Entity
from elden_rag.ingest.structured_data import StructuredDataImporter, buddy_group_id


REPO_ROOT = Path(__file__).resolve().parents[3]


def _entities() -> tuple[Entity, ...]:
    return tuple(
        Entity.model_validate_json(line)
        for line in (REPO_ROOT / "data" / "p0" / "entities.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line
    )


def test_location_rows_produce_canonical_regions_and_auditable_facts() -> None:
    result = StructuredDataImporter().load(_entities())
    by_key = {entity.entity_key: entity for entity in result.entities}

    grace = by_key["er:grace:61413500"]
    assert grace.name_en == "[Limgrave] Church of Dragon Communion"
    assert grace.payload["is_warp_destination"] is True
    assert grace.payload["area_no"] == 60
    assert grace.source_refs[0].table == "BonfireWarpParam"
    assert by_key["er:region:60"].entity_kind == "region"
    assert len(by_key["er:region:60"].source_refs) > 1

    fact = next(
        item
        for item in result.facts
        if item.source_entity_key == grace.entity_key
    )
    assert fact.fact_type == "located_in_region"
    assert fact.target_entity_key == "er:region:60"


def test_spirit_ash_links_are_one_to_many_and_cover_reviewed_dlc_namespace() -> None:
    result = StructuredDataImporter().load(_entities())
    fanged_imps = [
        fact
        for fact in result.facts
        if fact.source_entity_key == "er:goods:203000"
    ]
    inquisitors = [
        fact
        for fact in result.facts
        if fact.source_entity_key == "er:goods:2205000"
    ]

    assert {fact.target_entity_key for fact in fanged_imps} == {
        "er:buddy:20300000",
        "er:buddy:20300001",
    }
    assert {fact.target_entity_key for fact in inquisitors} == {
        "er:buddy:30600000",
        "er:buddy:30600001",
    }
    assert all(
        {ref.table for ref in fact.source_refs} == {"BuddyParam", "EquipParamGoods"}
        for fact in (*fanged_imps, *inquisitors)
    )
    assert buddy_group_id(203000) == 20_300_000
    assert buddy_group_id(20_205_000) == 30_600_000
    assert buddy_group_id(-1) is None


def test_import_is_deterministic_preserves_raw_counts_and_reports_sentinels() -> None:
    importer = StructuredDataImporter()
    first = importer.load(_entities())
    second = StructuredDataImporter().load(_entities())

    assert first == second
    assert first.counts == {
        "raw_rows": 3697,
        "raw_bonfire_rows": 422,
        "raw_map_point_rows": 472,
        "raw_buddy_rows": 170,
        "raw_buddy_stone_rows": 304,
        "spirit_ash_entities_seen": 51,
        "canonical_entities": 1069,
        "canonical_facts": 998,
        "issues": 19,
        "buddy_stone_links": 0,
    }
    assert Counter(issue.issue_kind for issue in first.issues) == {"missing_name": 19}
    assert not any(issue.issue_kind == "orphan_reference" for issue in first.issues)


def test_dedup_merges_sources_and_quarantines_conflicts() -> None:
    importer = StructuredDataImporter(verify_hash=False)
    importer._load_tables()
    first_ref = importer._source_ref("BonfireWarpParam", "100")
    second_ref = importer._source_ref("WorldMapPointParam", "100")
    first = importer._entity(
        "er:region:60", "region", "60", "Area 60", {"area_no": 60}, (first_ref,)
    )
    duplicate = importer._entity(
        "er:region:60", "region", "60", "Area 60", {"area_no": 60}, (second_ref,)
    )
    merged, issues = importer._dedupe_entities((first, duplicate))
    assert not issues
    assert len(merged) == 1
    assert {ref.table for ref in merged[0].source_refs} == {
        "BonfireWarpParam",
        "WorldMapPointParam",
    }

    conflict = importer._entity(
        "er:region:60", "region", "60", "Conflicting area", {"area_no": 60}, (second_ref,)
    )
    quarantined, issues = importer._dedupe_entities((first, conflict))
    assert quarantined == []
    assert [issue.issue_kind for issue in issues] == ["entity_conflict"]

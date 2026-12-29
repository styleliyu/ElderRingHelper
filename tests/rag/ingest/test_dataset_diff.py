"""Unit tests for offline Vanilla <-> Convergence cross-dataset diff."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import runpy
import sqlite3

import pytest

from elden_rag.application import SearchService
from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.ingest.dataset_diff import EntityRecord, compare_datasets, load_entities_from_sqlite
from elden_rag.ingest.entry_enrichment import load_enrichments
from elden_rag.storage import DetailReadOnlyRepository


HELPERS = runpy.run_path(str(Path(__file__).with_name("test_convergence.py")))
param_file, text_file, source_tree = (HELPERS[name] for name in ("param_file", "text_file", "source_tree"))


def test_missing_diff_source_does_not_create_a_database(tmp_path: Path):
    path = tmp_path / "missing.sqlite3"
    with pytest.raises(sqlite3.OperationalError):
        load_entities_from_sqlite(path)
    assert not path.exists()


@pytest.mark.parametrize("valid", [True, False])
def test_diff_reader_requires_read_only_access_and_releases_the_file(tmp_path, monkeypatch, valid):
    path = tmp_path / "数据 #%1.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        if valid:
            db.execute(
                "CREATE TABLE entities (entity_id, entity_type, name_zh, name_en, description, "
                "identity_id, identity_primary, game_id)"
            )
            db.execute("INSERT INTO entities VALUES ('er:weapon:1','weapon','剑',NULL,NULL,NULL,1,'1')")
    original = path.read_bytes()
    connect = sqlite3.connect
    handles = []

    def tracked(*args, **kwargs):
        assert kwargs.get("uri") and "mode=ro" in str(args[0])
        opened = connect(*args, **kwargs)
        handles.append(opened)
        return opened

    monkeypatch.setattr(sqlite3, "connect", tracked)
    if valid:
        rows = load_entities_from_sqlite(path)
        assert len(rows) == 1 and rows[0].entity_id == "er:weapon:1" and rows[0].identity_primary
    else:
        with pytest.raises(sqlite3.OperationalError, match="no such table"):
            load_entities_from_sqlite(path)
    assert len(handles) == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        handles[0].execute("SELECT 1")
    assert path.replace(tmp_path / "moved.sqlite3").read_bytes() == original


def test_compare_datasets_classifies_unchanged_modified_added_partial_and_missing_vs_zero():
    vanilla_entities = [
        EntityRecord("er:weapon:1000000", "weapon", "长剑", "Longsword", "标准简介\n\n普通长剑。"),
        EntityRecord("er:weapon:2000000", "weapon", "大剑", "Claymore", "厚重的大剑。"),
        EntityRecord("er:protector:100000", "armor", "骑士头盔", "Knight Helm", "标准头盔。"),
        EntityRecord("er:goods:4000", "sorcery", "辉石魔砾", "Glintstone Pebble", "基础辉石魔法。"),
        EntityRecord("er:weapon:3000000", "weapon", "缺参数武器", "No Param", "原版说明。"),
        EntityRecord("er:npc:500", "boss", "恶兆妖鬼", "Margit", "原版首领。"),
        EntityRecord("er:class:3008", "class", "囚犯", "Prisoner", "原版职业。"),
    ]
    mod_entities = [
        EntityRecord("er:weapon:1000000", "weapon", "长剑", "Longsword", '<font color="#fff">普通长剑。</font>\n\n标准简介'),
        EntityRecord("er:weapon:2000000", "weapon", "大剑", "Claymore", "法魂改动后的大剑。"),
        EntityRecord("er:protector:100000", "armor", "骑士头盔", "Knight Helm", "标准头盔。"),
        EntityRecord("er:goods:4000", "sorcery", "辉石魔砾", "Glintstone Pebble", "基础辉石魔法。"),
        EntityRecord("er:weapon:3000000", "weapon", "缺参数武器", "No Param", "原版说明。"),
        EntityRecord("er:npc:500", "boss", "恶兆妖鬼", "Margit", "原版首领。"),
        EntityRecord("er:weapon:9990000", "weapon", "法魂独有剑", "Convergence Blade", "Mod 新增武器。"),
        EntityRecord("er:class:3008", "class", "唤星者", "Starcaller", "法魂职业。"),
    ]
    vanilla_tables = {
        "EquipParamWeapon": {
            "1000000": {"properStrength": 10, "attackBasePhysics": 110, "weight": 3.5, "spEffectBehaviorId0": -1},
            "2000000": {"properStrength": 16, "attackBasePhysics": 138, "weight": 9.0, "spEffectBehaviorId0": 10},
        },
        "EquipParamProtector": {
            "100000": {"weight": 4.6, "neutralDamageCutRate": 0.95, "toughnessCorrectRate": 0.006},
        },
        "Magic": {
            "4000": {"mp": 7, "stamina": 12, "slotLength": 1, "requirementIntellect": 10, "requirementFaith": -1},
        },
        "SpEffectParam": {
            "10": {"bloodAttackPower": 0},
        },
    }
    mod_tables = {
        "EquipParamWeapon": {
            "1000000": {"properStrength": 10, "attackBasePhysics": 110, "weight": 3.5, "spEffectBehaviorId0": -1},
            "2000000": {"properStrength": 14, "attackBasePhysics": 150, "weight": 8.5, "spEffectBehaviorId0": 20},
        },
        "EquipParamProtector": {
            "100000": {"weight": 4.6, "neutralDamageCutRate": 0.92, "toughnessCorrectRate": 0.008},
        },
        "Magic": {
            # Missing requirementFaith (-1 -> None) vs 0 must be distinct!
            "4000": {"mp": 5, "stamina": 12, "slotLength": 1, "requirementIntellect": 10, "requirementFaith": 0},
        },
        "SpEffectParam": {
            "20": {"bloodAttackPower": 55},
        },
    }

    mod_enrich, vanilla_enrich, report = compare_datasets(
        vanilla_entities,
        mod_entities,
        vanilla_tables=vanilla_tables,
        mod_tables=mod_tables,
    )
    mod_by_id = {row["entity_id"]: row["section"]["data"] for row in mod_enrich}
    vanilla_by_id = {row["entity_id"]: row["section"]["data"] for row in vanilla_enrich}

    # <font> tags stripped -> unchanged
    assert mod_by_id["er:weapon:1000000"]["status"] == "unchanged"
    assert mod_by_id["er:weapon:1000000"]["paired_entity_id"] == "er:weapon:1000000"
    assert mod_by_id["er:weapon:1000000"]["diff_items"] == []

    # Modified weapon: req, attack, weight, status buildup, description
    claymore = mod_by_id["er:weapon:2000000"]
    assert claymore["status"] == "modified"
    by_field = {item["field"]: item for item in claymore["diff_items"]}
    assert by_field["properStrength"]["delta"] == "-2"
    assert by_field["attackBasePhysics"]["delta"] == "+12"
    assert by_field["weight"]["delta"] == "-0.5"
    assert by_field["status.bleed"]["vanilla_value"] == 0
    assert by_field["status.bleed"]["mod_value"] == 55
    assert by_field["description"]["delta"] == "说明变更"

    # Modified armor: negation (1 - rate)*100 and poise * 1000
    helm = mod_by_id["er:protector:100000"]
    assert helm["status"] == "modified"
    helm_fields = {item["field"]: item for item in helm["diff_items"]}
    assert helm_fields["negation.physical"]["vanilla_value"] == 5
    assert helm_fields["negation.physical"]["mod_value"] == 8
    assert helm_fields["negation.physical"]["delta"] == "+3%"
    assert helm_fields["poise"]["vanilla_value"] == 6
    assert helm_fields["poise"]["mod_value"] == 8

    # Missing (-1 -> None) vs explicit 0 must NOT coerce None to 0
    pebble = mod_by_id["er:goods:4000"]
    pebble_fields = {item["field"]: item for item in pebble["diff_items"]}
    assert pebble_fields["mp"]["delta"] == "-2"
    assert pebble_fields["requirementFaith"]["vanilla_value"] is None
    assert pebble_fields["requirementFaith"]["mod_value"] == 0
    assert pebble_fields["requirementFaith"]["delta"] == "变更"

    # Param-backed without param rows & boss with only text compared -> partial
    assert mod_by_id["er:weapon:3000000"]["status"] == "partial"
    assert mod_by_id["er:npc:500"]["status"] == "partial"

    # Mod-only -> added, no paired Vanilla record
    assert mod_by_id["er:weapon:9990000"]["status"] == "added"
    assert mod_by_id["er:weapon:9990000"]["paired_entity_id"] is None
    assert "er:weapon:9990000" not in vanilla_by_id

    # Vanilla side gets symmetric pairing
    assert vanilla_by_id["er:weapon:2000000"]["dataset_id"] == "eldenring"
    assert vanilla_by_id["er:weapon:2000000"]["paired_dataset_id"] == "convergence"
    assert vanilla_by_id["er:weapon:2000000"]["paired_entity_id"] == "er:weapon:2000000"
    assert vanilla_by_id["er:weapon:2000000"]["status"] == "modified"
    # Starting class slots are reassigned in Convergence and must not pair by raw ID
    assert mod_by_id["er:class:3008"]["status"] == "added"
    assert mod_by_id["er:class:3008"]["paired_entity_id"] is None
    assert "er:class:3008" not in vanilla_by_id
    assert report["counts_by_status"] == {"unchanged": 1, "modified": 3, "partial": 2, "added": 2}


def test_compare_datasets_compares_sword_arts_and_gem_params():
    vanilla_entities = [
        EntityRecord("er:skill:100", "skill", "狮子斩", "Lion's Claw", "强力下劈。"),
        EntityRecord("er:skill:101", "skill", "突刺", "Impaling Thrust", "突刺攻击。"),
        EntityRecord("er:gem:30200", "ash_of_war", "战灰：格挡", "Ash of War: Parry", "格挡战灰。"),
    ]
    mod_entities = [
        EntityRecord("er:skill:100", "skill", "狮子斩", "Lion's Claw", "强力下劈。"),
        EntityRecord("er:skill:101", "skill", "突刺", "Impaling Thrust", "突刺攻击。"),
        EntityRecord("er:gem:30200", "ash_of_war", "战灰：格挡", "Ash of War: Parry", "格挡战灰。"),
    ]
    vanilla_tables = {
        "SwordArtsParam": {
            "100": {"useMagicPoint_L2": 20, "usePoint_L2": 10, "artsSpeedType": 0},
            "101": {"useMagicPoint_L2": 9, "usePoint_L2": 8, "artsSpeedType": 0},
        },
        "EquipParamGem": {
            "30200": {
                "swordArtsParamId": 302,
                "defaultWepAttr": 0,
                "configurableWepAttr00": 1,
                "configurableWepAttr01": 1,
                "canMountWep_ShieldSmall": 1,
                "canMountWep_ShieldNormal": 1,
            },
        },
    }
    mod_tables = {
        "SwordArtsParam": {
            "100": {"useMagicPoint_L2": 16, "usePoint_L2": 10, "artsSpeedType": 0},
            "101": {"useMagicPoint_L2": 9, "usePoint_L2": 8, "artsSpeedType": 0},
        },
        "EquipParamGem": {
            "30200": {
                "swordArtsParamId": 302,
                "defaultWepAttr": 0,
                "configurableWepAttr00": 1,
                "configurableWepAttr01": 1,
                "configurableWepAttr02": 1,
                "canMountWep_ShieldSmall": 1,
                "canMountWep_ShieldNormal": 1,
            },
        },
    }
    mod_enrich, _, report = compare_datasets(
        vanilla_entities,
        mod_entities,
        vanilla_tables=vanilla_tables,
        mod_tables=mod_tables,
    )
    by_id = {row["entity_id"]: row["section"]["data"] for row in mod_enrich}
    assert by_id["er:skill:100"]["status"] == "modified"
    assert by_id["er:skill:100"]["diff_items"][0]["delta"] == "-4"
    assert by_id["er:skill:101"]["status"] == "unchanged"
    assert by_id["er:gem:30200"]["status"] == "modified"
    assert by_id["er:gem:30200"]["diff_items"][0]["field"] == "configurableWepAttrs"
    assert by_id["er:gem:30200"]["diff_items"][0]["delta"] == "+1 种"
    assert report["counts_by_status"].get("partial", 0) == 0


def test_dataset_diff_enrichment_loads_in_catalog_filter_and_entry_detail(tmp_path):
    root = source_tree(tmp_path / "source")
    param_file(root, "EquipParamWeapon", {
        "originEquipWep": -1, "wepType": 1, "gemMountType": 2, "disableGemAttr": 0,
        "weight": 3.0, "attackBasePhysics": 100, "reinforceTypeId": 0,
    }, [
        {"id": 1000000, "originEquipWep": 1000000},
        {"id": 2000000, "originEquipWep": 2000000, "attackBasePhysics": 140},
        {"id": 3000000, "originEquipWep": 3000000},
    ])
    text_file(root, "WeaponName", [(1000000, "沿用短剑"), (2000000, "改动长剑"), (3000000, "法魂新剑")])
    project = Path(__file__).resolve().parents[3]
    out = tmp_path / "candidate"
    runpy.run_path(str(project / "scripts/build_convergence_dataset.py"))["build"](root, out, project)

    # Inject dataset_diff enrichments into a fresh enrichment file and verify load_enrichments + detail + catalog
    vanilla_entities = [
        EntityRecord("er:weapon:1000000", "weapon", "沿用短剑", None, None),
        EntityRecord("er:weapon:2000000", "weapon", "改动长剑", None, None),
    ]
    mod_entities = [
        EntityRecord("er:weapon:1000000", "weapon", "沿用短剑", None, None),
        EntityRecord("er:weapon:2000000", "weapon", "改动长剑", None, None),
        EntityRecord("er:weapon:3000000", "weapon", "法魂新剑", None, None),
    ]
    mod_enrich, _, _ = compare_datasets(
        vanilla_entities,
        mod_entities,
        vanilla_tables={"EquipParamWeapon": {"1000000": {"attackBasePhysics": 100}, "2000000": {"attackBasePhysics": 110}}},
        mod_tables={"EquipParamWeapon": {"1000000": {"attackBasePhysics": 100}, "2000000": {"attackBasePhysics": 140}}},
    )
    enrich_path = out / "data/normalized/enrichments.json"
    existing = json.loads(enrich_path.read_text(encoding="utf-8"))
    enrich_path.write_text(json.dumps([*existing, *mod_enrich], ensure_ascii=False), encoding="utf-8")

    # Validate load_enrichments accepts dataset_diff cleanly
    rows, _ = load_enrichments(enrich_path, {e.entity_id for e in mod_entities})
    assert len(rows) == 3

    # Rebuild detail + catalog with the dataset_diff enrichments
    from elden_rag.application.serving_projection import prepare_catalog
    from elden_rag.evaluation.build.convergence import ConvergenceDetailBuilder

    chunk_build_dir = next((out / "chunk-builds").iterdir())
    rag_manifest = next((out / "rag").glob("p1-*/build-manifest.json"))
    ConvergenceDetailBuilder(
        p0_root=out / "data/p0",
        documents_path=out / "data/normalized/documents.jsonl",
        schema_path=project / "schemas/p0.schema.json",
        rag_build_dir=chunk_build_dir,
        output_root=out / "detail-diff",
        rag_manifest_path=rag_manifest,
        param_root=root / "decoded/regulation-bin",
        source_manifest_path=out / "source-manifest.json",
        enrichment_path=enrich_path,
    ).build()
    prepare_catalog(out / "detail-diff", detail=True)

    with DetailReadOnlyRepository.open_current(out / "detail-diff") as repo:
        catalog = CatalogService(repo)
        try:
            all_items = catalog.browse(CatalogQuery())
            assert all_items["total"] == 3
            changed = catalog.browse(CatalogQuery(mod_diff="changed"))
            assert {item["id"] for item in changed["items"]} == {"er:weapon:2000000", "er:weapon:3000000"}
            by_id = {item["id"]: item["mod_diff"] for item in all_items["items"]}
            assert by_id == {
                "er:weapon:1000000": "unchanged",
                "er:weapon:2000000": "modified",
                "er:weapon:3000000": "added",
            }
            search = SearchService(repo)
            reader = EntryDetailService(search)
            member = "er:weapon:2000000"
            # A local row cannot supply its own serving identity.
            assert not any(s.kind == "dataset_diff" for s in reader.get_detail(member).sections)
            search.serving_dataset_id = "the-hollow-throne"
            assert not any(s.kind == "dataset_diff" for s in reader.get_detail(member).sections)
            search.serving_dataset_id = "convergence"
            detail = reader.get_detail(member)
            diff_section = next(s for s in detail.sections if s.kind == "dataset_diff")
            assert diff_section.data is not None
            assert diff_section.data.dataset_id == "convergence"
            assert diff_section.data.paired_dataset_id == "eldenring"
            assert diff_section.data.paired_entity_id == member
            assert diff_section.data.status == "modified"
            assert diff_section.data.diff_items[0].field == "attackBasePhysics"
            assert diff_section.data.diff_items[0].delta == "+30"
        finally:
            catalog.close()

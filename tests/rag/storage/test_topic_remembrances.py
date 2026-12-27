"""Check vanilla shop membership separately from material-set membership."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

import pytest

from elden_rag.evaluation.catalog_release import expectations
from elden_rag.ingest.player_acquisition import SHOP_TYPES, _source, file_hash, read_param, read_tsv, verify_snapshot
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage import topic_remembrances as topic


_PROJECT = Path(__file__).resolve().parents[3]
_TABLE_ROOT = _PROJECT / "data/sources/p10-acquisition/archipelago-b8173e6-tables"
_INPUT = json.loads((_PROJECT / "config/p0_sources.json").read_bytes())
_REG = dict(source_id="local_regulation", captured_at=_INPUT["captured_at"], game_version=_INPUT["game_version"],
            **{k: v for k, v in _INPUT["sources"]["local_regulation"].items() if k != "language"})
_SHOP = _source(_TABLE_ROOT, "shop_rows.tsv", _PROJECT)
_SELLER = _source(_TABLE_ROOT, "merchant_shops.tsv", _PROJECT)


def _row(slot=101900, member="er:weapon:1", material="er:goods:2"):
    return dict(
        acquisition_type="remembrance_exchange", entity_id=member, acquisition_id=f"p10-shop:{slot}:{member}",
        local_param_row_id=str(slot), source_record_id=f"shop_rows.tsv:{slot - 101898 + 452}",
        verification_status="pending_region", source_refs=[_REG, _SHOP], source_tags=[],
        prerequisites=None, earliest_stage=None, source_flag_id=None,
        requirements=[{"entity_id": material, "quantity": 1, "evidence_id": "EquipMtrlSetParam:900000:1"}],
    )


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("slot", [101898, 101899, 101900, 101931, 101933, 101948])
def test_shop_membership_uses_full_open_interval_and_both_sequence_types(slot):
    row = _row(slot)
    assert topic.is_remembrance_exchange(row)
    row["source_refs"] = tuple(reversed(row["source_refs"]))
    row["requirements"] = (*row["requirements"], dict(
        currency="runes", quantity=20, evidence_id=f"ShopLineupParam:{slot}:value"))
    assert topic.is_remembrance_exchange(row)


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("slot", [101897, 101932, 101949, 101950, 9000000, 9000001, 9000002, 9000003, 9000004])
def test_unopened_unrecorded_or_custom_rows_never_become_standard_offers(slot):
    assert not topic.is_remembrance_exchange(_row(slot))


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", [
    {"acquisition_id": "p10-shop:101901:er:weapon:1"}, {"entity_id": "er:weapon:3"},
    {"source_record_id": "shop_rows.tsv:453"}, {"source_record_id": "unsourced:454"},
    {"acquisition_type": "merchant"}, {"local_param_row_id": 101900}, {"verification_status": "unverified"},
    {"source_refs": [_REG]}, {"source_refs": [_SHOP]}, {"source_refs": [_REG, _SELLER]},
    {"source_refs": [_REG, dict(_SHOP, revision="other")]}, {"source_refs": [dict(_REG, revoked=True), _SHOP]},
    {"source_refs": [_REG, dict(_SHOP, license="unknown")]}, {"source_refs": [dict(_REG, game_version="old"), _SHOP]},
    {"source_refs": [dict(_REG, revision="foreign"), _SHOP]}, {"source_refs": [_REG, dict(_SHOP, kind="opinion")]},
    {"source_refs": [_REG, dict(_SHOP, uses=["display"])]}, {"source_refs": [_REG, dict(_SHOP, withdrawn=True)]},
    {"source_refs": [dict(_REG, license="revoked"), _SHOP]}, {"source_refs": [dict(_REG, uses=[]), _SHOP]},
    {"source_refs": [_REG, dict(_SHOP, usage_restrictions="forbidden")]},
    {"source_refs": [dict(_REG, usage_restrictions="forbidden"), _SHOP]},
    {"withdrawn": True}, {"revoked": True}, {"reviewed": False}, {"uses": []}, {"uses": ["display"]},
    {"dataset": "other"}, {"visibility": "withheld"}, {"visibility": None},
    {"source_tags": ["unresolved"]}, {"prerequisites": [{"quantity": 1}]}, {"earliest_stage": "unknown"},
    {"requirements": []}, {"requirements": [{"currency": "runes", "quantity": 10}]},
])
def test_wrong_binding_or_unsupported_gate_is_never_silently_dropped(change):
    assert not topic.is_remembrance_exchange(_row() | change)


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("bad", [None, True, 0, -1, 3.5, "10", 2**53])
def test_invalid_material_or_extra_rune_amount_withholds_the_entire_exchange(bad):
    row = _row()
    row["requirements"].append(dict(currency="runes", quantity=bad, evidence_id="ShopLineupParam:101900:value"))
    assert not topic.is_remembrance_exchange(row)
    row["requirements"].pop()
    row["requirements"][0]["quantity"] = bad
    assert not topic.is_remembrance_exchange(row)


@pytest.fixture
def sample():
    repo = object.__new__(DetailReadOnlyRepository)
    build, digest = topic._CUSTOM_DETAIL
    repo._current_manifest = dict(active_build_id=build, database_sha256=digest, options=dict(
        detail_game_version="1.17.1", entry_content={"version": "entry-content-build-v1", "enrichments": "a" * 64}))
    repo.verified_database_identity = (1, 2, 3, 4)
    repo._overlay_mode = repo.public_only = repo.is_mod_guide = repo._closed = False
    with closing(sqlite3.connect(":memory:")) as db:
        repo._connection = db
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE sources(build_id,source_id,kind,path,revision,captured_at,game_version,license,
                                 usage_restrictions,dataset);
            CREATE TABLE acquisitions(build_id,acquisition_id,entity_id,acquisition_type,local_param_row_id,
                                     source_record_id,verification_status,source_refs_json,requirements_json,
                                     source_tags_json,prerequisites_json);
            CREATE TABLE entities(build_id,entity_id,entity_type,subcategory);
        """)
        for ref in (_REG, _SHOP, _SELLER):
            db.execute("""INSERT INTO sources VALUES (:build,:source_id,:kind,:path,:revision,:captured_at,
                       :game_version,:license,:usage_restrictions,NULL)""", dict(ref, build=build))
        row = _row(101933, "er:goods:2004700", "er:goods:2002900")
        row["requirements"][0]["evidence_id"] = "EquipMtrlSetParam:900055:1"
        db.execute("""INSERT INTO acquisitions VALUES (:build,:acquisition_id,:entity_id,:acquisition_type,
                   :local_param_row_id,:source_record_id,:verification_status,:refs,:costs,'[]',NULL)""", dict(
            row, build=build, refs=json.dumps(row["source_refs"]), costs=json.dumps(row["requirements"])))
        db.executemany("INSERT INTO entities VALUES (?,?,?,?)", [
            (build, "er:goods:2002900", "consumable", "items.remembrances"),
            (build, "er:goods:2004700", "sorcery", None),
            (build, "er:gem:400000", "ash_of_war", None),
            (build, "er:weapon:3500000", "weapon", None),
        ])
        yield repo, db


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", [
    "DELETE FROM sources WHERE source_id='local_regulation'",
    "DELETE FROM sources WHERE path LIKE '%/shop_rows.tsv'",
    "DELETE FROM sources WHERE path LIKE '%/merchant_shops.tsv'",
    "UPDATE sources SET dataset='foreign' WHERE path LIKE '%/merchant_shops.tsv'",
    "UPDATE sources SET revision='other' WHERE path LIKE '%/merchant_shops.tsv'",
    "UPDATE sources SET usage_restrictions='withdrawn' WHERE path LIKE '%/merchant_shops.tsv'",
    "DELETE FROM entities WHERE entity_type='ash_of_war'",
    "DELETE FROM entities WHERE entity_type='weapon'",
    "UPDATE entities SET subcategory='items.other' WHERE entity_type='consumable'",
    "DELETE FROM acquisitions",
    "INSERT INTO acquisitions SELECT * FROM acquisitions",
    "UPDATE acquisitions SET requirements_json='malformed'",
    "INSERT INTO acquisitions (build_id,local_param_row_id) SELECT build_id,'101932' FROM acquisitions",
])
def test_pending_configuration_needs_three_sources_exact_sibling_and_no_existing_anchor(sample, change):
    repo, db = sample
    before, = topic.exchange_rows(repo)
    assert before.pending_members
    db.execute(change)
    assert not any(item.pending_members for item in topic.exchange_rows(repo))


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("source_id", ["local_regulation", "p10_archipelago_vanilla_tables"])
def test_same_version_source_use_changes_reject_entire_offer(sample, source_id):
    repo, db = sample
    assert topic.exchange_rows(repo)
    db.execute("UPDATE sources SET usage_restrictions='revoked' WHERE source_id=?", (source_id,))
    assert not topic.exchange_rows(repo)


@pytest.mark.synthetic_contract
def test_pending_evidence_does_not_follow_a_different_database_with_the_same_game_version(sample):
    repo, _ = sample
    repo._current_manifest["database_sha256"] = "b" * 64
    assert not any(item.pending_members for item in topic.exchange_rows(repo))


@pytest.mark.private_current
def test_current_pinned_shop_records_and_the_unmapped_custom_configuration():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    sources = Path("data/sources")
    ap = sources / "p10-acquisition/archipelago-b8173e6-tables"
    params = sources / "eldenring-local-params"
    tables = ("shop_open_ranges.tsv", "shop_rows.tsv", "merchant_shops.tsv")
    manifest = verify_snapshot(ap, required=tuple(f"greenfield/{name}" for name in tables))
    assert manifest["revision"] == topic._TABLES
    assert "sha256:" + file_hash(params / "regulation.bin") == topic._REGULATION
    ranges, rows, merchants = (read_tsv(ap / "greenfield" / name) for name in tables)
    shop, = [r for r in ranges if r["opener"] == "OpenTranspositionShop"]
    assert (int(shop["begin"]), int(shop["end"])) == (topic._SHOP_BEGIN, topic._SHOP_END)
    stock, materials, configurations = (
        read_param(params / "regulation-bin" / f"{table}.param.xml")
        for table in ("ShopLineupParam", "EquipMtrlSetParam", "EquipParamCustomWeapon")
    )
    pins = expectations("player-v5")["eldenring"]
    checked, rows_by_layer = {}, {}
    for cls, layer in ((ReadOnlyRepository, "rag"), (DetailReadOnlyRepository, "detail")):
        with cls.open_current(Path(root) / layer) as repo:
            assert [repo.build_id, repo.manifest["database_sha256"]] == pins[layer]
            db = repo._ro_conn()
            records = [repo._decode_row("acquisitions", row) for row in db.execute("""
                SELECT * FROM acquisitions WHERE build_id=? AND acquisition_type='remembrance_exchange'
            """, (repo.build_id,))]
            checked[layer] = {r["local_param_row_id"] for r in records if topic.is_remembrance_exchange(r)}
            rows_by_layer[layer] = {row["local_param_row_id"]: row for row in records}
            assert len(records) == len(rows_by_layer[layer]) == 55 and len(checked[layer]) == 50
            if layer == "detail":
                exchanges = topic.exchange_rows(repo)
                assert len(exchanges) == 50 and sum(bool(item.pending_members) for item in exchanges) == 1
                rems = {r[0] for r in db.execute("""
                    SELECT entity_id FROM entities WHERE build_id=? AND subcategory='items.remembrances'
                """, (repo.build_id,))}
    by_slot = rows_by_layer["detail"]
    assert rows_by_layer["rag"].keys() == by_slot.keys()
    for key, detail in by_slot.items():
        rag = rows_by_layer["rag"][key]
        assert all(rag[field] == detail[field] for field in (
            "acquisition_id", "entity_id", "requirements", "prerequisites", "source_refs",
            "source_record_id", "verification_status",
        ))
    material_ids = {key for key, row in materials.items() if any(
        row[f"materialCate{i:02}"] == "4" and "er:goods:" + row[f"materialId{i:02}"] in rems for i in range(1, 7))}
    all_trades = {key for key, offer in stock.items() if offer["mtrlId"] in material_ids}
    opened = {key for key in stock if int(shop["begin"]) <= int(key) <= int(shop["end"])}
    assert (len(rems), len(material_ids), len(all_trades), len(opened)) == (25, 51, 56, int(shop["check_rows"]))
    assert max(map(int, opened)) == 101948 and rows[topic._LAST_RECORD - 1]["row_id"] == "101948"
    assert shop["end"] not in stock and all(r["row_id"] != shop["end"] for r in rows)
    assert all_trades - opened == {str(9000000 + i) for i in range(5)}
    assert opened <= all_trades and not any(r["row_id"] in all_trades - opened for r in merchants)
    assert not any(int(r["begin"]) <= int(key) <= int(r["end"]) for r in ranges for key in all_trades - opened)
    seller = Counter(r["row_id"] for r in merchants if "t" + r["talk_id"] == shop["talk_ids"])
    assert all(seller[key] == 1 for key in opened)
    custom, = opened - by_slot.keys()
    assert by_slot.keys() == all_trades - {custom}
    assert checked["rag"] == checked["detail"] == opened - {custom}
    assert custom == str(topic._CUSTOM_ROW) and stock[custom]["equipType"] == "5"
    config = configurations[stock[custom]["equipId"]]
    assert config["reinforceLv"] == "0"
    assert (("er:weapon:" + config["baseWepId"], "weapon"),
            ("er:gem:" + config["gemId"], "ash_of_war")) == topic._CUSTOM_MEMBERS
    assert stock[custom]["value"] == "0" and stock[custom]["mtrlId"] == "900054"
    assert materials["900054"]["materialId01"] == materials["900055"]["materialId01"] == "2002900"
    for slot in opened:
        item = stock[slot]
        source = rows[int(slot) - int(shop["begin"]) + topic._FIRST_RECORD - 1]
        assert source["row_id"] == slot
        assert all(item[key] == source[other] for key, other in (
            ("equipId", "equip_id"), ("equipType", "equip_type"), ("value", "value"),
            ("sellQuantity", "sell_qty"), ("eventFlag_forRelease", "release_flag"),
        ))
        assert (item["setNum"], item["sellQuantity"], item["costType"], item["eventFlag_forRelease"]) == (
            "1", "1", "0", "0")
        material = materials[item["mtrlId"]]
        assert (material["materialCate01"], material["itemNum01"]) == ("4", "1")
        assert all(int(material[f"materialId{i:02}"]) < 0 for i in range(2, 7))
        if slot == custom:
            continue
        record = by_slot[slot]
        assert record["entity_id"] == f"er:{SHOP_TYPES[int(item['equipType'])]}:{item['equipId']}"
        required, *extra = record["requirements"]
        assert required["entity_id"] == "er:goods:" + material["materialId01"]
        assert required["evidence_id"] == f"EquipMtrlSetParam:{item['mtrlId']}:1"
        assert [price["quantity"] for price in extra] == ([int(item["value"])] if int(item["value"]) else [])

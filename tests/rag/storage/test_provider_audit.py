"""Synthetic evidence only. No released data or machine-specific defaults."""
from __future__ import annotations

import base64
from contextlib import closing
import json
import sqlite3
import struct
from types import SimpleNamespace

import pytest

from elden_rag.storage.provider_audit import ReviewData, digest, pinned_manifest
from scripts import audit_wiki_providers as audit
from scripts import wiki_provider_bosses as boss
from scripts import wiki_provider_shops as shop


pytestmark = pytest.mark.synthetic_contract
ITEM, ARTICLE, MATERIAL, ACTOR = "er:weapon:1", "er:weapon:2", "er:goods:5", "er:npc:3"


def review_data(row, kind="character", role="story_actor"):
    return ReviewData({row["acquisition_id"]: row}, {ITEM: ARTICLE, MATERIAL: MATERIAL, ACTOR: ACTOR},
                      {ACTOR: (kind, role)}, {}, {})


def sale(exchange=False):
    row = {
        "acquisition_id": f"p10-shop:90:{ITEM}", "entity_id": ITEM, "source_record_id": "shop_rows.tsv:1",
        "acquisition_type": "remembrance_exchange" if exchange else "merchant", "local_param_row_id": "90",
        "source_flag_id": None, "requirements": [{"currency": "runes", "quantity": 6,
                                                  "evidence_id": "ShopLineupParam:90:value"}],
        "prerequisites": [{"summary_zh": "private condition"}],
    }
    if exchange:
        row["requirements"].insert(0, {"entity_id": MATERIAL, "quantity": 1, "evidence_id": "EquipMtrlSetParam:7:2"})
    values = {"id": "90", "eventFlag_forStock": "10", "eventFlag_forRelease": "11", "equipType": "0",
              "equipId": "1", "value": "6", "sellQuantity": "1", "mtrlId": "7" if exchange else "-1", "costType": "0"}
    tables = {
        "shop_rows": [{"row_id": "90", "equip_type": "0", "equip_id": "1", "stock_flag": "10",
                       "release_flag": "11", "value": "6", "sell_qty": "1"}],
        "merchant_shops": [{"row_id": "90", "talk_id": "4", "npc_param_id": "8", "npc_name_id": "3"}],
        "shop_open_ranges": [{"begin": "80", "end": "90", "talk_ids": "t000000004;t000000005",
                              "check_rows": "1", "opener": "OpenTranspositionShop" if exchange else "OpenRegularShop"}],
        "bell_handins": [],
    }
    mtrl = {f"materialId{i:02}": "-1" for i in range(1, 7)}
    mtrl.update(materialId02="5", materialCate02="4", itemNum02="1")
    return (review_data(row), {"90": values}, {"7": mtrl}, {"8": {"nameId": "3"}},
            [{"talk_id": 4, "npc_param_id": 8}], tables)


def test_end_of_range_and_actor_keys_are_only_review_evidence():
    args = sale()
    rows, trades, summary = shop.review_shops(*args)
    result, = rows
    assert not trades and summary["slots_by_stage"] == {"story_actor": 1}
    assert result["provider_id"] is None and result["status"] == "needs_review"
    assert result["candidate"]["candidate_member_id"] == ACTOR and result["release_flag"] == "11"
    assert result["member_id"] == ITEM and result["article_id"] == ARTICLE
    assert "private condition" not in json.dumps(result)
    original, = args[0].acquisitions.values()
    assert result["acquisition_sha256"] != digest(original | {"prerequisites": []})


@pytest.mark.parametrize("mutation,stage", [
    ("missing", "missing_instance"), ("unassigned", "multiple_pairs"), ("multiple", "multiple_pairs"),
    ("other_talk", "incomplete_pair"), ("wrong_key", "incomplete_pair"), ("hidden", "invisible_actor"),
    ("other_role", "world_object"), ("type", "wrong_actor_type"),
])
def test_partial_or_competing_talk_bindings_cannot_be_upgraded(mutation, stage):
    args = sale()
    data, _, _, npc, instances, tables = args
    rows = tables["merchant_shops"]
    if mutation == "missing":
        rows.clear()
    elif mutation in ("unassigned", "multiple"):
        rows.append(rows[0] | {"npc_param_id": "" if mutation == "unassigned" else "9"})
    elif mutation == "other_talk":
        instances[0]["talk_id"] = 5
    elif mutation == "wrong_key":
        npc["8"]["nameId"] = "33"
    elif mutation == "hidden":
        del data.articles[ACTOR]
    elif mutation == "other_role":
        data.actors[ACTOR] = ("creature", "world_object")
    else:
        data.actors[ACTOR] = ("boss", "story_actor")
    result = shop.review_shops(*args)[0][0]
    assert result["candidate"]["stage"] == stage and result["provider_id"] is None


@pytest.mark.parametrize("which", ["article", "evidence", "flag", "range", "ordinal", "method", "material"])
def test_shop_rejects_swapped_member_cost_or_origin(which):
    args = sale(True)
    data, shops, materials, _, _, tables = args
    row, = data.acquisitions.values()
    if which == "article":
        row["entity_id"] = ARTICLE
    elif which == "evidence":
        row["requirements"][0]["evidence_id"] = "EquipMtrlSetParam:7:1"
    elif which == "flag":
        shops["90"]["eventFlag_forStock"] = "19"
    elif which == "range":
        tables["shop_open_ranges"][0]["end"] = "89"
    elif which == "ordinal":
        row["source_record_id"] = "shop_rows.tsv:2"
    elif which == "method":
        row["acquisition_type"] = "merchant"
    else:
        materials["7"]["itemNum02"] = "2"
    with pytest.raises(ValueError):
        shop.review_shops(*args)


def test_exchange_with_shared_material_and_stock_but_no_menu_stays_separate():
    args = sale(True)
    _, slots, _, _, _, tables = args
    slots["91"] = slots["90"] | {"id": "91", "equipId": "2"}
    tables["merchant_shops"].clear()
    tables["shop_open_ranges"].clear()
    sales, trades, summary = shop.review_shops(*args)
    item, = trades
    assert not sales and summary["trades_without_range"] == 1 and item["provider_id"] is None
    assert item["materials"][0]["member_id"] == MATERIAL and not item["transposition_range"]
    assert item["other_material_slots"] == item["other_stock_slots"] == ["91"]


def reward():
    row = {
        "acquisition_id": f"p10-boss-reward:10:2:{ITEM}", "entity_id": ITEM, "source_record_id": "BOSS_REWARD_LOT:7",
        "acquisition_type": "boss_reward", "local_param_row_id": "10", "source_flag_id": "7",
    }
    data = review_data(row, "boss")
    tables = {"BOSS_REWARD_TILE": {7: "m12_01"}, "BOSS_REWARD_DEFEAT": {7: 9}, "BOSS_REWARD_LOT": {7: 10}}
    lot = {"getItemFlagId": "7", **{f"lotItemCategory{i:02}": "0" for i in range(1, 9)}}
    lot.update(lotItemId02="1", lotItemCategory02="2", lotItemNum02="1", lotItemBasePoint02="5")
    npc = {"8": {"nameId": "3", "itemLotId_map": "-1", "itemLotId_enemy": "-1"}}
    instance = {"map_id": "m12_01_00_00", "npc_param_id": 8, "part": "part", "entity_id": 9, "asset_sha256": "msb"}
    common = {"asset_path": "common.emevd", "asset_sha256": "sha", "event_id": 0, "instruction_index": 10}
    call = common | {"instruction_index": 7}
    bar = {"map_id": instance["map_id"], "entity_id": 9, "name_id": 3, "argument_call_chain": [call],
           "asset_sha256": "bar", "asset_path": "map.emevd", "event_id": 30, "instruction_index": 4}
    award = common | {"map_id": "common", "lot": 10, "target_event_id": 80, "target_asset_path": "common.emevd",
                      "target_asset_sha256": "sha", "target_instruction_index": 9, "argument_offset": 4}
    literal = common | {"map_id": "common", "lot": 10, "event_id": 80, "instruction_index": 9}
    init = common | {"map_id": "common", "parameters": [], "instruction_id": 0,
                     "arguments": base64.b64encode(struct.pack("<6i", 0, 80, 101, 10, 0, 7)).decode()}
    data.variants[ACTOR, "npc:8"] = {
        ("local_regulation", "NpcParam", "8", "sha256:npc"),
        ("local_original_game", "MSB", "m12_01_00_00:9:part", "sha256:msb"),
        ("local_original_game", "EMEVD", "map:30:4", "sha256:bar"),
        ("local_original_game", "EMEVD", "common:0:7", "sha256:sha"),
    }
    return data, tables, {"10": lot}, {}, npc, "npc", [instance], [bar], [award, literal], [], [init]


def test_common_caller_and_even_exact_variant_do_not_imply_reward():
    results, candidates, totals = boss.review_rewards(*reward())
    assert totals["detail_binding"] == totals["checked_initializers"] == totals["repeated_locators"] == 1
    assert candidates[7]["candidate_member_id"] == ACTOR and totals["caller_overlap"] == 1
    assert totals["effective_event_overlap"] == 0 and results[0]["provider_id"] is None
    assert results[0]["lot_slot"] == 2 and results[0]["source_anchor_lot"] == 10


@pytest.mark.parametrize("failure", ["flag", "quantity", "weight", "slot", "item", "ambiguous"])
def test_wrong_lot_or_slot_fails_closed(failure):
    args = reward()
    lot = args[2]["10"]
    if failure == "ambiguous":
        lot.update(lotItemId03="1", lotItemCategory03="2", lotItemNum03="1", lotItemBasePoint03="1")
    else:
        field = {"flag": "getItemFlagId", "quantity": "lotItemNum02", "weight": "lotItemBasePoint02",
                 "slot": "lotItemCategory02", "item": "lotItemId02"}[failure]
        lot[field] = "0"
    with pytest.raises(ValueError):
        boss.review_rewards(*args)


@pytest.mark.parametrize("failure", ["hidden", "call", "phase", "instance", "name", "bar", "origin"])
def test_encounter_candidate_requires_complete_matching_proof(failure):
    args = reward()
    data, tables, _, _, _, _, instances, bars, *_ = args
    if failure == "hidden":
        del data.articles[ACTOR]
    elif failure == "call":
        bars[0]["argument_call_chain"][0]["asset_sha256"] = "wrong"
    elif failure == "phase":
        bars.append(bars[0] | {"name_id": 4})
    elif failure == "instance":
        instances.append(instances[0])
    elif failure == "name":
        bars[0]["name_id"] = 5
    elif failure == "bar":
        bars[0]["instruction_index"] = 6
    else:
        tables["BOSS_REWARD_TILE"][7] = "m13_01"
    _, candidates, counts = boss.review_rewards(*args)
    assert not counts["variant_rows"] and "candidate_member_id" not in candidates[7]


def test_acquisition_anchor_cannot_jump_a_gap_or_transfer_other_membership():
    args = reward()
    data, _, lots, *_, flagged, _init = args
    base, = data.acquisitions.values()
    source = {"table": "map", "flag": "7", "lot": "11", "slot": "2", "category": "2", "item_id": "2", "num": "1"}
    flagged.append(source)
    key = f"p10-event:boss_reward:10:11:2:{ARTICLE}"
    data.acquisitions[key] = base | {"acquisition_id": key, "entity_id": ARTICLE, "local_param_row_id": "11",
                                     "source_record_id": base["acquisition_id"]}
    lots["11"] = lots["10"] | {"lotItemId02": "2"}
    result = boss.review_rewards(*args)[0][1]
    assert result["group_status"] == "contiguous" and not result["direct_awards"]
    assert result["anchor_award_lines"] == [1, 2] and result["member_id"] == ARTICLE
    source["num"] = "2"
    with pytest.raises(ValueError):
        boss.review_rewards(*args)
    source.update(num="1", lot="12")
    lots["12"] = lots.pop("11")
    data.acquisitions[key].update(local_param_row_id="12", acquisition_id=key.replace(":11:", ":12:"))
    with pytest.raises(ValueError):
        boss.review_rewards(*args)


def test_initializers_need_literal_arguments_and_exact_target_asset():
    args = reward()
    args[-1][0]["parameters"] = [{"source": 0}]
    assert "initializer_line" not in boss.review_rewards(*args)[1][7]
    args[-1][0]["parameters"] = []
    args[-3][0]["target_asset_path"] = "other.emevd"
    assert "initializer_line" not in boss.review_rewards(*args)[1][7]


def test_literal_reader_never_executes_snapshot_and_rejects_reused_keys(tmp_path):
    path = tmp_path / "literal.py"
    valid = "raise Exception()\nBOSS_REWARD_TILE={1:'m01'}\nBOSS_REWARD_DEFEAT={1:9}\nBOSS_REWARD_LOT="
    path.write_text(valid + "{1:2}", encoding="utf-8")
    assert boss.literal_tables(path)["BOSS_REWARD_LOT"] == {1: 2}
    for invalid in ("{1:2,1:3}", "dict()", "{True:1}"):
        path.write_text(valid + invalid, encoding="utf-8")
        with pytest.raises(ValueError):
            boss.literal_tables(path)


def test_release_must_be_local_pinned_vanilla_with_its_own_rag():
    options = {"detail_game_version": "1.17.1", "entry_content": {
        "version": "entry-content-build-v1", "enrichments": "a" * 64,
    }}
    pins = {"detail": ["d", "dsha"], "rag": ["r", "rsha"]}
    manifest = {"build_id": "d", "options": options, "database_sha256": "dsha",
                "rag_baseline": {"build_id": "r", "database_sha256": "rsha"}}
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE build_manifest(build_id,manifest_json)")
        db.execute("INSERT INTO build_manifest VALUES ('d',?)", (json.dumps(manifest),))
        detail = SimpleNamespace(build_id="d", verified_database_identity=(1,), manifest=manifest,
                                 public_only=False, is_mod_guide=False, _ro_conn=lambda: db,
                                 iter_acquisitions=lambda: ())
        rag = SimpleNamespace(build_id="r", verified_database_identity=(2,), manifest={"database_sha256": "rsha"})
        assert pinned_manifest(detail, rag, pins) == manifest
        for attribute in ("public_only", "is_mod_guide", "_overlay_mode"):
            setattr(detail, attribute, True)
            with pytest.raises(ValueError):
                pinned_manifest(detail, rag, pins)
            setattr(detail, attribute, False)
        with pytest.raises(ValueError):
            pinned_manifest(detail, rag, pins | {"detail": ["d", "different"]})
        rag.build_id = "other"
        with pytest.raises(ValueError, match="baseline"):
            pinned_manifest(detail, rag, pins | {"rag": ["other", "rsha"]})


def test_snapshot_rejects_cross_revision_changed_bytes_and_changed_scope(tmp_path):
    record = tmp_path / "example.jsonl"
    record.write_bytes(b"{}\n")
    meta = {"source_kind": "local_original_game", "scope": "local-full", "status": "collected",
            "archive_headers": {"regulation.bin": "id"}, "game_version": "v", "license": "游戏专有内容",
            "files": [{"path": record.name, "sha256": audit.file_hash(record), "bytes": 3}]}
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(meta), encoding="utf-8")
    assert audit.snapshot(tmp_path, ("example",), "id")[0] == "v"
    with pytest.raises(ValueError):
        audit.snapshot(tmp_path, ("example",), "changed")
    record.write_bytes(b"[]\n")
    with pytest.raises(ValueError):
        audit.snapshot(tmp_path, ("example",), "id")
    record.write_bytes(b"{}\n")
    manifest.write_text(json.dumps(meta | {"scope": "other"}), encoding="utf-8")
    with pytest.raises(ValueError):
        audit.snapshot(tmp_path, ("example",), "id")


def test_review_inputs_must_be_fresh_private_and_byte_exact(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    guarded = []
    monkeypatch.setattr(audit, "require_ignored", lambda path, root: guarded.append(path))
    entries = {"review.jsonl": [{"provider_id": None, "member_id": ITEM}]}
    files = audit.package({"audit_id": "x"}, entries)
    audit.report("local", files, check=False)
    folder = tmp_path / "artifacts/rag/wiki-providers/local"
    path = folder / "review.jsonl"
    assert set(guarded) == {folder / key for key in files}
    audit.report("local", files, check=True)
    for invalid in ("local", "", "../outside", "a/b", "."):
        with pytest.raises(ValueError):
            audit.report(invalid, files, check=False)
    for content in (b"", files["review.jsonl"] * 2, files["review.jsonl"].replace(b"null", b'"actor"')):
        path.write_bytes(content)
        with pytest.raises(ValueError):
            audit.report("local", files, check=True)
    path.write_bytes(files["review.jsonl"])
    (folder / "approval.json").write_bytes(b"{}")
    with pytest.raises(ValueError):
        audit.report("local", files, check=True)


def test_cli_denial_does_not_print_local_paths(capsys, monkeypatch):
    def denied(path):
        raise ValueError("private snapshot path")
    monkeypatch.setattr(audit, "audit", denied)
    assert audit.main(["--release", "private"]) == 1
    assert json.loads(capsys.readouterr().out) == {"error": "provider_review_incomplete", "reason": "ValueError"}

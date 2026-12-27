"""Offline Q01 evidence checks with synthetic numbers and private output paths."""
from __future__ import annotations

import base64
import struct

import pytest

from elden_rag.ingest.enemies import DAMAGE_FIELDS, RESIST_FIELDS, project_enemy
from scripts import audit_wiki_bosses as cli
from scripts.wiki_boss_audit import BossInputs, address, check_call, check_values, phase_match, review_bars


pytestmark = pytest.mark.synthetic_contract
MEMBER = "er:npc:11"


def parameter():
    return {"hp": "25", "nameId": "11", "superArmorDurability": "-1",
            **dict.fromkeys(DAMAGE_FIELDS.values(), "1.1"), **dict.fromkeys(RESIST_FIELDS.values(), "999")}


def bar(mid):
    return {"entity_id": 77, "map_id": mid, "name_id": 11, "event_id": 300, "instruction_index": 17,
            "asset_path": mid + ".emevd", "asset_sha256": "event", "argument_call_chain": [],
            "conditions_status": "unreviewed"}


def instance(mid):
    return {"npc_param_id": 22, "entity_id": 77, "map_id": mid, "part": "body", "asset_sha256": "instance"}


def test_equal_asset_and_entity_in_two_map_states_stay_distinct_instances_with_one_base_row():
    maps = ["m61_00_00_00", "m61_00_00_10"]
    param = parameter()
    inputs = BossInputs({"files": {"npc": "npc"}}, {"22": param}, [instance(m) for m in maps],
                        [bar(m) for m in maps], {})
    actors = {MEMBER: {"entity_id": MEMBER, "entity_type": "creature"}}
    stat = project_enemy(param, {"regions": maps}, [], variant_id="npc:22", phase=None)
    refs = {("local_regulation", "NpcParam", "22", "sha256:npc")}
    for mid in maps:
        refs.add(("local_original_game", "MSB", mid + ":77:body", "sha256:instance"))
        refs.add(("local_original_game", "EMEVD", mid + ":300:17", "sha256:event"))
    variants = {(MEMBER, "npc:22"): (stat, refs)}
    rows, gaps = review_bars(inputs, actors, {MEMBER: MEMBER}, variants)
    assert not gaps and len({r["instance"] for r in rows}) == 2
    assert {r["variant"] for r in rows} == {"npc:22"} and {r["type"] for r in rows} == {"creature"}
    refs.remove(("local_original_game", "EMEVD", maps[1] + ":300:17", "sha256:event"))
    with pytest.raises(ValueError, match="reference mismatch"):
        review_bars(inputs, actors, {MEMBER: MEMBER}, variants)


def test_character_and_hidden_members_cannot_borrow_a_monster_stat():
    mid = "m01_00_00_00"
    inputs = BossInputs({"files": {"npc": "npc"}}, {"22": parameter()}, [instance(mid)], [bar(mid)], {})
    actors = {MEMBER: {"entity_id": MEMBER, "entity_type": "character"}}
    result, _ = review_bars(inputs, actors, {MEMBER: MEMBER}, {})
    assert result[0]["status"] == "character_without_enemy_projection"
    hidden, _ = review_bars(inputs, actors, {MEMBER: None}, {})
    assert hidden[0]["status"] == "absent_or_hidden"
    inputs.instances.clear()
    missing, _ = review_bars(inputs, actors, {MEMBER: MEMBER}, {})
    assert missing[0]["status"] == "instance_unresolved"


def test_initialization_requires_exact_argument_offset_origin_and_asset():
    row = bar("m01_00_00_00")
    caller = {"asset_path": "local.emevd", "asset_sha256": "init", "event_id": 0, "instruction_index": 5}
    row["argument_call_chain"] = [caller]
    assets = {row["asset_path"]: "event", caller["asset_path"]: "init"}
    call = {**caller, "parameters": [], "bank": 2000, "instruction_id": 6, "map_id": row["map_id"],
            "arguments": base64.b64encode(struct.pack("<ii", 0, 300)).decode()}
    check_call(row, {address(caller): call}, assets)
    for change in ({"parameters": [{"target": 4}]}, {"map_id": "elsewhere"}, {"bank": 0},
                   {"arguments": base64.b64encode(struct.pack("<ii", 300, 0)).decode()}):
        with pytest.raises(ValueError):
            check_call(row, {address(caller): call | change}, assets)
    with pytest.raises(ValueError):
        check_call(row, {address(caller): call}, assets | {caller["asset_path"]: "drift"})


def test_redirect_requires_distinct_body_and_pool_references_and_a_reviewed_proof():
    mid = "m01_00_00_00"
    native = {(mid, 77): [instance(mid)], (mid, 78): [instance(mid) | {"entity_id": 78, "npc_param_id": 23}]}
    config = {"map_id": mid, "event_id": 300, "bar_index": 17, "body": 78, "health_owner": 77,
              "phase": "boss_phase_1", "proof": [{"bank": 2004, "id": 33, "index": 11, "arguments": [78, 77]}]}
    refs = {("local_original_game", "EMEVD", f"{mid}:300:{i}", "sha256:event") for i in (11, 17)}
    for actor, rid in ((77, 22), (78, 23)):
        refs.add(("local_original_game", "MSB", f"{mid}:{actor}:body", "sha256:instance"))
        refs.add(("local_regulation", "NpcParam", str(rid), "sha256:npc"))
    inputs = BossInputs({"files": {"npc": "npc"}}, {}, [], [], {})
    args = (bar(mid), native, {"phase": config["phase"]}, refs, inputs)
    assert phase_match(config, *args) == ("23", "22")
    with pytest.raises(ValueError, match="redirect"):
        phase_match(config | {"proof": []}, *args)
    refs.remove(("local_original_game", "MSB", mid + ":77:body", "sha256:instance"))
    with pytest.raises(ValueError, match="not referenced"):
        phase_match(config, *args)


def test_base_projection_uses_owner_hp_and_never_promotes_999_to_immunity():
    body = parameter()
    pool = body | {"hp": "42"}
    row = project_enemy(body, {"regions": []}, [], variant_id="npc:22", phase=None)
    with pytest.raises(ValueError):
        check_values(row, body, pool)
    row["hp"] = 42
    check_values(row, body, pool)
    assert row["stance"] is None and row["damage_negation"]["physical"] == -10
    with pytest.raises(ValueError):
        check_values(row | {"cycle": 1}, body, pool)
    row["resistances"]["bleed"] = {"state": "immune", "threshold": None}
    with pytest.raises(ValueError):
        check_values(row, body, pool)


def test_private_report_refuses_replacements_and_drift(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    protected = []
    monkeypatch.setattr(cli, "require_ignored", lambda path, root: protected.append(path))
    cli.report("review", {"status": "review_only"}, check=False)
    assert protected[0].relative_to(tmp_path).as_posix() == "artifacts/rag/wiki-bosses/review.json"
    cli.report("review", {"status": "review_only"}, check=True)
    with pytest.raises(ValueError):
        cli.report("../elsewhere", {}, check=False)
    with pytest.raises(FileExistsError):
        cli.report("review", {}, check=False)
    with pytest.raises(ValueError):
        cli.report("review", {"status": "approved"}, check=True)

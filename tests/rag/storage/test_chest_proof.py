"""Chest method proof requires an exclusive slot and the same object in both exports."""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.storage import chest_proof as proof
from elden_rag.storage import landmark_acquisitions as landmarks


@pytest.fixture
def local(monkeypatch, tmp_path):
    chest = dict(map_id="m10_00_00_00", treasure_part="part", flag="100", item_lot_id="50",
                 is_live_check="1", is_corpse="0", in_chest="1", asset_entity_id="10001")
    obj = landmarks._Treasure(chest["map_id"], "part", (1.0, 0.0, 2.0), 1, 1)
    scenes = {"50": {obj: {1}}}
    lot = {f"lotItemId{i:02}": "0" for i in range(1, 9)}
    lot.update(lotItemId01="42", lotItemNum01="1", lotItemBasePoint01="1000", lotItemCategory01="4",
               getItemFlagId="100")
    lots = {"50": lot}
    flags = [dict(table="map", lot="50", flag="100", item_id="42", slot="1", category="4", num="1")]
    monkeypatch.setattr(landmarks, "_treasures", lambda: scenes)
    for module in (proof, landmarks):
        monkeypatch.setattr(module, "_rows", lambda *_: lots)
        monkeypatch.setattr(module, "_table", lambda _: flags)
    path = tmp_path / "msb_gated_treasures.tsv"
    monkeypatch.setattr(proof, "_GATED", path)

    def pin(*rows):
        lines = ["# fixture", "\t".join(chest), *("\t".join(row[key] for key in chest) for row in rows)]
        raw = "\n".join(lines).encode()
        path.write_bytes(raw)
        monkeypatch.setattr(proof, "_GATED_SHA", sha256(raw).hexdigest())

    pin(chest)
    return SimpleNamespace(gated=chest, pin=pin, obj=obj, scenes=scenes, flags=flags, lots=lots)


@pytest.mark.synthetic_contract
def test_pinned_chest_returns_only_identity_and_rechecks_the_table(local, monkeypatch):
    assert proof.verified_chest_groups() == ({"50": ("er:accessory:42", "100", "1")}, {})
    proof._GATED.write_bytes(proof._GATED.read_bytes() + b"\n")
    assert proof.verified_chest_groups() == ({}, {})
    monkeypatch.setattr(proof, "_GATED", proof._GATED.with_name("missing.tsv"))
    assert proof.verified_chest_groups() == ({}, {})


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("changes", [
    {"in_chest": "0"}, {"in_chest": "2"}, {"is_live_check": "0"}, {"is_corpse": "1"},
    {"is_corpse": ""}, {"map_id": "other"}, {"treasure_part": "other"}, {"flag": "101"},
    {"item_lot_id": "51"},
])
def test_gated_table_must_explicitly_confirm_same_active_chest(local, changes):
    local.pin({**local.gated, **changes})
    assert proof.verified_chest_groups() == ({}, {})


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("sibling", [
    {}, {"flag": "101", "treasure_part": "other"}, {"flag": "101", "item_lot_id": "60"},
    {"treasure_part": "other", "item_lot_id": "60"},
])
def test_repeated_gated_lot_object_or_flag_is_ambiguous(local, sibling):
    local.pin(local.gated, {**local.gated, **sibling})
    assert proof.verified_chest_groups() == ({}, {})


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("changes", [{"disabled": 0}, {"chest": 0}, {"chest": 2}])
def test_local_export_must_independently_identify_a_disabled_chest(local, changes):
    local.scenes["50"] = {replace(local.obj, **changes): {1}}
    assert proof.verified_chest_groups() == ({}, {})


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", ["same_scene", "second_scene", "other_lot"])
def test_local_object_and_lot_must_be_one_to_one(local, change):
    if change == "same_scene":
        local.scenes["50"][local.obj].add(2)
    elif change == "second_scene":
        local.scenes["50"][replace(local.obj, part="other")] = {2}
    else:
        local.scenes["60"] = {local.obj: {2}}
    assert proof.verified_chest_groups() == ({}, {})


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("changes", [
    {"lotItemBasePoint01": "0"}, {"lotItemNum01": "0"}, {"lotItemId01": "43"}, {"lotItemCategory01": "1"},
    {"lotItemId02": "43", "lotItemBasePoint02": "100", "lotItemNum02": "1"},
])
def test_only_one_positive_slot_matching_the_member_and_quantity(local, changes):
    local.lots["50"].update(changes)
    assert proof.verified_chest_groups() == ({}, {})


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("sibling", [None, {"table": "enemy", "lot": "60"}, {"slot": "2", "flag": "101"}])
def test_even_unplaced_siblings_block_an_exclusive_binding(local, sibling):
    if sibling is None:
        local.lots["60"] = {"getItemFlagId": "100"}
    else:
        local.flags.append({**local.flags[0], **sibling})
    assert proof.verified_chest_groups() == ({}, {})


@pytest.fixture
def mirrored_chest(local):
    def prepare(base="m60_47_38_00", variant="m60_47_38_10"):
        rows = [dict(local.gated, map_id=value) for value in (base, variant)]
        scenes = [replace(local.obj, map_id=value) for value in (base, variant)]
        local.pin(*reversed(rows))
        local.scenes["50"] = {scenes[1]: {2}, scenes[0]: {1}}
        return rows, scenes

    return prepare


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("tile", ["m60_47_38", "m61_44_45"])
def test_mirrored_chest_only_proves_a_method_in_either_export_order(local, mirrored_chest, tile):
    rows, scenes = mirrored_chest(tile + "_00", tile + "_10")
    expected = {}, {"50": ("er:accessory:42", "100", "1")}
    assert proof.verified_chest_groups() == expected
    local.pin(*rows)
    local.scenes["50"] = {scenes[0]: {1}, scenes[1]: {2}}
    assert proof.verified_chest_groups() == expected
    assert landmarks._slots() == {}


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("base,variant", [
    ("m10_00_00_00", "m10_00_00_10"), ("m60_47_38_00", "m60_47_39_10"),
    ("m60_47_38_00", "m60_47_38_01"), ("m61_47_38_00", "m60_47_38_10"),
    ("m60_47_38_00", "m60_47_38_00"),
])
def test_different_maps_or_duplicate_scenes_cannot_confirm_a_mirror(mirrored_chest, base, variant):
    mirrored_chest(base, variant)
    assert proof.verified_chest_groups() == ({}, {})


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", [
    "missing_gate", "missing_scene", "extra_gate", "extra_scene", "same_line", "duplicate_line",
    "shared_part", "shared_flag", "wrong_slot", "inactive", "moved", "other_asset", "other_flag", "loose",
])
def test_mirrored_chest_must_be_exclusive_and_identical_in_both_exports(local, mirrored_chest, change):
    (first, second), (base, other) = mirrored_chest()
    objects = local.scenes["50"]
    if change == "missing_gate":
        local.pin(first)
    elif change == "missing_scene":
        objects.pop(other)
    elif change == "extra_gate":
        local.pin(first, second, dict(second, map_id="m60_47_38_20"))
    elif change == "extra_scene":
        objects[replace(other, map_id="m60_47_38_20")] = {3}
    elif change == "same_line":
        objects[other] = objects[base]
    elif change == "duplicate_line":
        objects[other].add(3)
    elif change == "shared_part":
        local.scenes["60"] = {other: {3}}
    elif change == "shared_flag":
        local.flags.append(dict(local.flags[0], lot="60"))
    elif change == "wrong_slot":
        local.lots["50"]["lotItemBasePoint01"] = "0"
    elif change == "inactive":
        objects[replace(other, disabled=0)] = objects.pop(other)
    elif change == "moved":
        objects[replace(other, xyz=(1.0, 0.0, 2.01))] = objects.pop(other)
    elif change == "other_asset":
        local.pin(first, dict(second, asset_entity_id="10002"))
    elif change == "other_flag":
        local.pin(first, dict(second, flag="101"))
    elif change == "loose":
        local.pin(first, dict(second, in_chest="0"))
    assert proof.verified_chest_groups() == ({}, {})
    if change != "missing_scene":
        assert landmarks._slots() == {}


@pytest.mark.private_current
def test_pinned_vanilla_chests_intersect_only_same_slot_in_both_builds():
    from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository

    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla edition")
    slots, mirrored = proof.verified_chest_groups()
    assert len(slots) == 85
    assert slots["1035500900"] == ("er:weapon:2140000", "1035507900", "1")
    assert len(mirrored) == 14
    assert not mirrored.keys() & landmarks._slots().keys()
    expected = {
        "7770162", "7772985", "7772986", "7772987", "7773208", "7773257", "7773258",
        "7773333", "7773334", "7773427", "7773428", "7773429", "7773430", "7774412",
    }
    paired = []
    for reader, layer in ((ReadOnlyRepository, "rag"), (DetailReadOnlyRepository, "detail")):
        with reader.open_current(Path(root) / layer) as repo:
            hits = set()
            copies = set()
            for member, lot, flag, ap, event in repo._ro_conn().execute("""
                SELECT a.entity_id,a.local_param_row_id,a.source_flag_id,a.acquisition_id,b.acquisition_id
                FROM acquisitions a JOIN acquisitions b ON a.build_id=b.build_id AND a.entity_id=b.entity_id
                    AND a.local_param_row_id=b.local_param_row_id AND a.source_flag_id=b.source_flag_id
                WHERE a.build_id=? AND a.acquisition_type='pickup' AND a.acquisition_id LIKE 'er-ap:%'
                    AND b.acquisition_type='chest' AND b.acquisition_id LIKE 'p10-event:chest:%'
            """, (repo.build_id,)):
                if lot in slots:
                    assert slots[lot][:2] == (member, flag)
                    assert event == f"p10-event:chest:{lot}:{lot}:{slots[lot][2]}:{member}"
                    hits.add((member, ap, event))
                if lot in mirrored:
                    assert mirrored[lot] == (member, flag, "1")
                    assert event == f"p10-event:chest:{lot}:{lot}:1:{member}"
                    copies.add((member, ap, event))
            assert len(hits) == 83
            assert len({member for member, _, _ in hits}) == 75
            assert len(copies) == 14 and {ap.split(":")[1] for _, ap, _ in copies} == expected
            paired.append(hits | copies)
    assert paired[0] == paired[1]

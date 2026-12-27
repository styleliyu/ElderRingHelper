"""Synthetic projection boundaries plus an opt-in read of the current local release."""
from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application.map_routes import MapQuery, MapRoute
from elden_rag.application.world_landmarks import WorldLandmark
from elden_rag.domain.entry_detail import MapPosition
from elden_rag.evaluation.map_calibration import Point, Projection
from scripts import _wiki_pickup_sources as source
from scripts import audit_wiki_pickup_projection as audit


MAP = "m30_01_00_00"
ITEM, ALIAS = "er:goods:10", "er:goods:11"
PLACE, GRACE = "er:place:22", "er:place:23"
PRIVATE = "synthetic-local-only"
AID = "er-ap:42:200:er:goods:10"


def _anchor(**changes):
    return {
        "isBasePoint": 1, "srcAreaNo": 30, "srcGridXNo": 1, "srcGridZNo": 0,
        "dstAreaNo": 61, "dstGridXNo": 28, "dstGridZNo": 64,
        **{side + "Pos" + axis: 0 for side in ("src", "dst") for axis in "XYZ"},
        **changes,
    }


@pytest.fixture
def sample(monkeypatch):
    xyz = (70.123456789, 11.0, 42.0)
    point = Point(MAP, xyz)
    position = MapPosition(role="pickup", map_id=MAP, x=xyz[0], y=xyz[1], z=xyz[2], note=PRIVATE, label=PRIVATE)
    controls = [
        source.Control("map_point", "31", Point(MAP, (0, 0, 0)), PLACE, "001", False, False, None),
        source.Control("grace", "32", Point(MAP, (0, 0, 0)), GRACE, "001", True, False, "7"),
    ]
    lot = {f"lotItemCategory{i:02}": "0" for i in range(1, 9)}
    lot.update(lotItemId01="10", lotItemCategory01="1", lotItemBasePoint01="1", lotItemNum01="1",
               getItemFlagId="808")
    obj = dict(map_id=MAP, lot=200, in_chest=0, start_disabled=0, position=dict(zip("xyz", xyz)))
    raw = dict(acquisition_id=AID, entity_id=ITEM, acquisition_type="pickup", local_param_row_id="200",
               source_record_id="42", source_flag_id="808")
    data = source.Evidence(Projection([_anchor()]), [(ITEM, position)], [obj], {"200": lot}, set(), {"7": [MAP]},
                           controls, {"808": [point]}, {("808", "200", ITEM): "1"}, {AID: raw},
                           {(1, "200", "1", ITEM): AID}, {"fixture"})
    items = {ITEM: ITEM, ALIAS: ITEM, PLACE: PLACE, GRACE: PLACE}
    entities = [dict(entity_id=k, entity_type="location" if v == PLACE else "item", name_en=None,
                     name_zh=PRIVATE if v == PLACE else "Synthetic item") for k, v in items.items()]
    repo = SimpleNamespace(iter_catalog_entities=lambda: entities, iter_acquisitions=lambda: [raw],
                           manifest={"options": {"detail_game_version": "1.17.1"}})
    catalog = SimpleNamespace(repository=repo, article_for_member=items.get,
                              member_ids={PLACE: (PLACE, GRACE), ITEM: (ITEM, ALIAS)})
    route = MapRoute(entity_id=ITEM, entity_type="item", route_id="route", member_id=ITEM, source_kind="acquisition",
                     evidence_scope="member", acquisition_id=AID, name=PRIVATE, name_en=None, region="R",
                     precision="text", method="pickup", scope="base", location="in Synthetic place")
    routes = [route, route.model_copy(update=dict(route_id="link", member_id=None, acquisition_id=None,
                                                  source_kind="place_link", evidence_scope="article", place_id=PLACE))]
    pin = WorldLandmark(entity_id=PLACE, entity_type="location", scope="dlc", kind="place", name=PRIVATE,
                        name_en="Synthetic place",
                        region="R", layer="M10", x=128, y=128, route_total=1)
    pins = [pin, pin.model_copy(update={"kind": "item_reference", "entity_id": "er:goods:30", "entity_type": "item"})]
    graces = [SimpleNamespace(entity_id=GRACE, layer="M10", x=128, y=128)]

    def read(self, reader, query):
        if reader is self.graces:
            return graces
        if query == MapQuery():
            return pins
        return [pin] if query.entity_id == ITEM else []

    monkeypatch.setattr(audit.MapReader, "_candidates", lambda *_: routes)
    monkeypatch.setattr(audit.Audit, "_read", read)
    for key in ("_attested", "_item_edge", "_unique_target", "_visible_item"):
        monkeypatch.setattr(audit, key, lambda *_: True)
    return SimpleNamespace(data=data, items=items, pins=pins, graces=graces, routes=routes,
                           run=lambda: audit.Audit(catalog, data).run(review=True))


@pytest.mark.synthetic_contract
def test_distinguishes_existing_article_and_acquisition_grace_from_a_new_pin(sample):
    result = sample.run()
    assert result["runtime_eligible"] is False and result["status"] == "review_only"
    assert result["all"]["raw_control_match"] == result["all"]["projected_control_match"] == 0
    assert result["all"]["same_name_multiple_members"] == 1
    assert result["uncovered"]["layer_supplied"] == 0
    assert result["name_checks"]["candidate_labels"] == {"literal": 1}
    row, = result["review"]
    assert (row["native"], row["geometry"], row["page"]) == ("unique", "one_hop", "M10")
    assert row["place_id"] == PLACE and row["acquisition_id"] == AID
    assert row["method"] == "pickup" and row["route_keys"] == [("route", AID, "pickup")]
    assert [c["row"] for c in result["map_controls"][MAP]] == ["31", "32"]
    nav = result["navigation"]
    assert nav["existing"]["entity_id"]["article_places"] == nav["existing"]["grace"]["rows"] == 1
    assert nav["missing_acquisition"]["acquisitions"] == 1 and nav["missing_including_graces"]["rows"] == 0
    assert not any(s in json.dumps(result) for s in (PRIVATE, "70.123456789", '"x"', "pixel_", "source_refs"))
    sample.graces[0].x += 1
    assert sample.run()["navigation"]["missing_including_graces"]["rows"] == 1
    sample.graces[0].x -= 1
    sample.graces[0].layer = "M00"
    assert sample.run()["navigation"]["missing_including_graces"]["rows"] == 1


@pytest.mark.synthetic_contract
@pytest.mark.parametrize(("damage", "reason"), [
    ("foreign_flag", "non_unique_route"), ("sibling_slot", "flag_slot"), ("two_positions", "flag_site"),
    ("wrong_key", "source_binding"), ("disabled", "disabled_or_unknown"), ("unknown_chest", "disabled_or_unknown"),
    ("wrong_method", "method_disagreement"), ("event", "event_or_reuse"), ("reused", "event_or_reuse"),
    ("two_routes", "non_unique_route"), ("offset", "line_disagreement"),
])
def test_static_evidence_never_borrows_another_slot_or_method(sample, damage, reason):
    data = sample.data
    if damage == "foreign_flag":
        data.acquisitions[AID]["source_flag_id"] = "888"
    elif damage == "sibling_slot":
        data.flag_slots["808", "200", ITEM] = "2"
    elif damage == "two_positions":
        data.flag_positions["808"].append(Point(MAP, (0, 0, 0)))
    elif damage == "wrong_key":
        data.bindings.clear()
    elif damage == "disabled":
        data.treasures[0]["start_disabled"] = 1
    elif damage in ("unknown_chest", "wrong_method"):
        data.treasures[0]["in_chest"] = 2 if damage == "unknown_chest" else 1
    elif damage == "event":
        data.event_lots.add("200")
    elif damage == "reused":
        data.treasures.append(dict(data.treasures[0], position=None))
    elif damage == "two_routes":
        sample.routes.append(sample.routes[0].model_copy(update={"route_id": "second"}))
    else:
        key = "p10-local:pickup:200:200:1:" + ITEM
        data.acquisitions[key] = dict(data.acquisitions.pop(AID), acquisition_id=key,
                                      source_record_id="treasures.jsonl:2")
        sample.routes[0] = sample.routes[0].model_copy(update={"acquisition_id": key})
    result = sample.run()
    row, = result["review"]
    assert reason in row["route_blockers"]
    assert "acquisition_id" not in row and not result["navigation"]["candidates"]["rows"]
    if damage == "offset":
        assert row["line_differences"] == [["missing"]]


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("damage", ["other_owner", "different_grid", "mixed_mask", "unknown_page",
                                    "two_landmarks", "wrong_pin", "wrong_region", "other_link", "wrong_member",
                                    "height_conflict", "no_anchor", "indirect", "world_tile", "missing_place",
                                    "declared_other_page"])
def test_place_nav_requires_an_independent_unambiguous_control_and_visible_link(sample, damage):
    data = sample.data
    point, warp = data.controls
    if damage == "other_owner":
        sample.items[GRACE] = GRACE
    elif damage == "different_grid":
        data.controls[1] = replace(warp, point=Point("m60_28_64_00", (0, 0, 0)))
    elif damage == "mixed_mask":
        data.controls.append(replace(point, row_id="70", mask="100"))
    elif damage == "unknown_page":
        data.controls[0] = replace(point, xml_disabled=True)
    elif damage == "two_landmarks":
        data.controls.append(replace(point, row_id="70"))
    elif damage == "wrong_pin":
        sample.pins[0] = sample.pins[0].model_copy(update={"y": 127})
    elif damage == "wrong_region":
        sample.routes[1] = sample.routes[1].model_copy(update={"region": "elsewhere"})
    elif damage == "other_link":
        sample.routes.append(sample.routes[1].model_copy(update={"method": "chest"}))
    elif damage == "wrong_member":
        sample.items[PLACE] = None
    elif damage == "declared_other_page":
        data.pickups[0] = (ITEM, data.pickups[0][1].model_copy(update={"map_layer": "underground"}))
    elif damage in ("height_conflict", "no_anchor", "indirect"):
        data.projection.by_source[30, 1, 0] = {
            "height_conflict": [_anchor(), _anchor(dstPosY=1)], "no_anchor": [], "indirect": [_anchor(dstAreaNo=12)]
        }[damage]
    elif damage == "world_tile":
        direct = "m61_28_64_00"
        data.pickups[0] = (ITEM, data.pickups[0][1].model_copy(update={"map_id": direct}))
        data.instances["7"] = [direct]
        data.treasures[0]["map_id"] = direct
        data.flag_positions["808"] = [replace(data.flag_positions["808"][0], map_id=direct)]
        data.controls[:] = [replace(c, point=replace(c.point, map_id=direct)) for c in data.controls]
    else:
        data.controls[0] = replace(point, place="er:place:-1")
    result = sample.run()
    assert result["navigation"]["candidates"]["rows"] == 0
    assert result["uncovered"]["acquisitions"] == 1
    if damage == "different_grid":
        assert result["uncovered"]["source_map_mismatches"] == {"m30": 1}
    elif damage == "world_tile":
        assert result["uncovered"]["source"]["m61"]["rows"] == 1
    elif damage == "other_link":
        assert result["uncovered_page_signals"]["outcomes"] == {"multiple_place_links": 1}
    elif damage == "missing_place":
        assert result["map_controls"][MAP][0]["place_member"] is None


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("gate", ["_attested", "_item_edge", "_unique_target", "_visible_item"])
def test_a_literal_title_cannot_restore_unbound_ownership(sample, monkeypatch, gate):
    monkeypatch.setattr(audit, gate, lambda *_: False)
    result = sample.run()
    assert result["navigation"]["candidates"]["rows"] == 0
    assert result["name_checks"]["ownership_rejected"] == 1


@pytest.mark.synthetic_contract
def test_nonconsecutive_ordinals_keep_their_identity_and_blocked_rows_stay_blocked(sample):
    sample.routes[0] = sample.routes[0].model_copy(update={"location": "in Synthetic place (3)"})
    result = sample.run()
    row, = result["review"]
    assert row["number"] == 3 and result["name_checks"]["candidate_labels"] == {"numbered": 1}
    sample.data.event_lots.add("200")
    blocked = sample.run()
    assert blocked["name_checks"]["withheld"] == 1 and blocked["review"][0]["number"] == 3
    assert blocked["name_checks"]["candidate_labels"] == {}
    assert audit._label_check("in Synthetic place north", "Synthetic place") == ("different", None)


@pytest.mark.synthetic_contract
def test_same_article_or_same_position_cannot_correct_a_wrong_member(sample):
    _, position = sample.data.pickups[0]
    sample.data.pickups.extend([(ITEM, position.model_copy(update={"label": "Synthetic item"})), (ALIAS, position)])
    sample.pins[1] = sample.pins[1].model_copy(update={"entity_id": ITEM})
    result = sample.run()
    assert result["covered"]["rows"] == 3 and result["uncovered"]["rows"] == 0
    assert result["covered"]["sites"] == 1 and result["covered"]["member_sites"] == 2
    assert result["covered"]["acquisitions"] == 1 and result["all"]["sibling_copies"] == 1
    alias = result["review"][-1]
    assert alias["native"] == "none" and "acquisition_id" not in alias and "place_id" not in alias


@pytest.mark.synthetic_contract
def test_equal_map_pixels_do_not_merge_heights_or_lend_evidence_between_floors(sample):
    _, pickup = sample.data.pickups[0]
    sample.data.pickups.append((ITEM, pickup.model_copy(update={"y": pickup.y + 10})))
    result = sample.run()
    assert result["all"]["canvas_points"] == 1 and result["all"]["landings"] == 2
    assert result["all"]["sites"] == 2 and result["all"]["native"] == {"unique": 1, "none": 1}
    assert result["navigation"]["candidates"]["rows"] == 1


@pytest.mark.synthetic_contract
def test_duplicate_scene_instances_and_empty_slots_are_not_silently_collapsed(sample):
    sample.data.treasures.append(sample.data.treasures[0].copy())
    assert sample.run()["all"]["native"] == {"multiple": 1}
    sample.data.lots["200"]["lotItemBasePoint01"] = "0"
    assert sample.run()["all"]["native"] == {"none": 1}
    sample.data.lots["200"].update(lotItemBasePoint01="1", lotItemNum01="0")
    assert sample.run()["all"]["native"] == {"none": 1}


@pytest.mark.synthetic_contract
def test_one_based_source_record_is_distinct_from_the_child_lot():
    rows = [dict(acquisition_id="p10-local:pickup:201:202:1:" + ITEM, acquisition_type="pickup",
                 source_record_id="treasures.jsonl:2", local_param_row_id="202")]
    source_rows = [{"lot": 200}, {"lot": 201}, {"lot": 202}]
    assert audit._source_lines(rows, source_rows) == {
        "local_rows": 1, "root_matches": {"-1": 0, "0": 1, "1": 0}, "param_minus_root": {"1": 1},
    }
    rows[0]["source_record_id"] = "treasures.jsonl:1"
    assert audit._source_lines(rows, source_rows)["root_matches"] == {"-1": 0, "0": 0, "1": 1}


@pytest.mark.synthetic_contract
def test_different_version_or_unregistered_source_cannot_attest_a_page():
    row = dict(areaNo="30", gridXNo="1", gridZNo="0", posX="0", posY="0", posZ="0", eventFlagId="9",
               textId1="22", textId3="-1", disableParam_NT="0", dispMask00="0", dispMask01="0", dispMask02="1")
    payload = dict(area_no=30, grid_x=1, grid_z=0, position=dict(x=0, y=0, z=0), disabled=False,
                   event_flag_id=9, text_ids=[22])
    table = "WorldMapPointParam"
    ref = dict(game_version="1.17.1", source_id="local_regulation", table=table, record_id="31",
               visibility="local_only", revision="sha256:abc")

    def controls(**changed):
        records = [("map_point", "31", "er:map_point:31", json.dumps(payload),
                    json.dumps([ref | changed]), "local_only")]
        repo = SimpleNamespace(build_id="test", _ro_conn=lambda: SimpleNamespace(execute=lambda *_: records))
        return list(source._controls(repo, {table: {"31": row}}, {table: "abc"}))

    assert len(controls()) == 1
    for change in (dict(game_version="1.17.0"), dict(source_id="other"), dict(visibility="public_only"),
                   dict(revision="sha256:other"), dict(record_id="30"), dict(withdrawn=True)):
        with pytest.raises(ValueError):
            controls(**change)


@pytest.mark.synthetic_contract
def test_cli_reports_no_private_path_or_partial_output_for_unknown_registry(capsys, tmp_path):
    assert audit.main(["--registry", str(tmp_path / PRIVATE), "--review"]) == 2
    output = capsys.readouterr()
    assert not output.out and PRIVATE not in output.err and str(tmp_path) not in output.err
    assert not list(tmp_path.iterdir())


@pytest.mark.private_current
def test_current_vanilla_pickups_and_visible_navigation_are_reproducible():
    registry = os.environ.get("ELDEN_RAG_PICKUP_REGISTRY")
    if not registry:
        pytest.skip("requires the current private atlas registry and local game evidence")
    result = audit.audit(Path(registry))
    assert "review" not in result and result["runtime_eligible"] is False
    assert result["landmarks"] == {"places": 281, "item_articles": 447, "item_references": 448, "graces": 349}
    all_rows, gap = result["all"], result["uncovered"]
    assert (all_rows["rows"], all_rows["maps"], all_rows["sites"], all_rows["member_sites"]) == (2338, 280, 2032, 2057)
    assert {k: v["rows"] for k, v in all_rows["source"].items()} == {"m60": 858, "m61": 0, "other": 1480}
    assert all_rows["native"] == {"unique": 2306, "multiple": 3, "none": 29}
    assert all_rows["sibling_copies"] == 29 and all_rows["same_name_multiple_members"] == 476
    assert all_rows["source_map_mismatches"] == {"m30": 17, "m31": 19, "m32": 31}
    assert all_rows["raw_control_match"] == all_rows["projected_control_match"] == all_rows["layer_supplied"] == 0
    assert all_rows["projected"]["rows"] == 2093
    assert all_rows["with_page_signal"]["acquisitions"] == 212 and all_rows["shared_sites"] == 25
    assert (gap["rows"], gap["articles"], gap["members"], gap["sites"]) == (159, 126, 127, 158)
    assert gap["routes"] == {"unique": 142, "multiple": 13, "none": 3}
    assert gap["ordinal_deltas"] == {"0": 9, "9": 1}
    assert gap["projected"]["rows"] == 92 and gap["projected_and_bound"]["acquisitions"] == 63
    assert gap["for_review"]["M10"]["acquisitions"] == result["uncovered_page_signals"]["existing_scene_grace"] == 57
    nav = result["navigation"]
    assert nav["candidates"]["acquisitions"] == 50 and nav["candidates"]["places"] == 9
    assert nav["existing"]["entity_id"]["article_places"] == 47 and nav["existing"]["entity_id"]["articles"] == 37
    assert nav["existing"]["acquisition_id"]["rows"] == nav["existing"]["route_id"]["rows"] == 0
    assert nav["missing_including_graces"]["rows"] == nav["missing_article"]["rows"] == 0
    assert result["name_checks"]["candidate_labels"] == {"literal": 44, "numbered": 6}
    assert result["source_lines"]["root_matches"] == {"-1": 0, "0": 97, "1": 0}
    assert result["uncovered_page_signals"]["outcomes"] == {
        "unique_place": 50, "multiple_place_links": 3, "missing_matching_map_label": 4,
    }

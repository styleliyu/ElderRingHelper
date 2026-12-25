"""Geography evidence can supply a clue without inventing a route."""
from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace

import pytest

from elden_rag.application.entry_detail_service import EntryDetailService


def _source(source_id):
    return {"source_id": source_id, "kind": "fact", "license": "local-only"}


def _fixture():
    entity = {"entity_id": "er:goods:55", "entity_type": "item", "subcategory": "item",
              "name_zh": "样本", "name_en": "Fixture", "build_id": "current",
              "source_refs": [_source("item-source")]}
    row = {"acquisition_id": "filtered", "acquisition_type": "unknown", "entity_id": entity["entity_id"],
           "source_refs": [_source("local_regulation")], "build_id": "current", "is_repeatable": True}
    response = SimpleNamespace(build_id="current", status="found", entity=entity, acquisitions=[row],
                               aliases=[], facts=[], evidence=[], stats=[], relations=[], related_entities=[])
    place = {"entity_id": "er:place:1", "entity_type": "location", "name_zh": "试炼洞",
             "name_en": "Trial Cave", "build_id": "current"}
    link = {"entity_id": place["entity_id"], "name": place["name_zh"], "relation": "location",
            "note": "场景事件奖励；触发条件参见获取方式"}
    geo = {"availability": "partial", "kind": "geography", "context": {},
           "source_refs": [_source("local_original_game_geography")],
           "data": {"coverage_note": "fixture", "links": [link]}}
    repository = SimpleNamespace(
        public_only=False, build_id="current", manifest={"manifest_sha256": "a" * 64},
        get_entity=lambda eid: place if eid == place["entity_id"] else None,
        enrichments_for_entity=lambda eid: [geo] if eid == entity["entity_id"] else [],
    )
    service = SimpleNamespace(build_id="current", profile="local-full", repository=repository,
                              serving_dataset_id="eldenring", get_entity=lambda _: response)
    return service, response, geo, place


def _sections(service):
    detail = EntryDetailService(service).get_detail("er:goods:55")
    return {s.kind: s for s in detail.sections}


def _marked(geo):
    geo["source_refs"] = [_source("vanilla_verified_marker")]
    geo["data"] = {
        "coverage_note": "动态出现条件参见获取方式。",
        "map_images": [{"data_uri": "data:image/webp;base64,AAAA", "caption": "动态条件参见获取方式。", "alt": "fixture"}],
        "positions": [dict(role=role, label="样本", map_id="m60_40_40_00", x=1, y=2, z=3, note="verified")
                      for role in ("pickup", "reference")],
    }


def test_display_partial_bilingual_event_hint_separately_from_filtered_route():
    service, response, geo, _ = _fixture()
    original = deepcopy(geo)
    result = _sections(service)
    clue = result["acquisition"]
    assert clue.availability == "partial"
    record, = clue.data.records
    assert record.acquisition_type == "unknown"
    assert "试炼洞" in record.location_zh and "触发条件未确认" in record.location_zh
    assert "Trial Cave" in record.location and "unconfirmed" in record.location
    assert record.acquisition_id is record.source_entity_id is record.requirements is record.is_repeatable is None
    assert record.source_refs == clue.source_refs == result["geography"].source_refs
    assert "参见获取方式" not in result["geography"].data.links[0].note
    assert geo == original and "location" not in response.acquisitions[0]


def test_pickup_marker_requires_a_renderable_map_and_does_not_expose_coordinates():
    service, response, geo, _ = _fixture()
    response.acquisitions[0]["acquisition_type"] = "pickup"
    _marked(geo)
    sections = _sections(service)
    clue = sections["acquisition"]
    assert clue.availability == "partial"
    record, = clue.data.records
    assert "地图" in record.location_zh and "map" in record.location.lower()
    assert "m60_" not in clue.model_dump_json()
    assert "AAAA" not in clue.model_dump_json()
    assert not record.acquisition_id and not record.is_repeatable
    assert "参见获取方式" not in sections["geography"].model_dump_json()


@pytest.mark.parametrize("reason", [
    "mod", "unbound", "restricted", "foreign_source", "foreign_place", "stale_place", "unreachable",
    "different_name", "wrong_kind", "ambiguous", "foreign_row", "stale_row", "more_routes", "no_routes",
    "merchant", "missing_map", "reference_only", "ambiguous_marker", "different_marker", "foreign_place_name",
    "unbound_route", "mixed_source", "mismatched_map", "ambiguous_map", "foreign_marker_source", "reused_place",
])
def test_clues_fail_closed_on_ambiguity_inapplicable_or_foreign_evidence(reason):
    service, response, geo, place = _fixture()
    if reason == "mod":
        service.serving_dataset_id = "the-hollow-throne"
    elif reason == "unbound":
        service.serving_dataset_id = None
    elif reason == "restricted":
        service.repository.public_only = True
    elif reason == "foreign_source":
        geo["source_refs"].append(_source("unreviewed"))
    elif reason == "foreign_place":
        place["entity_type"] = "character"
    elif reason == "stale_place":
        place["build_id"] = "different"
    elif reason == "unreachable":
        service.repository.get_entity = lambda _: None
    elif reason == "different_name":
        place["name_zh"] = "新角色"
    elif reason == "wrong_kind":
        geo["data"]["links"][0]["relation"] = "contains"
    elif reason == "ambiguous":
        geo["data"]["links"].append({**geo["data"]["links"][0], "entity_id": "er:place:2"})
    elif reason == "foreign_row":
        response.acquisitions[0]["entity_id"] = "er:goods:66"
    elif reason == "stale_row":
        response.acquisitions[0]["build_id"] = "different"
    elif reason == "more_routes":
        response.acquisitions.append({**response.acquisitions[0], "acquisition_id": "other"})
    elif reason == "no_routes":
        response.acquisitions.clear()
    elif reason == "merchant":
        response.acquisitions[0]["acquisition_type"] = "merchant"
    elif reason == "foreign_place_name":
        place["name_en"] = "ShopLineupParam#99"
    elif reason == "unbound_route":
        response.acquisitions[0]["source_refs"] = [_source("unverified")]
    elif reason == "mixed_source":
        response.acquisitions[0]["source_refs"].append(_source("mod"))
    elif reason == "reused_place":
        service.repository.get_entity = lambda _: {**place, "entity_id": "er:place:2"}
    else:
        _marked(geo)
        response.acquisitions[0]["acquisition_type"] = "pickup"
        if reason == "missing_map":
            geo["data"]["map_images"].clear()
        if reason == "reference_only":
            geo["data"]["positions"].pop(0)
        if reason == "ambiguous_marker":
            geo["data"]["positions"].append({**geo["data"]["positions"][0], "x": 19})
        if reason == "different_marker":
            geo["data"]["positions"][0]["label"] = "别的东西"
        if reason == "mismatched_map":
            geo["data"]["positions"][1]["map_id"] = "m61_40_40_00"
        if reason == "ambiguous_map":
            geo["data"]["map_images"] *= 2
        if reason == "foreign_marker_source":
            geo["source_refs"] = [_source("mod")]
    section = _sections(service)["acquisition"]
    assert section.availability == "no_data" and not section.data


def test_existing_actionable_route_wins():
    service, response, _, _ = _fixture()
    response.acquisitions[0]["location"] = "Known place"
    service.repository.get_entity = lambda _: pytest.fail("unrelated geography lookup")
    section = _sections(service)["acquisition"]
    assert section.availability == "available"
    record, = section.data.records
    assert record.acquisition_id == "filtered"
    assert record.location == "Known place"

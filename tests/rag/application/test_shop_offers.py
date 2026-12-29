"""A merchant location and its own recorded price can describe one offer."""
from __future__ import annotations

from copy import deepcopy

import pytest

from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.shop_offers import shop_counterparts
from elden_rag.storage.local_repairs import use_repairs
from elden_rag.storage.map_routes import acquisition_evidence, route_acquisitions
from tests.rag.interfaces.test_map_routes_current import current_vanilla


def _pair():
    def ref(source, version=None):
        return dict(source_id=source, kind="fact", revision="test", license="synthetic",
                    usage_restrictions="local", game_version=version)

    located = dict(
        acquisition_type="merchant", acquisition_id="er-ap:42:10:er:goods:1",
        build_id="test", entity_id="er:goods:1", local_param_row_id="10", source_record_id="42",
        region="Lake", location="Stall", source_entity_id=None, earliest_stage=None, is_repeatable=None,
        requirements=[dict(currency="runes", quantity=25, evidence_id="ShopLineupParam:10:value")],
        prerequisites=None, source_refs=[ref("local_regulation", "1.17.1"), ref("p10_archipelago_vanilla_tables"),
                                          ref("er_archipelago_locations")],
    )
    bare = deepcopy(located)
    bare.update(acquisition_id="p10-shop:10:er:goods:1", region=None, location=None, source_record_id="shop_rows.tsv:3")
    bare["source_refs"].pop()
    return located, bare


@pytest.mark.synthetic_contract
def test_pairing_is_order_independent_and_preserves_all_source_fields():
    located, bare = _pair()
    bare["source_refs"].reverse()
    bare["source_tags"] = ["audit:prerequisites_sanitized"]
    rows = [bare, located]
    original = deepcopy(rows)
    expected = {bare["acquisition_id"]: located["acquisition_id"]}
    assert shop_counterparts(iter(rows)) == shop_counterparts(reversed(rows)) == expected
    assert rows == original
    assert not shop_counterparts([bare])
    assert not shop_counterparts([located])
    assert not shop_counterparts([bare, bare, located])
    another = {**located, "acquisition_id": "er-ap:43:10:er:goods:1", "source_record_id": "43"}
    assert not shop_counterparts([located, bare, another])


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", [
    dict(entity_id="er:goods:2"), dict(acquisition_id="p10-shop:10:er:goods:2"), dict(local_param_row_id="11"),
    dict(acquisition_id="p10-shop:11:er:goods:1", local_param_row_id="11"), dict(source_record_id=None),
    dict(acquisition_type="remembrance_exchange"), dict(build_id="before"), dict(game_version="1.17.1"),
    dict(location_zh="另一处"), dict(region="Lake"), dict(source_entity_id="er:npc:99"), dict(earliest_stage="late"),
    dict(is_repeatable=True), dict(prerequisites=[dict(flag=1)]), dict(requirements=None), dict(withdrawn=True),
])
def test_incompatible_identity_terms_or_location_keeps_both_rows(change):
    located, bare = _pair()
    assert not shop_counterparts([located, {**bare, **change}])


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", [
    "price", "slot", "currency", "unpriced", "record", "unlocated", "missing", "duplicate", "table", "revision",
    "empty_revision", "version", "revoked", "types",
])
def test_even_matching_ids_require_consistent_slot_payment_and_raw_evidence(change):
    located, bare = _pair()
    price = bare["requirements"][0]
    regulation, table = bare["source_refs"]
    if change == "price":
        price["quantity"] = 40
    elif change == "slot":
        price["evidence_id"] = located["requirements"][0]["evidence_id"] = "ShopLineupParam:11:value"
    elif change == "currency":
        price["currency"] = "item"
    elif change == "unpriced":
        bare["requirements"] = located["requirements"] = None
    elif change == "record":
        located["source_record_id"] = "43"
    elif change == "unlocated":
        located.update(location=" ", region=None)
    elif change == "missing":
        bare["source_refs"].remove(regulation)
    elif change == "duplicate":
        bare["source_refs"].append(regulation)
    elif change == "table":
        table["revision"] = "other"
    elif change == "revision":
        regulation["revision"] = "other"
    elif change == "empty_revision":
        regulation["revision"] = located["source_refs"][0]["revision"] = ""
    elif change == "version":
        regulation["game_version"] = "exe 2.7.1.0; Steam build 25080141"
    elif change == "revoked":
        regulation["revoked"] = True
    elif change == "types":
        bare["is_repeatable"], located["is_repeatable"] = 0, False
    assert not shop_counterparts([bare, located])


@pytest.mark.private_current
def test_current_vanilla_distinct_shop_offers(current_vanilla):
    state = current_vanilla.app.state
    repo = state.catalog_service.repository
    with use_repairs((repo, state.repair_pair)):
        rows = [row for row in route_acquisitions(repo)
                if row["acquisition_type"] == "merchant" and acquisition_evidence(row)]
    offers = shop_counterparts(rows)
    assert len(rows) == 940
    assert len(offers) == len(set(offers.values())) == 401
    assert offers["p10-shop:100501:er:goods:8500"] == "er-ap:7770013:100501:er:goods:8500"
    assert "p10-shop:101879:er:goods:8500" not in offers
    indexed = {row["acquisition_id"]: row for row in rows}
    assert sum(indexed[key]["verification_status"] == "pending_region" for key in offers.values()) == 93
    detail = EntryDetailService(state.detail_projection_service)
    terms = {"source_entity_id", "earliest_stage", "is_repeatable", "game_version", "prerequisites", "requirements"}
    for bare, located in offers.items():
        assert indexed[bare]["entity_id"] == indexed[located]["entity_id"]
        assert indexed[bare]["local_param_row_id"] == indexed[located]["local_param_row_id"]
        assert indexed[bare]["requirements"] == indexed[located]["requirements"]
        first, second = (detail.project_acquisition(indexed[key]) for key in (bare, located))
        assert first and second and not (first.region or first.location) and (second.region or second.location)
        assert first.model_dump(include=terms) == second.model_dump(include=terms)

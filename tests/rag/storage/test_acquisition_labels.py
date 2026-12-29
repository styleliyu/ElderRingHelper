"""A private translation can describe a clue without supplying a new fact or position."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
import re

import pytest

from elden_rag.domain.acquisition import _LANDMARK_FIELDS, _landmark_fingerprint
from elden_rag.storage import acquisition_labels as labels
from elden_rag.storage.local_repairs import use_repairs
from elden_rag.storage.map_routes import route_acquisitions
from tests.rag.interfaces.test_map_routes_current import _get, current_vanilla
from tests.rag.storage.test_acquisition_quarantine import HIDDEN as WITHDRAWN_PICKUPS, KEPT as PICKUP_CONTROLS


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("suffix", [" (region unconfirmed) (2)", " (2) (region unconfirmed)"])
def test_local_wording_keeps_ambiguity_and_requires_the_complete_original(monkeypatch, tmp_path, suffix):
    path = tmp_path / "labels.json"
    monkeypatch.setattr(labels, "LABELS", path)
    monkeypatch.setattr(labels, "_LANDMARK_BUILDS", ("fixture",))
    key = "er-ap:1:2:er:goods:3"
    row = dict.fromkeys(_LANDMARK_FIELDS)
    row.update(acquisition_id=key, entity_id="er:goods:3", acquisition_type="pickup", build_id="fixture",
               location="near a tree" + suffix, source_refs=[{"source_id": "example", "revision": "1"}])
    group = {"zh": "树旁", "records": {key: _landmark_fingerprint(row)}}

    def pin(**options):
        raw = json.dumps({**labels._PROFILE, "labels": [group], **options}).encode()
        path.write_bytes(raw)
        monkeypatch.setattr(labels, "_SHA", sha256(raw).hexdigest())
        return labels.read_location_labels()

    lookup = pin()
    assert labels.localized_clue(lookup, row) == "树旁（第 2 处）（区域待确认）"
    drop = dict(row, acquisition_type="enemy_drop", source_refs=[*row["source_refs"], {"source_id": "slots"}])
    corrected = labels.labels_for_methods({key: (row, drop)})
    assert labels.localized_clue(corrected, drop) == labels.localized_clue(lookup, row)
    assert not labels.localized_clue(corrected, row)
    assert not labels.localized_clue(corrected, dict(drop, source_refs=row["source_refs"]))
    for field in ("location", "entity_id", "region", "source_flag_id", "acquisition_id", "build_id"):
        assert labels.labels_for_methods({key: (row, dict(drop, **{field: "other"}))}) == lookup
    for change in (
        {"build_id": "other"}, {"entity_id": "other"}, {"member_id": "other"}, {"acquisition_id": "other"},
        {"acquisition_type": "chest"}, {"region": "elsewhere"}, {"location": "near a tree"},
        {"source_flag_id": "1"}, {"source_refs": [{"source_id": "example", "revision": "2"}]},
    ):
        assert labels.localized_clue(lookup, dict(row, **change)) is None
    assert not labels.localized_clue(lookup, {"acquisition_id": key, "location": row["location"]})
    path.write_bytes(b"{}")
    assert not labels.read_location_labels()
    assert not pin(dataset="another")
    assert not pin(visibility="public")
    assert not pin(labels=[group, group])
    assert not pin(labels=[dict(group, zh="")])


@pytest.mark.private_current
def test_same_local_map_and_article_text_only_changes_the_label(current_vanilla):
    state = current_vanilla.app.state
    pair, catalog = state.repair_pair, state.catalog_service
    rag, detail = pair.search, pair.detail
    plan = pair.for_repository(detail)
    lookup = plan.location_labels
    assert len(lookup) == 323 and lookup == pair.for_repository(rag).location_labels
    pickup_ids = WITHDRAWN_PICKUPS | PICKUP_CONTROLS
    assert lookup.keys().isdisjoint(pickup_ids)
    assert not pair.public_omissions.location_labels

    def read():
        return {r.route_id: r for r in state.map_reader._candidates(catalog, detail, {})}

    with use_repairs((detail, replace(plan, location_labels={}))):
        before = read()
    with use_repairs((rag, pair), (detail, pair)):
        after = read()
        assert after.keys() == before.keys() and len(after) == 8108
        # Both projections keep the independent APs and both located chests, even on shared slots.
        retained = {
            "er-ap:7772748:1039530050:er:goods:4660": "pickup",
            "er-ap:7771862:20010480:er:goods:2003310": "pickup",
            "p10-event:chest:2049430500:2049430500:1:er:goods:2003310": "chest",
            "p10-event:chest:2049430500:2049430501:1:er:goods:10106": "chest",
        }
        for routes in (before, after):
            focused = [r for r in routes.values() if r.acquisition_id in pickup_ids]
            assert len(focused) == len(retained)
            assert {r.acquisition_id: r.method for r in focused} == retained
            for route in focused:
                assert route.source_kind == "acquisition" and route.evidence_scope == "member"
                assert route.entity_id == route.member_id and route.acquisition_id.endswith(":" + route.member_id)
        changed = {r.acquisition_id: r for key, r in after.items() if r != before[key]}
        assert changed.keys() == lookup.keys()
        assert len({r.entity_id for r in changed.values()}) == 163
        assert Counter(r.method for r in changed.values()) == {
            "pickup": 154, "boss_reward": 144, "merchant": 13, "enemy_drop": 10, "chest": 2,
        }
        assert sum(bool(r.grace_refs) for r in changed.values()) == 56
        assert sum("区域待确认" in r.location_zh for r in changed.values()) == 81
        assert sum(bool(re.search(r"（第 \d+ 处）", r.location_zh)) for r in changed.values()) == 62
        for route in changed.values():
            assert route.precision == "text" and route.location and not route.place_id
            assert before[route.route_id] == route.model_copy(update={"location_zh": None})
            assert ("区域待确认" in route.location_zh) == (route.region_status == "unconfirmed")
        originals = {row["acquisition_id"]: row for row in route_acquisitions(detail)
                     if row["acquisition_id"] in changed}
        members = {r.member_id for r in changed.values()}
        peers = {r["acquisition_id"]: r for group in rag.acquisitions_for_entities(members).values()
                 for r in group if r["acquisition_id"] in changed}
        assert peers.keys() == originals.keys() == changed.keys()
        for key, route in changed.items():
            for row in (originals[key], peers[key]):
                assert labels.localized_clue(lookup, row) == route.location_zh
    records = {}
    for member in {r.entity_id for r in changed.values()}:
        result = current_vanilla.get(f"/v1/entries/{member}/detail", params={"include": "acquisition"})
        assert result.status_code == 200
        section, = (s for s in result.json()["sections"] if s["kind"] == "acquisition")
        for item in section["data"]["records"]:
            if item["acquisition_id"] in changed:
                records[item["acquisition_id"]] = item
    assert records.keys() == changed.keys()
    for key, route in changed.items():
        assert records[key]["location_zh"] == route.location_zh
        assert records[key]["location"].endswith(route.location)


@pytest.mark.private_current
def test_missing_labels_restore_the_original_without_losing_the_chest_proof(current_vanilla, monkeypatch, tmp_path):
    def read():
        data = _get(current_vanilla, "routes", acquisition_id="er-ap:7772449:41020320:er:goods:2008006")
        row, = data["items"]
        assert row["method"] == "chest"
        return row

    localized = read()
    assert localized["location_zh"]
    with monkeypatch.context() as patch:
        patch.setattr(labels, "LABELS", tmp_path / "missing.json")
        assert read() == dict(localized, location_zh=None)
    assert read() == localized

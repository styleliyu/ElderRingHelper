"""Verify the local method projection against the immutable pair and the recorded lots."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy

import pytest

from elden_rag.storage import acquisition_methods as methods
from elden_rag.storage.local_repairs import active_repairs, dialogue_grant, use_repairs
from tests.rag.interfaces.test_map_routes_current import current_vanilla


@pytest.mark.private_current
def test_methods_keep_original_ids_and_local_provenance_across_both_readers(current_vanilla):
    state = current_vanilla.app.state
    rag, detail, pair = state.search_service.repository, state.catalog_service.repository, state.repair_pair
    ids = set(pair.for_repository(rag).method_updates)
    assert len(ids) == 122
    before = {db: db.get_evidence_many(ids) for db in (rag, detail)}
    for db, raw in before.items():
        assert raw.keys() == ids
        assert all(item["acquisition_type"] == "pickup" for item in raw.values())
        assert not any(dialogue_grant(db, row) for row in raw.values())
    with use_repairs((rag, pair), (detail, pair)):
        for db in (rag, detail):
            plan = active_repairs(db)
            assert plan.method_updates.keys() == ids
            assert not ids.intersection(plan.excluded | plan.by_id.keys())
            many = db.get_evidence_many(ids)
            owners = {row["entity_id"] for row in many.values()}
            assert len(owners) == 114
            details = {
                row["acquisition_id"]: row for group in db.acquisitions_for_entities(owners).values()
                for row in group
            }
            assert Counter(row["acquisition_type"] for row in many.values()) == {
                "chest": 97, "quest_reward": 6, "enemy_drop": 19,
            }
            for key in ids:
                updated = details[key]
                assert db.get_evidence(key) == many[key] == dict(updated, evidence_type="acquisition")
                assert dict(plan.original(updated), evidence_type="acquisition") == before[db][key]
                assert dialogue_grant(db, updated) == (updated["acquisition_type"] == "quest_reward")
                assert not dialogue_grant(db, {**updated, "source_flag_id": "0"})
                refs = updated["source_refs"]
                assert refs[:2] == before[db][key]["source_refs"]
                proof = {"chest": [methods._GATED_SOURCE], "quest_reward": [methods._DIALOGUE], "enemy_drop": []}
                assert [methods._digest(ref) for ref in refs[2:]] == [*proof[updated["acquisition_type"]], methods._SLOTS]
                assert methods._LOT_SOURCE in {methods._digest(ref) for ref in refs[:2]}
                assert before[db][key] == dict(
                    updated, acquisition_type="pickup", source_refs=refs[:2], evidence_type="acquisition",
                )
            sample = next(iter(ids))
            details[sample]["source_refs"].clear()
            assert db.get_evidence(sample) == many[sample]
        with use_repairs():
            assert rag.get_evidence_many(ids) == before[rag]
    assert all(db.get_evidence_many(ids) == saved for db, saved in before.items())


@pytest.mark.private_current
def test_mismatched_methods_cannot_supply_a_new_route_or_supplement(current_vanilla, monkeypatch):
    state = current_vanilla.app.state
    repo, other = state.search_service.repository, state.catalog_service.repository
    registered = methods._registered(repo._ro_conn(), repo.build_id)
    lot = "104700"
    member, flag, slot, ap_id, source, path = methods.verified_dialogue_slots()[lot]
    grant = methods._Grant(member, flag, slot, "quest_reward", source, ap_id, path)
    grants = {lot: grant}
    ap, event = methods._load(repo, grants)[lot]
    assert methods._project(lot, grant, ap, event, registered)
    assert not methods._project(lot, grant, ap, event, registered - {methods._DIALOGUE})
    for field, value in (
        ("acquisition_type", "enemy_drop"), ("source_record_id", "1"), ("source_flag_id", "1"),
        ("entity_id", "er:goods:1032"), ("local_param_row_id", "1"), ("source_refs", []),
        ("acquisition_id", "er-ap:7770624:104701:er:accessory:1032"),
    ):
        assert not methods._project(lot, grant, {**ap, field: value}, event, registered)
        assert not methods._project(lot, grant, ap, {**event, field: value}, registered)
    assert not methods._project(lot, grant, ap, {**event, "source_tags": []}, registered)
    assert not methods._project(lot, grant, {**ap, "requirements": {"cost": 1}}, event, registered)
    revoked = deepcopy(event)
    revoked["source_refs"][1]["withdrawn"] = True
    assert not methods._project(lot, grant, ap, revoked, registered)
    peer = methods._load(other, grants)[lot]
    assert len(peer) == 2
    for wrong in ([], peer[:1], [*peer, peer[1]], [dict(peer[0], region=None), peer[1]]):
        def load(db, selection):
            assert selection == grants
            return {lot: [ap, event] if db is repo else wrong}

        monkeypatch.setattr(methods, "_load", load)
        assert not methods._paired(repo, other, grants, registered)

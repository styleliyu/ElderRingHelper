"""Request isolation and member-specific provenance for local Q01 details."""
from __future__ import annotations

from copy import deepcopy
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from elden_rag.application.boss_encounters import attach_encounters, encounter_candidate
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.config import Profile
from elden_rag.domain.entry_detail import EntryDetail, EntryDetailRequest
from elden_rag.interfaces.api import create_app


pytestmark = pytest.mark.synthetic_contract
ARTICLE, FIRST, SECOND = "er:npc:1", "er:npc:2", "er:npc:3"
LOCAL, BUILD = "1.17.1", "detail"


def reference(table, key):
    return {"source_id": "local_regulation" if table == "NpcParam" else "local_original_game",
            "table": table, "record_id": key, "revision": "sha256:" + "a" * 64,
            "game_version": LOCAL, "visibility": "local_only"}


def record(member, *, phase=None):
    refs = [reference("NpcParam", "12"), reference("MSB", "m01_02_00_00:40:c1_100"),
            reference("EMEVD", "m01_02_00_00:5:9")]
    row = {"variant_id": "phase:" + member if phase else "npc:12", "phase": phase,
           "cycle": None, "multiplayer": None, "hp": 200, "stance": None, "value_scope": "npc_base",
           "resistances": {"bleed": {"state": "known", "threshold": 999}},
           "damage_negation": {"fire": 0, "holy": -12}, "source_refs": deepcopy(refs),
           "limitations": ["cycle_unverified", "multiplayer_unverified", "immunity_unverified"]}
    if phase:
        for item in row["source_refs"]:
            del item["visibility"]
    return {"build_id": BUILD, "entity_id": member, "detail_kind": "boss", "source_refs": refs,
            "game_version": LOCAL, "context": "pve", "visibility": "local_only",
            "computed": {"formula_version": "p10-enemy-v1",
                         "enemy": {"schema_version": "p10-enemy-v1", "rows": [row]}}}


def fixture(records):
    members = {
        row["entity_id"]: {"entity_id": row["entity_id"], "entity_type": row["detail_kind"], "build_id": BUILD,
                           "name_zh": "守门人", "name_en": "Guard", "is_dlc": row["entity_id"] == SECOND}
        for row in records
    }
    batches = []

    def batch(ids):
        batches.append(ids)
        return {k: v for k, v in members.items() if k in ids}

    repo = SimpleNamespace(
        verified_database_identity=(1, 2, 3, 4), public_only=False, is_mod_guide=False, build_id=BUILD,
        detail_records_for_entity=lambda _: records, get_entities_many=batch, iter_acquisitions=lambda: (),
        _ro_conn=lambda: None, manifest={"database_sha256": "a" * 64,
            "options": {"detail_game_version": LOCAL,
                        "entry_content": {"version": "entry-content-build-v1", "enrichments": "e" * 64}},
            "rag_baseline": {"build_id": "rag", "database_sha256": "b" * 64}},
    )
    catalog = SimpleNamespace(repository=repo, build_id=BUILD, member_ids={ARTICLE: tuple(members)},
                              article_for_member=lambda key: ARTICLE if key in {ARTICLE, *members} else None)
    service = SimpleNamespace(repository=repo, build_id=BUILD, profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring")
    return catalog, service, members, batches


def view(service):
    section = EntryDetailService(service)._enemy_section(EntryDetailRequest(entity_id=ARTICLE, context="pve"))
    return EntryDetail(
        build_id=BUILD, profile="local-full",
        entry={"entity_id": ARTICLE, "name_zh": "人物", "entity_type": "character",
               "subcategory": "character", "detail_kind": "character"},
        sections=(section,), links={"self": "detail", "legacy_entity": "legacy"},
    )


def test_member_carries_distinct_record_through_aggregation_even_for_identical_parameter_ids():
    catalog, service, _, batches = fixture([record(FIRST), record(SECOND)])
    detail = view(service)
    assert "encounter" not in detail.model_dump_json() and FIRST not in detail.model_dump_json()
    rows = attach_encounters(detail, catalog).sections[0].data.stats
    assert [r.variant_id for r in rows] == ["npc:12", "npc:12"]
    assert [r.encounter.member_id for r in rows] == [FIRST, SECOND]
    assert [r.encounter.is_dlc for r in rows] == [False, True] and batches == [[FIRST, SECOND]]
    assert "encounter" not in detail.model_dump_json()


def test_shared_and_specific_stats_for_different_members_never_collapse():
    _, service, _, _ = fixture([record(FIRST) | {"context": "shared"}, record(SECOND)])
    rows = view(service).sections[0].data.stats
    assert len(rows) == 2 and sum(r._local_encounter is not None for r in rows) == 1


def test_reviewed_phase_keeps_parent_visibility_and_does_not_count_body_and_hp_as_two_battles():
    phase = record(FIRST, phase="boss_phase_1")
    phase["source_refs"].append(reference("MSB", "m01_02_00_00:41:c2_000"))
    row = phase["computed"]["enemy"]["rows"][0]
    row["source_refs"].append(deepcopy(phase["source_refs"][-1]))
    proof = encounter_candidate(phase, row, BUILD)
    assert proof.basis == "phase_record" and proof.instance_count is None
    phase["source_refs"][0]["visibility"] = "public_only"
    assert encounter_candidate(phase, row, BUILD) is None


@pytest.mark.parametrize("failure", [
    "wrong_param", "missing_event", "source_hash", "unregistered_record_ref", "other_scope",
    "other_build", "other_game", "opinion", "wrong_reference_version", "wrong_context", "other_kind", "cycle",
])
def test_incomplete_or_unrelated_records_keep_original_values_without_annotations(failure):
    raw = record(FIRST)
    row = raw["computed"]["enemy"]["rows"][0]
    if failure == "wrong_param":
        row["variant_id"] = "npc:13"
    elif failure == "missing_event":
        row["source_refs"].pop()
    elif failure == "unregistered_record_ref":
        raw["source_refs"].pop(1)
    elif failure == "cycle":
        row["cycle"] = 3
    elif failure in ("opinion", "wrong_reference_version", "source_hash"):
        change = {"opinion": {"kind": "opinion"}, "wrong_reference_version": {"game_version": "1.12"},
                  "source_hash": {"revision": "bad"}}[failure]
        row["source_refs"][0].update(change)
        raw["source_refs"][0].update(change)
    else:
        raw.update({"other_scope": {"visibility": "public_only"}, "other_build": {"build_id": "other"},
                    "other_game": {"game_version": "1.14"}, "other_kind": {"detail_kind": "character"},
                    "wrong_context": {"context": "shared"}}[failure])
    assert encounter_candidate(raw, row, BUILD) is None


@pytest.mark.parametrize("failure", ["wrong_article", "hidden_member", "type", "stale_build", "form", "public"])
def test_member_must_be_a_visible_matching_actor_on_this_article(failure):
    catalog, service, members, _ = fixture([record(FIRST)])
    detail = view(service)
    if failure == "wrong_article":
        catalog.article_for_member = lambda key: key
    elif failure == "hidden_member":
        catalog.member_ids.clear()
    elif failure == "public":
        catalog.repository.public_only = True
    else:
        members[FIRST].update({"type": {"entity_type": "item"}, "stale_build": {"build_id": "other"},
                               "form": {"form_id": "other"}}[failure])
    stat, = attach_encounters(detail, catalog).sections[0].data.stats
    assert stat.encounter is None and stat.resistances["bleed"].threshold == 999


def test_route_needs_an_authorized_same_version_local_pair(tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("ELDEN_RAG_DATASETS_CONFIG", raising=False)
    pins = tmp_path / "config/rag/catalog-release.json"
    pins.parent.mkdir(parents=True)
    spec = {"detail": [BUILD, "a" * 64], "rag": ["rag", "b" * 64]}
    pins.write_text(json.dumps({"player-v5": {"eldenring": spec}}), encoding="utf-8")
    app = create_app(facade=KnowledgeFacade(), project_root=tmp_path, detail_enabled=True, mcp_enabled=False)
    catalog, service, _, batches = fixture([record(FIRST)])
    detail = view(service)
    state = app.state
    state.knowledge_facade = SimpleNamespace(get_entry_detail=lambda _: detail, build_id=BUILD)
    state.catalog_service, state.detail_projection_service = catalog, service
    state.detail_diagnostics = {"status": "ready", "build_id": BUILD}
    rag = SimpleNamespace(build_id="rag", manifest={"database_sha256": "b" * 64},
                          public_only=False, is_mod_guide=False, verified_database_identity=(5, 6, 7, 8))
    state.search_service = SimpleNamespace(repository=rag, profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring")
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 12345)) as client:
        route = f"/v1/entries/{ARTICLE}/detail"
        result = client.get(route)
        assert result.status_code == 200 and result.headers["cache-control"] == "private, no-store"
        assert result.json()["sections"][0]["data"]["stats"][0]["encounter"]["member_id"] == FIRST
        assert "c1_100" not in result.text and "instruction_index" not in result.text
        rag.manifest["database_sha256"] = "c" * 64
        denied = client.get(route)
        assert denied.status_code == 200 and "encounter" not in denied.text
        rag.manifest["database_sha256"] = "b" * 64
        state.dataset_id = "convergence"
        assert "encounter" not in client.get(route).text
        state.dataset_id = "eldenring"
        def public_projection(state, eid, response, *, released):
            assert not released
            return response

        monkeypatch.setattr("elden_rag.interfaces.api.public_detail", public_projection)
        assert "encounter" not in client.get(route, headers={"X-Forwarded-For": "127.0.0.1"}).text
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
        assert "encounter" not in client.get(route).text
    assert batches == [[FIRST]]

"""Request isolation and member-specific provenance for local Q01 details."""
from __future__ import annotations

from copy import deepcopy
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from elden_rag.application.boss_encounters import attach_encounters, encounter_candidate, resistance_rows
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.config import Profile
from elden_rag.domain.entry_detail import EntryDetail, EntryDetailRequest
from elden_rag.interfaces.api import create_app
from elden_rag.storage import enemy_status_flags as effects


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


def test_only_verified_effects_can_disable_statuses():
    raw = record(FIRST)
    raw["computed"]["enemy"]["rows"][0]["disabled_statuses"] = ["bleed"]
    catalog, service, _, _ = fixture([raw])
    stat, = attach_encounters(view(service), catalog).sections[0].data.stats
    assert stat.resistances["bleed"].threshold == 999
    assert not stat.disabled_statuses


def test_rechecking_an_encounter_drops_a_withdrawn_status_claim():
    catalog, service, _, _ = fixture([record(FIRST)])
    detail = view(service)
    flags = SimpleNamespace(read_many=lambda *_args, **_kwargs: (("bleed",),))
    checked = attach_encounters(detail, catalog, status_flags=flags)
    assert checked.sections[0].data.stats[0].disabled_statuses == ("bleed",)
    flags.read_many = lambda *_args, **_kwargs: ((),)
    assert attach_encounters(checked, catalog, status_flags=flags) == attach_encounters(detail, catalog)


@pytest.mark.parametrize("change", ["version", "article", "closed", "revoked", "catalog", "context", "profile"])
def test_reused_detail_loses_only_its_derived_encounter_when_no_longer_eligible(change):
    catalog, service, _, _ = fixture([record(FIRST)])
    flags = SimpleNamespace(read_many=lambda *_args, **_kwargs: (("bleed",),))
    detail = view(service)
    annotated = attach_encounters(detail, catalog, status_flags=flags)
    if change == "version":
        service.repository.manifest["options"]["detail_game_version"] = "1.16"
    elif change == "article":
        catalog.article_for_member = lambda _: None
    elif change == "closed":
        service.repository._closed = True
    elif change == "revoked":
        service.repository.manifest["options"]["revoked"] = True
    elif change == "catalog":
        catalog.build_id = "stale"
    elif change == "context":
        section = annotated.sections[0]
        annotated = annotated.model_copy(update={"sections": (section.model_copy(
            update={"context": section.context.model_copy(update={"context": "pvp"})},
        ),)})
    else:
        annotated = annotated.model_copy(update={"profile": "public-only"})
    result = attach_encounters(annotated, catalog, status_flags=flags)
    assert result.sections[0].data.stats == detail.sections[0].data.stats
    assert annotated.sections[0].data.stats[0].disabled_statuses == ("bleed",)


def resistance_fixture():
    records = {
        FIRST: (record(FIRST) | {"detail_record_id": "b"},),
        SECOND: (record(SECOND) | {"detail_record_id": "a"},),
    }
    catalog, service, entities, _ = fixture([r[0] for r in records.values()])
    for entity in entities.values():
        entity["identity_id"] = "er:identity:entry:eldenring:npc:1"
    entities[ARTICLE] = entities[FIRST] | {
        "entity_id": ARTICLE, "entity_type": "character", "identity_primary": True,
    }
    catalog.article_names = {ARTICLE: "守门人"}
    catalog.article_types = {ARTICLE: ("character", "boss")}
    reads = []

    def batch(keys):
        reads.append(tuple(keys))
        return {key: entities[key] for key in reads[-1] if key in entities}

    def details(keys):
        reads.append(tuple(keys))
        return {key: records.get(key, ()) for key in reads[-1]}

    service.repository.get_entities_many = batch
    service.repository.detail_records_for_entities = details
    service.repository.detail_records_for_entity = lambda key: pytest.fail("unexpected per-article read")
    return catalog, service, entities, records, reads


def test_resistance_list_reads_members_and_records_once_with_original_detail_order():
    catalog, service, _, records, reads = resistance_fixture()

    def flags(repo, stats, **kwargs):
        assert repo is service.repository and kwargs["records"][FIRST] is records[FIRST]
        assert [s.encounter.member_id for s in stats] == [SECOND, FIRST]
        return (("bleed",), ())

    rows = resistance_rows(EntryDetailService(service), catalog, "boss", SimpleNamespace(read_many=flags))
    assert [(entry, name, stat.encounter.member_id, stat.disabled_statuses) for entry, name, stat in rows] == [
        (ARTICLE, "守门人", SECOND, ("bleed",)), (ARTICLE, "守门人", FIRST, ()),
    ]
    assert reads == [(ARTICLE, FIRST, SECOND)] * 2


@pytest.mark.parametrize("failure", [
    "unrelated", "missing", "wrong_owner", "not_primary", "wrong_build", "other_type", "missing_owner",
])
def test_resistance_batch_rechecks_membership_and_identity(failure):
    catalog, service, entities, records, _ = resistance_fixture()
    if failure == "unrelated":
        entities[FIRST]["identity_id"] = "different"
    elif failure == "missing":
        entities.pop(FIRST)
    elif failure == "wrong_owner":
        records[FIRST] = records[SECOND]
    elif failure == "missing_owner":
        records[FIRST][0].pop("entity_id")
    elif failure == "not_primary":
        entities[ARTICLE]["identity_primary"] = False
    elif failure == "wrong_build":
        records[FIRST][0]["build_id"] = "stale"
    elif failure == "other_type":
        entities[FIRST]["entity_type"] = "character"
    rows = resistance_rows(EntryDetailService(service), catalog, "boss", None)
    assert [stat.encounter.member_id for _, _, stat in rows] == ([] if failure == "not_primary" else [SECOND])


@pytest.mark.parametrize("failure", ["missing_threshold", "source_change", "withdrawn", "duplicate_body", "bad_row"])
def test_batch_status_checks_fail_closed_and_preserve_independent_rows(tmp_path, monkeypatch, failure):
    catalog, service, _, _ = fixture([record(FIRST), record(SECOND)])
    stats = attach_encounters(view(service), catalog).sections[0].data.stats
    reader = effects.EnemyStatusFlagReader(tmp_path)
    approvals = iter([True, failure != "withdrawn"])
    snapshots = iter([(1,), (2,) if failure == "source_change" else (1,)])
    monkeypatch.setattr(effects.vanilla, "_approved", lambda _: next(approvals))
    monkeypatch.setattr(reader, "_identity", lambda _: next(snapshots))
    monkeypatch.setattr(effects, "_FLAGS", (("bleed",),))
    row = effects._StatusRow((999,), ("bleed",))
    reader._cache = ((1,), {"12": row, "13": row})

    def parameters(repo, stat, records):
        if stat.encounter.member_id == FIRST:
            if failure == "duplicate_body":
                return ("12", "13")
            if failure == "bad_row":
                raise ValueError("invalid local row")
        return ("12",)

    if failure == "missing_threshold":
        stats[0].resistances.clear()
    monkeypatch.setattr(effects, "_parameters", parameters)
    flags = reader.read_many(service.repository, stats, records={})
    assert flags == ((), () if failure in {"source_change", "withdrawn"} else ("bleed",))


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


@pytest.mark.parametrize("route", ["detail", "list"])
@pytest.mark.parametrize("change", ["reader", "withdrawal", "flags"])
def test_enemy_http_discards_a_reused_or_mid_read_withdrawn_projection(tmp_path, monkeypatch, route, change):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("ELDEN_RAG_DATASETS_CONFIG", raising=False)
    catalog, service, _, _, _ = resistance_fixture()
    detail = view(fixture([record(FIRST)])[1])
    flags = SimpleNamespace(read_many=lambda *_args, **_kwargs: (("bleed",),))
    reused = attach_encounters(detail, catalog, status_flags=flags)
    assert reused.sections[0].data.stats[0].encounter
    app = create_app(facade=KnowledgeFacade(), project_root=tmp_path, detail_enabled=True, mcp_enabled=False)
    state = app.state
    state.local_entry_pins = {"eldenring": {"detail": [BUILD, "a" * 64], "rag": ["rag", "b" * 64]}}
    state.knowledge_facade = SimpleNamespace(get_entry_detail=lambda _: reused, build_id=BUILD)
    state.catalog_service, state.detail_projection_service = catalog, service
    state.detail_diagnostics = {"status": "ready", "build_id": BUILD}
    rag = SimpleNamespace(build_id="rag", manifest={"database_sha256": "b" * 64}, public_only=False,
                          is_mod_guide=False, verified_database_identity=(5, 6, 7, 8))
    state.search_service = SimpleNamespace(repository=rag, profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring")
    calls = []

    def replace_during_read(_repo, stats, **kwargs):
        calls.append(len(stats))
        if change == "reader":
            state.search_service.repository = deepcopy(rag)
        elif change == "flags":
            state.enemy_status_flags = None
        else:
            rag.manifest["withdrawn"] = True
        return (("bleed",),) * len(stats)

    recovered = []

    def drop_flags(_repo, stats, **kwargs):
        recovered.append(len(stats))
        state.enemy_status_flags = None
        return (("bleed",),) * len(stats)

    state.enemy_status_flags = SimpleNamespace(read_many=replace_during_read)
    endpoint = f"/v1/entries/{ARTICLE}/detail" if route == "detail" else "/v1/boss-resistances"
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 12345)) as client:
        response = client.get(endpoint)
        assert calls == ([1] if route == "detail" else [2])
        assert response.headers["cache-control"] == "private, no-store"
        # Losing an optional annotation still permits the underlying detail.
        # Losing a required reader invalidates the entire in-flight response.
        if change != "flags":
            assert response.status_code == 503
            assert "encounter" not in response.text and "equipped_defences_unverified" not in response.text
            assert ARTICLE not in response.text and "resistances" not in response.text
            rag.manifest.pop("withdrawn", None)
            state.search_service.repository = rag
            if route == "detail":
                state.enemy_status_flags = SimpleNamespace(read_many=drop_flags)
                response = client.get(endpoint)
                assert recovered == [1]
                assert response.headers["cache-control"] == "private, no-store"
        assert response.status_code == (200 if route == "detail" else 503)
        assert "encounter" not in response.text and "equipped_defences_unverified" not in response.text
        if route == "detail":
            stat = response.json()["sections"][0]["data"]["stats"][0]
            assert not stat.get("disabled_statuses") and stat["resistances"]["bleed"]["threshold"] == 999
            rag.manifest["withdrawn"] = True
            state.search_service.repository = rag
            withdrawn = client.get(endpoint)
            assert withdrawn.status_code == 503 and "no-store" in withdrawn.headers["cache-control"]
            assert "encounter" not in withdrawn.text and ARTICLE not in withdrawn.text
            assert calls == [1]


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

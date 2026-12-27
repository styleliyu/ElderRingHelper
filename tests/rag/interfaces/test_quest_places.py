"""Round trips through the real quest section reader using a synthetic local detail store."""
from contextlib import closing
from hashlib import sha256
import json
import sqlite3
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.facade import FacadeErrorCode, KnowledgeFacadeError
from elden_rag.config import Profile
from elden_rag.interfaces.quest_places import install_quest_places
from elden_rag.storage import quest_places as store
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.topic_quest_choices import _GUIDE_USES


pytestmark = pytest.mark.synthetic_contract
PLACE, VARIANT, OTHER = "er:place:10", "er:place:11", "er:place:12"
ACTOR, MEMBER = "er:npc:1", "er:npc:2"
QUEST = "er:quest:test"
STEP, MENTION = QUEST + ":stage:s99", QUEST + ":stage:s1"
TEXT = "Visit Square"


def _source(name):
    license_name, revision, usage = _GUIDE_USES.get(name, ("test only", "sha256:" + "3" * 64, "fixture"))
    if name == "p9_full_mapping":
        license_name, usage = "project-authored", "人工审阅的全量角色、地点和流程映射；不得提升为游戏脚本证据。"
    return {
        "source_id": name, "kind": "fact", "path": "never-return/" + name, "captured_at": "2026-01-01",
        "game_version": "1.17.1" if name.startswith("local_") else None, "license": license_name,
        "revision": revision, "usage_restrictions": usage,
    }


GUIDE, TRACKER, MAPPING, LOCAL = map(_source, (
    "questpath_lang_en", "er_quest_tracker", "p9_full_mapping", "local_game_en_text",
))


def _field(path, *refs, level="guide"):
    return {"field_path": path, "level": level, "source_refs": refs,
            "evidence_id": "er:quest-evidence:test." + path}


def _evidence(path, *refs):
    return _field(path, *refs, level="reviewed_derivation")


def _seed(db):
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE sources(build_id,source_key,source_id,kind,path,revision,captured_at,game_version,
                             license,usage_restrictions,dataset);
        CREATE TABLE entities(build_id,entity_id,entity_type,name_en,source_refs_json);
        CREATE TABLE questlines(build_id,quest_id,visibility,name_en,scope,character_names_json,
                                character_entity_ids_json,source_refs_json,field_evidence_json);
        CREATE TABLE questline_characters(build_id,quest_id,character_entity_id,visibility);
        CREATE TABLE quest_stages(build_id,quest_id,stage_id,visibility,display_order,title_en,
            script_verification_status,source_refs_json,field_evidence_json,conditions_json DEFAULT '[]',
            state_changes_json DEFAULT '[]',rewards_json DEFAULT '[]',location_names_json DEFAULT '[]',
            location_entity_ids_json DEFAULT '[]',next_en,warning_en);
        CREATE TABLE quest_mentions(build_id,stage_id,field_path,start,end,payload_json,visibility);
        CREATE TABLE quest_transitions(build_id,quest_id,transition_id,visibility,transition_type,
            from_stage_id,to_stage_id,condition_ids_json,branch_group,source_refs_json,field_evidence_json);
        CREATE TABLE quest_dialogue_links(build_id,stage_id,dialogue_link_id,source_refs_json,field_evidence_json);
    """)
    for ref in (GUIDE, TRACKER, MAPPING, LOCAL):
        db.execute("""INSERT INTO sources VALUES ('detail',:key,:source_id,:kind,:path,:revision,
                     :captured_at,:game_version,:license,:usage_restrictions,NULL)""", dict(ref, key=store._digest(ref)))
    db.executemany("INSERT INTO entities VALUES ('detail',?,?,?,?)", [
        (eid, "location" if "place" in eid else "character", "Square" if "place" in eid else "Actor",
         json.dumps([LOCAL])) for eid in (PLACE, VARIANT, OTHER, ACTOR, MEMBER)
    ])
    db.execute("INSERT INTO questline_characters VALUES ('detail',?,?,'local_only')", (QUEST, MEMBER))
    db.execute("INSERT INTO questlines VALUES ('detail',?,'public_only','Quest','dlc',?,?,?,?)", (
        QUEST, json.dumps(["Actor"]), json.dumps([MEMBER]), json.dumps([GUIDE, MAPPING]),
        json.dumps([_field("name_en", GUIDE), _field("scope", GUIDE), _field("character_names", GUIDE),
                    _evidence("character_entity_ids", MAPPING, GUIDE)]),
    ))
    evidence = [_field("title_en", GUIDE), _evidence("display_order", MAPPING, GUIDE),
                _field("script_verification_status", level="unknown")]
    db.execute("""INSERT INTO quest_stages(build_id,quest_id,stage_id,visibility,display_order,title_en,
        script_verification_status,source_refs_json,field_evidence_json,location_names_json,location_entity_ids_json,
        warning_en) VALUES ('detail',?,?,'local_only',5,'Step 5','unverified',?,?,?,?,'private warning')""",
        (QUEST, STEP, json.dumps([GUIDE, MAPPING, TRACKER, LOCAL]),
         json.dumps([*evidence, _field("warning_en", GUIDE), _field("location_names", TRACKER),
                     _evidence("location_entity_ids", TRACKER, MAPPING)]),
         json.dumps(["Square", "Place name"]), json.dumps([VARIANT])))
    db.execute("""INSERT INTO quest_stages(build_id,quest_id,stage_id,visibility,display_order,title_en,
        script_verification_status,source_refs_json,field_evidence_json,next_en)
        VALUES ('detail',?,?,'public_only',1,'Step 1','unverified',?,?,?)""", (
        QUEST, MENTION, json.dumps([GUIDE, MAPPING]), json.dumps([*evidence, _field("next_en", GUIDE)]), TEXT,
    ))
    payload = dict(stage_id=MENTION, field_path="next_en", start=6, end=12, label="Square",
                   entity_id=PLACE, mapping_status="mapped", review_status="reviewed",
                   text_sha256=sha256(TEXT.encode()).hexdigest(), evidence_ids=[_field("next_en")["evidence_id"]])
    db.execute("""INSERT INTO quest_mentions VALUES ('detail',?,'next_en',6,12,?,'public_only')""",
               (MENTION, json.dumps(payload)))


@pytest.fixture
def mounted(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.setattr(store, "_LANGUAGES", frozenset({store._digest(LOCAL)}))
    repo = object.__new__(DetailReadOnlyRepository)
    repo._current_manifest = {
        "active_build_id": "detail", "database_sha256": "a" * 64, "schema_version": 2,
        "rag_baseline": {"build_id": "rag", "database_sha256": "b" * 64},
        "options": {"detail_game_version": "1.17.1", "quest_enabled": True},
    }
    repo.verified_database_identity = (1, 2, 3, 4)
    repo._overlay_mode = repo.public_only = repo.is_mod_guide = False
    rag = SimpleNamespace(build_id="rag", public_only=False, is_mod_guide=False,
                          verified_database_identity=(5, 6, 7, 8), manifest={"database_sha256": "b" * 64})
    catalog = object.__new__(CatalogService)
    catalog.repository, catalog.build_id = repo, repo.build_id
    catalog.article_types = {ACTOR: ["character"], PLACE: ["location"], OTHER: ["location"]}
    catalog.article_names = {ACTOR: "人物", PLACE: "广场", OTHER: "广场"}
    catalog.article_names_en = {ACTOR: "Actor"}
    catalog.member_ids = {ACTOR: (ACTOR, MEMBER), PLACE: (PLACE, VARIANT), OTHER: (OTHER,)}
    catalog._all_entity_ids = frozenset(catalog.article_names)
    catalog._canonical_by_member = {m: k for k, members in catalog.member_ids.items() for m in members}
    app = FastAPI()
    install_quest_places(app)
    state = app.state
    state.dataset_id = "eldenring"
    state.local_entry_pins = {"eldenring": {"rag": ["rag", "b" * 64], "detail": ["detail", "a" * 64]}}
    state.ui_config = SimpleNamespace(quest_player_enabled=True)
    state.detail_enabled, state.detail_diagnostics = True, {"status": "ready"}
    state.catalog_service = catalog
    options = dict(profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring", quest_enabled=True)
    state.detail_projection_service = SimpleNamespace(repository=repo, **options)
    state.search_service = SimpleNamespace(repository=rag, **options)
    service = EntryDetailService(state.detail_projection_service)
    state.calls = []

    def read_detail(req):
        state.calls.append(req.entity_id)
        return SimpleNamespace(build_id=repo.build_id, profile="local-full",
                               entry=SimpleNamespace(entity_id=req.entity_id, entity_type="character"),
                               sections=(service._questline_section(req, req.entity_id),))

    state.knowledge_facade = SimpleNamespace(get_entry_detail=read_detail)
    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
        repo._connection = db
        _seed(db)
        with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 44444)) as client:
            yield client, db, state


def _read(client, eid=PLACE, status=200, **kwargs):
    response = client.get(f"/v1/entries/{eid}/quest-places", **kwargs)
    assert response.status_code == status, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert all(s not in response.text for s in ("private warning", "never-return", "source_refs", TEXT, "canary"))
    return response.json()


def test_exact_forward_owner_and_step_with_separate_text_index(mounted):
    client, _, state = mounted
    data = _read(client)
    assert data["availability"] == "available" and data["total"] == 2
    linked, text = data["items"]
    assert state.calls == [MEMBER]
    assert linked == {
        "characters": [{"entity_id": ACTOR, "member_id": MEMBER, "name": "人物", "name_en": "Actor"}],
        "quest_id": QUEST, "quest_name": "Quest", "quest_name_en": "Quest", "scope": "dlc",
        "location_id": VARIANT, "stage_id": STEP, "display_order": 5, "title_zh": None, "title_en": "Step 5",
        "has_warning": True, "script_verification_status": "unverified", "relation": "stage_location",
        "evidence_level": "reviewed_derivation", "mention_languages": [],
    }
    assert (text["stage_id"], text["location_id"], text["relation"], text["evidence_level"],
            text["mention_languages"]) == (MENTION, PLACE, "text_mention", "guide", ["en"])
    assert _read(client, VARIANT)["items"] == [linked]
    assert _read(client, OTHER)["availability"] == "empty"
    assert _read(client, ACTOR)["availability"] == "not_applicable"
    _read(client, "er:place:missing", 404)
    _read(client, params={"query": "canary"}, status=422)


def test_reuses_only_bound_member_anchors_and_rechecks_permissions_and_current_sources(mounted):
    client, db, state = mounted
    first = _read(client)
    assert first["total"] == 2 and _read(client) == first
    assert state.calls == [MEMBER]
    state.ui_config.quest_player_enabled = False
    assert _read(client)["availability"] == "no_data"
    state.ui_config.quest_player_enabled = True
    state.detail_projection_service.repository.verified_database_identity = (5, 6, 7, 9)
    assert _read(client) == first and state.calls == [MEMBER, MEMBER]
    db.execute("DELETE FROM sources WHERE source_id='er_quest_tracker'")
    assert [row["relation"] for row in _read(client)["items"]] == ["text_mention"]
    state.knowledge_facade.get_entry_detail = lambda _: SimpleNamespace(
        build_id="old", profile="local-full", sections=(),
    )
    assert _read(client)["items"] == []


def test_selector_uses_manifest_only_and_respects_withdrawals(mounted):
    _, db, state = mounted
    repo = state.detail_projection_service.repository
    queries = []
    db.set_trace_callback(queries.append)
    assert store.vanilla_quest_places_available(repo)
    repo._current_manifest["rag_baseline"]["uses"] = ["index"]
    assert not store.vanilla_quest_places_available(repo)
    assert queries == []


def test_structured_link_takes_precedence_over_a_repeated_mention_of_the_same_place(mounted):
    client, db, _ = mounted
    evidence = json.loads(db.execute("SELECT field_evidence_json FROM quest_stages WHERE stage_id=?",
                                     (MENTION,)).fetchone()[0])
    evidence.append(_evidence("location_entity_ids", TRACKER, MAPPING))
    db.execute("""UPDATE quest_stages SET source_refs_json=?,location_entity_ids_json=?,field_evidence_json=?
                  WHERE stage_id=?""", (json.dumps([GUIDE, MAPPING, TRACKER]), json.dumps([PLACE]),
                                        json.dumps(evidence), MENTION))
    page = _read(client)
    assert page["total"] == 2
    assert [(row["stage_id"], row["relation"]) for row in page["items"]] == [
        (MENTION, "stage_location"), (STEP, "stage_location"),
    ]


def test_both_reviewed_languages_form_one_link(mounted):
    client, db, _ = mounted
    zh = _source("questpath_lang_zh_cn")
    db.execute("""INSERT INTO sources VALUES ('detail',:key,:source_id,:kind,:path,:revision,
                 :captured_at,:game_version,:license,:usage_restrictions,NULL)""", dict(zh, key=store._digest(zh)))
    db.execute("ALTER TABLE quest_stages ADD COLUMN next_zh")
    evidence = json.loads(db.execute("SELECT field_evidence_json FROM quest_stages WHERE stage_id=?",
                                     (MENTION,)).fetchone()[0])
    evidence.append(_field("next_zh", zh))
    text = "到达广场"
    db.execute("""UPDATE quest_stages SET source_refs_json=?,next_zh=?,field_evidence_json=? WHERE stage_id=?""",
               (json.dumps([GUIDE, MAPPING, zh]), text, json.dumps(evidence), MENTION))
    payload = dict(stage_id=MENTION, field_path="next_zh", start=2, end=4, label="广场", entity_id=PLACE,
                   mapping_status="mapped", review_status="reviewed", text_sha256=sha256(text.encode()).hexdigest(),
                   evidence_ids=[_field("next_zh")["evidence_id"]])
    db.execute("""INSERT INTO quest_mentions VALUES ('detail',?,'next_zh',2,4,?,'public_only')""",
               (MENTION, json.dumps(payload)))
    page = _read(client)
    assert page["total"] == 2 and page["items"][1]["mention_languages"] == ["zh", "en"]


@pytest.mark.parametrize("change", [
    "UPDATE questlines SET visibility='hidden'",
    "UPDATE questline_characters SET visibility='hidden'",
    "UPDATE questline_characters SET character_entity_id='er:npc:1'",
    "UPDATE quest_stages SET visibility='hidden'",
    "UPDATE quest_stages SET build_id='other'",
    "UPDATE quest_stages SET quest_id='er:quest:other'",
    "UPDATE quest_stages SET field_evidence_json='[]'",
    "UPDATE entities SET entity_type='boss' WHERE entity_type='character'",
    "UPDATE entities SET entity_type='character' WHERE entity_type='location'",
    "UPDATE entities SET source_refs_json='[]' WHERE entity_type='location'",
    "UPDATE sources SET dataset='another'",
    "UPDATE sources SET source_key='withdrawn'",
    "UPDATE sources SET usage_restrictions='withdrawn'",
    "DELETE FROM sources WHERE source_id='local_game_en_text'",
    "INSERT INTO quest_stages SELECT * FROM quest_stages",
    "INSERT INTO questlines SELECT * FROM questlines",
])
def test_unavailable_or_unbound_data_does_not_create_a_link(mounted, change):
    client, db, state = mounted
    db.execute(change)
    assert _read(client)["items"] == []
    assert not state.calls


@pytest.mark.parametrize("change", [
    "UPDATE quest_mentions SET visibility='hidden'",
    "UPDATE quest_mentions SET build_id='other'",
    "UPDATE quest_mentions SET start=5",
    "UPDATE quest_mentions SET payload_json=json_set(payload_json,'$.review_status','rejected')",
    "UPDATE quest_mentions SET payload_json=json_set(payload_json,'$.text_sha256','wrong')",
    "UPDATE quest_mentions SET payload_json=json_set(payload_json,'$.entity_id','er:weapon:1')",
    "UPDATE quest_mentions SET payload_json=json_set(payload_json,'$.evidence_ids[0]','er:quest-evidence:test.title_en')",
    "UPDATE quest_mentions SET payload_json=json_set(payload_json,'$.mapping_status','ambiguous')",
    "UPDATE quest_mentions SET payload_json=json_set(payload_json,'$.stage_id','er:quest:test:stage:s99')",
    "INSERT INTO quest_mentions SELECT * FROM quest_mentions",
    "UPDATE quest_stages SET next_en='Updated text' WHERE display_order=1",
    "DROP TABLE quest_mentions",
])
def test_text_index_requires_current_reviewed_field_and_forward_span(mounted, change):
    client, db, _ = mounted
    db.execute(change)
    assert [row["relation"] for row in _read(client)["items"]] == ["stage_location"]


@pytest.mark.parametrize("change", [
    "UPDATE quest_stages SET location_entity_ids_json='[]' WHERE display_order=5",
    "UPDATE quest_stages SET field_evidence_json=json_set(field_evidence_json,'$[5].level','guide') WHERE display_order=5",
    "UPDATE quest_stages SET title_en='token=canary' WHERE display_order=5",
    "DELETE FROM sources WHERE source_id='er_quest_tracker'",
])
def test_place_name_or_mention_does_not_restore_an_unproven_location(mounted, change):
    client, db, _ = mounted
    db.execute(change)
    assert [row["relation"] for row in _read(client)["items"]] == ["text_mention"]


@pytest.mark.parametrize("gate", [
    "forwarded", "foreign", "public", "reader", "approval", "closed", "overlay", "different_build",
    "different_dataset", "disabled_quest", "disabled_ui", "missing_table", "withdrawal",
])
def test_local_pins_and_reader_are_mandatory(mounted, gate):
    client, db, state = mounted
    repo = state.detail_projection_service.repository
    headers = {}
    if gate == "forwarded":
        headers["x-forwarded-for"] = "127.0.0.1"
    elif gate == "foreign":
        headers["origin"] = "https://other.invalid"
    elif gate == "public":
        headers["cf-connecting-ip"] = "127.0.0.1"
    elif gate == "reader":
        repo.public_only = True
    elif gate == "approval":
        state.local_entry_pins = {}
    elif gate == "closed":
        repo._closed = True
    elif gate == "overlay":
        repo._overlay_mode = True
    elif gate == "different_build":
        repo._current_manifest["rag_baseline"]["build_id"] = "other"
    elif gate == "different_dataset":
        state.dataset_id = "convergence"
    elif gate == "disabled_quest":
        state.search_service.quest_enabled = False
    elif gate == "disabled_ui":
        state.ui_config.quest_player_enabled = False
    elif gate == "missing_table":
        db.execute("DROP TABLE quest_transitions")
    else:
        repo._current_manifest["options"]["withdrawn"] = True
    data = _read(client, headers=headers)
    assert data["availability"] == "no_data" and not data["items"] and not state.calls


@pytest.mark.parametrize("failure", ["stale", "wrong_member", "unbound_actor", "wrong_step", "missing", "unavailable"])
def test_must_reach_the_exact_member_and_step(mounted, failure):
    client, _, state = mounted
    original = state.knowledge_facade.get_entry_detail

    def broken(request):
        data = original(request)
        if failure == "stale":
            data.build_id = "old"
        elif failure == "wrong_member":
            data.entry.entity_id = ACTOR
        elif failure == "unbound_actor":
            section = data.sections[0]
            data.sections = (section.model_copy(update={"data": section.data.model_copy(update={"characters": ()})}),)
        elif failure == "wrong_step":
            data.sections = ()
        else:
            code = FacadeErrorCode.NOT_FOUND if failure == "missing" else FacadeErrorCode.INTERNAL_ERROR
            raise KnowledgeFacadeError(code, "canary")
        return data

    state.knowledge_facade.get_entry_detail = broken
    if failure == "unavailable":
        _read(client, status=503)
    else:
        assert not _read(client)["items"]

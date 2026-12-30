"""Synthetic local-only quest reward endpoint. No game content is needed."""
from __future__ import annotations

from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.application.quest_items import QuestItem
from elden_rag.application.quest_rewards import RewardDetail
from elden_rag.config import Profile
from elden_rag.interfaces.api import create_app
from elden_rag.storage import DetailReadOnlyRepository

pytestmark = pytest.mark.synthetic_contract
ITEM, VARIANT, OTHER = "er:weapon:1", "er:weapon:2", "er:goods:3"
ACTOR, ALIAS = "er:npc:10", "er:npc:11"
QUEST = "er:quest:test"
STEP, CHOICE = QUEST + ":stage:s2", QUEST + ":stage:s1"
PICKER = "/v1/datasets?include_unavailable=true"
SOURCE = {
    "source_id": "er_quest_tracker", "kind": "fact", "path": "never-return/guide", "revision": "r1",
    "captured_at": "2026-01-01", "game_version": None, "license": "MIT", "usage_restrictions": "test only",
}


def _fields(*paths, source=SOURCE, level="reviewed_derivation"):
    return [{"evidence_id": "er:quest-evidence:test." + path, "field_path": path,
             "level": level, "source_refs": [source]} for path in paths]


def _reward(member=VARIANT, *, source=SOURCE, level="reviewed_derivation", amount=None):
    fields = ["entity_id", "mapping_status", "name_zh"]
    if amount is not None:
        fields.append("amount")
    return {"reward_ref_id": "er:quest-reward:test:stage:s2:" + member.removeprefix("er:"),
            "entity_id": member, "mapping_status": "mapped", "name_zh": "同名物品", "amount": amount,
            "field_evidence": _fields(*fields, source=source, level=level)}


def _data(db):
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE questlines(quest_id,build_id,visibility,name_zh,name_en,scope,character_names_json,
                               character_entity_ids_json,source_refs_json,field_evidence_json);
        CREATE TABLE questline_characters(build_id,quest_id,character_entity_id,visibility);
        CREATE TABLE quest_stages(stage_id,build_id,visibility,quest_id,display_order,title_zh,title_en,
            warning_zh,script_verification_status,rewards_json,source_refs_json,field_evidence_json,
            conditions_json DEFAULT '[]',state_changes_json DEFAULT '[]',location_names_json DEFAULT '[]',
            location_entity_ids_json DEFAULT '[]');
        CREATE TABLE quest_transitions(transition_id,build_id,visibility,quest_id,from_stage_id,to_stage_id,
            transition_type,label_zh,label_en,branch_group,condition_ids_json,source_refs_json,field_evidence_json);
        CREATE TABLE quest_dialogue_links(build_id,quest_id);
        CREATE TABLE quest_mentions(build_id,stage_id,entity_id);
        CREATE TABLE entities(build_id,entity_id,entity_type);
        CREATE TABLE sources(build_id,source_id,kind,path,revision,captured_at,game_version,license,
                             usage_restrictions,dataset);
        CREATE TABLE acquisitions(build_id,entity_id,source_entity_id,acquisition_type,earliest_stage,
                                  source_refs_json,verification_status,source_record_id);
        CREATE INDEX item_lookup ON acquisitions(build_id,entity_id);
    """)
    db.execute("""INSERT INTO sources VALUES ('detail',:source_id,:kind,:path,:revision,:captured_at,
               :game_version,:license,:usage_restrictions,NULL)""", SOURCE)
    refs = json.dumps([SOURCE])
    db.executemany("INSERT INTO entities VALUES ('detail',?,?)", [
        (ITEM, "weapon"), (VARIANT, "weapon"), (OTHER, "item"), (ACTOR, "character"), (ALIAS, "character"),
    ])
    db.execute("INSERT INTO questlines VALUES (?,'detail','public_only','测试支线','Quest','base_game',?,?,?,?)",
               (QUEST, json.dumps(["NPC"]), json.dumps([ACTOR]), refs,
                json.dumps(_fields("name_zh", "name_en", "scope", "character_names", "character_entity_ids"))))
    db.execute("INSERT INTO questline_characters VALUES ('detail',?,?,'public_only')", (QUEST, ACTOR))
    db.execute("""INSERT INTO quest_stages (stage_id,build_id,visibility,quest_id,display_order,title_zh,
               title_en,warning_zh,script_verification_status,rewards_json,source_refs_json,field_evidence_json)
               VALUES (?,'detail','local_only',?,2,'领取','Collect','never-return warning','conflicted',?,?,?)""",
               (STEP, QUEST, json.dumps([_reward()]), refs,
                json.dumps(_fields("title_zh", "title_en", "warning_zh", "display_order", "script_verification_status"))))
    db.execute("""INSERT INTO quest_stages (stage_id,build_id,visibility,quest_id,display_order,title_zh,
               script_verification_status,rewards_json,source_refs_json,field_evidence_json)
               VALUES (?,'detail','public_only',?,1,'选择','unverified','[]',?,?)""",
               (CHOICE, QUEST, refs, json.dumps(_fields("title_zh", "display_order", "script_verification_status"))))
    db.execute("""INSERT INTO quest_transitions VALUES ('er:quest-transition:test','detail','public_only',
               ?,?,?,'exclusive','选择帮助','Help','choice','[]',?,?)""",
               (QUEST, CHOICE, STEP, refs, json.dumps(_fields(
                   "from_stage_id", "to_stage_id", "transition_type", "branch_group", "label_zh", "label_en"))))
    db.execute("INSERT INTO quest_mentions VALUES ('detail',?,?)", (STEP, OTHER))
    for member in (VARIANT, OTHER):
        db.execute("INSERT INTO acquisitions VALUES ('detail',?,?,'quest_reward',?,?,'pending_region',?)",
                   (member, ACTOR, STEP, refs, _reward(member)["reward_ref_id"]))


@pytest.fixture
def mounted(tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("ELDEN_RAG_DATASETS_CONFIG", raising=False)
    spec = {"detail": ["detail", "a" * 64], "rag": ["rag", "b" * 64]}
    pins = tmp_path / "config/rag/catalog-release.json"
    pins.parent.mkdir(parents=True)
    pins.write_text(json.dumps({"player-v5": {"eldenring": spec, "convergence": spec}}), encoding="utf-8")
    app = create_app(facade=KnowledgeFacade(), detail_enabled=True, mcp_enabled=False, project_root=tmp_path)
    state = app.state
    state.ui_config = SimpleNamespace(quest_player_enabled=True)
    state.dataset_choices = lambda _: [
        {"id": key, "available": True, "capabilities": {}} for key in ("eldenring", "convergence", "guide")
    ]
    repo = object.__new__(DetailReadOnlyRepository)
    repo._current_manifest = {
        "active_build_id": "detail", "database_sha256": spec["detail"][1],
        "rag_baseline": {"build_id": "rag", "database_sha256": spec["rag"][1]},
        "options": {"quest_enabled": True, "detail_game_version": "1.17.1",
                    "acquisition_followup": {"review": "d" * 64}},
    }
    repo._overlay_mode = repo.public_only = repo.is_mod_guide = False
    repo.verified_database_identity = (1, 2, 3, 4)
    rag = SimpleNamespace(build_id="rag", manifest={"database_sha256": spec["rag"][1]},
                          public_only=False, is_mod_guide=False, verified_database_identity=(5, 6, 7, 8))

    def service(repository):
        return SimpleNamespace(repository=repository, profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring",
                               quest_enabled=True)

    state.search_service, state.detail_projection_service = service(rag), service(repo)
    state.detail_diagnostics = {"status": "ready"}
    catalog = state.catalog_service = object.__new__(CatalogService)
    catalog.repository, catalog.build_id = repo, repo.build_id
    catalog.article_types = {ITEM: ["weapon"], OTHER: ["item"], ACTOR: ["character"]}
    catalog.article_names = {ITEM: "同名物品", OTHER: "同名物品", ACTOR: "人物"}
    catalog.article_names_en = {ACTOR: "NPC"}
    catalog.member_ids = {ITEM: (ITEM, VARIANT), OTHER: (OTHER,), ACTOR: (ACTOR, ALIAS)}
    catalog._all_entity_ids = frozenset(catalog.article_names)
    catalog._canonical_by_member = {m: k for k, members in catalog.member_ids.items() for m in members}
    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
        repo._connection = db
        _data(db)
        with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 44321)) as client:
            yield client, db, state


def _read(client, member=ITEM, **kwargs):
    response = client.get(f"/v1/entries/{member}/quest-rewards", **kwargs)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    return response.json()


def _capabilities(client, **kwargs):
    return [row["capabilities"]["quest_rewards"] for row in client.get(PICKER, **kwargs).json()["datasets"]]


def test_directions_are_only_part_of_individual_reward_details(mounted):
    client, _, _ = mounted
    step, = _read(client)["items"]
    assert "directions" not in step
    route = {"zh": "交谈后拾取。", "en": "Talk first, then pick it up."}
    detail = RewardDetail(**step, directions=route)
    assert detail.model_dump()["directions"] == route
    item = QuestItem(
        **step, entity_id=ITEM, entity_type="weapon", scope="base_game", name="物品", name_en=None, warnings=(),
    )
    assert "directions" not in QuestItem.model_fields
    assert set(item.model_dump()) == set(step) | {"entity_id", "entity_type", "scope", "name", "name_en", "warnings"}


def test_exact_step_and_branch_sources_are_indexed_once_even_on_misses(mounted):
    client, db, _ = mounted
    queries = []
    db.set_trace_callback(queries.append)
    assert _capabilities(client) == [True, False, False]
    assert not queries
    first = _read(client)
    assert (first["entity_id"], first["build_id"], first["dataset_id"]) == (ITEM, "detail", "eldenring")
    assert first["availability"] == "available" and first["total"] == 1
    step, = first["items"]
    assert (step["character_id"], step["character_name"], step["character_name_en"]) == (ACTOR, "人物", "NPC")
    assert (step["stage_id"], step["display_order"], step["reward_id"], step["amount"]) == (STEP, 2, VARIANT, None)
    assert step["has_warning"] and step["script_verification_status"] == "conflicted"
    assert step["evidence_level"] == "reviewed_derivation"
    assert step["branches"] == [{
        "stage_id": CHOICE, "kind": "exclusive", "label_zh": "选择帮助", "label_en": "Help",
        "evidence_level": "reviewed_derivation",
    }]
    assert "never-return" not in json.dumps(first) and "source_refs" not in json.dumps(first)
    assert any("FROM quest_stages" in query for query in queries)
    queries.clear()
    assert _read(client, VARIANT)["items"] == [step]
    assert _read(client, OTHER)["availability"] == "empty"  # mention, same title and acquisition are insufficient
    assert _read(client, ACTOR)["availability"] == "not_applicable"
    assert not queries
    assert client.get("/v1/entries/unknown/quest-rewards").status_code == 404
    assert client.get(f"/v1/entries/{ITEM}/quest-rewards?dataset=guide").status_code == 422


@pytest.mark.parametrize("headers", [
    {"X-Forwarded-For": "127.0.0.1"}, {"Via": "test"}, {"Origin": "https://other.example"},
    {"Sec-Fetch-Site": "cross-site"}, {"Host": "other.example"},
])
def test_picker_and_route_recheck_local_request_even_after_indexing(mounted, headers):
    client, _, _ = mounted
    assert _read(client)["total"] == 1
    assert _capabilities(client, headers=headers) == [False] * 3
    blocked = _read(client, headers=headers)
    assert blocked["availability"] == "no_data" and blocked["items"] == []
    assert _read(client)["total"] == 1


@pytest.mark.parametrize("gate", [
    "public", "guide", "overlay", "release", "baseline", "version", "detail", "player",
    "master", "projection", "manifest", "unverified", "wrong_dataset", "production", "closed",
])
def test_access_denied_before_reading_stage_index(mounted, monkeypatch, gate):
    client, db, state = mounted
    repo = state.detail_projection_service.repository
    if gate == "public":
        repo.public_only = True
    elif gate == "guide":
        repo.is_mod_guide = True
    elif gate == "overlay":
        repo._overlay_mode = True
    elif gate == "release":
        repo._current_manifest["database_sha256"] = "old"
    elif gate == "baseline":
        repo._current_manifest["rag_baseline"]["build_id"] = "old"
    elif gate == "version":
        repo._current_manifest["options"]["detail_game_version"] = "1.0"
    elif gate == "detail":
        state.detail_enabled = False
    elif gate == "player":
        state.ui_config.quest_player_enabled = False
    elif gate == "master":
        state.search_service.quest_enabled = False
    elif gate == "projection":
        state.detail_projection_service.quest_enabled = False
    elif gate == "manifest":
        repo._current_manifest["options"]["quest_enabled"] = False
    elif gate == "unverified":
        repo.verified_database_identity = None
    elif gate == "closed":
        repo._closed = True
    elif gate == "wrong_dataset":
        state.dataset_id = state.search_service.serving_dataset_id = state.detail_projection_service.serving_dataset_id = "convergence"
    else:
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://public.example")
    queries = []
    db.set_trace_callback(queries.append)
    assert _capabilities(client) == [False] * 3
    assert _read(client)["availability"] == "no_data"
    assert _read(client, "unknown")["items"] == []
    assert not queries


@pytest.mark.parametrize("statement", [
    "UPDATE questlines SET visibility='withheld'",
    "UPDATE quest_stages SET visibility='withheld' WHERE display_order=2",
    "UPDATE questline_characters SET visibility='withheld'",
    "UPDATE quest_stages SET build_id='other' WHERE display_order=2",
    "UPDATE questline_characters SET build_id='other'",
    "UPDATE questlines SET build_id='other'",
    "UPDATE sources SET build_id='other'",
    "UPDATE sources SET revision='different'",
    "UPDATE sources SET usage_restrictions='withdrawn'",
    "DELETE FROM sources",
    "UPDATE quest_stages SET stage_id='er:quest:other:stage:s2' WHERE display_order=2",
    "UPDATE acquisitions SET earliest_stage='er:quest:test:stage:s1'",
    "UPDATE acquisitions SET acquisition_type='merchant'",
    "UPDATE acquisitions SET source_record_id='er:quest-reward:test:stage:s2:weapon:3'",
    "UPDATE acquisitions SET verification_status='withdrawn'",
    "UPDATE acquisitions SET source_refs_json=replace(source_refs_json,'r1','r2')",
    "UPDATE acquisitions SET source_refs_json='[]'",
    "UPDATE acquisitions SET source_entity_id='er:npc:11'",
    "UPDATE quest_stages SET rewards_json='not-json' WHERE display_order=2",
    "DELETE FROM entities WHERE entity_id='er:weapon:2'",
    "UPDATE entities SET entity_type='item' WHERE entity_id='er:weapon:2'",
    "UPDATE entities SET entity_type='boss' WHERE entity_id='er:npc:10'",
    "UPDATE quest_stages SET field_evidence_json='[]' WHERE display_order=2",
])
def test_wrong_stage_owner_visibility_and_provenance_are_not_returned(mounted, statement):
    client, db, _ = mounted
    db.execute(statement)
    assert _read(client)["items"] == []


def test_missing_branch_origin_does_not_suppress_the_award_or_disclose_hidden_labels(mounted):
    client, db, _ = mounted
    db.execute("UPDATE quest_stages SET visibility='withheld' WHERE display_order=1")
    step, = _read(client)["items"]
    assert not step["branches"] and "Help" not in json.dumps(step)


def test_missing_choice_condition_drops_only_that_branch(mounted):
    client, db, _ = mounted
    fields = _fields("from_stage_id", "to_stage_id", "transition_type", "branch_group", "label_zh",
                     "label_en", "condition_ids")
    db.execute("UPDATE quest_transitions SET condition_ids_json=?,field_evidence_json=?",
               (json.dumps(["er:quest-condition:missing"]), json.dumps(fields)))
    step, = _read(client)["items"]
    assert not step["branches"]


def test_changed_database_identity_cannot_reuse_the_warm_index(mounted):
    client, db, state = mounted
    assert _read(client)["items"]
    db.execute("UPDATE questline_characters SET visibility='withheld'")
    state.detail_projection_service.repository.verified_database_identity = (9, 8, 7, 6)
    assert _read(client)["availability"] == "empty"


def test_two_supported_actors_are_not_resolved_by_their_order(mounted):
    client, db, _ = mounted
    db.execute("UPDATE questlines SET character_entity_ids_json=?", (json.dumps([ACTOR, ALIAS]),))
    db.execute("INSERT INTO questline_characters VALUES ('detail',?,?,'public_only')", (QUEST, ALIAS))
    db.execute("""INSERT INTO acquisitions
                  SELECT build_id,entity_id,?,acquisition_type,earliest_stage,source_refs_json,
                         verification_status,source_record_id FROM acquisitions WHERE entity_id=?""", (ALIAS, VARIANT))
    assert _read(client)["items"] == []


def test_unsafe_labels_and_storage_errors_do_not_echo_private_material(mounted):
    client, db, state = mounted
    db.execute("UPDATE quest_stages SET title_zh='file:///private/guide' WHERE display_order=2")
    db.execute("UPDATE quest_transitions SET label_en='token=secret'")
    step, = _read(client)["items"]
    assert step["title_zh"] is None and step["title_en"] == "Collect"
    assert step["branches"][0]["label_en"] is None
    db.execute("DROP TABLE sources")
    state.detail_projection_service.repository.verified_database_identity = (1, 1, 1, 1)
    failed = client.get(f"/v1/entries/{ITEM}/quest-rewards")
    assert failed.status_code == 503 and "sources" not in failed.text


def test_never_substitutes_a_character_alias_or_an_invisible_article(mounted):
    client, _, state = mounted
    assert _read(client)["total"] == 1
    catalog = state.catalog_service
    catalog._canonical_by_member[ACTOR] = ALIAS
    assert _read(client)["items"] == []
    catalog._canonical_by_member[ACTOR] = ACTOR
    catalog.article_types[ACTOR] = ["boss", "character"]
    assert _read(client)["items"] == []
    catalog.article_types[ACTOR] = ["character"]
    catalog.article_names.pop(ACTOR)
    assert _read(client)["items"] == []


@pytest.mark.parametrize("bad", [
    "ambiguous", "unmapped", "evidence", "opinion", "version", "license", "withdrawn", "script",
    "unsupported", "boolean", "unknown_amount", "wrong_source",
])
def test_reward_requires_a_verified_mapping_and_bound_fact_sources(mounted, bad):
    client, db, _ = mounted
    source = dict(SOURCE)
    if bad == "opinion":
        source["kind"] = "opinion"
    if bad == "version":
        source["game_version"] = "0.99"
    if bad == "license":
        source["license"] = ""
    if bad == "withdrawn":
        source["withdrawn"] = True
    if bad == "unsupported":
        source["source_id"] = "unapproved_guide"
    if bad == "wrong_source":
        source["source_id"] = "acquisition_review:" + OTHER
    amount = True if bad == "boolean" else 5 if bad == "unknown_amount" else None
    reward = _reward(source=source, amount=amount, level="game_script" if bad == "script" else "reviewed_derivation")
    if bad == "unknown_amount":
        reward["field_evidence"][-1].update(level="unknown", source_refs=[])
    if bad in {"ambiguous", "unmapped"}:
        reward.update(mapping_status=bad, entity_id=None)
        reward["field_evidence"] = _fields("mapping_status", "name_zh")
    if bad == "evidence":
        reward["field_evidence"] = _fields("name_zh", "mapping_status")
    db.execute("UPDATE quest_stages SET rewards_json=?,source_refs_json=? WHERE display_order=2",
               (json.dumps([reward]), json.dumps([source])))
    db.execute("UPDATE acquisitions SET source_refs_json=?", (json.dumps([source]),))
    assert _read(client)["items"] == []


@pytest.mark.parametrize("mutation", [
    "none", "missing_primary", "wrong_anchor", "bad_review", "other_stage", "hidden_primary", "revoked",
])
def test_reviewed_companion_is_bound_to_its_primary_award_and_exact_stage(mounted, mutation):
    client, db, state = mounted
    ref = {**SOURCE, "source_id": f"acquisition_review:{VARIANT}",
           "license": "project-authored summary", "usage_restrictions": "guide corroboration"}
    primary, extra = (_reward(m, source=ref, level="guide", amount=a) for m, a in ((VARIANT, 1), (OTHER, 5)))
    db.execute("DELETE FROM acquisitions WHERE entity_id=?", (OTHER,))
    db.execute("UPDATE acquisitions SET source_refs_json=?,source_record_id='original-record'", (json.dumps([ref]),))
    if mutation == "wrong_anchor":
        db.execute("UPDATE acquisitions SET source_entity_id=?", (ALIAS,))
    elif mutation == "bad_review":
        state.detail_projection_service.repository._current_manifest["options"].pop("acquisition_followup")
    elif mutation == "other_stage":
        extra["reward_ref_id"] = "er:quest-reward:test:stage:elsewhere:goods:3"
    db.execute("UPDATE quest_stages SET rewards_json=? WHERE display_order=2",
               (json.dumps([extra] if mutation == "missing_primary" else [primary, extra]),))
    if mutation in {"hidden_primary", "revoked"}:
        assert _read(client, OTHER)["total"] == 1
        if mutation == "hidden_primary":
            state.catalog_service.article_names.pop(ITEM)
        else:
            state.detail_projection_service.repository._current_manifest["options"].pop("acquisition_followup")
    result = _read(client, OTHER)
    if mutation == "none":
        item, = result["items"]
        assert (item["amount"], item["reward_id"], item["evidence_level"]) == (5, OTHER, "guide")
        assert _read(client)["items"][0]["amount"] == 1
    else:
        assert result["items"] == []

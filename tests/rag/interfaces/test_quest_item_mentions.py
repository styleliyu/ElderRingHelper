"""Local synthetic quest inputs; the returned mention list cannot establish acquisition."""
from hashlib import sha256
import json

import pytest

from elden_rag.application.facade import FacadeErrorCode, KnowledgeFacadeError
from elden_rag.interfaces.quest_rewards import install_quest_rewards
from elden_rag.storage import quest_places
from tests.rag.interfaces.test_quest_places import (
    ACTOR, GUIDE, LOCAL, MEMBER, MENTION, QUEST, STEP, TEXT, _field, _source, mounted,
)
from tests.rag.interfaces.test_quest_rewards import _reward


pytestmark = pytest.mark.synthetic_contract
ITEM, VARIANT, OTHER = "er:accessory:100", "er:accessory:101", "er:accessory:102"
PARAM = _source("local_regulation")
ZH = _source("questpath_lang_zh_cn")


@pytest.fixture
def library(mounted, monkeypatch):
    client, db, state = mounted
    install_quest_rewards(client.app)
    monkeypatch.setattr(quest_places, "_LOT_SOURCE", quest_places._digest(PARAM))
    db.execute("ALTER TABLE entities ADD COLUMN verification_status")
    db.execute("ALTER TABLE quest_stages ADD COLUMN next_zh")
    db.execute("ALTER TABLE quest_stages ADD COLUMN recap_en")
    db.execute("ALTER TABLE quest_stages ADD COLUMN recap_zh")
    db.execute("""CREATE TABLE acquisitions(build_id,entity_id,source_entity_id,acquisition_type,
               earliest_stage,source_refs_json,verification_status,source_record_id)""")
    for ref in (PARAM, ZH):
        db.execute("""INSERT INTO sources VALUES ('detail',:key,:source_id,:kind,:path,:revision,
            :captured_at,:game_version,:license,:usage_restrictions,NULL)""", dict(ref, key=quest_places._digest(ref)))
    catalog = state.catalog_service
    for article, members in ((ITEM, (ITEM, VARIANT)), (OTHER, (OTHER,))):
        catalog.article_types[article] = ["talisman"]
        catalog.article_names[article] = "Square"
        catalog.member_ids[article] = members
        catalog._all_entity_ids |= {article}
        for key in members:
            catalog._canonical_by_member[key] = article
            db.execute("INSERT INTO entities VALUES ('detail',?,'talisman','Square',?,'verified_by_game_id')",
                       (key, json.dumps([LOCAL, PARAM])))
    db.execute("UPDATE quest_mentions SET payload_json=json_set(payload_json,'$.entity_id',?)", (VARIANT,))
    return client, db, state


def _get(client, item=ITEM, **kwargs):
    response = client.get(f"/v1/entries/{item}/quest-rewards", **kwargs)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert not any(token in response.text for token in ("never-return", "private warning", "source_refs",
                                                        "evidence_ids", "text_sha256", "payload_json", TEXT))
    return response.json()


def _anchor(db, stage, path, text, label, item=VARIANT):
    start = text.index(label)
    payload = dict(stage_id=stage, field_path=path, start=start, end=start + len(label), label=label,
                   entity_id=item, mapping_status="mapped", review_status="reviewed",
                   text_sha256=sha256(text.encode()).hexdigest(), evidence_ids=[_field(path)["evidence_id"]])
    db.execute("INSERT INTO quest_mentions VALUES ('detail',?,?,?,?,?,'local_only')",
               (stage, path, start, start + len(label), json.dumps(payload)))


def test_item_mentions_keep_exact_actor_item_and_language_without_creating_a_reward(library):
    client, db, state = library
    assert not _get(client, OTHER)["mentions"] and not state.calls
    page = _get(client)
    assert page["availability"] == "empty" and page["total"] == 0 and page["items"] == []
    assert page["mentions"] == [{
        "item_id": VARIANT, "relation": "text_mention", "evidence_level": "guide",
        "mention_languages": ["en"], "mention_fields": ["next"],
        "quest_id": QUEST, "quest_name": "Quest", "quest_name_en": "Quest", "scope": "dlc",
        "stage_id": MENTION, "display_order": 1, "title_en": "Step 1", "title_zh": None,
        "has_warning": False, "script_verification_status": "unverified",
        "characters": [{"entity_id": ACTOR, "member_id": MEMBER, "name": "人物", "name_en": "Actor"}],
    }]
    sql = []
    db.set_trace_callback(sql.append)
    assert _get(client, VARIANT)["mentions"] == page["mentions"]
    assert not _get(client, OTHER)["mentions"] and _get(client) == page
    assert state.calls == [MEMBER] and not sql
    db.set_trace_callback(None)
    state.detail_projection_service.repository.verified_database_identity = (1, 2, 3, 9)
    assert _get(client) == page and state.calls == [MEMBER, MEMBER]
    db.execute("DELETE FROM sources WHERE source_id='local_regulation'")
    assert not _get(client)["mentions"] and state.calls == [MEMBER, MEMBER]


def test_multiple_languages_and_text_blocks_are_grouped_without_hidden_duplicate_fields(library):
    client, db, state = library
    db.execute("""UPDATE quest_stages SET next_zh='查阅戒指', recap_zh='查阅戒指', recap_en=next_en,
        source_refs_json=json_insert(source_refs_json,'$[#]',json(?)),
        field_evidence_json=json_insert(field_evidence_json,'$[#]',json(?),'$[#]',json(?),'$[#]',json(?))
        WHERE stage_id=?""", (json.dumps(ZH), json.dumps(_field("next_zh", ZH)),
                              json.dumps(_field("recap_en", GUIDE)), json.dumps(_field("recap_zh", ZH)), MENTION))
    _anchor(db, MENTION, "next_zh", "查阅戒指", "戒指")
    _anchor(db, MENTION, "recap_en", TEXT, "Square")
    _anchor(db, STEP, "warning_en", "private warning", "warning")
    first, next_step = _get(client)["mentions"]
    assert first["mention_languages"] == ["zh", "en"] and first["mention_fields"] == ["next"]
    assert next_step["stage_id"] == STEP and next_step["mention_fields"] == ["warning"]
    assert state.calls == [MEMBER]


def test_proven_award_excludes_only_the_same_member_and_step(library):
    client, db, state = library
    catalog = state.catalog_service
    catalog.article_names[MEMBER] = "Actor"
    catalog.article_types[MEMBER] = ["character"]
    catalog.member_ids.update({ACTOR: (ACTOR,), MEMBER: (MEMBER,)})
    catalog._all_entity_ids |= {MEMBER}
    catalog._canonical_by_member[MEMBER] = MEMBER
    award = _reward(VARIANT, source=GUIDE, level="guide")
    db.execute("UPDATE quest_stages SET rewards_json=? WHERE stage_id=?", (json.dumps([award]), MENTION))
    db.execute("""INSERT INTO acquisitions VALUES
        ('detail',?,?,'quest_reward',?,?,'pending_region',?)""",
        (VARIANT, MEMBER, MENTION, json.dumps([GUIDE]), award["reward_ref_id"]))
    _anchor(db, STEP, "warning_en", "private warning", "warning")
    page = _get(client)
    assert page["total"] == 1 and page["availability"] == "available"
    assert [row["stage_id"] for row in page["items"]] == [MENTION]
    assert [row["stage_id"] for row in page["mentions"]] == [STEP]

    def unavailable(_):
        raise KnowledgeFacadeError(FacadeErrorCode.INTERNAL_ERROR)

    original = state.knowledge_facade.get_entry_detail
    state.knowledge_facade.get_entry_detail = unavailable
    failed = _get(client)
    assert failed["items"] == page["items"] and not failed["mentions"]
    state.knowledge_facade.get_entry_detail = original
    db.execute("DELETE FROM quest_mentions")
    dropped = _get(client)
    assert dropped["items"] == page["items"] and dropped["mentions"] == []


@pytest.mark.parametrize("statement", [
    "UPDATE quest_mentions SET visibility='hidden'",
    "UPDATE quest_mentions SET build_id='other'",
    "UPDATE quest_mentions SET payload_json=json_set(payload_json,'$.mapping_status','ambiguous')",
    "UPDATE quest_mentions SET payload_json=json_set(payload_json,'$.review_status','pending')",
    "UPDATE quest_mentions SET payload_json=json_set(payload_json,'$.text_sha256','wrong')",
    "UPDATE quest_mentions SET payload_json=json_set(payload_json,'$.evidence_ids[0]','er:quest-evidence:test.title_en')",
    "UPDATE quest_mentions SET payload_json=json_set(payload_json,'$.field_path','recap_en')",
    "UPDATE quest_mentions SET payload_json='{}'",
    "UPDATE quest_stages SET next_en='Another sentence' WHERE display_order=1",
    "UPDATE quest_stages SET visibility='hidden'",
    "UPDATE questlines SET build_id='other'",
    "DELETE FROM questline_characters",
    "UPDATE entities SET entity_type='item' WHERE entity_type='talisman'",
    "UPDATE entities SET verification_status='unknown'",
    "UPDATE entities SET source_refs_json='[]' WHERE entity_type='talisman'",
    "UPDATE entities SET source_refs_json=json_insert(source_refs_json,'$[#]',json_extract(source_refs_json,'$[0]'))",
    "INSERT INTO entities SELECT * FROM entities WHERE entity_type='talisman'",
    "UPDATE sources SET revision='withdrawn' WHERE source_id='questpath_lang_en'",
    "UPDATE sources SET source_key='withdrawn' WHERE source_id='local_game_en_text'",
    "DROP TABLE quest_mentions",
])
def test_missing_or_unbound_item_text_does_not_trigger_character_reads(library, statement):
    client, db, state = library
    db.execute(statement)
    page = _get(client)
    assert page["availability"] == "empty" and not page["mentions"] and not state.calls


@pytest.mark.parametrize("failure", [
    "old_build", "not_found", "unavailable", "other_member", "missing_step", "removed_link", "changed_text",
    "hidden_item", "hidden_actor", "other_item_type", "other_article", "overlap",
])
def test_only_reachable_exact_actors_and_catalog_members_are_kept(library, failure):
    client, db, state = library
    catalog = state.catalog_service
    original = state.knowledge_facade.get_entry_detail

    def broken(request):
        response = original(request)
        if failure == "old_build":
            response.build_id = "old"
        elif failure == "other_member":
            response.entry.entity_id = ACTOR
        elif failure == "missing_step":
            response.sections = ()
        elif failure in ("removed_link", "changed_text"):
            data = response.sections[0].data
            updates = {"mentions": ()} if failure == "removed_link" else {"next_en": TEXT + " changed"}
            stages = tuple(stage.model_copy(update=updates) for stage in data.stages)
            section = response.sections[0].model_copy(update={"data": data.model_copy(update={"stages": stages})})
            response.sections = (section,)
        elif failure in ("not_found", "unavailable"):
            code = FacadeErrorCode.NOT_FOUND if failure == "not_found" else FacadeErrorCode.INTERNAL_ERROR
            raise KnowledgeFacadeError(code)
        return response

    if failure == "hidden_item":
        catalog.member_ids[ITEM] = (ITEM,)
    elif failure == "hidden_actor":
        del catalog.article_names[ACTOR]
    elif failure == "other_item_type":
        catalog.article_types[ITEM] = ["weapon"]
    elif failure == "other_article":
        catalog._canonical_by_member[VARIANT] = OTHER
    elif failure == "overlap":
        db.execute("INSERT INTO quest_mentions SELECT * FROM quest_mentions")
    state.knowledge_facade.get_entry_detail = broken
    assert not _get(client)["mentions"]


def test_warm_lookup_still_requires_all_read_permissions_and_rechecks_the_reader(library):
    client, _, state = library
    assert _get(client)["mentions"] and state.calls == [MEMBER]
    assert not _get(client, headers={"x-forwarded-for": "127.0.0.1"})["mentions"]
    assert not _get(client, headers={"cf-connecting-ip": "127.0.0.1"})["mentions"]
    state.ui_config.quest_player_enabled = False
    assert not _get(client)["mentions"]
    state.ui_config.quest_player_enabled = True
    repo = state.detail_projection_service.repository
    repo._current_manifest["options"]["withdrawn"] = True
    assert not _get(client)["mentions"]
    del repo._current_manifest["options"]["withdrawn"]
    assert state.calls == [MEMBER]
    state.knowledge_facade = None
    assert not _get(client)["mentions"]


def test_missing_or_malformed_requests_are_private(library):
    client, _, state = library
    for path, status in (("er:goods:0/quest-rewards", 404), (ITEM + "/quest-rewards?extra=1", 422)):
        response = client.get("/v1/entries/" + path)
        assert response.status_code == status and response.headers["cache-control"] == "private, no-store"
    assert not state.calls

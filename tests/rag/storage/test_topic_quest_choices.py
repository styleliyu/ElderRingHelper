"""Synthetic ownership, visibility and source boundaries for the batch quest topic."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest

from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.topic_quest_choices import choice_bindings, quest_choices_available


pytestmark = pytest.mark.synthetic_contract
GUIDE = json.loads(Path("config/quest_sources.json").read_bytes())["import_sources"]["questpath_lang"]
SOURCE = dict(
    source_id="questpath_lang_en", kind="fact", path="private/guide", revision=GUIDE["revision"],
    captured_at="2026-01-01", game_version=None, license="MIT", usage_restrictions=GUIDE["usage_restrictions"],
)
QUEST = "er:quest:synthetic"
ACTOR = "er:npc:1"
START, FIRST, SECOND = (QUEST + ":stage:" + key for key in ("a", "b", "c"))


def _fields(*names, level="guide"):
    return json.dumps([dict(
        field_path=key, evidence_id="er:quest-evidence:synthetic." + key,
        level=level, source_refs=[] if level == "unknown" else [SOURCE],
    ) for key in names])


@pytest.fixture()
def mounted():
    repo = object.__new__(DetailReadOnlyRepository)
    repo._current_manifest = {
        "active_build_id": "detail", "database_sha256": "a" * 64,
        "options": {"quest_enabled": True, "detail_game_version": "1.17.1"},
    }
    repo._overlay_mode = repo.public_only = repo.is_mod_guide = False
    repo.verified_database_identity = (1, 2, 3, 4)
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        repo._connection = db
        db.executescript("""
            CREATE TABLE sources(build_id,source_id,kind,path,revision,captured_at,game_version,license,
                                 usage_restrictions,dataset);
            CREATE TABLE entities(build_id,entity_id,entity_type);
            CREATE TABLE questlines(build_id,quest_id,visibility,name_zh,scope,character_names_json,
                                    character_entity_ids_json,source_refs_json,field_evidence_json);
            CREATE TABLE questline_characters(build_id,quest_id,character_entity_id,visibility);
            CREATE TABLE quest_stages(build_id,quest_id,stage_id,visibility,display_order,title_zh,
                script_verification_status,source_refs_json,field_evidence_json,conditions_json DEFAULT '[]',
                state_changes_json DEFAULT '[]',rewards_json DEFAULT '[]',location_names_json DEFAULT '[]',
                location_entity_ids_json DEFAULT '[]');
            CREATE TABLE quest_transitions(build_id,quest_id,transition_id,visibility,transition_type,
                from_stage_id,to_stage_id,condition_ids_json,branch_group,source_refs_json,field_evidence_json);
            CREATE TABLE quest_dialogue_links(build_id,stage_id,dialogue_link_id,source_refs_json,field_evidence_json);
        """)
        db.execute("""INSERT INTO sources VALUES ('detail',:source_id,:kind,:path,:revision,:captured_at,
                       :game_version,:license,:usage_restrictions,NULL)""", SOURCE)
        db.execute("INSERT INTO entities VALUES ('detail',?,'character')", (ACTOR,))
        db.execute("INSERT INTO questline_characters VALUES ('detail',?,?,'local_only')", (QUEST, ACTOR))
        refs = json.dumps([SOURCE])
        db.execute("""INSERT INTO questlines VALUES ('detail',?,'public_only','测试','dlc',?,?,?,?)""",
                   (QUEST, json.dumps(["Actor"]), json.dumps([ACTOR]), refs,
                    _fields("name_zh", "scope", "character_names", "character_entity_ids")))
        for index, stage in enumerate((START, FIRST, SECOND)):
            evidence = json.loads(_fields("title_zh", "display_order"))
            evidence.extend(json.loads(_fields("script_verification_status", level="unknown")))
            db.execute("""INSERT INTO quest_stages(build_id,quest_id,stage_id,visibility,display_order,
                          title_zh,script_verification_status,source_refs_json,field_evidence_json)
                          VALUES ('detail',?,?,?,?,'阶段','unverified',?,?)""",
                       (QUEST, stage, "public_only" if index else "local_only", index, refs, json.dumps(evidence)))
        for kind, target in (("exclusive", FIRST), ("failure", SECOND), ("optional", FIRST), ("normal", FIRST)):
            branch = "choice" if kind == "exclusive" else None
            paths = ["from_stage_id", "to_stage_id", "transition_type"] + (["branch_group"] if branch else [])
            db.execute("""INSERT INTO quest_transitions
                       VALUES ('detail',?,?,'local_only',?,?,?,'[]',?,?,?)""",
                       (QUEST, "er:quest-transition:" + kind, kind, START, target, branch, refs,
                        _fields(*paths, level="reviewed_derivation")))
        yield repo, db


def test_single_batch_includes_only_bound_choices_at_constant_query_count(mounted, monkeypatch):
    repo, db = mounted
    for method in ("questline_by_id", "questlines_for_character", "quest_stages_for_quest",
                   "quest_transitions_for_quest", "get_entity"):
        monkeypatch.setattr(repo, method, lambda *_: pytest.fail("per-entry query"))
    for expected in (2, 42):
        statements = []
        db.set_trace_callback(statements.append)
        rows = choice_bindings(repo)
        db.set_trace_callback(None)
        assert len(rows) == expected
        assert {row.transition.transition_type for row in rows} == {"exclusive", "failure"}
        assert all(row.source.stage_id == START and row.character_ids == (ACTOR,) for row in rows)
        assert len([s for s in statements if s.strip().startswith("SELECT")]) == 6
        if expected == 2:
            db.executemany("""INSERT INTO quest_transitions
                SELECT build_id,quest_id,transition_id||?,visibility,transition_type,from_stage_id,to_stage_id,
                condition_ids_json,branch_group,source_refs_json,field_evidence_json FROM quest_transitions
                WHERE transition_id='er:quest-transition:failure'""", [(index,) for index in range(40)])


@pytest.mark.parametrize("gate", [
    "public_only", "is_mod_guide", "_closed", "_overlay_mode", "verified_database_identity",
    "quest_enabled", "detail_game_version", "dataset_id", "uses", "withdrawn", "database_sha256",
])
def test_denied_profile_rejected_before_any_query(mounted, gate):
    repo, db = mounted
    options = dict(quest_enabled=False, detail_game_version="other", dataset_id="foreign", uses=["display"],
                   withdrawn=True)
    if gate in options:
        repo._current_manifest["options"][gate] = options[gate]
    elif gate == "database_sha256":
        repo._current_manifest[gate] = "incomplete"
    else:
        setattr(repo, gate, None if gate == "verified_database_identity" else True)
    statements = []
    db.set_trace_callback(statements.append)
    assert not quest_choices_available(repo)
    assert not choice_bindings(repo)
    assert not statements


@pytest.mark.parametrize("sql", [
    "DROP TABLE quest_dialogue_links",
    "DROP TABLE quest_transitions",
    "ALTER TABLE quest_stages DROP COLUMN source_refs_json",
    "ALTER TABLE questline_characters DROP COLUMN visibility",
])
def test_incomplete_schema_is_unavailable(mounted, sql):
    repo, db = mounted
    db.execute(sql)
    assert not quest_choices_available(repo) and not choice_bindings(repo)


@pytest.mark.parametrize("sql", [
    "UPDATE questlines SET visibility='withheld'",
    "UPDATE questlines SET build_id='other'",
    "UPDATE questline_characters SET build_id='other'",
    "UPDATE questline_characters SET visibility='withheld'",
    "UPDATE questline_characters SET character_entity_id='er:npc:2'",
    "UPDATE entities SET entity_type='boss'",
    "UPDATE entities SET build_id='other'",
    "UPDATE quest_stages SET visibility='withheld' WHERE display_order=0",
    "UPDATE quest_stages SET quest_id='er:quest:other' WHERE display_order=0",
    "UPDATE quest_stages SET script_verification_status='verified' WHERE display_order=0",
    "UPDATE quest_transitions SET build_id='other'",
    "UPDATE quest_transitions SET visibility='withheld'",
    "UPDATE quest_transitions SET to_stage_id=from_stage_id",
    "UPDATE quest_transitions SET source_refs_json='[]'",
    "UPDATE quest_transitions SET field_evidence_json='not-json'",
    "UPDATE questlines SET field_evidence_json='[]'",
    "UPDATE sources SET revision='other'",
    "UPDATE sources SET usage_restrictions='withdrawn'",
    "UPDATE sources SET dataset='other'",
    "UPDATE sources SET build_id='other'",
    "DELETE FROM sources",
])
def test_missing_or_invalid_build_scope_visibility_evidence_and_actor_are_not_backfilled(mounted, sql):
    repo, db = mounted
    db.execute(sql)
    assert not choice_bindings(repo)


@pytest.mark.parametrize(("field", "changed"), [
    ("usage_restrictions", "index only"), ("usage_restrictions", "test only"),
    ("license", "public domain"), ("revision", "f" * 40),
])
def test_even_matching_rewritten_source_and_embedded_references_cannot_grant_permission(mounted, field, changed):
    repo, db = mounted
    original = json.dumps(SOURCE[field])[1:-1]
    db.execute(f"UPDATE sources SET {field}=?", (changed,))
    for table in ("questlines", "quest_stages", "quest_transitions"):
        db.execute(f"""UPDATE {table} SET source_refs_json=replace(source_refs_json,?,?),
                       field_evidence_json=replace(field_evidence_json,?,?)""", (original, changed, original, changed))
        row = db.execute(f"SELECT source_refs_json FROM {table} LIMIT 1").fetchone()
        assert json.loads(row[0])[0][field] == changed
    assert not choice_bindings(repo)


@pytest.mark.parametrize("sql", [
    "UPDATE quest_stages SET visibility='withheld' WHERE display_order=1",
    "UPDATE quest_stages SET build_id='other' WHERE display_order=1",
    "UPDATE quest_stages SET field_evidence_json='[]' WHERE display_order=1",
    "UPDATE quest_transitions SET branch_group=NULL WHERE transition_type='exclusive'",
    "UPDATE quest_transitions SET to_stage_id='er:quest:other:stage:s1' WHERE transition_type='exclusive'",
    "UPDATE quest_transitions SET transition_id='er:other:type' WHERE transition_type='exclusive'",
    "UPDATE quest_transitions SET transition_id='er:quest-transition:../secret' WHERE transition_type='exclusive'",
    "UPDATE quest_transitions SET transition_id='er:quest-transition:'||hex(zeroblob(100)) WHERE transition_type='exclusive'",
    "INSERT INTO quest_transitions SELECT * FROM quest_transitions WHERE transition_type='exclusive'",
])
def test_a_broken_sibling_cannot_erase_or_retarget_a_valid_failure(mounted, sql):
    repo, db = mounted
    db.execute(sql)
    row, = choice_bindings(repo)
    assert row.transition.transition_type == "failure" and row.target.stage_id == SECOND


def test_condition_must_be_supported_on_the_exact_origin_and_guide_cannot_prove_script(mounted):
    repo, db = mounted
    condition = dict(condition_id="er:quest-condition:test", condition_type="guide_instruction", summary_en="Guide",
                     field_evidence=json.loads(_fields("condition_type", "summary_en")))
    db.execute("""UPDATE quest_transitions SET condition_ids_json=?,field_evidence_json=?
               WHERE transition_type='failure'""", (json.dumps([condition["condition_id"]]),
               _fields("condition_ids", "from_stage_id", "to_stage_id", "transition_type")))
    db.execute("UPDATE quest_stages SET conditions_json=? WHERE display_order=2", (json.dumps([condition]),))
    assert [row.transition.transition_type for row in choice_bindings(repo)] == ["exclusive"]
    db.execute("UPDATE quest_stages SET conditions_json=? WHERE display_order=0", (json.dumps([condition]),))
    assert len(choice_bindings(repo)) == 2
    db.execute("UPDATE quest_transitions SET field_evidence_json=? WHERE transition_type='failure'",
               (_fields("condition_ids", "from_stage_id", "to_stage_id", "transition_type", level="game_script"),))
    assert [row.transition.transition_type for row in choice_bindings(repo)] == ["exclusive"]

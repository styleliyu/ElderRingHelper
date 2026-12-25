"""Exercise only synthetic guide builds, including deliberately incomplete read schemas."""

from contextlib import closing
from dataclasses import FrozenInstanceError
import json
import sqlite3

import pytest

from elden_rag.storage.guide_links import GuideLinkIndex, guide_dataset_id


pytestmark = pytest.mark.synthetic_contract
SWORD = "er:weapon:river-guide-sword"
SKILL = "er:skill:river-guide-current"
ASH = "er:ash_of_war:river-guide-foam"
SHIELD = "er:shield:river-guide-buckler"
OTHER = "er:item:river-guide-bell"

_SCHEMA = """
CREATE TABLE entities (build_id, entity_id, entity_type, subcategory, name_zh, name_en,
                       source_refs_json, description);
CREATE TABLE chunk_entities (build_id, entity_id, chunk_id, method);
CREATE TABLE chunks (build_id, chunk_id, language, rule_version, text, sources_json);
CREATE TABLE guide_links (build_id, source_id, target_id, kind, evidence_id,
                          evidence_zh, evidence_en, qualifier_zh, qualifier_en);
"""


@pytest.fixture
def database():
    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
        db.executescript(_SCHEMA)
        for key in (SWORD, SKILL, ASH, SHIELD, OTHER):
            name = key.rsplit("-", 1)[1]
            refs = json.dumps([{"dataset": "river-guide", "table": "mod_guide", "record_ids": [key]}])
            db.execute("INSERT INTO entities VALUES(?,?,?,?,?,?,?,?)", (
                "b", key, key.split(":")[1], "mod_guide", "词条" + name, name, refs, "说明文字" + name,
            ))
            db.execute("INSERT INTO chunk_entities VALUES('b',?,?,'direct')", (key, name))
            db.execute("INSERT INTO chunks VALUES('b',?,'en','mod-guide-v1',?,?)",
                       (name, name + "\n\nGuide prose for " + name, refs))
        yield db


def _add(db, source=SWORD, target=SKILL, kind="default_skill", *, build="b",
         evidence=SWORD, zh="说明文字sword", en="prose for sword", qualifier=(None, None)):
    db.execute("INSERT INTO main.guide_links VALUES(?,?,?,?,?,?,?,?,?)",
               (build, source, target, kind, evidence, zh, en, *qualifier))


def test_build_bound_direct_and_reverse_sets_exclude_invalid_and_unverified_rows(database):
    db = database
    _add(db)
    _add(db)
    _add(db, SHIELD, SKILL, "fixed_skill", evidence=SKILL, zh="说明文字current",
         en="prose for current", qualifier=("限试验版", "Test version only"))
    _add(db, SWORD, ASH, "compatible_ash")
    _add(db, SWORD, OTHER, "related")
    _add(db, kind="unknown")
    _add(db, target=SWORD, kind="related")
    _add(db, target=ASH, kind="fixed_skill")
    _add(db, target=SKILL, kind="compatible_ash")
    _add(db, target="er:skill:river-guide-unlisted")
    _add(db, kind="fixed_skill", build="old")
    _add(db, kind="fixed_skill", evidence=OTHER, zh="说明文字bell", en="prose for bell")
    _add(db, kind="fixed_skill", en="prose for current")
    _add(db, kind="fixed_skill", zh="未经核实")
    _add(db, kind="fixed_skill", qualifier=("仅测试", None))
    _add(db, kind="fixed_skill", qualifier=("", "Test only"))
    _add(db, kind="fixed_skill", qualifier=("限定", "line\nbreak"))
    db.execute("PRAGMA query_only=ON")
    index = GuideLinkIndex.load(db, "b", "river-guide")
    assert len(index.links) == 4
    assert {r.kind for r in index.by_entity[SWORD]} == {"compatible_ash", "default_skill", "related"}
    assert {r.source_id for r in index.by_entity[SKILL]} == {SHIELD, SWORD}
    assert index.by_entity[SHIELD][0].qualifier_en == "Test version only"
    with pytest.raises(FrozenInstanceError):
        index.links[0].evidence_id = OTHER
    assert not GuideLinkIndex.load(db, "old", "river-guide").links
    assert not GuideLinkIndex.load(db, "b", "different-guide").links


@pytest.mark.parametrize("change", [
    "UPDATE entities SET build_id='old' WHERE entity_type='skill'",
    "UPDATE entities SET subcategory='other' WHERE entity_type='skill'",
    "UPDATE entities SET source_refs_json='invalid' WHERE entity_type='skill'",
    """UPDATE entities SET source_refs_json='[{"dataset":"foreign-guide","table":"mod_guide"}]'""",
    "UPDATE entities SET name_zh=NULL WHERE entity_type='skill'",
    "UPDATE entities SET entity_type='shield' WHERE entity_type='skill'",
    "UPDATE chunks SET language='zh-CN'",
    "UPDATE chunks SET sources_json=replace(sources_json,'river-guide','other-guide')",
    "UPDATE chunks SET sources_json=replace(sources_json,'-sword','-foam')",
    "UPDATE chunks SET rule_version='other'",
    "UPDATE chunk_entities SET method='inferred'",
    "ALTER TABLE guide_links RENAME COLUMN kind TO unsupported",
])
def test_unbound_data_and_old_schemas_do_not_leak(database, change):
    _add(database)
    database.execute(change)
    assert not GuideLinkIndex.load(database, "b", "river-guide").links


def test_reads_only_the_main_table_never_a_baseline_or_view(database):
    db = database
    _add(db)
    db.execute("ATTACH DATABASE ':memory:' AS baseline")
    db.execute("CREATE TABLE baseline.guide_links AS SELECT * FROM main.guide_links")
    db.execute("CREATE TEMP TABLE guide_links AS SELECT * FROM main.guide_links")
    db.execute("UPDATE temp.guide_links SET kind='fixed_skill'")
    assert [r.kind for r in GuideLinkIndex.load(db, "b", "river-guide").links] == ["default_skill"]
    db.execute("ALTER TABLE main.guide_links RENAME TO previous_links")
    assert not GuideLinkIndex.load(db, "b", "river-guide").links
    db.execute("CREATE VIEW main.guide_links AS SELECT * FROM previous_links")
    assert not GuideLinkIndex.load(db, "b", "river-guide").links


def test_guide_identity_requires_the_reviewed_dataset_format():
    assert guide_dataset_id({"chunk_version": "mod-guide-v1", "dataset_id": "river-guide"}) == "river-guide"
    for dataset in ("river", "bad/-guide", "River-guide", 4, None):
        assert guide_dataset_id({"chunk_version": "mod-guide-v1", "dataset_id": dataset}) is None
    assert guide_dataset_id({"chunk_version": "custom", "dataset_id": "river-guide"}) is None

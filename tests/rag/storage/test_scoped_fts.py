"""Small real-SQL regressions for scope-before-budget and shared evidence."""
import sqlite3
import pytest

from elden_rag.storage import ReadOnlyRepository


@pytest.fixture
def repository():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript("""
        CREATE TABLE chunks(build_id TEXT,chunk_id TEXT,title TEXT,text TEXT,publicly_releasable INTEGER);
        CREATE VIRTUAL TABLE chunks_fts USING fts5(text,content='chunks',content_rowid='rowid');
        CREATE TABLE entities(build_id TEXT,entity_id TEXT,entity_type TEXT,is_dlc INTEGER);
        CREATE TABLE chunk_entities(build_id TEXT,chunk_id TEXT,entity_id TEXT,method TEXT,matched_value TEXT);
        CREATE TABLE aliases(build_id TEXT,alias_id TEXT,entity_id TEXT,alias TEXT,normalized_alias TEXT,alias_type TEXT);
        INSERT INTO chunks VALUES ('test','a','NPC dialogue','embers',1),('test','b','item description','embers embers',1);
        INSERT INTO chunks_fts(chunks_fts) VALUES('rebuild');
        INSERT INTO entities VALUES ('test','actor','character',0),('test','weapon','weapon',0),('test','dlc','weapon',1);
        INSERT INTO chunk_entities VALUES ('test','a','actor','reviewed','actor'),('test','a','weapon','reviewed','weapon'),('test','b','dlc','reviewed','dlc');
        INSERT INTO aliases VALUES ('test','a','actor','Ember Mark','ember mark','name_en'),('test','b','weapon','Ember Mark','ember mark','name_en'),('test','c','dlc','Ember Mark','ember mark','name_en');
    """)
    for column in ReadOnlyRepository._JSON_COLUMNS["chunks"]:
        connection.execute(f"ALTER TABLE chunks ADD COLUMN {column} TEXT")
    for column in ("name_zh", "name_en", "name_zh_normalized", "name_en_normalized", "subcategory", "source_refs_json"):
        connection.execute(f"ALTER TABLE entities ADD COLUMN {column} TEXT")
    connection.execute("UPDATE entities SET name_en='Ember Mark',name_en_normalized='ember mark',subcategory=entity_type")
    repo = object.__new__(ReadOnlyRepository)
    repo._connection = connection
    repo._current_manifest = {"active_build_id": "test"}
    repo.public_only = False
    yield repo
    connection.close()


@pytest.mark.parametrize("scope,expected", [("base", "weapon"), ("dlc", "dlc")])
def test_scoped_result_survives_global_candidate_limit(repository, scope, expected):
    rows = repository.search_chunks_fts('"embers"', limit=1, entity_types=("weapon",), content_scope=scope)
    assert [r["matched_entity_id"] for r in rows] == [expected]
    if scope == "base":
        # Filtering result type must retain a weapon's linked NPC dialogue.
        assert rows[0]["title"] == "NPC dialogue"


def test_identity_boundary_precedes_budget_and_unknown_scope_stays_empty(repository):
    assert [r["matched_entity_id"] for r in repository.search_chunks_fts('"embers"', limit=1, entity_ids=("weapon",))] == ["weapon"]
    assert repository.search_chunks_fts('"embers"', limit=1, entity_types=("sorcery",)) == ()
    with pytest.raises(ValueError, match="content_scope"):
        repository.search_chunks_fts('"embers"', content_scope="invalid")


def test_scope_is_bound_as_data_and_public_visibility_is_independent(repository):
    assert repository.search_chunks_fts('"embers"', entity_types=("weapon') OR 1=1 --",)) == ()
    repository._connection.execute("UPDATE chunks SET publicly_releasable=0 WHERE chunk_id='a'")
    repository.public_only = True
    assert repository.search_chunks_fts('"embers"', content_scope="base", entity_types=("weapon",)) == ()


@pytest.mark.parametrize("method,query", [("find_alias_matches", "Ember Mark"), ("find_name_contains", "Ember")])
def test_name_candidate_budget_is_also_within_selected_scope(repository, method, query):
    rows = getattr(repository, method)(query, limit=1, entity_types=("weapon",), content_scope="dlc")
    assert [row["entity_id"] for row in rows] == ["dlc"]


@pytest.mark.parametrize("method,query,id_key", [
    ("find_alias_matches", "Ember Mark", "entity_id"),
    ("find_name_contains", "Ember", "entity_id"),
    ("search_chunks_fts", '"embers"', "matched_entity_id"),
])
def test_detailed_selected_range_precedes_every_sql_budget(repository, method, query, id_key):
    search = getattr(repository, method)
    rows = search(query, limit=1, allowed_entity_ids=frozenset({"weapon"}))
    assert [row[id_key] for row in rows] == ["weapon"]
    assert search(query, limit=1, allowed_entity_ids=frozenset()) == ()
    assert search(query, allowed_entity_ids=frozenset({"weapon') OR 1=1 --"})) == ()


@pytest.mark.parametrize("public", [False, True])
def test_alias_mentions_filter_before_limit_and_preserve_longest_first(repository, public):
    db = repository._connection
    for column in ("identity_id", "form_id", "identity_primary"):
        db.execute(f"ALTER TABLE entities ADD COLUMN {column} TEXT")
    db.executescript("""
        DELETE FROM aliases;
        CREATE UNIQUE INDEX test_alias_key ON aliases(alias_id);
        CREATE INDEX test_alias_entity ON aliases(build_id,entity_id);
        UPDATE entities SET subcategory='arrow' WHERE entity_id='dlc';
        INSERT INTO aliases VALUES
        ('test','a','actor','Mark','mark','name_en'),
        ('test','b','weapon','Ember Mark','ember mark','name_en'),
        ('test','c','dlc','Rare Ember Mark','rare ember mark','name_en'),
        ('other','d','actor','Find Rare Ember Mark','find rare ember mark','name_en');
    """)
    repository.public_only = public
    query = "Find RARE Ember Mark"
    expected = ["weapon", "actor"] if public else ["dlc", "weapon", "actor"]
    assert [r["entity_id"] for r in repository.find_alias_mentions(query)] == expected
    assert [r["entity_id"] for r in repository.find_alias_mentions(query, limit=1)] == expected[:1]
    assert repository.find_alias_mentions("absent") == ()

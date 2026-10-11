from contextlib import closing
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from rebind_detail_candidate import verify_contract


def database(build_id: str) -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table chunks(chunk_id text primary key, build_id text, document_ids_json text, content text);
        create table chunk_entities(chunk_id text, entity_id text, build_id text);
        create table entities(entity_id text primary key, entity_type text, name_zh text, name_en text, build_id text);
        create table sources(source_key text primary key, origin text, build_id text);
    """)
    db.execute("insert into chunks values ('c1', ?, '[]', 'evidence')", (build_id,))
    db.execute("insert into chunk_entities values ('c1', 'e1', ?)", (build_id,))
    db.execute("insert into entities values ('e1', 'boss', '角色', 'Character', ?)", (build_id,))
    db.execute("insert into sources values ('s1', 'source', ?)", (build_id,))
    return db


def test_rebind_allows_build_id_changes_and_detail_only_entities() -> None:
    with closing(database("rag")) as rag, closing(database("detail")) as detail:
        detail.execute("insert into entities values ('e2', 'item', '物品', 'Item', 'detail')")
        detail.execute("insert into sources values ('s2', 'new', 'detail')")
        result = verify_contract(rag, detail)
        assert result["retrieval_projection_equal"]
        assert result["retrieval_entities_preserved"] == 1


@pytest.mark.parametrize("mutation,reason", [
    ("update chunks set content='changed'", "projection differs"),
    ("delete from chunk_entities", "projection differs"),
    ("delete from entities", "identity is missing"),
    ("update entities set name_en='Another character'", "identity is missing"),
    ("update entities set entity_type='item'", "identity is missing"),
    ("delete from sources", "source is missing"),
    ("update sources set origin='changed'", "source is missing"),
])
def test_rebind_rejects_contract_drift(mutation: str, reason: str) -> None:
    with closing(database("rag")) as rag, closing(database("detail")) as detail:
        detail.execute(mutation)
        with pytest.raises(ValueError, match=reason):
            verify_contract(rag, detail)


def test_rebind_rejects_a_quest_character_missing_from_retrieval() -> None:
    with closing(database("rag")) as rag, closing(database("detail")) as detail:
        detail.executescript("""
            create table questlines(quest_id text);
            create table questline_characters(character_entity_id text);
            insert into questline_characters values ('missing');
            create table quest_search_documents(entity_id text);
            create table quest_stages(location_entity_ids_json text,rewards_json text);
            create table quest_dialogue_links(document_id text,speaker_entity_id text);
        """)
        with pytest.raises(ValueError, match="Quest references"):
            verify_contract(rag, detail)

"""Quoted proper names should survive the two metadata-only mention paths."""

from __future__ import annotations

import sqlite3
import threading

import pytest

from elden_rag.domain.alias_keys import alias_text, compact_alias_key
from elden_rag.retrieval.base import normalize_query
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.storage import ReadOnlyRepository


def _resolver(**names: str) -> MentionResolver:
    return MentionResolver(entities={key: {"entity_id": key, "name_zh": name} for key, name in names.items()})


@pytest.mark.parametrize("name", [
    "银钟澄羽", "“银钟”澄羽", "「银钟」澄羽", "『银钟』澄羽", "‘银钟’澄羽", "《银钟》澄羽",
    "〈银钟〉澄羽", '"银钟"澄羽', "'银钟'澄羽", "＂银钟＂澄羽", "“ 银 钟 ” 澄 羽", "“银钟澄羽”",
])
def test_chinese_titles_preserve_source_name_and_input_span(name):
    canonical = "“银钟”澄羽"
    resolver = _resolver(long=canonical, short="银钟", other="澄羽")
    result = resolver.resolve("  请问   " + name + "的效果")
    assert result.entity_anchor_ids == ("long",)
    mention, = result.mentions
    assert mention.normalized_text == canonical
    assert mention.start == len("请问 ")
    assert mention.text == result.query[mention.start:mention.end] == normalize_query(name)
    assert mention.end == result.query.index("的效果")
    assert resolver.entities["long"]["name_zh"] == canonical


def test_offsets_cover_only_the_matching_titles_and_leave_neighbours_intact():
    result = _resolver(one="澄羽银钟", two="“晨光”林歌", three="A9银环").resolve(
        "比较澄羽「银钟」与“晨 光”林歌以及A9“银环”"
    )
    assert result.entity_anchor_ids == ("one", "two", "three")
    assert [match.text for match in result.mentions] == ["澄羽「银钟」", "“晨 光”林歌", "a9“银环”"]
    assert all(result.query[m.start:m.end] == m.text for m in result.mentions)


def test_latin_apostrophe_before_ascii_title_keeps_both_mentions():
    result = _resolver(one="O'Neil", two="“银钟”澄羽").resolve("O'Neil 与 '银钟'澄羽")
    assert result.entity_anchor_ids == ("one", "two")
    assert [m.text for m in result.mentions] == ["o'neil", "'银钟'澄羽"]


@pytest.mark.parametrize("query", [
    "O'Neil's Rune", "O’Neil’s Rune", "O‘Neil‘s Rune", "OʼNeilʼs Rune", "Ｏ＇Ｎｅｉｌ＇ｓ　Ｒｕｎｅ",
])
def test_apostrophe_style_is_interchangeable_without_removing_possessives(query):
    result = _resolver(one="O’Neil's Rune").resolve("查一下" + query + "+12")
    mention, = result.mentions
    assert mention.entity_ids == ("one",) and mention.normalized_text == "o’neil's rune"
    assert result.query[mention.start:mention.end] == normalize_query(query)


@pytest.mark.parametrize("query", [
    "ONeils Rune", "O'Neil Rune", "ProO’Neil’s Rune", "O'Neil's Runes", "O'Neil’s-Rune", "O'Neil’s/Rune",
])
def test_english_word_boundaries_and_punctuation_remain_significant(query):
    assert not _resolver(one="O’Neil's Rune").resolve(query).mentions


@pytest.mark.parametrize("query", [
    "银钟·澄羽", "银钟+澄羽", "银钟/澄羽", "银钟-澄羽", "银钟，澄羽", "银钟”澄羽", "“银钟」澄羽",
    "“大银钟”澄羽", "银钟“澄羽剑”", "银钟(澄羽)", "银钟【澄羽】",
])
def test_mismatched_or_partial_titles_cannot_bridge_meaningful_boundaries(query):
    assert not _resolver(one="银钟澄羽").resolve(query).mentions


def test_exact_name_and_equivalent_title_placement_win_before_ambiguous_fallback():
    resolver = _resolver(title="“银钟”澄羽", bare="银钟澄羽", suffix="银钟“澄羽”")
    assert resolver.resolve("银钟澄羽怎么用").entity_anchor_ids == ("bare",)
    assert resolver.resolve("“银钟”澄羽怎么用").entity_anchor_ids == ("title",)
    assert resolver.resolve("『银钟』澄羽怎么用").entity_anchor_ids == ("title",)
    assert resolver.resolve("银钟《澄羽》怎么用").entity_anchor_ids == ("suffix",)
    result = _resolver(title="“银钟”澄羽", suffix="银钟“澄羽”").resolve("银钟澄羽怎么用")
    assert result.ambiguous_terms == ("银钟澄羽",)
    assert not result.has_hard_anchor and result.identity_anchor_ids == ()
    assert set(result.mentions[0].entity_ids) == {"title", "suffix"}


def test_ambiguous_spelling_cannot_promote_a_single_partially_known_identity():
    result = MentionResolver(entities={
        "one": {"name_zh": "“银钟”澄羽", "identity_id": "only-one"},
        "two": {"name_zh": "银钟“澄羽”"},
    }).resolve("银钟澄羽")
    assert result.ambiguous_terms == ("银钟澄羽",)
    assert not result.has_hard_anchor and not result.identity_anchor_ids


def test_comparison_keeps_two_distinct_literal_names_with_the_same_folded_key():
    resolver = _resolver(title="“银钟”澄羽", bare="银钟澄羽")
    result = resolver.resolve("银钟澄羽和“银钟”澄羽有什么区别")
    assert result.entity_anchor_ids == ("bare", "title")
    assert [m.text for m in result.mentions] == ["银钟澄羽", "“银钟”澄羽"]


def test_quote_marks_do_not_make_short_names_longer():
    resolver = _resolver(short="“银钟”")
    assert resolver.resolve("银钟").entity_anchor_ids == ("short",)
    assert resolver.resolve("「银钟」").entity_anchor_ids == ("short",)
    assert not resolver.resolve("银钟在哪里").mentions


@pytest.mark.parametrize("text", ["o'neil的sage's rune", "we’ll", "『银钟』澄羽", "“silver”bell", "o‘neil‘s rune"])
def test_compact_key_keeps_word_apostrophes_and_matches_span_key(text):
    assert compact_alias_key(text) == alias_text(text).key
    if text.startswith("o"):
        assert compact_alias_key(text).count("'") == 2
    if text.startswith("we"):
        assert compact_alias_key(text) != "well"


@pytest.fixture
def repository():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE aliases(build_id, alias_id, entity_id, alias, normalized_alias, alias_type);
        CREATE TABLE entities(build_id, entity_id, identity_id, form_id, identity_primary,
                              name_zh, name_en, entity_type, subcategory, is_dlc);
        INSERT INTO entities VALUES
            ('v1','one',NULL,NULL,0,'“银钟”澄羽',NULL,'item','item',0),
            ('v1','two',NULL,NULL,0,NULL,'O’Neil’s Rune','item','item',0),
            ('v1','hidden',NULL,NULL,0,'“银钟”澄羽',NULL,'item','arrow',0);
        INSERT INTO aliases VALUES
            ('v1','a','one','“银钟”澄羽','“银钟”澄羽','name_zh'),
            ('v1','b','two','O’Neil’s Rune','o’neil’s rune','name_en'),
            ('v1','c','hidden','“银钟”澄羽','“银钟”澄羽','name_zh');
    """)
    repo = object.__new__(ReadOnlyRepository)
    repo._connection = db
    repo._current_manifest = {"active_build_id": "v1"}
    repo.public_only = True
    try:
        yield repo
    finally:
        db.close()


@pytest.mark.parametrize("prefill", [True, False])
def test_repository_direct_and_reused_scans_keep_source_and_visibility(repository, prefill):
    db = repository._connection
    db.execute("PRAGMA query_only=ON")
    queries = []
    db.set_trace_callback(queries.append)
    if prefill:
        rows = list(repository.iter_retrieval_aliases())
        assert rows[0]["normalized_alias"] == rows[0]["alias"] == "“银钟”澄羽"
    resolver = MentionResolver(repository)
    assert resolver.resolve("银钟澄羽在哪").entity_anchor_ids == ("one",)
    assert resolver.resolve("O'Neil's Rune").entity_anchor_ids == ("two",)
    assert repository._alias_mention_keys == (("银钟澄羽", "a"), ("o'neil'srune", "b"))
    assert sum("ORDER BY a.alias_id" in sql for sql in queries) == 1


def test_overlay_local_and_inherited_keys_exclude_the_original_removed_alias(repository):
    db = repository._connection
    db.executescript("""
        ATTACH ':memory:' AS base;
        CREATE TABLE base.aliases AS SELECT * FROM main.aliases WHERE alias_id != 'b';
        CREATE TABLE ov_members(entity_id, base_entity_id, storage_mode);
        INSERT INTO ov_members VALUES ('inherited','one','inherited_full'), ('removed','hidden','field_override');
        CREATE TABLE ov_alias_removed(entity_id, alias_type, normalized_alias);
        INSERT INTO ov_alias_removed VALUES ('removed','name_zh','“银钟”澄羽');
        CREATE TABLE ov_alias_local AS SELECT * FROM main.aliases WHERE alias_id = 'b';
        PRAGMA query_only=ON;
    """)
    repository._overlay_mode = True
    repository._owner_tid = threading.get_ident()
    repository._overlay_base_info = {"build_id": "v1"}
    repository._overlay_get_entity_headers_many = lambda ids: {key: {"entity_id": key} for key in ids}
    repository.public_only = False
    resolver = MentionResolver(repository)
    assert resolver.resolve("银钟澄羽在哪").entity_anchor_ids == ("inherited",)
    assert resolver.resolve("O'Neil's Rune").entity_anchor_ids == ("two",)
    assert repository._overlay_alias_mention_index[0] == (("银钟澄羽", 0), ("o'neil'srune", 1))

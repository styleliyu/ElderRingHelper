"""Layout breaks for an existing guide description cannot supply new content."""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import json
import sqlite3
from types import SimpleNamespace

import pytest

from elden_rag.application.entry_chapters import guide_display_text
from elden_rag.domain.mod_items import ModItem
from elden_rag.interfaces.entry_access import GuideReading
from elden_rag.interfaces.guide_text import guide_text_parts
from elden_rag.storage.detail_repository import DetailReadOnlyRepository


KEY = "er:weapon:autumn-guide-branch"
DATASET = "autumn-guide"
BUILD = "p5-001"
ZH = "🌙月色。 秋风 重量 3.5. 获取 捡取。."
EN = "A branch. Weight 3.5. Location Pick up.."


def test_display_text_keeps_the_named_edition_and_only_drops_an_exact_trailing_spirit_key():
    ash = "er:spirit_ash:reforged-guide-sample"
    clever = "er:weapon:clever-guide-sample"
    assert guide_display_text(ash, "消耗 FP 240. 骨灰编号 330010.") == "消耗 FP 240."
    assert guide_display_text(ash, "FP cost 240. Spirit ash ID 330010.") == "FP cost 240."
    for text in ("说明 骨灰编号 123. 另有使用条件。", "说明 骨灰编号 12.5.", "说明 骨灰编号 12A."):
        assert guide_display_text(ash, text) == text
    assert guide_display_text(clever, "说明 骨灰编号 123.") == "说明 骨灰编号 123."
    assert guide_display_text(clever, "说明 同版参数表 26.2 · 仅限重量. 重量 1.2.") == "说明 核对范围 26.2 · 仅限重量. 重量 1.2."
    assert guide_display_text(clever, "Note. Same-release parameters 26.2 · Requirements and weight only.") == (
        "Note. Checked fields 26.2 · Requirements and weight only."
    )


@pytest.fixture
def state():
    item = ModItem.model_validate({
        "summary_zh": "🌙月色。", "summary_en": "A branch.",
        "facts": [
            {"label_zh": "内部", "value_zh": "未投影", "label_en": "Internal", "value_en": "Not shown"},
            {"label_zh": "重量", "value_zh": "3.5", "label_en": "Weight", "value_en": "3.5"},
            {"label_zh": "获取", "value_zh": "捡取。", "label_en": "Location", "value_en": "Pick up."},
        ],
        "sources": [{"url": "https://guide.example.org/branch", "revision": "1", "locator": "Branch"}],
    })
    catalog = SimpleNamespace(_closed=False, build_id=BUILD, public_names_only=False, member_ids={KEY: (KEY,)})
    bound = GuideReading(DATASET, "b" * 64, {KEY: item}, catalog, "p1-001", BUILD, "1" * 64, "2" * 64)
    return SimpleNamespace(dataset_id=DATASET, guide_reading=bound, mod_items={KEY: item}, catalog_service=catalog)


@pytest.mark.parametrize(("lang", "text"), [("zh", ZH), ("en", EN)])
def test_guide_breaks_round_trip_the_public_paragraph_and_use_utf16_offsets(state, lang, text):
    quotes = ("秋风",) if lang == "zh" else ()
    parts = guide_text_parts(state, DATASET, BUILD, KEY, lang, text, quotes=quotes)
    assert parts and len(parts.rows) == 2
    assert parts.source_text == text
    assert parts.body == ("🌙月色。 秋风 重量 3.5 获取 捡取。" if lang == "zh"
                          else "A branch. Weight 3.5 Location Pick up.")
    layout = parts.layout()
    raw = parts.body.encode("utf-16-le")
    assert raw[:2 * layout.intro_end].decode("utf-16-le") == parts.intro
    for (start, split, end), (label, value) in zip(layout.rows, parts.rows, strict=True):
        assert raw[start * 2:split * 2].decode("utf-16-le") == label
        assert raw[split * 2:end * 2].decode("utf-16-le") == " " + value
    assert layout.rows[-1][-1] * 2 == len(raw)
    assert set(layout.model_dump()) == {"intro_end", "note_ends", "rows"}


@pytest.mark.parametrize("body,quotes", [
    (EN.replace("Weight", "Old label"), ()),
    (EN.replace("3.5", "4.5"), ()),
    ("A branch. Location Pick up.. Weight 3.5.", ()),
    ("A branch. Weight 3.5. Weight 3.5.", ()),
    ("A branch. Weight 3.5.", ("Weight 3.5.",)),
    ("A branch. Use 3.5 Weight 3.5.", ("Use 3.5",)),
])
def test_disputed_fields_or_a_changed_quote_keep_the_original_paragraph(state, body, quotes):
    assert guide_text_parts(state, DATASET, BUILD, KEY, "en", body, quotes=quotes) is None


def test_quoted_field_and_single_character_keep_their_exact_values(state):
    item = state.mod_items[KEY]
    first = item.facts[1].model_copy(update={"value_en": "1"})
    card = item.model_copy(update={"facts": (first, item.facts[2])})
    state.mod_items[KEY] = card
    state.guide_reading = replace(state.guide_reading, items=state.mod_items)
    text = "A branch. Weight 1. Location Pick up.."
    parts = guide_text_parts(state, DATASET, BUILD, KEY, "en", text, quotes=("Pick up.",))
    assert parts and parts.source_text == text
    assert parts.rows == (("Weight", "1"), ("Location", "Pick up."))
    assert parts.layout().rows[0] == (10, 16, 18)


def test_quotes_can_form_paragraphs_without_a_fact_table(state):
    text = "A branch. Autumn Wind A precise follow-up."
    quotes = ("A precise follow-up.", "Autumn Wind")
    parts = guide_text_parts(state, DATASET, BUILD, KEY, "en", text, quotes=quotes)
    assert parts and not parts.rows and parts.notes == tuple(reversed(quotes))
    assert parts.layout().note_ends == (len("A branch. Autumn Wind"), len(text))
    assert guide_text_parts(state, DATASET, BUILD, KEY, "en", text, quotes=quotes[:1]) is None


@pytest.mark.parametrize("text", ["", "月色。 重量 3.5.", ZH + " 额外内容", ZH.replace(" 获取", " 未知片段 获取")])
def test_unmatched_ranges_keep_the_plain_paragraph(state, text):
    assert guide_text_parts(state, DATASET, BUILD, KEY, "zh", text) is None


def test_no_rendering_hints_from_stale_cards_or_a_restricted_guide(state):
    def parts():
        return guide_text_parts(state, DATASET, BUILD, KEY, "zh", ZH, quotes=("秋风",))
    assert parts()
    bound = state.guide_reading
    state.guide_reading = replace(bound, detail_build="p5-old")
    assert parts() is None
    state.guide_reading = bound
    state.catalog_service.public_names_only = True
    assert parts() is None
    state.catalog_service.public_names_only = False
    state.mod_items[KEY] = state.mod_items[KEY].model_copy(update={"summary_zh": "新说明"})
    assert parts() is None


_PEER = "er:skill:autumn-guide-wind"


@pytest.fixture
def proof_repo():
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE entities(build_id, entity_id, entity_type, subcategory, name_zh, name_en,
                                  source_refs_json, description, verification_status);
            CREATE TABLE chunk_entities(build_id, entity_id, chunk_id, method, matched_value);
            CREATE TABLE chunks(build_id, chunk_id, evidence_id, language, title, text, content_hash, document_ids_json,
                                entity_ids_json, sources_json, rule_version, content_type, evidence_strength);
            CREATE TABLE sources(build_id, source_id, path, revision, table_name, url, record_ids_json, dataset,
                                 game_version, file, license, usage_restrictions, kind, captured_at);
            CREATE TABLE facts(build_id, entity_id);
            CREATE TABLE acquisitions(build_id, entity_id);
        """)
        for eid, zh, en in ((KEY, "月枝", "Branch"), (_PEER, "秋风", "Autumn Wind")):
            url = "https://guide.example.org/branch"
            source = dict(dataset=DATASET, file="record", license="Reviewed", record_ids=[eid], repository_url=None,
                          revision="r3", table="mod_guide", url=url)
            ref = dict(source, source_id=f"{DATASET}:record", path=url, usage_restrictions="local-full", kind="fact")
            db.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'fact',NULL)", (
                BUILD, ref["source_id"], url, "r3", "mod_guide", url, json.dumps([eid]), DATASET, "edition-3",
                "record", source["license"], ref["usage_restrictions"],
            ))
            db.execute("INSERT INTO entities VALUES (?,?,?,?,?,?,?,?,?)", (
                BUILD, eid, eid.split(":")[1], "mod_guide", zh, en, json.dumps([ref]), ZH, "reviewed",
            ))
            for lang, name, body in (("zh-CN", zh, ZH), ("en", en, EN)):
                text = f"{name}\n\n{body}"
                doc = f"{DATASET}:entry:{eid}:{lang}"
                digest = sha256(f"{doc}|{text}".encode()).hexdigest()
                chunk_id = f"chunk:{digest[:32]}"
                db.execute("INSERT INTO chunk_entities VALUES (?,?,?,'direct',?)", (BUILD, eid, chunk_id, name))
                db.execute("INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    BUILD, chunk_id, f"evidence:{digest[:32]}", lang, name, text, "sha256:" + digest,
                    json.dumps([doc]), json.dumps([eid]), json.dumps([source]), "mod-guide-v1",
                    "item_description", "direct",
                ))
        repo = object.__new__(DetailReadOnlyRepository)
        repo._connection = db
        repo._current_manifest = {"active_build_id": BUILD, "options": {"detail_game_version": "edition-3"}}
        repo._closed = repo.public_only = False
        repo.is_mod_guide = True
        repo.guide_dataset_id = DATASET
        yield repo


def test_guide_documents_share_the_language_proof_in_one_bounded_read(proof_repo):
    db = proof_repo._connection
    queries = []
    db.set_trace_callback(queries.append)
    result = proof_repo.guide_articles([KEY, _PEER, KEY, "missing"])
    assert len(queries) == 1 and queries[0].count(KEY) == 1
    assert set(result) == {KEY, _PEER}
    assert result[_PEER].english == "Autumn Wind\n\n" + EN
    assert result[KEY].description == ZH
    row = db.execute("SELECT * FROM chunks WHERE title = 'Autumn Wind'").fetchone()
    evidence = dict(entity_id=_PEER, chunk_id=row["chunk_id"], evidence_id=row["evidence_id"], evidence_type="chunk",
                    text=row["text"], source_refs=json.loads(row["sources_json"]))
    assert proof_repo.guide_evidence_languages(_PEER, [evidence, dict(evidence, text=EN)]) == ("en", "unknown")
    db.execute("UPDATE sources SET license = '仅限本地' WHERE record_ids_json = ?", (json.dumps([_PEER]),))
    assert set(proof_repo.guide_articles([KEY, _PEER])) == {KEY}
    assert proof_repo.guide_evidence_languages(_PEER, [evidence]) == ("en",)
    proof_repo.public_only = True
    assert proof_repo.guide_articles([KEY]) == {}
    proof_repo.public_only = False
    proof_repo._closed = True
    assert proof_repo.guide_articles([KEY]) == {}


@pytest.mark.parametrize("change", [
    "UPDATE entities SET verification_status='withdrawn' WHERE entity_type='skill'",
    "UPDATE entities SET description='Changed' WHERE entity_type='skill'",
    "UPDATE entities SET source_refs_json='[]' WHERE entity_type='skill'",
    "UPDATE sources SET game_version='other' WHERE record_ids_json LIKE '%wind%'",
    "UPDATE sources SET usage_restrictions='private' WHERE record_ids_json LIKE '%wind%'",
    "UPDATE chunks SET build_id='old' WHERE title='秋风'",
    "UPDATE chunks SET content_hash='wrong' WHERE title='Autumn Wind'",
    "UPDATE chunks SET sources_json='[]' WHERE title='Autumn Wind'",
    "UPDATE chunks SET document_ids_json='[]' WHERE title='秋风'",
    "UPDATE chunk_entities SET method='guessed' WHERE matched_value='Autumn Wind'",
    "INSERT INTO facts SELECT build_id,entity_id FROM entities WHERE entity_type='skill'",
    "INSERT INTO acquisitions SELECT build_id,entity_id FROM entities WHERE entity_type='skill'",
    "INSERT INTO chunk_entities SELECT build_id, entity_id, 'extra', 'indirect', matched_value FROM chunk_entities "
    "WHERE matched_value='Autumn Wind'",
    "INSERT INTO chunk_entities SELECT * FROM chunk_entities WHERE matched_value='Autumn Wind'",
    "INSERT INTO chunk_entities SELECT build_id, 'other', chunk_id, method, matched_value FROM chunk_entities "
    "WHERE matched_value='秋风'",
])
def test_one_invalid_endpoint_cannot_supply_a_public_guide_witness(proof_repo, change):
    proof_repo._connection.execute(change)
    assert set(proof_repo.guide_articles([KEY, _PEER])) == {KEY}

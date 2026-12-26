"""A display extension cannot invent a relationship or silently borrow an icon."""
from datetime import date
from hashlib import sha256
from io import BytesIO
import json

import pytest

from elden_rag.ingest.mod_guide import load_guide
from scripts.prepare_mod_collection import (
    Card, ReviewedIcon, _prepare_source, _read_cards, _reviewed_icons, _webp,
)
from test_mod_guide import _entry, _save

pytestmark = pytest.mark.synthetic_contract


def _lines(folder, name, *records):
    (folder / name).write_bytes(b"".join(json.dumps(row, ensure_ascii=False).encode() + b"\n" for row in records))


def _inputs(folder):
    source = _save(folder / "old")
    cards = folder / "review"
    cards.mkdir()
    _lines(cards, "items.jsonl", _entry(facts=[], aliases=["敲钟", "TIDE BELL", "Moon tide", "潮汐"]))
    _lines(cards, "extras.jsonl", _entry(
        slug="mace", kind="weapon", zh="潮锤", en="Tide Mace", aliases=[],
        summary_zh="用作打击武器。", summary_en="Deals strike damage.",
        facts=[{"label_zh": "获取", "label_en": "Obtain", "value_zh": "月潮时向商人购买。",
                "value_en": "Buy from the merchant during Moon Tide."}],
    ))
    _lines(cards, "reviewed-acquisitions.jsonl", {
        "slug": "mace", "method": "merchant", "evidence_zh": "商人购买", "evidence_en": "Buy from the merchant",
    })
    _lines(cards, "reviewed-links.jsonl", {
        "from_slug": "mace", "to_slug": "moon-tide", "evidence_slug": "mace", "kind": "related", "reviewed": True,
        "evidence_zh": "月潮时向商人购买", "evidence_en": "Buy from the merchant during Moon Tide",
    })
    return source, cards


def _fresh_cards(folder, **changes):
    folder.mkdir()
    metadata = {
        "dataset": "first-guide", "label": "新图鉴", "label_en": "New Guide",
        "source_hosts": ["docs.example.org"], "license": "original editorial summary",
        "uses": ["local", "display"], "reviewed": True, **changes,
    }
    (folder / "collection.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    _lines(folder, "items.jsonl", _entry(facts=[]))
    return folder


def test_new_guide_is_built_from_real_cards_without_placeholder_entries(tmp_path):
    cards = _fresh_cards(tmp_path / "fresh")
    folder = tmp_path / "ready"
    items = _prepare_source(None, cards, folder, "1.0-guide-2026-12-26", date(2026, 12, 26))
    guide = load_guide(folder)
    assert set(items) == {"er:mechanic:first-guide-moon-tide"}
    assert guide.manifest.label == "新图鉴 · Mod 图鉴"
    assert guide.manifest.purpose == "evaluation"
    assert guide.manifest.source_hosts == ("docs.example.org",)
    assert len(guide.rows) == 1 and guide.rows[0].aliases == ("敲钟", "Tide Bell")
    assert not guide.links


@pytest.mark.parametrize("metadata", [
    {"reviewed": False}, {"dataset": "eldenring"}, {"source_hosts": ["unrelated.example.org"]},
    {"uses": ["display"]}, {"purpose": "release"},
])
def test_first_edition_refuses_unreviewed_identity_and_unlisted_sources(tmp_path, metadata):
    cards = _fresh_cards(tmp_path / "fresh", **metadata)
    with pytest.raises(ValueError):
        _prepare_source(None, cards, tmp_path / "ready", "guide-2026-12-26")
    assert not (tmp_path / "ready").exists()


def test_first_edition_rejects_duplicate_cards_and_unbound_acquisition(tmp_path):
    cards = _fresh_cards(tmp_path / "fresh")
    _lines(cards, "reviewed-acquisitions.jsonl", {
        "slug": "moon-tide", "method": "pickup", "evidence_zh": "海边", "evidence_en": "shore",
    })
    with pytest.raises(ValueError, match="evidence"):
        _prepare_source(None, cards, tmp_path / "out", "guide-2026-12-26")
    _lines(cards, "items.jsonl", _entry(facts=[]), _entry(facts=[]))
    with pytest.raises(ValueError, match="duplicate"):
        _prepare_source(None, cards, tmp_path / "out", "guide-2026-12-26")


def test_collection_combines_only_bilingual_reviews_and_preserves_old_input(tmp_path):
    source, cards = _inputs(tmp_path)
    old = load_guide(source)
    destination = tmp_path / "new"
    items = _prepare_source(source, cards, destination, "guide-2026-02-01", date(2026, 2, 1))
    current = load_guide(destination)
    assert len(current.rows) == 2
    assert current.manifest.purpose == "evaluation"
    assert current.manifest.captured_at == date(2026, 2, 1)
    assert current.rows[0].aliases == ("敲钟", "Tide Bell", "潮汐")
    assert current.links[0].evidence_en in current.rows[1].summary_en
    assert items["er:weapon:tidal-guide-mace"].display.acquisition_types == ("merchant",)
    assert load_guide(source) == old
    with pytest.raises(FileExistsError):
        _prepare_source(source, cards, destination, "guide-2026-02-02")


def test_search_preview_explains_a_replacement_alias_outside_the_first_three_facts():
    facts = [
        dict(label_zh="强化", label_en="Upgrade", value_zh="用作原型。", value_en="Use Tide Hammer as a base."),
        dict(label_zh="重量", label_en="Weight", value_zh="6", value_en="6"),
        dict(label_zh="消耗", label_en="Cost", value_zh="5", value_en="5"),
        dict(label_zh="替换位置", label_en="Replaces", value_zh="潮锤", value_en="Tide Hammer"),
    ]
    display = Card.model_validate(_entry(kind="weapon", facts=facts)).display
    first = display.preview()
    assert "matched_fact" not in first.model_dump() and len(first.facts) == 3
    for query in ("TIDE　hammer", "潮锤", "  tide  "):
        preview = display.preview(query)
        assert preview.matched_fact == display.facts[-1]
        assert len(preview.facts) == 2 and preview.matched_fact not in preview.facts
    assert display.preview("5") == display.preview("unknown") == first
    assert display.preview() == first and len(display.facts) == 4


def test_collection_indexes_late_facts_without_expanding_card_preview(tmp_path):
    source, cards = _inputs(tmp_path)
    row = json.loads((cards / "items.jsonl").read_text(encoding="utf-8"))
    facts = [
        {"label_zh": f"阶段{i}", "label_en": f"Stage {i}",
         "value_zh": f"第{i}阶段结束", "value_en": f"Stage {i} " + "x" * 500 + f" finisher {i}"}
        for i in range(9)
    ]
    row["facts"] = facts[:4]
    _lines(cards, "items.jsonl", row)
    items = _prepare_source(source, cards, tmp_path / "new", "guide-2026-02-01")
    body = load_guide(tmp_path / "new").rows[0].summary_en
    assert body.index("finisher 3") > 1500
    assert all(fact["value_en"] in body for fact in row["facts"])
    display = next(card.display for card in items.values() if card.slug == row["slug"])
    assert display.summary_en == row["summary_en"]

    _lines(cards, "items.jsonl", dict(row, facts=facts))
    with pytest.raises(ValueError, match="en search content exceeds"):
        _prepare_source(source, cards, tmp_path / "too-long", "guide-2026-02-02")
    assert not (tmp_path / "too-long").exists()


def test_reviewed_alias_moves_to_an_independently_searchable_item(tmp_path):
    source, cards = _inputs(tmp_path)
    original = load_guide(source)
    prior = json.loads((cards / "items.jsonl").read_bytes())
    _lines(cards, "items.jsonl", {**prior, "aliases": ["敲钟"]})
    move = {"slug": "moon-tide", "target_slug": "mace", "alias": "Tide Bell"}
    _lines(cards, "reviewed-aliases.jsonl", move)
    with pytest.raises(ValueError, match="must be searchable"):
        _prepare_source(source, cards, tmp_path / "new", "guide-2026-02-01")
    target = json.loads((cards / "extras.jsonl").read_bytes())
    _lines(cards, "extras.jsonl", {**target, "aliases": ["Tide bell"]})
    _prepare_source(source, cards, tmp_path / "new", "guide-2026-02-01")
    revised = load_guide(tmp_path / "new")
    assert revised.rows[0].aliases == ("敲钟",)
    assert revised.rows[1].aliases == ("Tide bell",)
    assert load_guide(source) == original
    _lines(cards, "reviewed-aliases.jsonl", move, move)
    with pytest.raises(ValueError, match="missing prior alias"):
        _prepare_source(source, cards, tmp_path / "repeated", "guide-2026-02-02")


def test_revision_is_bound_to_the_previous_link_and_requires_fresh_evidence(tmp_path):
    source, cards = _inputs(tmp_path)
    old = tmp_path / "edition"
    _prepare_source(source, cards, old, "guide-2026-02-01")
    before = load_guide(old)
    _lines(cards, "items.jsonl", json.loads((cards / "items.jsonl").read_bytes()),
           json.loads((cards / "extras.jsonl").read_bytes()))
    _lines(cards, "extras.jsonl")
    _lines(cards, "reviewed-links.jsonl")
    previous = before.links[0].model_dump()
    replacement = {**previous, "qualifier_zh": "向商人购买。", "qualifier_en": "Purchase from a merchant."}
    change = {"previous": previous, "replacement": replacement}
    _lines(cards, "reviewed-replacements.jsonl", change)
    _prepare_source(old, cards, tmp_path / "new", "guide-2026-02-02")
    assert load_guide(tmp_path / "new").links[0].model_dump() == replacement
    assert load_guide(old) == before
    _lines(cards, "reviewed-replacements.jsonl", {**change, "previous": {**previous, "evidence_zh": "旧证据"}})
    with pytest.raises(ValueError, match="stale"):
        _prepare_source(old, cards, tmp_path / "stale", "guide-2026-02-03")
    _lines(cards, "reviewed-replacements.jsonl", {**change, "replacement": {**replacement, "evidence_en": "absent"}})
    with pytest.raises(ValueError, match="missing bilingual"):
        _prepare_source(old, cards, tmp_path / "absent", "guide-2026-02-03")


@pytest.mark.parametrize("filename", ["reviewed-links.jsonl", "reviewed-acquisitions.jsonl"])
def test_collection_rejects_cross_field_evidence_before_injecting_search_text(tmp_path, filename):
    source, cards = _inputs(tmp_path)
    row = json.loads((cards / filename).read_bytes())
    _lines(cards, filename, {**row, "evidence_en": "Deals strike damage."})
    with pytest.raises(ValueError, match="bilingual"):
        _prepare_source(source, cards, tmp_path / "new", "guide-2026-02-01")


def test_collection_rejects_wrong_entity_kind_and_unreviewed_tags(tmp_path):
    source, cards = _inputs(tmp_path)
    entries = {row.slug: row for row in load_guide(source).rows}
    _lines(cards, "items.jsonl", _entry(kind="weapon", facts=[]))
    with pytest.raises(ValueError, match="changed item identity"):
        _read_cards(cards, entries)
    _lines(cards, "items.jsonl", _entry(facts=[], acquisition_types=["merchant"]))
    with pytest.raises(ValueError, match="evidence separately"):
        _read_cards(cards, entries)


def test_icons_require_an_exact_reviewed_file_source_and_slug(tmp_path):
    values = dict(slug="mace", image="images/icon.png", image_url="https://docs.example.org/wiki/File:Mace.png")
    card = Card.model_validate(_entry(kind="weapon", facts=[], **values))
    cards = {"er:weapon:tidal-guide-mace": card}
    with pytest.raises(ValueError, match="individual approval"):
        _reviewed_icons(tmp_path, cards)
    one = {**values, "sha256": "a" * 64}
    for change in ({"slug": "arrow"}, {"image": "icon.png"}, {"image_url": "https://docs.example.org/other"}):
        _lines(tmp_path, "reviewed-icons.jsonl", {**one, **change})
        with pytest.raises(ValueError, match="wrong item"):
            _reviewed_icons(tmp_path, cards)
    _lines(tmp_path, "reviewed-icons.jsonl", one)
    assert _reviewed_icons(tmp_path, cards)["mace"].model_dump() == one


def test_icon_encoding_rejects_opaque_empty_and_changed_assets_and_keeps_alpha(tmp_path):
    image = pytest.importorskip("PIL.Image")
    path = tmp_path / "test.png"

    def review():
        return ReviewedIcon(slug="test", image=path.name, image_url="https://docs.example.org/test",
                            sha256=sha256(path.read_bytes()).hexdigest())

    for alpha in (0, 255):
        image.new("RGBA", (100, 100), (10, 10, 20, alpha)).save(path)
        with pytest.raises(ValueError, match="transparent background"):
            _webp(tmp_path, review())
    stale = review()
    icon = image.new("RGBA", (800, 400))
    icon.putpixel((200, 100), (110, 200, 150, 255))
    icon.save(path)
    with pytest.raises(ValueError, match="changed after review"):
        _webp(tmp_path, stale)
    result = _webp(tmp_path, review())
    assert result["thumb"][1:] == (320, 160)
    assert result["detail"][1:] == (800, 400)
    with image.open(BytesIO(result["detail"][0])) as decoded:
        assert decoded.getpixel((0, 0))[3] == 0
        assert decoded.getpixel((200, 100)) == (110, 200, 150, 255)

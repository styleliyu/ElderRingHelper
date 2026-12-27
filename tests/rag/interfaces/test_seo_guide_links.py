"""Exercise the complete bilingual guide HTML without a service or a real collection."""
from __future__ import annotations

from html import escape
from urllib.parse import quote

import pytest

from elden_rag.evaluation.public_discovery import Edition
from elden_rag.evaluation.public_html import check_article
from elden_rag.interfaces.seo_pages import _render_entry_html
from elden_rag.interfaces.seo_urls import PublicCatalog


pytestmark = pytest.mark.synthetic_contract
_BASE = "https://guide.example"
_GAMES = ("eldenring", "convergence", "the-hollow-throne")
_GUIDES = ("reforged-guide", "graceborne-guide", "clever-guide", "onimusha-guide")
_CATALOGS = tuple(PublicCatalog(key, "r4", "excerpt") for key in _GAMES + _GUIDES)
_QUOTE = ("晨雾剑施展「岚」时产生风刃。", "Mist Blade releases a gust when using Gale.")
_SCOPE = ("仅限试炼模式。", "Trial mode only.")
_CITATION = "https://docs.example.org/guide?tab=notes"


def _detail(key, *, incoming=False, kind="default_skill", witness="weapon"):
    weapon = dict(entity_id=f"er:weapon:{key}-mist", entity_type="weapon", name_zh="晨雾剑", name_en="Mist Blade")
    other_type = {"compatible_ash": "ash_of_war", "related": "mechanic"}.get(kind, "skill")
    other = dict(entity_id=f"er:{other_type}:{key}-gale", entity_type=other_type, name_zh="岚", name_en="Gale")
    entry, target = (other, weapon) if incoming else (weapon, other)
    evidence = weapon if witness == "weapon" else other
    zh, en = _QUOTE if entry == evidence else ("另一个条目。", "Other article.")
    refs = [{"source_id": "guide-proof", "url": _CITATION, "revision": "v3.1"}]
    return {
        "profile": "local-full", "build_id": "p5-" + "a" * 16,
        "entry": dict(entry, subcategory="mod_guide", description=zh),
        "sections": [
            {"kind": "overview", "availability": "available", "source_refs": refs, "data": {"description": zh}},
            {"kind": "evidence", "availability": "available", "source_refs": refs, "data": {"items": [
                {"language": "en", "text": en, "owner_entity_id": entry["entity_id"], "source_refs": refs},
            ]}},
        ],
        "guide_links": [dict(
            target, source_type="mod_guide", kind=kind, direction="incoming" if incoming else "outgoing",
            evidence_id=evidence["entity_id"], evidence_zh=_QUOTE[0], evidence_en=_QUOTE[1],
            qualifier_zh=_SCOPE[0], qualifier_en=_SCOPE[1],
        )],
    }


def _render(key, detail, en=False, catalogs=_CATALOGS):
    return _render_entry_html(
        detail_dict=detail, dataset_id=key, lang="en" if en else "zh", base_url=_BASE, catalogs=catalogs,
    )


@pytest.mark.parametrize("key", _GUIDES)
@pytest.mark.parametrize("incoming", [False, True])
@pytest.mark.parametrize("en", [False, True])
def test_reviewed_links_and_external_citations_keep_their_separate_public_contracts(key, incoming, en):
    detail = _detail(key, incoming=incoming)
    page = _render(key, detail, en)
    editions = [Edition(c.dataset_id, c.release, (c.label("zh"), c.label("en")), 2, "fixture",
                        "example" if c.is_guide else None) for c in _CATALOGS]
    edition = next(item for item in editions if item.key == key)

    def read(path, body=None):
        assert path == edition.page(detail["entry"]["entity_id"], en) and body is None
        return page.encode()

    assert check_article(read, _BASE, editions, edition, detail, en) == 1
    section = page.split('<section class="card guide-links">', 1)[1].split("</section>", 1)[0]
    link, = detail["guide_links"]
    href = edition.page(link["entity_id"], en)
    witness = edition.page(link["evidence_id"], en) + "#guide-excerpt"
    assert f'href="{href}">{link["name_en" if en else "name_zh"]}</a>' in section
    assert f'cite="{witness}">{_QUOTE[en]}</blockquote>' in section
    assert f'href="{witness}">' in section and 'id="guide-excerpt"' in page
    assert (_SCOPE[en] in section and _SCOPE[not en] not in section and _QUOTE[not en] not in section)
    assert ("default skill" if en else "自带战技") in section
    assert ("Check separately" if en else "能否更换需另行确认") in section
    assert section.index("Mist Blade" if en else "晨雾剑") < section.index("Gale" if en else "岚")
    assert "#/entry" not in section and _CITATION not in section


@pytest.mark.parametrize("incoming", [False, True])
@pytest.mark.parametrize("kind,zh,en", [
    ("fixed_skill", "固定战技", "fixed skill"), ("compatible_ash", "可装配战灰", "can equip"),
    ("related", "延伸阅读", "Further reading"),
])
def test_distinguishes_reading_from_equipment_claims_and_locates_the_other_witness(kind, zh, en, incoming):
    key = _GUIDES[0]
    detail = _detail(key, kind=kind, incoming=incoming, witness="other")
    link, = detail["guide_links"]
    link.update(qualifier_en=None, qualifier_zh=None)
    for english, label in enumerate((zh, en)):
        section = _render(key, detail, bool(english)).split('<section class="card guide-links">')[1].split("</section>")[0]
        assert label in section
        assert "Applies to" not in section and "适用范围" not in section
        assert quote(link["evidence_id"], safe="") + ("?lang=en" if english else "") + "#guide-excerpt" in section
        if kind == "related":
            assert "战技" not in section and "skill" not in section and "can equip" not in section
        if kind == "fixed_skill":
            assert ("cannot be replaced" if english else "无法更换") in section


def test_nested_markup_is_text_and_internal_link_metadata_cannot_become_source_links():
    key = _GUIDES[1]
    detail = _detail(key, witness="other")
    link, = detail["guide_links"]
    fields = {"name_en": 'Stone & "Rain" <i>', "evidence_en": 'Fog </blockquote><script>test()</script>',
              "qualifier_en": "Only <strong>here</strong>"}
    link.update(**fields, reason="Internal decision", path="D:/private/snapshot", url="https://bad.example/private",
                manifest="registry.json", source_refs=[{"source_id": "internal-only"}])
    page = _render(key, detail, True)
    for value in fields.values():
        assert value not in page and escape(value) in page
    for marker in ("Internal decision", "D:/private", "bad.example", "registry.json", "internal-only"):
        assert marker not in page


@pytest.mark.parametrize("change", [
    {"reviewed": False}, {"kind": "guessed"}, {"direction": "unknown"}, {"direction": "incoming"},
    {"source_type": "game_param"}, {"dataset_id": _GUIDES[2]}, {"entity_type": "item"},
    {"entity_id": "er:skill:clever-guide-gale"}, {"entity_id": "er:skill:reforged-guide-x/../y"},
    {"entity_id": "er:skill:reforged-guide-unsafe?lang=en"}, {"entity_id": "er:skill:reforged-guide-" + "a" * 81},
    {"entity_id": "er:weapon:reforged-guide-mist"}, {"evidence_id": "er:skill:reforged-guide-another"},
    {"qualifier_en": None}, {"qualifier_zh": " "}, {"name_zh": ""}, {"name_en": "D:/archive/raw"},
    {"name_en": "[redacted]"}, {"evidence_en": "/home/test/data"}, {"evidence_zh": "缺少原文"},
    {"qualifier_zh": "ELDEN_RAG_PATH"}, {"qualifier_en": "data/internal"}, {"qualifier_zh": "registry.json"},
    {"qualifier_en": "p5-" + "f" * 16}, {"qualifier_en": "x\ny"}, {"evidence_en": "z" * 1501},
])
def test_bad_links_do_not_leave_a_misleading_heading_or_expose_private_text(change):
    key = _GUIDES[0]
    detail = _detail(key)
    detail["guide_links"][0].update(change)
    assert "guide-links" not in _render(key, detail)


@pytest.mark.parametrize("key", _GAMES)
def test_game_catalogs_with_excerpt_scope_never_enable_guide_navigation(key):
    assert "guide-links" not in _render(key, _detail(key))


@pytest.mark.parametrize("en", [False, True])
@pytest.mark.parametrize("linked", [False, True])
def test_guide_skill_only_exposes_reviewed_links_and_sources(en, linked):
    key = "clever-guide"
    detail = _detail(key, incoming=True)
    if not linked:
        detail.pop("guide_links")
    expected = _render(key, detail, en)
    assert ("guide-links" in expected) == linked and _CITATION in expected
    detail["sections"].extend([
        {"kind": "skill", "availability": "available", "data": {"records": [dict(detail["entry"])]}},
        {"kind": "relationship_summary", "availability": "partial", "data": {"relations": [
            {"target_entity_id": "er:weapon:clever-guide-other", "target_name_zh": "其他", "target_name_en": "Other"},
        ]}},
        {"kind": "dataset_diff", "availability": "available", "data": {
            "dataset_id": key, "status": "modified", "paired_dataset_id": "eldenring", "paired_entity_id": "er:skill:1",
        }},
        {"kind": "acquisition", "availability": "available", "data": {
            "records": [{"acquisition_type": "unknown", "location": "Test Hall", "location_zh": "试验厅"}],
        }},
    ])
    assert _render(key, detail, en) == expected


@pytest.mark.parametrize("key", _GAMES)
@pytest.mark.parametrize("en", [False, True])
def test_skill_records_still_render_for_game_equipment_in_excerpt_catalogs(key, en):
    detail = _detail(key)
    detail["entry"].update(entity_id="er:weapon:1", subcategory="sword")
    detail["sections"].append({
        "kind": "skill", "availability": "available",
        "source_refs": [{"source_id": "skill-proof"}],
        "data": {"records": [{"entity_id": "er:skill:1", "name_zh": "岚", "name_en": "Gale"}]},
    })
    page = _render(key, detail, en)
    assert ("Associated Skills" if en else "关联战技") in page
    assert 'er%3Askill%3A1' + ('?lang=en">Gale</a>' if en else '">岚</a>') in page


def test_legacy_or_restricted_guide_does_not_gain_relationships():
    key = _GUIDES[0]
    detail = _detail(key)
    assert "guide-links" not in _render(key, detail, catalogs=())
    assert "guide-links" not in _render(key, detail, catalogs=(PublicCatalog(key, "r4", "full"),))
    assert "guide-links" not in _render(key, dict(detail, profile="public"))
    assert "guide-links" not in _render(key, dict(detail, entry=dict(detail["entry"], subcategory="plain")))
    assert "guide-links" not in _render(key, dict(detail, guide_links=[]))
    del detail["guide_links"]
    assert "guide-links" not in _render(key, detail)
    assert "guide-excerpt" not in _render(key, detail)


@pytest.mark.parametrize("part", ("overview", "source", "evidence", "item", "revision", "unbound", "ambiguous"))
def test_withdrawal_removes_text_links_citations_and_all_their_navigation_targets(part):
    key = _GUIDES[0]
    detail = _detail(key)
    overview, evidence = detail["sections"]
    item, = evidence["data"]["items"]
    if part == "overview":
        overview["availability"] = "restricted"
    elif part == "source":
        overview["source_refs"] = [{"source_id": "withdrawn", "url": _CITATION, "revision": "v3.1", "reviewed": False}]
    elif part == "evidence":
        evidence["availability"] = "unsupported_version"
    elif part == "item":
        item["visibility"] = "local_only"
    elif part == "ambiguous":
        evidence["data"]["items"].append(dict(item, text="Conflicting article."))
    else:
        changes = {"revision": "v2.0"} if part == "revision" else {"url": "https://example.test/other"}
        evidence["source_refs"] = item["source_refs"] = [dict(item["source_refs"][0], **changes)]
    english = _render(key, detail, True)
    for marker in (*_QUOTE, _CITATION, "section-overview", "section-evidence", "guide-links", "guide-excerpt",
                   "Conflicting article.", '"citation":'):
        assert marker not in english
    chinese = _render(key, detail)
    assert (_QUOTE[0] in chinese) == (part not in ("overview", "source"))


@pytest.mark.parametrize("code", ["v3.2", "private/file", "a" * 64])
def test_reused_url_does_not_invent_one_revision_or_expose_private_version_data(code):
    key = _GUIDES[1]
    detail = _detail(key)
    detail["sections"][0]["source_refs"].append({"source_id": "other", "url": _CITATION, "revision": code})
    detail["image"] = {"detail": {"url": "/unreviewed-atlas.webp"}}
    for en in (False, True):
        page = _render(key, detail, en)
        assert _QUOTE[en] in page and page.count(_CITATION) == 2
        assert code not in page and "v3.1" not in page and "unreviewed-atlas.webp" not in page
        for anchor in ("section-overview", "section-guide-links", "section-evidence"):
            assert page.count(f'id="{anchor}"') == 1 and page.count(f'#{anchor}"') == 1
            assert ('?lang=en#' + anchor in page) == en


def test_local_guide_link_has_no_preview_heading_or_jump_target():
    key = _GUIDES[0]
    detail = _detail(key)
    detail["guide_links"][0]["visibility"] = "local_only"
    page = _render(key, detail)
    assert _QUOTE[0] in page and _CITATION in page and "guide-links" not in page


def test_removed_guide_target_cannot_republish_its_quoted_text_in_the_other_article():
    key = _GUIDES[0]
    detail = _detail(key, witness="other")
    edition = PublicCatalog(key, "r4", "excerpt", entry_visible=lambda target: target == detail["entry"]["entity_id"])
    for english in (True, False):
        page = _render(key, detail, english, catalogs=(edition,))
        assert _CITATION in page and _QUOTE[english] not in page
        assert "guide-links" not in page and "#guide-excerpt" not in page

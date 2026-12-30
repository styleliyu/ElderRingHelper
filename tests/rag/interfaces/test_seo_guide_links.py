"""Exercise the complete bilingual guide HTML without a service or a real collection."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from html import escape
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from fastapi import HTTPException

from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.domain.entry_detail import EntryDetail
from elden_rag.domain.guide import GuideRecipeQuantities
from elden_rag.domain.mod_items import ModItem
from elden_rag.evaluation.public_discovery import Edition
from elden_rag.evaluation.public_html import _Page, check_article
from elden_rag.interfaces import public_detail as projection, seo_pages
from elden_rag.interfaces.entry_access import GuideReading
from elden_rag.interfaces.guide_text import GuideTextParts
from elden_rag.interfaces.public_detail import public_detail
from elden_rag.interfaces.seo_pages import _render_entry_html
from elden_rag.interfaces.seo_urls import PublicCatalog
from elden_rag.storage.guide_links import GuideArticle, GuideLink
from elden_rag.storage.overlay import file_identity


pytestmark = pytest.mark.synthetic_contract
_BASE = "https://guide.example"
_GAMES = ("eldenring", "convergence", "the-hollow-throne")
_GUIDES = ("reforged-guide", "graceborne-guide", "clever-guide", "onimusha-guide")
_CATALOGS = tuple(PublicCatalog(key, "r4", "excerpt") for key in _GAMES + _GUIDES)
_EDITIONS = [Edition(c.dataset_id, c.release, (c.label("zh"), c.label("en")), 2, "fixture",
                     "example" if c.is_guide else None) for c in _CATALOGS]
_QUOTE = ("晨雾剑施展「岚」时产生风刃。", "Mist Blade releases a gust when using Gale.")
_SCOPE = ("仅限试炼模式。", "Trial mode only.")
_CITATION = "https://docs.example.org/guide?tab=notes"
_DEFAULT_APP = object()


def _detail(key, *, incoming=False, kind="default_skill", witness="weapon"):
    weapon = dict(entity_id=f"er:weapon:{key}-mist", entity_type="weapon", name_zh="晨雾剑", name_en="Mist Blade")
    other_type = {"compatible_ash": "ash_of_war", "related": "mechanic"}.get(kind, "skill")
    other = dict(entity_id=f"er:{other_type}:{key}-gale", entity_type=other_type, name_zh="岚", name_en="Gale")
    entry, target = (other, weapon) if incoming else (weapon, other)
    evidence = weapon if witness == "weapon" else other
    zh, en = _QUOTE if entry == evidence else ("另一个条目。", "Other article.")
    refs = [{"source_id": f"{key}:guide-proof", "url": _CITATION, "revision": "v3.1", "license": "Reviewed"}]
    return {
        "profile": "local-full", "build_id": "p5-" + "a" * 16, "data_version": "fixture",
        "entry": dict(entry, subcategory="mod_guide", description=zh, detail_kind=entry["entity_type"],
                      verification_status="reviewed"),
        "links": {"self": "/detail", "legacy_entity": "/entity"},
        "sections": [
            {"kind": "overview", "availability": "available", "context": {}, "source_refs": refs,
             "data": {"description": zh}},
            {"kind": "evidence", "availability": "available", "context": {}, "source_refs": refs, "data": {"items": [
                {"evidence_id": "guide-en", "evidence_type": "chunk", "language": "en", "text": en,
                 "owner_entity_id": entry["entity_id"], "source_refs": refs},
            ]}},
        ],
        "guide_links": [dict(
            target, source_type="mod_guide", kind=kind, direction="incoming" if incoming else "outgoing",
            evidence_id=evidence["entity_id"], evidence_zh=_QUOTE[0], evidence_en=_QUOTE[1],
            qualifier_zh=_SCOPE[0], qualifier_en=_SCOPE[1],
        )],
    }


def _mounted(key, detail):
    entry, build = detail["entry"], detail["build_id"]
    eid = entry["entity_id"]
    articles, edges, reads = {}, [], []

    def add(row, zh, en):
        article = row["entity_id"]
        refs = [dict(ref, dataset=key, table="mod_guide", record_ids=[article], file=ref["source_id"].partition(":")[2])
                for ref in detail["sections"][0]["source_refs"]]
        articles[article] = GuideArticle(article, row["entity_type"], row["name_zh"], row["name_en"], zh,
                                         row["name_en"] + "\n\n" + en, refs)

    add(entry, entry["description"], detail["sections"][1]["data"]["items"][0]["text"])
    for link in detail.get("guide_links", ()):
        if link["entity_id"] not in articles:
            texts = _QUOTE if link["evidence_id"] != eid else ("另一个条目。", "Other article.")
            add(link, *texts)
        source, target = (entry, link) if link["direction"] == "outgoing" else (link, entry)
        edges.append(GuideLink(
            source["entity_id"], target["entity_id"], link["kind"], link["evidence_id"],
            link["evidence_zh"], link["evidence_en"], link.get("qualifier_zh"), link.get("qualifier_en"),
            source["name_zh"], source["name_en"], source["entity_type"],
            target["name_zh"], target["name_en"], target["entity_type"],
            GuideRecipeQuantities.model_validate(link["recipe"]) if "recipe" in link else None,
        ))

    def read(ids):
        reads.append(tuple(ids))
        return {i: articles[i] for i in reads[-1] if i in articles}

    repo = SimpleNamespace(
        _closed=False, public_only=False, is_mod_guide=True, guide_dataset_id=key, build_id=build,
        manifest={"options": {"detail_game_version": "r4"}, "data_version": "fixture"},
        database_path=Path(__file__), verified_database_identity=file_identity(Path(__file__)),
        articles=articles, edges=edges, reads=reads,
        guide_articles=read, guide_links=lambda article: [
            row for row in edges if article in (row.source_id, row.target_id)
        ],
    )
    catalog = SimpleNamespace(
        _closed=False, repository=repo, build_id=build, public_names_only=False,
        member_ids={k: (k,) for k in articles}, article_names={k: a.name_zh for k, a in articles.items()},
        article_names_en={k: a.name_en for k, a in articles.items()},
    )
    service = SimpleNamespace(repository=repo, serving_dataset_id=key, build_id=build)
    facade = KnowledgeFacade(entry_detail_service=EntryDetailService(service))
    return SimpleNamespace(state=SimpleNamespace(
        dataset_id=key, catalog_service=catalog, public_catalogs=_CATALOGS, knowledge_facade=facade,
        detail_projection_service=service,
    ))


def _render(key, detail, en=False, catalogs=_CATALOGS, *, app=_DEFAULT_APP):
    if app is _DEFAULT_APP:
        app = _mounted(key, detail)
        app.state.public_catalogs = catalogs
    return _render_entry_html(
        detail_dict=detail, dataset_id=key, lang="en" if en else "zh", base_url=_BASE, catalogs=catalogs, app=app,
    )


def _set_description(detail, en, text):
    if en:
        detail["sections"][1]["data"]["items"][0]["text"] = text
    else:
        detail["entry"]["description"] = detail["sections"][0]["data"]["description"] = text


def _bound_app(key, detail, intro, facts=()):
    article, build = detail["entry"]["entity_id"], detail["build_id"]
    card = ModItem.model_validate({
        "summary_zh": intro[0], "summary_en": intro[1], "facts": facts,
        "sources": [{"url": _CITATION, "revision": "v3.1", "locator": "Mist Blade"}],
    })
    app = _mounted(key, detail)
    catalog = app.state.catalog_service
    bound = GuideReading(key, "a" * 64, {article: card}, catalog, "p1-001", build, "b" * 64, "c" * 64)
    app.state.guide_reading = bound
    app.state.mod_items = bound.items
    return app


@pytest.mark.parametrize("root", [False, True])
@pytest.mark.parametrize("en", [False, True])
def test_guide_overview_keeps_the_exact_cited_text_in_paragraphs_and_table(monkeypatch, root, en):
    key = _GUIDES[0]
    detail = _detail(key)
    language = "en" if en else "zh"
    intro = _QUOTE[en] + " <intro> & \"quote\""
    notes = ("<stance>.", "Hold.") if en else ()
    rows = (("Range <m>", "1.25"), ("A & B", "50% < 75%." if en else "50% < 75%。"))
    text = " ".join([intro, *notes, *(f"{k} {v}." for k, v in rows)])
    visible = " ".join([intro, *notes, *(f"{k} {v}" for k, v in rows)])
    _set_description(detail, en, text)
    before = deepcopy(detail)
    child = _mounted(key, detail)
    app = SimpleNamespace(state=SimpleNamespace(dataset_id="eldenring", dataset_apps={key: child})) if root else child
    calls = []

    def parts(state, dataset_id, build_id, entity_id, lang, body, *, quotes):
        assert quotes == (_QUOTE[en],)
        calls.append((state, dataset_id, build_id, entity_id, lang, body))
        return GuideTextParts(intro, notes, rows)

    render_links = seo_pages.render_guide_links

    def links(projected, dataset, lang, description, **kwargs):
        assert description == visible
        return render_links(projected, dataset, lang, description, **kwargs)

    monkeypatch.setattr(seo_pages, "guide_text_parts", parts)
    monkeypatch.setattr(seo_pages, "render_guide_links", links)
    page = _render(key, detail, en, app=app)
    assert detail == before
    assert calls == [(child.state, key, detail["build_id"], detail["entry"]["entity_id"], language, text)]
    overview = page.split('id="section-overview">', 1)[1].split("</section>", 1)[0]
    assert page.count('id="guide-excerpt"') == 1 and 'id="guide-excerpt"' in overview
    assert overview.count("<p>") == 1 + len(notes)
    assert f"<p>{escape(intro)}</p>" in overview
    for note in notes:
        assert f"<p>{escape(note)}</p>" in overview
    for label, value in rows:
        assert f'<th scope="row">{escape(label)}</th>' in overview
        assert f"<td>{escape(value)}</td>" in overview
    assert "<intro>" not in overview and "<stance>" not in overview
    assert "#guide-excerpt" in page and 'id="section-evidence"' in page
    doc = _Page(page.encode())
    assert visible in doc.main and text not in doc.main
    description = doc.meta["description"]
    assert description.endswith(visible)
    assert description == doc.meta["og:description"] == doc.meta["twitter:description"]
    assert description == doc.schema["@graph"][0]["description"]
    projected = deepcopy(detail)
    _set_description(projected, en, visible)
    edition = next(item for item in _EDITIONS if item.key == key)
    assert check_article(lambda _: page.encode(), _BASE, _EDITIONS, edition, projected, en) == 1


def test_paragraphs_without_fields_use_only_visible_quotes_on_this_entry(monkeypatch):
    key = _GUIDES[1]
    detail = _detail(key)
    link, = detail["guide_links"]
    intro = "引言。"
    text = f"{intro} {_QUOTE[0]}"
    detail["entry"]["description"] = detail["sections"][0]["data"]["description"] = text
    app = _mounted(key, detail)
    detail["guide_links"].extend([
        dict(link, evidence_id=link["entity_id"], evidence_zh=intro),
        dict(link, withdrawn=True, evidence_zh=intro),
        dict(link, evidence_zh="未见于正文。"),
        dict(link, name_zh="另一语言未核实", evidence_zh=intro, evidence_en="Not in the English overview."),
        dict(link, dataset_id=_GUIDES[0], name_zh="其他版本", evidence_zh=intro),
    ])
    def parts(*args, quotes):
        assert quotes == (_QUOTE[0],)
        return GuideTextParts(intro, quotes, ())

    monkeypatch.setattr(seo_pages, "guide_text_parts", parts)
    page = _render_entry_html(detail_dict=detail, dataset_id=key, base_url=_BASE, catalogs=_CATALOGS, app=app)
    overview = page.split('id="section-overview">', 1)[1].split("</section>", 1)[0]
    assert f'<div class="guide-text" id="guide-excerpt"><p>{intro}</p> <p>{_QUOTE[0]}</p></div>' in overview
    assert "<table" not in overview
    assert "另一语言未核实" not in page and "其他版本" not in page


@pytest.mark.parametrize("en", [False, True])
@pytest.mark.parametrize("hidden", [False, True])
def test_guide_quote_paragraphs_follow_body_order_and_require_visible_targets(en, hidden):
    key = _GUIDES[2]
    detail = _detail(key, kind="related")
    intro = ("引言。", "Introduction.")
    note = ("时机 < 1 秒。", "Timing < 1 second.")
    text = [f"{intro[i]} {note[i]} {_QUOTE[i]}" for i in (0, 1)]
    detail["entry"]["description"] = detail["sections"][0]["data"]["description"] = text[0]
    detail["sections"][1]["data"]["items"][0]["text"] = text[1]
    target = f"er:mechanic:{key}-timing"
    detail["guide_links"].append(dict(
        detail["guide_links"][0], entity_id=target, name_zh="时机", name_en="Timing",
        evidence_zh=note[0], evidence_en=note[1],
    ))
    app = _bound_app(key, detail, intro)
    site = PublicCatalog(key, "r4", "excerpt", entry_visible=lambda eid: not hidden or eid != target)
    catalogs = tuple(site if item.dataset_id == key else item for item in _CATALOGS)
    app.state.public_catalogs = catalogs
    page = _render_entry_html(detail_dict=detail, dataset_id=key, base_url=_BASE, lang="en" if en else "zh",
                              catalogs=catalogs, app=app)
    overview = page.split('id="section-overview">', 1)[1].split("</section>", 1)[0]
    assert "<table" not in overview and page.count('id="guide-excerpt"') == 1
    if hidden:
        assert page == _render(key, detail, en, catalogs)
        assert f'<p id="guide-excerpt">{escape(text[en])}</p>' in overview
    else:
        assert f"<p>{intro[en]}</p> <p>{escape(note[en])}</p> <p>{_QUOTE[en]}</p>" in overview
    edition = next(item for item in _EDITIONS if item.key == key)
    assert check_article(lambda _: page.encode(), _BASE, _EDITIONS, edition, detail, en) == 1


@pytest.mark.parametrize("en", [False, True])
@pytest.mark.parametrize("binding", ["current", "old_build", "other_dataset"])
def test_only_matching_cards_can_remove_field_terminators_from_the_approved_body(en, binding):
    key = _GUIDES[0]
    detail = _detail(key)
    intro = ("月色🌙。", "Moonlight 🌙.")
    facts = [
        dict(label_zh="重量", label_en="Weight", value_zh="3.0", value_en="3.0"),
        dict(label_zh="效果", label_en="Effect", value_zh=_QUOTE[0], value_en=_QUOTE[1]),
    ]
    _set_description(detail, False, f"{intro[0]} 重量 3.0. 效果 {_QUOTE[0]}.")
    _set_description(detail, True, f"{intro[1]} Weight 3.0. Effect {_QUOTE[1]}.")
    app = _bound_app(key, detail, intro, facts)
    if binding == "old_build":
        detail["build_id"] = "p5-" + "b" * 16
    elif binding == "other_dataset":
        app.state.guide_reading = replace(app.state.guide_reading, dataset=_GUIDES[1])
    page = _render(key, detail, en, app=app)
    if binding != "current":
        assert page == _render(key, detail, en, app=None if binding == "old_build" else _DEFAULT_APP)
        assert f"{_QUOTE[en]}.</p>" in page
        return
    assert f'>{_QUOTE[en]}</blockquote>' in page
    assert "<td>3.0</td>" in page and f"<td>{_QUOTE[en]}</td>" in page
    assert f"{_QUOTE[en]}." not in page
    projected = deepcopy(detail)
    _set_description(projected, False, f"{intro[0]} 重量 3.0 效果 {_QUOTE[0]}")
    _set_description(projected, True, f"{intro[1]} Weight 3.0 Effect {_QUOTE[1]}")
    edition = next(item for item in _EDITIONS if item.key == key)
    assert check_article(lambda _: page.encode(), _BASE, _EDITIONS, edition, projected, en) == 1


@pytest.mark.parametrize("missing", ["zh", "en", "wrong_revision", "wrong_owner"])
def test_one_approved_language_keeps_plain_prose_without_layout_or_links(monkeypatch, missing):
    key = _GUIDES[0]
    detail = _detail(key)
    en = missing == "zh"
    text = _QUOTE[en] + (" Weight 3.0." if en else " 重量 3.0.")
    _set_description(detail, en, text)
    evidence = detail["sections"][1]
    item, = evidence["data"]["items"]
    if missing == "zh":
        detail["sections"][0]["data"]["description"] = ""
    elif missing == "en":
        detail["sections"].remove(evidence)
    elif missing == "wrong_revision":
        evidence["source_refs"] = item["source_refs"] = [dict(item["source_refs"][0], revision="v4.0")]
    else:
        item["owner_entity_id"] = detail["guide_links"][0]["entity_id"]
    app = SimpleNamespace(state=SimpleNamespace(dataset_id=key))
    monkeypatch.setattr(seo_pages, "guide_text_parts", lambda *_, **kw: pytest.fail("single-language layout"))
    page = _render(key, detail, en, app=app)
    assert f"<p>{text}</p>" in page and 'id="section-evidence"' in page
    assert "guide-excerpt" not in page and "guide-links" not in page and "guide-text" not in page


@pytest.mark.parametrize("parts", [
    None,
    GuideTextParts("PRIVATE", (), (("unmatched", "1."),)),
    GuideTextParts(_QUOTE[0], (), (("重量", "3.0"),)),
])
def test_unavailable_or_mismatched_structure_preserves_original_overview(monkeypatch, parts):
    key = _GUIDES[1]
    detail = _detail(key)
    text = f"{_QUOTE[0]} 重量 3.0"
    _set_description(detail, False, text)
    app = _mounted(key, detail)
    monkeypatch.setattr(seo_pages, "guide_text_parts", lambda *_, **kw: parts)
    page = _render_entry_html(detail_dict=detail, dataset_id=key, base_url=_BASE, catalogs=_CATALOGS, app=app)
    assert page == _render(key, detail)
    assert f'<p id="guide-excerpt">{text}</p>' in page


@pytest.mark.parametrize("case", ["restricted", "foreign", "missing"])
def test_guide_layout_requires_visible_prose_and_a_matching_mount(monkeypatch, case):
    key = _GUIDES[1]
    detail = _detail(key)
    child = SimpleNamespace(state=SimpleNamespace(dataset_id=key))
    app = SimpleNamespace(state=SimpleNamespace(dataset_id="eldenring", dataset_apps={key: child}))
    if case == "restricted":
        detail["sections"][0]["source_refs"][0]["withdrawn"] = True
    elif case == "foreign":
        child.state.dataset_id = _GUIDES[2]
    else:
        app.state.dataset_apps.clear()
    monkeypatch.setattr(seo_pages, "guide_text_parts", lambda *_, **kw: pytest.fail("unexpected guide lookup"))
    page = _render_entry_html(detail_dict=detail, dataset_id=key, base_url=_BASE, catalogs=_CATALOGS, app=app)
    assert page == _render(key, detail, app=None)
    assert ("section-overview" in page) == (case != "restricted")


@pytest.mark.parametrize("key", _GUIDES)
@pytest.mark.parametrize("incoming", [False, True])
@pytest.mark.parametrize("en", [False, True])
def test_reviewed_links_and_external_citations_keep_their_separate_public_contracts(key, incoming, en):
    detail = _detail(key, incoming=incoming)
    page = _render(key, detail, en)
    edition = next(item for item in _EDITIONS if item.key == key)

    def read(path, body=None):
        assert path == edition.page(detail["entry"]["entity_id"], en) and body is None
        return page.encode()

    assert check_article(read, _BASE, _EDITIONS, edition, detail, en) == 1
    card = page.split('<section class="card guide-links">', 1)[1].split("</section>", 1)[0]
    navigation, heading, section = card.partition('<h2 id="section-guide-links">')
    owner = edition.home(en) + "#/entry/" + quote(detail["entry"]["entity_id"], safe="")
    jump = owner + "?anchor=section-guide-links&readFrom=section-guide-links"
    label = "Open in app · Guide links" if en else "在交互页打开「指南关联」"
    action = "Open in app" if en else "交互页打开"
    assert heading
    assert navigation == f'<a class="chapter-open" href="{escape(jump)}" aria-label="{label}">{action}</a>'
    assert [url for url in _Page(page.encode()).anchors if "#/entry" in url] == [
        owner,
        owner + "?anchor=guide-excerpt&readFrom=section-overview",
        jump,
        owner + "?anchor=section-evidence&readFrom=section-evidence",
    ]
    link, = detail["guide_links"]
    href = edition.page(link["entity_id"], en)
    witness = edition.page(link["evidence_id"], en) + "#guide-excerpt"
    assert section.count("href=") == 2 and section.count("cite=") == 1
    assert f'href="{href}">{link["name_en" if en else "name_zh"]}</a>' in section
    assert f'cite="{witness}">{_QUOTE[en]}</blockquote>' in section
    assert f'href="{witness}">' in section and 'id="guide-excerpt"' in page
    assert (_SCOPE[en] in section and _SCOPE[not en] not in section and _QUOTE[not en] not in section)
    assert ("default skill" if en else "自带战技") in section
    assert ("Check separately" if en else "能否更换需另行确认") in section
    assert section.index("Mist Blade" if en else "晨雾剑") < section.index("Gale" if en else "岚")
    assert "#/entry" not in section and _CITATION not in card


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
    app = _mounted(key, detail)
    repo = app.state.catalog_service.repository
    peer = repo.articles[link["entity_id"]]
    repo.articles[link["entity_id"]] = replace(peer, english=peer.name_en + "\n\n" + fields["evidence_en"])
    page = _render(key, detail, True, app=app)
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
    app = _mounted(key, detail)
    detail["guide_links"][0].update(change)
    assert "guide-links" not in _render(key, detail, app=app)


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
    app = _mounted(key, detail)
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
    english = _render(key, detail, True, app=app)
    for marker in (*_QUOTE, _CITATION, "section-overview", "section-evidence", "guide-links", "guide-excerpt",
                   "Conflicting article.", '"citation":'):
        assert marker not in english
    chinese = _render(key, detail, app=app)
    assert (_QUOTE[0] in chinese) == (part not in ("overview", "source"))


@pytest.mark.parametrize("code", ["v3.2", "private/file", "a" * 64])
def test_reused_url_does_not_invent_one_revision_or_expose_private_version_data(code):
    key = _GUIDES[1]
    detail = _detail(key)
    detail["sections"][0]["source_refs"].append(
        {"source_id": f"{key}:other", "url": _CITATION, "revision": code, "license": "Reviewed"}
    )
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


@pytest.mark.parametrize("surface", ["detail", "zh", "en"])
@pytest.mark.parametrize("lost", ["member", "name", "edition"])
def test_guide_witness_must_still_be_available_when_returning_the_response(monkeypatch, surface, lost):
    key = _GUIDES[0]
    detail = _detail(key, witness="other")
    local = EntryDetail.model_validate(detail)
    app = _mounted(key, detail)
    state = app.state
    catalog = state.catalog_service
    target = local.guide_links[0].entity_id

    def read():
        if surface == "detail":
            result = public_detail(state, local.entry.entity_id, local)
            return result.model_dump_json() if result is not None else ""
        try:
            return _render(key, detail, surface == "en", app=app)
        except HTTPException as exc:
            assert exc.status_code == 503 and "no-store" in exc.headers["Cache-Control"]
            return ""

    quote_text = _QUOTE[surface == "en"]
    assert quote_text in read()
    with monkeypatch.context() as patch:
        module, name = (projection, "guide_text_parts") if surface == "detail" else (seo_pages, "_render_shell")
        render = getattr(module, name)

        def withdraw(*args, **kwargs):
            value = render(*args, **kwargs)
            if lost == "member":
                patch.setitem(catalog.member_ids, target, ())
            elif lost == "name":
                patch.setitem(catalog.article_names_en, target, "Different article")
            else:
                patch.setattr(state, "public_catalogs", (PublicCatalog(key, "r5", "excerpt"),))
            return value

        patch.setattr(module, name, withdraw)
        response = read()
        assert quote_text not in response and quote(target, safe="") not in response and target not in response
    assert quote_text in read()
    assert len(catalog.repository.reads) == 3


def test_removed_guide_target_cannot_republish_its_quoted_text_in_the_other_article():
    key = _GUIDES[0]
    detail = _detail(key, witness="other")
    edition = PublicCatalog(key, "r4", "excerpt", entry_visible=lambda target: target == detail["entry"]["entity_id"])
    for english in (True, False):
        page = _render(key, detail, english, catalogs=(edition,))
        assert _CITATION in page and _QUOTE[english] not in page
        assert "guide-links" not in page and "#guide-excerpt" not in page


@pytest.mark.parametrize("incoming", [False, True])
def test_cross_entry_quotes_match_both_public_readers_and_the_owners_anchor(incoming):
    key = _GUIDES[0]
    witness = "weapon" if incoming else "other"
    reader = _detail(key, incoming=incoming, witness=witness)
    owner = _detail(key, incoming=not incoming, witness=witness)
    app = _mounted(key, reader)
    repo = app.state.catalog_service.repository
    for detail in (reader, owner):
        eid = detail["entry"]["entity_id"]
        local = EntryDetail.model_validate(detail)
        projected = public_detail(app.state, eid, local)
        assert projected.guide_links == local.guide_links and len(projected.guide_links) == 1
        link, = projected.guide_links
        assert link.evidence_id == owner["entry"]["entity_id"]
        for en in (False, True):
            page = _render(key, detail, en, app=app)
            anchor = quote(link.evidence_id, safe="") + ("?lang=en" if en else "") + "#guide-excerpt"
            assert f'{anchor}">{_QUOTE[en]}</blockquote>' in page and f'href="/datasets/{key}/entries/{anchor}"' in page
            assert page.count('id="guide-excerpt"') == 1
            overview = page.split('id="section-overview">', 1)[1].split("</section>", 1)[0]
            assert (_QUOTE[en] in overview) == (detail is owner)
    assert len(repo.reads) == 6
    assert all(len(ids) == 2 and set(ids) == set(repo.articles) for ids in repo.reads)


@pytest.mark.parametrize("witness", ["weapon", "other"])
@pytest.mark.parametrize("reason", [
    "revoked", "restricted", "no_zh", "no_en", "wrong_document", "wrong_id", "stale_name", "not_found",
    "other_dataset", "old_build", "service_replaced", "names_only", "closed", "closed_during_read", "read_error",
    "bad_owner", "bad_qualifier", "no_edge", "canonical_redirect",
])
def test_listed_neighbour_needs_an_approved_bilingual_article_and_the_same_edge(witness, reason):
    key = _GUIDES[0]
    detail = _detail(key, witness=witness)
    app = _mounted(key, detail)
    state, eid = app.state, detail["entry"]["entity_id"]
    repo = state.catalog_service.repository
    target = detail["guide_links"][0]["entity_id"]
    peer = repo.articles[target]
    if reason == "revoked":
        peer.source_refs[0]["withdrawn"] = True
    elif reason == "restricted":
        peer.source_refs[0]["license"] = "仅限本地"
    elif reason == "no_zh":
        repo.articles[target] = replace(peer, description="")
    elif reason == "no_en":
        repo.articles[target] = replace(peer, english=peer.name_en + "\n\n")
    elif reason == "wrong_document":
        peer.source_refs[0]["record_ids"] = [eid]
    elif reason == "wrong_id":
        repo.articles[target] = replace(peer, entity_id=eid)
    elif reason == "stale_name":
        repo.articles[target] = replace(peer, name_en="A different entry")
    elif reason == "not_found":
        del repo.articles[target]
    elif reason == "other_dataset":
        repo.guide_dataset_id = _GUIDES[1]
    elif reason == "old_build":
        repo.build_id = "p5-old"
    elif reason == "service_replaced":
        state.detail_projection_service = SimpleNamespace(repository=object())
    elif reason == "names_only":
        state.catalog_service.public_names_only = True
    elif reason == "closed":
        repo._closed = True
    elif reason == "closed_during_read":
        def close(ids):
            state.catalog_service._closed = True
            return {i: repo.articles[i] for i in ids}

        repo.guide_articles = close
    elif reason == "read_error":
        def fail(_):
            raise RuntimeError("local detail unavailable")

        repo.guide_articles = fail
    elif reason == "bad_owner":
        repo.edges[0] = replace(repo.edges[0], evidence_id=eid if witness == "other" else target)
    elif reason == "bad_qualifier":
        repo.edges[0] = replace(repo.edges[0], qualifier_en="Another context.")
    elif reason == "no_edge":
        repo.edges.clear()
    else:
        state.catalog_service.article_for_member = lambda _: eid
        state.catalog_service.member_ids[eid] = (eid, target)

    local = EntryDetail.model_validate(detail)
    projected = public_detail(state, eid, local)
    assert projected.entry.description == local.entry.description
    assert not projected.guide_links and len(local.guide_links) == 1
    if witness == "other":
        assert all(text not in projected.model_dump_json() for text in _QUOTE)
    for en in (False, True):
        page = _render(key, detail, en, app=app)
        assert _CITATION in page and 'id="section-overview"' in page
        assert "guide-links" not in page and "guide-excerpt" not in page
        assert (_QUOTE[en] in page) == (witness == "weapon")
        assert "local detail unavailable" not in page


@pytest.mark.parametrize("change", ["withdrawn", "closed_service", "closed_catalog", "unlisted"])
def test_guide_optional_lookup_never_overrides_the_hosts_own_grant(change, monkeypatch):
    key = _GUIDES[0]
    detail = _detail(key, witness="other")
    local = EntryDetail.model_validate(detail)
    state = _mounted(key, detail).state
    catalog = state.catalog_service
    repo = catalog.repository
    eid = local.entry.entity_id
    if change in {"closed_service", "closed_catalog"}:
        state.search_service = state.detail_projection_service
    assert public_detail(state, eid, local).guide_links
    with monkeypatch.context() as patch:
        read = repo.guide_articles

        def lose_grant(ids):
            result = read(ids)
            if change == "withdrawn":
                patch.setitem(repo.manifest, "withdrawn", True)
            elif change == "closed_service":
                patch.setattr(state.search_service, "_closed", True, raising=False)
            elif change == "closed_catalog":
                patch.setattr(catalog, "_closed", True)
            else:
                patch.setitem(catalog.member_ids, eid, ())
            return result

        patch.setattr(repo, "guide_articles", lose_grant)
        assert public_detail(state, eid, local) is None
    assert public_detail(state, eid, local).guide_links == local.guide_links


@pytest.mark.parametrize("english", [True, False])
def test_changed_quote_in_either_language_withdraws_only_that_neighbour_without_a_stale_cache(english):
    key = _GUIDES[0]
    detail = _detail(key, kind="related", witness="other")
    link, = detail["guide_links"]
    other = f"er:mechanic:{key}-second"
    sibling = dict(link, entity_id=other, evidence_id=other, name_zh="另一条", name_en="Another")
    detail["guide_links"].append(sibling)
    app = _mounted(key, detail)
    eid, target = detail["entry"]["entity_id"], link["entity_id"]
    local = EntryDetail.model_validate(detail)
    repo = app.state.catalog_service.repository
    peer = repo.articles[target]
    assert len(public_detail(app.state, eid, local).guide_links) == 2
    repo.articles[target] = (replace(peer, english=peer.english.replace("gust", "gusts"))
                             if english else replace(peer, description=peer.description.replace("。", "！")))
    kept, = public_detail(app.state, eid, local).guide_links
    assert kept.entity_id == sibling["entity_id"]
    for en in (False, True):
        page = _render(key, detail, en, app=app)
        assert page.count("<blockquote") == 1
        assert quote(target, safe="") not in page and quote(kept.entity_id, safe="") in page
    repo.articles[target] = peer
    assert len(public_detail(app.state, eid, local).guide_links) == 2
    assert len(repo.reads) == 5 and all(len(batch) == 3 for batch in repo.reads)


def test_no_live_mount_keeps_the_host_body_and_cannot_publish_another_entry():
    key = _GUIDES[1]
    detail = _detail(key, witness="other")
    page = _render(key, detail, app=None)
    assert detail["entry"]["description"] in page and _CITATION in page
    assert "guide-links" not in page and "guide-excerpt" not in page and _QUOTE[0] not in page


@pytest.mark.parametrize("change", [
    "disabled", "not_ready", "replaced_file", "wrong_release", "wrong_data_version", "wrong_source",
])
def test_stale_or_disabled_reader_cannot_approve_quotes_even_with_identical_prose(change):
    key = _GUIDES[1]
    detail = _detail(key, witness="other")
    app = _mounted(key, detail)
    state = app.state
    if change == "disabled":
        state.detail_enabled = False
    elif change == "not_ready":
        state.detail_diagnostics = {"status": "unavailable", "build_id": detail["build_id"]}
    elif change == "replaced_file":
        state.catalog_service.repository.verified_database_identity = (0, 0, 0, 0)
    elif change == "wrong_release":
        state.catalog_service.repository.manifest["options"]["detail_game_version"] = "old"
    elif change == "wrong_data_version":
        detail["data_version"] = "old"
    else:
        detail["sections"][0]["source_refs"][0]["source_id"] = "other-guide:guide-proof"
    local = EntryDetail.model_validate(detail)
    assert not public_detail(state, local.entry.entity_id, local).guide_links
    for en in (False, True):
        page = _render(key, detail, en, app=app)
        assert "guide-links" not in page and _QUOTE[en] not in page and _CITATION in page


def test_withdrawn_ingredient_removes_the_complete_formula_and_reverse_quote_in_one_batch():
    key = _GUIDES[0]
    powder = dict(entity_id=f"er:item:{key}-powder", entity_type="item", name_zh="粉末", name_en="Powder")
    salt = dict(entity_id=f"er:material:{key}-salt", entity_type="material", name_zh="盐", name_en="Salt")
    sand = dict(entity_id=f"er:material:{key}-sand", entity_type="material", name_zh="沙", name_en="Sand")
    zh, en = "粉末 ×1 ← 盐 ×2 + 沙 ×3", "Powder ×1 ← Salt ×2 + Sand ×3"
    product, ingredient = _detail(key), _detail(key, incoming=True)
    for page, row in ((product, powder), (ingredient, salt)):
        page["entry"].update(row, detail_kind=row["entity_type"])
        page["sections"][1]["data"]["items"][0]["owner_entity_id"] = row["entity_id"]
    _set_description(product, False, zh + "。")
    _set_description(product, True, en + ".")
    product["guide_links"] = [
        dict(row, kind="crafting_ingredient", source_type="mod_guide", direction="outgoing",
             evidence_id=powder["entity_id"], evidence_zh=zh, evidence_en=en, qualifier_zh=f"×{n}", qualifier_en=f"×{n}",
             recipe=dict(output_quantity=1, ingredient_quantity=n))
        for row, n in ((salt, 2), (sand, 3))
    ]
    ingredient["guide_links"] = [{**product["guide_links"][0], **powder, "direction": "incoming"}]
    app = _mounted(key, product)
    repo = app.state.catalog_service.repository
    for withdrawn in (False, True):
        if withdrawn:
            repo.articles[sand["entity_id"]].source_refs[0]["withdrawn"] = True
        for detail in (product, ingredient):
            local = EntryDetail.model_validate(detail)
            projected = public_detail(app.state, local.entry.entity_id, local)
            assert len(projected.guide_links) == (0 if withdrawn else len(local.guide_links))
            assert projected.entry.description == local.entry.description
            for english, text in enumerate((zh, en)):
                page = _render(key, detail, bool(english), app=app)
                assert page.count("<blockquote") == int(not withdrawn)
                assert ('id="guide-excerpt"' in page) == (not withdrawn)
                if detail is ingredient:
                    assert (text in page) == (not withdrawn)
    assert len(repo.reads) == 12 and all(len(batch) == 3 for batch in repo.reads)

"""The clean entry URL uses the public reading surface even on loopback."""
from __future__ import annotations

from dataclasses import replace
from functools import lru_cache
from html import escape
from unittest.mock import Mock
from urllib.parse import quote, urlencode

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import topic_collections
from elden_rag.application.acquisition_presentation import (
    UNCONFIRMED_ACQUISITION_EN, UNCONFIRMED_ACQUISITION_ZH,
)
from elden_rag.domain.entry_detail import EntryDetail
from elden_rag.interfaces import wiki_topics
from elden_rag.interfaces.public_detail import public_detail
from elden_rag.interfaces.seo_pages import _entry_meta_description, _render_entry_html
from elden_rag.interfaces.seo_urls import PublicCatalog
from elden_rag.storage import ReadOnlyRepository
from tests.rag.interfaces.test_map_routes_current import current_vanilla
from tests.rag.interfaces.test_reading_collections import DETAIL, PROXY, mounted
from tests.rag.interfaces.test_seo_publication import _Head, _application
from tests.rag.interfaces.test_wiki_topics import BOOK, OTHER, PART


ARTICLE, PEER = PART.entries
PATH = "/entries/" + quote(ARTICLE, safe="")
NO_DATA = {"kind": "acquisition", "availability": "no_data", "context": {}}
GUIDE = "age-of-night-guide"


def _detail(*, source="local_game_zh_text", description="PRIVATE-TEXT", acquisition=NO_DATA, build=DETAIL):
    refs = [{"source_id": source, "revision": "PRIVATE-REVISION"}]
    return EntryDetail.model_validate({
        "build_id": build, "profile": "local-full",
        "entry": {"entity_id": ARTICLE, "entity_type": "weapon", "subcategory": "sword",
                  "name_zh": "测试剑", "name_en": "Test Sword", "detail_kind": "weapon",
                  "description": "PRIVATE-IDENTITY", "aliases": ["PRIVATE-ALIAS"]},
        "links": {"self": f"/v1/entries/{ARTICLE}/detail", "legacy_entity": f"/v1/entities/{ARTICLE}"},
        "sections": [
            {"kind": "overview", "availability": "available", "context": {}, "source_refs": refs,
             "data": {"description": description}},
            {"kind": "evidence", "availability": "available", "context": {}, "source_refs": refs,
             "data": {"items": [{"evidence_id": "PRIVATE-ID", "evidence_type": "chunk",
                                 "language": "en", "text": "English overview.", "owner_entity_id": ARTICLE,
                                 "source_refs": refs}]}},
            acquisition,
        ],
    })


@pytest.fixture
def page(mounted, monkeypatch):
    client, state, rows = mounted
    catalog = state.catalog_service
    facets = {key: [{"value": value, "count": 1}] for key, value in (
        ("types", "weapon"), ("weapon_types", "5"), ("acquisition_types", "pickup"), ("regions", "Caelid"),
    )}

    def article_facets(query, *, base_entity_ids):
        assert base_entity_ids == frozenset({ARTICLE})
        assert not query.query and not query.subcategories
        return facets

    catalog.article_names_en = {}
    catalog.article_types = {ARTICLE: ("weapon",)}
    catalog.eligible_entity_ids = lambda query: frozenset(catalog.member_ids)
    catalog.facets_for_query = article_facets
    catalog.facets_and_matches = lambda query, *, base_entity_ids: (
        catalog.facets_for_query(query, base_entity_ids=base_entity_ids), set(base_entity_ids),
    )
    catalog.nearby_articles = lambda article, query: iter([
        {"id": ARTICLE, "name": "PRIVATE-SELF"},
        {"id": PEER, "name": "同类剑", "name_en": "Steel & Ash"},
        {"id": OTHER.chapters[0].entries[0], "name": "PRIVATE-PEER", "withdrawn": True},
    ])

    def lookup(request):
        assert request.entity_id == ARTICLE
        return _detail()

    monkeypatch.setattr(state.knowledge_facade, "get_entry_detail", lookup)
    return client, state, rows, facets


def _public_catalogue(state, *, verified):
    # A release has a single, filtered reader bound to both the facade and
    # catalogue. A local detail reader cannot certify a release by itself.
    reader = Mock(spec=ReadOnlyRepository, build_id=DETAIL, manifest={"active_build_id": DETAIL},
                  public_only=True, verified_public_release=verified, is_mod_guide=False, _closed=False)
    state.catalog_service.repository = reader
    state.detail_projection_service = None
    service = state.search_service
    service.repository = service.quest_projection_repository = reader
    service.build_id = DETAIL
    service.hybrid_engine = service.vector_retriever = None
    service.evidence_hydrator = service.mod_fact_lookup = None
    service.retrievers = {}


def _html(client, lang="zh"):
    response = client.get(PATH, params={"lang": lang})
    assert response.status_code == 200 and "must-revalidate" in response.headers["cache-control"]
    assert "PRIVATE-" not in response.text and "file:" not in response.text
    return response.text


def _assert_weapon_filters(html, head, home, lang, *, released):
    label = "Greatsword" if lang == "en" else "大剑"
    keys = ["acquisition_types=pickup", "regions=Caelid"]
    if released:
        keys.insert(0, "weapon_types=5")
        assert (home + "#/search?type=weapon&weapon_types=5", label) in head.main_links
    else:
        assert label not in html and "weapon_types" not in html
    assert [url for url in head.routes if "#/search?" in url] == [
        home + "#/search?type=weapon&" + key for key in keys
    ]
    owner = home + "#/entry/" + quote(ARTICLE, safe="")
    assert [url for url in head.routes if "anchor=section-catalog-navigation" in url] == [
        owner + "?anchor=section-catalog-navigation&readFrom=section-catalog-navigation",
    ]


@pytest.fixture
def chapter_page(page, monkeypatch):
    client, state, rows, _ = page
    goods = OTHER.chapters[0].entries[0]
    part = replace(PART, entries=(goods, ARTICLE, PEER))
    monkeypatch.setattr(topic_collections, "_editorial_order", lambda: (replace(BOOK, chapters=(part,), target=3),))
    catalog = state.catalog_service
    catalog.article_types = {goods: ("item",), PEER: ("weapon",)}
    catalog.article_names.update({goods: "同类剑", PEER: "同类剑"})
    catalog.article_names_en.update({goods: "Steel & Ash", PEER: "Steel & Ash"})
    return client, state, rows, goods


@pytest.fixture
def guide_page(page):
    client, state, _, _ = page
    state.dataset_id = GUIDE
    state.public_catalogs = (PublicCatalog(GUIDE, "1.0", "excerpt"),)
    catalog = state.catalog_service
    catalog.repository.is_mod_guide = True
    catalog.repository.guide_dataset_id = GUIDE
    catalog.article_types = {ARTICLE: ("weapon",), PEER: ("weapon",)}
    catalog.article_names.update({ARTICLE: "测试剑", PEER: "同类剑"})
    catalog.article_names_en = {ARTICLE: "Test Sword", PEER: "Steel & Ash"}
    raw = _detail().model_dump(mode="json")
    raw["entry"]["subcategory"] = "mod_guide"
    source = {"source_id": "guide-proof", "revision": "v1", "url": "https://docs.example.org/guide",
              "license": "专有游戏与 Mod 内容（本地只读声明）", "usage_restrictions": "local-full"}
    overview, evidence, _ = raw["sections"]
    overview["source_refs"] = evidence["source_refs"] = [source]
    evidence["data"]["items"][0].update(text="PRIVATE-EN", source_refs=[source])

    def read():
        detail = EntryDetail.model_validate(raw)
        result = public_detail(state, ARTICLE, detail)
        assert result is not None
        pages = tuple(_render_entry_html(
            app=client.app, detail_dict=detail.model_dump(mode="json"), catalogs=state.public_catalogs,
            dataset_id=GUIDE, base_url="https://site.invalid", lang=lang,
        ) for lang in ("zh", "en"))
        return result, pages

    return state, raw, read


@pytest.mark.synthetic_contract
class TestSeoEntryReading:
    @pytest.mark.parametrize("empty", [False, True])
    def test_restricted_guide_only_uses_public_catalogue_titles_and_type(self, guide_page, empty):
        state, raw, read = guide_page
        if empty:
            raw["entry"]["description"] = None
            raw["sections"] = [{"kind": "overview", "availability": "no_data", "context": {}}]
        state.catalog_service.facets_for_query = lambda *_a, **_k: pytest.fail("guide facets may include local traits")
        detail, pages = read()
        nav = detail.catalog_navigation
        assert nav and [(tag.facet, tag.value) for tag in nav.filters] == [("types", "weapon")]
        assert [peer.model_dump() for peer in nav.peers] == [
            {"id": PEER, "name": "同类剑", "name_en": "Steel & Ash"},
        ]
        assert not detail.entry.description and not detail.guide_links
        assert all(not chapter.data and not chapter.source_refs for chapter in detail.sections)
        for output in (detail.model_dump_json(), *pages):
            assert not any(token in output for token in (
                "PRIVATE-", "guide-proof", "docs.example.org", "专有游戏", "Caelid", "pickup",
            ))
        for html, suffix, label in zip(pages, ("", "?lang=en"), ("同类剑", "Steel &amp; Ash"), strict=True):
            routes = _Head(html).routes
            prefix = f"/datasets/{GUIDE}/entries/"
            assert prefix + quote(PEER, safe="") + suffix in routes
            assert prefix + "?type=weapon" + suffix.replace("?", "&") in routes
            assert label in html and "section-catalog-navigation" in html
            assert ("Browse by type" if suffix else "按类型浏览") in html
            assert not any(part in html for part in ("获取标签", "地区标签", "Acquisition tags", "Region tags"))
            assert "section-topic-reading" not in html and "section-overview" not in html

    @pytest.mark.parametrize("dataset", [GUIDE, "golden-age-guide", "erte-guide"])
    def test_restricted_guide_type_page_reads_only_the_title_index(self, dataset):
        app = _application(dataset)
        app.state.public_catalogs = (PublicCatalog(dataset, "1.0", "excerpt"),)
        catalog = app.state.catalog_service
        catalog.build_id = DETAIL
        catalog.public_names_only = True
        catalog.browse = lambda *_: pytest.fail("the type page must not read the full catalogue")
        catalog.summary = lambda: {"total": 2, "type_counts": {"weapon": 1, "skill": 1}}
        catalog.article_names_en = {ARTICLE: "Test Sword", PEER: "Other Skill"}
        catalog.names_for_browse = lambda sort: iter((
            {"id": ARTICLE, "name": "测试剑", "name_en": "Test Sword", "type": "weapon", "types": ["weapon"]},
            {"id": PEER, "name": "另一战技", "name_en": "Other Skill", "type": "skill", "types": ["skill"]},
        ))
        with TestClient(app) as client:
            for lang in ("zh", "en"):
                response = client.get("/entries/", params={"type": "weapon", "lang": lang})
                assert response.status_code == 200
                routes = _Head(response.text).routes
                suffix = "?lang=en" if lang == "en" else ""
                assert f"/datasets/{dataset}/entries/{quote(ARTICLE, safe='')}{suffix}" in routes
                assert quote(PEER, safe="") not in response.text
                assert not any(key in response.text for key in ("regions=", "acquisition_types=", "weapon_types="))

    @pytest.mark.parametrize("language", ["zh", "en", "both"])
    def test_any_public_guide_description_skips_neighbours_in_both_languages(self, guide_page, language):
        state, raw, read = guide_page
        overview, evidence, _ = raw["sections"]
        ref = overview["source_refs"][0]
        ref.update(license="public", usage_restrictions="public")
        overview["data"]["description"] = None if language == "en" else "公开说明"
        evidence["data"]["items"][0]["text"] = "" if language == "zh" else "Guide notes."
        state.catalog_service.nearby_articles = lambda *_: pytest.fail("the guide already has a description")
        detail, pages = read()
        assert not detail.catalog_navigation
        assert ("公开说明" in pages[0]) == (language != "en")
        assert ("Guide notes." in pages[1]) == (language != "zh")
        assert all("section-catalog-navigation" not in html for html in pages)

    @pytest.mark.parametrize("problem", ["withdrawn", "other-type", "stale-title"])
    def test_unavailable_guide_peer_keeps_the_type_without_widening_the_group(self, guide_page, problem):
        state, _, read = guide_page
        if problem == "withdrawn":
            state.public_catalogs = (replace(state.public_catalogs[0], entry_visible=lambda i: i != PEER),)
        elif problem == "other-type":
            state.catalog_service.article_types[PEER] = ("skill",)
        else:
            state.catalog_service.article_names_en[PEER] = "Updated name"
        detail, pages = read()
        assert detail.catalog_navigation and not detail.catalog_navigation.peers
        assert all("section-catalog-navigation" in html and quote(PEER, safe="") not in html for html in pages)

    @pytest.mark.parametrize("mismatch", ["build", "dataset", "unmounted", "withdrawn", "replaced"])
    def test_unavailable_guide_cannot_borrow_a_catalogue(self, guide_page, mismatch):
        state, raw, read = guide_page
        if mismatch == "build":
            raw["build_id"] = "old"
        elif mismatch == "dataset":
            state.catalog_service.repository.guide_dataset_id = "other-guide"
        elif mismatch == "unmounted":
            state.public_catalogs = ()
        elif mismatch == "replaced":
            neighbours = state.catalog_service.nearby_articles

            def replace_site(article, query):
                state.public_catalogs = (replace(state.public_catalogs[0]),)
                return neighbours(article, query)

            state.catalog_service.nearby_articles = replace_site
        else:
            state.public_catalogs = (replace(state.public_catalogs[0], entry_visible=lambda _: False),)
        detail, pages = read()
        assert not detail.catalog_navigation
        assert all("section-catalog-navigation" not in html for html in pages)

    @pytest.mark.parametrize("lang", ["zh", "en"])
    def test_same_edition_only_renders_public_passage_and_independent_catalogue_links(self, page, lang):
        client, _, _, _ = page
        en = lang == "en"
        html = _html(client, lang)
        head = _Head(html)
        suffix = "?lang=en" if en else ""
        home = "/ui/" + suffix
        blurb = PART.blurb_en if en else PART.blurb
        assert blurb in html.split("<body", 1)[1] and blurb in head.meta["description"]
        assert head.meta["description"] == head.schema["@graph"][0]["description"]
        assert home + "#/topic/collections?set=test-set&pick=er%3Aweapon%3A1" in head.routes
        assert "section-overview" not in html and "English overview." not in html
        assert "section-acquisition" not in html
        assert UNCONFIRMED_ACQUISITION_ZH not in html and UNCONFIRMED_ACQUISITION_EN not in html
        assert ("Acquisition tags" if en else "获取标签") in html
        assert ("Region tags" if en else "地区标签") in html
        _assert_weapon_filters(html, head, home, lang, released=False)
        assert ("Caelid" if en else "盖利德") in html
        assert ("route" if en else "不能据此确定获取路线") in html
        assert "/entries/?type=weapon" + ("&lang=en" if en else "") in head.routes
        assert "/entries/er%3Aweapon%3A2" + suffix in head.routes
        assert ("Steel &amp; Ash" if en else "同类剑") in html

    @pytest.mark.parametrize("lang", ["zh", "en"])
    @pytest.mark.parametrize("verified", [False, True])
    def test_public_only_catalogue_requires_a_verified_release_for_weapon_filters(self, page, lang, verified):
        client, state, _, _ = page
        _public_catalogue(state, verified=verified)
        html = _html(client, lang)
        home = "/ui/?lang=en" if lang == "en" else "/ui/"
        if verified:
            _assert_weapon_filters(html, _Head(html), home, lang, released=True)
        else:
            assert "Greatsword" not in html and "大剑" not in html
            assert all(key not in html for key in ("weapon_types", "acquisition_types", "regions=", "Caelid"))
            assert not any("#/search?" in route for route in _Head(html).routes)
        assert "section-topic-reading" not in html and "test-set" not in html

    def test_share_descriptions_stop_at_the_last_english_sentence_without_clipping_the_page(self, page, monkeypatch):
        client, state, _, _ = page
        state.public_catalogs = (PublicCatalog("eldenring", "1.17.1", "excerpt"),)
        excerpt = "Which sword was left here? The inscription reads “Iron & Ash!”"
        part = replace(PART, blurb_en=excerpt + " Follow the path" * 10 + ".", blurb="导读。" + "沿路寻找。" * 50)
        monkeypatch.setattr(topic_collections, "_editorial_order", lambda: (replace(BOOK, chapters=(part,)),))
        for lang, blurb in (("en", part.blurb_en), ("zh", part.blurb)):
            html = _html(client, lang)
            head = _Head(html)
            desc = head.meta["description"]
            assert desc == head.meta["og:description"] == head.meta["twitter:description"]
            assert desc == head.schema["@graph"][0]["description"]
            assert escape(blurb) in html.split("<body", 1)[1]
            if lang == "en":
                assert desc.startswith("Indexed release 1.17.1 · ") and len(desc) <= 220
                assert desc.endswith(f"{BOOK.title_en} · {excerpt}")
            else:
                prefix = "收录版本 1.17.1 · 部分收录 · 艾尔登法环游戏原版「测试剑 (Test Sword)」（武器）。《一套》"
                assert desc == (prefix + blurb)[:220]

    @pytest.mark.parametrize(("prefix", "kept", "next_word"), [
        pytest.param("Test Sword. ", "Brief. " + "follow " * 24 + "the Sword of St. Trina", "uninterrupted",
                     id="short-sentence-and-abbreviation"),
        pytest.param("Selected entries · " * 6 + "Test Sword. ", "follow the knight", "unbroken" * 30,
                     id="long-title-without-a-summary-sentence"),
        pytest.param("", "word " * 43 + "at", "1.17.1", id="version-dot-at-limit"),
    ])
    def test_english_share_short_or_missing_sentence_ends_at_a_word(self, prefix, kept, next_word):
        assert _entry_meta_description(prefix, f"{kept} {next_word}", is_en=True) == prefix + kept + "…"

    @pytest.mark.parametrize(("tail", "ending"), [("x", "x"), (". More", "."), (" more", "…"), ("xx", "…")])
    def test_english_share_limit_includes_punctuation_even_for_a_single_long_word(self, tail, ending):
        word = "x" * 219
        assert _entry_meta_description("", word + tail, is_en=True) == word + ending

    @pytest.mark.parametrize("lang", ["zh", "en"])
    def test_topic_siblings_use_chapter_order_and_public_titles_even_for_homonyms(self, chapter_page, lang):
        client, _, _, goods = chapter_page
        en = lang == "en"
        suffix = "?lang=en" if en else ""
        html = _html(client, lang)
        body = html.split('id="section-topic-reading">')[1].split("</section>")[0]
        assert ("In this section" if en else "同节阅读") in body
        targets = ["/entries/" + quote(eid, safe="") + suffix for eid in (goods, PEER)]
        assert [path for path in _Head(body).routes if path.startswith("/entries/")] == targets
        assert ("Item · Steel &amp; Ash" if en else "物品 · 同类剑") in body
        assert ("Weapon · Steel &amp; Ash" if en else "武器 · 同类剑") in body
        assert _Head(html).routes.count(targets[1]) == 2  # Also a same-type catalogue neighbour.
        assert ("Steel & Ash" if en else "同类剑") not in _Head(html).meta["description"]

    @pytest.mark.parametrize(("subcategory", "detail_kind", "zh", "en"), [
        ("arrow", "ammo", "弹药", "Ammo"),
        ("bolt", "ammo", "弹药", "Ammo"),
        ("bow", "weapon", "武器", "Weapon"),
        ("unresolved", "unknown", "武器", "Weapon"),
    ])
    def test_weapon_pages_distinguish_ammunition_in_badges_and_metadata(self, subcategory, detail_kind, zh, en):
        detail = _detail().model_dump(mode="json")
        detail["entry"].update(subcategory=subcategory, detail_kind=detail_kind)
        for lang, expected in (("zh", zh), ("en", en)):
            html = _render_entry_html(
                detail_dict=detail, dataset_id="eldenring", base_url="https://site.invalid", lang=lang,
            )
            head = _Head(html)
            assert f'<span class="badge">{expected}</span>' in html
            assert expected in head.meta["og:title"] and expected in head.meta["description"]
            assert head.schema["@graph"][0]["articleSection"] == expected

    def test_folded_peer_uses_the_public_primary_type_instead_of_the_first_facet(self, chapter_page):
        client, state, _, goods = chapter_page
        catalog = state.catalog_service
        catalog.article_types[PEER] = ("boss", "character")
        catalog._sorted_rows = (
            {"id": goods, "name": "同类剑", "type": "item"},
            {"id": PEER, "name": "同类剑", "type": "character"},
        )
        for lang, label, suffix in (("zh", "人物 · 同类剑", ""), ("en", "Character · Steel & Ash", "?lang=en")):
            body = _html(client, lang).split('id="section-topic-reading">')[1].split("</section>")[0]
            links = _Head(f"<main>{body}</main>").main_links
            assert [path for path, _ in links if path.startswith("/entries/")] == [
                "/entries/" + quote(eid, safe="") + suffix for eid in (goods, PEER)
            ]
            assert links[-1][1] == label

    @pytest.mark.parametrize("variants", [
        pytest.param(({"display_allowed": False},), id="unapproved"),
        pytest.param(({}, {"type": "boss"}), id="ambiguous"),
        pytest.param(({"type": "weapon"},), id="not-a-facet"),
        pytest.param(({"build_id": "old"},), id="stale"),
        pytest.param(({"dataset_id": "convergence"},), id="other-dataset"),
        pytest.param(({"name": "PRIVATE-OTHER"},), id="renamed"),
    ])
    def test_unverified_primary_type_hides_the_whole_peer_group(self, chapter_page, variants):
        client, state, _, _ = chapter_page
        catalog = state.catalog_service
        catalog.article_types[PEER] = ("boss", "character")
        row = {"id": PEER, "name": "同类剑", "type": "character"}
        catalog._sorted_rows = tuple({**row, **changes} for changes in variants)
        body = _html(client).split('id="section-topic-reading">')[1].split("</section>")[0]
        assert PART.blurb in body and "同节阅读" not in body
        assert not any(path.startswith("/entries/") for path in _Head(body).routes)

    @pytest.mark.parametrize("problem", ["absent", "unknown", "ambiguous", "unsafe", "untranslated"])
    def test_incomplete_localized_group_keeps_the_passage_without_partial_links(self, chapter_page, problem):
        client, state, _, _ = chapter_page
        catalog = state.catalog_service
        if problem == "absent":
            del catalog.article_types[PEER]
        elif problem == "unknown":
            catalog.article_types[PEER] = ("PRIVATE-TYPE",)
        elif problem == "ambiguous":
            catalog.article_types[PEER] = ("weapon", "item")
        elif problem == "unsafe":
            catalog.article_names_en[PEER] = "file:///PRIVATE-PATH"
        else:
            del catalog.article_names_en[PEER]
        html = _html(client, "en")
        body = html.split('id="section-topic-reading">')[1].split("</section>")[0]
        assert PART.blurb_en in body and "In this section" not in body
        assert not any(path.startswith("/entries/") for path in _Head(body).routes)
        if problem in ("unsafe", "untranslated"):
            assert "同节阅读" in _html(client)

    @pytest.mark.parametrize("problem", ["hidden", "stale", "unlisted"])
    def test_one_inactive_sibling_withdraws_the_entire_topic_but_not_the_catalogue(self, chapter_page, problem):
        client, state, rows, goods = chapter_page
        assert "同节阅读" in _html(client)
        if problem == "hidden":
            state.public_catalogs = (PublicCatalog("eldenring", entry_visible=lambda eid: eid != goods),)
        elif problem == "stale":
            rows[goods]["build_id"] = "stale"
        else:
            del state.catalog_service.member_ids[goods]
        html = _html(client)
        assert "section-topic-reading" not in html and PART.blurb not in html
        assert quote(goods, safe="") not in html and "section-catalog-navigation" in html

    @pytest.mark.parametrize(("key", "zh", "en"), [
        ("author_guide", "作者说明", "Author’s Guide"),
        ("map_lot", "地图拾取", "World Pickup"),
        ("quest_reward", "支线获取线索", "Quest clues"),
        ("dragon_communion_exchange", "龙飨兑换", "Dragon Communion Exchange"),
        ("ash_duplication", "战灰复制", "Ash of War Duplication"),
    ])
    def test_acquisition_labels_preserve_the_catalogue_key(self, page, key, zh, en):
        client, _, _, facets = page
        facets["acquisition_types"][0]["value"] = key
        for lang, label in (("zh", zh), ("en", en)):
            html = _html(client, lang)
            assert label in html
            assert any(route.endswith("acquisition_types=" + key) for route in _Head(html).routes)

    def test_region_alone_keeps_unconfirmed_message_and_no_filters_leave_no_empty_card(self, page):
        client, _, _, facets = page
        del facets["acquisition_types"]
        assert UNCONFIRMED_ACQUISITION_ZH in _html(client)
        assert UNCONFIRMED_ACQUISITION_EN in _html(client, "en")
        facets.clear()
        html = _html(client)
        assert UNCONFIRMED_ACQUISITION_ZH in html
        assert "section-catalog-navigation" not in html and "section-topic-reading" not in html

    def test_only_displayed_method_tags_suppress_the_unconfirmed_message(self, page):
        client, state, _, facets = page
        _public_catalogue(state, verified=True)
        facets["acquisition_types"][0]["value"] = "file:///PRIVATE-PATH"
        facets["weapon_types"][0]["value"] = "86"
        zh, en = _html(client), _html(client, "en")
        assert "弩炮箭" in zh and "Greatbolt" in en
        assert "/ui/#/search?type=weapon&weapon_types=86" in _Head(zh).routes
        assert "/ui/?lang=en#/search?type=weapon&weapon_types=86" in _Head(en).routes
        assert UNCONFIRMED_ACQUISITION_ZH in zh and UNCONFIRMED_ACQUISITION_EN in en
        assert "获取标签" not in zh and "Acquisition tags" not in en

    def test_place_region_is_a_geographic_filter_without_acquisition_claims(self, page):
        client, _, _, facets = page
        facets.clear()
        facets.update(types=[{"value": "location", "count": 1}],
                      place_regions=[{"value": "Roundtable Hold", "label": "圆桌厅堂", "count": 1}])
        html = _html(client)
        assert "地区标签" in html and "圆桌厅堂" in html and "获取路线" not in html
        assert "/ui/#/search?type=location&place_regions=Roundtable+Hold" in _Head(html).routes
        assert UNCONFIRMED_ACQUISITION_ZH in html

    @pytest.mark.parametrize(("facet", "value", "zh", "en"), [
        ("regions", "Charo's Hidden Grave", "卡罗隐藏墓地", "Charo's Hidden Grave"),
        ("regions", "Flame Peak", "火焰之巅", "Flame Peak"),
        ("regions", "弃置恶兆的地底", "弃置恶兆的地底", "Subterranean Shunning-Grounds"),
        ("regions", "Rauh Base", "劳弗下方", "Rauh Base"),
        ("regions", "Belurat", "“塔之镇”贝瑞特", "Belurat, Tower Settlement"),
        ("place_regions", "Weeping", "啜泣半岛", "Weeping Peninsula"),
    ])
    def test_region_links_keep_the_catalog_key_under_both_place_names(self, page, facet, value, zh, en):
        client, _, _, facets = page
        kind = "location" if facet == "place_regions" else "weapon"
        facets.clear()
        facets["types"] = [{"value": kind, "count": 1}]
        facets[facet] = [{"value": value, "count": 1, "label": zh if facet == "place_regions" else None}]
        query = urlencode({"type": kind, facet: value})
        for lang, title in (("zh", zh), ("en", en)):
            html = _html(client, lang)
            suffix = "?lang=en" if lang == "en" else ""
            href = f"/ui/{suffix}#/search?{query}"
            assert f'href="{escape(href)}">{escape(title)}</a>' in html

    def test_method_tags_do_not_replace_an_independently_sourced_record(self, page, monkeypatch):
        client, state, _, _ = page
        refs = [{"source_id": "published"}]
        detail = _detail(acquisition={
            "kind": "acquisition", "availability": "available", "source_refs": refs, "context": {},
            "data": {"records": [{"acquisition_type": "merchant", "location": "Shop", "source_refs": refs}]},
        })
        monkeypatch.setattr(state.knowledge_facade, "get_entry_detail", lambda _: detail)
        html = _html(client, "en")
        assert "Merchant · Shop" in html and "Acquisition tags" in html
        assert "Pickup · Caelid" not in html

    @pytest.mark.parametrize(("lang", "description"), [("en", "公开正文"), ("zh", None)])
    def test_either_public_language_suppresses_fallback_on_both_pages(self, page, monkeypatch, lang, description):
        client, state, _, _ = page
        detail = _detail(source="published", description=description)
        if description:
            detail = detail.model_copy(update={"sections": (detail.sections[0],)})
        monkeypatch.setattr(state.knowledge_facade, "get_entry_detail", lambda _: detail)
        assert "section-overview" not in _html(client, lang)
        for locale in ("zh", "en"):
            html = _html(client, locale)
            assert "section-catalog-navigation" not in html and "section-topic-reading" not in html

    def test_build_mismatch_and_delisting_remove_navigation(self, page, monkeypatch):
        client, state, _, _ = page
        state.search_service.repository.manifest["database_sha256"] = "f" * 64
        html = _html(client)
        assert "section-catalog-navigation" in html and "section-topic-reading" not in html
        monkeypatch.setattr(state.knowledge_facade, "get_entry_detail", lambda _: _detail(build="stale"))
        html = _html(client)
        assert "section-catalog-navigation" not in html and "section-topic-reading" not in html
        del state.catalog_service.member_ids[ARTICLE]
        assert client.get(PATH).status_code == 404

    @pytest.mark.parametrize("lang", ["zh", "en"])
    @pytest.mark.parametrize("released", [False, True])
    def test_other_game_edition_uses_its_own_peers_and_never_borrows_base_topics(self, page, lang, released):
        client, state, _, _ = page
        state.dataset_id = "convergence"
        state.public_catalogs = (PublicCatalog("convergence"),)
        repo = state.catalog_service.repository
        repo.public_only = repo.verified_public_release = released
        html = _render_entry_html(
            app=client.app, detail_dict=_detail().model_dump(mode="json"), catalogs=state.public_catalogs,
            dataset_id="convergence", base_url="https://site.invalid", lang=lang,
        )
        suffix = "?lang=en" if lang == "en" else ""
        home = "/ui/?dataset=convergence" + suffix.replace("?", "&")
        head = _Head(html)
        assert [url for url in head.routes if quote(PEER, safe="") in url] == [
            "/datasets/convergence/entries/er%3Aweapon%3A2" + suffix,
        ]
        _assert_weapon_filters(html, head, home, lang, released=released)
        assert "section-topic-reading" not in html and "#/topic/" not in html and "PRIVATE-" not in html

    def test_withdrawal_in_another_chapter_removes_body_and_metadata_on_next_read(self, page, monkeypatch):
        client, state, rows, _ = page
        parts = tuple(replace(PART, entries=(eid,)) for eid in PART.entries)
        monkeypatch.setattr(topic_collections, "_editorial_order", lambda: (replace(BOOK, chapters=parts), OTHER))
        assert PART.blurb in _html(client)
        rows[PEER]["source_refs"][0]["usage_restrictions"] = "local_only"
        for lang in ("zh", "en"):
            html = _html(client, lang)
            assert "test-set" not in html and PART.blurb not in html and PART.blurb_en not in html
            assert "section-catalog-navigation" in html
        rows[PEER]["source_refs"][0].pop("usage_restrictions")
        assert PART.blurb in _html(client)
        state.public_catalogs = (PublicCatalog("eldenring", entry_visible=lambda eid: eid != PEER),)
        html = _html(client)
        assert PART.blurb not in html and "同类剑" not in html and "er%3Aweapon%3A2" not in html

    def test_only_matching_cards_are_reviewed_and_mid_read_withdrawal_is_honoured(self, page, monkeypatch):
        client, state, rows, _ = page
        repo = state.catalog_service.repository
        lookup, validate = repo.get_entities_many, topic_collections._valid
        reviewed, batches = [], []

        def check(card, catalog):
            reviewed.append(card.slug)
            return validate(card, catalog)

        def withdraw(ids):
            batches.append(set(ids))
            # A withdrawn topic peer suppresses the card while the directory remains active.
            rows[PEER]["withdrawn"] = True
            return lookup(ids)

        monkeypatch.setattr(topic_collections, "_valid", check)
        monkeypatch.setattr(repo, "get_entities_many", withdraw)
        html = _html(client)
        assert reviewed == [BOOK.slug] and batches == [set(PART.entries)]
        assert "section-topic-reading" not in html and "section-catalog-navigation" in html

    @pytest.mark.parametrize("layer", ["search_service", "detail_projection_service"])
    def test_whole_edition_withdrawn_during_topic_read_discards_the_page(self, page, monkeypatch, layer):
        client, state, _, _ = page
        repo = state.catalog_service.repository
        lookup = repo.get_entities_many
        batches = []
        with monkeypatch.context() as patch:
            def withdraw(ids):
                batches.append(set(ids))
                patch.setitem(getattr(state, layer).repository.manifest, "withdrawn", True)
                return lookup(ids)

            patch.setattr(repo, "get_entities_many", withdraw)
            response = client.get(PATH)
            assert batches == [set(PART.entries)]
            assert response.status_code == 503 and "no-store" in response.headers["cache-control"]
            assert all(text not in response.text for text in (
                "section-topic-reading", "section-catalog-navigation", "测试剑", PART.blurb, PART.blurb_en,
            ))
        assert "section-topic-reading" in _html(client)

    def test_unrelated_and_shadowed_cards_never_trigger_a_member_batch(self, page, monkeypatch):
        client, state, _, _ = page
        monkeypatch.setattr(state.catalog_service.repository, "get_entities_many", lambda ids: pytest.fail("unrelated"))
        with monkeypatch.context() as patch:
            patch.setattr(topic_collections, "_editorial_order", lambda: (OTHER,))
            patch.setattr(wiki_topics, "_reading_snapshot", lambda app: pytest.fail("unrelated snapshot"))
            assert "section-topic-reading" not in _html(client)
        monkeypatch.setattr(topic_collections, "_editorial_order", lambda: (OTHER, replace(BOOK, slug=OTHER.slug)))
        assert "section-topic-reading" not in _html(client)

    def test_same_version_replacing_link_permissions_during_read_drops_stale_targets(self, page, monkeypatch):
        client, state, _, _ = page
        repo = state.catalog_service.repository
        lookup = repo.get_entities_many

        def replace_site(ids):
            state.public_catalogs = (PublicCatalog("eldenring", entry_visible=lambda eid: eid != PEER),)
            return lookup(ids)

        monkeypatch.setattr(repo, "get_entities_many", replace_site)
        html = _html(client)
        assert "section-topic-reading" not in html and "er%3Aweapon%3A2" not in html


@pytest.mark.private_current
def test_vanilla_html_matches_public_detail_and_reading_collection(current_vanilla):
    client = current_vanilla
    directory = client.get("/v1/reading/collections", headers=PROXY).json()
    card = directory["items"][0]
    chapter = card["chapters"][0]
    article = chapter["entries"][0]
    detail = client.get(f"/v1/entries/{article}/detail", headers=PROXY).json()
    assert detail["build_id"] == directory["build_id"]
    navigation = detail["catalog_navigation"]
    assert navigation["peers"]
    for lang in ("zh", "en"):
        suffix = "?lang=en" if lang == "en" else ""
        response = client.get("/entries/" + quote(article, safe="") + suffix, headers=PROXY)
        assert response.status_code == 200
        html = response.text
        head = _Head(html)
        assert escape(chapter["blurb_en" if lang == "en" else "blurb"]) in html
        home = "/ui/" + suffix
        assert home + "#/topic/collections?" + urlencode({"set": card["slug"], "pick": article}) in head.routes
        kind = navigation["filters"][0]["value"]
        for tag in navigation["filters"][1:]:
            assert home + "#/search?" + urlencode({"type": kind, tag["facet"]: tag["value"]}) in head.routes
        for peer in navigation["peers"]:
            assert "/entries/" + quote(peer["id"], safe="") + suffix in head.routes
        private = ("local_game_", "local_regulation", "source_refs", "file:", detail["build_id"])
        assert not any(token in html for token in private)


_TOPIC_TYPES = {
    "weapon": ("武器", "Weapon"), "ammo": ("弹药", "Ammo"), "shield": ("盾牌", "Shield"),
    "armor": ("防具", "Armor"), "talisman": ("护符", "Talisman"), "skill": ("战技", "Skill"),
    "sorcery": ("魔法", "Sorcery"), "incantation": ("祷告", "Incantation"), "spell": ("法术", "Spell"),
    "ash_of_war": ("战灰", "Ash of War"), "spirit_ash": ("骨灰", "Spirit Ash"),
    "consumable": ("消耗品", "Consumable"), "material": ("制作材料", "Material"), "item": ("物品", "Item"),
    "character": ("人物", "Character"), "boss": ("首领", "Boss"), "creature": ("生物／敌人", "Creature"),
    "npc": ("NPC", "NPC"), "other_npc": ("其他 NPC", "Other NPC"), "location": ("地点", "Location"),
    "class": ("初始职业", "Starting Class"), "mechanic": ("机制", "Mechanic"),
}


@pytest.mark.private_current
def test_all_topic_links_match_public_titles_and_types_in_chapter_order(current_vanilla, monkeypatch):
    client = current_vanilla
    directory = client.get("/v1/reading/collections", headers=PROXY).json()
    siblings: dict[str, list[str]] = {}
    for card in directory["items"]:
        for chapter in card["chapters"]:
            group = chapter["entries"]
            for article in group:
                siblings.setdefault(article, []).extend(eid for eid in group if eid != article)
    assert siblings
    ids = list(siblings)
    titles = {}
    ammo = set()
    for i in range(0, len(ids), 100):
        batch = client.post("/v1/entries/summary", headers=PROXY, json={"entity_ids": ids[i:i + 100]}).json()
        assert batch["dataset_id"] == directory["dataset_id"] == "eldenring"
        assert batch["build_id"] == directory["build_id"] and not batch["missing_ids"]
        for item in batch["items"]:
            # The public summary keeps the source type. The catalogue splits arrows and bolts out of weapons.
            kind = item["entity_type"]
            if kind == "weapon" and item["subcategory"] in {"arrow", "bolt"}:
                kind = "ammo"
                ammo.add(item["entity_id"])
            zh, en = _TOPIC_TYPES[kind]
            titles[item["entity_id"]] = {"zh": f'{zh} · {item["name_zh"]}', "en": f'{en} · {item["name_en"]}'}
    assert titles.keys() == siblings.keys()
    assert ammo
    # Share only the latest pinned detail and identity batch between languages.
    # Each HTTP request still checks publication permissions and renders its own links.
    facade = client.app.state.knowledge_facade
    repo = client.app.state.catalog_service.repository
    monkeypatch.setattr(facade, "get_entry_detail", lru_cache(maxsize=1)(facade.get_entry_detail))
    batch_for = lru_cache(maxsize=1)(repo.get_entities_many)
    monkeypatch.setattr(repo, "get_entities_many", lambda entity_ids: batch_for(tuple(entity_ids)))
    for article, targets in siblings.items():
        for lang, suffix in (("zh", ""), ("en", "?lang=en")):
            response = client.get("/entries/" + quote(article, safe="") + suffix, headers=PROXY)
            assert response.status_code == 200
            if article in ammo:
                assert _Head(response.text).schema["@graph"][0]["articleSection"] == _TOPIC_TYPES["ammo"][lang == "en"]
            body = response.text.split('id="section-topic-reading">')[1].split("</section>")[0]
            links = _Head(f"<main>{body}</main>").main_links
            expected = [("/entries/" + quote(eid, safe="") + suffix, titles[eid][lang]) for eid in targets]
            assert [(path, label) for path, label in links if path.startswith("/entries/")] == expected
            for path, label in expected:
                assert f'<a href="{path}">{escape(label)}</a>' in body

"""Public versions, localized directories and canonical URLs must describe the mounted data."""
from __future__ import annotations

from html.parser import HTMLParser
import json
from types import SimpleNamespace
from urllib.parse import quote

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from elden_rag.domain.dataset import Publication
from elden_rag.interfaces.seo_pages import install_seo_routes
from elden_rag.interfaces.seo_urls import mounted_catalogs


_MOD = "the-hollow-throne"
_RELEASE = "tht-1.17.1-2026.09.28/regulation-11711000"
_ID = "demo:weapon:3+2"
_EN = "Iron & Ash"
_ZH = "灰与铁"


class _Head(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.meta = {}
        self.links = {}
        self.routes = []
        self.main_links = []
        self._main = []
        self._in_main = False
        self._anchor = None
        self.schema = {}
        self.ld = False
        self.feed(body)
        self.main_text = " ".join(" ".join(self._main).split())

    def handle_starttag(self, tag, attrs):
        current = dict(attrs)
        if tag == "link":
            self.links[current.get("hreflang", current["rel"])] = current["href"]
        if tag == "meta":
            self.meta[current.get("name", current.get("property"))] = current.get("content")
        if tag == "main":
            self._in_main = True
        if tag == "a":
            self.routes.append(current["href"])
            if self._in_main:
                self._anchor = []
        if tag == "script" and current.get("type") == "application/ld+json":
            self.ld = True

    def handle_endtag(self, tag):
        if tag == "main":
            self._in_main = False
        if tag == "a" and self._anchor is not None:
            self.main_links.append((self.routes[-1], "".join(self._anchor).strip()))
            self._anchor = None
        if tag == "script":
            self.ld = False

    def handle_data(self, data):
        if self._in_main:
            self._main.append(data)
        if self._anchor is not None:
            self._anchor.append(data)
        if self.ld:
            self.schema = json.loads(data)


def _version(key, release):
    base = {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"}
    return Publication(
        identity={**base, "dataset": key, "release": release},
        baseline=base if key == _MOD else None, languages=("zh-CN", "en"),
        scope="overlay" if key == _MOD else "excerpt", label_en="Demo",
        rag_sha256="a" * 64, detail_sha256="b" * 64,
    )


def _application(key):
    app = FastAPI()

    def browse(query):
        if query.types == ["missing"]:
            return {"total": 0, "items": []}
        total = 101 if query.types == ["weapon"] and query.mod_diff == "changed" else 102
        return {"items": [{"name": _ZH, "id": _ID, "type": "weapon"}], "total": total}

    def detail(request):
        return SimpleNamespace(model_dump=lambda **kwargs: {
            "entry": {"entity_id": request.entity_id, "name_zh": _ZH, "name_en": _EN,
                      "entity_type": "weapon", "description": "test </script><em>demo</em>"},
        })

    app.state.catalog_service = SimpleNamespace(browse=browse, article_names_en={_ID: _EN})
    app.state.knowledge_facade = SimpleNamespace(get_entry_detail=detail)
    install_seo_routes(app, dataset_id=key)
    return app


def _multisite():
    root, mod = _application("eldenring"), _application(_MOD)
    root.state.dataset_apps = {_MOD: mod, "not-ready": FastAPI()}
    root.state.dataset_publications = {
        "eldenring": _version("eldenring", "1.17.1"),
        _MOD: _version(_MOD, _RELEASE),
    }
    root.mount(f"/datasets/{_MOD}", mod)
    root.state.public_catalogs = mod.state.public_catalogs = mounted_catalogs(root)
    return root


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_entry_and_catalog_share_mounted_edition_and_canonical_language(lang, monkeypatch):
    base = "https://example.test"
    monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", base + "/")
    client = TestClient(_multisite())
    directory = f"/datasets/{_MOD}/entries/"
    suffix = "?lang=en" if lang == "en" else ""
    path = directory + quote(_ID, safe="")
    response = client.get(directory + suffix)
    assert response.status_code == 200
    head = _Head(response.text)
    assert _RELEASE in response.text and "1.17.1" in response.text
    assert ("Standard mode" if lang == "en" else "标准模式") in response.text
    assert head.schema["@type"] == "CollectionPage" and head.schema["version"] == _RELEASE
    assert head.schema["url"] == head.links["canonical"] == base + directory + suffix
    assert head.meta["og:type"] == "website"
    assert head.schema["mainEntity"]["itemListElement"][0] == {
        "@type": "ListItem", "position": 1, "name": _EN if lang == "en" else _ZH,
        "url": base + path + suffix,
    }
    assert path + suffix in head.routes and "/entries/" + suffix in head.routes
    assert directory + suffix in _Head(client.get("/entries/" + suffix).text).routes
    entry = client.get(path + suffix)
    assert entry.status_code == 200
    page = _Head(entry.text)
    article = page.schema["@graph"][0]
    assert article["isPartOf"]["@id"] == head.schema["@id"]
    assert article["version"] == _RELEASE and _RELEASE in entry.text
    assert article["mainEntityOfPage"] == page.links["canonical"] == base + path + suffix
    assert page.links["en"] == base + path + "?lang=en" and page.links["zh-CN"] == base + path
    assert page.meta["og:type"] == "article"
    assert page.meta["og:url"] == article["url"]
    for text in (entry.text, response.text):
        assert "/datasets/convergence" not in text and "/datasets/not-ready" not in text
        assert "</script><em>" not in text and "a" * 64 not in text


@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("versioned, filters, total, progress", [
    (True, {}, 102, "1 / 2"),
    (True, {"type": "weapon", "mod_diff": "changed", "page": 2}, 101, "2 / 2"),
    (True, {"type": "missing"}, 0, "1 / 1"),
    (False, {}, 102, "1 / 2"),
])
def test_directory_counts_stay_in_discovery_metadata(lang, versioned, filters, total, progress, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    app = _multisite() if versioned else _application("eldenring")
    path = f"/datasets/{_MOD}/entries/" if versioned else "/entries/"
    response = TestClient(app).get(path, params={**filters, "lang": lang})
    assert response.status_code == 200
    page = _Head(response.text)
    en = lang == "en"
    suffix = "?lang=en" if en else ""
    count = f"{total} entries" if en else f"共 {total} 条"

    assert count not in page.main_text
    assert (path + suffix, "All" if en else "全部") in page.main_links
    assert (f"Page {progress}" if en else f"第 {progress} 页") in page.main_text
    if versioned:
        assert _RELEASE in page.main_text
        assert ("Base game 1.17.1" if en else "原版基线 1.17.1") in page.main_text
    else:
        assert "version" not in page.schema
        assert ("Indexed release" if en else "收录版本") not in page.main_text
        assert '<p class="muted"></p>' not in response.text
    if total:
        assert (path + quote(_ID, safe="") + suffix, _EN if en else _ZH) in page.main_links
        if filters.get("page") == 2:
            rel, label = "prev", "Previous" if en else "上一页"
        else:
            rel, label = "next", "Next" if en else "下一页"
        assert (page.links[rel].removeprefix("http://testserver"), label) in page.main_links
    else:
        assert _EN not in page.main_text and _ZH not in page.main_text
        assert page.schema["mainEntity"]["itemListElement"] == []

    assert page.meta["robots"] == ("index, follow" if total else "noindex, follow")
    assert page.schema["mainEntity"]["numberOfItems"] == total
    assert count in page.meta["description"]
    assert page.meta["description"] == page.meta["og:description"] == page.meta["twitter:description"]
    assert page.meta["description"] == page.schema["description"]


def test_pagination_and_empty_filters_have_distinct_indexing_rules(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    client = TestClient(_multisite())
    path = f"/datasets/{_MOD}/entries/"
    suffix = "?type=weapon&mod_diff=changed&page=2"
    page = _Head(client.get(path + suffix + "&lang=en").text)
    assert page.links["zh-CN"] == "http://testserver" + path + suffix
    assert page.links["en"] == page.links["canonical"] == page.links["zh-CN"] + "&lang=en"
    assert page.schema["mainEntity"]["itemListElement"][0]["position"] == 101
    assert page.schema["isPartOf"]["url"] == "http://testserver" + path + "?lang=en"
    assert page.links["prev"].endswith("?type=weapon&mod_diff=changed&lang=en")
    assert "next" not in page.links
    assert client.get(path + "?page=3").status_code == 404
    assert _Head(client.get(path + "?type=missing").text).meta["robots"] == "noindex, follow"


@pytest.mark.parametrize("release", ["d:/private", "file:///unused", "a" * 64, "p5-" + "f" * 16, "..", "test\npath"])
def test_local_values_do_not_become_public_versions(release):
    app = _multisite()
    if "\n" in release:
        # A rejected registration cannot become discovery metadata.
        with pytest.raises(ValueError):
            _version(_MOD, release)
        return
    app.state.dataset_publications[_MOD] = _version(_MOD, release)
    assert mounted_catalogs(app)[1].release is None


def test_unversioned_dataset_does_not_guess_the_base_version(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    app = _application("eldenring")
    assert mounted_catalogs(app)[0].release is None
    response = TestClient(app).get("/entries/", headers={"host": "test.local", "x-forwarded-proto": "https"})
    result = _Head(response.text)
    assert result.links["canonical"] == "https://test.local/entries/"
    assert "version" not in result.schema and "收录版本" not in response.text
    assert "convergence" not in response.text and _MOD not in response.text


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_guide_localizes_navigation_and_cites_only_public_overview_sources(lang):
    key = "tidal-guide"
    root, child = _application("eldenring"), _application(key)
    root.state.dataset_apps = {key: child}
    child.state.guide_label = "潮汐 · 玩法指南"
    pub = _version(key, "guide-2026.1").model_copy(update={"label_en": "Tidal × Dusk · Gameplay Guide"})
    root.state.dataset_publications = {key: pub}
    root.mount("/datasets/" + key, child)
    root.state.public_catalogs = child.state.public_catalogs = mounted_catalogs(root)
    safe = "https://docs.example.org/guide?tab=notes"
    blocked = ["https://docs.example.org/?token=hidden", "file:///private", "https://user@docs.example.org/"]

    def detail(request):
        entry = dict(entity_id=request.entity_id, entity_type="mechanic", subcategory="mod_guide",
                     name_zh=_ZH, name_en=_EN, description="敲钟改变潮位。")
        refs = [{"source_id": f"review-{i}", "url": link, "revision": "v2.1"}
                for i, link in enumerate([safe, *blocked, safe])]
        sections = [
            {"kind": "overview", "availability": "available", "source_refs": refs,
             "data": {"description": entry["description"]}},
            {"kind": "evidence", "availability": "available", "source_refs": refs[:1], "data": {"items": [
                {"language": "en", "text": "Unbound article.", "source_refs": refs[:1]},
                {"language": "en", "text": "Foreign article.", "owner_entity_id": "other", "source_refs": refs[:1]},
                {"language": "en", "text": "Ring to change the tide.", "owner_entity_id": request.entity_id,
                 "source_refs": refs[:1]},
            ]}},
        ]
        return SimpleNamespace(model_dump=lambda **kwargs: {"entry": entry, "sections": sections})

    child.state.knowledge_facade = SimpleNamespace(get_entry_detail=detail)
    name = "Tidal × Dusk · Gameplay Guide" if lang == "en" else "潮汐 · 玩法指南"
    client = TestClient(root)
    path = f"/datasets/{key}/entries/"
    directory = client.get(path + "?mod_diff=changed&lang=" + lang)
    assert directory.status_code == 200 and "mod_diff=" not in directory.text
    assert name in directory.text and name in client.get("/entries/?lang=" + lang).text
    page = client.get(path + quote(_ID, safe="") + "?lang=" + lang)
    assert page.status_code == 200
    head = _Head(page.text)
    assert name in page.text and head.routes.count(safe) == 1
    assert ("Ring to change the tide." if lang == "en" else "敲钟改变潮位。") in page.text
    assert "Unbound article." not in page.text and "Foreign article." not in page.text
    assert not any(link in page.text for link in blocked)
    assert head.schema["@graph"][0]["citation"] == [
        {"@type": "CreativeWork", "url": safe, "name": "docs.example.org", "version": "v2.1"},
    ]
    assert name in client.get("/llms.txt").text


@pytest.mark.parametrize("value", ["local/guide", "x..y", "a"*16, "Test <em>", "Game × [link]"])
def test_catalog_falls_back_to_id_for_private_or_markup_guide_labels(value):
    key = "tidal-guide"
    root, child = _application("eldenring"), _application(key)
    root.state.dataset_apps = {key: child}
    child.state.guide_label = value
    pub = _version(key, "guide-2026.1").model_copy(update={"label_en": value})
    root.state.dataset_publications = {key: pub}
    guide = next(item for item in mounted_catalogs(root) if item.dataset_id == key)
    assert guide.label("zh") == guide.label("en") == key

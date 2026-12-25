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
        self.schema = {}
        self.ld = False
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        current = dict(attrs)
        if tag == "link":
            self.links[current.get("hreflang", current["rel"])] = current["href"]
        if tag == "meta":
            self.meta[current.get("name", current.get("property"))] = current.get("content")
        if tag == "a":
            self.routes.append(current["href"])
        if tag == "script" and current.get("type") == "application/ld+json":
            self.ld = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.ld = False

    def handle_data(self, data):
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
        return {"items": [{"name": _ZH, "id": _ID, "type": "weapon"}], "total": 101}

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

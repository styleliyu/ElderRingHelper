"""Discovery requests over synthetic, in-memory app registrations only."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock
import xml.etree.ElementTree as ET

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from elden_rag.interfaces import seo_discovery as discovery


_SM = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
_LINK = "{http://www.w3.org/1999/xhtml}link"
_BASE = "https://guide.example"
_A = "er:weapon:fixture"
_B = "er:spell:星/月 & <火>"


class _CanonicalKeys:
    def __init__(self, entries):
        self.keys = tuple(entries)
        self.reads = 0

    def __iter__(self):
        self.reads += 1
        return iter(self.keys)

    def __getitem__(self, key):
        raise AssertionError("sitemaps must not access private members")


def _mount(app, dataset, entries=(_A, _B), *, catalog=True, detail=True):
    child = app if dataset == "eldenring" else FastAPI()
    child.state.dataset_id = dataset
    child.state.catalog_service = SimpleNamespace(
        member_ids=_CanonicalKeys(entries), build_id="private-build",
        browse=Mock(side_effect=AssertionError("no paged browse")),
    ) if catalog else None
    child.state.knowledge_facade = SimpleNamespace(
        get_entry_detail=Mock(side_effect=AssertionError("no detail reads")),
    ) if detail else None
    if child is not app:
        app.state.dataset_apps[dataset] = child
    return child


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    app = FastAPI()
    app.state.dataset_apps = {}
    app.state.dataset_publications = {}
    app.state.dataset_mount_errors = {"unavailable-optional": "private-path"}
    app.state.ui_available = True
    app.state.mcp_http_enabled = False
    app.state.search_service = object()
    _mount(app, "eldenring")
    discovery.install_discovery_routes(app)
    return TestClient(app, base_url=_BASE)


def _xml(response, expected):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/xml")
    root = ET.fromstring(response.content)
    assert root.tag == _SM + expected
    assert root.find(".//" + _SM + "lastmod") is None
    return root


def _index(response):
    return [item.findtext(_SM + "loc") for item in _xml(response, "sitemapindex")]


def _pages(response):
    root = _xml(response, "urlset")
    urls = {}
    for page in root:
        assert page.tag == _SM + "url"
        loc = page.findtext(_SM + "loc")
        assert loc and loc not in urls and "#" not in loc
        links = page.findall(_LINK)
        if loc.endswith("/ui/"):
            assert not links
            urls[loc] = {}
            continue
        assert len(links) == 2
        assert all(link.get("rel") == "alternate" for link in links)
        versions = {link.get("hreflang"): link.get("href") for link in links}
        assert set(versions) == {"zh-CN", "en"}
        assert loc in versions.values()
        assert versions["en"] == versions["zh-CN"] + ("&" if "?" in versions["zh-CN"] else "?") + "lang=en"
        urls[loc] = versions
    for versions in urls.values():
        assert all(urls[loc] == versions for loc in versions.values())
    return set(urls)


def test_single_root_keeps_clean_paths_and_reciprocal_language_links(client):
    response = client.get("/sitemap.xml")
    urls = _pages(response)
    assert len(urls) == 7
    assert [url for url in urls if "/ui/" in url] == [_BASE + "/ui/"]
    assert {
        _BASE + "/ui/", _BASE + "/entries/", _BASE + "/entries/er%3Aweapon%3Afixture",
        _BASE + "/entries/er%3Aspell%3A%E6%98%9F%2F%E6%9C%88%20%26%20%3C%E7%81%AB%3E",
    } <= urls
    assert client.get("/sitemap-eldenring.xml").content == response.content
    assert "private-build" not in response.text


def test_registry_drives_index_without_describing_unmounted_or_no_catalog_datasets(client):
    root = client.app
    for key in ("the-hollow-throne", "convergence", "reforged"):
        _mount(root, key)
    _mount(root, "not-ready", catalog=False)
    actual = _index(client.get("/sitemap.xml"))
    assert set(actual) == {
        _BASE + f"/sitemap-{key}.xml" for key in ("eldenring", "convergence", "the-hollow-throne", "reforged")
    }
    urls = _pages(client.get("/sitemap-the-hollow-throne.xml"))
    prefix = _BASE + "/datasets/the-hollow-throne/entries/"
    assert prefix in urls and prefix + "er%3Aweapon%3Afixture?lang=en" in urls
    assert all("/ui/" not in loc for loc in urls)
    assert sum("/ui/" in url for loc in actual for url in _pages(client.get(loc))) == 1
    assert client.get("/sitemap-not-ready.xml").status_code == 503
    assert client.get("/sitemap-unavailable-optional.xml").status_code == 404
    root.state.dataset_apps.clear()
    assert _BASE + "/entries/" in _pages(client.get("/sitemap.xml"))


def test_no_catalog_never_advertises_an_unavailable_directory(client):
    client.app.state.catalog_service = None
    assert client.get("/sitemap.xml").status_code == 503
    assert "/entries/" not in client.get("/llms.txt").text
    _mount(client.app, "convergence")
    assert _index(client.get("/sitemap.xml")) == [_BASE + "/sitemap-convergence.xml"]


def test_only_published_pages_are_listed_without_ui_or_detail_service(client):
    client.app.state.ui_available = False
    client.app.state.knowledge_facade = None
    assert _pages(client.get("/sitemap.xml")) == {_BASE + "/entries/", _BASE + "/entries/?lang=en"}
    assert "/ui/" not in client.get("/llms.txt").text


@pytest.mark.parametrize("limit", ["url_count", "bytes"])
def test_paired_shards_are_bounded_and_the_root_never_refers_to_a_nested_index(client, monkeypatch, limit):
    client.app.state.ui_available = False
    _mount(client.app, "eldenring", tuple(f"er:weapon:fixture-{i}" for i in range(7)))
    if limit == "url_count":
        monkeypatch.setattr(discovery, "_MAX_URLS", 5)
    else:
        monkeypatch.setattr(discovery, "_MAX_BYTES", 1050)
    root = client.get("/sitemap.xml")
    shards = _index(root)
    assert len(shards) > 1 and len(root.content) <= discovery._MAX_BYTES
    assert _index(client.get("/sitemap-eldenring.xml")) == shards
    all_urls = set()
    for number, loc in enumerate(shards, 1):
        assert loc == f"{_BASE}/sitemap-eldenring.{number}.xml"
        page = client.get(loc)
        assert len(page.content) <= discovery._MAX_BYTES
        urls = _pages(page)
        assert 0 < len(urls) <= discovery._MAX_URLS
        assert all_urls.isdisjoint(urls)
        all_urls.update(urls)
    assert len(all_urls) == 16
    assert client.get(f"/sitemap-eldenring.{len(shards) + 1}.xml").status_code == 404


def test_numeric_dataset_suffix_cannot_be_misread_as_a_part_number(client, monkeypatch):
    monkeypatch.setattr(discovery, "_MAX_URLS", 4)
    _mount(client.app, "test-mod-2", ())
    index = _index(client.get("/sitemap.xml"))
    assert _BASE + "/sitemap-test-mod-2.xml" in index
    assert _BASE + "/sitemap-eldenring.1.xml" in index
    for loc in index:
        _pages(client.get(loc))
    for name in ("test-mod-2.1", "test-mod.2", "eldenring.0", "eldenring.001", "eldenring.-1", "eldenring.1.1"):
        assert client.get(f"/sitemap-{name}.xml").status_code == 404


def test_small_shards_include_ui_once_and_keep_the_xml_byte_limit(client, monkeypatch):
    _mount(client.app, "eldenring", (_A,))
    monkeypatch.setattr(discovery, "_MAX_BYTES", 880)
    monkeypatch.setattr(discovery, "_MAX_URLS", 3)
    shards = _index(client.get("/sitemap.xml"))
    pages = [client.get(loc) for loc in shards]
    assert all(len(page.content) <= 880 for page in pages)
    assert _pages(pages[0]) == {_BASE + "/ui/"}
    assert all(len(_pages(page)) == 2 and "/ui/" not in page.text for page in pages[1:])


def test_cache_is_per_app_reused_across_encodings_and_invalidated_on_replacement(client, monkeypatch):
    encode = Mock(wraps=discovery._gzip_shard)
    monkeypatch.setattr(discovery, "_gzip_shard", encode)
    ids = client.app.state.catalog_service.member_ids
    encoded = client.get("/sitemap.xml", headers={"accept-encoding": "gzip"})
    assert encoded.headers["content-encoding"] == "gzip"
    for header in ("identity", "gzip;q=0", "br"):
        raw = client.get("/sitemap.xml", headers={"accept-encoding": header})
        assert "content-encoding" not in raw.headers and raw.content == encoded.content
        assert "Accept-Encoding" in raw.headers["vary"]
    assert ids.reads == encode.call_count == 1
    other = client.get("/sitemap.xml", headers={"host": "other.example"})
    assert "other.example" in other.text and _BASE not in other.text
    assert ids.reads == 1
    assert client.get("/sitemap.xml").content == encoded.content
    assert encode.call_count == 3
    _mount(client.app, "eldenring", ("new:canonical",))
    fresh = _pages(client.get("/sitemap.xml"))
    assert _BASE + "/entries/new%3Acanonical" in fresh
    assert not any("fixture" in loc for loc in fresh)


def test_index_cache_is_lazy_and_compressed_objects_respect_byte_budget(client, monkeypatch):
    encode = Mock(wraps=discovery._gzip_shard)
    monkeypatch.setattr(discovery, "_gzip_shard", encode)
    monkeypatch.setattr(discovery, "_MAX_CACHED_BYTES", 10)
    _mount(client.app, "convergence")
    for _ in range(2):
        _index(client.get("/sitemap.xml"))
    assert client.app.state.catalog_service.member_ids.reads == 1
    assert encode.call_count == 0
    for _ in range(2):
        _pages(client.get("/sitemap-eldenring.xml"))
    assert encode.call_count == 2


def test_release_metadata_stays_public_and_mcp_access_is_conditional(client):
    _mount(client.app, "the-hollow-throne")
    _mount(client.app, "reforged")
    client.app.state.dataset_publications = {
        "the-hollow-throne": SimpleNamespace(
            identity=SimpleNamespace(dataset="the-hollow-throne", release="tht-1.17.1-2026.09.28/regulation-11711000"),
            scope="overlay", baseline=SimpleNamespace(release="base-1.17.1"),
            rag_sha256="private-release", path="private-path",
        ),
        "reforged": SimpleNamespace(
            identity=SimpleNamespace(dataset="reforged", release="D:/private-path/build-99"),
            scope="excerpt", baseline=None,
        ),
    }
    response = client.get("/llms.txt")
    text = response.text
    assert response.headers["content-type"].startswith("text/plain")
    assert text.startswith("# ") and "\n> " in text and "\n## " in text
    assert "游戏原版" in text and "The Hollow Throne" in text and "ELDEN RING Reforged" in text
    assert "tht-1.17.1-2026.09.28/regulation-11711000" in text and "base-1.17.1" in text
    assert "overlay" in text and "excerpt" in text and "Standard mode" in text
    assert _BASE + "/datasets/reforged/entries/?lang=en" in text
    assert "The Convergence" not in text and "unavailable-optional" not in text
    assert "private-" not in text and "/mcp" not in text and _A not in text
    assert "/v1/datasets" in text and "只读" in text and "Cite" in text
    client.app.state.mcp_http_enabled = True
    assert _BASE + "/mcp" in client.get("/llms.txt").text


def test_canonical_base_and_robots_policy_follow_the_effective_origin(client, monkeypatch):
    _mount(client.app, "convergence")
    headers = {"host": "wrong.example", "x-forwarded-host": "untrusted.example", "x-forwarded-proto": "http"}
    monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://public.example/guide/")
    for route in ("/robots.txt", "/llms.txt", "/sitemap.xml", "/sitemap-convergence.xml"):
        response = client.get(route, headers=headers)
        assert "https://public.example/guide/" in response.text
        assert "wrong.example" not in response.text and "untrusted.example" not in response.text
    rules = client.get("/robots.txt").text.splitlines()
    assert rules[:2] == ["User-agent: *", "Allow: /"]
    assert "Sitemap: https://public.example/guide/sitemap.xml" in rules
    for prefix in ("/guide", "/guide/datasets/convergence"):
        for private in ("answer", "settings", "feedback"):
            assert f"Disallow: {prefix}/v1/{private}" in rules
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL")
    assert "Sitemap: http://wrong.example/sitemap.xml" in client.get("/robots.txt", headers=headers).text
    headers["x-forwarded-proto"] = "unknown"
    assert "Sitemap: https://wrong.example/sitemap.xml" in client.get("/robots.txt", headers=headers).text
    assert "Disallow: /v1/settings" in client.get("/robots.txt").text
    assert "Disallow: /datasets/convergence/v1/entry-feedback" in client.get("/robots.txt").text


def test_protocol_limits_do_not_emit_invalid_xml_or_expose_identifier(client):
    _mount(client.app, "eldenring", ("private-id-" + "x" * 2048,))
    response = client.get("/sitemap.xml")
    assert response.status_code == 503
    assert "private-id-" not in response.text


def test_real_page_routes_resolve_every_published_canonical_and_alternate(monkeypatch):
    from elden_rag.interfaces.seo_pages import install_seo_routes

    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    root = FastAPI()
    root.state.dataset_apps = {}
    root.state.ui_available = False
    for key in ("eldenring", "reforged"):
        site = _mount(root, key, (_A,))
        site.state.catalog_service.article_names_en = {_A: "Synthetic blade"}
        site.state.catalog_service.browse = Mock(return_value={
            "items": [{"id": _A, "type": "weapon", "name": "样本直剑"}], "total": 1,
        })
        site.state.knowledge_facade.get_entry_detail = Mock(return_value=SimpleNamespace(
            model_dump=Mock(return_value={
                "entry": {"entity_id": _A, "entity_type": "weapon", "name_zh": "样本直剑", "name_en": "Synthetic blade"},
                "sections": [],
            }),
        ))
        install_seo_routes(site, dataset_id=key)
        if site is not root:
            root.mount(f"/datasets/{key}", site)
    for site in (root, *root.state.dataset_apps.values()):
        site.state.public_catalogs = discovery.mounted_catalogs(root)
    client = TestClient(root, base_url=_BASE)
    for loc in _index(client.get("/sitemap.xml")):
        urls = _pages(client.get(loc))
        assert len(urls) == 4
        for url in urls:
            page = client.get(url)
            assert page.status_code == 200 and not page.history
            assert f'rel="canonical" href="{url}"' in page.text
            assert 'hreflang="zh-CN"' in page.text and 'hreflang="en"' in page.text
    assert client.get("/datasets/reforged/sitemap.xml").status_code == 404

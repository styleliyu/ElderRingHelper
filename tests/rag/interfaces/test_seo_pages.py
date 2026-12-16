from __future__ import annotations

from pathlib import Path
from urllib.parse import quote
import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient

from elden_rag.application import SearchService
from elden_rag.application.catalog import CatalogQuery
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
ARTIFACTS = ROOT / "artifacts" / "rag"


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    service = SearchService(repository)
    dist = tmp_path / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text(
        '<!doctype html><html lang="zh-CN"><body>shell</body></html>',
        encoding="utf-8",
    )
    app = create_app(service, mcp_enabled=False, ui_enabled=True, ui_dist=dist)
    try:
        yield TestClient(app)
    finally:
        repository.close()
        if app.state.catalog_service is not None:
            app.state.catalog_service.close()


def test_seo_catalog_and_entry_pages_render_without_js(client: TestClient) -> None:
    catalog_resp = client.get("/entries/", headers={"host": "rag.still-fantasy.com", "x-forwarded-proto": "https"})
    assert catalog_resp.status_code == 200
    assert "text/html" in catalog_resp.headers["content-type"]
    assert 'content="index, follow"' in catalog_resp.text
    assert 'href="https://rag.still-fantasy.com/entries/"' in catalog_resp.text
    assert "/entries/" in catalog_resp.text

    # Pick first catalog entity and verify its clean-URL SSR page
    catalog = client.app.state.catalog_service
    first_item = catalog.browse(CatalogQuery(limit=1))["items"][0]
    entity_id = first_item["id"]
    encoded_id = quote(entity_id, safe="")

    entry_resp = client.get(
        f"/entries/{encoded_id}",
        headers={"host": "rag.still-fantasy.com", "x-forwarded-proto": "https"},
    )
    assert entry_resp.status_code == 200
    assert 'content="index, follow"' in entry_resp.text
    assert f'href="https://rag.still-fantasy.com/entries/{encoded_id}"' in entry_resp.text
    assert 'type="application/ld+json"' in entry_resp.text
    assert first_item["name"] in entry_resp.text
    assert f'/ui/#/entry/{encoded_id}' in entry_resp.text


def test_seo_entry_page_returns_404_noindex_for_missing_entity(client: TestClient) -> None:
    resp = client.get("/entries/er%3Aweapon%3Adoes-not-exist-999999")
    assert resp.status_code == 404
    assert 'content="noindex, follow"' in resp.text


def test_dynamic_sitemap_lists_clean_entry_urls(client: TestClient) -> None:
    resp = client.get("/sitemap.xml", headers={"host": "rag.still-fantasy.com", "x-forwarded-proto": "https"})
    assert resp.status_code == 200
    assert "application/xml" in resp.headers["content-type"]

    root = ET.fromstring(resp.text)
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [el.text for el in root.findall("sm:url/sm:loc", ns) if el.text]
    assert "https://rag.still-fantasy.com/ui/" in locs
    assert "https://rag.still-fantasy.com/entries/" in locs
    assert any(loc.startswith("https://rag.still-fantasy.com/entries/er%3A") for loc in locs)
    assert len(locs) > 100


def test_seo_pages_support_english_locale_and_hreflang(client: TestClient) -> None:
    catalog_resp = client.get(
        "/entries/?lang=en",
        headers={"host": "rag.still-fantasy.com", "x-forwarded-proto": "https"},
    )
    assert catalog_resp.status_code == 200
    assert '<html lang="en">' in catalog_resp.text
    assert 'hreflang="zh-CN"' in catalog_resp.text
    assert 'hreflang="en"' in catalog_resp.text
    assert "Entry Directory" in catalog_resp.text

    catalog = client.app.state.catalog_service
    first_item = catalog.browse(CatalogQuery(limit=1))["items"][0]
    encoded_id = quote(first_item["id"], safe="")
    entry_resp = client.get(
        f"/entries/{encoded_id}?lang=en",
        headers={"host": "rag.still-fantasy.com", "x-forwarded-proto": "https"},
    )
    assert entry_resp.status_code == 200
    assert '<html lang="en">' in entry_resp.text
    assert f'/ui/?lang=en#/entry/{encoded_id}' in entry_resp.text
    assert '"inLanguage":"en"' in entry_resp.text


def test_ui_answering_capability_distinguishes_local_and_online_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    service = SearchService(repository)
    try:
        local_client = TestClient(create_app(service, mcp_enabled=False, ui_enabled=False))
        assert local_client.get("/v1/diagnostics").json()["capabilities"]["ui_answering"] is True

        monkeypatch.setenv("ELDEN_RAG_UI_ANSWERING_ENABLED", "false")
        online_client = TestClient(create_app(service, mcp_enabled=False, ui_enabled=False))
        assert online_client.get("/v1/diagnostics").json()["capabilities"]["ui_answering"] is False
    finally:
        repository.close()


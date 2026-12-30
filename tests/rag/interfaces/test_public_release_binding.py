"""An outer manifest cannot authorize cached detail chapters or filter metadata."""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import json
import sqlite3
from urllib.parse import quote

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import SearchService
from elden_rag.interfaces import seo_pages
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.public_detail import public_detail
from elden_rag.storage import ReadOnlyRepository
from tests.rag.evaluation.test_synthetic_current_contracts import _create_synthetic_store
from tests.rag.interfaces.test_public_read import WEAPON, _detail
from tests.rag.release.test_release_audit import EXTERNAL, client


pytestmark = pytest.mark.synthetic_contract


@pytest.mark.parametrize("outer", [False, True])
def test_unbound_public_reader_hides_acquisition_facets_and_filter_matches(tmp_path, outer):
    root = _create_synthetic_store(tmp_path / "fixture", build_id="p1-synthetic", schema_version=1)
    path = root / "current-manifest.json"
    manifest = json.loads(path.read_bytes())
    db = root / manifest["database_path"]
    region = "LocalFixtureProvince"
    entity = "er:weapon:9060000"
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute(
            "INSERT INTO acquisitions(acquisition_id,build_id,entity_id,acquisition_type,local_param_row_id,"
            "source_record_id,source_tags_json,verification_status,source_refs_json,region) "
            "VALUES('a:1','p1-synthetic',?,'merchant','1','1','[]','verified','[]',?)", (entity, region),
        )
    manifest.update(database_sha256=sha256(db.read_bytes()).hexdigest(), public_only=outer)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with ReadOnlyRepository.open_current(root, public_only=True) as reader:
        assert not reader.verified_public_release
        app = create_app(SearchService(reader), project_root=tmp_path, mcp_enabled=False)
        with TestClient(app, **EXTERNAL) as external:
            for url in ("/v1/datasets?include_unavailable=true", f"/v1/entries/{entity}/detail",
                        f"/v1/entries/{entity}/detail?include=acquisition", f"/entries/{entity}", "/entries/"):
                result = external.get(url)
                assert result.status_code == 200 and region not in result.text, url
            browse = external.post("/v1/catalog", json={})
            assert browse.status_code == 200 and browse.json()["items"] and region not in browse.text
            for body in ({"regions": [region]}, {"acquisition_types": ["merchant"]}):
                narrowed = external.post("/v1/catalog", json=body)
                assert narrowed.status_code == 200 and not narrowed.json()["items"]


def test_warm_public_chapters_require_the_live_file_in_both_rest_and_html(client, monkeypatch):
    state = client.app.state
    reader = state.search_service.repository
    assert reader.verified_public_release
    cached = _detail("display-source").model_copy(update={"build_id": reader.build_id})
    monkeypatch.setattr(state.knowledge_facade, "get_entry_detail", lambda _: cached)
    rest = f"/v1/entries/{WEAPON}/detail"
    page = f"/entries/{WEAPON}"
    for path in (rest, page):
        assert "概述内容" in client.get(path).text
    with monkeypatch.context() as patch:
        patch.setattr(reader, "verified_database_identity", None)
        assert not reader.verified_public_release
        for path in (rest, page, page + "?lang=en"):
            result = client.get(path)
            assert result.status_code == 200
            assert not any(token in result.text for token in ("概述内容", "An entry overview.", "display-source"))
        detail = client.get(rest).json()
        assert detail["entry"]["entity_id"] == WEAPON
        assert all(not section.get("data") for section in detail["sections"])
        assert not detail["links"].get("legacy_entity")
        # An earlier positive decision must not authorize a later projection.
        replay = public_detail(state, WEAPON, cached, released=True)
        assert replay and not replay.links.legacy_entity and not replay.catalog_navigation
        assert all(not section.data for section in replay.sections)
    for path in (rest, page):
        assert "概述内容" in client.get(path).text


@pytest.mark.parametrize("view", ["directory", "zh", "en"])
def test_page_must_remain_authorized_until_rendering_finishes(client, monkeypatch, view):
    state = client.app.state
    reader = state.search_service.repository
    cached = _detail("display-source").model_copy(update={"build_id": reader.build_id})
    monkeypatch.setattr(state.knowledge_facade, "get_entry_detail", lambda _: cached)
    path = "/entries/" if view == "directory" else f"/entries/{WEAPON}?lang={view}"
    expected = {"directory": "/entries/" + quote(WEAPON, safe=""), "zh": "概述内容", "en": "An entry overview."}[view]
    assert expected in client.get(path).text
    with monkeypatch.context() as patch:
        original = seo_pages._render_shell

        def revoke(**kwargs):
            html = original(**kwargs)
            patch.setattr(reader, "verified_database_identity", None)
            return html

        patch.setattr(seo_pages, "_render_shell", revoke)
        response = client.get(path)
        assert not reader.verified_public_release
        assert response.status_code == 503 and expected not in response.text
        assert "no-store" in response.headers["cache-control"]
    assert expected in client.get(path).text


@pytest.mark.parametrize("endpoint", ["search", "catalog", "projection"])
def test_explicit_withdrawal_also_removes_the_title_only_fallback(client, monkeypatch, endpoint):
    state = client.app.state
    reader = state.search_service.repository
    cached = _detail("display-source").model_copy(update={"build_id": reader.build_id})

    def read(visible):
        if endpoint == "projection":
            detail = public_detail(state, WEAPON, cached, released=True)
            assert (detail is not None) is visible
            return
        response = client.post("/v1/" + endpoint, json={"query": "焰星短刃"})
        assert (WEAPON in response.text) is visible
        assert response.status_code == (200 if visible else 503)
        assert "no-store" in response.headers["cache-control"]

    read(True)
    for scope, flag in ((None, "withdrawn"), ("options", "revoked")):
        with monkeypatch.context() as patch:
            if scope is None:
                patch.setitem(reader._current_manifest, flag, True)
            else:
                options = {**reader._current_manifest.get(scope, {}), flag: True}
                patch.setitem(reader._current_manifest, scope, options)
            read(False)
        read(True)

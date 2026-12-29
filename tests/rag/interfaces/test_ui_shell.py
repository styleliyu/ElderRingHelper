from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from elden_rag.application import SearchService
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
ARTIFACTS = ROOT / "artifacts" / "rag"


@pytest.fixture
def service() -> SearchService:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    active = SearchService(repository)
    try:
        yield active
    finally:
        repository.close()


def _write_dist(root: Path) -> Path:
    dist = root / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text(
        '<!doctype html><html lang="zh-CN"><body>P6 shell</body></html>',
        encoding="utf-8",
    )
    (assets / "app.js").write_text("export {};", encoding="utf-8")
    return dist


def test_ui_mount_is_opt_in_and_old_api_remains_available(
    service: SearchService, tmp_path: Path
) -> None:
    dist = _write_dist(tmp_path)
    disabled = TestClient(
        create_app(service, mcp_enabled=False, ui_enabled=False, ui_dist=dist)
    )

    assert disabled.get("/ui/").status_code == 404
    assert disabled.get("/v1/health").status_code == 200
    assert disabled.app.state.ui_available is False

    enabled = TestClient(
        create_app(service, mcp_enabled=False, ui_enabled=True, ui_dist=dist)
    )
    assert enabled.get("/ui/").text.endswith("P6 shell</body></html>")
    assert enabled.get("/ui/assets/app.js").text == "export {};"
    assert enabled.get("/v1/health").status_code == 200
    assert enabled.app.state.ui_available is True


def test_ui_cache_policy_follows_the_assets_directory_and_revalidates_the_shell(
    service: SearchService, tmp_path: Path
) -> None:
    dist = _write_dist(tmp_path)
    filename = "page-abCd_7-X.css"
    (dist / "assets-backup").mkdir()
    for directory in ("assets", "assets-backup"):
        (dist / directory / filename).write_text("body {}", encoding="utf-8")
    client = TestClient(create_app(service, mcp_enabled=False, ui_enabled=True, ui_dist=dist))

    for url in ("/ui/", "/ui/index.html"):
        shell = client.get(url)
        assert shell.status_code == 200
        assert shell.headers["cache-control"] == "no-cache"
        assert client.get(url, headers={"If-None-Match": shell.headers["etag"]}).status_code == 304

    asset = client.get(f"/ui/assets/{filename}")
    assert asset.status_code == 200
    assert asset.headers.get("cache-control") == "public, max-age=31536000, immutable"
    other = client.get(f"/ui/assets-backup/{filename}")
    assert other.status_code == 200
    assert "immutable" not in other.headers.get("cache-control", "")


def test_default_entry_redirect_is_independent_and_fails_back_when_build_is_missing(
    service: SearchService, tmp_path: Path
) -> None:
    dist = _write_dist(tmp_path)
    old_default = TestClient(
        create_app(service, mcp_enabled=False, ui_enabled=True, ui_dist=dist)
    )
    assert old_default.get("/", follow_redirects=False).status_code == 404
    assert old_default.app.state.ui_default_active is False

    new_default = TestClient(
        create_app(
            service,
            mcp_enabled=False,
            ui_enabled=True,
            ui_default_entry=True,
            ui_dist=dist,
        )
    )
    redirect = new_default.get("/", follow_redirects=False)
    assert redirect.status_code == 307
    assert redirect.headers["location"] == "/ui/"
    assert new_default.get("/ui/").status_code == 200
    assert new_default.get("/v1/health").status_code == 200
    assert new_default.app.state.ui_default_active is True

    missing_build = TestClient(
        create_app(
            service,
            mcp_enabled=False,
            ui_enabled=True,
            ui_default_entry=True,
            ui_dist=tmp_path / "missing",
        )
    )
    assert missing_build.get("/", follow_redirects=False).status_code == 404
    assert missing_build.get("/v1/health").status_code == 200
    assert missing_build.app.state.ui_default_active is False


def test_default_entry_cannot_be_enabled_without_the_ui_mount(
    service: SearchService,
) -> None:
    with pytest.raises(ValueError, match="ui_default_entry requires ui_enabled"):
        create_app(
            service,
            mcp_enabled=False,
            ui_enabled=False,
            ui_default_entry=True,
        )


def test_p6_rollback_combination_preserves_schema_v1_rest_and_manifest(
    service: SearchService,
) -> None:
    manifest_path = ARTIFACTS / "current-manifest.json"
    manifest_before = manifest_path.read_bytes()
    client = TestClient(
        create_app(
            service,
            detail_enabled=False,
            mcp_enabled=False,
            ui_enabled=False,
        ),
        base_url="http://127.0.0.1", client=("127.0.0.1", 3210),
    )

    assert client.get("/v1/health").status_code == 200
    assert client.post("/v1/search", json={"query": "名刀月隐"}).status_code == 200
    assert client.get("/v1/entities/er:weapon:9060000").status_code == 200
    assert client.get("/v1/entries/er:weapon:9060000/detail").status_code == 404
    assert client.get("/mcp").status_code == 404
    assert client.get("/ui/").status_code == 404
    assert "/v1/search" in client.get("/v1/openapi.json").json()["paths"]
    assert manifest_path.read_bytes() == manifest_before


def test_missing_ui_build_never_breaks_rest(
    service: SearchService, tmp_path: Path
) -> None:
    client = TestClient(
        create_app(
            service,
            mcp_enabled=False,
            ui_enabled=True,
            ui_dist=tmp_path / "missing",
        )
    )

    assert client.get("/ui/").status_code == 404
    assert client.get("/v1/health").status_code == 200
    assert client.app.state.ui_enabled is True
    assert client.app.state.ui_available is False

    diagnostics = client.get("/v1/diagnostics")
    assert diagnostics.status_code == 200
    assert diagnostics.json()["profile"] == "local-full"
    scope = client.app.state.scope_capability
    assert scope.total_entities > 0
    assert diagnostics.json()["capabilities"] == {
        "quest_player_enabled": False,
        "rest": True,
        "detail": True,
        "ui_enabled": True,
        "ui_available": False,
        "mcp_enabled": False,
        "mcp_http": False,
        "mcp_stdio": False,
        "random_entry": True,
        "entry_feedback": False,
        "site_feedback": False,
        "content_scope_supported": scope.supported,
        "content_scope": scope.to_dict(),
    }
    assert str(tmp_path) not in diagnostics.text


def test_diagnostics_reports_independent_mcp_transport_switches(
    service: SearchService, tmp_path: Path
) -> None:
    client = TestClient(
        create_app(
            service,
            mcp_enabled=True,
            mcp_http_enabled=False,
            ui_enabled=False,
            ui_dist=tmp_path / "missing",
        )
    )

    capabilities = client.get("/v1/diagnostics").json()["capabilities"]
    assert capabilities["mcp_enabled"] is True
    assert capabilities["mcp_http"] is False
    assert capabilities["mcp_stdio"] is True


def test_diagnostics_remains_safe_when_index_is_not_ready(tmp_path: Path) -> None:
    client = TestClient(
        create_app(
            output_root=tmp_path / "missing",
            mcp_enabled=False,
            ui_enabled=False,
        )
    )

    response = client.get("/v1/diagnostics")
    assert response.status_code == 200
    assert response.json()["status"] == "not_ready"
    assert response.json()["build_id"] is None
    assert response.json()["capabilities"]["rest"] is True
    assert str(tmp_path) not in response.text

"""Hermetic contract tests for dataset-driven content scope capabilities & unified API semantics.

Uses synthetic third/fourth datasets (including a non-'eldenring' dataset with full Base/DLC
coverage and an unscoped dataset mimicking Mod null-scope behavior) so no layer can rely on
hardcoded dataset-name checks.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import SearchService
from elden_rag.config import Profile
from elden_rag.domain.scope import ScopeNotSupportedError, compute_scope_capability, resolve_scope_request
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository


def _load_synthetic_store_builder():
    path = Path(__file__).resolve().parents[1] / "evaluation/test_synthetic_current_contracts.py"
    spec = importlib.util.spec_from_file_location("_synthetic_contracts_helpers", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod._create_synthetic_store


_create_synthetic_store = _load_synthetic_store_builder()


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_local_config(path: Path, *, detail_root: Path) -> Path:
    path.write_text(
        f"""
schema_version = 1
profile = "local-full"

[content]
scope = "local-full"
allow_proprietary_text = true
source = "environment"
root_env = "ELDEN_RAG_DATA_ROOT"

[detail]
enabled = true
output_root = "detail"

[ui]
enabled = false
default_entry = false
random_entry_enabled = true

[mcp]
enabled = false
http_enabled = false
stdio_enabled = false
""".strip()
        + "\n",
        encoding="utf-8",
    )
    return path


def _update_store_dlc(root: Path, build_id: str, mapping: dict[str, int | None]) -> None:
    build_dir = root / build_id
    db_path = build_dir / "knowledge.sqlite3"
    with closing(sqlite3.connect(db_path)) as db:
        for eid, val in mapping.items():
            db.execute("UPDATE entities SET is_dlc = ? WHERE entity_id = ?", (val, eid))
            db.execute(
                "UPDATE chunks SET is_dlc = ? WHERE chunk_id IN "
                "(SELECT chunk_id FROM chunk_entities WHERE entity_id = ?)",
                (val, eid),
            )
        db.commit()
    new_sha = _sha256_file(db_path)
    bm_path = build_dir / "build-manifest.json"
    bm = json.loads(bm_path.read_text(encoding="utf-8"))
    bm["database_sha256"] = new_sha
    bm_path.write_text(json.dumps(bm, ensure_ascii=False, indent=2), encoding="utf-8")

    cm_path = root / "current-manifest.json"
    cm = json.loads(cm_path.read_text(encoding="utf-8"))
    cm["database_sha256"] = new_sha
    cm["build_manifest_sha256"] = _sha256_file(bm_path)
    cm_path.write_text(json.dumps(cm, ensure_ascii=False, indent=2), encoding="utf-8")


def _build_dataset_pair(
    base_dir: Path,
    *,
    dataset_id: str,
    dlc_override: dict[str, int | None] | None = None,
) -> dict[str, Path]:
    rag_root = _create_synthetic_store(base_dir / "rag", build_id=f"p1-{dataset_id[:8]}", schema_version=1)
    detail_root = _create_synthetic_store(base_dir / "detail", build_id=f"p5-{dataset_id[:8]}", schema_version=2)
    if dlc_override:
        _update_store_dlc(rag_root, f"p1-{dataset_id[:8]}", dlc_override)
        _update_store_dlc(detail_root, f"p5-{dataset_id[:8]}", dlc_override)
    rag = json.loads((rag_root / "current-manifest.json").read_text(encoding="utf-8"))
    pointer = detail_root / "current-manifest.json"
    detail = json.loads(pointer.read_text(encoding="utf-8"))
    detail["rag_baseline"] = {
        "build_id": rag["active_build_id"],
        "database_sha256": rag["database_sha256"],
        "manifest_sha256": rag["manifest_sha256"],
    }
    pointer.write_text(json.dumps(detail, indent=2), encoding="utf-8")
    cfg = _write_local_config(base_dir / "local-full.toml", detail_root=detail_root)
    return {"rag_root": rag_root, "detail_root": detail_root, "config_path": cfg}


def test_domain_scope_capability_and_resolution():
    cap_ok = compute_scope_capability(total=100, base_count=75, dlc_count=25, known_count=100)
    assert cap_ok.supported is True
    assert cap_ok.status == "supported"
    assert cap_ok.supported_scopes == ("all", "base", "dlc")
    assert cap_ok.reason is None

    res = resolve_scope_request("dlc", cap_ok, strict=True)
    assert res.requested_scope == "dlc"
    assert res.effective_scope == "dlc"
    assert res.adjusted is False
    assert res.reason is None

    cap_sparse = compute_scope_capability(total=4301, base_count=25, dlc_count=0, known_count=25)
    assert cap_sparse.supported is False
    assert cap_sparse.status == "unsupported"
    assert cap_sparse.supported_scopes == ("all",)
    assert cap_sparse.reason == "insufficient_scope_coverage"

    res_fb = resolve_scope_request("dlc", cap_sparse, strict=False)
    assert res_fb.requested_scope == "dlc"
    assert res_fb.effective_scope == "all"
    assert res_fb.adjusted is True
    assert res_fb.reason == "insufficient_scope_coverage"

    res_all = resolve_scope_request("all", cap_sparse, strict=True)
    assert res_all.effective_scope == "all"
    assert res_all.adjusted is False

    with pytest.raises(ScopeNotSupportedError) as exc_info:
        resolve_scope_request("base", cap_sparse, strict=True)
    assert exc_info.value.code == "scope_not_supported"
    assert exc_info.value.requested_scope == "base"


def test_synthetic_scoped_non_vanilla_dataset_preserves_base_and_dlc_filtering(tmp_path: Path):
    """A third dataset NOT named 'eldenring' with full is_dlc coverage must expose supported=True."""
    pair = _build_dataset_pair(tmp_path / "scoped", dataset_id="synth-scoped")
    with ReadOnlyRepository.open_current(pair["rag_root"]) as rag_repo:
        app = create_app(
            SearchService(rag_repo, profile=Profile.LOCAL_FULL),
            output_root=pair["rag_root"],
            detail_output_root=pair["detail_root"],
            config_path=pair["config_path"],
            project_root=tmp_path,
            dataset_id="synth-scoped-mod",
            mcp_enabled=False,
            ui_enabled=False,
            random_enabled=True,
        )
        with TestClient(app) as client:
            diag = client.get("/v1/diagnostics").json()
            assert diag["capabilities"]["content_scope_supported"] is True
            assert diag["capabilities"]["content_scope"]["status"] == "supported"
            assert diag["capabilities"]["content_scope"]["supported_scopes"] == ["all", "base", "dlc"]

            # Catalog respects scope=dlc without adjusting
            cat_dlc = client.post("/v1/catalog", json={"scope": "dlc", "types": ["weapon"]}).json()
            assert cat_dlc["requested_scope"] == "dlc"
            assert cat_dlc["effective_scope"] == "dlc"
            assert cat_dlc["scope_adjusted"] is False
            assert cat_dlc["scope_adjusted_reason"] is None
            assert cat_dlc["scope_capability"]["supported"] is True
            assert {item["id"] for item in cat_dlc["items"]} == {"er:weapon:9060001"}

            # English & Chinese search respect scope=dlc with strict_scope=True
            for query in ("影地星刃", "Shadow Starblade"):
                srch = client.post(
                    "/v1/search",
                    json={"query": query, "entity_types": ["weapon"], "content_scope": "dlc", "strict_scope": True},
                )
                assert srch.status_code == 200
                body = srch.json()
                assert body["requested_scope"] == "dlc"
                assert body["effective_scope"] == "dlc"
                assert body["scope_adjusted"] is False
                assert body["total"] == 1
                assert body["ordered_result_ids"] == ["er:weapon:9060001"]

            # Random respects scope=dlc
            rnd = client.get("/v1/entities/random?scope=dlc&strict_scope=true")
            assert rnd.status_code == 200
            rbody = rnd.json()
            assert rbody["requested_scope"] == "dlc"
            assert rbody["effective_scope"] == "dlc"
            assert rbody["scope_adjusted"] is False
            assert rbody["entity_id"] == "er:weapon:9060001"

            # A live catalog cannot keep serving the old range after its binding changes.
            manifest = app.state.catalog_service.repository.manifest
            manifest["rag_baseline"]["database_sha256"] = "0" * 64
            stale = client.post(
                "/v1/search",
                json={"query": "影地星刃", "entity_types": ["weapon"], "content_scope": "dlc"},
            )
            assert stale.status_code == 422 and "目录版本已变化" in stale.text


def test_synthetic_unscoped_dataset_falls_back_with_reason_and_supports_strict_error(tmp_path: Path):
    """An unscoped Mod dataset never returns misleading 0 on default fallback, reports
    requested/effective/reason explicitly, preserves cursor pagination, and errors under strict_scope.
    """
    unscoped_map = {
        "er:weapon:9060000": None,
        "er:weapon:9060001": None,
        "er:npc:110600": None,
        "er:goods:150": None,
        "er:goods:20680": None,
        "er:goods:151": None,
    }
    pair = _build_dataset_pair(tmp_path / "unscoped", dataset_id="synth-unscoped", dlc_override=unscoped_map)
    with ReadOnlyRepository.open_current(pair["rag_root"]) as rag_repo:
        app = create_app(
            SearchService(rag_repo, profile=Profile.LOCAL_FULL),
            output_root=pair["rag_root"],
            detail_output_root=pair["detail_root"],
            config_path=pair["config_path"],
            project_root=tmp_path,
            dataset_id="synth-unscoped-mod",
            mcp_enabled=False,
            ui_enabled=False,
            random_enabled=True,
        )
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
            diag = client.get("/v1/diagnostics").json()
            assert diag["capabilities"]["content_scope_supported"] is False
            assert diag["capabilities"]["content_scope"]["status"] == "unsupported"
            assert diag["capabilities"]["content_scope"]["supported_scopes"] == ["all"]

            for query in ("非 DLC 武器，重量小于八", "DLC-only weapons under 8 weight"):
                body = {"query": query, "entity_types": ["weapon"]}
                result = client.post("/v1/search?view=player", json=body).json()
                assert result["status"] == "ambiguous" and not result["groups"]
                assert "无法可靠区分" in result["query_conditions"]["issues"][0]
                assert "cannot reliably" in result["query_conditions"]["issues_en"][0]
                body["ignored_conditions"] = ["scope"]
                retry = client.post("/v1/search?view=player", json=body).json()
                assert not retry["query_conditions"]["issues"]
                assert retry["query_conditions"]["branches"][0][0]["value"] == 8

            # 1. Catalog default fallback: scope=dlc -> effective=all (returns both weapons instead of 0!)
            cat = client.post("/v1/catalog", json={"scope": "dlc", "types": ["weapon"]}).json()
            assert cat["requested_scope"] == "dlc"
            assert cat["effective_scope"] == "all"
            assert cat["scope_adjusted"] is True
            assert cat["scope_adjusted_reason"] == "insufficient_scope_coverage"
            assert cat["scope_capability"]["supported"] is False
            assert cat["total"] == 2
            assert {item["id"] for item in cat["items"]} == {"er:weapon:9060000", "er:weapon:9060001"}
            hints = {row["id"]: row.get("equipment_hint") for row in cat["items"]}
            assert hints["er:weapon:9060000"] == {"weight": 6.5, "weapon_type": None}

            # 2. Catalog strict_scope=True -> HTTP 422 scope_not_supported
            cat_strict = client.post("/v1/catalog", json={"scope": "dlc", "types": ["weapon"], "strict_scope": True})
            assert cat_strict.status_code == 422
            assert cat_strict.json()["code"] == "scope_not_supported"

            # 3. Search default fallback (Chinese & English) + pagination cursor stability
            srch = client.post(
                "/v1/search",
                json={"query": "Moonveil", "content_scope": "base", "limit": 1},
            )
            assert srch.status_code == 200
            sbody = srch.json()
            assert sbody["requested_scope"] == "base"
            assert sbody["effective_scope"] == "all"
            assert sbody["scope_adjusted"] is True
            assert sbody["scope_adjusted_reason"] == "insufficient_scope_coverage"
            assert sbody["total"] >= 1
            assert sbody["ordered_result_ids"] == ["er:weapon:9060000"]
            assert sbody["groups"][0]["results"][0]["equipment_hint"] == hints["er:weapon:9060000"]

            # Pagination cursor generated under adjusted scope=dlc must work on page 2 with same scope
            srch_p1 = client.post("/v1/search", json={"query": "刀", "content_scope": "dlc", "limit": 1, "limit_per_group": 1})
            assert srch_p1.status_code == 200
            p1 = srch_p1.json()
            assert p1["effective_scope"] == "all"
            if p1.get("next_cursor"):
                srch_p2 = client.post(
                    "/v1/search",
                    json={"query": "刀", "content_scope": "dlc", "limit": 1, "limit_per_group": 1, "cursor": p1["next_cursor"]},
                )
                assert srch_p2.status_code == 200
                assert srch_p2.json()["effective_scope"] == "all"

            # 4. Search strict_scope=True -> HTTP 422 scope_not_supported
            srch_strict = client.post(
                "/v1/search",
                json={"query": "名刀月隐", "content_scope": "dlc", "strict_scope": True},
            )
            assert srch_strict.status_code == 422
            assert srch_strict.json()["code"] == "scope_not_supported"

            # 5. Random default fallback vs strict_scope=True
            rnd = client.get("/v1/entities/random?scope=dlc")
            assert rnd.status_code == 200
            rbody = rnd.json()
            assert rbody["requested_scope"] == "dlc"
            assert rbody["effective_scope"] == "all"
            assert rbody["scope_adjusted"] is True
            assert rbody["status"] == "found"

            rnd_strict = client.get("/v1/entities/random?scope=dlc&strict_scope=true")
            assert rnd_strict.status_code == 422
            assert rnd_strict.json()["code"] == "scope_not_supported"


def test_datasets_endpoint_reports_content_scope_capability(tmp_path: Path):
    """Root /v1/datasets exposes content_scope capability derived from real data."""
    pair = _build_dataset_pair(tmp_path / "root", dataset_id="eldenring")
    with ReadOnlyRepository.open_current(pair["rag_root"]) as rag_repo:
        app = create_app(
            SearchService(rag_repo, profile=Profile.LOCAL_FULL),
            output_root=pair["rag_root"],
            detail_output_root=pair["detail_root"],
            config_path=pair["config_path"],
            project_root=tmp_path,
            dataset_id="eldenring",
            mcp_enabled=False,
            ui_enabled=False,
        )
        with TestClient(app) as client:
            resp = client.get("/v1/datasets")
            assert resp.status_code == 200
            ds = resp.json()["datasets"][0]
            assert ds["id"] == "eldenring"
            assert ds["capabilities"]["content_scope"]["supported"] is True
            assert ds["capabilities"]["content_scope"]["supported_scopes"] == ["all", "base", "dlc"]

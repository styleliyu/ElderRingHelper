from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys

from fastapi.testclient import TestClient

from elden_rag.evaluation.release_audit import audit_release


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from demo.server import app, create_demo_app  # noqa: E402


def test_public_release_audit_passes() -> None:
    report = audit_release(ROOT)

    assert report.ok
    assert report.status == "passed"
    assert report.database_counts["entities"] == 5
    assert report.database_counts["chunks"] == 5
    assert report.violations == ()


def test_public_demo_serves_api_and_five_representative_journeys() -> None:
    client = TestClient(app)
    journeys = (
        "月冠学者",
        "火焰",
        "雾谷观测台",
        "焰星短刃 雾谷观测台",
    )

    entry = client.get("/", follow_redirects=False)
    if app.state.ui_default_active:
        assert entry.status_code == 307
        assert entry.headers["location"] == "/ui/"
        assert client.get("/ui/").status_code == 200
    else:
        assert entry.status_code == 200
        assert "选择一个代表旅程" in entry.text
    legacy_page = client.get("/index.html")
    assert legacy_page.status_code == 200
    assert "选择一个代表旅程" in legacy_page.text

    for query in journeys:
        response = client.post("/v1/search", json={"query": query})
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "ok"
        assert payload["total"] >= 1
        assert payload["build_id"].startswith("p1-")

    answer = client.post(
        "/v1/answer", json={"query": "焰星短刃在哪里获得"}
    )
    detail = client.get("/v1/entities/demo%3Aweapon%3Aember-blade")
    assert answer.status_code == 200
    answer_payload = answer.json()
    assert answer_payload["status"] == "ok"
    assert answer_payload["model"]["provider_id"] == "public-demo-fake"
    assert answer_payload["claims"]
    assert answer_payload["evidence"]
    assert answer_payload["evidence"][0]["structured_fact"]["location"] == "雾谷观测台"
    assert "D:/" not in answer.text
    assert "ELDEN_RAG_DATA_ROOT" not in answer.text
    detail_payload = detail.json()
    assert detail_payload["facts"]
    assert detail_payload["acquisitions"]
    assert "local_param_row_id" not in detail.text
    assert '"path"' not in detail.text

    health = client.get("/v1/health")
    diagnostics = client.get("/v1/diagnostics")
    assert health.status_code == diagnostics.status_code == 200
    assert health.json()["profile"] == "public-demo"
    assert diagnostics.json()["answering"]["status"] == "ready"


def test_local_test_page_uses_full_index_and_serves_entity_details() -> None:
    local_app = create_demo_app(profile="local-full")
    with TestClient(local_app) as client:
        health = client.get("/v1/health")
        broad_search = client.post("/v1/search", json={"query": "剑"})
        exact_search = client.post("/v1/search", json={"query": "名刀月隐"})
        detail = client.get("/v1/entities/er:weapon:9060000")
        page = client.get("/")

    assert health.status_code == 200
    assert health.json()["profile"] == "local-full"
    assert broad_search.status_code == 200
    assert broad_search.json()["total"] >= 1
    assert exact_search.json()["status"] == "ok"
    assert exact_search.json()["groups"][0]["results"][0]["entity_id"] == (
        "er:weapon:9060000"
    )
    assert detail.json()["entity"]["name_en"] == "Moonveil"
    assert detail.json()["stats"]
    assert "entity-panel" in page.text


def test_release_audit_blocks_local_path_in_public_catalog(tmp_path: Path) -> None:
    demo_root = tmp_path / "demo"
    shutil.copytree(ROOT / "demo", demo_root)
    config_root = tmp_path / "config" / "rag"
    config_root.mkdir(parents=True)
    shutil.copy2(ROOT / "config" / "rag" / "public-demo.toml", config_root)

    catalog_path = demo_root / "public_data" / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog["source"]["path"] = "D:/private/full-data/catalog.json"
    catalog_path.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    report = audit_release(tmp_path)

    assert not report.ok
    assert any(item["code"] == "sensitive_text" for item in report.violations)


def test_release_audit_blocks_schema_v2_local_rows_paths_and_record_ids(
    tmp_path: Path,
) -> None:
    demo_root = tmp_path / "demo"
    shutil.copytree(ROOT / "demo", demo_root)
    config_root = tmp_path / "config" / "rag"
    config_root.mkdir(parents=True)
    shutil.copy2(ROOT / "config" / "rag" / "public-demo.toml", config_root)

    database_path = demo_root / "public_data" / "public-demo.sqlite3"
    connection = sqlite3.connect(database_path)
    try:
        connection.execute(
            "CREATE TABLE detail_records (visibility TEXT, source_refs_json TEXT)"
        )
        connection.execute(
            "INSERT INTO detail_records VALUES (?, ?)",
            ("local_only", '{"source_row_id":"EquipParamWeapon:9060000"}'),
        )
        connection.execute(
            "UPDATE acquisitions SET local_param_row_id = ?",
            ("EquipParamWeapon:9060000",),
        )
        connection.execute(
            "UPDATE sources SET path = ?",
            ("D:/private/eldenring-local-params/regulation.bin",),
        )
        connection.commit()
    finally:
        connection.close()

    manifest_path = demo_root / "public_data" / "release-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["database_sha256"] = hashlib.sha256(database_path.read_bytes()).hexdigest()
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    report = audit_release(tmp_path)
    codes = {item["code"] for item in report.violations}

    assert not report.ok
    assert {"restricted_detail_rows", "local_record_ids", "sensitive_database_text"} <= codes

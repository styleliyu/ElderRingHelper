"""In-memory integration against the same private vanilla parent as the map audit."""
from __future__ import annotations

from contextlib import closing
import os
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from elden_rag.application.search_service import SearchService
from elden_rag.config import FeedbackConfig, Profile
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository

pytestmark = pytest.mark.private_current


def _read(client: TestClient, suffix: str = "") -> dict:
    response = client.get("/v1/topics" + suffix)
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    assert not any(key in response.content for key in (
        b'"source_refs"', b'"field_evidence"', b'"source_record_id"', b'"path"', b'"database_sha256"',
    ))
    return response.json()


def _section(client: TestClient, edition: str, member: str, kind: str) -> dict:
    response = client.get(f"/v1/entries/{member}/detail", params={"include": kind})
    assert response.status_code == 200
    data = response.json()
    assert data["entry"]["entity_id"] == member and data["build_id"] == edition
    return next(section["data"] for section in data["sections"] if section["kind"] == kind)


def _check_acquisition_anchors(client: TestClient, page: dict) -> None:
    pending = {g["entity_id"]: g["pending_custom_rewards"] for g in page["items"] if g["pending_custom_rewards"]}
    assert pending == {"er:goods:2002900": 1}
    anchors = set()
    rune_costs = 0
    for material in page["items"]:
        for reward in material["rewards"]:
            for offer in reward["acquisitions"]:
                key, member = offer["acquisition_id"], offer["member_id"]
                assert client.app.state.catalog_service.article_for_member(member) == reward["entity_id"]
                assert key not in anchors
                anchors.add(key)
                section = _section(client, page["build_id"], member, "acquisition")
                record, = [r for r in section["records"] if r["acquisition_id"] == key]
                assert record["acquisition_type"] == "remembrance_exchange"
                assert offer["requirements"] == [
                    {field: cost.get(field) for field in ("entity_id", "currency", "quantity")}
                    for cost in record["requirements"]
                ]
                assert any(cost["entity_id"] == material["entity_id"] for cost in offer["requirements"])
                rune_costs += sum(cost["currency"] == "runes" for cost in offer["requirements"])
    assert len(anchors) == 50 and rune_costs == 10
    assert all(101898 <= int(key.split(":")[1]) <= 101948 and not key.startswith("p10-shop:101932:") for key in anchors)


def _check_quest_anchors(client: TestClient, page: dict) -> None:
    seen = {}
    for group in page["items"]:
        for actor in group["characters"]:
            member = actor["member_id"]
            assert client.app.state.catalog_service.article_for_member(member) == actor["entity_id"]
            if member not in seen:
                seen[member] = _section(client, page["build_id"], member, "questline")
            quest = seen[member]
            assert quest["quest_id"] == group["quest_id"]
            stages = {stage["stage_id"]: stage for stage in quest["stages"]}
            source = stages[group["source"]["stage_id"]]
            edges = {(edge["transition_id"], edge["to_stage_id"], edge["transition_type"]) for edge in source["transitions"]}
            for edge in group["choices"]:
                assert edge["target"]["stage_id"] in stages
                assert (edge["transition_id"], edge["target"]["stage_id"], edge["kind"]) in edges
    assert len(seen) == 14


def test_current_topics_match_every_exposed_detail_anchor(monkeypatch):
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    monkeypatch.delenv("ELDEN_RAG_DATASETS_CONFIG", raising=False)
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    with ReadOnlyRepository.open_current(Path(root) / "rag") as repo, closing(
        SearchService(repo, profile=Profile.LOCAL_FULL, defer_retrieval=True)
    ) as search:
        app = create_app(
            service=search, config_path=Path("config/rag/local-full.toml"), detail_output_root=Path(root) / "detail",
            mcp_enabled=False, mcp_http_enabled=False, ui_enabled=False, ui_default_entry=False,
            feedback_config=FeedbackConfig(),
        )
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 4456)) as client:
            overview = _read(client)
            assert overview["dataset_id"] == "eldenring"
            assert overview["build_id"] == app.state.catalog_service.build_id
            assert overview["items"] == [
                {"id": "remembrances", "availability": "available", "total": 25, "article_total": 50, "relation_total": 50},
                {"id": "quest-choices", "availability": "available", "total": 17, "article_total": 14, "relation_total": 35},
            ]
            for summary, verify in zip(overview["items"], (_check_acquisition_anchors, _check_quest_anchors), strict=True):
                page = _read(client, "/" + summary["id"])
                assert page["dataset_id"] == "eldenring" and page["build_id"] == overview["build_id"]
                assert {k: page[k] for k in summary} == summary and len(page["items"]) == page["total"]
                verify(client, page)
            assert client.get("/v1/topics", headers={"Via": "gateway"}).status_code == 404

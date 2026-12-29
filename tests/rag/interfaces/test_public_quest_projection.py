"""Player search must scope quest hits per request, even with a shared local P5."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import SearchService
from elden_rag.interfaces.api import create_app
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from tests.rag.evaluation.test_synthetic_current_contracts import _create_synthetic_store, _sha256_file
from tests.rag.interfaces.test_public_read import DIRECT, PROXY

pytestmark = pytest.mark.synthetic_contract

_ACTOR = "er:npc:110600"
_POT = "er:goods:150"
_BLADE = "er:weapon:9060000"


def _quest_documents(detail: Path) -> None:
    current = detail / "current-manifest.json"
    pointer = json.loads(current.read_bytes())
    db_path = detail / pointer["database_path"]
    with closing(sqlite3.connect(db_path)) as db, db:
        for step, item, visibility in ((1, _POT, "local_only"), (2, _BLADE, "public_only")):
            zh, en = db.execute("SELECT name_zh,name_en FROM entities WHERE entity_id=?", (item,)).fetchone()
            stage = f"er:quest:ranni:stage:s{step}"
            db.execute("UPDATE quest_stages SET visibility=? WHERE stage_id=?", (visibility, stage))
            db.execute("""
                INSERT INTO quest_search_documents (
                    search_doc_id,build_id,quest_id,stage_id,entity_id,scope,text_zh,text_en,search_text,
                    projection_fields_json,evidence_levels_json,source_labels_json,visibility
                ) VALUES (?,?,'er:quest:ranni',?,?,'base_game',?,?,?,'["quest_stage.reward"]','["guide"]','[]',?)
            """, (f"{stage}:{_ACTOR}", pointer["active_build_id"], stage, _ACTOR, zh, en,
                  f"{zh} {en.casefold()}", visibility))

    manifest = detail / pointer["build_manifest_path"]
    data = json.loads(manifest.read_bytes())
    data["database_sha256"] = pointer["database_sha256"] = _sha256_file(db_path)
    manifest.write_text(json.dumps(data), encoding="utf-8")
    pointer["build_manifest_sha256"] = _sha256_file(manifest)
    current.write_text(json.dumps(pointer), encoding="utf-8")


@pytest.fixture
def player(tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    rag = _create_synthetic_store(tmp_path / "rag", build_id="p1-test", schema_version=1)
    detail = _create_synthetic_store(tmp_path / "detail", build_id="p5-test", schema_version=2)
    _quest_documents(detail)
    with (
        ReadOnlyRepository.open_current(rag) as index,
        DetailReadOnlyRepository.open_current(detail) as quests,
        closing(SearchService(index, quest_enabled=True, quest_search_enabled=True,
                              quest_projection_repository=quests)) as service,
        TestClient(create_app(service, mcp_enabled=False, project_root=tmp_path), **DIRECT) as client,
    ):
        assert not quests.public_only and service.quest_projection_repository is quests
        yield client


def _search(client: TestClient, query: str, *, public: bool, **options) -> dict:
    response = client.post("/v1/search?view=player", headers=PROXY if public else {},
                           json={"query": query, "retain_results": True, "limit": 80, **options})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "query_plan" not in data
    return data


def _hits(data: dict) -> dict[str, list[str]]:
    return {r["entity_id"]: r["hit_channels"] for group in data["groups"] for r in group["results"]}


@pytest.mark.parametrize("query", ["火焰壶", "Fire Pot"], ids=["zh", "en"])
def test_local_reward_does_not_add_a_character_to_public_player_search(player, query):
    assert _hits(_search(player, query, public=False))[_ACTOR] == ["questline"]
    result = _search(player, query, public=True)
    assert _hits(_search(player, query, public=False))[_ACTOR] == ["questline"]
    assert "exact" in _hits(result)[_POT]
    assert _ACTOR not in _hits(result)
    assert _ACTOR not in (result["ordered_result_ids"] or [])
    assert all(hit["entity_id"] != _ACTOR for hit in result["weak_results"])


@pytest.mark.parametrize("query", ["名刀月隐", "Moonveil"], ids=["zh", "en"])
def test_public_quest_document_still_matches_the_same_character(player, query):
    hits = _hits(_search(player, query, public=True))
    assert "exact" in hits[_BLADE]
    assert "questline" in hits[_ACTOR]


def test_public_type_filter_cannot_reintroduce_local_quest_in_relaxed_facets(player):
    result = _search(player, "Fire Pot", public=True, entity_types=["consumable"], include_facets=True)
    assert "exact" in _hits(result)[_POT]
    assert {row["value"] for row in result["facets"]["types"]} == {"consumable"}

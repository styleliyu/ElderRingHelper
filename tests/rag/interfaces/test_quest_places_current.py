"""Opt-in round trip over the current local vanilla locations and the exact quest member URLs."""
from collections import Counter, defaultdict
from contextlib import closing
import os
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from elden_rag.application.search_service import SearchService
from elden_rag.config import FeedbackConfig
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository


pytestmark = pytest.mark.private_current


def _expected(repo):
    db = repo._ro_conn()
    pairs = defaultdict(set)
    for place, quest, stage in db.execute("""
        SELECT p.value,s.quest_id,s.stage_id FROM quest_stages s, json_each(s.location_entity_ids_json) p
        WHERE s.build_id=? AND s.visibility IN ('local_only','public_only')
    """, (repo.build_id,)):
        pairs[place, quest, stage, "stage_location"] = set()
    for place, quest, stage, field in db.execute("""
        SELECT e.entity_id,s.quest_id,s.stage_id,m.field_path
        FROM quest_mentions m JOIN quest_stages s ON m.build_id=s.build_id AND m.stage_id=s.stage_id
        JOIN entities e ON e.build_id=m.build_id AND e.entity_id=json_extract(m.payload_json,'$.entity_id')
        WHERE m.build_id=? AND e.entity_type='location' AND m.field_path IN ('next_zh','next_en')
          AND m.visibility IN ('local_only','public_only') AND s.visibility IN ('local_only','public_only')
          AND json_extract(m.payload_json,'$.mapping_status')='mapped'
          AND json_extract(m.payload_json,'$.review_status')='reviewed'
    """, (repo.build_id,)):
        pairs[place, quest, stage, "text_mention"].add(field[-2:])
    return pairs


def _detail(client, build, member, kind, section):
    response = client.get(f"/v1/entries/{member}/detail", params={"include": section})
    assert response.status_code == 200
    page = response.json()
    assert page["build_id"] == build and page["profile"] == "local-full"
    assert page["entry"]["entity_id"] == member and page["entry"]["entity_type"] == kind
    return page["sections"]


def test_current_locations_and_exact_character_steps_round_trip(monkeypatch):
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    monkeypatch.delenv("ELDEN_RAG_DATASETS_CONFIG", raising=False)
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    with ReadOnlyRepository.open_current(Path(root) / "rag") as rag, closing(
        SearchService(rag, defer_retrieval=True)
    ) as search:
        app = create_app(
            service=search, config_path="config/rag/local-full.toml", detail_output_root=Path(root) / "detail",
            mcp_enabled=False, mcp_http_enabled=False, ui_enabled=False, ui_default_entry=False,
            feedback_config=FeedbackConfig(),
        )
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 4456)) as client:
            repo = app.state.detail_projection_service.repository
            catalog = app.state.catalog_service
            expected = _expected(repo)
            assert Counter(key[-1] for key in expected) == {"stage_location": 19, "text_mention": 9}
            places = {key[0] for key in expected}
            assert len(places) == 15
            found, actors = {}, {}
            for place in sorted(places):
                _detail(client, repo.build_id, place, "location", "overview")
                response = client.get(f"/v1/entries/{place}/quest-places")
                assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
                page = response.json()
                assert page["build_id"] == repo.build_id and page["entity_id"] == place
                assert page["availability"] == "available" and len(page["items"]) == page["total"]
                for row in page["items"]:
                    key = row["location_id"], row["quest_id"], row["stage_id"], row["relation"]
                    assert key not in found and key[0] == place
                    found[key] = set(row["mention_languages"])
                    assert len(row["characters"]) == 1
                    actor = row["characters"][0]
                    member = actor["member_id"]
                    assert catalog.article_for_member(member) == actor["entity_id"]
                    if member not in actors:
                        sections = _detail(client, repo.build_id, member, "character", "questline")
                        actors[member] = next(s["data"] for s in sections if s["kind"] == "questline")
                    quest = actors[member]
                    assert quest["quest_id"] == key[1] and quest["scope"] == row["scope"]
                    stage, = [s for s in quest["stages"] if s["stage_id"] == key[2]]
                    assert all(row[k] == stage[k] for k in ("display_order", "title_zh", "title_en"))
                    if key[-1] == "stage_location":
                        assert any(link["entity_id"] == place for link in stage["locations"])
                    else:
                        assert found[key] == {m["field_path"][-2:] for m in stage["mentions"]
                                              if m.get("entity_id") == place and m["field_path"] in ("next_zh", "next_en")}
            assert len(actors) == 5 and len({key[2] for key in found}) == 26
            assert found == expected

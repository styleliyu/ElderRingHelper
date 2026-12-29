"""Replay acquisition questions against the paired local vanilla indexes."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from elden_rag.application.search_service import SearchService
from elden_rag.retrieval.base import SearchRequest
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.local_repairs import LocalRepairPair, use_repairs


pytestmark = pytest.mark.private_current
CHESTS = {
    "er:weapon:2190000": "er-ap:7774420:1047400910:er:weapon:2190000",
    "er:weapon:33240000": "er-ap:7774463:1049390900:er:weapon:33240000",
    "er:weapon:4000000": "er-ap:7774421:1047400920:er:weapon:4000000",
    "er:weapon:4070000": "er-ap:7772340:34130900:er:weapon:4070000",
    "er:weapon:9030000": "er-ap:7772986:1047380910:er:weapon:9030000",
    "er:weapon:21100000": "er-ap:7772987:1047380920:er:weapon:21100000",
}
REWARDS = {
    "er:accessory:1032": "er-ap:7770624:104700:er:accessory:1032",
    "er:goods:8978": "er-ap:7773729:103110:er:goods:8978",
}


def _routes(service: SearchService, query: str, method: str) -> dict[str, str]:
    response = service.search(SearchRequest(query, limit=40, limit_per_group=40))
    routes = {}
    for group in response.groups:
        for item in group.results:
            hit, = (ev for ev in item.evidence if ev.evidence_type == "acquisition")
            assert hit.entity_id == item.entity_id
            assert hit.structured_fact["region"] == "Caelid"
            assert hit.structured_fact["acquisition_type"] == method
            routes[item.entity_id] = hit.evidence_id
    assert len(routes) == response.total
    return routes


def test_caelid_method_questions_return_only_their_own_verified_records():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    with (
        ReadOnlyRepository.open_current(Path(root) / "rag") as repo,
        DetailReadOnlyRepository.open_current(Path(root) / "detail") as detail,
        SearchService(repo, quest_enabled=True, quest_search_enabled=True, quest_projection_repository=detail) as service,
    ):
        service.serving_dataset_id = "eldenring"
        pair = LocalRepairPair(repo, detail)
        for chest, pickup, reward in (
            ("盖利德的宝箱武器", "盖利德的可拾取武器", "盖利德的支线奖励"),
            ("Weapons found in chests in Caelid", "Weapons picked up in Caelid", "Quest rewards in Caelid"),
        ):
            baseline = _routes(service, pickup, "pickup")
            assert len(baseline) == 18 and CHESTS.items() <= baseline.items()
            with use_repairs((repo, pair), (detail, pair)):
                assert _routes(service, chest, "chest") == CHESTS
                assert _routes(service, reward, "quest_reward") == REWARDS
                assert _routes(service, pickup, "pickup") == {
                    member: aid for member, aid in baseline.items() if member not in CHESTS
                }
            assert _routes(service, pickup, "pickup") == baseline

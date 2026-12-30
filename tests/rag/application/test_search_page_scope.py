from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace
import weakref

import pytest

from elden_rag.application.search_service import SearchService
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.pagination import CursorMismatch, filter_hash

from .test_search_retention import _payload


class Reader:
    public_only = False
    build_id = "live"
    manifest = {"active_build_id": "live"}


def test_revision_only_and_retained_queries_both_bind_the_live_acquisition_revision():
    repo, detail = Reader(), Reader()
    scope = SimpleNamespace(repository=repo, quest_projection_repository=detail, build_id=repo.build_id)
    with SearchService(repo, quest_projection_repository=detail, defer_retrieval=True) as service:
        def versions():
            return SearchService._results_version(scope), service._results_version()

        before = versions()
        assert before[0] != before[1]
        repo.acquisition_revision = "updated"
        after = versions()
        assert all(first != second for first, second in zip(before, after, strict=True))
        del repo.acquisition_revision
        assert versions() == before
        service.repository = Reader()
        assert service._results_version() != before[1]


@pytest.mark.parametrize("switch", ["repository", "borrowed", "quest", "search"])
def test_retained_page_is_bound_to_current_reader_and_effective_switch(switch):
    repo, detail = Reader(), Reader()
    with SearchService(repo, quest_enabled=True, quest_search_enabled=True,
                       quest_projection_repository=detail, defer_retrieval=True) as service:
        request = SearchRequest("岚影", limit_per_group=1, retain_results=True)
        payload = _payload(3, 0)
        payload.update(version=service._results_version(), fingerprint=filter_hash(request))
        cursor = service.search_results.retain(**payload)

        def resume():
            return service.search_results.page(
                cursor, version=service._results_version(), fingerprint=filter_hash(request), limit=1,
            )[1][0].entity_id

        assert resume() == "main-1-0"
        other = Reader() if switch == "borrowed" else None
        borrowed = weakref.ref(other) if other else None
        with ThreadPoolExecutor(max_workers=1) as pool:
            with service.temporary_quest_projection(other, enabled=False if switch == "search" else None):
                if switch == "repository":
                    service.repository = Reader()
                if switch == "quest":
                    service.quest_enabled = False
                with pytest.raises(CursorMismatch):
                    pool.submit(resume).result(timeout=2)
                service.repository = repo
                service.quest_enabled = True
            assert pool.submit(resume).result(timeout=2) == "main-1-0"
        del other
        if borrowed:
            assert borrowed() is None


@pytest.mark.parametrize("change", ["valid", "public", "shared", "withdrawn", "unverified", "foreign", "stale",
                                    "missing", "wrong_type", "restricted", "wrong_build", "bad_ref"])
def test_local_place_title_source_is_bounded_and_is_never_answer_evidence(change):
    repo = Reader()
    group = _payload(2, 0)["main"][1]
    candidate = replace(group.representative, evidence_ids=(), diagnostics={})
    group = replace(group, entity_type="location", display_name="孤城", representative=candidate,
                    variants=(replace(group.variants[0], candidate=candidate),))
    source = {"source_id": "local_game_zh_text", "revision": "r1", "kind": "fact", "path": "private/path"}
    entity = dict(entity_id=group.entity_id, build_id=repo.build_id, verification_status="verified_by_game_id",
                  game_id="Place:1", name_zh="孤城", entity_type="location", source_refs=[source])
    if change == "public":
        repo.public_only = True
    elif change == "withdrawn":
        repo.manifest = dict(repo.manifest, withdrawn=True)
    elif change == "unverified":
        entity["verification_status"] = "unreviewed"
    elif change == "foreign":
        entity["entity_id"] = "another"
    elif change == "stale":
        entity["build_id"] = "previous"
    elif change == "missing":
        entity.pop("source_refs")
    elif change == "wrong_type":
        entity["entity_type"] = "weapon"
    elif change == "restricted":
        source["uses"] = ["internal"]
    elif change == "wrong_build":
        repo.manifest = dict(repo.manifest, active_build_id="stale")
    elif change == "bad_ref":
        source["source_id"] = "unmatched"
    with SearchService(repo, defer_retrieval=True) as service:
        result = service._project_result(group, entity=entity, allow_local_descriptions=change != "shared")
    expected = [{"source_id": "local_game_zh_text", "revision": "r1", "kind": "fact"}]
    assert result.source_refs == (expected if change == "valid" else [])
    assert not result.evidence and not result.preview

from __future__ import annotations

import json
from pathlib import Path

import pytest

from elden_rag.application import SearchService
from elden_rag.config import Profile
from elden_rag.retrieval import SearchRequest
from elden_rag.storage import (
    DetailReadOnlyRepository,
    DetailSQLiteBuilder,
    ReadOnlyRepository,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
P0_ROOT = REPO_ROOT / "data" / "p0"
DOCUMENTS = REPO_ROOT / "data" / "normalized" / "documents.jsonl"
P0_SCHEMA = REPO_ROOT / "schemas" / "p0.schema.json"
RAG_BUILD = REPO_ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b"
QUEST_ROOT = REPO_ROOT / "artifacts" / "rag" / "p9-questlines-p3-t3-check"


@pytest.fixture(scope="module")
def quest_build(tmp_path_factory: pytest.TempPathFactory):
    output_root = tmp_path_factory.mktemp("p4-t2-detail")
    result = DetailSQLiteBuilder(
        p0_root=P0_ROOT,
        documents_path=DOCUMENTS,
        schema_path=P0_SCHEMA,
        rag_build_dir=RAG_BUILD,
        output_root=output_root,
        quest_root=QUEST_ROOT,
    ).build()
    with DetailReadOnlyRepository.open_current(output_root) as repository:
        yield result, repository


def _quest_results(response):
    return [
        result
        for group in response.groups
        for result in group.results
        if result.entity_id == "er:npc:122000"
    ]


def test_projection_is_bounded_and_path_free(quest_build) -> None:
    _result, repository = quest_build
    rows = repository.search_quest_projection(("圣人桥",), limit=5)

    assert len(rows) == 1
    assert rows[0]["quest_id"] == "er:quest:alexander"
    assert rows[0]["stage_id"] == "er:quest:alexander:stage:s1"
    serialized = json.dumps(rows[0], ensure_ascii=False)
    assert '"path"' not in serialized
    assert "internal_ref" not in serialized
    assert "quest_search_documents" in repository.counts()


def test_quest_search_preserves_exact_priority_and_reason_labels(quest_build) -> None:
    _result, repository = quest_build
    service = SearchService(repository, quest_enabled=True)

    stage_response = service.search(SearchRequest("圣人桥", limit=10))
    quest_results = _quest_results(stage_response)
    assert quest_results
    quest_result = quest_results[0]
    assert "structured" in quest_result.channels
    assert "er:quest:alexander" in " ".join(quest_result.reasons)
    assert "er:quest:alexander:stage:s1" in " ".join(quest_result.reasons)
    assert "攻略提示" in " ".join(quest_result.reasons)
    assert all('"path"' not in json.dumps(source, ensure_ascii=False) for source in quest_result.source_refs)

    exact_response = service.search(SearchRequest("亚历山大", limit=10))
    exact_result = _quest_results(exact_response)[0]
    assert exact_result.channels[0] == "exact"
    assert "questline" in " ".join(exact_result.hit_channels)


def test_quest_projection_can_attach_to_the_legacy_search_build(quest_build) -> None:
    result, detail_repository = quest_build
    with ReadOnlyRepository.open_manifest(RAG_BUILD / "build-manifest.json") as legacy:
        service = SearchService(
            legacy,
            quest_enabled=True,
            quest_search_enabled=True,
            quest_projection_repository=detail_repository,
        )
        response = service.search(SearchRequest("圣人桥", limit=10))

    assert _quest_results(response)
    assert response.query_plan["diagnostics"]["quest_search"]["candidate_count"] == 1


def test_search_service_open_discovers_the_optional_detail_projection(
    quest_build,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    result, _detail_repository = quest_build
    detail_output = result.current_manifest_path.parent
    config_path = tmp_path / "local-full.toml"
    config_path.write_text(
        f"""schema_version = 1
profile = \"local-full\"

[content]
scope = \"local-full\"
allow_proprietary_text = true
source = \"environment\"
root_env = \"ELDEN_RAG_DATA_ROOT\"

[detail]
enabled = true
output_root = \"{detail_output.name}\"

[search]
quest_enabled = true
quest_search_enabled = true
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("ELDEN_RAG_DATA_ROOT", str(REPO_ROOT / "data"))

    service = SearchService.open(
        output_root=REPO_ROOT / "artifacts" / "rag",
        config_path=config_path,
        project_root=detail_output.parent,
    )
    try:
        response = service.search(SearchRequest("圣人桥", limit=10))
        assert _quest_results(response)
        assert service.quest_search_enabled is True
    finally:
        service.close()


def test_quest_search_switch_and_public_boundary(quest_build) -> None:
    result, repository = quest_build
    disabled = SearchService(repository, quest_enabled=True, quest_search_enabled=False)
    response = disabled.search(SearchRequest("圣人桥", limit=10))

    assert not _quest_results(response)
    assert response.query_plan["diagnostics"]["quest_search"] == {
        "enabled": False,
        "candidate_cap": 200,
        "candidate_count": 0,
    }

    with DetailReadOnlyRepository.open_manifest(
        result.build_manifest_path,
        public_only=True,
    ) as public_repository:
        public = SearchService(public_repository, profile=Profile.PUBLIC_DEMO, quest_enabled=True)
        public_result = _quest_results(public.search(SearchRequest("圣人桥", limit=10)))[0]
        assert public_result.source_refs
        assert all('"path"' not in json.dumps(source, ensure_ascii=False) for source in public_result.source_refs)


def test_master_gate_blocks_populated_projection_even_after_attach(quest_build):
    _result, repository = quest_build
    service = SearchService(repository, quest_search_enabled=True)
    service.attach_quest_projection(repository, enabled=True)
    response = service.search(SearchRequest("圣人桥", limit=10))
    assert not _quest_results(response)
    assert response.query_plan["diagnostics"]["quest_search"]["candidate_count"] == 0

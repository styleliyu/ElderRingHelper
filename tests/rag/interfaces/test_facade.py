from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from elden_rag.application import (
    FacadeErrorCode,
    KnowledgeFacade,
    KnowledgeFacadeError,
    SearchRequestInput,
)
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.pagination import encode_cursor, filter_hash
from elden_rag.storage import ReadOnlyRepository
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.cli import main


ROOT = Path(__file__).resolve().parents[3]
ARTIFACTS = ROOT / "artifacts" / "rag"


@pytest.fixture
def facade() -> KnowledgeFacade:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    from elden_rag.application import SearchService

    service = SearchService(repository)
    active = KnowledgeFacade(service)
    try:
        yield active
    finally:
        repository.close()


def test_facade_request_and_search_preserve_existing_contract(
    facade: KnowledgeFacade,
) -> None:
    request = SearchRequest("Ranni", limit_per_group=1)
    expected = facade.search(request)
    actual = facade.search(SearchRequestInput.from_domain(request))

    assert actual.model_dump(mode="json") == expected.model_dump(mode="json")
    assert actual.schema_version == "p1-search-v1"
    assert actual.build_id == facade.build_id
    assert facade.profile == "local-full"


def test_facade_keeps_legacy_unknown_entity_and_exposes_strict_not_found(
    facade: KnowledgeFacade,
) -> None:
    legacy = facade.get_entity("er:missing:1")
    assert legacy.status == "unknown_entity"
    assert legacy.build_id == facade.build_id

    with pytest.raises(KnowledgeFacadeError) as caught:
        facade.get_entry("er:missing:1")

    assert caught.value.code is FacadeErrorCode.NOT_FOUND
    assert caught.value.as_dict()["code"] == "not_found"
    assert "traceback" not in json.dumps(caught.value.as_dict())


def test_facade_maps_invalid_and_stale_cursors_to_stable_business_errors(
    facade: KnowledgeFacade,
) -> None:
    with pytest.raises(KnowledgeFacadeError) as invalid:
        facade.search(SearchRequest("Ranni", cursor="not-json"))
    assert invalid.value.code is FacadeErrorCode.INVALID_REQUEST
    assert invalid.value.transport_code == "invalid_cursor"

    stale = encode_cursor(
        build_id="p1-deadbeefdeadbeef",
        filter_hash_value=filter_hash(SearchRequest("Ranni")),
        group="groups",
    )
    with pytest.raises(KnowledgeFacadeError) as mismatch:
        facade.search(SearchRequest("Ranni", cursor=stale))
    assert mismatch.value.code is FacadeErrorCode.CURSOR_MISMATCH


def test_facade_missing_index_is_safe_and_try_result_is_typed() -> None:
    active = KnowledgeFacade()

    with pytest.raises(KnowledgeFacadeError) as caught:
        active.search("Ranni")
    assert caught.value.code is FacadeErrorCode.INDEX_NOT_READY

    result = active.try_search("Ranni")
    assert result.status == "error"
    assert result.error is not None
    assert result.error.code is FacadeErrorCode.INDEX_NOT_READY
    assert active.diagnostics().status == "not_ready"
    assert active.version_info().build_id is None


def test_rest_can_receive_one_injected_facade_instance(
    facade: KnowledgeFacade,
) -> None:
    app = create_app(facade=facade)
    assert app.state.knowledge_facade is facade

    response = TestClient(app).post(
        "/v1/search", json={"query": "Ranni", "limit_per_group": 1}
    )
    assert response.status_code == 200
    assert response.json()["build_id"] == facade.build_id


def test_cli_entity_command_uses_the_legacy_facade_projection(capsys) -> None:
    assert main(["entity", "er:weapon:9060000"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "found"
    assert payload["entity"]["name_en"] == "Moonveil"

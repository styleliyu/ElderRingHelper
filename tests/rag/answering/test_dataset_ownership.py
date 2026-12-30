from pathlib import Path

import pytest

from elden_rag.answering import AnswerService, FakeProvider
from elden_rag.application import SearchService
from elden_rag.domain.answer import Evidence, EvidenceBundle, EvidenceSourceRef
from elden_rag.retrieval import SearchRequest
from elden_rag.storage import ReadOnlyRepository


@pytest.fixture
def selected():
    root = Path(__file__).resolve().parents[3]
    with ReadOnlyRepository.open_manifest(root / "tests/fixtures/synthetic_release/release-manifest.json") as repository:
        service = SearchService(repository)
        service.serving_dataset_id = "selected-test-dataset"
        chunk = next(row for row in repository.iter_chunks() if row.get("entity_ids"))
        sources = tuple(EvidenceSourceRef(**{key: value for key, value in source.items() if key in EvidenceSourceRef.model_fields}) for source in chunk["sources"])
        item = Evidence(evidence_id=chunk["chunk_id"], chunk_id=chunk["chunk_id"], evidence_type="text", entity_ids=tuple(chunk["entity_ids"]),
                        text=chunk["text"], source_refs=sources, publicly_releasable=False)
        bundle = EvidenceBundle(bundle_id="test-bundle", query="selected source", build_id=repository.build_id, evidence=(item,))
        yield AnswerService(FakeProvider(), search_service=service), bundle


def test_external_bundle_must_use_the_selected_build_and_original_chunk(selected):
    service, bundle = selected
    assert service._prepare_existing_bundle(bundle) is bundle
    with pytest.raises(ValueError, match="another selected dataset"):
        service._prepare_existing_bundle(bundle.model_copy(update={"build_id": "foreign"}))
    changed = bundle.evidence[0].model_copy(update={"text": "a fabricated fact using the same entity/chunk ID"})
    with pytest.raises(ValueError, match="selected source chunk"):
        service._prepare_existing_bundle(bundle.model_copy(update={"evidence": (changed,)}))


@pytest.mark.parametrize("query", ["焰星短刃", "重量小于5且大于8的武器"])
def test_saved_search_response_cannot_be_relabelled_by_another_mount_of_the_same_build(selected, query):
    service, _ = selected
    search = service.search_service
    response = search.search(SearchRequest(query))
    saved = type(response).model_validate_json(response.model_dump_json())
    assert saved.request["dataset_id"] == "selected-test-dataset"
    search.serving_dataset_id = "another-mount"
    with pytest.raises(ValueError, match="another dataset"):
        service.answer_from_search_response(saved)


def test_external_sources_cannot_smuggle_another_dataset_under_a_valid_chunk_id(selected):
    service, bundle = selected
    item = bundle.evidence[0]
    foreign = item.source_refs[0].model_copy(update={"dataset": "foreign"})
    changed = item.model_copy(update={"source_refs": (foreign,)})
    with pytest.raises(ValueError, match="ownership"):
        service._prepare_existing_bundle(bundle.model_copy(update={"evidence": (changed,)}))


@pytest.mark.parametrize("update", [
    {"source_id": "foreign"},
    {"record_ids": ("wrong-record",)},
    {"table": "other-table"},
    {"url": "https://example.invalid/wrong"},
    {"path": "not/the/chunk"},
])
def test_external_source_must_match_the_complete_record_pointer(selected, update):
    service, bundle = selected
    item = bundle.evidence[0]
    reference = item.source_refs[0].model_copy(update=update)
    changed = item.model_copy(update={"source_refs": (reference,)})
    result = service.answer(bundle.model_copy(update={"evidence": (changed,)}))
    assert result.status == "retrieval_error"
    assert result.error.category == "retrieval_invalid"
    assert not result.generation_diagnostics["provider_invoked"]


@pytest.mark.parametrize("update", [
    {"evidence_id": "made-up"},
    {"game_version": "2.5.0"},
    {"data_version": "other"},
])
def test_external_evidence_cannot_relabel_a_selected_chunk(selected, update):
    service, bundle = selected
    changed = bundle.evidence[0].model_copy(update=update)
    result = service.answer(bundle.model_copy(update={"evidence": (changed,)}))
    assert result.status == "retrieval_error"
    assert not result.generation_diagnostics["provider_invoked"]


def test_mixed_build_is_rejected_before_request_or_repository_processing(selected):
    service, bundle = selected
    changed = bundle.evidence[0].model_copy(update={"build_id": "other"})
    mixed = bundle.model_copy(update={"evidence": (changed,)})
    with pytest.raises(ValueError, match="bundle build"):
        service.answer(mixed)
    with pytest.raises(ValueError, match="version"):
        service._prepare_existing_bundle(mixed)


def test_external_evidence_cannot_upgrade_the_visibility_of_a_private_source(selected, monkeypatch):
    service, bundle = selected
    item = bundle.evidence[0]
    repo = service.search_service.repository
    row = {**repo.get_chunk(item.chunk_id), "publicly_releasable": False}
    monkeypatch.setattr(repo, "get_chunk", lambda key: row)
    modified = item.model_copy(update={"publicly_releasable": True})
    result = service.answer(bundle.model_copy(update={"evidence": (modified,)}))
    assert result.status == "retrieval_error"
    assert not result.generation_diagnostics["provider_invoked"]


def test_citation_targets_are_derived_from_the_active_mount_and_cited_entity(selected):
    service, bundle = selected
    item = bundle.evidence[0]
    diagnostics = {"citation_targets": {"fake": {"source": "file://private"}}}
    second = item.model_copy(update={"evidence_id": service.search_service.repository.get_chunk(item.chunk_id)["evidence_id"]})
    result = service.answer(bundle.model_copy(update={"diagnostics": diagnostics, "evidence": (item, second)}))
    assert result.status == "ok"
    assert result.retrieval_diagnostics["dataset_id"] == "selected-test-dataset"
    assert result.retrieval_diagnostics["citation_targets"] == {
        item.evidence_id: {
            "dataset_id": "selected-test-dataset",
            "build_id": bundle.build_id,
            "entity_id": item.entity_ids[0],
            "chunk_id": item.chunk_id,
        }
    }
    assert "file://private" not in result.model_dump_json()


def test_external_bundle_cannot_override_the_active_mount(selected):
    service, bundle = selected
    result = service.answer(bundle.model_copy(update={"diagnostics": {"dataset_id": "foreign"}}))
    assert result.status == "retrieval_error"
    assert result.generation_diagnostics["provider_invoked"] is False

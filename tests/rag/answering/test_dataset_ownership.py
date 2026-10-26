from pathlib import Path

import pytest

from elden_rag.answering import AnswerService, FakeProvider
from elden_rag.application import SearchService
from elden_rag.domain.answer import Evidence, EvidenceBundle, EvidenceSourceRef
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


def test_external_sources_cannot_smuggle_another_dataset_under_a_valid_chunk_id(selected):
    service, bundle = selected
    item = bundle.evidence[0]
    foreign = item.source_refs[0].model_copy(update={"dataset": "foreign"})
    changed = item.model_copy(update={"source_refs": (foreign,)})
    with pytest.raises(ValueError, match="ownership"):
        service._prepare_existing_bundle(bundle.model_copy(update={"evidence": (changed,)}))

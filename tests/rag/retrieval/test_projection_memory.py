"""Detail reads and mmap validation must not create unnecessary corpus copies."""
import hashlib
from pathlib import Path

import numpy as np
import pytest

from elden_rag.application import SearchService
from elden_rag.retrieval import SearchRequest
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.vector_store import _sha256_vectors


@pytest.mark.parametrize("shape", [(0, 4), (1, 4), (2050, 4)])
def test_streamed_digest_keeps_c_order_for_mmap_and_noncontiguous_arrays(tmp_path, shape):
    values = np.arange(shape[0] * shape[1], dtype=np.float32).reshape(shape)
    np.save(tmp_path / "vectors.npy", values)
    for matrix in (values, values[:, ::2], np.load(tmp_path / "vectors.npy", mmap_mode="r")):
        assert _sha256_vectors(matrix) == hashlib.sha256(matrix.tobytes(order="C")).hexdigest()


def test_projection_reads_skip_indexes_but_search_remains_available():
    fixture = Path(__file__).resolve().parents[3] / "tests/fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(fixture) as repository:
        service = SearchService(repository, defer_retrieval=True)
        target = next(repository.iter_entities())["entity_id"]
        assert service.get_entity(target).entity["entity_id"] == target
        assert "planner" not in service.__dict__ and "retrievers" not in service.__dict__
        service.search(SearchRequest("unknown", limit=2))
        assert "planner" in service.__dict__ and "retrievers" in service.__dict__


def test_structured_alias_pass_reuses_identical_mention_keys_and_order():
    fixture = Path(__file__).resolve().parents[3] / "tests/fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(fixture) as repository:
        expected = repository._alias_mention_keys
        del repository.__dict__["_alias_mention_keys"]
        service = SearchService(repository)
        assert repository.__dict__["_alias_mention_keys"] == expected
        alias = next(repository.iter_alias_records())["alias"]
        assert service.planner.plan(alias).normalized_query


def test_existing_entity_pass_prepares_equivalent_name_lookup_without_a_second_scan():
    fixture = Path(__file__).resolve().parents[3] / "tests/fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(fixture) as repository:
        expected = sorted(repository._name_contains_rows)
        del repository.__dict__["_name_contains_rows"]
        SearchService(repository)
        assert sorted(repository.__dict__["_name_contains_rows"]) == expected

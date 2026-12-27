"""Synthetic request isolation, batch and audit checks for local acquisition repairs."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from threading import Barrier

import pytest

from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.evidence_hydrator import EvidenceContract, EvidenceHydrator
from elden_rag.retrieval.fusion import FusedCandidate
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.acquisition_repairs import AcquisitionRepairs
from elden_rag.storage.local_repairs import use_repairs
from elden_rag.storage.relation_reads import RemembranceOffers


pytestmark = pytest.mark.synthetic_contract
FIXTURE = Path(__file__).resolve().parents[3] / "tests/fixtures/synthetic_release/release-manifest.json"
OLD = "demo:acquisition:ember-blade"
NEW = "demo:acquisition:corrected"
SOURCE = "demo:weapon:ember-blade"
TARGET = "demo:shield:tide-shield"


def _plan(repo: ReadOnlyRepository, *, key: str = NEW, region: str = "Test region") -> AcquisitionRepairs:
    original = next(repo.iter_acquisitions())
    assert (original["acquisition_id"], original["entity_id"]) == (OLD, SOURCE)
    updated = dict(deepcopy(original), acquisition_id=key, entity_id=TARGET, region=region, location=None)
    return AcquisitionRepairs({OLD: updated}, frozenset({OLD}), {key: updated}, {TARGET: (updated,)}, {OLD: original})


def test_member_read_works_without_requesting_the_old_member_and_keeps_audit_rows_raw():
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        plan = _plan(repo)
        original = tuple(repo.iter_acquisitions())
        narrow = tuple(repo.iter_retrieval_acquisitions())
        repo.exchange_offers = RemembranceOffers(frozenset({"other:excluded"}), frozenset())
        assert repo.acquisitions_for_entities([SOURCE, TARGET]) == {SOURCE: original, TARGET: ()}
        with use_repairs((repo, plan)):
            assert repo.excluded_acquisition_ids == {OLD, "other:excluded"}
            assert repo.acquisitions_for_entities([SOURCE]) == {SOURCE: ()}
            assert repo.acquisitions_for_entities([TARGET]) == {TARGET: (plan.by_id[NEW],)}
            ids = [SOURCE, *(f"unknown:{i}" for i in range(399)), TARGET, SOURCE, TARGET]
            batch = repo.acquisitions_for_entities(iter(ids))
            assert list(batch) == list(dict.fromkeys(ids))
            assert {eid: rows for eid, rows in batch.items() if rows} == {TARGET: (plan.by_id[NEW],)}
            assert tuple(repo.iter_acquisitions()) == original
            assert tuple(repo.iter_retrieval_acquisitions()) == narrow
        assert repo.excluded_acquisition_ids == {"other:excluded"}
        assert repo.acquisitions_for_entities([SOURCE, TARGET]) == {SOURCE: original, TARGET: ()}


def test_evidence_lookup_uses_exact_ids_and_returns_independent_decoded_rows():
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        plan = _plan(repo)
        expected = {"evidence_type": "acquisition", **deepcopy(plan.by_id[NEW])}
        chunk = next(repo.iter_chunks())["evidence_id"]
        ids = [chunk, OLD, *(f"missing:{i}" for i in range(400)), NEW, chunk, NEW]
        original = repo.get_evidence(OLD)
        assert original and repo.get_evidence(NEW) is None
        with use_repairs((repo, plan)):
            assert repo.get_evidence(OLD) is None
            point = repo.get_evidence(NEW)
            assert point == expected
            point["source_refs"][0]["source_id"] = "detached"
            trace = []
            repo._connection.set_trace_callback(trace.append)
            try:
                batch = repo.get_evidence_many(iter(ids))
            finally:
                repo._connection.set_trace_callback(None)
            assert list(batch) == [chunk, NEW]
            assert batch[chunk] == repo.get_evidence(chunk)
            assert batch[NEW] == expected
            assert len(trace) <= 10
            assert 1 <= sum("acquisitions" in sql for sql in trace) <= 2
            batch[NEW]["source_refs"].clear()
            repo.acquisitions_for_entities([TARGET])[TARGET][0]["source_tags"].clear()
            assert repo.get_evidence(NEW) == expected
        assert repo.get_evidence_many([OLD, NEW]) == {OLD: original}


def test_chunk_evidence_keeps_precedence_over_an_acquisition_id():
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        chunk = next(repo.iter_chunks())
        for key in (chunk["evidence_id"], chunk["chunk_id"]):
            with use_repairs((repo, _plan(repo, key=key))):
                expected = {"evidence_type": "chunk", **chunk}
                assert repo.get_evidence(key) == expected
                assert repo.get_evidence_many([OLD, key]) == {key: expected}


def test_existing_exclusion_applies_to_the_replacement_without_restoring_the_wrong_owner():
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        repo.exchange_offers = RemembranceOffers(frozenset({NEW}), frozenset())
        with use_repairs((repo, _plan(repo))):
            assert repo.excluded_acquisition_ids == {OLD, NEW}
            assert repo.get_evidence(OLD) is None and repo.get_evidence(NEW) is None
            assert repo.get_evidence_many([OLD, NEW]) == {}
            assert repo.acquisitions_for_entities([TARGET, SOURCE]) == {TARGET: (), SOURCE: ()}
        assert repo.get_evidence(OLD)


def test_revision_and_members_follow_nested_bindings_and_exact_repository_instances():
    with (
        ReadOnlyRepository.open_manifest(FIXTURE) as repo,
        ReadOnlyRepository.open_manifest(FIXTURE) as other,
        ReadOnlyRepository.open_manifest(FIXTURE, public_only=True) as public,
    ):
        plan = _plan(repo)
        assert not repo.acquisition_revision
        with use_repairs((repo, plan), (public, plan)):
            revision = repo.acquisition_revision
            assert revision and repo.acquisition_repairs is plan
            for reader in (other, public):
                assert not reader.acquisition_revision and reader.acquisition_repairs is None
                assert reader.get_evidence(NEW) is None
                assert tuple(reader.get_evidence_many([OLD, NEW])) == (OLD,)
                assert reader.acquisitions_for_entities([TARGET]) == {TARGET: ()}
            with use_repairs((repo, _plan(repo, region="Another region"))):
                assert repo.acquisition_revision and repo.acquisition_revision != revision
                assert repo.get_evidence(NEW)["region"] == "Another region"
            assert repo.acquisition_revision == revision
            assert repo.get_evidence(NEW)["region"] == "Test region"
        assert not repo.acquisition_revision and repo.acquisition_repairs is None


def test_simultaneous_reads_do_not_share_local_visibility():
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        plan = _plan(repo)
        barrier = Barrier(2, timeout=5)

        def read(*pairs):
            with use_repairs(*pairs):
                barrier.wait()
                resolved = tuple(repo.get_evidence_many([OLD, NEW]))
                owners = tuple(k for k, rows in repo.acquisitions_for_entities([SOURCE, TARGET]).items() if rows)
                barrier.wait()
                return resolved, owners, bool(repo.acquisition_revision)

        with ThreadPoolExecutor(max_workers=2) as pool:
            local, unbound = pool.submit(read, (repo, plan)), pool.submit(read)
            assert local.result() == ((NEW,), (TARGET,), True)
            assert unbound.result() == ((OLD,), (SOURCE,), False)


@pytest.mark.parametrize("local_first", [False, True])
def test_cached_supplemental_evidence_follows_request_scope_for_identical_candidates(local_first):
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        hydrator = EvidenceHydrator(repo)
        plan = _plan(repo)
        request = SearchRequest("where")
        contract = EvidenceContract("acquisition", ("acquisition",))
        candidates = tuple(
            FusedCandidate(entity_id=eid, build_id=repo.build_id, score=1, channels=("bm25",),
                           matched_fields=("name",), evidence_ids=())
            for eid in (SOURCE, TARGET)
        )
        for local in (local_first, not local_first, local_first, not local_first):
            pairs = ((repo, plan),) if local else ()
            with use_repairs(*pairs):
                result = hydrator.hydrate(request, candidates, contract=contract)
                owner, evidence = (TARGET, NEW) if local else (SOURCE, OLD)
                assert [(hit.entity_id, hit.evidence_ids) for hit in result.candidates] == [(owner, (evidence,))]

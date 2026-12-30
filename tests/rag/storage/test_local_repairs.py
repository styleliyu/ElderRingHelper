"""Read-boundary regressions for the two mounted local acquisition layers."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import stat
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.application.search_service import SearchService
from elden_rag.retrieval.evidence_hydrator import EvidenceContract, EvidenceHydrator
from elden_rag.storage.acquisition_repairs import AcquisitionRepairs
from elden_rag.storage.local_repairs import LocalRepairPair, active_repairs, repair_revision, use_repairs
from elden_rag.storage.overlay import file_identity


class _Repo(SimpleNamespace):
    acquisition_revision = property(repair_revision)


def test_proof_paths_recheck_parents_per_request_and_each_file_per_pass(tmp_path, monkeypatch):
    from elden_rag.storage import acquisition_labels, acquisition_repairs, chest_proof, dialogue_proof, npc_drop_proof
    from elden_rag.storage.local_repairs import _method_inputs

    parent = tmp_path.resolve()
    first, second = parent / "lots.tsv", parent / "names.json"
    first.write_bytes(b"A")
    monkeypatch.setattr(acquisition_labels, "LABELS", second)
    monkeypatch.setattr(chest_proof, "chest_inputs", lambda: (first, second))
    monkeypatch.setattr(dialogue_proof, "dialogue_inputs", lambda: (first,))
    monkeypatch.setattr(npc_drop_proof, "drop_inputs", lambda: ())
    monkeypatch.setattr(acquisition_repairs, "merchant_inputs", lambda: ())
    resolve = Path.resolve
    calls = []
    moved = False

    def resolve_parent(path, strict=False):
        calls.append((path, strict))
        return parent.parent if moved else resolve(path, strict=strict)

    monkeypatch.setattr(Path, "resolve", resolve_parent)
    before = dict(_method_inputs())
    assert before[first] and before[second] is None
    assert calls == [(parent, True)]
    second.write_bytes(b"B")
    first.write_bytes(b"AA")
    after = dict(_method_inputs())
    assert calls == [(parent, True)] * 2
    assert after[first] != before[first] and after[second]
    moved = True
    assert dict(_method_inputs()) == {first: None, second: None}


@pytest.mark.parametrize("mode,attrs", [(stat.S_IFLNK, 0), (stat.S_IFDIR, 0),
                                        (stat.S_IFREG, stat.FILE_ATTRIBUTE_REPARSE_POINT)])
def test_checked_parent_does_not_allow_indirect_or_nonfile_proofs(tmp_path, monkeypatch, mode, attrs):
    from elden_rag.storage.world_graces import _stamp

    path = tmp_path.resolve() / "proof.tsv"
    path.write_bytes(b"local")
    monkeypatch.setattr(Path, "lstat", lambda self: SimpleNamespace(st_mode=mode, st_file_attributes=attrs))
    with pytest.raises(ValueError):
        _stamp(path, {path.parent})


def _repo(build_id="rag"):
    return _Repo(build_id=build_id, public_only=False, _closed=False, verified_database_identity=(1, 2, 3, 4))


def _plan(layer="rag", *, excluded=("old",), **fields):
    row = {"entity_id": "sword", "acquisition_id": "new", "build_id": layer, **fields}
    return AcquisitionRepairs({"old": row}, frozenset(excluded), {"new": row}, {"sword": (row,)}, {})


def _mock_plans(monkeypatch, *values):
    load = Mock(side_effect=values)
    monkeypatch.setattr("elden_rag.storage.acquisition_repairs.acquisition_repairs", load)
    return load


def test_local_context_is_scoped_to_repository_identity_and_restored_on_failure():
    repo, detail = _repo(), _repo("detail")
    a, b = _plan(), _plan("detail")
    with use_repairs((repo, a), (detail, b)):
        assert active_repairs(repo) is a and active_repairs(detail) is b
        assert active_repairs(_repo()) is None
        with pytest.raises(RuntimeError), use_repairs((detail, b)):
            assert active_repairs(repo) is None
            raise RuntimeError("aborted")
        assert active_repairs(repo) is a
        with ThreadPoolExecutor(max_workers=1) as executor:
            assert executor.submit(active_repairs, repo).result() is None
    assert active_repairs(repo) is active_repairs(detail) is None


def test_concurrent_local_and_unbound_readers_do_not_share_repair_context():
    repo = _repo()
    plan = _plan()

    async def run():
        started, release = asyncio.Event(), asyncio.Event()

        async def local():
            with use_repairs((repo, plan)):
                started.set()
                try:
                    await release.wait()
                finally:
                    assert active_repairs(repo) is plan

        task = asyncio.create_task(local())
        await started.wait()
        assert active_repairs(repo) is None
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert repair_revision(repo) == ""

    asyncio.run(run())


def test_agreeing_layers_load_only_once_and_each_keeps_its_own_build(monkeypatch):
    search, detail = _repo(), _repo("detail")
    left, right = _plan(), _plan("detail")
    load = _mock_plans(monkeypatch, left, right)
    pair = LocalRepairPair(search, detail)
    with use_repairs((search, pair), (detail, pair)):
        assert active_repairs(search) is left and active_repairs(detail) is right
        assert repair_revision(search) == repair_revision(detail) != ""
        assert pair.for_repository(_repo()) is None
        detail.public_only = True
        assert active_repairs(search) is active_repairs(detail) is None
        assert not repair_revision(search)
        detail.public_only = False
        search._closed = True
        assert active_repairs(search) is active_repairs(detail) is None
    assert load.call_count == 2


@pytest.mark.parametrize("other", [
    None, _plan("detail", excluded=()), _plan("detail", location="changed"),
    _plan("detail", sources=[{"permitted": False}]), _plan("detail", acquisition_type="merchant"),
    RuntimeError("unavailable"),
])
def test_mismatched_or_incomplete_layers_do_not_repeatedly_load_per_row(monkeypatch, other):
    search, detail = _repo(), _repo("detail")
    load = _mock_plans(monkeypatch, _plan(), other)
    pair = LocalRepairPair(search, detail)
    for _ in range(3):
        with use_repairs((search, pair), (detail, pair)):
            assert active_repairs(search) is active_repairs(detail) is None
            assert not repair_revision(search) and not repair_revision(detail)
    assert load.call_count == 2


def test_replacing_either_mount_invalidates_a_cached_pair(tmp_path, monkeypatch):
    search, detail = _repo(), _repo("detail")
    for repo in (search, detail):
        repo.database_path = tmp_path / repo.build_id
        repo.database_path.write_bytes(b"first")
        repo.verified_database_identity = file_identity(repo.database_path)
    pair = LocalRepairPair(search, detail)
    _mock_plans(monkeypatch, _plan(), _plan("detail"))
    assert pair.still_mounted() and pair.for_repository(search) is not None
    detail.database_path.write_bytes(b"second")
    assert not pair.still_mounted()
    detail.verified_database_identity = file_identity(detail.database_path)
    assert not pair.still_mounted()
    assert LocalRepairPair(search, detail).still_mounted()
    search.database_path.unlink()
    assert not LocalRepairPair(search, detail).still_mounted()


def test_evidence_change_during_load_invalidates_both_layers_until_next_request(monkeypatch):
    search, detail = _repo(), _repo("detail")
    left, right = _plan(), _plan("detail")
    pair = LocalRepairPair(search, detail)
    _mock_plans(monkeypatch, left, right, left, right)
    versions = Mock(side_effect=[("before",)] + [("after",)] * 4)
    monkeypatch.setattr("elden_rag.storage.local_repairs._method_inputs", versions)
    assert pair.for_repository(search) is None
    assert pair.for_repository(detail) is None
    fresh = pair.for_request()
    assert fresh is not pair and fresh.for_repository(search) is left
    assert fresh.for_repository(detail) is right and fresh.revision and not pair.revision


def test_search_cursors_and_evidence_cache_partition_revisions():
    repo = _repo()
    hydrator = EvidenceHydrator(repo)
    contract = EvidenceContract("acquisition", ("acquisition",))

    def keys():
        return (service._results_version(), hydrator._cache_key(None, "sword", contract))

    with SearchService(repo, quest_projection_repository=_repo("detail"), defer_retrieval=True) as service:
        service.serving_dataset_id = "eldenring"
        plain = keys()
        versions = [plain]
        for plan in (_plan(), _plan("new-build"), _plan(excluded=()), _plan(sources=["extra"]), _plan(region="another")):
            with use_repairs((repo, plan)):
                versions.append(keys())
            assert plain == keys()
        for column in zip(*versions, strict=True):
            assert len(set(column)) == len(versions)
        with use_repairs((repo, _plan())):
            assert keys() == versions[1]

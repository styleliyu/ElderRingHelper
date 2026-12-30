from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.application import search_service
from elden_rag.application.search_resources import SearchResources
from elden_rag.config import Profile
from elden_rag.retrieval import SearchRequest
from elden_rag.storage import ReadOnlyRepository


class DeferredService(search_service.SearchService):
    def __init__(self, repository, **kwargs):
        super().__init__(repository, defer_retrieval=True, **kwargs)


def fake_resources(monkeypatch):
    store, adapter = Mock(), Mock()
    detail = SimpleNamespace(close=Mock(), quest_search_enabled=False)
    resources = SearchResources(
        repository=SimpleNamespace(close=Mock()), quest_projection_repository=detail,
        profile=Profile.LOCAL_FULL, player_results_enabled=True, quest_enabled=True,
        quest_search_enabled=False, hybrid_engine=None,
        vector_retriever=SimpleNamespace(store=store, adapter=adapter),
    )

    @contextmanager
    def mounted(**kwargs):
        yield resources

    monkeypatch.setattr(search_service, "open_search_resources", mounted)
    return resources


@pytest.mark.parametrize("injected", [False, True])
def test_opened_search_resources_close_once_even_if_a_store_fails(monkeypatch, injected):
    owned = fake_resources(monkeypatch)
    vector = owned.vector_retriever
    vector.store.close.side_effect = RuntimeError("close failed")
    service = DeferredService.open(embedding_adapter=vector.adapter if injected else None)
    assert service.quest_projection_repository is owned.quest_projection_repository
    with pytest.raises(RuntimeError, match="close failed"):
        service.close()
    service.close()
    owned.repository.close.assert_called_once_with()
    owned.quest_projection_repository.close.assert_called_once_with()
    vector.store.close.assert_called_once_with()
    assert vector.adapter.close.call_count == (0 if injected else 1)


def test_direct_constructor_does_not_close_borrowed_resources(monkeypatch):
    borrowed = fake_resources(monkeypatch)
    service = DeferredService(
        borrowed.repository, vector_retriever=borrowed.vector_retriever,
        quest_projection_repository=borrowed.quest_projection_repository,
    )
    service.close()
    for item in (
        borrowed.repository, borrowed.quest_projection_repository,
        borrowed.vector_retriever.store, borrowed.vector_retriever.adapter,
    ):
        item.close.assert_not_called()


class _Cancelled(BaseException):
    pass


@pytest.mark.parametrize("fault", [OSError("cache"), _Cancelled("cache")])
@pytest.mark.parametrize("injected", [False, True])
def test_failed_cache_clear_still_closes_every_owned_reader(monkeypatch, fault, injected):
    resources = fake_resources(monkeypatch)
    vector = resources.vector_retriever
    service = DeferredService.open(embedding_adapter=vector.adapter if injected else None)
    service.search_results.clear = Mock(side_effect=[fault, None])
    with pytest.raises(type(fault)) as caught:
        service.close()
    assert caught.value is fault and fault.__cause__ is None
    assert service.vector_retriever is None
    for owner in (vector.store, resources.repository, resources.quest_projection_repository):
        owner.close.assert_called_once_with()
    service.close()
    for owner in (vector.store, resources.repository, resources.quest_projection_repository):
        owner.close.assert_called_once_with()
    assert vector.adapter.close.call_count == (0 if injected else 1)


@pytest.mark.parametrize("cache_failure", [False, True])
def test_multiple_close_errors_preserve_the_first_error_its_cause_and_every_other_failure(monkeypatch, cache_failure):
    resources = fake_resources(monkeypatch)
    service = DeferredService.open()
    vector = resources.vector_retriever
    owners = (vector.store, vector.adapter, resources.repository, resources.quest_projection_repository)
    errors = [OSError("store"), _Cancelled("adapter"), ValueError("repository"), OSError("detail")]
    for owner, error in zip(owners, errors, strict=True):
        owner.close.side_effect = error
    if cache_failure:
        errors.insert(0, RuntimeError("cache"))
        service.search_results.clear = Mock(side_effect=[errors[0], None])
    prior = LookupError("nested failure")
    errors[0].__cause__ = prior
    with pytest.raises(type(errors[0])) as caught:
        service.close()
    assert caught.value is errors[0]
    assert isinstance(caught.value.__cause__, BaseExceptionGroup)
    assert caught.value.__cause__.exceptions == (prior, *errors[1:])
    service.close()
    for owner in owners:
        owner.close.assert_called_once_with()


def test_failed_store_lookup_does_not_skip_other_owned_resources(monkeypatch):
    resources = fake_resources(monkeypatch)
    service = DeferredService.open()
    adapter = resources.vector_retriever.adapter

    class UnavailableStore:
        @property
        def store(self):
            raise OSError("cannot access store")

    service.vector_retriever = UnavailableStore()
    service.vector_retriever.adapter = adapter
    with pytest.raises(OSError, match="cannot access store"):
        service.close()
    for owner in (adapter, resources.repository, resources.quest_projection_repository):
        owner.close.assert_called_once_with()


def test_projection_alias_is_not_closed_twice_or_on_behalf_of_a_borrower():
    repository = SimpleNamespace(close=Mock())
    for owns_repository in (False, True):
        service = DeferredService(
            repository, owns_repository=owns_repository, quest_projection_repository=repository,
            owns_quest_projection_repository=owns_repository,
        )
        service.close()
        service.close()
        assert repository.close.call_count == int(owns_repository)


@pytest.mark.parametrize("owned", [False, True])
@pytest.mark.parametrize("target", ["distinct", "same", "main", "unchanged"])
@pytest.mark.parametrize("enabled", [None, False, True])
def test_temporary_projection_restores_ownership_and_raw_gate(owned, target, enabled):
    main = SimpleNamespace(close=Mock())
    original = SimpleNamespace(close=Mock())
    other = SimpleNamespace(close=Mock(), quest_search_enabled=False)
    service = DeferredService(
        main, quest_enabled=False, quest_search_enabled=True, quest_projection_repository=original,
        owns_quest_projection_repository=owned,
    )
    candidate = {"distinct": other, "same": original, "main": main, "unchanged": None}[target]
    with service.temporary_quest_projection(candidate, enabled=enabled) as result:
        assert result is None
        assert service.quest_projection_repository is (original if candidate is None else candidate)
        assert service._owns_quest_projection_repository is (owned if candidate is None else False)
        assert service._quest_search_enabled is (True if enabled is None else enabled)
        assert not service.quest_search_enabled and not service.quest_enabled
        original.close.assert_not_called()
    assert service.quest_projection_repository is original
    assert service._owns_quest_projection_repository is owned
    assert service._quest_search_enabled and not service.quest_search_enabled
    original.close.assert_not_called()
    service.close()
    assert original.close.call_count == int(owned)
    main.close.assert_not_called()
    other.close.assert_not_called()


def test_nested_projection_unwinds_before_mount_closes_on_cancellation(monkeypatch):
    resources = fake_resources(monkeypatch)
    original = resources.quest_projection_repository
    service = DeferredService.open()
    outer, inner = SimpleNamespace(close=Mock()), SimpleNamespace(close=Mock())
    seen = []

    def release(reader):
        seen.append((service.quest_projection_repository, service._owns_quest_projection_repository,
                     service._quest_search_enabled))
        reader.close()

    cancel = _Cancelled("startup failed")
    with pytest.raises(_Cancelled) as caught, ExitStack() as parent:
        parent.callback(release, outer)
        parent.enter_context(service.temporary_quest_projection(outer, enabled=True))
        with ExitStack() as child:
            child.callback(release, inner)
            child.enter_context(service.temporary_quest_projection(inner, enabled=False))
            assert service.quest_projection_repository is inner
            assert not service.quest_search_enabled
            raise cancel
    assert caught.value is cancel
    assert seen == [(outer, False, True), (original, True, False)]
    original.close.assert_not_called()
    service.close()
    for reader in (inner, outer, original, resources.repository):
        reader.close.assert_called_once_with()


def test_search_returns_to_original_projection_after_borrower_exits():
    def projection():
        return SimpleNamespace(
            public_only=False, search_quest_projection=Mock(return_value=()),
            get_entities_many=Mock(return_value={}), close=Mock(),
        )

    original, borrowed = projection(), projection()
    manifest = Path(__file__).resolve().parents[3] / "tests/fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(manifest) as main, search_service.SearchService(
        main, quest_enabled=True, quest_search_enabled=True, quest_projection_repository=original,
    ) as service:
        with service.temporary_quest_projection(borrowed):
            service.search(SearchRequest("Ranni"))
            original.search_quest_projection.assert_not_called()
            assert borrowed.search_quest_projection.called
        borrowed.search_quest_projection.side_effect = AssertionError("reader already closed")
        service.search(SearchRequest("Ranni"))
        assert original.search_quest_projection.called
    borrowed.close.assert_not_called()
    original.close.assert_not_called()


@pytest.mark.parametrize("failure_type", [KeyboardInterrupt, SystemExit, RuntimeError])
@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_vector_open_interruption_closes_only_the_unadopted_store(failure_type, cleanup_fails):
    from elden_rag.retrieval.vector import VectorRetriever

    repository, adapter = Mock(), Mock()
    store = Mock()
    failure = failure_type("before binding")
    store.manifest.get.side_effect = failure
    cleanup = OSError("cleanup")
    if cleanup_fails:
        store.close.side_effect = cleanup
    opener = Mock(return_value=store)
    with pytest.raises(failure_type) as caught:
        VectorRetriever.open(repository, manifest_path="unused", adapter=adapter, store_opener=opener)
    assert caught.value is failure
    assert caught.value.__cause__ is (cleanup if cleanup_fails else None)
    opener.assert_called_once_with("unused", mount_context=None)
    store.close.assert_called_once_with()
    repository.close.assert_not_called()
    adapter.close.assert_not_called()

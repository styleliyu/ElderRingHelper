from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.application import search_service
from elden_rag.application.search_resources import SearchResources
from elden_rag.config import Profile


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

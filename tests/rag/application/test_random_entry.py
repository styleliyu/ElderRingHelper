from pathlib import Path
import sqlite3
import threading
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from elden_rag.application import KnowledgeFacade, SearchService
from elden_rag.application.random_entry_service import RandomEntryRequest, RandomEntryService
from elden_rag.interfaces.api import create_app
from elden_rag.storage import CraftingSQLiteBuilder, DetailReadOnlyRepository, RepositoryVersionError
from elden_rag.storage import ReadOnlyRepository


@pytest.fixture(scope="module")
def repository(tmp_path_factory):
    result = CraftingSQLiteBuilder(output_root=tmp_path_factory.mktemp("random")).build()
    repo = DetailReadOnlyRepository.open_current(result.current_manifest_path.parent)
    yield repo
    repo.close()


def test_complete_catalogue_and_read_only(repository):
    ids = repository.random_entry_candidates()
    assert set(ids) == {row["entity_id"] for row in repository.iter_entities()}
    assert len(ids) > 100
    assert len(ids) == len(set(ids))
    service = RandomEntryService(repository, choose=lambda candidates: candidates[-1])
    assert service.select(RandomEntryRequest()).entity_id == ids[-1]
    assert repository._connection.execute("PRAGMA query_only").fetchone()[0] == 1


@pytest.mark.parametrize("scope", ["all", "base", "dlc"])
def test_filters_exclusion_and_public(repository, scope):
    public = DetailReadOnlyRepository(repository.database_path,
                                     manifest_path=repository.manifest_path, public_only=True)
    try:
        expected = {row["entity_id"] for row in public.iter_entities()
                    if row["entity_type"] == "weapon"
                    and (scope == "all" or bool(row["is_dlc"]) == (scope == "dlc"))}
        excluded = next(iter(expected), "absent")
        assert set(public.random_entry_candidates(entity_type="weapon", scope=scope,
                   exclude_entity_id=excluded)) == expected - {excluded}
        assert set(repository.random_entry_candidates(public_only=True)) == {
            row["entity_id"] for row in public.iter_entities()}
    finally:
        public.close()


def test_empty_single_and_missing_candidate():
    repo = Mock(build_id="test")
    repo.random_entry_candidates.return_value = ()
    choose = Mock(return_value="only")
    service = RandomEntryService(repo, choose=choose)
    assert service.select(RandomEntryRequest()).status == "empty"
    choose.assert_not_called()
    repo.get_entity.assert_not_called()
    repo.random_entry_candidates.return_value = ("only",)
    repo.get_entity.return_value = {"entity_id": "only"}
    assert service.select(RandomEntryRequest()).entity_id == "only"
    repo.get_entity.return_value = None
    with pytest.raises(RepositoryVersionError):
        service.select(RandomEntryRequest())
    assert choose.call_count == 2
    assert repo.get_entity.call_count == 2


def test_single_entity_exclusion_returns_empty():
    repo = ReadOnlyRepository.__new__(ReadOnlyRepository)
    repo.public_only = False
    repo._current_manifest = {"active_build_id": "test"}
    repo._connection = sqlite3.connect(":memory:")
    repo._conn_lock = threading.Lock()
    repo._conn_tls = threading.local()
    repo._closed = False
    repo._extra_connections = []
    repo._serving_reads = None
    try:
        repo._connection.execute("CREATE TABLE entities (entity_id TEXT, build_id TEXT)")
        repo._connection.execute("INSERT INTO entities VALUES ('only', 'test')")
        result = RandomEntryService(repo).select(RandomEntryRequest(exclude_entity_id="only"))
        assert result.status == "empty" and result.entity_id is None
    finally:
        repo.close()


def test_changed_build_and_database_error_are_unavailable():
    repo = Mock(build_id="before")
    repo.random_entry_candidates.return_value = ("only",)
    def change_build(entity_id):
        repo.build_id = "after"
        return {"entity_id": entity_id}
    repo.get_entity.side_effect = change_build
    with pytest.raises(RepositoryVersionError, match="build changed"):
        RandomEntryService(repo).select(RandomEntryRequest())
    repo.random_entry_candidates.side_effect = sqlite3.OperationalError("closed database")
    with pytest.raises(RepositoryVersionError, match="unavailable"):
        RandomEntryService(repo).select(RandomEntryRequest())


def test_api_status_binding_and_route_precedence(repository):
    facade = KnowledgeFacade(SearchService(repository))
    with TestClient(create_app(facade=facade, mcp_enabled=False)) as client:
        result = client.get("/v1/entities/random")
        assert result.status_code == 200
        assert result.headers["cache-control"] == "no-store"
        value = result.json()
        assert value["status"] == "found"
        detail = client.get(f'/v1/entries/{value["entity_id"]}/detail')
        assert detail.status_code == 200
        assert detail.json()["build_id"] == value["build_id"] == repository.build_id
        assert client.get("/v1/entities/random?type=invalid").status_code == 422
        assert client.get("/v1/entities/random?scope=invalid").status_code == 422
        assert client.get("/v1/entities/random?exclude_entity_id=").status_code == 422
    with TestClient(create_app(facade=facade, mcp_enabled=False, random_enabled=False)) as client:
        disabled = client.get("/v1/entities/random")
        assert disabled.status_code == 404
        assert disabled.headers["cache-control"] == "no-store"
        assert client.get("/v1/diagnostics").json()["capabilities"]["random_entry"] is False


def test_public_api_only_selects_accessible_ids(repository):
    public = DetailReadOnlyRepository(repository.database_path,
                                     manifest_path=repository.manifest_path, public_only=True)
    try:
        with TestClient(create_app(SearchService(public), mcp_enabled=False)) as client:
            response = client.get("/v1/entities/random?type=weapon&scope=dlc")
            assert response.status_code == 200
            value = response.json()
            if value["status"] == "found":
                entity = public.get_entity(value["entity_id"])
                assert entity["entity_type"] == "weapon" and entity["is_dlc"]
                assert client.get(f'/v1/entries/{value["entity_id"]}/detail').status_code == 200
    finally:
        public.close()


def test_unavailable_build(tmp_path: Path):
    with TestClient(create_app(output_root=tmp_path, mcp_enabled=False,
                               detail_enabled=True)) as client:
        assert client.get("/v1/entities/random").status_code == 503


def test_missing_configured_detail_never_falls_back_to_search(repository, tmp_path: Path):
    with TestClient(create_app(
        SearchService(repository), config_path=Path("config/rag/local-full.toml"),
        project_root=tmp_path, mcp_enabled=False,
    )) as client:
        response = client.get("/v1/entities/random")
        assert response.status_code == 503
        assert response.headers["cache-control"] == "no-store"
        assert str(tmp_path) not in response.text
        assert client.get("/v1/diagnostics").json()["capabilities"]["random_entry"] is False

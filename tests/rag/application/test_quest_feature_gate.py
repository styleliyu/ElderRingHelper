from pathlib import Path
import shutil
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.application import SearchService
from elden_rag.answering import AnswerService
from elden_rag.retrieval import SearchRequest
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def runtime_index(tmp_path):
    output = tmp_path / "rag"
    shutil.copytree(ROOT / "tests/fixtures/synthetic_release", output)
    shutil.copyfile(output / "release-manifest.json", output / "current-manifest.json")
    return output


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("attach", [False, True])
def test_master_gate_controls_projection_and_answer_retrieval(enabled, attach):
    projection = SimpleNamespace(
        public_only=False,
        quest_search_enabled=True,
        search_quest_projection=Mock(return_value=()),
        get_entities_many=Mock(return_value={}),
    )
    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repository:
        service = SearchService(
            repository,
            quest_enabled=enabled,
            quest_search_enabled=True,
            quest_projection_repository=None if attach else projection,
        )
        if attach:
            service.attach_quest_projection(projection, enabled=True)
            # Reattaching the same repository must obey the master gate too.
            service.attach_quest_projection(projection, enabled=True)
        response = service.search(SearchRequest("Ranni"))
        assert response.query_plan["diagnostics"]["quest_search"]["enabled"] is enabled
        assert projection.search_quest_projection.called is enabled
        projection.search_quest_projection.reset_mock()
        AnswerService(search_service=service).answer("Ranni")
        assert projection.search_quest_projection.called is enabled


def test_direct_service_defaults_to_off_even_when_projection_requests_enable():
    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repository:
        service = SearchService(repository, quest_search_enabled=True)
        assert service.quest_enabled is False
        assert service.quest_search_enabled is False


def test_open_reads_explicit_master_switch(tmp_path, monkeypatch, runtime_index):
    monkeypatch.setenv("ELDEN_RAG_DATA_ROOT", str(tmp_path))
    source = (ROOT / "tests/fixtures/runtime.toml").read_text(encoding="utf-8")
    config = tmp_path / "local-full.toml"
    config.write_text(source.replace("quest_enabled = false", "quest_enabled = true"), encoding="utf-8")
    with SearchService.open(config_path=config, project_root=ROOT, output_root=runtime_index) as service:
        assert service.quest_enabled is True
        assert service.quest_search_enabled is True


def test_runtime_config_disables_an_injected_enabled_service(tmp_path, monkeypatch, runtime_index):
    monkeypatch.setenv("ELDEN_RAG_DATA_ROOT", str(tmp_path))
    from fastapi.testclient import TestClient
    from elden_rag.interfaces.api import create_app

    with SearchService.open(config_path=ROOT / "tests/fixtures/runtime.toml", project_root=ROOT, output_root=runtime_index, quest_enabled=True) as service:
        assert service.quest_enabled is True
        with TestClient(create_app(service, config_path=ROOT / "tests/fixtures/runtime.toml", project_root=ROOT, mcp_enabled=False)) as client:
            response = client.get("/v1/health")
            assert response.status_code == 200
            assert service.quest_enabled is False
            assert service.quest_search_enabled is False

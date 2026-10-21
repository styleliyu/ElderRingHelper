from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from elden_rag.application import SearchService
from elden_rag.config import ConfigurationError, Profile, load_config
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("player", [False, True])
@pytest.mark.parametrize("master", [False, True])
@pytest.mark.parametrize("detail", [False, True])
def test_player_capability_requires_independent_and_master_and_detail_gates(tmp_path, player, master, detail):
    source = (ROOT / "tests/fixtures/runtime.toml").read_text(encoding="utf-8")
    config = tmp_path / "public.toml"
    config.write_text(
        source.replace("quest_enabled = false", f"quest_enabled = {str(master).lower()}")
        .replace("[ui]", f"[ui]\nquest_player_enabled = {str(player).lower()}"), encoding="utf-8",
    )
    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json", public_only=True) as repository:
        service = SearchService(repository, profile=Profile.LOCAL_FULL)
        with TestClient(create_app(service, config_path=config, project_root=ROOT, detail_enabled=detail, mcp_enabled=False)) as client:
            diagnostic = client.get("/v1/diagnostics")
            assert diagnostic.status_code == 200
            assert diagnostic.json()["capabilities"]["quest_player_enabled"] is (player and master and detail)
            assert service.quest_enabled is master
            assert client.post("/v1/quest-progress", json={"stage": "completed"}).status_code == 404


@pytest.mark.parametrize("value", ['"true"', "1", "[]"])
def test_player_switch_is_strict_boolean(tmp_path, value):
    source = (ROOT / "tests/fixtures/runtime.toml").read_text(encoding="utf-8")
    config = tmp_path / "bad.toml"
    config.write_text(source.replace("[ui]", f"[ui]\nquest_player_enabled = {value}\n"), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="ui.quest_player_enabled"):
        load_config(config)


def test_player_is_enabled_only_in_authorized_local_profile(tmp_path):
    assert load_config(ROOT / "tests/fixtures/runtime.toml").ui.quest_player_enabled is False
    assert load_config(ROOT / "config/rag/local-full.toml").ui.quest_player_enabled is True
    legacy = tmp_path / 'legacy.toml'
    legacy.write_text((ROOT / 'config/rag/local-full.toml').read_text(encoding='utf-8').replace('quest_player_enabled = true', ''), encoding='utf-8')
    assert load_config(legacy).ui.quest_player_enabled is False

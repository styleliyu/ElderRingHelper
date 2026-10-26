import copy
import importlib.util
import json
from pathlib import Path

import pytest


SPEC = importlib.util.spec_from_file_location(
    "deployment_state", Path(__file__).resolve().parents[1] / "scripts/deployment_state.py"
)
state = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(state)


def test_source_deploy_preserves_explicit_private_quest_gate(tmp_path):
    saved = tmp_path / "snapshot/config"
    saved.mkdir(parents=True)
    (saved / "local-full.toml").write_text("[search]\nquest_enabled = true\n", encoding="utf-8")
    current = tmp_path / "local-full.toml"
    current.write_text("[search]\nquest_enabled = false\nquest_search_enabled = true\n", encoding="utf-8")
    state.carry_quest_gate(saved.parent, current)
    assert current.read_text(encoding="utf-8") == "[search]\nquest_enabled = true\nquest_search_enabled = true\n"


@pytest.fixture
def runtime(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    (config / "local-full.toml").write_text("quest_enabled = false\n")
    volumes = [{"type": "bind", "source": str(config), "target": "/app/config/rag", "read_only": True}]
    for name in ("rag", "detail-v2"):
        root = tmp_path / name
        root.mkdir()
        (root / "old.sqlite3").write_bytes(b"immutable database fixture")
        (root / "current-manifest.json").write_text(json.dumps({
            "active_build_id": name + "-old", "database_path": "old.sqlite3",
            "database_sha256": state.digest(root / "old.sqlite3"),
        }))
        volumes.append({"type": "bind", "source": str(root), "target": "/app/artifacts/" + name, "read_only": True})
    compose = {"services": {"elden-rag": {"image": "elden-rag:local-full", "build": {}, "volumes": volumes}}}
    container = {
        "State": {"Health": {"Status": "healthy"}}, "Image": "sha256:old",
        "Config": {"Cmd": ["python", "-m", "app"], "Env": ["LITERAL=$value"], "Labels": {
            "com.docker.compose.project": "elder-rag", "org.opencontainers.image.revision": "old-sha",
        }},
        "Mounts": [{"Source": v["source"], "Destination": v["target"]} for v in volumes],
    }
    return compose, container


def freeze(tmp_path, runtime, name="snapshot"):
    directory = tmp_path / name
    directory.mkdir()
    state.freeze(directory, *copy.deepcopy(runtime))
    return directory


def test_snapshot_preserves_config_and_pointers_after_live_files_change(tmp_path, runtime):
    snapshot = freeze(tmp_path, runtime)
    (tmp_path / "config/local-full.toml").write_text("quest_enabled = true\n")
    (tmp_path / "rag/current-manifest.json").write_text('{"active_build_id":"new"}')
    record = state.validate_snapshot(snapshot)
    assert record["identity"]["data"][0]["build_id"] == "rag-old"
    assert (snapshot / "config/local-full.toml").read_text() == "quest_enabled = false\n"
    compose = json.loads((snapshot / "compose.json").read_text())
    service = compose["services"]["elden-rag"]
    assert service["image"] == "sha256:old"
    assert "build" not in service
    assert service["environment"]["LITERAL"] == "$$value"
    assert len(service["volumes"]) == 5
    assert (snapshot / "rag-current.json").stat().st_mode & 0o444 == 0o444


def test_snapshot_roundtrips_compose_exported_string_swappiness_as_integer(tmp_path, runtime):
    runtime[0]["services"]["elden-rag"]["mem_swappiness"] = "20"
    snapshot = freeze(tmp_path, runtime)
    service = json.loads((snapshot / "compose.json").read_text())["services"]["elden-rag"]
    assert type(service["mem_swappiness"]) is int
    assert service["mem_swappiness"] == 20


@pytest.mark.parametrize("relative", ["config/local-full.toml", "rag-current.json", "compose.json"])
def test_modified_snapshot_is_rejected_before_container_changes(tmp_path, runtime, relative, monkeypatch):
    snapshot = freeze(tmp_path, runtime)
    (snapshot / relative).write_text("tampered")
    calls = []
    monkeypatch.setattr(state, "command", lambda *args: calls.append(args))
    with pytest.raises(ValueError, match="integrity"):
        state.restore(snapshot)
    assert calls == []


def test_missing_or_modified_immutable_database_blocks_rollback(tmp_path, runtime):
    snapshot = freeze(tmp_path, runtime)
    (tmp_path / "rag/old.sqlite3").write_bytes(b"changed")
    with pytest.raises(ValueError, match="data integrity"):
        state.validate_snapshot(snapshot)


def test_unhealthy_previous_release_cannot_become_rollback(tmp_path, runtime):
    runtime[1]["State"]["Health"]["Status"] = "unhealthy"
    with pytest.raises(ValueError, match="healthy"):
        freeze(tmp_path, runtime)


def test_multi_dataset_release_assets_are_bound_and_checked_before_restore(tmp_path, runtime, monkeypatch):
    assets = tmp_path / "assets"
    assets.mkdir()
    registry = assets / "datasets.json"
    registry.write_text('{"datasets":[]}')
    (assets / "bundle-manifest.json").write_text(json.dumps({"files": [
        {"path": "datasets.json", "sha256": state.digest(registry)},
    ]}))
    runtime[1]["Config"]["Env"].append("ELDEN_RAG_RELEASE_MANIFEST=/app/convergence/bundle-manifest.json")
    volume = {"type": "bind", "source": str(assets), "target": "/app/convergence", "read_only": True}
    runtime[0]["services"]["elden-rag"]["volumes"].append(volume)
    runtime[1]["Mounts"].append({"Source": str(assets), "Destination": "/app/convergence", "RW": False})
    snapshot = freeze(tmp_path, runtime)
    assert len(state.validate_snapshot(snapshot)["identity"]["release_assets"]) == 2
    registry.write_text('{"datasets":["changed"]}')
    calls = []
    monkeypatch.setattr(state, "command", lambda *args: calls.append(args))
    with pytest.raises(ValueError, match="release asset integrity"):
        state.restore(snapshot)
    assert calls == []


def test_repeat_accept_preserves_distinct_rollback(tmp_path, runtime, monkeypatch):
    previous = freeze(tmp_path, runtime, "previous")
    current = freeze(tmp_path, runtime, "current")
    pointer = tmp_path / "rollback-release.json"
    pointer.write_text('{"snapshot":"older-distinct-release"}')
    calls = []
    monkeypatch.setattr(state, "capture", lambda root, image_repository: current)
    monkeypatch.setattr(state, "command", lambda *args: calls.append(args))
    state.accept(tmp_path, previous, "old-sha")
    assert json.loads(pointer.read_text())["snapshot"] == "older-distinct-release"
    assert calls == []


@pytest.mark.parametrize("repository", ["elden-rag", "isolated-check"])
def test_accept_different_release_preserves_previous_combination(tmp_path, runtime, monkeypatch, repository):
    previous = freeze(tmp_path, runtime, "previous")
    runtime[1]["Image"] = "sha256:new"
    runtime[1]["Config"]["Labels"]["org.opencontainers.image.revision"] = "new-sha"
    current = freeze(tmp_path, runtime, "current")
    calls = []
    monkeypatch.setattr(state, "capture", lambda root, image_repository: current)
    monkeypatch.setattr(state, "command", lambda *args: calls.append(args))
    state.accept(tmp_path, previous, "new-sha", repository)
    assert json.loads((tmp_path / "rollback-release.json").read_text())["snapshot"] == str(previous)
    assert calls == [("docker", "image", "tag", "sha256:old", repository + ":rollback")]


def test_wrong_revision_does_not_publish_release(tmp_path, runtime, monkeypatch):
    previous = freeze(tmp_path, runtime)
    monkeypatch.setattr(state, "capture", lambda root, image_repository: previous)
    with pytest.raises(ValueError, match="revision"):
        state.accept(tmp_path, previous, "wrong")
    assert not (tmp_path / "current-release.json").exists()


def test_restore_uses_saved_compose_without_down_or_build(tmp_path, runtime, monkeypatch):
    snapshot = freeze(tmp_path, runtime)
    calls = []
    def command(*args):
        calls.append(args)
        if args[:2] == ("docker", "inspect"):
            return json.dumps([runtime[1]])
        if "ps" in args:
            return "container-id"
        return ""
    monkeypatch.setattr(state, "command", command)
    state.restore(snapshot)
    assert calls[0] == ("docker", "compose", "-p", "elder-rag", "-f", str(snapshot / "compose.json"), "up", "-d", "--no-build", "--remove-orphans")
    assert json.loads((tmp_path / "current-release.json").read_text())["snapshot"] == str(snapshot)

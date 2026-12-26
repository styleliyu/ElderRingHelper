import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil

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
        "Mounts": [{"Type": "bind", "Source": v["source"], "Destination": v["target"],
                    "RW": not v["read_only"]} for v in volumes],
    }
    return compose, container


def freeze(tmp_path, runtime, name="snapshot"):
    directory = tmp_path / name
    directory.mkdir()
    state.freeze(directory, *copy.deepcopy(runtime))
    return directory


def add_bind(runtime, source, target, *, readonly=True):
    runtime[0]["services"]["elden-rag"]["volumes"].append({
        "type": "bind", "source": str(source), "target": target, "read_only": readonly,
    })
    runtime[1]["Mounts"].append({
        "Type": "bind", "Source": str(source), "Destination": target, "RW": not readonly,
    })


@pytest.mark.parametrize("change", ["wrong_source", "missing", "extra", "writable", "duplicate", "changed_type"])
def test_every_private_bind_must_match_the_running_container_before_freeze(tmp_path, runtime, change):
    add_bind(runtime, tmp_path / "feedback", "/app/artifacts/feedback", readonly=False)
    mounts = runtime[1]["Mounts"]
    if change == "wrong_source":
        mounts[-1]["Source"] = str(tmp_path / "other")
    elif change == "missing":
        mounts.pop()
    elif change == "extra":
        mounts.append({"Type": "bind", "Source": "unexpected", "Destination": "/extra", "RW": False})
    elif change == "writable":
        mounts[0]["RW"] = True
    elif change == "duplicate":
        mounts.append(dict(mounts[-1]))
    else:
        mounts[-1]["Type"] = "volume"
    with pytest.raises(ValueError, match="mount"):
        freeze(tmp_path, runtime)
    assert not (tmp_path / "snapshot/config").exists()


@pytest.mark.parametrize("change", ["setting", "supplemental_mount"])
def test_runtime_selection_is_part_of_the_distinct_release_fingerprint(tmp_path, runtime, change):
    add_bind(runtime, tmp_path / "first", "/app/artifacts/feedback", readonly=False)
    old = state.validate_snapshot(freeze(tmp_path, runtime, "old"))
    if change == "setting":
        runtime[1]["Config"]["Env"].append("ELDEN_RAG_UI_ANSWERING_ENABLED=false")
    else:
        runtime[0]["services"]["elden-rag"]["volumes"][-1]["source"] = str(tmp_path / "second")
        runtime[1]["Mounts"][-1]["Source"] = str(tmp_path / "second")
    new = state.validate_snapshot(freeze(tmp_path, runtime, "new"))
    assert old["fingerprint"] != new["fingerprint"]
    assert "LITERAL" not in json.dumps(new)


def test_registry_uses_the_actual_readonly_file_bind_and_checks_it_on_restore(tmp_path, runtime):
    root = tmp_path / "outer"
    root.mkdir()
    (root / "registry.json").write_text('{"datasets":[]}')
    registry = tmp_path / "registered.json"
    registry.write_text('{"schema_version":2,"datasets":[]}')
    add_bind(runtime, root, "/app/bundle")
    add_bind(runtime, registry, "/app/bundle/registry.json")
    runtime[1]["Config"]["Env"].append("ELDEN_RAG_DATASETS_CONFIG=/app/bundle/registry.json")
    snapshot = freeze(tmp_path, runtime)
    registry.write_text('{"schema_version":2,"datasets":[{"id":"new"}]}')
    with pytest.raises(ValueError, match="release asset integrity"):
        state.validate_snapshot(snapshot)


def test_writable_nested_registry_cannot_hide_behind_readonly_outer_bundle(tmp_path, runtime):
    registry = tmp_path / "registry.json"
    registry.write_text('{"schema_version":1,"datasets":[]}')
    add_bind(runtime, tmp_path, "/app/data")
    add_bind(runtime, registry, "/app/data/registry.json", readonly=False)
    runtime[1]["Config"]["Env"].append("ELDEN_RAG_DATASETS_CONFIG=/app/data/registry.json")
    with pytest.raises(ValueError, match="read-only"):
        freeze(tmp_path, runtime)


def test_recapture_of_restored_pointers_and_config_keeps_the_same_fingerprint(tmp_path, runtime):
    original = freeze(tmp_path, runtime, "first")
    compose = json.loads((original / "compose.json").read_text())
    restored = copy.deepcopy(runtime[1])
    restored["Mounts"] = [{"Type": "bind", "Source": v["source"], "Destination": v["target"],
                            "RW": not v["read_only"]} for v in compose["services"]["elden-rag"]["volumes"]]
    recaptured = freeze(tmp_path, (compose, restored), "second")
    assert state.validate_snapshot(original)["fingerprint"] == state.validate_snapshot(recaptured)["fingerprint"]


def test_previous_snapshot_without_new_optional_metadata_remains_readable(tmp_path, runtime):
    snapshot = freeze(tmp_path, runtime)
    record = json.loads((snapshot / "release.json").read_text())
    record["identity"].pop("runtime_sha256")
    record["fingerprint"] = hashlib.sha256(json.dumps(record["identity"], sort_keys=True).encode()).hexdigest()
    state.write_json(snapshot / "release.json", record)
    assert state.validate_snapshot(snapshot)["identity"]["image"] == "sha256:old"


def test_changed_identity_is_rejected_before_restoring_a_container(tmp_path, runtime, monkeypatch):
    snapshot = freeze(tmp_path, runtime)
    record = json.loads((snapshot / "release.json").read_text())
    record["identity"]["data"].clear()
    state.write_json(snapshot / "release.json", record)
    monkeypatch.setattr(state, "command", lambda *args: pytest.fail("invalid snapshot must not issue commands"))
    with pytest.raises(ValueError, match="identity integrity"):
        state.restore(snapshot)


@pytest.mark.parametrize("actual", ["host", "none", "default"])
def test_saved_network_mode_must_match_the_container(tmp_path, runtime, actual):
    runtime[0]["services"]["elden-rag"]["network_mode"] = "none" if actual == "host" else "host"
    runtime[1]["HostConfig"] = {"NetworkMode": actual}
    with pytest.raises(ValueError, match="network mode"):
        freeze(tmp_path, runtime)


def _enable_visual(tmp_path, runtime, *, text=True, upload=False):
    root = tmp_path / "visual"
    m1 = root / "m1/eldenring"
    m2 = root / "m2/eldenring"
    m1.mkdir(parents=True)
    m2.mkdir(parents=True)
    add_bind(runtime, root, "/app/visual")
    env = runtime[1]["Config"]["Env"]
    env.extend(["ELDEN_RAG_VISUAL_ROOT=/app/visual/m1", "ELDEN_RAG_ICON_ROOT=/app/visual/m2"])
    (m1 / "entries.json").write_text("[]")
    (m1 / "vectors.npy").write_bytes(b"m1")
    (m2 / "vectors.npy").write_bytes(b"m2")
    manifest = {"entries_sha256": state.digest(m1 / "entries.json"), "vectors_sha256": state.digest(m1 / "vectors.npy")}
    icon = {"entries_sha256": manifest["entries_sha256"], "vectors_sha256": state.digest(m2 / "vectors.npy")}
    if text:
        env.append("ELDEN_RAG_VISUAL_ENCODER_ROOT=/app/visual/encoder")
        encoder = root / "encoder"
        encoder.mkdir()
        (encoder / "int8.onnx").write_bytes(b"encoder")
        (encoder / "tokens.json").write_text("{}")
        manifest.update(encoder_sha256=state.digest(encoder / "int8.onnx"), tokenizer_sha256=state.digest(encoder / "tokens.json"))
    if upload:
        env.append("ELDEN_RAG_ICON_GALLERY_ROOT=/app/visual/gallery")
        gallery = root / "gallery/eldenring/gallery.npy"
        gallery.parent.mkdir(parents=True)
        gallery.write_bytes(b"gallery")
        icon["gallery_sha256"] = state.digest(gallery)
    (m1 / "visual-manifest.json").write_text(json.dumps(manifest))
    (m2 / "icon-manifest.json").write_text(json.dumps(icon))
    return root


def _set_env(runtime, name, value):
    env = runtime[1]["Config"]["Env"]
    env[:] = [setting for setting in env if not setting.startswith(name + "=")]
    env.append(name + "=" + value)


def _external_encoder(tmp_path, runtime, monkeypatch):
    root = _enable_visual(tmp_path, runtime)
    encoder = root / "encoder"
    graph = encoder / "int8.onnx"
    source = state.digest(graph)
    graph.write_bytes(b"external encoder graph")
    table = encoder / "tokens.u8"
    table.write_bytes(b"test table")
    assert state._TOKEN_TABLE_BYTES == 196608000
    monkeypatch.setattr(state, "_TOKEN_TABLE_BYTES", table.stat().st_size)
    layout = encoder / "encoder-layout.json"
    metadata = {
        "schema": "m1-external-token-v1", "source_sha256": source,
        "tokenizer_sha256": state.digest(encoder / "tokens.json"),
        "graph_sha256": state.digest(graph), "table_sha256": state.digest(table),
    }
    layout.write_bytes(json.dumps(metadata).encode().ljust(4096))
    _set_env(runtime, "ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256", state.digest(layout))
    return encoder


def _scaling_bundle(tmp_path, runtime):
    root = tmp_path / "scaling"
    root.mkdir()
    add_bind(runtime, root, "/app/scaling")
    databases = []
    for name in ("base", "mod-a", "mod-b"):
        database = root / (hashlib.sha256(name.encode()).hexdigest() + ".sqlite3")
        database.write_bytes(b"synthetic scaling " + name.encode())
        databases.append(database)
    manifest = root / "scaling-manifest.json"
    manifest.write_text(json.dumps({
        "format": "weapon-scaling-indexes-v1",
        "indexes": {path.stem: state.digest(path) for path in databases},
    }))
    _set_env(runtime, "ELDEN_RAG_SCALING_MANIFEST", "/app/scaling/" + manifest.name)
    _set_env(runtime, "ELDEN_RAG_SCALING_SHA256", state.digest(manifest))
    return manifest, *databases


def _intent_model(tmp_path, runtime):
    model = tmp_path / "intent.json"
    model.write_bytes(b"synthetic intent classifier")
    add_bind(runtime, model, "/app/models/intent.json")
    _set_env(runtime, "ELDEN_RAG_INTENT_MODEL", "/app/models/intent.json")
    _set_env(runtime, "ELDEN_RAG_INTENT_SHA256", state.digest(model))
    return model


@pytest.mark.parametrize("feature", ["intent", "scaling"])
def test_search_inputs_can_be_selected_separately(tmp_path, runtime, feature):
    if feature == "intent":
        paths = (_intent_model(tmp_path, runtime),)
    else:
        paths = _scaling_bundle(tmp_path, runtime)
    assets = state.release_assets(runtime[1], {"eldenring": {}})
    assert {Path(row["path"]) for row in assets} == set(paths)


def test_intent_model_must_fit_runtime_limit_before_hashing(tmp_path, runtime):
    model = _intent_model(tmp_path, runtime)
    with model.open("wb") as stream:
        stream.truncate(8 * 1024 * 1024 + 1)
    with pytest.raises(ValueError, match="size"):
        state.release_assets(runtime[1])


@pytest.mark.parametrize("index", range(5))
def test_search_model_manifest_and_three_indexes_are_frozen_and_rechecked(tmp_path, runtime, monkeypatch, index):
    paths = (_intent_model(tmp_path, runtime), *_scaling_bundle(tmp_path, runtime))
    snapshot = freeze(tmp_path, runtime)
    assets = state.validate_snapshot(snapshot)["identity"]["release_assets"]
    assert len(assets) == len(paths)
    assert {row["path"]: row["sha256"] for row in assets} == {str(path): state.digest(path) for path in paths}
    paths[index].write_bytes(b"changed")
    with pytest.raises(ValueError, match="integrity"):
        state.release_assets(runtime[1])
    monkeypatch.setattr(state, "command", lambda *args: pytest.fail("must reject before issuing any command"))
    with pytest.raises(ValueError, match="release asset integrity"):
        state.restore(snapshot)


@pytest.mark.parametrize("change", [
    "wrong-format", "extra-key", "two-indexes", "four-indexes", "bad-name", "bad-pin",
    "duplicate-key", "oversized", "bad-encoding",
])
def test_scaling_manifest_pin_cannot_authorize_an_invalid_index_list(tmp_path, runtime, change):
    manifest, first, *_ = _scaling_bundle(tmp_path, runtime)
    metadata = json.loads(manifest.read_bytes())
    indexes = metadata["indexes"]
    if change == "wrong-format":
        metadata["format"] = "other"
    elif change == "extra-key":
        metadata["path"] = "/other"
    elif change == "two-indexes":
        indexes.pop(first.stem)
    elif change == "four-indexes":
        indexes["0" * 64] = indexes[first.stem]
    elif change == "bad-name":
        indexes["../outside"] = indexes.pop(first.stem)
    elif change == "bad-pin":
        indexes[first.stem] = None
    raw = json.dumps(metadata).encode()
    if change == "duplicate-key":
        key = json.dumps(first.stem).encode()
        raw = raw.replace(key, key + b': null, ' + key)
    elif change == "oversized":
        raw = raw.ljust(64 * 1024 + 1)
    elif change == "bad-encoding":
        raw = raw.decode().encode("utf-16")
    manifest.write_bytes(raw)
    _set_env(runtime, "ELDEN_RAG_SCALING_SHA256", state.digest(manifest))
    with pytest.raises(ValueError):
        state.release_assets(runtime[1])


@pytest.mark.parametrize("name", ["encoder-layout.json", "tokens.u8", "int8.onnx", "tokens.json"])
def test_external_encoder_assets_are_bound_to_rollback(tmp_path, runtime, monkeypatch, name):
    encoder = _external_encoder(tmp_path, runtime, monkeypatch)
    snapshot = freeze(tmp_path, runtime)
    assets = state.validate_snapshot(snapshot)["identity"]["release_assets"]
    assert {Path(row["path"]) for row in assets if Path(row["path"]).parent == encoder} == set(encoder.iterdir())
    path = encoder / name
    path.write_bytes(b"x" * path.stat().st_size)
    with pytest.raises(ValueError, match="integrity"):
        state.release_assets(runtime[1])
    monkeypatch.setattr(state, "command", lambda *args: pytest.fail("must reject before issuing any command"))
    with pytest.raises(ValueError, match="release asset integrity"):
        state.restore(snapshot)


@pytest.mark.parametrize(("key", "value"), [
    ("schema", "different"), ("source_sha256", "1" * 64), ("tokenizer_sha256", "2" * 64),
    ("graph_sha256", "3" * 64), ("table_sha256", "4" * 64), ("source_sha256", None),
    ("graph_sha256", "A" * 64), ("table_sha256", 1), ("other", "ignored"),
])
def test_pinned_external_layout_still_requires_matching_source_graph_table_and_tokenizer(
    tmp_path, runtime, monkeypatch, key, value,
):
    layout = _external_encoder(tmp_path, runtime, monkeypatch) / "encoder-layout.json"
    metadata = json.loads(layout.read_bytes())
    metadata[key] = value
    layout.write_text(json.dumps(metadata))
    _set_env(runtime, "ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256", state.digest(layout))
    with pytest.raises(ValueError):
        state.release_assets(runtime[1])


@pytest.mark.parametrize("change", ["missing", "duplicate", "encoding", "oversize", "table-size"])
def test_external_layout_is_strict_even_with_updated_pins(tmp_path, runtime, monkeypatch, change):
    encoder = _external_encoder(tmp_path, runtime, monkeypatch)
    layout = encoder / "encoder-layout.json"
    metadata = json.loads(layout.read_bytes())
    if change == "missing":
        del metadata["graph_sha256"]
    if change == "table-size":
        table = encoder / "tokens.u8"
        table.write_bytes(b"short")
        metadata["table_sha256"] = state.digest(table)
    raw = json.dumps(metadata).encode()
    if change == "duplicate":
        raw = b'{"schema": "ignored",' + raw[1:]
    elif change == "encoding":
        raw = raw.decode().encode("utf-16")
    elif change == "oversize":
        raw = raw.ljust(4097)
    layout.write_bytes(raw)
    _set_env(runtime, "ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256", state.digest(layout))
    with pytest.raises(ValueError):
        state.release_assets(runtime[1])


def test_external_encoder_is_shared_but_must_match_each_active_dataset(tmp_path, runtime, monkeypatch):
    encoder = _external_encoder(tmp_path, runtime, monkeypatch)
    root = encoder.parent
    for folder in ("m1", "m2"):
        shutil.copytree(root / folder / "eldenring", root / folder / "convergence")
    _registry(tmp_path, runtime, [{"id": "convergence"}])
    assets = state.release_assets(runtime[1])
    assert sum(Path(item["path"]).parent == encoder for item in assets) == 4
    manifest = root / "m1/eldenring/visual-manifest.json"
    metadata = json.loads(manifest.read_bytes())
    metadata["encoder_sha256"] = "0" * 64
    manifest.write_text(json.dumps(metadata))
    with pytest.raises(ValueError, match="layout"):
        state.release_assets(runtime[1])


@pytest.mark.parametrize("asset", ["model", "sqlite", "table"])
def test_optional_search_files_require_readonly_mounts(tmp_path, runtime, monkeypatch, asset):
    if asset == "model":
        _intent_model(tmp_path, runtime)
        runtime[1]["Mounts"][-1]["RW"] = True
    elif asset == "sqlite":
        _, database, *_ = _scaling_bundle(tmp_path, runtime)
        add_bind(runtime, database, "/app/scaling/" + database.name, readonly=False)
    else:
        table = _external_encoder(tmp_path, runtime, monkeypatch) / "tokens.u8"
        add_bind(runtime, table, "/app/visual/encoder/tokens.u8", readonly=False)
    with pytest.raises(ValueError, match="read-only"):
        state.release_assets(runtime[1])


@pytest.mark.parametrize("pin", ["", "invalid", "A" * 64])
def test_malformed_pin_cannot_silently_select_a_legacy_encoder(tmp_path, runtime, pin):
    _enable_visual(tmp_path, runtime)
    _set_env(runtime, "ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256", pin)
    with pytest.raises(ValueError, match="digest"):
        state.release_assets(runtime[1])


def test_legacy_encoder_does_not_auto_select_unpinned_layout_files(tmp_path, runtime):
    encoder = _enable_visual(tmp_path, runtime) / "encoder"
    (encoder / "tokens.u8").write_bytes(b"not selected")
    (encoder / "encoder-layout.json").write_text("invalid")
    assets = state.release_assets(runtime[1])
    assert {Path(row["path"]).name for row in assets if Path(row["path"]).parent == encoder} == {
        "int8.onnx", "tokens.json",
    }


@pytest.mark.parametrize("asset", [
    "m1/eldenring/visual-manifest.json", "m1/eldenring/entries.json", "m1/eldenring/vectors.npy",
    "m2/eldenring/icon-manifest.json", "m2/eldenring/vectors.npy", "gallery/eldenring/gallery.npy",
    "encoder/int8.onnx", "encoder/tokens.json",
])
def test_enabled_visual_assets_are_bound_to_the_snapshot_and_verified_before_restore(tmp_path, runtime, asset):
    root = _enable_visual(tmp_path, runtime, upload=True)
    snapshot = freeze(tmp_path, runtime)
    (root / asset).write_bytes(b"changed")
    with pytest.raises(ValueError, match="release asset integrity"):
        state.validate_snapshot(snapshot)


def test_neighbour_only_does_not_require_encoder_or_gallery_and_checks_its_input(tmp_path, runtime):
    root = _enable_visual(tmp_path, runtime, text=False)
    state.validate_snapshot(freeze(tmp_path, runtime))
    (root / "m2/eldenring/vectors.npy").write_bytes(b"changed")
    with pytest.raises(ValueError, match="integrity"):
        freeze(tmp_path, runtime, "changed")


def test_text_only_does_not_require_m2_and_an_explicit_null_digest_cannot_disable_validation(tmp_path, runtime):
    root = _enable_visual(tmp_path, runtime)
    runtime[1]["Config"]["Env"].remove("ELDEN_RAG_ICON_ROOT=/app/visual/m2")
    assets = state.release_assets(runtime[1], {"eldenring": {"visual_search": True}})
    assert all("/m2/" not in Path(asset["path"]).as_posix() for asset in assets)
    path = root / "m1/eldenring/visual-manifest.json"
    manifest = json.loads(path.read_text())
    manifest["encoder_sha256"] = None
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="integrity"):
        state.release_assets(runtime[1])


def test_actual_selected_features_allow_an_unmounted_optional_library_but_not_a_silent_disable(tmp_path, runtime):
    _enable_visual(tmp_path, runtime, upload=True)
    registry = tmp_path / "registry.json"
    registry.write_text('{"schema_version":2,"datasets":[{"id":"reforged"}]}')
    add_bind(runtime, registry, "/app/datasets.json")
    runtime[1]["Config"]["Env"].append("ELDEN_RAG_DATASETS_CONFIG=/app/datasets.json")
    caps = {"visual_search": True, "similar_icons": True, "icon_search": True}
    assets = state.release_assets(runtime[1], {"eldenring": caps})
    assert any(Path(asset["path"]).name == "gallery.npy" for asset in assets)
    caps["icon_search"] = False
    with pytest.raises(ValueError, match="capabilities"):
        state.release_assets(runtime[1], {"eldenring": caps})


def _guide(dataset):
    return {
        "id": dataset, "version": "edition-1", "rag_build_id": "p1-" + "a" * 16,
        "detail_build_id": "p5-" + "b" * 16,
        "publication": {
            "identity": {"game": "eldenring", "dataset": dataset, "release": "edition-1"},
            "languages": ["zh-CN", "en"], "scope": "excerpt", "baseline": None,
        },
    }


def _registry(tmp_path, runtime, entries):
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"schema_version": 2, "datasets": entries}))
    add_bind(runtime, registry, "/app/datasets.json")
    runtime[1]["Config"]["Env"].append("ELDEN_RAG_DATASETS_CONFIG=/app/datasets.json")
    return registry


def test_standalone_snapshot_and_feature_selection_agree_with_four_text_only_guides(tmp_path, runtime):
    root = _enable_visual(tmp_path, runtime, upload=True)
    mods = ("convergence", "the-hollow-throne")
    for mod in mods:
        for folder in ("m1", "m2", "gallery"):
            shutil.copytree(root / folder / "eldenring", root / folder / mod)
    guides = [_guide(name + "-guide") for name in ("tide", "forest", "mountain", "bell")]
    registry = _registry(tmp_path, runtime, [{"id": mod} for mod in mods] + guides)
    snapshot = freeze(tmp_path, runtime)
    assets = state.validate_snapshot(snapshot)["identity"]["release_assets"]
    caps = dict(visual_search=True, similar_icons=True, icon_search=True)
    selected = {name: caps for name in ("eldenring", *mods)}
    selected.update({guide["id"]: {} for guide in guides})
    assert assets == state.release_assets(runtime[1], selected)
    assert sum(Path(row["path"]).name == "gallery.npy" for row in assets) == 3
    assert any(row["path"] == str(registry) for row in assets)
    registry.write_text('{"schema_version":2,"datasets":[]}')
    with pytest.raises(ValueError, match="asset integrity"):
        state.validate_snapshot(snapshot)


@pytest.mark.parametrize("change", [
    {"version": "other"}, {"rag_build_id": "p5-" + "a" * 16}, {"detail_build_id": "p1-" + "b" * 16},
    {"images_root": "/private/root"}, {"image_mapping_manifest": "private"}, {"require_hybrid": False},
    {"overlay_base": {}}, {"overlay_isolated": True}, {"isolate_overlay_failure": True},
    {"publication": {}}, {"publication": {"scope": "snapshot"}},
])
def test_invalid_registry_cannot_elide_visual_checks_by_using_a_guide_suffix(tmp_path, runtime, change):
    _registry(tmp_path, runtime, [{**_guide("tidal-guide"), **change}])
    with pytest.raises(ValueError, match="guide"):
        state.release_assets(runtime[1])


@pytest.mark.parametrize("cap", ["visual_search", "similar_icons", "icon_search", "dataset_comparison"])
def test_snapshot_refuses_active_guide_features_even_when_other_libraries_also_use_them(tmp_path, runtime, cap):
    _enable_visual(tmp_path, runtime, upload=True)
    _registry(tmp_path, runtime, [_guide("tidal-guide")])
    regular = {"visual_search": True, "similar_icons": True, "icon_search": True}
    with pytest.raises(ValueError, match="capabilities"):
        state.release_assets(runtime[1], {"eldenring": regular, "tidal-guide": {cap: True}})


@pytest.mark.parametrize("setting", [
    "ELDEN_RAG_ICON_GALLERY_ROOT=/app/gallery", "ELDEN_RAG_VISUAL_ENCODER_ROOT=/app/encoder",
    "ELDEN_RAG_COMPARISON_ROOT=/app/comparison", "ELDEN_RAG_COMPARISON_SHA256=unpaired",
    "ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256=" + "a" * 64,
    "ELDEN_RAG_INTENT_MODEL=/app/model.json", "ELDEN_RAG_INTENT_SHA256=" + "b" * 64,
    "ELDEN_RAG_SCALING_MANIFEST=/app/scaling.json", "ELDEN_RAG_SCALING_SHA256=" + "c" * 64,
])
def test_partial_feature_configuration_cannot_be_accepted_as_verified(tmp_path, runtime, setting):
    runtime[1]["Config"]["Env"].append(setting)
    with pytest.raises(ValueError):
        freeze(tmp_path, runtime)


def test_comparison_manifest_needs_an_explicit_pin_and_matching_database(tmp_path, runtime):
    root = tmp_path / "comparison"
    root.mkdir()
    add_bind(runtime, root, "/app/comparison")
    (root / "comparisons.sqlite3").write_bytes(b"comparison database")
    manifest = root / "manifest.json"
    manifest.write_text(json.dumps({"database_sha256": state.digest(root / "comparisons.sqlite3")}))
    env = runtime[1]["Config"]["Env"]
    env.extend(["ELDEN_RAG_COMPARISON_ROOT=/app/comparison", "ELDEN_RAG_COMPARISON_SHA256=" + "0" * 64])
    with pytest.raises(ValueError, match="integrity"):
        freeze(tmp_path, runtime, "bad-pin")
    env[-1] = "ELDEN_RAG_COMPARISON_SHA256=" + state.digest(manifest)
    snapshot = freeze(tmp_path, runtime)
    (root / "comparisons.sqlite3").write_bytes(b"changed")
    with pytest.raises(ValueError, match="release asset integrity"):
        state.validate_snapshot(snapshot)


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


@pytest.mark.parametrize("memory,swap", [("1200m", "2048m"), ("1258291200", 2147483648)])
def test_snapshot_preserves_lighthouse_memory_and_total_swap_without_expanding(tmp_path, runtime, memory, swap):
    runtime[0]["services"]["elden-rag"].update(mem_limit=memory, memswap_limit=swap)
    runtime[1]["HostConfig"] = {"Memory": 1200 * 1024 ** 2, "MemorySwap": 2048 * 1024 ** 2}
    state.validate_snapshot(freeze(tmp_path, runtime))
    runtime[0]["services"]["elden-rag"]["memswap_limit"] = "2400m"
    with pytest.raises(ValueError, match="swap limit"):
        freeze(tmp_path, runtime, "larger")
    runtime[0]["services"]["elden-rag"].pop("mem_limit")
    with pytest.raises(ValueError, match="memory limit"):
        freeze(tmp_path, runtime, "no-limit")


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
    add_bind(runtime, assets, "/app/convergence")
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
    service = json.loads((snapshot / "compose.json").read_text())["services"]["elden-rag"]
    restored = copy.deepcopy(runtime[1])
    restored["Mounts"] = [{"Type": "bind", "Source": v["source"], "Destination": v["target"],
                            "RW": not v["read_only"]} for v in service["volumes"]]
    def command(*args):
        calls.append(args)
        if args[:2] == ("docker", "inspect"):
            return json.dumps([restored])
        if "ps" in args:
            return "container-id"
        return ""
    monkeypatch.setattr(state, "command", command)
    state.restore(snapshot)
    assert calls[0] == ("docker", "compose", "-p", "elder-rag", "-f", str(snapshot / "compose.json"), "up", "-d", "--no-build", "--remove-orphans")
    assert json.loads((tmp_path / "current-release.json").read_text())["snapshot"] == str(snapshot)


def test_restore_rejects_a_healthy_image_if_the_frozen_mounts_were_not_applied(tmp_path, runtime, monkeypatch):
    snapshot = freeze(tmp_path, runtime)
    monkeypatch.setattr(state, "command", lambda *args: (
        json.dumps([runtime[1]]) if args[:2] == ("docker", "inspect") else "container-id"
    ))
    with pytest.raises(ValueError, match="mount"):
        state.restore(snapshot)
    assert not (tmp_path / "current-release.json").exists()


def test_illustrated_guide_snapshot_binds_cards_and_both_image_sizes(tmp_path, runtime):
    guide = _guide("tidal-guide")
    owner = "er:weapon:tidal-guide-bell"
    version = "ei-" + "e" * 16
    folder = tmp_path / "tidal"
    variants = {}
    for key, role in (("thumbnail", "thumb"), ("detail", "detail")):
        resource = folder / version / role / "00001.webp"
        resource.parent.mkdir(parents=True)
        resource.write_bytes(b"synthetic")
        variants[key] = {"url": "/media/entry-images/" + version + "/" + role + "/00001.webp"}
    images = folder / "manifest.json"
    images.write_text(json.dumps(dict(
        schema_version=1, asset_version=version, entries={owner: variants},
        rag_build_id=guide["rag_build_id"], detail_build_ids=[guide["detail_build_id"]],
    )))
    items = folder / "cards.json"
    items.write_text(json.dumps(dict(
        format="mod-items-v1", dataset=guide["id"], edition=guide["version"],
        rag_build_id=guide["rag_build_id"], detail_build_id=guide["detail_build_id"],
        images_sha256=state.digest(images), items={owner: {}},
    )))
    guide.update(images_root="/app/tidal", mod_items_manifest="/app/tidal/cards.json",
                 mod_items_sha256=state.digest(items))
    add_bind(runtime, folder, "/app/tidal")
    _registry(tmp_path, runtime, [guide])
    saved = freeze(tmp_path, runtime)
    assets = state.validate_snapshot(saved)["identity"]["release_assets"]
    assert {str(p) for p in folder.rglob("*") if p.is_file()} <= {a["path"] for a in assets}
    resource.write_bytes(b"modified")
    with pytest.raises(ValueError, match="integrity"):
        state.validate_snapshot(saved)
    items.write_text("{}")
    with pytest.raises(ValueError, match="integrity"):
        state.release_assets(runtime[1])

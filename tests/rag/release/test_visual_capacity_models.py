"""Optional components must be approved and actually mounted in each rehearsal worker."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI

from elden_rag.evaluation import catalog_release
from elden_rag.retrieval.intent_classifier import LABELS, load_intent_classifier
from elden_rag.storage.scaling_bundle import BUNDLE_FORMAT

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from scripts import verify_visual_capacity as verify, visual_capacity_inputs as inputs
    from scripts.visual_capacity_probes import expected_models, loaded_models


MAIN = ("eldenring", "convergence", "the-hollow-throne")
GUIDES = ("guide-a", "guide-b", "guide-c", "guide-d")


def _write(path: Path, value: object) -> str:
    path.parent.mkdir(exist_ok=True, parents=True)
    data = json.dumps(value, sort_keys=True).encode()
    path.write_bytes(data)
    return sha256(data).hexdigest()


@pytest.fixture
def model_bundle(tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    spec = catalog_release.expectations("player-v5")
    indexes = {}
    for name in MAIN:
        source = spec[name]["detail"][1]
        indexes[source] = _write(bundle / "scaling" / (source + ".sqlite3"), {"index": name})
    for name in GUIDES:
        spec[name] = {"publication": {}, "detail": [name, sha256(name.encode()).hexdigest()]}
    for folder in ("data", "m1", "m2"):
        (bundle / folder).mkdir()
    for filename in ("int8.onnx", "tokens.json", "tokens.u8"):
        _write(bundle / "encoder" / filename, {"asset": filename})
    _write(bundle / "bge/runtime-manifest.json", {})
    _write(bundle / "release/eldenring/rag" / spec["eldenring"]["rag"][0] / "hybrid/vector-manifest.json", {})
    (bundle / "sample.rgb").write_bytes(bytes(224 * 224 * 3))
    pins = {
        "encoder_layout": _write(bundle / "encoder/encoder-layout.json", {"fixture": "layout"}),
        "intent": _write(bundle / "intent/model.json", {
            "format": "search-intent-v1", "labels": list(LABELS), "features": "text",
            "training_count": 1, "training_sha256": "b" * 64, "vocabulary": {"word:bell": 1},
            "weights": [[0] * len(LABELS)], "bias": [0] * len(LABELS),
        }),
        "scaling": _write(bundle / "scaling/scaling-manifest.json", {"format": BUNDLE_FORMAT, "indexes": indexes}),
    }
    monkeypatch.setattr(inputs, "_read_only", lambda path: True)
    monkeypatch.setattr(inputs, "os", SimpleNamespace(environ={}))
    return bundle, spec, pins


def _args(bundle, pins):
    flags = ["--bundle", str(bundle), "--run", "demo", "--catalog-version", "player-v5"]
    for name, pin in pins.items():
        flags.extend(["--" + name.replace("_", "-") + "-sha256", pin])
    return verify.arguments(flags)


@pytest.mark.parametrize("flag", ["--encoder-layout-sha256", "--intent-sha256", "--scaling-sha256"])
def test_cli_approvals_are_optional_independent_and_unique(flag):
    flags = ["--bundle", "test", "--run", "demo"]
    assert verify._pins(verify.arguments(flags)) == {}
    valid = "a1" * 32
    key = flag.removeprefix("--").removesuffix("-sha256").replace("-", "_")
    assert verify._pins(verify.arguments([*flags, flag, valid])) == {key: valid}
    for invalid in ("", valid.upper(), valid[:-1], valid + "b", "g" * 64, valid + "\n", "intent/model.json"):
        with pytest.raises(SystemExit):
            verify.arguments([*flags, flag, invalid])
    with pytest.raises(SystemExit):
        verify.arguments([*flags, flag, valid, flag, valid])


@pytest.mark.parametrize("name", ["intent", "scaling", "encoder_layout"])
def test_one_pin_verifies_just_its_own_files_and_cannot_be_inferred(model_bundle, name):
    root, spec, pins = model_bundle
    files = inputs.model_digests(root, spec, {name: pins[name]})
    assert files[inputs.MODEL_FILES[name]] == pins[name]
    assert len(files) == (4 if name == "scaling" else 1)
    assert inputs.model_digests(root, spec, {}) == {}
    with pytest.raises(ValueError, match="approved"):
        inputs.model_digests(root, spec, {name: "a" * 64})


@pytest.mark.parametrize("file", ["intent/model.json", "scaling/scaling-manifest.json", "index",
                                  "encoder/encoder-layout.json", "encoder/int8.onnx",
                                  "encoder/tokens.json", "encoder/tokens.u8"])
def test_every_optional_file_must_stay_at_its_own_read_only_location(model_bundle, monkeypatch, file):
    root, spec, pins = model_bundle
    path = next((root / "scaling").glob("*.sqlite3")) if file == "index" else root / file
    monkeypatch.setattr(inputs, "_read_only", lambda p: p != path)
    with pytest.raises(ValueError, match="read-only"):
        inputs.model_digests(root, spec, pins)
    monkeypatch.setattr(inputs, "_read_only", lambda p: True)
    resolve = Path.resolve
    for target in (root.parent / "outside", root / "alternate"):
        target.write_bytes(path.read_bytes())
        monkeypatch.setattr(Path, "resolve",
                            lambda self, strict=False: target if self == path else resolve(self, strict))
        with pytest.raises(ValueError, match="outside|regular model"):
            inputs.model_digests(root, spec, pins)


@pytest.mark.parametrize("change", ["invalid", "extra", "absent", "sibling", "guide"])
def test_scaling_approval_binds_exactly_the_three_source_databases(model_bundle, change):
    root, spec, pins = model_bundle
    manifest = root / "scaling/scaling-manifest.json"
    data = json.loads(manifest.read_bytes())
    source = spec["eldenring"]["detail"][1]
    indexes = data["indexes"]
    if change == "invalid":
        indexes[source] = indexes[source].upper()
    elif change == "extra":
        indexes["../invalid"] = indexes[source]
    elif change == "absent":
        del indexes[source]
    elif change == "guide":
        indexes[spec[GUIDES[0]]["detail"][1]] = indexes[source]
    else:
        (root / "scaling" / (source + ".sqlite3")).write_bytes(b"changed")
    pins["scaling"] = _write(manifest, data)
    with pytest.raises(ValueError):
        inputs.model_digests(root, spec, pins)


def test_rollback_and_baseline_keep_search_models_but_drop_the_visual_layout(model_bundle):
    root, spec, pins = model_bundle
    env = inputs.os.environ
    for _, mode in verify.PLAN:
        env["ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256"] = "external"
        inputs.bind(root, mode, spec, pins)
        assert env["ELDEN_RAG_INTENT_MODEL"] == str(root / "intent/model.json")
        assert env["ELDEN_RAG_INTENT_SHA256"] == pins["intent"]
        assert env["ELDEN_RAG_SCALING_MANIFEST"] == str(root / "scaling/scaling-manifest.json")
        assert env["ELDEN_RAG_SCALING_SHA256"] == pins["scaling"]
        assert env.get("ELDEN_RAG_VISUAL_ENCODER_ROOT") == (None if mode == "off" else str(root / "encoder"))
        assert env.get("ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256") == (None if mode == "off" else pins["encoder_layout"])
    inputs.bind(root, "off", spec)
    assert not any(key.endswith("_SHA256") or "INTENT" in key or "SCALING" in key for key in env)


def _app(root, spec, pins, mode):
    classifier = load_intent_classifier(root / "intent/model.json", pins["intent"]) if "intent" in pins else None
    app = FastAPI()
    app.state.dataset_apps = {}
    for name in (*MAIN, *GUIDES):
        active = app if name == "eldenring" else SimpleNamespace(state=SimpleNamespace())
        if active is not app:
            app.state.dataset_apps[name] = active
        build, source = spec[name]["detail"]
        repo = SimpleNamespace(build_id=build, _connection=object(), _scaling_index=None)
        if name in MAIN and "scaling" in pins:
            repo._scaling_index = SimpleNamespace(
                _db=object(), _repository_db=repo._connection, _path=root / "scaling" / (source + ".sqlite3"),
            )
        active.state.search_service = SimpleNamespace(intent_classifier=classifier, quest_projection_repository=repo)
        active.state.visual_search = None
        if name in MAIN and mode != "off":
            active.state.visual_search = SimpleNamespace(
                encoder_root=root / "encoder", encoders=SimpleNamespace(layout_sha256=pins.get("encoder_layout")),
            )
    return app


@pytest.mark.parametrize("change", [
    "classifier", "classifier-digest", "classifier-adapter", "scaling", "guide-index", "repo", "closed",
    "index-path", "layout", "legacy-layout", "guide-layout", "missing-guide",
])
def test_application_mounts_fail_on_degraded_or_unapproved_components(model_bundle, monkeypatch, change):
    root, spec, pins = model_bundle
    out = root.parent
    app = _app(root, spec, pins, "text")
    guide = app.state.dataset_apps[GUIDES[3]].state
    service = guide.search_service
    repo = app.state.search_service.quest_projection_repository
    if change == "classifier":
        service.intent_classifier = None
    elif change == "classifier-digest":
        service.intent_classifier = SimpleNamespace(sha256="f" * 64)
    elif change == "classifier-adapter":
        service.intent_classifier = SimpleNamespace(sha256=pins["intent"], features="text-bge")
        service.vector_retriever = None
    elif change == "scaling":
        repo._scaling_index = None
    elif change == "guide-index":
        service.quest_projection_repository._scaling_index = repo._scaling_index
    elif change == "repo":
        repo._connection = object()
    elif change == "closed":
        repo._scaling_index._db = None
    elif change == "index-path":
        repo._scaling_index._path = root.parent / "alternate.sqlite3"
    elif change == "layout":
        app.state.visual_search.encoders.layout_sha256 = "e" * 64
    elif change == "legacy-layout":
        app.state.visual_search.encoders.layout_sha256 = None
    elif change == "guide-layout":
        guide.visual_search = app.state.visual_search
    else:
        app.state.dataset_apps.pop(GUIDES[1])
    _worker(monkeypatch, spec, app)
    with pytest.raises(ValueError):
        verify._run(_args(root, pins), out, "test", "text", {})
    assert '"phase": "complete"' not in (out / "test.jsonl").read_text(encoding="utf-8")


def _worker(monkeypatch, spec, app):
    monkeypatch.setattr(catalog_release, "expectations", lambda *a, **kwargs: dict(spec))
    monkeypatch.setattr(verify, "counters", lambda *_: {})
    monkeypatch.setattr(verify, "_checkpoint", lambda *_: None)
    monkeypatch.setattr(verify, "application", lambda *_: app)
    monkeypatch.setattr(verify, "exercise", lambda *_: None)


def test_worker_rechecks_serving_state_before_counting_success(model_bundle, monkeypatch):
    root, spec, pins = model_bundle
    app = _app(root, spec, pins, "off")
    _worker(monkeypatch, spec, app)

    def detach(*_):
        app.state.search_service.quest_projection_repository._scaling_index = None

    monkeypatch.setattr(verify, "exercise", detach)
    with pytest.raises(ValueError, match="activation changed"):
        verify._run(_args(root, pins), root.parent, "test", "off", {})
    events = [json.loads(line) for line in (root.parent / "test.jsonl").read_bytes().splitlines()]
    assert events[-1]["phase"] == "models"
    assert events[-1]["loaded_models"]["scaling"] == sorted(MAIN)


@pytest.mark.parametrize("mode", ["off", "upload", "similar", "text"])
def test_worker_report_counts_only_verified_model_mounts(model_bundle, monkeypatch, mode):
    root, spec, pins = model_bundle
    app = _app(root, spec, pins, mode)
    _worker(monkeypatch, spec, app)
    verify._run(_args(root, pins), root.parent, "test", mode, {})
    log = (root.parent / "test.jsonl").read_bytes()
    assert b"word:bell" not in log and b"model.json" not in log
    row = json.loads(log.splitlines()[-1])
    assert row["phase"] == "complete" and row["model_sha256"] == pins
    assert row["loaded_models"] == {
        "intent": sorted(MAIN + GUIDES), "scaling": sorted(MAIN),
        "encoder_layout": [] if mode == "off" else sorted(MAIN),
    }


@pytest.mark.parametrize("key", ["intent", "scaling", "encoder_layout"])
def test_selected_model_does_not_require_the_other_two(model_bundle, key):
    root, spec, approvals = model_bundle
    pins = {key: approvals[key]}
    app = _app(root, spec, pins, "upload")
    observed = loaded_models(app, root, spec, pins)
    assert observed == expected_models(spec, "upload", pins)
    assert {k for k, v in observed.items() if v} == {key}


@pytest.mark.parametrize("change", ["wrong-pin", "no-mounts", "changed-mounts", None])
def test_worker_completion_must_match_its_initial_model_record(model_bundle, monkeypatch, change):
    root, spec, pins = model_bundle
    args = _args(root, pins)
    loaded = expected_models(spec, "text", pins)
    startup = dict(catalog_version=args.catalog_version, phase="models", model_sha256=pins, loaded_models=loaded)
    final = dict(startup, phase="complete", signatures={"query": "ok"})
    events = [dict(phase="before", mode="text"), dict(phase="startup"), startup,
              dict(phase="first", requests=1, errors=0),
              dict(phase="warm", requests=args.rounds, errors=0),
              dict(phase="concurrent", requests=args.rounds, errors=0),
              dict(phase="idle"), dict(phase="wake", requests=1, errors=0),
              dict(phase="lifetime"), final]
    for event in events:
        event.setdefault("catalog_version", args.catalog_version)
    if change == "wrong-pin":
        final["model_sha256"] = {**pins, "intent": "a" * 64}
    elif change == "no-mounts":
        events = [final]
    elif change == "changed-mounts":
        startup["loaded_models"] = {**loaded, "scaling": []}
    path = root.parent / "test.jsonl"
    path.write_text("\n".join(json.dumps(event) for event in events), encoding="utf-8")
    worker = SimpleNamespace(start=lambda: None, is_alive=lambda: False, close=lambda: None, exitcode=0)
    ctx = SimpleNamespace(Process=lambda **kwargs: worker)
    monkeypatch.setattr(verify.multiprocessing, "get_context", lambda *_: ctx)
    monkeypatch.setattr(verify, "counters", lambda *_: {})
    monkeypatch.setattr(verify, "_checkpoint", lambda *_: None)
    signatures = {}
    if change:
        with pytest.raises(ValueError, match="approvals or mounts"):
            verify._start(args, root.parent, "test", "text", signatures)
        assert signatures == {}
    else:
        assert verify._start(args, root.parent, "test", "text", signatures) == loaded
        assert signatures == {"query": "ok"}


@pytest.mark.parametrize("change", ["missing-mount", "changed-approval", None])
def test_parent_summary_checks_each_worker_and_only_logs_relative_inputs(model_bundle, monkeypatch, change):
    root, spec, pins = model_bundle
    args = _args(root, pins)
    monkeypatch.chdir(root.parent)
    monkeypatch.setattr(verify, "arguments", lambda: args)
    monkeypatch.setattr(verify, "sys", SimpleNamespace(platform="linux", version="test"))
    monkeypatch.setattr(verify, "os", SimpleNamespace(getpid=lambda: 1, environ={}))
    monkeypatch.setattr(verify, "socket", SimpleNamespace(if_nameindex=lambda: [(1, "lo")]))
    monkeypatch.setattr(verify, "isolated", lambda *a, **kw: None)
    monkeypatch.setattr(verify, "source_digest", lambda *_: "a" * 64)
    monkeypatch.setattr(verify, "version", lambda *_: "test")
    monkeypatch.setattr(catalog_release, "expectations", lambda *a, **kw: dict(spec))
    monkeypatch.setattr(verify, "registry", lambda *a, **kw: root / "bge/runtime-manifest.json")
    monkeypatch.setattr(verify, "input_digests", lambda *_: {})

    def start(args, out, name, mode, known):
        loaded = loaded_models(_app(root, spec, pins, mode), root, spec, pins)
        if change == "missing-mount":
            loaded["intent"].remove(GUIDES[3])
        if change == "changed-approval":
            (root / "intent/model.json").write_bytes(b"replaced")
        return loaded

    monkeypatch.setattr(verify, "_start", start)
    if change:
        with pytest.raises(ValueError, match="mounts|changed"):
            verify.main()
    else:
        verify.main()
    log = (root.parent / "artifacts/rag/capacity/demo/workers.jsonl").read_bytes()
    rows = [json.loads(line) for line in log.splitlines()]
    assert all(rows[0]["options"][key + "_sha256"] == pin for key, pin in pins.items())
    assert len(rows[0]["sha256"]) == 6
    assert all(not Path(name).is_absolute() for name in rows[0]["sha256"])
    assert (rows[-1]["phase"] == "complete") is (change is None)
    if change is None:
        assert rows[-1]["model_sha256"] == pins
        assert rows[-1]["loaded_models"] == {
            name: expected_models(spec, mode, pins) for name, mode in verify.PLAN
        }

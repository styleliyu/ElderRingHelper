"""The Linux rehearsal accepts only separately pinned, text-only guides."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.evaluation import catalog_release

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from scripts import verify_visual_capacity as verify, visual_capacity_inputs as inputs
    from scripts.visual_capacity_probes import execute, mounted, requests_for


def _write(path, payload):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(json.dumps(payload, ensure_ascii=False).encode())
    return path


def _guide(bundle, ds):
    release = dict(identity=dict(game="eldenring", dataset=ds, release="edition-1"), scope="excerpt",
                   languages=["zh-CN", "en"], baseline=None, label_en="Test Guide")
    row = dict(id=ds, label="潮汐指南", version="edition-1", publication=release)
    for layer, prefix in (("rag", "p1-"), ("detail", "p5-")):
        root = bundle / "release" / ds / layer
        build = row[layer + "_build_id"] = prefix + "a" * 16
        db = _write(root / build / "knowledge.sqlite3", [ds, layer])
        sha = release[layer + "_sha256"] = inputs.digest(db)
        _write(root / build / "serving-reads.sqlite3", [ds, layer, "projection"])
        manifest = dict(active_build_id=build, database_sha256=sha, database_path=f"{build}/knowledge.sqlite3")
        if layer == "rag":
            _write(root / build / "hybrid/vector-manifest.json", dict(
                build_id=build, database_sha256=sha, plan_id="edition-1", selection={"dataset_id": ds},
            ))
        else:
            manifest.update(rag_baseline=dict(build_id=row["rag_build_id"], database_sha256=release["rag_sha256"]))
        _write(root / "current-manifest.json", manifest)
    pin = _write(bundle / "pins" / f"{ds}.json", dict(
        format="mod-guide-pin-v1", publication=release, label=row["label"], total=1,
        query="潮钟", entity_id=f"er:mechanic:{ds}-bell", rag_build_id=row["rag_build_id"],
        detail_build_id=row["detail_build_id"], report_sha256="1" * 64, transfer_sha256="2" * 64,
    ))
    return row, pin


@pytest.fixture
def catalog_version():
    return inputs.RELEASE


@pytest.fixture
def bundle(tmp_path, monkeypatch, catalog_version):
    root, out = tmp_path / "bundle", tmp_path / "out"
    out.mkdir()
    monkeypatch.setattr(inputs, "_read_only", lambda path: True)
    versions = {key: catalog_release.expectations(key) for key in inputs.CATALOG_VERSIONS}
    spec = versions[catalog_version]
    base = {layer + "_sha256": spec["eldenring"][layer][1] for layer in ("rag", "detail")}
    rows = []
    for name in spec.keys() - {"baseline"}:
        _write(root / "m1" / name / "visual-manifest.json", {})
        _write(root / "m2" / name / "icon-manifest.json", {})
        if name == "eldenring":
            continue
        item = spec[name]
        (root / "images" / name).mkdir(parents=True)
        item["aliases_sha256"] = inputs.digest(_write(root / "images" / f"{name}.json", {}))
        _write(root / "release" / name / "rag" / item["rag"][0] / "hybrid/vector-manifest.json", {})
        (root / "release" / name / "detail").mkdir()
        rows.append(dict(id=name, rag_build_id=item["rag"][0], detail_build_id=item["detail"][0],
                         publication={layer + "_sha256": item[layer][1] for layer in ("rag", "detail")}))
    monkeypatch.setattr(catalog_release, "MANIFEST", _write(tmp_path / "catalog.json", versions))
    (root / "data").mkdir()
    _write(root / "bge/runtime-manifest.json", {})
    (root / "sample.rgb").write_bytes(bytes(224 * 224 * 3))
    guides, pins = zip(_guide(root, "island-guide"), _guide(root, "tidal-guide"))
    _write(root / "release/registry.json", dict(schema_version=2, base=base, datasets=rows + list(guides)))
    return root, out, pins


def test_guide_pin_paths_must_be_regular_independent_and_on_read_only_mounts(bundle, tmp_path, monkeypatch):
    root, _, pins = bundle
    assert inputs.guide_paths(root, (pins[0], pins[1].relative_to(root))) == pins
    for path in (_write(tmp_path / "elsewhere", {}), root / "release/registry.json", root / "pins",
                 _write(root / "data/test.json", {}), root / "pins/../pins/island-guide.json"):
        with pytest.raises(ValueError):
            inputs.guide_paths(root, (path,))
    for writable in (root, pins[0]):
        monkeypatch.setattr(inputs, "_read_only", lambda path: path != writable)
        with pytest.raises(ValueError, match="read-only"):
            inputs.guide_paths(root, pins)
    assert inputs.guide_paths(root, ()) == ()


def test_guide_pins_require_read_only_filesystem_flags_on_each_path(tmp_path, monkeypatch):
    pin = _write(tmp_path / "pins/test.json", {})
    flags = {tmp_path: 5, pin: 4}
    monkeypatch.setattr(inputs, "os", SimpleNamespace(
        ST_RDONLY=1, statvfs=lambda path: SimpleNamespace(f_flag=flags[path]),
    ))
    with pytest.raises(ValueError, match="read-only"):
        inputs.guide_paths(tmp_path, (pin,))
    flags[pin] = 5
    assert inputs.guide_paths(tmp_path, (pin,)) == (pin,)


def test_registry_is_relocated_without_inventing_images_or_changing_source(bundle):
    root, out, pins = bundle
    original = root / "release/registry.json"
    before = original.read_bytes()
    for incomplete in ((), pins[:1], pins[:1] * 2):
        with pytest.raises(ValueError):
            inputs.registry(root, out, guide_pins=incomplete)
    registered = inputs.registry(root, out, guide_pins=pins)
    for row in json.loads(registered.read_bytes())["datasets"]:
        name = row["id"]
        if name.endswith("-guide"):
            assert not {"image_mapping_manifest", "images_root"}.intersection(row)
            assert Path(row["data_root"]) == root / "release" / name
        else:
            assert Path(row["images_root"]) == root / "images" / name
        assert Path(row["vector_manifest_path"]).is_relative_to(root / "release" / name / "rag")
        assert Path(row["feedback_root"]) == out / "feedback" / name
    assert original.read_bytes() == before


@pytest.mark.parametrize("catalog_version", ["player-v4", "player-v5"])
def test_other_catalog_is_rejected_even_when_both_build_directories_exist(bundle, catalog_version):
    root, out, pins = bundle
    other = "player-v4" if catalog_version == "player-v5" else "player-v5"
    for name in ("convergence", "the-hollow-throne"):
        build = catalog_release.expectations(other)[name]["rag"][0]
        _write(root / "release" / name / "rag" / build / "hybrid/vector-manifest.json", {})
    with pytest.raises(ValueError, match="eldenring/rag: base mismatch"):
        inputs.registry(root, out, guide_pins=pins, catalog_version=other)


def test_registry_rejects_ambiguous_keys_before_any_copy(bundle):
    root, out, pins = bundle
    path = root / "release/registry.json"
    path.write_bytes(b'{"schema_version": 1,' + path.read_bytes()[1:])
    with pytest.raises(ValueError, match="duplicate registry"):
        inputs.registry(root, out, guide_pins=pins)
    assert not (out / "registry.json").exists()


@pytest.mark.parametrize("change", [
    {"images_root": "foreign"}, {"image_mapping_manifest": "foreign"}, {"overlay_base": {}},
    {"require_hybrid": False}, {"version": "another"}, {"publication": {}}, {"detail_build_id": "wrong"},
])
def test_unapproved_guide_registry_cannot_be_corrected_by_relocation(bundle, change):
    root, out, pins = bundle
    path = root / "release/registry.json"
    data = json.loads(path.read_bytes())
    data["datasets"][-1].update(change)
    _write(path, data)
    with pytest.raises(ValueError, match="tidal-guide"):
        inputs.registry(root, out, guide_pins=pins)


@pytest.mark.parametrize("artifact", ["rag", "detail", "vector"])
def test_reject_swapped_database_or_foreign_vectors_even_with_matching_registry(bundle, artifact):
    root, _, pins = bundle
    spec = catalog_release.expectations(inputs.RELEASE, guide_pins=pins)
    guide = root / "release/tidal-guide"
    if artifact == "vector":
        path = next(guide.rglob("vector-manifest.json"))
        _write(path, {**json.loads(path.read_bytes()), "selection": {"dataset_id": "other-guide"}})
    else:
        next((guide / artifact).rglob("knowledge.sqlite3")).write_bytes(b"changed")
    with pytest.raises(ValueError, match="differs from guide pin"):
        inputs.input_digests(root, spec, pins)


@pytest.mark.parametrize("catalog_version,change", [
    ("player-v4", None), ("player-v5", None), ("player-v4", "pin"), ("player-v4", "source"),
    ("player-v4", "registered"), ("player-v4", "projection"),
])
def test_cli_pins_are_rechecked_and_private_probes_stay_out_of_reports(bundle, monkeypatch, change, catalog_version):
    root, _, pins = bundle
    monkeypatch.chdir(root.parent)
    argv = ["--bundle", str(root), "--run", "demo"]
    assert verify.arguments(argv).guide_pin == ()
    if catalog_version == "player-v5":
        argv.extend(("--catalog-version", catalog_version))
    for pin in pins:
        argv.extend(("--guide-pin", str(pin)))
    monkeypatch.setattr(verify, "arguments", lambda parse=verify.arguments: parse(argv))
    monkeypatch.setattr(verify, "sys", SimpleNamespace(platform="linux", version="test"))
    monkeypatch.setattr(verify, "os", SimpleNamespace(getpid=lambda: 1, environ={}))
    monkeypatch.setattr(verify, "socket", SimpleNamespace(if_nameindex=lambda: [(1, "lo")]))
    monkeypatch.setattr(verify, "isolated", lambda *a, **kw: None)
    monkeypatch.setattr(verify, "source_digest", lambda *_: "a" * 64)
    monkeypatch.setattr(verify, "version", lambda *_: "test")
    stages = []
    pin_sha = sha256(pins[0].read_bytes()).hexdigest()

    def start(args, out, name, mode, known):
        assert args.guide_pin == pins
        assert args.catalog_version == catalog_version
        stages.append(name)
        if len(stages) == 1 and change:
            path = {"pin": pins[0], "source": root / "release/registry.json", "registered": out / "registry.json",
                    "projection": next((root / "release/tidal-guide").rglob("serving-reads.sqlite3"))}[change]
            path.write_bytes(path.read_bytes() + b" ")

    monkeypatch.setattr(verify, "_start", start)
    if change:
        with pytest.raises(ValueError, match="changed"):
            verify.main()
    else:
        verify.main()
    assert len(stages) == (1 if change in {"pin", "source", "registered"} else len(verify.PLAN))
    log = root.parent / "artifacts/rag/capacity/demo/workers.jsonl"
    events = [json.loads(line) for line in log.read_bytes().splitlines()]
    assert (events[-1]["phase"] == "complete") == (change is None)
    assert all(event["catalog_version"] == catalog_version for event in events)
    assert events[0]["options"]["catalog_version"] == catalog_version
    for dataset, expected in catalog_release.expectations(catalog_version).items():
        assert events[0]["expected"][dataset] == expected
    hashes = events[0]["sha256"]
    assert hashes["pins/island-guide.json"] == pin_sha
    assert len([name for name in hashes if name.startswith(("m1/", "m2/"))]) == 6
    assert len([name for name in hashes if name.endswith("/knowledge.sqlite3")]) == 4
    assert not any(word in json.dumps(events, ensure_ascii=False) for word in ("潮钟", "er:mechanic:", str(root)))


@pytest.mark.parametrize("catalog_version", ["player-v4", "player-v5"])
def test_worker_opens_all_pinned_releases_and_excludes_baseline_from_probes(bundle, monkeypatch, catalog_version):
    from fastapi import FastAPI

    root, out, pins = bundle
    expected = catalog_release.expectations(catalog_version, guide_pins=pins)
    expected.pop("baseline")
    monkeypatch.setattr(verify, "counters", lambda *_: {})
    monkeypatch.setattr(verify, "_checkpoint", lambda *_: None)
    monkeypatch.setattr(verify, "bind", lambda *_: None)
    monkeypatch.setattr(verify, "application", lambda *_: FastAPI())
    tested = []

    def exercise(client, spec, mode, sample, args, log, known):
        assert spec == expected
        tested.append(mode)

    monkeypatch.setattr(verify, "exercise", exercise)
    args = SimpleNamespace(bundle=root, guide_pin=pins)
    if catalog_version == "player-v5":
        args.catalog_version = catalog_version
    verify._run(args, out, "restart", "upload", {})
    assert tested == ["upload"]
    events = [json.loads(line) for line in (out / "restart.jsonl").read_bytes().splitlines()]
    assert events[-1]["phase"] == "complete"
    assert all(event["catalog_version"] == catalog_version for event in events)


@pytest.mark.parametrize("key", ["icon_search", "visual_search", "similar_icons", "dataset_comparison"])
def test_guide_cannot_gain_visual_or_comparison_capabilities(key):
    name = "tidal-guide"
    row = dict(id=name, api_prefix="/datasets/" + name, available=True,
               capabilities={"hybrid": True, "catalog": True, "detail": True, key: True})
    response = SimpleNamespace(status_code=200, json=lambda: {"datasets": [row]})
    client = SimpleNamespace(get=lambda *a, **kw: response)
    with pytest.raises(ValueError, match="wrong capabilities"):
        mounted(client, {name}, "upload", guides=frozenset({name}))


def test_each_guide_request_rejects_foreign_or_illustrated_results():
    spec = dict(publication={}, entity_id="g", query="query", rag=["r", ""], detail=["d", ""], total=1)
    probes = requests_for("upload", "sample", gate=True, guide=spec)
    assert set(probes) == {"search", "catalog", "detail"}
    for key, doc in [
        ("search", dict(build_id="r", status="ok", total=1, ordered_result_ids=["other"],
                        groups=[dict(results=[dict(entity_id="g")])])),
        ("search", dict(build_id="r", status="ok", total=1, ordered_result_ids=["g"],
                        groups=[dict(results=[dict(entity_id="g", image={"x": 1})])])),
        ("catalog", dict(build_id="d", total=1, items=[dict(id="g", image={"x": 1})])),
        ("catalog", dict(build_id="d", total=1, items=[dict(id="g")], mod_diff_applicable=True)),
        ("detail", dict(build_id="d", entry=dict(entity_id="other"))),
        ("detail", dict(build_id="d", entry=dict(entity_id="g"), image={"x": 1})),
        ("detail", dict(build_id="d", entry=dict(entity_id="g"), sections=[dict(kind="dataset_diff")])),
    ]:
        response = SimpleNamespace(status_code=200, content=b"sample", json=lambda: doc)
        client = SimpleNamespace(request=lambda *a, **kw: response)
        assert not execute(client, "tidal-guide", spec, key, probes[key])["ok"]

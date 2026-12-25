"""Offline checks for opt-in, standalone bilingual guide projections."""
from __future__ import annotations

from hashlib import sha256
import json
import shutil
import sys

import numpy as np
import pytest

from elden_rag.evaluation import catalog_release as release
from elden_rag.evaluation.build import derived
from elden_rag.evaluation.build.mod_guide import build_guide, pin_guide, stage_guide
from elden_rag.evaluation.guide_release import guide_expectations
from scripts import check_serving_tree as tree
from scripts.smoke_catalog_release import verify_guide_api
from .test_serving_copy import _inputs


GUIDE = "tidal-guide"
ENTITY = f"er:mechanic:{GUIDE}-bell"


def _write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def _pin(folder, name=GUIDE, **changes):
    publication = dict(
        identity=dict(game="eldenring", dataset=name, release="guide-2026-01-01"),
        scope="excerpt", baseline=None, languages=["zh-CN", "en"], label_en="Tide Guide",
        rag_sha256="1" * 64, detail_sha256="2" * 64,
    )
    return _write(folder / f"{name}.json", {
        "format": "mod-guide-pin-v1", "publication": publication, "label": "潮汐指南",
        "total": 1, "entity_id": f"er:mechanic:{name}-bell", "query": "潮钟",
        "rag_build_id": "p1-" + "a" * 16, "detail_build_id": "p5-" + "b" * 16,
        "report_sha256": "3" * 64, "transfer_sha256": "4" * 64, **changes,
    })


def test_guides_are_opt_in_and_cannot_override_the_three_bound_datasets(tmp_path):
    a, b = _pin(tmp_path), _pin(tmp_path, "garden-guide")
    for version in ("player-v3", "player-v4"):
        base = release.expectations(version)
        extended = release.expectations(version, guide_pins=(b, a))
        assert extended.keys() - base.keys() == {GUIDE, "garden-guide"}
        assert all(extended[k] == v for k, v in base.items())
        assert release.expectations(version) == base
    with pytest.raises(ValueError, match="duplicate"):
        release.expectations(guide_pins=(a, a))
    with pytest.raises(ValueError):
        release.expectations("v031", guide_pins=(a,))


@pytest.fixture
def registry(tmp_path, monkeypatch):
    pin = _pin(tmp_path)
    data = release.expectations(guide_pins=(pin,))
    base = {k + "_sha256": data["eldenring"][k][1] for k in ("rag", "detail")}
    rows = []
    for name in ("convergence", "the-hollow-throne"):
        spec = data[name]
        aliases = _write(tmp_path / f"{name}.json", {})
        spec["aliases_sha256"] = sha256(aliases.read_bytes()).hexdigest()
        rows.append(dict(
            id=name, rag_build_id=spec["rag"][0], detail_build_id=spec["detail"][0],
            publication={k + "_sha256": spec[k][1] for k in ("rag", "detail")},
            image_mapping_manifest=str(aliases),
        ))
    guide = data.pop(GUIDE)
    rows.append(dict(
        id=GUIDE, label=guide["label"], version=guide["publication"]["identity"]["release"],
        publication=guide["publication"], rag_build_id=guide["rag"][0], detail_build_id=guide["detail"][0],
    ))
    monkeypatch.setattr(release, "MANIFEST", _write(tmp_path / "catalog.json", {"player-v3": data}))
    path = _write(tmp_path / "registry.json", dict(schema_version=2, base=base, datasets=rows))
    return path, pin


def test_registry_requires_explicit_pins_and_preserves_image_checks(registry):
    path, pin = registry
    with pytest.raises(ValueError, match="dataset_set"):
        release.check_registry(path)
    result = release.check_registry(path, guide_pins=(pin,))
    assert set(result["image_mapping"]) == {"convergence", "the-hollow-throne"}
    assert all(result["bindings"][f"{GUIDE}/{k}"]["loaded"] for k in ("rag", "detail"))
    data = json.loads(path.read_bytes())
    data["datasets"][0].pop("image_mapping_manifest")
    with pytest.raises(ValueError, match="image aliases missing"):
        release.check_registry(_write(path, data), guide_pins=(pin,))


@pytest.mark.parametrize("changes", [
    {"id": "different-guide"}, {"label": "Other"}, {"version": "other"}, {"images_root": "assets"},
    {"image_mapping_manifest": "image.json"}, {"overlay_isolated": True}, {"overlay_base": {}},
    {"detail_build_id": "wrong"}, {"rag_build_id": "wrong"}, {"require_hybrid": False},
])
def test_registry_rejects_guide_drift(registry, changes):
    path, pin = registry
    data = json.loads(path.read_bytes())
    data["datasets"][-1].update(changes)
    assert not release.check_registry(_write(path, data), guide_pins=(pin,), raise_on_error=False)["ok"]


@pytest.mark.parametrize("changes", [
    {"identity": {"game": "eldenring", "dataset": "other-guide", "release": "guide-2026-01-01"}},
    {"scope": "overlay"}, {"baseline": {}}, {"label_en": "Other"}, {"languages": ["en"]},
    {"rag_sha256": "b" * 64}, {"detail_sha256": "d" * 64},
])
def test_registry_compares_the_complete_guide_publication(registry, changes):
    path, pin = registry
    data = json.loads(path.read_bytes())
    data["datasets"][-1]["publication"].update(changes)
    with pytest.raises(ValueError, match="guide publication mismatch"):
        release.check_registry(_write(path, data), guide_pins=(pin,))


def test_guide_audit_needs_a_real_hit_and_no_images(tmp_path):
    pin = _pin(tmp_path)
    rows = {}
    for name, spec in release.expectations(guide_pins=(pin,)).items():
        if name == "baseline":
            continue
        n = spec["total"]
        ids = [ENTITY] if name == GUIDE else list(range(n))
        rows[name] = dict(
            dataset_id=name, build_id=spec["detail"][0], search_probes={}, category_filter_matrix={},
            catalog=dict(failed_pages=[], duplicate_count=0, expected_total=n, fetched_unique=n, ids=ids),
            detail_scan=dict(ids=ids, failed_count=0, skipped_count=0), ssr_audit=dict(failed=[], hits=[]),
            image_http_spot_check=dict(checked=0, ok=0, failed=[]), findings_by_section_and_reason={},
            unknown_diff_fields_top40=[], unknown_diff_labels_top40=[], novel_acq_phrases_top30=[],
        )
    report = dict(dataset_count=len(rows), datasets=rows)
    assert release.violations(report, 0) == ["dataset-set"]
    assert release.violations(report, 0, guide_pins=(pin,)) == [f"{GUIDE}/probe"]
    rows[GUIDE]["search_probes"] = {"潮钟": {"top3": [ENTITY]}}
    assert not release.violations(report, 0, guide_pins=(pin,))
    rows[GUIDE]["image_coverage_by_type"] = {"item": {"with_image": 1}}
    assert release.violations(report, 0, guide_pins=(pin,)) == [f"{GUIDE}/image"]


@pytest.fixture
def package(tmp_path, monkeypatch, request):
    source, package = tmp_path / "source", tmp_path / "tree" / GUIDE
    source.mkdir()
    entry = _write(source / "entries.jsonl", dict(
        slug="bell", kind="mechanic", zh="潮钟", en="Tide Bell", aliases=["Island Chime"],
        summary_zh="敲钟可改变水位。", summary_en="Use the bell to change the tide.",
        sources=[dict(url="https://example.org/tide", locator="Tide", revision="2026")],
    ))
    _write(source / "manifest.json", dict(
        format="mod-guide-v1", purpose=getattr(request, "param", "evaluation"),
        dataset=GUIDE, edition="guide-2026-01-01",
        captured_at="2026-01-01", label="潮汐指南", label_en="Tide Guide", source_hosts=["example.org"],
        license="original guide", uses=["local", "display"], reviewed=True,
        entries_sha256=sha256(entry.read_bytes()).hexdigest(),
    ))
    monkeypatch.setattr(derived, "encode_chunks", lambda *args, **kwargs: np.eye(2, dtype=np.float32))
    vectors = dict(
        candidate=dict(candidate_id="test", model_id="example/test", revision="a" * 40,
                       embedding_dimension=2, max_sequence_length=32),
        protocol=dict(device="cpu", dtype="float32", max_input_tokens=32, primary_batch_size=2,
                      fallback_batch_sizes=[], query_instruction_modes=["plain"],
                      official_zh_retrieval_instruction=""),
        selection={"runtime_manifest_path": str(tmp_path / "test-runtime.json")}, chunk_schema_sha256="b" * 64,
    )
    builds = build_guide(source, package, vectors=vectors)
    pin = _pin(tmp_path, rag_build_id=builds["rag_build_id"], detail_build_id=builds["detail_build_id"],
               publication=json.loads((package / "publication.json").read_bytes()))
    return package, pin


def test_guide_copied_only_on_request_and_verified_before_writing(package):
    path, pin = package
    root, copied = path.parent, path.parent.parent / "copy"
    _inputs(root)
    with pytest.raises(ValueError, match="unexpected"):
        tree.copy_serving_inputs(root, copied, catalog_version="player-v4")
    assert not copied.exists()
    tree.copy_serving_inputs(root, copied, catalog_version="player-v4", guide_pins=(pin,))
    assert len(list(copied.rglob("knowledge.sqlite3"))) == 10
    assert not list(copied.rglob("serving-reads.sqlite3"))
    assert len(list(path.rglob("serving-reads.sqlite3"))) == 2


@pytest.mark.parametrize("field", ["overlay_base", "rag_baseline", "database_path", "image_mapping_manifest"])
def test_bad_guide_manifest_rejected_before_copy(package, field):
    path, pin = package
    root, copied = path.parent, path.parent.parent / "copy"
    _inputs(root)
    pointer = path / "detail/current-manifest.json"
    _write(pointer, {**json.loads(pointer.read_bytes()), field: {}})
    with pytest.raises(ValueError, match=GUIDE):
        tree.copy_serving_inputs(root, copied, catalog_version="player-v4", guide_pins=(pin,))
    assert not copied.exists()


def test_real_guide_projections_can_be_rebuilt_relocated_and_probed(package, monkeypatch):
    path, pin = package
    root = path.parent
    spec = release.expectations(guide_pins=(pin,))[GUIDE]
    # Keep a tiny independent baseline so the guide exercises both readers without private game inputs.
    baseline = {layer: spec[layer] for layer in ("rag", "detail")}
    catalog = _write(root.parent / "catalog.json", {"player-v3": {"baseline": baseline}})
    monkeypatch.setattr(release, "MANIFEST", catalog)
    for layer in baseline:
        shutil.copytree(path / layer, root / "baseline" / layer)
    for old in root.rglob("serving-reads.sqlite3"):
        old.unlink()
    tree.build_serving_reads(root, guide_pins=(pin,))
    moved = root.rename(root.with_name("relocated"))
    report = release.inspect_serving_tree(moved, guide_pins=(pin,))
    assert report["ok"], report["errors"]
    item = report["datasets"][GUIDE]
    assert all(item[k]["loaded"] for k in (
        "structured_search", "fuzzy", "vector", "serving_reads_detail", "serving_reads_rag", "catalog",
    ))
    assert item["rag_probe"]["chunks"] == 2 and item["rag_probe"]["entity_id"] == ENTITY
    assert item["detail_probe"]["found"] and item["detail_probe"]["entity_id"] == ENTITY
    original = json.loads(pin.read_bytes())
    _write(pin, {**original, "entity_id": ENTITY + "-missing"})
    bad = release.inspect_serving_tree(moved, guide_pins=(pin,))
    assert not bad["ok"] and any("probe missing" in reason for reason in bad["errors"])
    _write(pin, original)
    hybrid = moved / GUIDE / "rag" / spec["rag"][0] / "hybrid"
    manifest = hybrid / "vector-manifest.json"
    previous = json.loads(manifest.read_bytes())
    _write(manifest, {**previous, "selection": {"dataset_id": "foreign-guide"}})
    bad = release.inspect_serving_tree(moved, guide_pins=(pin,))
    assert not bad["ok"] and bad["datasets"][GUIDE]["vector"]["fallback_reason"] == "guide_vector_binding_mismatch"
    manifest.write_bytes(b"{")
    bad = release.inspect_serving_tree(moved, guide_pins=(pin,))
    assert not bad["ok"] and bad["datasets"][GUIDE]["vector"]["fallback_reason"] == "guide_vector_invalid"
    _write(manifest, previous)
    (hybrid / "sidecar.json").write_text("{}", encoding="utf-8")
    bad = release.inspect_serving_tree(moved, guide_pins=(pin,))
    assert not bad["ok"] and bad["datasets"][GUIDE]["vector"]["fallback_reason"] == "guide_vector_invalid"


def test_subprocess_uses_the_explicit_pins(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    (root / GUIDE / "rag").mkdir(parents=True)
    monkeypatch.setenv("PYTHONPATH", str(release.REPO_ROOT / "src"))
    report = release.inspect_serving_tree_subprocess(root, guide_pins=(_pin(tmp_path),))
    assert not report["ok"]
    assert report["errors"] == [f"{GUIDE}/rag: missing guide manifest"]


@pytest.mark.parametrize("with_guides", [True, False])
def test_cli_propagates_each_pin_through_copy_build_and_relocation(tmp_path, monkeypatch, with_guides):
    root, dest, output = tmp_path / "tree", tmp_path / "fresh", tmp_path / "results.json"
    root.mkdir()
    pins = (_pin(tmp_path), _pin(tmp_path, "forest-guide")) if with_guides else ()
    calls = []

    def copy(original, target, *, catalog_version, guide_pins):
        assert original == root and target == dest
        target.mkdir()
        calls.append(("copy", guide_pins))

    def build(target, *, catalog_version, guide_pins):
        assert target == dest
        calls.append(("build", guide_pins))

    def inspect(target, *, guide_pins, **kwargs):
        assert target.is_dir()
        calls.append(("inspect" if target == dest else "relocate", guide_pins))
        return {"ok": True, "files": [], "errors": []}

    monkeypatch.setattr(tree, "copy_serving_inputs", copy)
    monkeypatch.setattr(tree, "build_serving_reads", build)
    monkeypatch.setattr(tree, "inspect_serving_tree_subprocess", inspect)
    argv = ["check", str(root), "--build-to", str(dest), "--verify-relocation", "--report", str(output)]
    for pin in pins:
        argv.extend(("--guide-pin", str(pin)))
    monkeypatch.setattr(sys, "argv", argv)
    assert tree.main() == 0 and dest.is_dir()
    assert json.loads(output.read_bytes())["relocation_verified"]
    assert calls == [(stage, pins) for stage in ("copy", "build", "inspect", "relocate")]


def test_cli_resolves_embedded_pin_against_the_temporary_tree(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    root.mkdir()
    pin = _pin(root)
    visits = []

    def check(target, *, guide_pins, **kwargs):
        assert guide_pins == (target / pin.name,)
        assert guide_pins[0].is_file()
        visits.append(target)
        return {"ok": True, "files": [], "errors": []}

    monkeypatch.setattr(tree, "inspect_serving_tree_subprocess", check)
    monkeypatch.setattr(sys, "argv", ["check", str(root), "--guide-pin", str(pin),
                                     "--verify-relocation", "--report", str(tmp_path / "out.json")])
    assert tree.main() == 0
    assert visits[0] == root and visits[1] != root and pin.is_file()


def test_unapproved_fixture_cannot_generate_release_pins(package, tmp_path):
    root, _ = package
    with pytest.raises(ValueError, match="evaluation"):
        pin_guide(root, tmp_path / "source", tmp_path / "not-written.json",
                  approval=sha256((root / "report.json").read_bytes()).hexdigest())
    assert not (tmp_path / "not-written.json").exists()


@pytest.mark.parametrize("package", ["release"], indirect=True)
def test_pins_and_registration_enforce_the_same_actual_prepared_package(package, tmp_path, monkeypatch):
    from elden_rag.retrieval.structured import StructuredRetriever

    root, _ = package
    receipt = sha256((root / "report.json").read_bytes()).hexdigest()
    source, path = tmp_path / "source", tmp_path / "expected.json"
    pin_guide(root, source, path, approval=receipt)
    expected = guide_expectations((path,))[GUIDE]
    assert expected["entity_id"] == ENTITY and expected["query"] == "潮钟"
    assert expected["total"] == 1
    base = dict(identity=dict(game="eldenring", dataset="eldenring", release="test-base"),
                scope="excerpt", languages=["en"], label_en="Base", rag_sha256="1"*64, detail_sha256="2"*64)
    current = _write(tmp_path / "current.json", dict(schema_version=2, base=base, datasets=[]))
    output = tmp_path / "new.json"
    args = dict(directory=root, source=source, approval=receipt,
                runtime=_write(tmp_path / "test-runtime.json", {}), feedback=tmp_path / "feedback")
    stage_guide(current, output, **args)
    row, = json.loads(output.read_bytes())["datasets"]
    assert row["publication"] == expected["publication"] and row["id"] == GUIDE
    assert not json.loads(current.read_bytes())["datasets"]
    with pytest.raises(ValueError, match="withdraw existing"):
        stage_guide(output, tmp_path / "duplicate.json", **args)
    monkeypatch.setattr(StructuredRetriever, "_projection_binding", lambda self: {"rules": "incompatible"})
    with pytest.raises(ValueError, match="structured search"):
        pin_guide(root, source, tmp_path / "invalid.json", approval=receipt)
    with pytest.raises(ValueError, match="structured search"):
        stage_guide(current, tmp_path / "invalid.json", **args)
    assert not (tmp_path / "invalid.json").exists()


def test_release_smoke_requires_the_approved_guide_its_sources_and_its_own_translation(tmp_path):
    expected = guide_expectations((_pin(tmp_path),))[GUIDE]
    pub = expected["publication"]
    row = {**pub, "id": GUIDE, "label": expected["label"], "release": pub["identity"],
           "version": pub["identity"]["release"], "capabilities": dict(hybrid=True, catalog=True, detail=True)}
    entry = dict(entity_id=ENTITY, name_zh="潮钟", name_en="Tide Bell", subcategory="mod_guide",
                 description="可改变水位。")
    english = dict(text="Use the bell.", owner_entity_id=ENTITY, language="en")
    overview = dict(kind="overview", source_refs=[dict(url="https://example.org/tide", revision="v1")])
    detail = dict(build_id=expected["detail"][0], entry=entry, sections=[
        overview, dict(kind="evidence", data=dict(items=[english])),
    ])
    search = dict(ordered_result_ids=[ENTITY])
    verify_guide_api(row, expected, {}, search, detail)
    for field, replacement in [
        ("version", "stale"), ("capabilities", {**row["capabilities"], "icon_search": True}),
        ("baseline", pub["identity"]), ("scope", "overlay"),
    ]:
        with pytest.raises(ValueError):
            verify_guide_api({**row, field: replacement}, expected, {}, search, detail)
    with pytest.raises(ValueError):
        verify_guide_api(row, expected, {}, {"ordered_result_ids": ["other"]}, detail)
    english["owner_entity_id"] = "other"
    with pytest.raises(ValueError):
        verify_guide_api(row, expected, {}, search, detail)
    english["owner_entity_id"] = ENTITY
    overview["source_refs"] = []
    with pytest.raises(ValueError):
        verify_guide_api(row, expected, {}, search, detail)

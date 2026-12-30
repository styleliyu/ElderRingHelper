"""M02 original-game projection boundaries. All inputs are synthetic."""
from __future__ import annotations

from contextlib import closing, nullcontext
from hashlib import sha256
import json
import sqlite3
from types import SimpleNamespace

import pytest

from elden_rag.evaluation import map_calibration as mc
from elden_rag.evaluation.wiki_evidence import token
from scripts import audit_wiki_map_calibration as cli


pytestmark = pytest.mark.synthetic_contract
DIRECT = "m60_28_64_00"
LEGACY = "m30_01_00_00"
XYZ = (0.0, 0.0, 0.0)
SECRET = "private-synthetic-label"


def _anchor(**changes):
    return {
        "isBasePoint": 1,
        "srcAreaNo": 30, "srcGridXNo": 1, "srcGridZNo": 0,
        "dstAreaNo": 60, "dstGridXNo": 28, "dstGridZNo": 64,
        **{side + "Pos" + axis: 0 for side in ("src", "dst") for axis in "XYZ"},
        **changes,
    }


def _xml(rows='<row id="1" dstPosX="1.5"/>'):
    fields = "".join(f'<field name="{key}" defaultValue="{value}"/>' for key, value in _anchor().items())
    return (
        '<param><filename>WorldMapLegacyConvParam.param</filename><game>ER</game>'
        '<type>WORLD_MAP_LEGACY_CONV_PARAM_ST</type>'
        f'<fields>{fields}</fields><rows>{rows}</rows></param>'
    ).encode()


@pytest.mark.parametrize(("rows", "status"), [
    (None, "conversion_not_supplied"),
    ([], "no_anchor"),
    ([_anchor(isBasePoint=0)], "no_anchor"),
    ([_anchor(dstAreaNo=12)], "indirect_only"),
    ([_anchor(srcGridXNo=2)], "no_anchor"),
    ([_anchor(dstPosZ=1e6)], "outside_atlas"),
    ([_anchor(), _anchor(dstPosX=0.01)], "one_hop"),
    ([_anchor(), _anchor(dstPosX=1)], "conflicting_anchors"),
    ([_anchor(), _anchor(dstPosY=-1)], "conflicting_anchors"),
    ([_anchor(), _anchor(dstAreaNo=61)], "conflicting_anchors"),
])
def test_legacy_geometry_requires_consistent_direct_anchors(rows, status):
    actual, point = mc.Projection(rows).project(mc.Point(LEGACY, XYZ))
    assert actual == status
    assert (point is not None) == (status == "one_hop")


def test_grouping_preserves_occurrences_and_layer_uncertainty():
    references = [
        mc.MapPosition(label=SECRET, note=SECRET, role="reference", x=0, y=0, z=0,
                       map_id=DIRECT, map_layer=layer)
        for layer in ("lands_between", "underground")
    ]
    report = mc.geometry([
        mc.Point(DIRECT, XYZ),
        mc.Point(DIRECT, (-0.0, 0.0, 0.0), "underground"),
        mc.Point(DIRECT, (0.0, 0.0, 129.0)),
        mc.Point("m61_28_64_00", XYZ),
        mc.Point("m60_28_64_01", XYZ),
    ], mc.Projection(None), references)
    assert report["totals"] == {
        "maps": 3, "positions": 5, "distinct_map_xyz": 4, "missing_floor": 5, "with_layer": 1, "missing_layer": 4,
        "positions_by_result": {"direct": 3, "outside_atlas": 1, "unverified_variant": 1},
        "maps_by_result": {"mixed": 1, "direct": 1, "unverified_variant": 1},
        "distinct_by_result": {"direct": 2, "outside_atlas": 1, "unverified_variant": 1},
        "positions_at_reference_xyz": 2, "maps_with_multi_layer_references": 1,
        "geometry_candidates": 3,
    }
    assert report["maps"][DIRECT]["source_layers"] == {"unknown": 2, "underground": 1}
    assert report["maps"][DIRECT]["reference_layers_same_map_id"] == {"lands_between": 1, "underground": 1}
    assert report["maps"][DIRECT]["destination_areas"] == [60]
    assert report["maps"][DIRECT]["floor"] == "unknown"
    with pytest.raises(ValueError, match="invalid_map_id"):
        mc.geometry([mc.Point(SECRET, XYZ)], mc.Projection(None))


@pytest.mark.parametrize("rows", [
    "", '<row id="1"/><row id="1"/>', '<row id="1" dstPosX="inf"/>',
    '<row id="1" srcAreaNo="-1"/>', '<row id="1" isBasePoint="2"/>',
])
def test_reject_malformed_conversion_tables(rows):
    with pytest.raises(ValueError):
        mc._conversion_rows(_xml(rows))


def _write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def vanilla(tmp_path, monkeypatch):
    monkeypatch.setattr(mc, "ROOT", tmp_path)
    digest = sha256(b"rules").hexdigest()
    (tmp_path / "config").mkdir()
    _write(tmp_path / "config/p0_sources.json", {
        "sources": {"local_regulation": {"path": "registered", "revision": "sha256:" + digest}},
    })
    audit = tmp_path / "audit"
    export = audit / "decoded/vanilla-baseline"
    for directory in (tmp_path / "registered", export):
        (directory / "regulation-bin").mkdir(parents=True)
        (directory / "regulation.bin").write_bytes(b"rules")
        (directory / "regulation-bin" / mc._PARAM).write_bytes(b"table")
    (export / "regulation-bin" / (mc._PARAM + ".xml")).write_bytes(_xml())
    _write(audit / "audit-manifest.json", {
        "status": "passed",
        "baseline": {
            "target_vanilla_release": {"game": "eldenring", "dataset": "eldenring", "release": "1"},
            "exact_match": True,
            "checks": [{"check_id": "regulation_vanilla_backup", "exact_match": True,
                        "repo_sha256": digest, "mod_sha256": digest}],
        },
    })
    return audit, sha256(_xml()).hexdigest()


def test_conversion_pair_requires_release_rules_table_and_pinned_xml(vanilla):
    audit, digest = vanilla
    assert mc.load_conversions(audit, digest, "1") == [_anchor(dstPosX=1.5)]
    with pytest.raises(ValueError, match="wrong_vanilla_release"):
        mc.load_conversions(audit, digest, "2")
    with pytest.raises(ValueError, match="conversion_xml_mismatch"):
        mc.load_conversions(audit, "0" * 64, "1")
    export = audit / "decoded/vanilla-baseline"
    (export / "regulation-bin" / mc._PARAM).write_bytes(b"modified")
    with pytest.raises(ValueError, match="wrong_conversion_table"):
        mc.load_conversions(audit, digest, "1")
    (export / "regulation.bin").write_bytes(b"modified")
    with pytest.raises(ValueError, match="unbound_vanilla_rules"):
        mc.load_conversions(audit, digest, "1")


def _observation(key="a", **changes):
    return {
        "evidence_sha256": key * 64, "review": "independent_held_out", "map_id": DIRECT,
        "layer": "lands_between", "floor": 0, "x": 0.0, "y": 0.0, "z": 0.0,
        "pixel_x": 131.0, "pixel_y": 132.0, **changes,
    }


def _checkpoints(*rows):
    return {
        "use": "private_calibration", "frame": "original_l0_10496_v1", "dataset": "eldenring",
        "release": "1", "detail_build": "detail", "conversion_sha256": None, "observations": rows,
    }


def test_errors_are_separate_per_layer_and_floor_and_never_in_sample():
    observations = mc.Checkpoints.model_validate(_checkpoints(
        _observation(),
        _observation("b", x=3.0, pixel_y=128.0),
        _observation("c", floor=1, pixel_x=128.0),
        _observation("d", floor=1, layer="underground", pixel_y=128.0),
        _observation("e", layer="realm_of_shadow"),
        _observation("f", map_id=LEGACY),
    ))
    errors = mc.held_out_errors(observations, mc.Projection([_anchor()]), [DIRECT, LEGACY])
    assert errors["measured"] == 4
    assert errors["skipped"] == {"incompatible_layer": 1, "fitting_anchor": 1}
    first, second, third = errors["groups"]
    assert first["max_px"] == 5.0 and first["rmse_px"] == pytest.approx((25 / 2) ** 0.5)
    assert second["floor"] == 1 and second["rmse_px"] == 4.0
    assert third["layer"] == "underground" and third["rmse_px"] == 3.0


@pytest.mark.parametrize("second", [_observation("b"), _observation(x=1.0)])
def test_reject_reused_evidence_and_duplicate_points(second):
    observations = mc.Checkpoints.model_validate(_checkpoints(_observation(), second))
    with pytest.raises(ValueError, match="duplicate_checkpoint"):
        mc.held_out_errors(observations, mc.Projection(None), [DIRECT])


@pytest.mark.parametrize("changes", [
    {"x": float("inf")}, {"pixel_y": 10496}, {"layer": None},
    {"floor": None}, {"review": "automatic"}, {"unreviewed": True},
])
def test_reject_incomplete_controls(changes):
    with pytest.raises(ValueError):
        mc.Checkpoints.model_validate(_checkpoints(_observation(**changes)))


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    _write(tmp_path / "registry.json", {"base": {"rag_sha256": "r", "detail_sha256": "d"}})
    inventory = tmp_path / "inventory"
    inventory.mkdir()
    selection = SimpleNamespace(
        name="eldenring", root=tmp_path, detail="detail", rag="rag",
        publication=SimpleNamespace(identity=SimpleNamespace(release="1"), detail_sha256="d", rag_sha256="r"),
    )
    _write(inventory / "summary.json", {
        "format": "wiki-inventory-v1",
        "datasets": {"eldenring": {
            "detail_build": "detail", "detail_sha256": "d", "rag_sha256": "r", "version": "1",
            "acquisition": {"geography": {"pickup": {
                "positions": 2, "maps": 1, "distinct_map_xyz": 1, "with_layer": 0,
            }}},
        }},
    })
    with closing(sqlite3.connect(inventory / "evidence.sqlite3")) as ledger, ledger:
        ledger.execute("CREATE TABLE marker(dataset, role, geography_key, map_id, position_key, layer_recorded)")
        for member in ("one", "two"):
            ledger.execute("INSERT INTO marker VALUES ('eldenring','pickup',?,?,?,0)", (
                token("geography", member), DIRECT, token(DIRECT, list(XYZ)),
            ))
    monkeypatch.setattr(mc, "selections", lambda _: [selection])
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE entry_enrichments(build_id, kind, entity_id, visibility, section_json)")
        for member, role in (("one", "pickup"), ("two", "pickup"), ("three", "reference"), ("four", "grace")):
            section = {
                "data": {"positions": [dict(label=SECRET, note=SECRET, role=role, x=0, y=0, z=0, map_id=DIRECT)]},
                "source_refs": [dict(kind="fact", source_id="local_original_game_geography", game_version="1")],
            }
            db.execute("INSERT INTO entry_enrichments VALUES ('detail','geography',?,'local_only',?)",
                       (member, json.dumps(section)))
        detail = SimpleNamespace(
            _connection=db, public_only=False, build_id="detail", manifest={
                "database_sha256": "d", "options": {"detail_game_version": "1"},
                "rag_baseline": {"build_id": "rag", "database_sha256": "r"},
            },
        )
        monkeypatch.setattr(mc, "DetailReadOnlyRepository", SimpleNamespace(open_current=lambda _: nullcontext(detail)))
        yield tmp_path / "registry.json", inventory, detail


def test_private_report_readonly_no_coordinates_or_source_text(inputs, tmp_path):
    registry, inventory, _ = inputs
    evidence = inventory / "evidence.sqlite3"
    original = evidence.read_bytes()
    totals = cli.write_report(registry, inventory, "audit")
    assert totals["geometry_candidates"] == 2 and totals["distinct_map_xyz"] == 1
    assert evidence.read_bytes() == original
    output = tmp_path / "artifacts/rag/wiki-map-calibration/audit/summary.json"
    raw = output.read_text("utf-8")
    assert all(word not in raw for word in (SECRET, "pixel_x", '"x"', "entity_id", str(tmp_path)))
    report = json.loads(raw)
    assert report["publication"] == "not_authorized"
    assert report["registry_sha256"] == sha256(registry.read_bytes()).hexdigest()
    assert report["inventory_summary_sha256"] == sha256((inventory / "summary.json").read_bytes()).hexdigest()
    assert report["excluded_roles"] == {"grace": 1, "reference": 1}
    assert report["held_out"] == {
        "submitted": 0, "measured": 0, "groups": [], "skipped": {}, "review": "no_independent_controls",
    }
    with pytest.raises(ValueError, match="unsafe_output"):
        cli.write_report(registry, inventory, "audit")
    with pytest.raises(ValueError, match="invalid_run"):
        cli.write_report(registry, inventory, "../elsewhere")


def test_wrong_member_rejected_even_with_equal_counts(inputs):
    registry, inventory, _ = inputs
    with closing(sqlite3.connect(inventory / "evidence.sqlite3")) as db, db:
        db.execute("UPDATE marker SET geography_key=?", (token("geography", "one"),))
    with pytest.raises(ValueError, match="evidence_mismatch"):
        mc.audit(registry, inventory)


def test_input_drift_while_serializing_map_report_keeps_the_run_reusable(inputs, tmp_path, monkeypatch):
    registry, inventory, _ = inputs
    dump = json.dump

    def drift(*args, **kwargs):
        dump(*args, **kwargs)
        registry.write_bytes(registry.read_bytes() + b" ")

    with monkeypatch.context() as fault:
        fault.setattr(json, "dump", drift)
        with pytest.raises(ValueError, match="input_changed"):
            cli.write_report(registry, inventory, "late")
    assert not list((tmp_path / "artifacts/rag/wiki-map-calibration").iterdir())
    assert cli.write_report(registry, inventory, "late")["geometry_candidates"] == 2


@pytest.mark.parametrize("change", ["rag", "registry", "during_registry", "during_inventory", "during_ledger"])
def test_calibration_does_not_mix_inventory_and_projection_inputs(inputs, tmp_path, monkeypatch, change):
    registry, inventory, _ = inputs
    header = inventory / "summary.json"
    summary = json.loads(header.read_bytes())
    summary["registry_sha256"] = sha256(registry.read_bytes()).hexdigest()
    _write(header, summary)
    saved = header.read_bytes()
    if change == "rag":
        summary["datasets"]["eldenring"]["rag_sha256"] = "different"
        _write(header, summary)
    elif change == "registry":
        _write(header, dict(summary, registry_sha256="0" * 64))
    else:
        def drift(*args):
            result = mc.audit(*args)
            if change == "during_registry":
                _write(registry, {"changed": True})
            elif change == "during_ledger":
                with closing(sqlite3.connect(inventory / "evidence.sqlite3")) as db, db:
                    db.execute("UPDATE marker SET role='reference'")
            else:
                _write(header, dict(summary, changed=True))
            return result

        monkeypatch.setattr(cli, "audit", drift)
    with pytest.raises(ValueError, match="inventory_mismatch|input_changed"):
        cli.write_report(registry, inventory, "test")
    assert not (tmp_path / "artifacts/rag/wiki-map-calibration/test").exists()
    if change in ("rag", "registry"):
        header.write_bytes(saved)
        assert cli.write_report(registry, inventory, "test")["geometry_candidates"] == 2


def test_fail_closed_on_unbound_release_and_pending_controls(inputs, tmp_path):
    registry, inventory, detail = inputs
    controls = tmp_path / "checkpoints.json"
    _write(controls, _checkpoints(_observation()))
    report = mc.audit(registry, inventory, checkpoints=controls)
    assert report["held_out"]["groups"][0]["rmse_px"] == 5.0
    assert report["totals"]["missing_floor"] == 2
    _write(controls, {**_checkpoints(_observation()), "detail_build": "changed"})
    with pytest.raises(ValueError, match="unbound_checkpoints"):
        mc.audit(registry, inventory, checkpoints=controls)
    detail.manifest["options"]["detail_game_version"] = "changed"
    with pytest.raises(ValueError, match="unbound_geography"):
        mc.audit(registry, inventory)


def test_cli_failure_has_no_private_trace_or_output(inputs, tmp_path, capsys):
    registry, inventory, detail = inputs
    detail._connection.execute("UPDATE entry_enrichments SET visibility='public_only'")
    assert cli.main(["--registry", str(registry), "--inventory", str(inventory), "--run", "failed"]) == 1
    assert json.loads(capsys.readouterr().out) == {"error": "calibration_incomplete", "reason": "ValueError"}
    assert not (tmp_path / "artifacts").exists()

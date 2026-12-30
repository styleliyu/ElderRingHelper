"""B01/M01 offline boundaries, independent route evidence and worklist denominators."""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import json
import sqlite3

import pytest

from elden_rag.domain.dataset import Publication
from elden_rag.evaluation import wiki_inventory as wiki
from elden_rag.evaluation.wiki_evidence import SourceIndex, create_ledger, policies, token
from elden_rag.evaluation.wiki_routes import Routes, VERIFIED_REGION, create_routes
from scripts import audit_wiki_inventory as cli
from tests.rag.release.test_atlas_release import assembled
from tests.rag.release.test_guide_tree import ENTITY, GUIDE, package


pytestmark = pytest.mark.synthetic_contract
SENSITIVE = "withheld-private-sentinel"
REF = {"source_id": "local_original_game_geography", "path": "C:/" + SENSITIVE,
       "revision": SENSITIVE, "usage_restrictions": SENSITIVE, "license": SENSITIVE}


@pytest.fixture
def ledger():
    with closing(sqlite3.connect(":memory:")) as db:
        create_ledger(db)
        create_routes(db)
        yield db


def _routes(db, count=5):
    db.executescript("""
        CREATE TABLE entity (id TEXT, type TEXT);
        CREATE TABLE acquisition (entity_id TEXT, method TEXT, region TEXT);
    """)
    members = {}
    for i in range(1, count + 1):
        eid = f"er:weapon:{i}"
        members[eid] = members[eid + "-variant"] = eid
        db.execute("INSERT INTO entity VALUES (?, 'weapon')", (eid,))
        db.execute("INSERT INTO acquisition VALUES (?, 'pickup', 'unmapped')", (eid,))
    members["er:item:0"] = "er:item:0"
    db.execute("INSERT INTO entity VALUES ('er:item:0','item')")
    return Routes(SourceIndex(db, "eldenring", members, {}), db)


def _add(routes, i, *, method="pickup", region=None, location=None, verified=False, refs=(REF,), decision=None):
    routes.acquisition(dict(
        entity_id=f"er:weapon:{i}-variant", acquisition_id=f"{SENSITIVE}:{i}:{method}", acquisition_type=method,
        verification_status=VERIFIED_REGION if verified else "pending_region", region=region, location=location,
        source_refs=list(refs),
    ), decision=decision, base_id="restricted" if decision else None)


def _geography(routes, i, *points):
    routes.geography(f"er:weapon:{i}", dict(
        data=dict(positions=points, map_images=[SENSITIVE]), source_refs=[REF],
    ), "local_only")


def _point(role="pickup", **changes):
    return {**dict(role=role, map_id="m10_00_00_00", x=1, y=2, z=3, map_layer=None), **changes}


def test_five_batches_keep_every_route_without_borrowing_evidence(ledger):
    routes = _routes(ledger)
    _geography(routes, 4, _point(), _point("reference", x=1.0, map_layer="surface"))
    _geography(routes, 5, _point(), _point("reference", y=200))
    _add(routes, 1, verified=True, region="r", location=SENSITIVE)
    _add(routes, 1, method="chest")
    _add(routes, 1, method="merchant")
    _add(routes, 2, region="r", location=SENSITIVE)
    _add(routes, 3, region="r", location=" UNKNOWN ")
    _add(routes, 3, method="chest", region="unmapped", location=SENSITIVE)
    _add(routes, 4, location=SENSITIVE)
    _add(routes, 5)
    first = routes.first_batch()
    assert [g["pilot"] for g in first["groups"]] == [f"er:weapon:{n}" for n in range(1, 6)]
    assert first["classified"] == 5
    assert first["missing_candidate_methods"] == {"pickup": 3, "chest": 2}
    assert first["missing_candidate_multi_route"] == 2
    assert first["with_section_images"] == 2
    assert len(first["groups"][0]["articles"][0]["routes"]) == 3
    stats = routes.summary()
    assert stats["item_inventory"] == {"classified": 6, "denominator": 6, "with_route": 5, "with_catalog_clue": 5}
    assert stats["by_kind"]["item"]["no_acquisition_row"] == 1
    assert stats["exact_location"]["denominator"] == 7
    assert stats["exact_location"]["verified"] == 0
    assert stats["executable"]["denominator"] is None
    assert stats["item_routes"]["by_reason"]["candidate_not_bound_to_route"] == 2
    assert stats["geography"]["pickup"]["distinct_map_xyz"] == 1
    assert stats["geography"]["pickup"]["with_layer"] == 0
    assert stats["geography"]["reference"]["with_layer"] == 1
    assert SENSITIVE not in json.dumps(first) + json.dumps(stats) + "\n".join(ledger.iterdump())


@pytest.mark.parametrize("other", [
    {"map_id": "m11_00_00_00"}, {"y": 2.01}, {"z": None}, {"x": float("nan")}, {"x": True},
])
def test_only_exact_valid_map_and_xyz_coincide(ledger, other):
    routes = _routes(ledger, 1)
    _geography(routes, 1, _point(), _point("reference", **other))
    assert routes.first_batch()["groups"][4]["count"] == 1
    assert routes.summary()["by_kind"]["weapon"]["catalog_clue_only"] == 1


def test_no_source_no_member_or_overlay_decision_remains_unresolved(ledger):
    routes = _routes(ledger, 2)
    _add(routes, 1, location="clue", refs=())
    _add(routes, 2, location="clue", decision="unresolved")
    _add(routes, 9)
    reasons = dict(ledger.execute("SELECT article_id,reason FROM route"))
    assert reasons == {"er:weapon:1": "no_source", "er:weapon:2": "unresolved_overlay", None: "no_catalog_member"}
    assert routes.summary()["missing_catalog_endpoint"] == 1
    assert ledger.execute("SELECT base_route_key FROM route WHERE overlay_decision IS NOT NULL").fetchone()[0] == (
        token("acquisition", "restricted")
    )


def test_guide_evidence_is_not_a_geographic_fix_or_an_extra_game_route(ledger):
    routes = _routes(ledger, 0)
    routes.guide_method("er:item:0", "merchant", "region", True, [REF])
    routes.guide_method("er:item:0", "crafting", None, False, [REF])
    summary = routes.summary()
    assert summary["item_inventory"]["with_route"] == 1
    assert summary["item_routes"]["location_text"] == 0
    assert summary["item_routes"]["with_paired_evidence"] == 1
    assert summary["item_routes"]["same_row_method_region"] == 1
    assert summary["exact_location"]["status"] == "not_applicable"
    assert ledger.execute("SELECT DISTINCT basis FROM withdrawal_impact").fetchall() == [("card_context",)]


def test_withdrawal_deduplicates_members_keeps_versions_and_omits_unobserved_outputs(ledger):
    refs = [dict(source_id="local_regulation", revision="a" * 40)]
    for dataset in ("eldenring", "the-hollow-throne"):
        index = SourceIndex(ledger, dataset, {"a": "er:item:1", "b": "er:item:1"}, {
            "local_regulation": dict(revision="a" * 40, policy="personal_local_rag_only"),
        })
        index.trace("source_registry", "registration", [], refs)
        index.trace("entities", "entity", ["a", "b"], refs * 2)
        index.trace("rag_chunk", "chunk", ["a"], refs, "not_releasable")
        index.trace("entities", "elsewhere", ["a"], [dict(refs[0], revision="b" * 40)])
    key = ledger.execute("SELECT source_key FROM source WHERE revision=?", ("a" * 40,)).fetchone()[0]
    records = ledger.execute(
        "SELECT dataset,article_id,product FROM withdrawal_impact WHERE source_key=?", (key,)
    ).fetchall()
    assert len(records) == 4
    assert {row[2] for row in records} == {"entities", "rag_chunk"}
    statuses = ledger.execute("SELECT DISTINCT public_display FROM source_inventory WHERE source_key=?", (key,))
    assert statuses.fetchall() == [("restricted",)]
    assert ledger.execute("SELECT count(*) FROM source WHERE policy='revision_not_matched'").fetchone() == (2,)


def test_config_restrictions_never_become_grants(ledger):
    rules = policies(wiki.ROOT / "config")
    assert rules["questpath_lang"]["policy"] == "configured_fields_only"
    assert rules["er_quest_tracker"]["policy"] == "configured_fields_only"
    assert rules["saveforge"]["policy"] == rules["er_save_manager"]["policy"] == "import_forbidden"
    index = SourceIndex(ledger, "eldenring", {}, rules)
    index.trace("quest_stages", "k", [], [dict(source_id="er_quest_tracker", license="MIT",
                                               revision=rules["er_quest_tracker"]["revision"])], "public_only")
    assert ledger.execute("SELECT public_display FROM source_inventory").fetchone() == ("check_field_and_attribution",)


def test_guide_manifest_does_not_authorize_display_or_original_images(ledger):
    routes = _routes(ledger, 0)
    routes.index.dataset = routes.name = "tidal-guide"
    ledger.execute("INSERT INTO library VALUES ('tidal-guide','v1','rag','detail','evaluation','display,local')")
    origin = dict(url="https://example.org/" + SENSITIVE, revision="2026-12-26")
    routes.guide_method("er:item:0", "chest", None, True, [origin])
    routes.index.trace("image_attribution", "icon", ["er:item:0"], [origin], kind="guide_image")
    scopes = dict(ledger.execute("SELECT family,public_display FROM source_inventory"))
    assert scopes == {"guide_text": "evaluation_only", "guide_image": "unverified"}
    assert ledger.execute("SELECT status, public_status FROM route_inventory").fetchone() == ("text_only", "restricted")
    assert SENSITIVE not in "\n".join(ledger.iterdump())


@pytest.mark.parametrize("assembled", [True, False], indirect=True)
def test_offline_selected_guide_reads_real_databases_no_approval_needed(ledger, assembled):
    _, registry, _ = assembled
    row = wiki.atlas.read_object(registry)["datasets"][0]
    sel = wiki._validate_guide(GUIDE, row, Publication.model_validate(row["publication"]))
    images = wiki._image_store(sel, None)
    result, batch = wiki._dataset(sel, ledger, {}, images, None)
    assert batch is None and result["articles"] == 1
    assert result["guide"]["source_manifest"]["purpose"] is None
    assert result["media"]["illustrated"] == int(images is not None)
    assert result["capabilities"]["collection_cards"] == 1
    assert result["capabilities"]["public_fields"] == "not_authorized_by_inventory"
    keys = ledger.execute("SELECT DISTINCT article_id FROM withdrawal_impact WHERE product='guide_card'").fetchall()
    assert keys == [(ENTITY,)]
    serialized = json.dumps(result) + "\n".join(ledger.iterdump())
    assert "https://" not in serialized and str(registry.parent) not in serialized and "Tide Guide" not in serialized
    with pytest.raises(ValueError):
        wiki._validate_guide(GUIDE, {**row, "version": "old"}, sel.publication)
    with pytest.raises(ValueError):
        wiki._validate_guide(GUIDE, {**row, "image_mapping_manifest": "other"}, sel.publication)


@pytest.mark.parametrize("change", ["missing", "duplicate", "unknown", "old"])
def test_reject_incomplete_or_changed_atlas_before_reading_inputs(tmp_path, change):
    path = tmp_path / "selected.json"
    rows = [{"id": name} for name in wiki.atlas.CURRENT_ATLAS if name != "eldenring"]
    if change == "missing":
        rows.pop()
    elif change == "duplicate":
        rows.append(rows[0])
    elif change == "unknown":
        rows[-1] = dict(id="foreign-guide")
    path.write_text(json.dumps(dict(schema_version=1 if change == "old" else 2, datasets=rows)))
    with pytest.raises(ValueError, match="not_current_atlas"):
        wiki.selections(path)


@pytest.mark.parametrize("run", ["../elsewhere", "C:/other", "x/y", "", "x..", "x" * 65, "con", "lpt1"])
def test_private_output_name_cannot_select_an_arbitrary_path(tmp_path, run):
    with pytest.raises(ValueError, match="invalid_run"):
        cli.write_report(tmp_path / "missing", run)


def test_private_output_is_new_complete_and_errors_omit_sensitive_paths(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    path = tmp_path / SENSITIVE
    args = ["--registry", str(path), "--run", "local-test"]
    assert cli.main(args) == 1
    assert SENSITIVE not in capsys.readouterr().out
    folder = tmp_path / "artifacts/rag/wiki-inventory/local-test"
    assert not folder.exists()

    def synthetic(registry, db):
        create_ledger(db)
        return {"totals": {}}, {"groups": []}

    monkeypatch.setattr(cli, "inventory", synthetic)
    path.write_bytes(b"{}")
    assert cli.main(args) == 0
    assert {item.name for item in folder.iterdir()} == {"summary.json", "first-batch.json", "evidence.sqlite3"}
    assert json.loads((folder / "summary.json").read_bytes())["registry_sha256"] == sha256(b"{}").hexdigest()
    assert cli.main(args) == 1
    assert "not_assessed" in capsys.readouterr().out


@pytest.mark.parametrize("during", ["inventory", "serialization"])
def test_registry_drift_discards_staged_ledger_and_same_run_can_retry(tmp_path, monkeypatch, during):
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    path = tmp_path / "registry.json"
    path.write_bytes(b"{}")

    def changed(registry, db):
        create_ledger(db)
        if during == "inventory":
            registry.write_bytes(b'{"changed":true}')
        return {"totals": {}}, {}

    monkeypatch.setattr(cli, "inventory", changed)
    dump = json.dump

    def change_while_writing(*args, **kwargs):
        dump(*args, **kwargs)
        path.write_bytes(b'{"changed":true}')

    with monkeypatch.context() as fault:
        if during == "serialization":
            fault.setattr(json, "dump", change_while_writing)
        with pytest.raises(ValueError, match="registry_changed"):
            cli.write_report(path, "try")
    assert not list((tmp_path / "artifacts/rag/wiki-inventory").iterdir())
    assert cli.write_report(path, "try") == {}

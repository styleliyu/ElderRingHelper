from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.equipment_filtering import display_configuration
from elden_rag.storage.equipment_sources import read_configuration_sources
from elden_rag.storage.serving_reads import ServingReads, prepare


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[DetailReadOnlyRepository]:
    repository = object.__new__(DetailReadOnlyRepository)
    repository._connection = sqlite3.connect(":memory:")
    repository._overlay_mode = False
    repository._owner_tid = threading.get_ident()
    repository._conn_lock = threading.Lock()
    repository._conn_tls = threading.local()
    repository._closed = False
    repository._extra_connections = []
    repository._serving_reads = None
    repository._current_manifest = {
        "active_build_id": "build", "database_sha256": "a" * 64,
        "options": {"detail_game_version": "version"},
    }
    repository.public_only = False
    repository.database_path = tmp_path / "knowledge.sqlite3"
    repository._connection.executescript("""
        CREATE TABLE detail_records(
            build_id, entity_id, game_version, context, detail_kind, affinity, upgrade_level,
            visibility, computed_json, source_refs_json
        );
        CREATE INDEX detail_entity ON detail_records(build_id, entity_id, game_version, context);
    """)
    try:
        yield repository
    finally:
        repository.close()


def _ref(record: str) -> dict[str, str]:
    return {
        "source_id": "local", "revision": "sha256:" + "1" * 64, "game_version": "version",
        "table": "Params", "record_id": record, "visibility": "local_only",
        "captured_at": "2026-01-01", "extractor_version": "test",
    }


def _row(record: str = "own", **fields: Any) -> dict[str, Any]:
    return {
        "weight": 2.5, "fp_cost": 1, "stamina_cost": 4, "requirements": {"strength": 9},
        "status_buildup": {"bleed": 0}, "upgrade_level": 0, "affinity": "standard",
        "source_refs": [_ref(record)], **fields,
    }


def _insert(
    repo: DetailReadOnlyRepository, *rows: dict[str, Any], entity: str = "one",
    context: str = "shared", kind: str = "weapon", build: str = "build", version: str = "version",
    affinity: str | None = None, level: int | None = None, visibility: str = "local_only",
    computed: str | None = None,
) -> None:
    repo._connection.execute(
        "INSERT INTO detail_records VALUES (?,?,?,?,?,?,?,?,?,?)",
        (build, entity, version, context, kind, affinity, level, visibility,
         computed if computed is not None else json.dumps({"equipment": {"rows": rows}}),
         json.dumps([_ref("record-only")])),
    )


def _hit(**fields: Any) -> dict[str, Any]:
    return display_configuration("shared", _row(**fields), [0])


@pytest.mark.parametrize("prepared", [False, True])
def test_real_projection_and_raw_lookup_preserve_positions_and_all_row_refs(repo, prepared):
    refs = [_ref("first"), _ref("second")]
    _insert(repo, _row(source_refs=refs), _row("cold", affinity="cold"))
    _insert(repo, _row("pvp"), context="pvp")
    _insert(repo, _row("ammo", affinity=None, upgrade_level=None, fp_cost=None), entity="ammo", kind="ammo")
    _insert(repo, _row("other"), entity="hidden")
    if prepared:
        prepare(repo, detail=True)
        repo._serving_reads, status = ServingReads.open_with_status(repo)
        assert status["loaded"]
    hits, _ = repo.matching_equipment_configurations(
        branches=(), manual=(), entity_ids=frozenset({"one", "ammo"}), contexts=frozenset({"shared", "pvp"}),
    )
    standard = next(row for row in hits["one"] if row["context"] == "shared" and row["affinity"] == "standard")
    cold = next(row for row in hits["one"] if row["affinity"] == "cold")
    pvp = next(row for row in hits["one"] if row["context"] == "pvp")
    assert "source_refs" not in standard
    page = {"ammo": hits["ammo"], "one": [cold, standard, pvp, cold], "none": [], "missing": [standard]}
    before = deepcopy(page)
    queries = []
    repo._connection.set_trace_callback(queries.append)
    results = repo.configuration_sources(page)
    assert list(results) == list(page)
    assert results == {
        "ammo": ((_ref("ammo"),),),
        "one": ((_ref("cold"),), tuple(refs), (_ref("pvp"),), (_ref("cold"),)),
        "none": (), "missing": ((),),
    }
    assert page == before
    assert len(queries) == 1 and "hidden" not in queries[0]


@pytest.mark.parametrize("field, changed", [
    ("weight", 3), ("requirements", {"strength": 8}), ("requirements", {}),
    ("fp_cost", 0), ("fp_cost", True), ("stamina_cost", None), ("status_buildup", {"bleed": 3}),
    ("status_buildup", {"bleed": False}), ("unexpected", 1),
])
def test_matching_all_groups_without_coercion(repo, field, changed):
    _insert(repo, _row())
    hit = _hit()
    hit["values"][field] = changed
    partial = _hit()
    del partial["values"]["status_buildup"]
    assert repo.configuration_sources({"one": [hit, partial, _hit()]}) == {"one": ((), (), (_ref("own"),))}


def test_grades_must_use_an_exact_subset_of_the_original_numeric_coefficients(repo):
    raw = _row(scaling_coefficients={"strength": 1.4, "faith": 1, "arcane": 0, "other": 8})
    _insert(repo, computed=json.dumps({"equipment": {"schema_version": "p10-equipment-v1", "rows": [raw]}}))
    rows = [dict(_hit(), scaling_coefficients=values) for values in [
        {"strength": 1.4}, {"arcane": 0, "faith": 1},
        {"strength": 1.41}, {"faith": True}, {"arcane": False}, {"faith": 1, "dexterity": 1}, {"other": 8}, {}, None,
    ]]
    assert repo.configuration_sources({"one": rows})["one"] == ((_ref("own"),),) * 2 + ((),) * 7


def test_recheck_of_coefficient_and_maximum_requires_current_equipment_schema(repo):
    _insert(repo, _row(scaling_coefficients={"faith": 1.4}), _row(upgrade_level=1))
    assert repo.configuration_sources({"one": [_hit()]}) == {"one": ((_ref("own"),),)}
    for row in (dict(_hit(), scaling_coefficients={"faith": 1.4}), dict(_hit(upgrade_level=1), is_max_upgrade=True)):
        assert read_configuration_sources(repo, {"one": [row]}) == {"one": ((),)}


@pytest.mark.parametrize("change", [
    {"entity": "other"}, {"kind": "armor"}, {"context": "pve"}, {"build": "old"},
    {"version": "old"}, {"affinity": "cold"}, {"level": 1}, {"visibility": "public_only"},
])
def test_never_borrow_a_different_record(repo, change):
    _insert(repo, _row(), **change)
    assert repo.configuration_sources({"one": [_hit()]}) == {"one": ((),)}


def test_unknown_stats_public_and_missing_manifest_version_do_not_read(repo):
    _insert(repo, _row())
    queries = []
    repo._connection.set_trace_callback(queries.append)
    requests = [
        dict(_hit(), unknown=True), dict(_hit(), context="unknown"), dict(_hit(), stat_id="stat"),
        dict(_hit(), upgrade_level=False), dict(_hit(), entity_id="other"), dict(_hit(), values={}),
        dict(_hit(), affinity="unknown"), dict(_hit(), game_version="other"),
        dict(_hit(), build_id="other"), dict(_hit(), visibility="public_only"),
    ]
    assert repo.configuration_sources({"one": requests}) == {"one": ((),) * len(requests)}
    assert repo.configuration_sources({}) == {}
    repo.public_only = True
    assert repo.configuration_sources({"one": [_hit()]}) == {"one": ((),)}
    repo.public_only = False
    repo._current_manifest.pop("options")
    assert repo.configuration_sources({"one": [_hit()]}) == {"one": ((),)}
    assert not queries


def test_explicit_null_axes_are_distinct_from_missing_and_nonzero_axes(repo):
    _insert(repo, _row("special", affinity=None), _row("normal", upgrade_level=1))
    special = _hit(affinity=None)
    missing = deepcopy(special)
    del missing["affinity"]
    assert repo.configuration_sources({"one": [special, missing, _hit(), _hit(upgrade_level=1)]}) == {
        "one": ((_ref("special"),), (), (), (_ref("normal"),)),
    }


@pytest.mark.parametrize("conflict", [
    {"entity_id": "other"}, {"context": "pve"}, {"build_id": "old"},
    {"game_version": "old"}, {"unknown": True}, {"visibility": "public_only"},
])
def test_conflicting_row_metadata_cannot_override_its_enclosing_record(repo, conflict):
    _insert(repo, _row(**conflict))
    assert repo.configuration_sources({"one": [_hit()]}) == {"one": ((),)}


@pytest.mark.parametrize("refs", [
    [], None, "record", [{"source_id": "partial"}], [_ref("valid"), {}],
    [dict(_ref("wrong"), game_version="old")], [dict(_ref("wrong"), visibility="public_only")],
])
def test_missing_or_invalid_row_source_does_not_use_record_level_source(repo, refs):
    _insert(repo, _row(source_refs=refs))
    assert repo.configuration_sources({"one": [_hit()]}) == {"one": ((),)}


def test_ambiguity_within_and_between_records_does_not_combine_or_pick_a_row(repo):
    _insert(repo, _row(), _row("duplicate"), _row("unique", affinity="heavy"))
    _insert(repo, _row("a"), entity="two")
    _insert(repo, _row("b", weight=8), entity="two")
    _insert(repo, _row("c", fp_cost=8), _row("d", weight=8), entity="three")
    assert repo.configuration_sources({
        "one": [_hit(), _hit(affinity="heavy")], "two": [_hit(), _hit(weight=8)], "three": [_hit()],
    }) == {"one": ((), (_ref("unique"),)), "two": ((), ()), "three": ((),)}


@pytest.mark.parametrize("computed", [
    "{", "null", "[]", '{"equipment":{"rows":1}}',
    json.dumps({"equipment": {"rows": [None, {"source_refs": [_ref("orphan")]}]}}),
    json.dumps({"equipment": {"custom_variants": [_row()]}}),
])
def test_malformed_or_unrelated_data_produces_no_evidence(repo, computed):
    _insert(repo, computed=computed)
    assert repo.configuration_sources({"one": [_hit()]}) == {"one": ((),)}


def test_overlay_keeps_indexed_lookups_and_never_promotes_patched_or_inherited_refs(repo):
    repo._overlay_mode = True
    _insert(repo, _row("old"), entity="old", version="baseline")
    _insert(repo, _row("local"))
    _insert(repo, entity="patched", computed=json.dumps({
        "_ov_patch": 1, "base": json.dumps({"equipment": {"rows": [_row("baseline")]}}),
        "ov": json.dumps([_row(source_refs=[])]), "equipment": {"rows": [_row("unsafe")]},
    }))
    db = repo._connection
    db.executescript("""
        ALTER TABLE detail_records RENAME TO local;
        CREATE TABLE patches AS SELECT * FROM local WHERE entity_id='patched';
        DELETE FROM local WHERE entity_id='patched';
        CREATE INDEX patch_entity ON patches(entity_id);
        CREATE TEMP VIEW detail_records AS SELECT * FROM local UNION ALL SELECT * FROM patches;
    """)
    queries = []
    db.set_trace_callback(queries.append)
    results = repo.configuration_sources({name: [_hit()] for name in ("patched", "one", "old")})
    assert results == {"patched": ((),), "one": ((_ref("local"),),), "old": ((),)}
    assert len(queries) == 1
    plan = " ".join(row[-1] for row in db.execute("EXPLAIN QUERY PLAN " + queries[0]))
    assert "SEARCH local" in plan and "SEARCH patches" in plan and "MATERIALIZE" not in plan


def test_large_page_batches_once_per_400_entities_without_per_row_sql(repo):
    _insert(repo, _row(), entity="entry-400")
    requests = {f"entry-{i}": [_hit(), _hit(affinity="cold")] for i in range(401)}
    queries = []
    repo._connection.set_trace_callback(queries.append)
    result = repo.configuration_sources(requests)
    assert result["entry-400"] == ((_ref("own"),), ())
    assert all(result[f"entry-{i}"] == ((), ()) for i in range(400))
    assert len(queries) == 2

"""Synthetic shield projections exercise the shared weapon matrix reader."""
from __future__ import annotations

from contextlib import closing
import json
import sqlite3

import pytest

from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.weapon_scaling import ScalingTable, scaling_layout
from elden_rag.storage import weapon_matrix as matrix
from elden_rag.storage.detail_repository import DetailReadOnlyRepository


pytestmark = pytest.mark.synthetic_contract
SHIELD, OTHER = "er:weapon:10000", "er:weapon:20000"
TABLE = ScalingTable(scaling_layout("1.17.1"), "test", (150, 120, 90, 60, 30, 1, 0))


@pytest.fixture
def repo(monkeypatch):
    monkeypatch.setattr(matrix, "read_scaling_table", lambda _: TABLE)
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("""CREATE TABLE detail_records(build_id,entity_id,game_version,context,detail_kind,
                                                 affinity,upgrade_level,visibility,computed_json)""")
        detail = object.__new__(DetailReadOnlyRepository)
        detail._connection = db
        detail._overlay_mode = detail.public_only = detail.is_mod_guide = False
        detail._current_manifest = {"active_build_id": "detail", "options": {"detail_game_version": "1.17.1"}}
        yield detail


def _row(affinity="standard", level=0, member=SHIELD):
    offset = matrix.AFFINITIES.index(affinity) * 100
    weapon = int(member.rsplit(":", 1)[1]) + offset
    return {
        "affinity": affinity, "upgrade_level": level,
        "guard_absorption": {"physical": 0, "magic": 75, "fire": 101.25, "lightning": 56, "holy": 105},
        "guard_boost": 35.75 + level, "attack_power": {"physical": 39}, "scaling_coefficients": {"strength": 0.5},
        "source_refs": [
            {"source_id": "local_regulation", "visibility": "local_only", "table": table,
             "revision": "sha256:" + "a" * 64, "record_id": str(key), "game_version": "1.17.1",
             "captured_at": "2026-01-01", "extractor_version": "synthetic"}
            for table, key in (("EquipParamWeapon", weapon), ("ReinforceParamWeapon", 8000 + offset + level))
        ],
    }


def _insert(repo, *rows, kind="shield", member=SHIELD, visibility="local_only"):
    payload = {"equipment": {"schema_version": EQUIPMENT_PROJECTION_VERSION, "rows": rows}}
    repo._connection.execute(
        "INSERT INTO detail_records VALUES ('detail',?,'1.17.1','shared',?,NULL,NULL,?,?)",
        (member, kind, visibility, json.dumps(payload)),
    )


@pytest.mark.parametrize("affinities,maximum", [
    (("standard",), 10), (("standard",), 25), (matrix.AFFINITIES, 25),
])
def test_shield_shapes_keep_defence_attack_scaling_and_exact_sources(repo, affinities, maximum):
    rows = [_row(affinity, level) for affinity in affinities for level in range(maximum + 1)]
    _insert(repo, *reversed(rows))
    result = matrix.read_matrix_sources(repo, (SHIELD,), shield=True)
    assert result is not None and not result.partial and result.table is TABLE
    assert [point.values for point in result.points] == rows
    assert all(point.member_id == SHIELD and point.state == "recorded" for point in result.points)
    last = result.points[-1]
    assert last.sources == tuple((r["table"], r["record_id"], r["revision"]) for r in rows[-1]["source_refs"])
    assert matrix.read_matrix_sources(repo, (SHIELD,)) is None


def test_shield_blocks_missing_members_and_visible_mixed_kinds_but_ignores_hidden_rows(repo):
    _insert(repo, _row())
    _insert(repo, _row(), kind="weapon", visibility="public_only")
    assert matrix.read_matrix_sources(repo, (SHIELD,), shield=True) is not None
    assert matrix.read_matrix_sources(repo, (SHIELD, OTHER), shield=True) is None
    _insert(repo, _row(member=OTHER), member=OTHER, kind="weapon")
    assert matrix.read_matrix_sources(repo, (OTHER,), shield=True) is None
    assert matrix.read_matrix_sources(repo, (SHIELD, OTHER), shield=True) is None
    _insert(repo, _row("fire"), kind="ammo")
    assert matrix.read_matrix_sources(repo, (SHIELD,), shield=True) is None


def test_shield_does_not_inherit_missing_guard_values_or_fill_sparse_levels(repo):
    cold = _row("cold", 7)
    cold["guard_absorption"] = {"physical": 0, "fire": None}
    del cold["guard_boost"]
    _insert(repo, _row(), cold)
    result = matrix.read_matrix_sources(repo, (SHIELD,), shield=True)
    assert result is not None and result.partial
    assert [(p.affinity, p.level) for p in result.points] == [("standard", 0), ("cold", 7)]
    assert result.points[1].values == cold


@pytest.mark.parametrize("conflict", [
    {"member_id": OTHER}, {"equipment_type": "weapon"}, {"withdrawn": True},
    {"uses": ["audit"]}, {"dataset_id": "convergence"},
])
def test_shield_requires_the_same_member_and_local_use_on_the_original_row(repo, conflict):
    _insert(repo, {**_row(), **conflict})
    assert matrix.read_matrix_sources(repo, (SHIELD,), shield=True) is None


def test_shield_conflicts_hide_only_ambiguous_coordinates_and_inconsistent_series(repo):
    broken = _row("heavy", 1)
    broken["source_refs"][1]["record_id"] = "8999"
    _insert(repo, _row(), _row("heavy"), broken, _row("fire"))
    _insert(repo, _row(member=OTHER), member=OTHER)
    result = matrix.read_matrix_sources(repo, (SHIELD, OTHER), shield=True)
    assert result is not None and result.partial
    assert [p.state for p in result.points] == ["ambiguous"] * 4 + ["recorded"]
    assert all(not p.values and not p.sources for p in result.points[:-1])
    assert result.points[-1].affinity == "fire"


@pytest.mark.parametrize("problem", ["member", "version", "kind", "source", "missing", "visibility", "overlay"])
def test_shield_requires_member_bound_local_same_version_proof(repo, problem):
    row = _row()
    if problem == "member":
        row["source_refs"][0]["record_id"] = "20000"
    elif problem == "version":
        row["source_refs"][0]["game_version"] = "1.10"
    elif problem == "kind":
        row["detail_kind"] = "weapon"
    elif problem == "source":
        row["source_refs"][0]["source_id"] = "unknown"
    elif problem == "missing":
        row["source_refs"].pop()
    elif problem == "overlay":
        repo._overlay_mode = True
    _insert(repo, row, visibility="public_only" if problem == "visibility" else "local_only")
    assert matrix.read_matrix_sources(repo, (SHIELD,), shield=True) is None

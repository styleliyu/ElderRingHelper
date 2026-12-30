"""Exercise the local matrix route against small, source-bound SQLite rows."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.config import Profile
from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.weapon_scaling import scaling_layout
from elden_rag.interfaces.datasets import install_datasets
from elden_rag.interfaces.entry_access import install_entry_access
from elden_rag.interfaces.weapon_matrix import install_weapon_matrix
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.weapon_matrix import AFFINITIES

pytestmark = pytest.mark.synthetic_contract
WEAPON, OTHER, SHIELD = "er:weapon:10000", "er:weapon:20000", "er:weapon:30000"
VERSION = "1.17.1"
URL = f"/v1/entries/{WEAPON}/matrix"
SHIELD_URL = f"/v1/entries/{SHIELD}/matrix"
PICKER = "/v1/datasets?include_unavailable=true"


def _menu(db):
    layout = scaling_layout(VERSION)
    minima = [150, 120, 90, 60, 30, 1, 0]
    rows = []
    for index, grade in enumerate(layout.grades):
        interval = f"{minima[index]} – {minima[index-1]-1}" if index else f">= {minima[0]}"
        rows.append({"label": grade, "range_display": interval if grade != "-" else "= 0",
                     "value_display": f"MenuValueTableParam#{100+index}"})
    section = {
        "kind": "mechanic", "availability": "available",
        "context": {"game_version": VERSION, "context": "shared"},
        "data": {"dataset_id": "eldenring", "mode": "standard", "evidence_level": "game_param",
                 "thresholds": rows},
        "source_refs": [{"source_id": layout.menu_ref, "kind": "fact", "game_version": VERSION, "revision": VERSION}],
    }
    db.execute("INSERT INTO entry_enrichments VALUES ('detail',?,'mechanic','local_only',?)",
               (layout.source_id, json.dumps(section)))


def _row(level=0, affinity="standard", member=WEAPON):
    offset = AFFINITIES.index(affinity) * 100
    return {
        "upgrade_level": level, "affinity": affinity,
        "attack_power": {"physical": 100 + offset + level, "magic": 0, "fire": 0, "lightning": 0, "holy": 0},
        "scaling_coefficients": {"strength": 1.5, "dexterity": 1.2, "faith": 0.0, "intelligence": 0.3, "arcane": 0},
        "requirements": {"strength": 9, "dexterity": 10, "faith": 0, "intelligence": 0, "arcane": 0},
        "status_buildup": dict.fromkeys(("frost", "bleed", "scarlet_rot", "madness", "poison", "sleep", "death_blight"), 0),
        "source_refs": [
            {"source_id": "local_regulation", "table": table, "record_id": str(record),
             "revision": "sha256:" + "a" * 64, "game_version": VERSION, "visibility": "local_only",
             "captured_at": "2026-01-01", "extractor_version": "synthetic"}
            for table, record in (("EquipParamWeapon", int(member.split(":")[-1]) + offset),
                                  ("ReinforceParamWeapon", offset + level))
        ],
    }


def _shield(level=0, affinity="standard"):
    return {
        **_row(level, affinity, SHIELD),
        "guard_absorption": {"physical": 74, "magic": 0, "fire": 101.25, "lightning": 24, "holy": 105},
        "guard_boost": 60.72,
    }


def _insert(db, *rows, member=WEAPON, kind="weapon"):
    computed = {"equipment": {"schema_version": EQUIPMENT_PROJECTION_VERSION, "rows": rows,
                              "custom_variants": [{"affinity": "poison", "upgrade_level": 25, "mapped": False}]}}
    db.execute("INSERT INTO detail_records VALUES ('detail',?,?, 'shared',?,NULL,NULL,'local_only',?)",
               (member, VERSION, kind, json.dumps(computed)))


@pytest.fixture
def mounted(tmp_path: Path, monkeypatch) -> Iterator[tuple[TestClient, sqlite3.Connection]]:
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    path = tmp_path / "config/rag/catalog-release.json"
    path.parent.mkdir(parents=True)
    pins = {"rag": ["rag", "c" * 64], "detail": ["detail", "d" * 64]}
    path.write_text(json.dumps({"player-v5": {"eldenring": pins, "convergence": pins}}), encoding="utf-8")
    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
        db.executescript("""
            CREATE TABLE entry_enrichments(build_id,entity_id,kind,visibility,section_json);
            CREATE TABLE detail_records(build_id,entity_id,game_version,context,detail_kind,
                                        affinity,upgrade_level,visibility,computed_json);
        """)
        _menu(db)
        detail = object.__new__(DetailReadOnlyRepository)
        detail._connection = db
        detail._overlay_mode = detail.public_only = detail.is_mod_guide = False
        detail.database_path = tmp_path / "detail"
        detail.database_path.write_bytes(b"synthetic detail identity")
        detail.verified_database_identity = file_identity(detail.database_path)
        detail._current_manifest = {
            "active_build_id": "detail", "database_sha256": pins["detail"][1],
            "options": {"detail_game_version": VERSION},
            "rag_baseline": {"build_id": "rag", "database_sha256": pins["rag"][1]},
        }
        rag_file = tmp_path / "rag"
        rag_file.write_bytes(b"synthetic search identity")
        rag = SimpleNamespace(build_id="rag", public_only=False, is_mod_guide=False, database_path=rag_file,
                              manifest={"active_build_id": "rag", "database_sha256": pins["rag"][1]},
                              verified_database_identity=file_identity(rag_file))

        def service(repository):
            return SimpleNamespace(profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring", repository=repository)

        app = FastAPI()
        state = app.state
        state.dataset_id = "eldenring"
        state.search_service = service(rag)
        state.detail_projection_service = service(detail)
        state.detail_diagnostics = {"status": "ready"}
        catalog = state.catalog_service = object.__new__(CatalogService)
        catalog.repository, catalog.build_id = detail, detail.build_id
        catalog.article_names = {WEAPON: "weapon", SHIELD: "shield"}
        catalog.article_types = {WEAPON: ["weapon"], SHIELD: ["shield"]}
        catalog._all_entity_ids = frozenset(catalog.article_names)
        catalog._canonical_by_member = {WEAPON: WEAPON, OTHER: WEAPON, SHIELD: SHIELD}
        catalog.member_ids = {WEAPON: (WEAPON, OTHER), SHIELD: (SHIELD,)}
        catalog.summary = lambda: {"facets": {}}
        install_entry_access(app, tmp_path)
        install_weapon_matrix(app)
        install_datasets(app, None)
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 44444)) as client:
            yield client, db


@pytest.mark.parametrize("tracks,levels", [(13, 26), (1, 11), (1, 26), (1, 1)])
def test_one_batch_covers_only_recorded_coordinates_and_retains_zero(mounted, tracks, levels):
    client, db = mounted
    _insert(db, *(_row(level, affinity) for affinity in reversed(AFFINITIES[:tracks])
                  for level in reversed(range(levels))))
    db.execute("PRAGMA query_only=ON")
    reads = []
    db.set_trace_callback(reads.append)
    response = client.get(URL)
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    data = response.json()
    assert data["equipment_type"] == "weapon"
    assert data["availability"] == ("partial" if levels == 1 else "available")
    assert (data["context"], data["entity_id"], data["game_version"]) == ("shared", WEAPON, VERSION)
    assert (data["dataset_id"], data["build_id"]) == ("eldenring", "detail")
    assert data["affinities"] == list(AFFINITIES[:tracks])
    assert data["upgrade_levels"] == list(range(levels))
    assert len(data["rows"]) == len({row["fact_id"] for row in data["rows"]}) == tracks * levels
    assert sum("FROM main.detail_records" in sql for sql in reads) == 1
    assert sum("FROM entry_enrichments" in sql for sql in reads) == 1
    assert all(key not in response.text for key in ("local_regulation", "source_refs", "EquipParam", "synthetic"))
    for row in data["rows"]:
        assert "guard_boost" not in row and "guard_absorption" not in row
        assert row["member_id"] == WEAPON and row["applicability"] == "recorded"
        assert row["attack_power"]["physical"] == 100 + AFFINITIES.index(row["affinity"]) * 100 + row["upgrade_level"]
        assert row["attack_power"]["magic"] == row["scaling_coefficients"]["faith"] == 0
        assert row["scaling_grades"] == {"strength": "S", "dexterity": "A", "intelligence": "D",
                                         "arcane": "-", "faith": "-"}
    assert client.get(URL).json() == data


def test_sparse_data_preserves_known_zero_omissions_and_missing_table(mounted):
    client, db = mounted
    row = _row(2)
    row["requirements"]["strength"] = False
    row["status_buildup"]["bleed"] = 4  # Missing effect pointer.
    row["not_applicable_fields"] = ["attack_power.magic", "requirements.faith", "private"]
    row["attack_power"].update(holy=float("nan"), lightning="5", fire=-1)
    del row["scaling_coefficients"]["strength"]
    _insert(db, _row(), row)
    data = client.get(URL).json()
    assert data["availability"] == "partial" and data["upgrade_levels"] == [0, 2]
    sample = data["rows"][1]
    assert sample["not_applicable_fields"] == ["attack_power.magic", "requirements.faith"]
    assert sample["requirements"]["strength"] is sample["requirements"]["faith"] is None
    assert sample["status_buildup"]["bleed"] is None and sample["status_buildup"]["frost"] == 0
    assert sample["attack_power"] == {"physical": 102, "holy": None, "lightning": None, "fire": None, "magic": None}
    assert sample["scaling_grades"]["dexterity"] == "A"
    assert sample["scaling_grades"]["strength"] is sample["scaling_coefficients"]["strength"] is None
    db.execute("DELETE FROM entry_enrichments")
    no_table = client.get(URL).json()["rows"][1]
    assert no_table["scaling_coefficients"] == sample["scaling_coefficients"]
    assert set(no_table["scaling_grades"].values()) == {None}
    assert no_table["fact_id"] != sample["fact_id"]


def test_mixed_tracks_preserve_each_limit_and_subthreshold_coefficients(mounted):
    client, db = mounted
    rows = [_row(level, affinity) for affinity in AFFINITIES
            for level in range(11 if affinity == "heavy" else 26)]
    rows[0]["scaling_coefficients"]["strength"] = 0.008
    effect = {**rows[0]["source_refs"][0], "table": "SpEffectParam", "record_id": "1234"}
    rows[0]["source_refs"].append(effect)
    rows[0]["status_buildup"]["poison"] = 11
    _insert(db, *rows)
    data = client.get(URL).json()
    assert data["availability"] == "partial"
    assert data["upgrade_levels"] == list(range(26))
    assert [r["upgrade_level"] for r in data["rows"] if r["affinity"] == "heavy"] == list(range(11))
    first = data["rows"][0]
    assert first["scaling_grades"]["strength"] == "-" and first["scaling_coefficients"]["strength"] == 0.008
    assert first["status_buildup"]["poison"] == 11


def test_repeated_coordinates_do_not_mix_members_or_mask_independent_levels(mounted):
    client, db = mounted
    _insert(db, _row(), _row(1), _row(1), _row(2))
    _insert(db, _row(member=OTHER), member=OTHER)
    data = client.get(URL).json()
    assert data["availability"] == "partial" and data["upgrade_levels"] == [0, 1, 2]
    rows = data["rows"]
    assert [(row["member_id"], row["upgrade_level"]) for row in rows] == [
        (WEAPON, 0), (OTHER, 0), (WEAPON, 1), (WEAPON, 2),
    ]
    for row in rows[:3]:
        assert row["applicability"] == "ambiguous" and row["fact_id"] is None
        assert set(row["attack_power"].values()) == {None}
    assert rows[-1]["applicability"] == "recorded"
    exact, = client.get(f"/v1/entries/{OTHER}/matrix").json()["rows"]
    assert exact["member_id"] == OTHER and exact["applicability"] == "recorded"


def test_conflicting_reinforcement_series_and_empty_values_are_not_comparable(mounted):
    client, db = mounted
    mismatch = _row(1)
    mismatch["source_refs"][1]["record_id"] = "50"
    missing = _row(0, "heavy")
    for field in ("requirements", "attack_power", "status_buildup", "scaling_coefficients"):
        del missing[field]
    _insert(db, _row(), mismatch, missing)
    rows = client.get(URL).json()["rows"]
    assert [row["applicability"] for row in rows] == ["ambiguous", "ambiguous", "unavailable"]
    assert all(row["fact_id"] is None for row in rows)


@pytest.mark.parametrize("problem", [
    "wrong_member", "wrong_affinity", "wrong_revision", "unknown_source", "withdrawn", "missing_proof",
    "foreign_record", "foreign_version", "wrong_class", "wrong_context", "no_scope", "bad_level", "bad_affinity",
    "missing_permission", "wrong_build",
])
def test_invalid_coordinates_and_wrong_evidence_never_publish_measurements(mounted, problem):
    client, db = mounted
    row = _row()
    ref = row["source_refs"][0]
    if problem == "wrong_member":
        ref["record_id"] = "20000"
    elif problem == "wrong_affinity":
        row["affinity"] = "fire"
    elif problem == "wrong_revision":
        ref["game_version"] = "foreign"
    elif problem == "unknown_source":
        ref["source_id"] = "private"
    elif problem == "withdrawn":
        ref["withdrawn"] = True
    elif problem == "missing_proof":
        row["source_refs"].pop()
    elif problem == "missing_permission":
        del ref["visibility"]
    elif problem == "foreign_record":
        row["entity_id"] = OTHER
    elif problem == "bad_level":
        row["upgrade_level"] = True
    elif problem == "bad_affinity":
        row["affinity"] = "hidden_variant"
    _insert(db, row)
    if problem == "foreign_version":
        db.execute("UPDATE detail_records SET game_version='foreign'")
    elif problem == "wrong_class":
        db.execute("UPDATE detail_records SET detail_kind='shield'")
    elif problem == "wrong_context":
        db.execute("UPDATE detail_records SET context='pvp'")
    elif problem == "no_scope":
        db.execute("UPDATE detail_records SET visibility='public_only'")
    elif problem == "wrong_build":
        db.execute("UPDATE detail_records SET build_id='other'")
    page = client.get(URL).json()
    assert page["availability"] == "no_data"
    assert not page["rows"] and not page["upgrade_levels"] and not page["affinities"]


def test_picker_and_endpoint_share_request_version_and_dataset_restrictions(mounted):
    client, db = mounted
    _insert(db, _row())

    def flag(headers=None):
        reply = client.get(PICKER, headers=headers)
        assert reply.status_code == 200 and "no-store" in reply.headers["cache-control"]
        return reply.json()["datasets"][0]["capabilities"]["weapon_matrix"]

    assert flag() is True
    assert client.get(URL, params={"context": "pvp"}).status_code == 422
    assert client.get("/v1/entries/absent/matrix").status_code == 404
    assert client.get(SHIELD_URL).json()["availability"] == "no_data"
    _insert(db, _shield(), member=SHIELD, kind="shield")
    assert client.get(SHIELD_URL).json()["equipment_type"] == "shield"
    assert client.get(SHIELD_URL + "?context=pvp&context=shared").status_code == 422
    reads = []
    db.set_trace_callback(reads.append)
    for headers in ({"X-Forwarded-Host": "localhost"}, {"Origin": "https://example.invalid"}):
        assert flag(headers) is False and client.get(URL, headers=headers).json()["rows"] == []
        hidden = client.get(SHIELD_URL, headers=headers).json()
        assert hidden["availability"] == "no_data" and hidden["equipment_type"] is None and not hidden["rows"]
        assert flag() is True
    state = client.app.state
    repo = state.detail_projection_service.repository
    repo._current_manifest["options"]["detail_game_version"] = "unverified"
    assert flag() is False and client.get(URL).json()["availability"] == "no_data"
    assert client.get(SHIELD_URL).json()["availability"] == "no_data"
    repo._current_manifest["options"]["detail_game_version"] = VERSION
    repo._current_manifest["database_sha256"] = "8" * 64
    assert flag() is False and client.get(URL).json()["rows"] == []
    assert not client.get(SHIELD_URL).json()["rows"]
    repo._current_manifest["database_sha256"] = "d" * 64
    state.dataset_id = "convergence"
    state.detail_projection_service.serving_dataset_id = state.search_service.serving_dataset_id = state.dataset_id
    assert client.get(URL).json()["availability"] == "no_data"
    assert client.get(SHIELD_URL).json()["availability"] == "no_data"
    assert not reads
    state.detail_diagnostics["status"] = "unavailable"
    assert client.get(URL).status_code == 503


@pytest.mark.parametrize("tracks,levels", [(13, 26), (1, 11), (1, 26)])
def test_shields_keep_each_recorded_affinity_level_and_unrounded_guard_values(mounted, tracks, levels):
    client, db = mounted
    expected = {(a, n): _shield(n, a) for a in AFFINITIES[:tracks] for n in range(levels)}
    expected["standard", 0]["guard_boost"] = 0
    if tracks > 1:
        expected["heavy", 25]["guard_boost"] = 50.6
        expected["heavy", 25]["guard_absorption"]["fire"] = 30
    _insert(db, *reversed(expected.values()), member=SHIELD, kind="shield")
    db.execute("PRAGMA query_only=ON")
    reads = []
    db.set_trace_callback(reads.append)
    response = client.get(SHIELD_URL + "?context=shared")
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    data = response.json()
    assert (data["entity_id"], data["equipment_type"], data["availability"]) == (SHIELD, "shield", "available")
    assert (data["dataset_id"], data["game_version"], data["context"]) == ("eldenring", VERSION, "shared")
    assert data["affinities"] == list(AFFINITIES[:tracks]) and data["upgrade_levels"] == list(range(levels))
    assert len(data["rows"]) == len({r["fact_id"] for r in data["rows"]}) == tracks * levels
    records = [statement for statement in reads if "FROM main.detail_records" in statement]
    assert len(records) == 1
    assert all(key not in response.text for key in ("local_regulation", "source_refs", "EquipParam", "synthetic"))
    for row in data["rows"]:
        original = expected.pop((row["affinity"], row["upgrade_level"]))
        assert row["member_id"] == SHIELD and row["applicability"] == "recorded"
        assert row["guard_absorption"] == original["guard_absorption"]
        assert row["guard_boost"] == original["guard_boost"]
        assert row["fact_id"].startswith("matrix:")
    assert not expected


def test_shield_missing_fields_never_borrow_a_default_or_treat_an_unknown_as_zero(mounted):
    client, db = mounted
    partial = _shield(1, "heavy")
    partial["guard_absorption"].update(physical=-1, fire=None, lightning=True, holy="50")
    del partial["guard_boost"]
    skipped = _shield(2, "heavy")
    skipped["not_applicable_fields"] = ["guard_absorption.physical", "guard_boost", "unlisted"]
    missing = _shield(3, "heavy")
    missing["guard_boost"] = float("nan")
    missing["guard_absorption"] = {}
    boost_only = _shield(4, "heavy")
    boost_only["guard_boost"] = 0
    boost_only["not_applicable_fields"] = ["guard_absorption"]
    conflict = _shield(5, "heavy")
    _insert(db, _shield(1), partial, skipped, missing, boost_only, conflict, conflict, member=SHIELD, kind="shield")
    data = client.get(SHIELD_URL).json()
    assert data["availability"] == "partial" and data["upgrade_levels"] == [1, 2, 3, 4, 5]
    base, sparse, excluded, unknown, zero, ambiguous = data["rows"]
    assert base["guard_boost"] == 60.72 and base["guard_absorption"]["fire"] == 101.25
    assert sparse["applicability"] == "recorded" and sparse["guard_boost"] is None
    assert sparse["guard_absorption"] == {"magic": 0, "fire": None, "lightning": None, "physical": None, "holy": None}
    assert excluded["guard_absorption"]["physical"] is excluded["guard_boost"] is None
    assert excluded["not_applicable_fields"] == ["guard_absorption.physical", "guard_boost"]
    assert zero["guard_boost"] == 0 and set(zero["guard_absorption"].values()) == {None}
    assert zero["applicability"] == "recorded" and zero["fact_id"]
    assert (unknown["applicability"], ambiguous["applicability"]) == ("unavailable", "ambiguous")
    for row in (unknown, ambiguous):
        assert row["guard_boost"] is row["fact_id"] is None and set(row["guard_absorption"].values()) == {None}


def test_shield_fact_locator_binds_the_actual_guard_readings_and_selected_member(mounted):
    client, db = mounted
    row = _shield()
    facts = []
    for index in range(3):
        db.execute("DELETE FROM detail_records")
        if index == 1:
            row["guard_boost"] = 61
        if index == 2:
            row["guard_absorption"]["magic"] = 15
        _insert(db, row, member=SHIELD, kind="shield")
        facts.append(client.get(SHIELD_URL).json()["rows"][0]["fact_id"])
    assert len(set(facts)) == 3
    catalog = client.app.state.catalog_service
    catalog.member_ids[SHIELD] = (SHIELD, OTHER)
    catalog._canonical_by_member[OTHER] = SHIELD
    assert client.get(SHIELD_URL).json()["availability"] == "no_data"
    assert client.get(f"/v1/entries/{OTHER}/matrix").json()["availability"] == "no_data"
    catalog.article_types[SHIELD] = ["weapon", "shield"]
    assert client.get(SHIELD_URL).json()["availability"] == "not_applicable"

@pytest.mark.parametrize("layer", ["detail_projection_service", "search_service"])
@pytest.mark.parametrize("fault", ["unbound", "replaced", "revoked"])
def test_matrix_requires_two_live_mounts_before_reading_rows(mounted, layer, fault):
    client, db = mounted
    _insert(db, _row())
    assert client.get(URL).json()["rows"]
    repository = getattr(client.app.state, layer).repository
    if fault == "unbound":
        repository.database_path = None
    elif fault == "replaced":
        repository.database_path.write_bytes(b"replacement")
    elif layer == "search_service":
        repository.manifest["revoked"] = True
    else:
        repository._current_manifest["revoked"] = True
    reads = []
    db.set_trace_callback(reads.append)
    result = client.get(URL)
    assert result.status_code == 200 and result.json()["availability"] == "no_data"
    assert not result.json()["rows"] and not reads


@pytest.mark.parametrize("kind,member,url", [("weapon", WEAPON, URL), ("shield", SHIELD, SHIELD_URL)])
def test_physical_levels_do_not_coerce_copy_or_interpolate(mounted, kind, member, url):
    client, db = mounted
    make = _shield if kind == "shield" else _row
    levels = {0: 0, 1: None, 2: "123.45", 3: -1.0, 4: True, 5: False, 6: 89.125, 10: 150.5}
    samples = []
    for level, value in levels.items():
        sample = make(level)
        sample["attack_power"]["physical"] = value
        sample["damage_types"] = {"physical": 777}
        if level == 6:
            sample["not_applicable_fields"] = ["attack_power.physical"]
        samples.append(sample)
    _insert(db, *reversed(samples), make(12, "heavy"), member=member, kind=kind)
    db.execute("PRAGMA query_only=ON")
    data = client.get(url).json()
    # A higher tier on another track only contributes to the union of levels.
    assert data["availability"] == "partial" and data["upgrade_levels"] == [*levels, 12]
    rows = {(row["affinity"], row["upgrade_level"]): row for row in data["rows"]}
    assert ("standard", 12) not in rows and ("heavy", 10) not in rows
    assert rows["heavy", 12]["attack_power"]["physical"] == 212
    assert [rows["standard", level]["attack_power"]["physical"] for level in levels] == [
        0, None, None, None, None, None, None, 150.5,
    ]
    assert len({row["fact_id"] for row in rows.values()}) == len(rows) == 9
    if kind == "shield":
        assert all(row["guard_absorption"]["physical"] == 74 for row in rows.values())

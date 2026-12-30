"""Elemental lookup against small, source-bound local matrices. No network or game data."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3
from threading import Barrier, Event
from unittest.mock import patch

import pytest

from elden_rag.application import elemental_weapons as lookup
from elden_rag.application.catalog import CatalogService
from elden_rag.application.weapon_effects import UnknownWeaponEntry, _GAME_BUILD, _SOURCES
from elden_rag.application.weapon_matrix import read_weapon_matrix
from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.weapon_scaling import ScalingTable, scaling_layout
from elden_rag.storage import weapon_effects, weapon_matrix
from elden_rag.storage.detail_repository import DetailReadOnlyRepository

pytestmark = pytest.mark.synthetic_contract
FIRST, SECOND = "er:weapon:10000", "er:weapon:20000"
VERSION = "1.17.1"
TABLE = ScalingTable(scaling_layout(VERSION), "synthetic", (150, 120, 90, 60, 30, 1, 0))


def _row(member=FIRST, level=0, affinity="standard"):
    offset = weapon_matrix.AFFINITIES.index(affinity) * 100
    return {
        "upgrade_level": level, "affinity": affinity, "weight": level + 0.5,
        "requirements": dict.fromkeys(("strength", "dexterity", "intelligence", "faith", "arcane"), level),
        "attack_power": {"magic": 10 + level, "fire": 20 + level, "lightning": 30 + level, "holy": 40 + level},
        "source_refs": [
            {"source_id": "local_regulation", "visibility": "local_only", "table": table,
             "revision": weapon_effects._REVISIONS[table], "record_id": str(key), "game_version": VERSION,
             "captured_at": "2026-01-01", "extractor_version": "synthetic"}
            for table, key in (("EquipParamWeapon", int(member.split(":")[-1]) + offset),
                               ("ReinforceParamWeapon", 7000 + offset + level))
        ],
    }


def _entity(key):
    return {
        "entity_id": key, "name_zh": key, "entity_type": "weapon", "game_id": "Weapon:" + key.split(":")[-1],
        "build_id": "detail", "verification_status": "verified_by_game_id", "description": "synthetic",
        "source_refs": [
            {"kind": "fact", "source_id": source, "revision": revision, "game_version": _GAME_BUILD,
             "license": "test-only", "usage_restrictions": "local-full"}
            for source, revision in _SOURCES.items()
        ],
    }


def _insert(repo, member, rows, *, outer_level=None, schema=EQUIPMENT_PROJECTION_VERSION, raw=None):
    db = repo._connection
    db.execute("PRAGMA query_only=OFF")
    with db:
        db.execute(
            "INSERT INTO detail_records VALUES ('detail',?,'1.17.1','shared','weapon',NULL,?,'local_only',?,?)",
            (member, outer_level, raw if raw is not None else json.dumps(
                {"equipment": {"schema_version": schema, "rows": rows}}),
             json.dumps({"categories": {"weapon_type": 5 if member == FIRST else 7}})),
        )
    db.execute("PRAGMA query_only=ON")


@pytest.fixture
def mounted(monkeypatch):
    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE detail_records(build_id,entity_id,game_version,context,detail_kind,
                      affinity,upgrade_level,visibility,computed_json,base_json)""")
        repo = object.__new__(DetailReadOnlyRepository)
        repo._connection = db
        repo._closed = repo._overlay_mode = repo.public_only = repo.is_mod_guide = False
        repo._current_manifest = {"active_build_id": "detail", "database_sha256": "test",
                                  "options": {"detail_game_version": VERSION}}
        repo.verified_database_identity = (1, 2, 3, 4)
        repo.entities = {key: _entity(key) for key in (FIRST, SECOND)}
        repo.get_entities_many = lambda keys: {k: repo.entities[k] for k in keys}
        monkeypatch.setattr(weapon_effects, "_approved", lambda r: r is repo and repo.verified_database_identity is not None
                            and weapon_matrix.vanilla_matrix_version(repo) == VERSION)
        monkeypatch.setattr(weapon_matrix, "read_scaling_table", lambda _: TABLE)
        catalog = object.__new__(CatalogService)
        catalog.repository, catalog.build_id = repo, repo.build_id
        catalog._closed = False
        catalog.article_names = {key: key for key in (SECOND, FIRST)}
        catalog.article_types = {key: ["weapon"] for key in catalog.article_names}
        catalog._all_entity_ids = set(catalog.article_names)
        catalog._canonical_by_member = dict(catalog.article_names)
        catalog.member_ids = {key: (key,) for key in catalog.article_names}
        yield catalog, repo


def _read(mounted, field="magic", level=0, permitted=True, dataset="eldenring"):
    return lookup.read_elemental_weapons(
        *mounted, field=field, level=level, permitted=permitted, dataset_id=dataset,
    )


def _tracks(repo):
    for member, top in ((SECOND, 25), (FIRST, 10)):
        _insert(repo, member, [_row(member, level) for level in reversed(range(top + 1))])


def test_four_fields_and_levels_share_one_scan_without_sharing_mutable_responses(mounted):
    _, repo = mounted
    _tracks(repo)
    start = Barrier(4)

    def query(args):
        start.wait(timeout=10)
        return _read(mounted, *args)

    cases = (("magic", 0), ("fire", 12), ("holy", "max"), ("lightning", 25))
    with patch.object(lookup, "_build_index", wraps=lookup._build_index) as scan:
        with ThreadPoolExecutor(max_workers=4) as pool:
            magic, fire, holy, lightning = pool.map(query, cases)
        assert [(x.entity_id, x.attack, x.weapon_type) for x in magic.items] == [(FIRST, 10, 5), (SECOND, 10, 7)]
        assert [(x.entity_id, x.attack, x.upgrade_level) for x in holy.items] == [(SECOND, 65, 25), (FIRST, 50, 10)]
        assert [(x.entity_id, x.attack, x.weight, x.requirements["faith"]) for x in fire.items] == [(SECOND, 32, 12.5, 12)]
        assert [(x.entity_id, x.attack) for x in lightning.items] == [(SECOND, 55)]
        magic.items[0].requirements["faith"] = 99
        assert _read(mounted).items[0].requirements["faith"] == 0
        assert scan.call_count == 1


def test_local_sources_are_rechecked_and_failed_builds_do_not_poison_a_retry(mounted, monkeypatch):
    catalog, repo = mounted
    _tracks(repo)
    with patch.object(lookup, "_build_index", side_effect=sqlite3.OperationalError("busy")):
        with pytest.raises(sqlite3.OperationalError):
            _read(mounted)
    assert len(_read(mounted).items) == 2
    repo.verified_database_identity = None
    with pytest.raises(RuntimeError):
        _read(mounted)
    repo.verified_database_identity = (5, 6, 7, 8)
    with patch.object(lookup, "_build_index", wraps=lookup._build_index) as scan:
        assert len(_read(mounted).items) == 2 and scan.call_count == 1
    repo.entities[SECOND]["revoked"] = True
    assert [i.entity_id for i in _read(mounted).items] == [FIRST]
    catalog.article_names[FIRST] = "renamed"
    assert not _read(mounted).items
    catalog.article_names[FIRST] = FIRST
    repo.entities[SECOND]["revoked"] = False
    _insert(repo, FIRST, [_row()])
    assert [i.entity_id for i in _read(mounted).items] == [SECOND]
    assert [i.entity_id for i in _read(mounted, level="max").items] == [SECOND]
    monkeypatch.setattr(repo, "public_only", True)
    with pytest.raises(UnknownWeaponEntry):
        _read(mounted)


def test_withdrawal_mid_scan_fails_closed_then_rebuilds(mounted, monkeypatch):
    _, repo = mounted
    _tracks(repo)
    original = lookup._build_index

    def revoked(*args):
        result = original(*args)
        repo.verified_database_identity = None
        return result

    with monkeypatch.context() as edit:
        edit.setattr(lookup, "_build_index", revoked)
        with pytest.raises(RuntimeError):
            _read(mounted)
    repo.verified_database_identity = (1, 2, 3, 4)
    with patch.object(lookup, "_build_index", wraps=original) as scan:
        assert len(_read(mounted).items) == 2 and scan.call_count == 1


@pytest.mark.parametrize("query", [
    {"field": "physical"}, {"level": True}, {"level": 0.0}, {"level": 26}, {"level": -1},
    {"level": "12"}, {"permitted": 1}, {"permitted": False}, {"dataset": "convergence"},
])
def test_invalid_scope_never_opens_any_records(mounted, query):
    with patch.object(lookup, "weapon_source_stamp", side_effect=AssertionError("unnecessary database read")):
        with pytest.raises(UnknownWeaponEntry):
            _read(mounted, **query)


@pytest.mark.parametrize("problem", [
    "duplicate", "source", "revision", "truncated", "gap", "missing", "malformed", "revoked", "wrong_member",
    "wrong_kind", "foreign", "omitted", "stale_schema", "outer", "other_series", "out_of_range",
])
def test_full_reinforcement_needs_every_level_and_each_reference(mounted, problem):
    _, repo = mounted
    rows = [_row(level=i) for i in range(11)]
    bad = rows[4]
    if problem == "duplicate":
        rows.append(_row(level=4))
    elif problem == "source":
        bad["source_refs"][0]["withdrawn"] = True
    elif problem == "revision":
        bad["source_refs"][0]["revision"] = "sha256:" + "b" * 64
    elif problem == "truncated":
        rows.pop()
    elif problem == "gap":
        rows.remove(bad)
    elif problem == "missing":
        bad["source_refs"].pop()
    elif problem == "malformed":
        bad["source_refs"][0]["record_id"] = []
    elif problem == "revoked":
        bad["revoked"] = True
    elif problem == "wrong_member":
        bad["member_id"] = SECOND
    elif problem == "wrong_kind":
        bad["detail_kind"] = "shield"
    elif problem == "foreign":
        bad["dataset_id"] = "convergence"
    elif problem == "omitted":
        bad["not_applicable_fields"] = ["upgrade_level"]
    elif problem == "stale_schema":
        _insert(repo, FIRST, [_row()], schema="stale")
    elif problem == "outer":
        _insert(repo, FIRST, [_row(level=4)], outer_level=3)
    elif problem == "other_series":
        bad["source_refs"][1]["record_id"] = "9004"
    elif problem == "out_of_range":
        rows.append(_row(level=26))
    _insert(repo, FIRST, rows)
    _insert(repo, SECOND, [_row(SECOND, i) for i in range(11)])
    with patch.object(lookup, "_build_index", wraps=lookup._build_index) as scan:
        assert [hit.entity_id for hit in _read(mounted, level="max").items] == [SECOND]
        fixed = [hit.entity_id for hit in _read(mounted, level=4).items]
        assert fixed == ([FIRST, SECOND] if problem in {"truncated", "stale_schema", "out_of_range"} else [SECOND])
        assert scan.call_count == 2


def test_partial_values_keep_independent_elements_and_levels_but_cannot_establish_max(mounted):
    _, repo = mounted
    rows = [_row(level=i) for i in range(11)]
    rows[3]["attack_power"]["fire"] = None
    rows[5]["attack_power"]["fire"] = 0
    rows[4]["not_applicable_fields"] = ["weight", "requirements.faith", "attack_power.holy"]
    _insert(repo, FIRST, rows)
    _insert(repo, SECOND, [_row(SECOND)])
    assert not _read(mounted, "fire", "max").items
    assert not _read(mounted, "holy", "max").items
    assert not _read(mounted, "fire", 5).items
    assert [x.entity_id for x in _read(mounted, "magic", "max").items] == [FIRST]
    hit, = _read(mounted, "fire", 4).items
    assert (hit.requirements, hit.weight, hit.attack) == (None, None, 24)
    assert [x.entity_id for x in _read(mounted, "fire", 0).items] == [FIRST, SECOND]


def test_duplicate_and_mismatched_series_have_no_order_dependent_fallback(mounted):
    _, repo = mounted
    for member in (FIRST, SECOND):
        rows = [_row(member, 0), _row(member, 1), _row(member, 1), _row(member, 0, "heavy")]
        rows[2]["source_refs"][1]["record_id"] = "9999"
        _insert(repo, member, rows if member == FIRST else list(reversed(rows)))
        matrix = read_weapon_matrix(*mounted, dataset_id="eldenring", entity_id=member, permitted=True)
        assert [r.applicability for r in matrix.rows] == ["ambiguous", "ambiguous", "recorded"]
    assert [(x.entity_id, x.affinity) for x in _read(mounted).items] == [(FIRST, "heavy"), (SECOND, "heavy")]


def _projected(member=FIRST, level=0, affinity="standard"):
    # Match the original projection's fields. Values and extra effects change
    # by level so a fast reader cannot borrow even the +0 requirement or weight.
    row = _row(member, level, affinity)
    row.update(guard_absorption={}, guard_boost=0, scaling_coefficients={}, status_buildup={},
               not_applicable_fields=["defense", "damage_negation", "resistances", "poise"])
    row["source_refs"].append({
        **row["source_refs"][0], "table": "SpEffectParam", "record_id": str(800 + level),
        "revision": weapon_effects._REVISIONS["SpEffectParam"],
    })
    return row


def test_noncanonical_layouts_use_the_conflict_aware_matrix_for_fixed_levels_and_maxima(mounted):
    _, repo = mounted
    _insert(repo, FIRST, [_projected(FIRST, i, a) for a in weapon_matrix.AFFINITIES for i in range(26)])
    _insert(repo, SECOND, [_projected(SECOND, i) for i in range(11)])
    cases = [("fire", 0), ("holy", 10), ("lightning", 12), ("magic", 25), ("magic", "max")]
    with patch.object(weapon_matrix, "_collect", wraps=weapon_matrix._collect) as collect:
        ordered = [_read(mounted, *case) for case in cases]
    assert collect.call_count == 2
    assert [len(result.items) for result in ordered] == [14, 14, 13, 13, 14]
    assert [item.affinity for item in ordered[2].items] == list(weapon_matrix.AFFINITIES)
    assert all(item.requirements["strength"] == 12 and item.weight == 12.5 for item in ordered[2].items)
    repo.verified_database_identity = (5, 6, 7, 8)
    with patch.object(weapon_matrix, "_attack_pattern", return_value=None):
        assert [_read(mounted, *case) for case in cases] == ordered


@pytest.mark.parametrize("bad", [
    "repeated_ref", "stale_effect", "withdrawn", "other_series", "wrong_owner", "duplicate", "omitted", "boolean",
])
def test_projected_rows_cannot_bypass_conflicts_scope_or_dependencies(mounted, bad):
    _, repo = mounted
    rows = [_projected(level=i) for i in range(11)]
    point = rows[4]
    if bad == "repeated_ref":
        point["source_refs"][0]["captured_at"] = ""
    elif bad == "stale_effect":
        point["source_refs"][2]["revision"] = "sha256:" + "9" * 64
    elif bad == "withdrawn":
        point["withdrawn"] = True
    elif bad == "other_series":
        point["source_refs"][1]["record_id"] = "9004"
    elif bad == "wrong_owner":
        point["source_refs"][0]["record_id"] = "20000"
    elif bad == "duplicate":
        rows[3] = point
    elif bad == "omitted":
        point["not_applicable_fields"].append("attack_power.magic")
    elif bad == "boolean":
        point["upgrade_level"] = True
    _insert(repo, FIRST, rows)
    _insert(repo, SECOND, [_projected(SECOND, i) for i in range(11)])
    assert [item.entity_id for item in _read(mounted, level=4).items] == [SECOND]
    assert [item.entity_id for item in _read(mounted, level="max").items] == [SECOND]
    assert repo not in lookup._SLOTS


def test_overlapping_partial_reads_share_work_but_the_next_request_retries(mounted, monkeypatch):
    _, repo = mounted
    _insert(repo, FIRST, [_projected(level=i) for i in range(11) if i != 5])
    _insert(repo, SECOND, [_projected(SECOND, i) for i in range(11)])
    together = Barrier(4)
    original = lookup._build_index
    result = lookup.Future.result

    def build(*args):
        together.wait(timeout=10)
        return original(*args)

    def wait(future, *args, **kwargs):
        slot = lookup._SLOTS.get(repo)
        if slot is not None and future is slot.projection and not future.done():
            together.wait(timeout=10)
        return result(future, *args, **kwargs)

    with monkeypatch.context() as edit:
        edit.setattr(lookup.Future, "result", wait)
        with patch.object(lookup, "_build_index", side_effect=build) as scan:
            with ThreadPoolExecutor(max_workers=4) as pool:
                queries = [pool.submit(_read, mounted, f, l) for f, l in zip(lookup._FIELDS, (0, 5, 10, "max"))]
                results = [q.result() for q in queries]
            assert scan.call_count == 1
    assert [len(r.items) for r in results] == [2, 1, 2, 1]
    assert repo not in lookup._SLOTS
    with patch.object(lookup, "_build_index", wraps=original) as scan:
        assert _read(mounted) == results[0] and scan.call_count == 1


@pytest.mark.parametrize("raw_type", [True, "5", 5.0, 0, -1, None])
def test_combined_weapon_type_requires_the_same_unique_integer_as_the_source(mounted, raw_type):
    _, repo = mounted
    _tracks(repo)
    db = repo._connection
    db.execute("PRAGMA query_only=OFF")
    with db:
        db.execute("UPDATE detail_records SET base_json=? WHERE entity_id=?",
                   (json.dumps({"categories": {"weapon_type": raw_type}}), FIRST))
    db.execute("PRAGMA query_only=ON")
    expected = repo.shared_weapon_types((FIRST, SECOND), VERSION)
    assert expected == {SECOND: 7}
    assert {r.entity_id: r.weapon_type for r in _read(mounted).items} == {FIRST: None, SECOND: 7}
    assert repo not in lookup._SLOTS


def test_two_unqualified_records_do_not_certify_a_weapon_type(mounted):
    _, repo = mounted
    _insert(repo, FIRST, [_projected(level=i) for i in range(5)])
    _insert(repo, FIRST, [_projected(level=i) for i in range(5, 11)])
    _insert(repo, SECOND, [_projected(SECOND, i) for i in range(11)])
    assert repo.shared_weapon_types((FIRST, SECOND), VERSION) == {SECOND: 7}
    assert [r.weapon_type for r in _read(mounted, level="max").items] == [None, 7]
    assert repo not in lookup._SLOTS


def test_changed_grade_evidence_and_revision_do_not_reuse_a_warm_projection(mounted, monkeypatch):
    _, repo = mounted
    _tracks(repo)
    assert len(_read(mounted, level="max").items) == 2
    repo._current_manifest["manifest_sha256"] = "new"
    with monkeypatch.context() as edit:
        edit.setattr(weapon_matrix, "read_scaling_table", lambda _: None)
        assert not _read(mounted, level="max").items
        assert len(_read(mounted).items) == 2
        assert repo not in lookup._SLOTS
    assert len(_read(mounted, level="max").items) == 2
    monkeypatch.setitem(weapon_effects._REVISIONS, "EquipParamWeapon", "sha256:" + "7" * 64)
    assert not _read(mounted, level="max").items
    assert repo not in lookup._SLOTS


@pytest.mark.parametrize("scope", ["manifest", "options", "rag_baseline"])
def test_revoked_mount_cannot_publish_a_warm_result_or_open_the_matrix(mounted, scope):
    _, repo = mounted
    _tracks(repo)
    assert len(_read(mounted).items) == 2
    row = repo._current_manifest if scope == "manifest" else repo._current_manifest.setdefault(scope, {})
    row["withdrawn"] = True
    with patch.object(weapon_matrix, "_records", side_effect=AssertionError("withdrawn data")):
        with pytest.raises(UnknownWeaponEntry):
            _read(mounted)
        matrix = read_weapon_matrix(*mounted, dataset_id="eldenring", entity_id=FIRST, permitted=True)
        assert matrix.availability == "no_data" and not matrix.rows


def _complete_row(member, level=0, affinity="standard"):
    row = _projected(member, level, affinity)
    row["attack_power"] = {
        "physical": 42.0, "fire": float(level), "magic": 0.0 if level < 1 else 0.125 * level,
        "lightning": 0.0, "holy": float(level) if level > 8 else 0.0,
    }
    row["guard_absorption"] = dict.fromkeys(row["attack_power"], 50.0)
    row["guard_boost"] = 1.0
    row["requirements"] = {k: float(v) for k, v in row["requirements"].items()}
    row["scaling_coefficients"] = dict.fromkeys(row["requirements"], 0.0)
    row["status_buildup"] = dict.fromkeys(
        ("bleed", "death_blight", "frost", "madness", "poison", "scarlet_rot", "sleep"), 0.0,
    )
    return row


def _encode(rows):
    return json.dumps({"equipment": {
        "custom_variants": [], "rows": rows, "schema_version": EQUIPMENT_PROJECTION_VERSION,
    }}, sort_keys=True, separators=(",", ":"))


def _attach_rates(repo, count):
    db = repo._connection
    db.execute("PRAGMA query_only=OFF")
    with db:
        db.execute("ALTER TABLE detail_records ADD COLUMN multipliers_json")
        for member, size in ((FIRST, 11), (SECOND, count)):
            rates = [{"level": i, "source_row_id": str(7000 + i)} for i in range(size)]
            db.execute("""UPDATE detail_records SET multipliers_json=?,
                       base_json=json_set(base_json, '$.references.reinforce_type_id', 7000) WHERE entity_id=?""",
                       (json.dumps({"reinforcement": rates}), member))
    db.execute("PRAGMA query_only=ON")


def _compare_decoders(mounted, raw, *, compact, rates=None):
    _, repo = mounted
    _insert(repo, FIRST, [_complete_row(FIRST, i) for i in range(11)])
    _insert(repo, SECOND, [], raw=raw)
    if rates is not None:
        _attach_rates(repo, rates)
    original = weapon_matrix._canonical_attacks
    used = []

    def trace(*args, **kwargs):
        result = original(*args, **kwargs)
        used.append(result is not None)
        return result

    with patch.object(weapon_matrix, "_canonical_attacks", side_effect=trace):
        fast = lookup._build_index(repo, (FIRST, SECOND))
    assert used == [compact]
    with patch.object(weapon_matrix, "_attack_pattern", return_value=None):
        general = lookup._build_index(repo, (FIRST, SECOND))
    assert fast == general
    return fast


@pytest.mark.parametrize("tracks,levels", [(1, 1), (1, 11), (1, 26), (13, 26)])
def test_compact_decoder_binds_full_coordinates_and_measured_zeros(mounted, tracks, levels):
    rows = [_complete_row(SECOND, i, a) for a in weapon_matrix.AFFINITIES[:tracks] for i in range(levels)]
    for i, row in enumerate(rows):
        if i % 3 == 1:
            row["source_refs"].pop()
        if i % 3 == 2:
            row["source_refs"].extend({**row["source_refs"][2], "record_id": str(k)} for k in (88, 89))
    index, complete = _compare_decoders(mounted, _encode(rows), compact=True, rates=levels)
    assert complete
    assert not index.get(("fire", 0)) and not index.get(("lightning", "max"))
    hits = [item for item in index.get(("magic", "max"), ()) if item.member == SECOND]
    assert len(hits) == (tracks if levels > 1 else 0)
    for item in hits:
        assert item.level == levels - 1 and item.attack == 0.125 * item.level
        assert item.weight == item.level + 0.5 and item.requirements == (item.level,) * 5


@pytest.mark.parametrize("effects", [(11, 11), (11, 22, 11), (11, 22, 22), (11, 11, 22)])
def test_duplicate_effect_pointers_cannot_certify_the_coordinate_or_its_maximum(mounted, effects):
    rows = [_complete_row(SECOND, i) for i in range(11)]
    refs = rows[5]["source_refs"]
    sample = refs.pop()
    refs.extend({**sample, "record_id": str(key)} for key in effects)
    index, complete = _compare_decoders(mounted, _encode(rows), compact=False)
    assert not complete
    assert [hit.member for hit in index["fire", 4]] == [FIRST, SECOND]
    assert [hit.member for hit in index["fire", 5]] == [FIRST]
    assert [hit.member for hit in index["fire", "max"]] == [FIRST]
    matrix = read_weapon_matrix(*mounted, dataset_id="eldenring", entity_id=SECOND, permitted=True)
    assert matrix.availability == "partial"
    assert [item.upgrade_level for item in matrix.rows] == [*range(5), *range(6, 11)]


@pytest.mark.parametrize("problem", [
    "missed_level", "wrong_rate", "wrong_member", "wrong_affinity", "duplicate", "bogus_weight", "stale",
    "revoked", "source_revoked", "stale_effect", "invalid_ref", "stronger_scope", "missing", "zero_omitted",
    "stale_schema", "overlay_patch", "duplicate_section", "escaped_key", "marker", "extra_comma",
    "truncated", "late_wrong_version", "malformed", "other_extractor", "int_value", "hidden_zero",
])
def test_compact_decoder_never_uses_a_prefix_or_a_different_claim(mounted, problem):
    rows = [_complete_row(SECOND, i) for i in range(11)]
    bad = rows[5]
    if problem == "missed_level":
        rows.pop(5)
    elif problem == "wrong_rate":
        bad["source_refs"][1]["record_id"] = "7007"
    elif problem == "wrong_member":
        bad["source_refs"][0]["record_id"] = "10000"
    elif problem == "wrong_affinity":
        bad["affinity"] = "heavy"
    elif problem == "duplicate":
        rows[6] = bad
    elif problem == "bogus_weight":
        bad["weight"] = False
    elif problem == "stale":
        bad["source_refs"][1]["revision"] = "sha256:" + "a" * 64
    elif problem == "revoked":
        bad["withdrawn"] = True
    elif problem == "source_revoked":
        bad["source_refs"][0]["revoked"] = True
    elif problem == "stale_effect":
        bad["source_refs"][2]["revision"] = "sha256:" + "0" * 64
    elif problem == "invalid_ref":
        bad["source_refs"][2]["record_id"] = "NaN"
    elif problem == "stronger_scope":
        bad["source_refs"][1]["visibility"] = "public_only"
    elif problem == "missing":
        del bad["attack_power"]["fire"]
    elif problem == "zero_omitted":
        rows[0]["not_applicable_fields"].append("attack_power.fire")
    elif problem == "late_wrong_version":
        rows[-1]["source_refs"][1]["game_version"] = "1.16"
    elif problem == "other_extractor":
        bad["source_refs"][1]["extractor_version"] = "other"
    elif problem == "int_value":
        bad["attack_power"]["fire"] = 5
    elif problem == "hidden_zero":
        rows[0]["unknown"] = True
    raw = _encode(rows)
    if problem == "stale_schema":
        raw = raw.replace(EQUIPMENT_PROJECTION_VERSION, "stale")
    elif problem == "overlay_patch":
        raw = '{"_ov_patch":true,' + raw[1:]
    elif problem == "duplicate_section":
        raw = raw[:-1] + ',"equipment":{"rows":[]}}'
    elif problem == "escaped_key":
        raw = raw.replace('"rows"', r'"\u0072ows"')
    elif problem == "marker":
        raw = '{"unrelated":"__weapon_rows__",' + raw[1:]
    elif problem == "extra_comma":
        raw = raw.replace('],"schema_version"', ',],"schema_version"')
    elif problem == "truncated":
        raw = raw[:-3]
    elif problem == "malformed":
        raw = raw.replace('"weight":5.5', '"weight":05.5')
    _compare_decoders(mounted, raw, compact=False)


@pytest.mark.parametrize("scope", ["computed", "equipment"])
@pytest.mark.parametrize("key,value", [
    ("revoked", True), ("withdrawn", True), ("reviewed", False), ("public_only", True),
    ("uses", ["public"]), ("visibility", "public_only"), ("_ov_patch", {}), ("dataset_id", "other"),
    ("member_id", FIRST), ("game_version", "1.16"), ("build_id", "retired"),
    ("entity_id", FIRST), ("context", "pvp"), ("detail_kind", "shield"), ("unknown", True),
])
def test_enclosing_scope_applies_to_every_projected_row(mounted, scope, key, value):
    raw = json.loads(_encode([_complete_row(SECOND, i) for i in range(11)]))
    node = raw if scope == "computed" else raw["equipment"]
    node[key] = value
    index, reusable = _compare_decoders(mounted, json.dumps(raw, sort_keys=True, separators=(",", ":")), compact=False)
    assert not reusable
    assert {hit.member for hits in index.values() for hit in hits} == {FIRST}
    assert weapon_matrix.read_matrix_sources(mounted[1], (SECOND,)) is None


@pytest.mark.parametrize("needle,replacement", [
    ('{"equipment":', '{"equipment":{"withdrawn":true},"equipment":'),
    ('"rows":[', '"rows":[],"rows":['),
    ('"schema_version":', '"schema_version":"retired","schema_version":'),
    ('"record_id":', '"record_id":"123","record_id":'),
    ('"visibility":', r'"\u0076isibility":"public_only","visibility":'),
    ('"attack_power":', '"attack_power":null,"attack_power":'),
    ('"fire":1.0', '"fire":99.0,"fire":1.0'),
    ('"fire":1.0', '"fire":NaN'),
    ('"guard_boost":1.0', '"guard_boost":Infinity'),
    ('"weight":1.5', '"weight":-Infinity'),
    ('"custom_variants":[]', '"custom_variants":' + "[" * 1500 + "]" * 1500),
], ids=["equipment", "rows", "schema", "reference", "escaped", "attack", "number", "nan", "inf", "neg-inf", "deep"])
def test_invalid_or_ambiguous_json_never_uses_last_value_or_escapes(mounted, needle, replacement):
    raw = _encode([_complete_row(SECOND, i) for i in range(11)])
    assert needle in raw
    index, reusable = _compare_decoders(mounted, raw.replace(needle, replacement, 1), compact=False)
    assert not reusable and {hit.member for hits in index.values() for hit in hits} == {FIRST}
    assert weapon_matrix.read_matrix_sources(mounted[1], (SECOND,)) is None


@pytest.mark.parametrize("levels,rates", [(1, None), (1, 0), (1, 11), (11, 26), (26, 11)])
def test_cut_off_or_contradictory_tracks_never_certify_a_maximum(mounted, levels, rates):
    rows = [_complete_row(SECOND, i) for i in range(levels)]
    rows[0]["attack_power"]["fire"] = 3.0
    index, reusable = _compare_decoders(mounted, _encode(rows), compact=True, rates=rates)
    assert not reusable
    assert [hit.member for hit in index["fire", 0]] == [SECOND]
    assert [hit.member for hit in index["fire", "max"]] == [FIRST]


@pytest.mark.parametrize("record,accepted", [("0", True), ("9" * 20, True), ("9" * 21, False),
                                            ("002", False), ("１", False), ("+1", False)])
def test_canonical_source_ids_have_exact_ascii_width(mounted, record, accepted):
    rows = [_complete_row(SECOND, i) for i in range(11)]
    rows[5]["source_refs"][2]["record_id"] = record
    index, complete = _compare_decoders(mounted, _encode(rows), compact=accepted)
    assert complete is accepted
    assert len(index["fire", 5]) == len(index["fire", "max"]) == 1 + int(accepted)


@pytest.mark.parametrize("value,compact", [
    (0.000000001, False), (1.25, True), (99999999.5, True), (100000000.0, False),
    (-0.0, False), (0, False), (1, False), (False, False), (None, False), (-1.0, False),
])
def test_numeric_boundaries_preserve_measured_zero_and_unknown(mounted, value, compact):
    rows = [_complete_row(SECOND, i) for i in range(11)]
    rows[7]["attack_power"]["fire"] = value
    index, reusable = _compare_decoders(mounted, _encode(rows), compact=compact)
    valid = type(value) in (int, float) and value >= 0
    assert reusable is valid
    assert len(index["fire", "max"]) == 1 + int(valid)
    matches = [x for x in index["fire", 7] if x.member == SECOND]
    assert len(matches) == int(valid and value > 0)
    if matches:
        assert matches[0].attack == value and type(matches[0].attack) is type(value)


@pytest.mark.parametrize("fault", ["withdrawn", "public", "version", "visibility", "source", "member", "link"])
def test_warm_compact_result_rechecks_mutable_eligibility_without_another_sql_pass(mounted, monkeypatch, fault):
    catalog, repo = mounted
    for key in (FIRST, SECOND):
        _insert(repo, key, [], raw=_encode([_complete_row(key, i) for i in range(11)]))
    assert [x.entity_id for x in _read(mounted, level=5).items] == [FIRST, SECOND]
    project = lookup._projection

    def change(*args):
        result = project(*args)
        if fault == "withdrawn":
            repo.entities[SECOND]["withdrawn"] = True
        elif fault == "public":
            repo.public_only = True
        elif fault == "version":
            repo._current_manifest["options"]["detail_game_version"] = "old"
        elif fault == "visibility":
            repo.entities[SECOND]["visibility"] = "public_only"
        elif fault == "source":
            repo.entities[SECOND]["source_refs"][0]["revoked"] = True
        elif fault == "member":
            catalog.member_ids[SECOND] = ()
        elif fault == "link":
            repo.entities[SECOND]["source_refs"][0]["public_only"] = True
        return result

    with monkeypatch.context() as edit:
        edit.setattr(lookup, "_projection", change)
        with patch.object(repo, "get_entities_many", wraps=repo.get_entities_many) as reads:
            with patch.object(lookup, "_build_index", side_effect=AssertionError("warm projection")):
                with pytest.raises(RuntimeError):
                    _read(mounted, level=5)
        assert reads.call_count == 1
    if fault in {"public", "version"}:
        with pytest.raises(UnknownWeaponEntry):
            _read(mounted, level=5)
    else:
        assert [x.entity_id for x in _read(mounted, level=5).items] == [FIRST]


@pytest.mark.parametrize("fault", [
    "uniform_shift", "wrong_origin", "bad_base", "bad_series", "null_series", "duplicate_origin",
    "duplicate_level", "boolean_level", "fake_length", "overlong", "missing_origin", "boolean_origin",
    "bad_tail", "revoked_base", "revoked_series", "revoked_tail", "foreign_base", "foreign_series",
    "foreign_kind", "public_refs", "wrong_type_owner", "wrong_rate_member",
])
def test_rate_evidence_cannot_be_inferred_from_a_matching_length(mounted, fault):
    _, repo = mounted
    for member in (FIRST, SECOND):
        rows = [_complete_row(member, i) for i in range(11)]
        if member == SECOND and fault == "uniform_shift":
            for i, row in enumerate(rows):
                row["source_refs"][1]["record_id"] = str(11000 + i)
        _insert(repo, member, [], raw=_encode(rows))
    _attach_rates(repo, 27 if fault == "overlong" else 11)
    db = repo._connection
    raw, extra = db.execute("SELECT base_json,multipliers_json FROM detail_records WHERE entity_id=?",
                            (SECOND,)).fetchone()
    base, series = json.loads(raw), json.loads(extra)
    rates = series["reinforcement"]
    if fault == "wrong_origin":
        base["references"]["reinforce_type_id"] = 9000
    elif fault == "boolean_origin":
        base["references"]["reinforce_type_id"] = True
    elif fault == "missing_origin":
        del base["references"]
    elif fault == "fake_length":
        series["reinforcement"] = [None] * len(rates)
    elif fault == "bad_tail":
        rates[-1]["source_row_id"] = "7011"
    elif fault == "boolean_level":
        rates[0]["level"] = False
    elif fault == "duplicate_level":
        rates[-1] = rates[-2]
    elif fault == "revoked_base":
        base["withdrawn"] = True
    elif fault == "revoked_series":
        series["revoked"] = True
    elif fault == "revoked_tail":
        rates[-1]["uses"] = ["public"]
    elif fault == "foreign_base":
        base["build_id"] = "other"
    elif fault == "foreign_series":
        series["game_version"] = "1.16"
    elif fault == "foreign_kind":
        base["flags"] = {"detail_kind": "shield"}
    elif fault == "public_refs":
        base["references"]["visibility"] = "public_only"
    elif fault == "wrong_type_owner":
        base["categories"]["entity_id"] = FIRST
    elif fault == "wrong_rate_member":
        rates[-1]["member_id"] = FIRST
    raw, extra = json.dumps(base), json.dumps(series)
    if fault == "duplicate_origin":
        raw = raw.replace('"reinforce_type_id":', '"reinforce_type_id":9000,"reinforce_type_id":')
    elif fault == "bad_base":
        raw = "{"
    elif fault == "bad_series":
        extra = "!"
    elif fault == "null_series":
        extra = None
    db.execute("PRAGMA query_only=OFF")
    with db:
        db.execute("UPDATE detail_records SET base_json=?,multipliers_json=? WHERE entity_id=?", (raw, extra, SECOND))
    db.execute("PRAGMA query_only=ON")
    assert [r.entity_id for r in _read(mounted, "fire", 5).items] == [FIRST]
    assert [r.entity_id for r in _read(mounted, "fire", "max").items] == [FIRST]
    assert repo not in lookup._SLOTS
    matrix = weapon_matrix.read_matrix_sources(repo, (SECOND,))
    assert matrix is None or all(point.state == "ambiguous" for point in matrix.points)
    with patch.object(weapon_matrix, "_attack_pattern", return_value=None):
        assert [r.entity_id for r in _read(mounted, "fire", 5).items] == [FIRST]
        assert repo not in lookup._SLOTS
    with pytest.raises(ValueError, match="unverified weapon base"):
        tuple(weapon_matrix.iter_weapon_bases(repo, (FIRST, SECOND), weapon_effects._REVISIONS))


@pytest.mark.parametrize("damage_tail", [False, True])
def test_reverse_base_decoder_verifies_through_the_last_affinity(mounted, damage_tail):
    _, repo = mounted
    _insert(repo, FIRST, [_complete_row(FIRST, i) for i in range(11)])
    rows = [_complete_row(SECOND, i, a) for a in weapon_matrix.AFFINITIES for i in range(26)]
    if damage_tail:
        rows[-1]["source_refs"][1]["revision"] = "sha256:" + "0" * 64
    _insert(repo, SECOND, [], raw=_encode(rows))
    _attach_rates(repo, 26)

    def bases():
        return tuple(weapon_matrix.iter_weapon_bases(repo, (FIRST, SECOND), weapon_effects._REVISIONS))

    if damage_tail:
        with pytest.raises(ValueError, match="unverified weapon base"):
            bases()
        return
    with patch.object(weapon_matrix, "_canonical_attacks", wraps=weapon_matrix._canonical_attacks) as compact:
        fast = bases()
    assert compact.call_count == 1 and compact.call_args.kwargs["bases_only"]
    with patch.object(weapon_matrix, "_attack_pattern", return_value=None):
        assert fast == bases()
    assert [p.values for p in fast if p.member_id == SECOND] == rows[::26]


@pytest.mark.parametrize("foreign", ["shield", "ammo"])
def test_only_a_single_local_kind_can_certify_a_weapon_member(mounted, foreign):
    _, repo = mounted
    _tracks(repo)
    db = repo._connection
    db.execute("PRAGMA query_only=OFF")
    with db:
        db.execute("""INSERT INTO detail_records SELECT build_id,entity_id,game_version,context,?,
            affinity,upgrade_level,'public_only',computed_json,base_json FROM detail_records WHERE entity_id=?""",
                   (foreign, SECOND))
    db.execute("PRAGMA query_only=ON")
    assert [item.entity_id for item in _read(mounted, "magic", 12).items] == [SECOND]
    db.execute("PRAGMA query_only=OFF")
    with db:
        db.execute("UPDATE detail_records SET visibility='local_only' WHERE detail_kind=?", (foreign,))
    db.execute("PRAGMA query_only=ON")

    assert weapon_matrix.read_matrix_sources(repo, (SECOND,)) is None
    assert not _read(mounted, "magic", 12).items
    assert [item.entity_id for item in _read(mounted, "magic", 0).items] == [FIRST]
    assert repo not in lookup._SLOTS
    with pytest.raises(ValueError, match="unverified weapon base"):
        tuple(weapon_matrix.iter_weapon_bases(repo, (SECOND,), weapon_effects._REVISIONS))


@pytest.mark.parametrize("count", [0, 1, 11])
def test_fixed_levels_stop_at_the_last_independent_standard_rate(mounted, count):
    _, repo = mounted
    rows = [_complete_row(SECOND, i) for i in range(26)]
    rows[0]["attack_power"]["fire"] = 1.0
    index, reusable = _compare_decoders(mounted, _encode(rows), compact=True, rates=count)
    assert not reusable
    fixed = [level for level in range(26)
             if any(hit.member == SECOND for hit in index.get(("fire", level), ()))]
    assert fixed == list(range(max(1, count)))
    assert [hit.member for hit in index["fire", "max"]] == [FIRST]
    result = read_weapon_matrix(*mounted, dataset_id="eldenring", entity_id=SECOND, permitted=True)
    assert result.availability == "partial"
    assert list(result.upgrade_levels) == fixed
    assert all(r.attack_power["physical"] == 42.0 for r in result.rows)
    assert not _read(mounted, "fire", 12).items and repo not in lookup._SLOTS
    with pytest.raises(ValueError, match="unverified weapon base"):
        tuple(weapon_matrix.iter_weapon_bases(repo, (FIRST, SECOND), weapon_effects._REVISIONS))


@pytest.mark.parametrize("change", ["new_member", "catalog_name", "item", "manifest", "restore"])
def test_cold_projection_rechecks_the_complete_visible_set_at_handoff(mounted, change):
    catalog, repo = mounted
    _tracks(repo)
    if change == "new_member":
        catalog.member_ids[SECOND] = ()
    if change == "restore":
        repo.entities[SECOND]["revoked"] = True
    started, release = Event(), Event()
    build = lookup._build_index

    def pause(*args):
        value = build(*args)
        started.set()
        assert release.wait(5)
        return value

    # A single SQLite worker pauses after the cold scan. Only the catalog or
    # the previously read evidence changes on the calling thread.
    with patch.object(lookup, "_build_index", side_effect=pause), ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_read, mounted, "magic", 5)
        try:
            assert started.wait(5)
            if change == "new_member":
                catalog.member_ids[SECOND] = (SECOND,)
            elif change == "catalog_name":
                catalog.article_names[SECOND] = "另一件同号武器"
            elif change == "item":
                repo.entities[SECOND]["source_refs"][0]["display_allowed"] = False
            elif change == "manifest":
                repo._current_manifest["options"]["display_allowed"] = False
            else:
                del repo.entities[SECOND]["revoked"]
        finally:
            release.set()
        with pytest.raises(RuntimeError):
            future.result(timeout=5)

    catalog.article_names[SECOND] = SECOND
    repo.entities[SECOND]["source_refs"][0].pop("display_allowed", None)
    repo._current_manifest["options"].pop("display_allowed", None)
    assert [item.entity_id for item in _read(mounted, "holy", 5).items] == [FIRST, SECOND]


@pytest.mark.parametrize("scope", ["overlay", "dataset", "base", "row", "source", "kind"])
def test_shared_numbers_do_not_authorize_cross_dataset_or_cross_kind_results(mounted, scope):
    catalog, repo = mounted
    _tracks(repo)
    # Both names are deliberately identical. +12 is available only on SECOND.
    for member in (FIRST, SECOND):
        catalog.article_names[member] = repo.entities[member]["name_zh"] = "同名"
    assert [item.entity_id for item in _read(mounted, "holy", 12).items] == [SECOND]
    if scope == "overlay":
        repo._overlay_mode = True
    elif scope == "dataset":
        repo._current_manifest["options"]["dataset_id"] = "convergence"
    elif scope == "base":
        repo._current_manifest["overlay_base"] = {"dataset": "eldenring"}
    elif scope == "row":
        repo.entities[SECOND]["dataset_id"] = "the-hollow-throne"
    elif scope == "source":
        repo.entities[SECOND]["source_refs"][1]["game_version"] = "convergence-3.0.2.0"
    else:
        repo.entities[SECOND]["entity_type"] = "shield"
    if scope in ("overlay", "dataset", "base"):
        with patch.object(repo, "get_entities_many", side_effect=AssertionError("cross-dataset read")):
            with pytest.raises(UnknownWeaponEntry):
                _read(mounted, "holy", 12)
    else:
        assert _read(mounted, "holy", 12).items == ()
        assert [item.entity_id for item in _read(mounted, "holy", 10).items] == [FIRST]

from __future__ import annotations

from collections.abc import Iterator
from copy import deepcopy
from functools import partial
import json
import sqlite3
import threading
from types import SimpleNamespace
from typing import Any
import zlib

import pytest

from elden_rag.domain.answer import EvidenceSourceRef
from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.equipment import NumericPredicate, matches_selection
from elden_rag.domain.equipment_evidence import configuration_fact
from elden_rag.domain.weapon_scaling import (
    ScalingUnavailable, grades_match, parse_scaling_table, scaling_fact, scaling_layout, scaling_pointer,
)
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.equipment_filtering import read_equipment


_VANILLA = "1.17.1"
_CONVERGENCE = "convergence-3.0.2.0/regulation-11711000"
_THT = "tht-1.17.1-2026.09.28/regulation-11711000"
_REVISION = "sha256:" + "a" * 64


def _section(version: str = _VANILLA) -> dict[str, Any]:
    layout = scaling_layout(version)
    # Distinct synthetic cutoffs ensure the reader really consults each table.
    minima = [126 + 20 * (len(layout.grades) - 7 - i) for i in range(len(layout.grades) - 2)] + [1, 0]
    rows = []
    for index, (grade, minimum) in enumerate(zip(layout.grades, minima, strict=True)):
        display = f">= {minimum}" if not index else f"{minimum} – {minima[index-1] - 1}"
        rows.append({"label": "S (Ｓ)" if grade == "S" else grade,
                     "range_display": display if minimum else "= 0",
                     "value_display": f"MenuValueTableParam#{100 + index}"})
    return {
        "availability": "available", "kind": "mechanic",
        "context": {"context": "shared", "game_version": layout.source_version},
        "data": {"mode": "standard", "dataset_id": layout.dataset, "evidence_level": "game_param",
                 "thresholds": rows},
        "source_refs": [{"kind": "fact", "source_id": layout.menu_ref,
                         "game_version": layout.source_version, "revision": layout.source_version}],
    }


@pytest.fixture
def repo() -> Iterator[DetailReadOnlyRepository]:
    repository = object.__new__(DetailReadOnlyRepository)
    repository._connection = sqlite3.connect(":memory:")
    repository._conn_lock = threading.Lock()
    repository._conn_tls = threading.local()
    repository._closed = False
    repository._extra_connections = []
    repository._serving_reads = None
    repository._overlay_mode = False
    repository._current_manifest = {"active_build_id": "build", "options": {"detail_game_version": _VANILLA}}
    repository.public_only = False
    repository._connection.executescript("""
        CREATE TABLE entry_enrichments(build_id,entity_id,kind,visibility,section_json);
        CREATE TABLE detail_records(
            build_id,entity_id,game_version,context,detail_kind,affinity,upgrade_level,visibility,computed_json
        );
        CREATE INDEX detail_entity ON detail_records(build_id, entity_id, game_version, context);
    """)
    try:
        yield repository
    finally:
        repository.close()


def _put_table(repo: DetailReadOnlyRepository, version: str = _VANILLA) -> None:
    repo._current_manifest["options"]["detail_game_version"] = version
    repo._connection.execute(
        "INSERT INTO entry_enrichments VALUES ('build',?,'mechanic','local_only',?)",
        (scaling_layout(version).source_id, json.dumps(_section(version))),
    )


def _row(
    level: int, faith: Any = 1.26, *, weight: float = 3, affinity: str | None = "standard",
    version: str = _VANILLA, intelligence: float = 1.16,
) -> dict[str, Any]:
    return {
        "weight": weight, "upgrade_level": level, "affinity": affinity,
        "scaling_coefficients": {"faith": faith, "intelligence": intelligence},
        "source_refs": [
            {"source_id": "fixture", "table": table, "record_id": str(record), "revision": _REVISION,
             "game_version": version, "visibility": "local_only", "captured_at": "2026-01-01",
             "extractor_version": "test"}
            for table, record in (("EquipParamWeapon", 123), ("ReinforceParamWeapon", level + 100))
        ],
    }


def _insert(
    repo: DetailReadOnlyRepository, *rows: dict[str, Any], entity: str = "one", context: str = "shared",
    schema: str = EQUIPMENT_PROJECTION_VERSION,
) -> None:
    repo._connection.execute(
        "INSERT INTO detail_records VALUES ('build',?,?,?,'weapon',NULL,NULL,'local_only',?)",
        (entity, repo.manifest["options"]["detail_game_version"], context,
         json.dumps({"equipment": {"rows": rows, "schema_version": schema}})),
    )


def _search(repo: DetailReadOnlyRepository, selected: dict[str, Any] | None = None, **more: Any):
    options = {"entity_ids": frozenset({"one"}), "contexts": frozenset({"shared"}),
               "branches": (), "manual": (), "selected": selected or {"scaling.faith": "S"}}
    return repo.matching_equipment_configurations(**{**options, **more})[0]


@pytest.mark.parametrize(("version", "grade", "rank"), [
    (_VANILLA, "S", 0), (_CONVERGENCE, "S+", 1), (_THT, "A-", 6),
])
def test_cutoffs_come_from_the_current_build(repo, version, grade, rank):
    _put_table(repo, version)
    _insert(repo, _row(0, 1.54 if version == _CONVERGENCE else
                       (2.66 if version == _THT else 1.26), version=version))
    config = _search(repo, {"scaling.faith": grade})["one"][0]
    assert config["scaling_grades"] == {"faith": grade}
    assert config["scaling_source_id"] == scaling_layout(version).source_id
    assert config["scaling_thresholds"]["faith"]["record_id"] == str(100 + rank)
    assert repo.configuration_sources({"one": (config,)})["one"][0]
    assert "scaling_coefficients" not in config["values"]


def test_exact_and_at_least_use_release_order_and_both_attributes(repo):
    _put_table(repo, _CONVERGENCE)
    _insert(repo, _row(0, 1.26, version=_CONVERGENCE), _row(1, 1.46, version=_CONVERGENCE),
            _row(2, 1.66, version=_CONVERGENCE, intelligence=0), _row(3, 1.80, version=_CONVERGENCE))
    exact = _search(repo)["one"]
    assert [row["upgrade_level"] for row in exact] == [0]
    selected = {"scaling.faith": ">=S", "scaling.intelligence": "A"}
    configs = _search(repo, selected)["one"]
    assert [row["upgrade_level"] for row in configs] == [0, 1, 3]
    assert all(matches_selection(row, selected) for row in configs)
    assert not matches_selection(configs[1], {"scaling.faith": "S"})
    assert not matches_selection({"scaling": {"faith": "S"}}, selected)
    assert not matches_selection({"scaling.faith": "S"}, {"scaling.faith": "S"})


def test_use_unrounded_coefficient_except_binary_error_at_exact_cutoff(repo):
    _put_table(repo)
    _insert(repo, _row(0, 1.2599999999999998), _row(1, 1.259999999), _row(2, 0.0))
    assert [row["upgrade_level"] for row in _search(repo)["one"]] == [0]
    assert [row["upgrade_level"] for row in _search(repo, {"scaling.faith": "A"})["one"]] == [1]


@pytest.mark.parametrize("version", [_VANILLA, _CONVERGENCE, _THT])
def test_early_filter_matches_all_verified_boundaries(version):
    layout = scaling_layout(version)
    table = parse_scaling_table(layout, _section(version), _REVISION)
    for target in layout.grades[:-1]:
        for prefix in ("", ">="):
            terms = {"faith": prefix + target}
            possible = table.grade_filter(terms)
            for minimum in table.minima:
                for step in (-0.001, 0, 0.001):
                    coefficient = max(0, minimum + step) / 100
                    fields = table.project({"faith": coefficient}, ("faith",))
                    assert possible(fields) == grades_match(fields["scaling_grades"], terms, layout)
            assert possible({"scaling_coefficients": {"faith": None}})


def test_unverifiable_nonmatch_is_not_reported_as_measured_zero(repo):
    _put_table(repo)
    _insert(repo, _row(0, 0.0) | {"source_refs": []})
    with pytest.raises(ScalingUnavailable):
        _search(repo)


@pytest.mark.parametrize("field", ["mode", "dataset_id", "evidence_level", "source_version", "source_kind",
                                   "partial", "version", "missing", "order", "gap", "row", "range", "label"])
def test_unverified_or_inconsistent_menu_tables_fail_closed(field):
    section = _section()
    rows = section["data"]["thresholds"]
    if field in ("mode", "dataset_id", "evidence_level"):
        section["data"][field] = "other"
    elif field == "source_version":
        section["source_refs"][0]["revision"] = "old"
    elif field == "source_kind":
        section["source_refs"][0]["kind"] = "opinion"
    elif field == "partial":
        section["availability"] = "partial"
    elif field == "version":
        section["context"]["game_version"] = "old"
    elif field == "missing":
        rows.pop()
    elif field == "order":
        rows.reverse()
    elif field == "gap":
        rows[1]["range_display"] = "106 – 124"
    elif field == "row":
        rows[2]["value_display"] = "MenuValueTableParam#100"
    elif field == "range":
        rows[0]["range_display"] = ">= 126.00"
    elif field == "label":
        rows[0]["label"] = "S (Ａ)"
    with pytest.raises(ScalingUnavailable):
        parse_scaling_table(scaling_layout(_VANILLA), section, _REVISION)


@pytest.mark.parametrize("bad", [None, True, float("inf"), float("nan"), -1, 10**400, "1.75"])
def test_invalid_coefficients_are_not_grades(repo, bad):
    _put_table(repo)
    _insert(repo, _row(0, bad))
    with pytest.raises(ScalingUnavailable):
        _search(repo)


@pytest.mark.parametrize("grade", ["U", "S+", ">A", "-", "SS", "s", 1])
def test_unsupported_grade_refuses_instead_of_broadening(repo, grade):
    _put_table(repo)
    with pytest.raises(ScalingUnavailable):
        _search(repo, {"scaling.intelligence": grade})


@pytest.mark.parametrize("problem", ["missing", "duplicate", "wrong_build", "public", "guide",
                                     "edition", "malformed", "bad_schema", "row", "wrong_record",
                                     "wrong_version", "missing_rate", "duplicate_rate"])
def test_unverified_sources_refuse(repo, problem):
    _put_table(repo)
    row = _row(0)
    db = repo._connection
    if problem == "missing":
        db.execute("DROP TABLE entry_enrichments")
    if problem == "duplicate":
        _put_table(repo)
    if problem == "wrong_build":
        db.execute("UPDATE entry_enrichments SET build_id='other'")
    if problem == "public":
        repo.public_only = True
    if problem == "guide":
        repo.is_mod_guide = True
    if problem == "edition":
        repo._current_manifest["options"]["detail_game_version"] = "convergence-3.0.2.0/regulation-999"
    if problem == "malformed":
        db.execute("UPDATE entry_enrichments SET section_json='{'")
    if problem == "wrong_version":
        row["source_refs"][-1]["game_version"] = "old"
    if problem == "wrong_record":
        row["source_refs"][-1]["record_id"] = "unknown"
    if problem == "missing_rate":
        row["source_refs"].pop()
    if problem == "duplicate_rate":
        row["source_refs"].append(row["source_refs"][-1])
    if problem == "row":
        _insert(repo, _row(0, 0.5))
    _insert(repo, row, schema="other" if problem == "bad_schema" else EQUIPMENT_PROJECTION_VERSION)
    with pytest.raises(ScalingUnavailable):
        _search(repo)


def test_weight_affinity_context_and_grade_must_all_match_one_row(repo):
    _put_table(repo)
    _insert(repo, _row(0, weight=9), _row(1, 0.8, weight=2), _row(0, weight=1, affinity="cold"))
    _insert(repo, _row(0, weight=1), context="pvp")
    selected = {"scaling.faith": "S", "affinity": "standard"}
    options = {"manual": (NumericPredicate("weight", "lt", 4),)}
    assert not _search(repo, selected, **options)
    assert not _search(repo, {**selected, "upgrade_level": 1})
    options["branches"] = ((NumericPredicate("weight", "eq", 3),), (NumericPredicate("weight", "eq", 1),))
    hit = _search(repo, selected, **options, contexts=frozenset({"shared", "pvp"}))["one"][0]
    assert (hit["context"], hit["branches"], hit["values"]["weight"]) == ("pvp", [1], 1)


def test_maximum_is_per_track_before_filtering_and_beyond_display_limit(repo):
    _put_table(repo)
    _insert(repo, *(_row(i, weight=1 if i < 15 else 3) for i in range(16)),
            *(_row(i, 0.4 if i == 10 else 1.5, affinity="cold") for i in range(11)))
    selected = {"upgrade_level": "max", "scaling.faith": "S"}
    assert not _search(repo, selected, manual=(NumericPredicate("weight", "lt", 2),))
    assert _search(repo, selected, include_configurations=False) == {"one": ()}
    found = _search(repo, selected)["one"]
    assert len(found) == 1 and found[0]["upgrade_level"] == 15 and matches_selection(found[0], selected)
    assert not matches_selection({**found[0], "is_max_upgrade": False}, selected)
    solo = _search(repo, {"upgrade_level": "max"})["one"]
    assert [(r["affinity"], r["upgrade_level"]) for r in solo] == [("standard", 15), ("cold", 10)]
    assert all("scaling_grades" not in r and r["is_max_upgrade"] for r in solo)
    assert all(repo.configuration_sources({"one": solo})["one"])
    fake = _search(repo, {"upgrade_level": 3})["one"][0] | {"is_max_upgrade": True}
    assert repo.configuration_sources({"one": [fake]}) == {"one": ((),)}


@pytest.mark.parametrize("problem", ["gap", "duplicate", "missing_ref", "changed_weapon", "changed_rate",
                                     "no_level", "overflow", "unverified_baseline", "mixed_revision"])
def test_maximum_requires_a_single_complete_chain(repo, problem, monkeypatch):
    rows = [_row(i) for i in range(3)]
    if problem == "gap":
        rows.pop(1)
    if problem == "duplicate":
        rows.append(_row(1))
    if problem == "missing_ref":
        rows[-1]["source_refs"] = []
    if problem == "changed_weapon":
        rows[1]["source_refs"][0]["record_id"] = "9999"
    if problem == "changed_rate":
        rows[-1]["source_refs"][1]["record_id"] = "104"
    if problem == "mixed_revision":
        rows[1]["source_refs"][1]["revision"] = "sha256:" + "f" * 64
    if problem == "no_level":
        rows = rows[:1]
    if problem == "overflow":
        rows.append(_row(10**10))
    if problem == "unverified_baseline":
        from elden_rag.storage import weapon_scaling

        original = weapon_scaling.iter_equipment_source_rows

        def inherited(*args, **kwargs):
            for key, row, refs in original(*args, **kwargs):
                yield key, row, tuple(ref | {"_inheritance": SimpleNamespace(complete_series=False)}
                                      for ref in refs)

        monkeypatch.setattr(weapon_scaling, "iter_equipment_source_rows", inherited)
    _insert(repo, *rows)
    with pytest.raises(ScalingUnavailable):
        _search(repo, {"upgrade_level": "max"})


def test_compact_projection_narrows_owners_only_and_old_selection_unchanged(repo):
    _put_table(repo)
    _insert(repo, *(_row(i, 1.28 if i == 12 else 0.3, weight=2) for i in range(13)))
    db = repo._connection
    db.executescript("""
        CREATE TABLE equipment_entities(entity_id);
        INSERT INTO equipment_entities VALUES ('one');
        CREATE TABLE equipment(entity_id,context,ordinal,payload,n0);
    """)
    for level in range(13):
        values = {"affinity": "standard", "upgrade_level": level, "weight": 2}
        db.execute("INSERT INTO equipment VALUES ('one','shared',?,?,2)",
                   (level, zlib.compress(json.dumps(values).encode())))
    read = partial(read_equipment, db)
    repo._serving_reads = SimpleNamespace(kind="detail", equipment=read, close=lambda: None)
    requirement = (NumericPredicate("weight", "lt", 3),)
    rows = _search(repo, manual=requirement)["one"]
    assert len(rows) == 1 and rows[0]["upgrade_level"] == 12
    assert _search(repo, manual=(NumericPredicate("weight", "gt", 3),)) == {}
    ordinary = _search(repo, {"upgrade_level": 12})["one"][0]
    assert "scaling_grades" not in ordinary and ordinary["values"] == rows[0]["values"]
    with pytest.raises(ScalingUnavailable):
        read(branches=(), manual=(), contexts=frozenset({"shared"}), entity_ids=frozenset({"one"}),
             selected={"scaling.faith": "S"}, include_configurations=True)


def test_page_validation_checks_grade_band_digest_and_preserves_unrelated_rows(repo):
    _put_table(repo)
    _insert(repo, _row(0))
    original = _search(repo)["one"][0]
    changed = deepcopy(original)
    changed["scaling_thresholds"]["faith"]["minimum"] = 1
    ordinary = _search(repo, {"upgrade_level": 0})["one"][0]
    group = [changed, original, original | {"scaling_revision": _REVISION}, ordinary]
    before = deepcopy(group)
    verified = repo.configuration_sources({"one": group})["one"]
    assert [bool(refs) for refs in verified] == [False, True, False, True]
    assert group == before
    repo._connection.execute("UPDATE entry_enrichments SET section_json=section_json || ' '")
    assert [bool(refs) for refs in repo.configuration_sources({"one": group})["one"]] == [False] * 3 + [True]


def test_evidence_requires_bound_menu_and_both_parameter_pointers(repo):
    _put_table(repo)
    _insert(repo, _row(0), _row(1))
    row = _search(repo, {"scaling.faith": "S", "scaling.intelligence": "A", "upgrade_level": "max"})["one"][0]
    refs = [EvidenceSourceRef(kind="fact", source_id="fixture", revision=_REVISION, dataset="eldenring",
                              table=ref["table"], record_ids=(ref["record_id"],))
            for ref in repo.configuration_sources({"one": [row]})["one"][0]]
    pointer = scaling_pointer(row)
    assert pointer and pointer.dataset == "eldenring"
    assert pointer.table == "MenuValueTableParam" and pointer.record_ids == ("100", "101")
    assert scaling_fact(ordinary := {"upgrade_level": 1}, _VANILLA, refs) == {}
    assert not matches_selection(ordinary, {"upgrade_level": "max"})
    assert scaling_fact(row, _VANILLA, refs) is None
    assert scaling_fact(row, _VANILLA, [pointer]) is None
    assert scaling_fact(row, _THT, [*refs, pointer]) is None
    extra = scaling_fact(row, _VANILLA, [*refs, pointer])
    assert extra and extra["is_max_upgrade"] and extra["scaling_grades"] == row["scaling_grades"]
    fact = configuration_fact(row | {"entity_id": "one"}, entity_id="one", build_id="build",
                              game_version=_VANILLA, sources=[*refs, pointer])
    assert fact and matches_selection(fact, {"scaling.faith": "S", "upgrade_level": "max"})
    for mutation in (
        {"scaling_grades": {"faith": "U"}}, {"scaling_source_id": "unknown"},
        {"scaling_revision": "file"}, {"scaling_coefficients": {"faith": 1, "intelligence": 0.5}},
        {"scaling_thresholds": {"faith": {}}}, {"is_max_upgrade": 1},
    ):
        assert scaling_fact(row | mutation, _VANILLA, [*refs, pointer]) is None


def test_requested_owners_are_batched_with_ambiguity_rejection(repo):
    _put_table(repo)
    for i in range(70):
        _insert(repo, _row(0), entity=str(i))
    _insert(repo, _row(0, 0.8), entity="63")
    _insert(repo, _row(0), entity="unrequested")
    sql = []
    repo._connection.set_trace_callback(sql.append)
    owners = frozenset(str(i) for i in range(70))
    assert _search(repo, entity_ids=owners).keys() == owners - {"63"}
    queries = [query for query in sql if "computed_json" in query]
    assert len(queries) == 2 and not any("unrequested" in query for query in queries)

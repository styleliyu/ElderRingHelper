"""Exercise the optional accelerator against small, source-bound SQLite releases."""
from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

import pytest

from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.equipment import NumericPredicate
from elden_rag.domain.weapon_scaling import ScalingUnavailable, scaling_layout
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.repository import RepositoryVersionError
from elden_rag.storage.scaling_index import ScalingIndexError, build_scaling_index, open_scaling_index


_GAME = "1.17.1"
_LEVELS = [150, 120, 90, 60, 30, 1, 0]
_RECORD = tuple[str, str, list[dict[str, Any]]]


def _section(version: str, levels: list[int]) -> dict[str, Any]:
    layout = scaling_layout(version)
    rows = []
    for i, grade in enumerate(layout.grades):
        span = f"{levels[i]} – {levels[i - 1] - 1}" if i else f">= {levels[i]}"
        rows.append({"label": grade, "range_display": span if grade != "-" else "= 0",
                     "value_display": f"MenuValueTableParam#{100 + i}"})
    return {"kind": "mechanic", "availability": "available",
            "context": {"game_version": layout.source_version, "context": "shared"},
            "data": {"dataset_id": layout.dataset, "mode": "standard", "evidence_level": "game_param",
                     "thresholds": rows},
            "source_refs": [{"kind": "fact", "source_id": layout.menu_ref, "revision": layout.source_version,
                             "game_version": layout.source_version}]}


def _row(level: int, affinity: str | None = "standard", faith: Any = 1.65, **fields: Any) -> dict[str, Any]:
    return {"affinity": affinity, "upgrade_level": level, "weight": 4, "requirements": {"intelligence": 12},
            "status_buildup": {"frost": 0}, "scaling_coefficients": {
                "intelligence": 1.2, "arcane": 0.31, "dexterity": 0.95, "strength": 0.65, "faith": faith,
            }, "source_refs": [
                {"source_id": "sample", "table": table, "record_id": str(ident), "visibility": "local_only",
                 "revision": "sha256:" + "3" * 64, "game_version": _GAME, "extractor_version": "fixture",
                 "captured_at": "2026-01-01"} for table, ident in (
                    ("EquipParamWeapon", 500), ("ReinforceParamWeapon", 300 + level))
            ], **fields}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@contextmanager
def _source(
    root: Path, records: list[_RECORD], version: str = _GAME, levels: list[int] | None = None,
) -> Iterator[DetailReadOnlyRepository]:
    path = root / "knowledge.sqlite3"
    manifest_hash = hashlib.sha256(b"{}").hexdigest()
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE build_manifest(build_id,schema_version,manifest_sha256,manifest_json);
            CREATE TABLE entry_enrichments(build_id,entity_id,kind,visibility,section_json);
            CREATE TABLE detail_records(build_id,entity_id,game_version,context,detail_kind,
                                        affinity,upgrade_level,visibility,computed_json);
            CREATE INDEX owners ON detail_records(build_id,entity_id,context);
        """)
        db.execute("INSERT INTO build_manifest VALUES ('synthetic',2,?,'{}')", (manifest_hash,))
        db.execute("INSERT INTO entry_enrichments VALUES('synthetic',?,'mechanic','local_only',?)",
                   (scaling_layout(version).source_id, json.dumps(_section(version, levels or _LEVELS))))
        for eid, context, rows in records:
            data = {"equipment": {"schema_version": EQUIPMENT_PROJECTION_VERSION, "rows": rows}}
            db.execute("INSERT INTO detail_records VALUES('synthetic',?,?,?,'weapon',NULL,NULL,'local_only',?)",
                       (eid, version, context, json.dumps(data)))
    pointer = {"database_path": path.name, "database_sha256": _sha(path), "active_build_id": "synthetic",
               "schema_version": 2, "manifest_sha256": manifest_hash, "options": {"detail_game_version": version}}
    (root / "current-manifest.json").write_text(json.dumps(pointer), encoding="utf-8")
    with DetailReadOnlyRepository.open_current(root) as repo:
        yield repo


def _search(repo, selected=None, **more):
    options = {"entity_ids": frozenset({"item"}), "contexts": frozenset({"shared", "pve"}),
               "branches": (), "manual": (), "selected": selected or {"scaling.faith": "S"}}
    return repo.matching_equipment_configurations(**{**options, **more})


def test_index_file_reports_version_and_serves_verified_rows_without_decoding_raw_data(tmp_path):
    path = tmp_path / "scaling.sqlite3"
    with _source(tmp_path, [("item", "shared", [_row(i) for i in range(16)])]) as repo:
        direct = _search(repo)
        report = build_scaling_index(repo, path)
        assert report == {
            "format_version": 1, "rules_version": "verified-weapon-scaling-v1",
            "equipment_schema": EQUIPMENT_PROJECTION_VERSION, "dataset": "eldenring",
            "game_version": _GAME, "build_id": "synthetic", "sha256": _sha(path), "bytes": path.stat().st_size,
            "owners": 1, "configurations": 16, "verified_configurations": 16, "max_configurations": 1,
        }
        with closing(open_scaling_index(repo, path, report["sha256"])) as index:
            repo._scaling_index = index
            assert index._db.execute("PRAGMA query_only").fetchone()[0] == 1
            with pytest.raises(sqlite3.OperationalError):
                index._db.execute("DELETE FROM configs")
            queries = []
            repo._connection.set_trace_callback(queries.append)
            assert _search(repo) == direct
            assert _search(repo, {"scaling.faith": "A"})[0] == {}
            assert [row["upgrade_level"] for row in direct[0]["item"]] == list(range(8))
            last = _search(repo, {"upgrade_level": "max"})[0]
            assert last["item"][0]["upgrade_level"] == 15
            assert not any("computed_json" in query for query in queries)
            assert repo.configuration_sources(last)["item"][0]
            assert any("computed_json" in query for query in queries)
        assert _sha(path) == report["sha256"]


def _mount(repo, path):
    report = build_scaling_index(repo, path)
    repo._scaling_index = open_scaling_index(repo, path, report["sha256"])
    return closing(repo._scaling_index)


def test_accelerated_matching_preserves_order_all_attributes_context_and_same_row_predicates(tmp_path, monkeypatch):
    records = [
        ("item", "shared", [
            _row(0, "magic", weight=8), _row(0, "cold", weight=1),
            _row(1, "cold", weight=2), _row(1, "magic", weight=3),
            _row(0, "keen", faith=1.3), _row(1, "keen", faith=0),
        ]),
        ("item", "pve", [_row(0, None, weight=5), _row(1, None, weight=4)]),
        ("item", "pvp", [_row(0, None, weight=6), _row(1, None, weight=3)]),
    ]
    minimum = {"scaling.faith": ">=A", "scaling.intelligence": "A"}
    highest = {"upgrade_level": "max"}
    manual = (NumericPredicate("requirements.intelligence", "between", 10, 15),)
    branches = ((NumericPredicate("weight", "lt", 4),), (NumericPredicate("weight", "gt", 2),))
    cases = [
        {"selected": {"scaling.strength": "C", "scaling.dexterity": "B", "scaling.arcane": "D"}},
        {"selected": minimum}, {"selected": minimum | highest}, {"selected": highest},
        {"selected": highest | {"affinity": "cold"}}, {"selected": minimum | {"upgrade_level": 1}},
        {"selected": minimum | {"affinity": "magic"}, "branches": branches, "manual": manual},
        {"selected": minimum | highest, "manual": (NumericPredicate("weight", "lt", 6),)},
        {"selected": highest, "manual": (NumericPredicate("weight", "not_gt", 4),), "branches": branches},
        {"selected": highest, "include_configurations": False},
        {"selected": minimum, "contexts": frozenset({"pvp"})},
        {"selected": minimum | {"affinity": "keen", "upgrade_level": 1}},
    ]
    with _source(tmp_path, records) as repo:
        expected = [_search(repo, **case) for case in cases]
        assert not expected[-1][0]
        with _mount(repo, tmp_path / "scaling.sqlite3"):
            def forbidden(*args, **kwargs):
                raise AssertionError("an answerable selection unexpectedly decoded the source")

            monkeypatch.setattr("elden_rag.storage.weapon_scaling.iter_equipment_source_rows", forbidden)
            assert [_search(repo, **case) for case in cases] == expected


def test_late_match_reinforcement_and_first_eight_are_selected_after_filtering(tmp_path):
    records = [("item", "shared", [_row(i, weight=10 if i < 15 else 2) for i in range(26)])]
    with _source(tmp_path, records) as repo, _mount(repo, tmp_path / "scaling.sqlite3"):
        filtered = _search(repo, manual=(NumericPredicate("weight", "lt", 3),))[0]
        assert [row["upgrade_level"] for row in filtered["item"]] == list(range(15, 23))
        assert _search(repo, {"upgrade_level": "max"}, manual=(NumericPredicate("weight", "gt", 5),))[0] == {}


@pytest.mark.parametrize(("version", "levels", "grades"), [
    ("convergence-3.0.2.0/regulation-11711000", [210, 180, *_LEVELS], ["S", "S+", "S++"]),
    ("tht-1.17.1-2026.09.28/regulation-11711000",
     [240, 220, 200, 190, 170, 140, 126, 120, 110, 100, 90, 80, 70, 60, 50, 40, 30, 20, 1, 0], ["S", "S+", "U"]),
])
def test_extra_mod_grades_use_each_source_table_without_rounding(tmp_path, version, levels, grades):
    rows = [_row(i, faith=value / 100) for i, value in enumerate(reversed(levels[:3]))]
    rows.append(_row(3, faith=1.2599999999999998))
    for row in rows:
        for ref in row["source_refs"]:
            ref["game_version"] = version
    with _source(tmp_path, [("item", "shared", rows)], version, levels) as repo:
        expected = _search(repo, {"scaling.faith": ">=S"})
        with _mount(repo, tmp_path / "scaling.sqlite3"):
            actual = _search(repo, {"scaling.faith": ">=S"})
            assert actual == expected
            assert [r["scaling_grades"]["faith"] for r in actual[0]["item"]] == grades
            assert len(_search(repo)[0]["item"]) == 1
            if grades[-1] == "U":
                rounded = _search(repo, {"scaling.faith": "A-"})[0]["item"][0]
                assert rounded["scaling_coefficients"]["faith"] == 1.2599999999999998


@pytest.mark.parametrize("rows", [
    [_row(0, faith=None)], [_row(0, faith=float("nan"))], [_row(0, source_refs=[])],
    [_row(0), _row(0, faith=0.2)], [_row(0, weight=True)], [_row(0, unknown=True)],
])
def test_insufficient_evidence_never_becomes_a_negative_or_unrestricted_search(tmp_path, rows):
    with _source(tmp_path, [("item", "shared", rows), ("other", "shared", [_row(0), _row(1)])]) as repo:
        with pytest.raises(ScalingUnavailable):
            _search(repo)
        owners = frozenset({"item", "other"})
        expected = _search(repo, entity_ids=owners)
        with _mount(repo, tmp_path / "scaling.sqlite3"):
            with pytest.raises(ScalingUnavailable):
                _search(repo)
            with pytest.raises(ScalingUnavailable):
                _search(repo, {"scaling.faith": "S+"})
            assert _search(repo, entity_ids=owners) == expected


def test_incomplete_track_never_inherits_maximum_and_partial_attribute_remains_searchable(tmp_path):
    with _source(tmp_path, [("item", "shared", [_row(0, faith=None), _row(2, faith=None)])]) as repo:
        with _mount(repo, tmp_path / "scaling.sqlite3"):
            assert len(_search(repo, {"scaling.intelligence": "A"})[0]["item"]) == 2
            with pytest.raises(ScalingUnavailable):
                _search(repo, {"upgrade_level": "max"})


def test_bound_index_has_thread_safe_reads_and_closed_index_falls_back(tmp_path):
    records = [(str(i), "shared", [_row(0), _row(1)]) for i in range(401)]
    keys = frozenset(str(i) for i in range(401))
    with _source(tmp_path, records) as repo:
        direct = _search(repo, entity_ids=keys)
        with _mount(repo, tmp_path / "scaling.sqlite3") as index:
            assert _search(repo, entity_ids=keys) == direct
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(pool.map(lambda k: _search(repo, entity_ids=frozenset({k})), ("0", "399", "400") * 4))
                assert all(len(entries) == 1 and ids == keys for entries, ids in results)
        index.close()
        assert _search(repo, entity_ids=keys) == direct


@pytest.mark.parametrize("change", [
    "PRAGMA user_version=2",
    "UPDATE metadata SET binding=json_set(binding,'$.format_version',json('true'))",
    "UPDATE metadata SET binding=json_set(binding,'$.rules_version','unknown')",
    "UPDATE metadata SET binding=json_set(binding,'$.database_sha256','wrong')",
    "UPDATE metadata SET binding=json_set(binding,'$.build_id','wrong')",
    "UPDATE metadata SET binding=json_set(binding,'$.game_version','other')",
    "UPDATE metadata SET binding=json_set(binding,'$.overlay_base',json('{}'))",
    "UPDATE metadata SET binding=json_set(binding,'$.thresholds.revision','stale')",
    "UPDATE metadata SET summary=json_set(summary,'$.max_configurations',json('true'))",
    "INSERT INTO metadata SELECT * FROM metadata",
    "DELETE FROM metadata", "DELETE FROM measurements", "DELETE FROM configs",
    "DROP TABLE owners", "CREATE TABLE unexpected(id)",
])
def test_mismatched_layout_source_release_or_totals_refused_even_with_updated_file_pin(tmp_path, change):
    path = tmp_path / "scaling.sqlite3"
    with _source(tmp_path, [("item", "shared", [_row(0), _row(1)])]) as repo:
        build_scaling_index(repo, path)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(change)
        with pytest.raises(ScalingIndexError):
            open_scaling_index(repo, path, _sha(path))


def test_exclusive_output_file_pin_and_identity_guard(tmp_path):
    path = tmp_path / "scaling.sqlite3"
    with _source(tmp_path, [("item", "shared", [_row(0), _row(1)])]) as repo:
        report = build_scaling_index(repo, path)
        for target in (path, repo.database_path):
            original = target.read_bytes()
            with pytest.raises(ScalingIndexError):
                build_scaling_index(repo, target)
            assert target.read_bytes() == original
        for pin in ("", "a" * 64, report["sha256"].upper(), None):
            with pytest.raises(ScalingIndexError):
                open_scaling_index(repo, path, pin)
        with closing(open_scaling_index(repo, path, report["sha256"])) as index:
            repo._scaling_index = index
            queries = []
            repo._connection.set_trace_callback(queries.append)
            stale = tmp_path / "scaling.sqlite3-wal"
            stale.write_bytes(b"never read")
            with pytest.raises(ScalingIndexError):
                open_scaling_index(repo, path, report["sha256"])
            assert _search(repo)[0]
            assert any("computed_json" in query for query in queries)
            assert stale.read_bytes() == b"never read"


@pytest.mark.parametrize("failure", ["public", "guide", "unverified", "overlay", "no_source", "writer"])
def test_invalid_source_or_writer_error_does_not_publish_a_partial_file(tmp_path, failure, monkeypatch):
    path = tmp_path / "scaling.sqlite3"
    rows = [_row(0, source_refs=[])] if failure == "no_source" else [_row(0), _row(1)]
    with _source(tmp_path, [("item", "shared", rows)]) as repo:
        if failure == "public":
            repo.public_only = True
        elif failure == "guide":
            repo.is_mod_guide = True
        elif failure == "unverified":
            repo.verified_database_identity = None
        elif failure == "overlay":
            repo._current_manifest["overlay_base"] = {"build_id": "unknown"}
        elif failure == "writer":
            def fail(*args):
                raise OSError("simulated write failure")

            monkeypatch.setattr("elden_rag.storage.scaling_index.populate", fail)
        with pytest.raises(ScalingIndexError):
            build_scaling_index(repo, path)
        assert not path.exists()


def test_bundle_reopens_bound_index_from_another_thread_and_owns_its_lifetime(tmp_path, monkeypatch):
    from elden_rag.evaluation.build import scaling_bundle as bundle

    tree = tmp_path / "serving"
    root = tree / "eldenring/detail"
    root.mkdir(parents=True)
    output = tmp_path / "prepared"
    with _source(root, [("item", "shared", [_row(0), _row(1)])]) as repo:
        source = repo.manifest["database_sha256"]
        expected = {"baseline": {}, "eldenring": {"detail": ("synthetic", source)}}
        monkeypatch.setattr(bundle, "expectations", lambda version: expected)
        before = _search(repo)
        report = bundle.build_scaling_bundle(tree, output, "synthetic")
        path = output / "scaling-manifest.json"
        assert report["manifest_sha256"] == _sha(path)
        assert json.loads(path.read_bytes())["indexes"] == {source: _sha(output / f"{source}.sqlite3")}
        with pytest.raises(ScalingIndexError):
            repo.attach_scaling_bundle(path, "0" * 64)
        assert repo._scaling_index is None and _search(repo) == before
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(repo.attach_scaling_bundle, path, _sha(path)).result(timeout=5)
        index = repo._scaling_index
        assert index is not None and _search(repo) == before
        with pytest.raises(RepositoryVersionError):
            repo.attach_scaling_bundle(path, _sha(path))
        assert _sha(repo.database_path) == source
    assert index._db is None
    with pytest.raises(RepositoryVersionError):
        repo.attach_scaling_bundle(path, _sha(path))
    with pytest.raises(FileExistsError):
        bundle.build_scaling_bundle(tree, output, "synthetic")


def test_incomplete_scaling_release_does_not_publish_a_manifest(tmp_path, monkeypatch):
    from elden_rag.evaluation.build import scaling_bundle as bundle

    tree, output = tmp_path / "serving", tmp_path / "out"
    root = tree / "eldenring/detail"
    root.mkdir(parents=True)
    with _source(root, [("item", "shared", [_row(0)])]) as repo:
        expected = {"baseline": {}, "eldenring": {"detail": ("synthetic", repo.manifest["database_sha256"])},
                    "other": {"detail": ("other", "b" * 64)}}
        monkeypatch.setattr(bundle, "expectations", lambda version: expected)
        with pytest.raises((OSError, RepositoryVersionError, ValueError)):
            bundle.build_scaling_bundle(tree, output, "synthetic")
        assert (output / (repo.manifest["database_sha256"] + ".sqlite3")).is_file()
        assert not (output / "scaling-manifest.json").exists()

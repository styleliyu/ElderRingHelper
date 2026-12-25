"""Only an unmodified, uniquely mapped baseline row may supply replacement evidence."""

from __future__ import annotations

from copy import deepcopy
import json
import sqlite3
import threading

import pytest

from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.equipment_filtering import display_configuration
from elden_rag.storage.equipment_sources import iter_equipment_source_rows


_BASE = {
    "build_id": "p5-original", "format_version": 2,
    "release": {"game": "demo", "dataset": "original", "release": "1.0"},
    "database_sha256": "a" * 64, "baseline_manifest_sha256": "b" * 64,
}
_REF = {
    "table": "EquipParamWeapon", "source_id": "local", "record_id": "34", "revision": "sha256:" + "c" * 64,
    "captured_at": "2026-01-01", "extractor_version": "sample", "visibility": "local_only", "game_version": "1.0",
}


def _row(level=0, affinity="standard", **fields):
    return {
        "affinity": affinity, "upgrade_level": level, "weight": 3, "requirements": {"faith": 4},
        "entity_id": "original:34", "build_id": "p5-original", "game_version": "1.0",
        "scaling_coefficients": {"faith": 1.3}, "source_refs": [_REF], **fields,
    }


def _hit(level=0, affinity="standard", **fields):
    return dict(display_configuration("shared", _row(level, affinity, **fields), []), entity_id="mod:7")


def _payload(*rows):
    return json.dumps({"equipment": {"schema_version": "example", "rows": rows}})


@pytest.fixture
def overlay():
    repo = object.__new__(DetailReadOnlyRepository)
    db = repo._connection = sqlite3.connect(":memory:")
    repo._owner_tid = threading.get_ident()
    repo._current_manifest = {
        "active_build_id": "p5-current", "options": {"detail_game_version": "mod-2"},
        "overlay_base": deepcopy(_BASE),
    }
    repo.public_only = False
    repo._overlay_mode = True
    repo._overlay_base_info = deepcopy(_BASE)
    db.executescript("""
        ATTACH DATABASE ':memory:' AS base;
        CREATE TABLE build_manifest(build_id);
        INSERT INTO build_manifest VALUES ('p5-current');
        CREATE TABLE ov_binding(dataset_id, release_version, base_build_id, base_database_sha256, baseline_manifest_sha256);
        CREATE TABLE ov_members(entity_id, base_entity_id, storage_mode, mapping_status, diff_status);
        INSERT INTO ov_members VALUES ('mod:7','original:34','field_override','matched','modified');
        CREATE TABLE ov_detail_records_local(entity_id,context,detail_kind,game_version,affinity,upgrade_level,
                                              visibility,computed_json);
        CREATE TABLE ov_detail_records_excluded(entity_id,context,detail_kind);
        INSERT INTO ov_detail_records_excluded VALUES ('mod:7','shared','weapon');
        CREATE TABLE ov_detail_record_patches(entity_id,base_entity_id,context,detail_kind,detail_record_id,
            game_version,visibility,affinity,upgrade_level,computed_meta_json,row_overrides_json,row_removed_json,
            inherited_row_count,overridden_row_count,removed_row_count);
        CREATE TABLE base.detail_records(build_id,entity_id,detail_kind,context,game_version,visibility,affinity,
                                        upgrade_level,computed_json);
        CREATE TABLE base.entities(build_id,entity_id,entity_type);
        INSERT INTO base.entities VALUES ('p5-original','original:34','weapon'), ('p5-original','mod:7','weapon');
        CREATE TEMP TABLE entities(build_id,entity_id,entity_type);
        INSERT INTO temp.entities VALUES ('p5-current','mod:7','weapon');
    """)
    db.execute("INSERT INTO ov_binding VALUES ('mod','mod-2','p5-original',?,?)", ("a" * 64, "b" * 64))
    db.execute("""INSERT INTO ov_detail_record_patches VALUES
        ('mod:7','original:34','shared','weapon','patch','mod-2','local_only',NULL,NULL,'{}',?,?,2,1,1)""",
        (json.dumps([_row(1, source_refs=[dict(_REF, record_id="misleading")])]), '[["standard",2]]'))
    for eid, data in (
        ("original:34", _payload(_row(), _row(1), _row(2), _row(0, "heavy"))),
        ("mod:7", _payload(_row(entity_id="mod:7", source_refs=[dict(_REF, record_id="wrong-id")]))),
    ):
        db.execute("""INSERT INTO base.detail_records VALUES
            ('p5-original',?,'weapon','shared','1.0','local_only',NULL,NULL,?)""", (eid, data))
    try:
        yield repo
    finally:
        db.close()


def test_only_unmodified_original_rows_survive_even_when_overrides_have_identical_numbers(overlay):
    queries = []
    overlay._connection.set_trace_callback(queries.append)
    request = {"mod:7": [_hit(), _hit(1), _hit(2), _hit(0, "heavy"), _hit(weight=4)], "original:34": [_hit()]}
    result = overlay.configuration_sources(request)
    assert len(queries) == 2
    intact, overwritten, deleted, heavy, stale = result["mod:7"]
    assert overwritten == deleted == stale == () and result["original:34"] == ((),)
    source, = intact
    origin = source["_inheritance"]
    assert source["record_id"] == "34" and source["game_version"] == "1.0"
    assert origin.owner == "mod:7" and origin.version == "mod-2" and origin.build_id == "p5-current"
    assert origin.origin() == {
        "dataset": "original", "entity_id": "original:34", "build_id": "p5-original", "game_version": "1.0",
    }
    assert not origin.complete_series and heavy[0]["_inheritance"].complete_series


def test_entire_inherited_detail_requires_a_live_member_and_no_exclusion(overlay):
    overlay._connection.executescript("""
        DELETE FROM ov_detail_record_patches;
        UPDATE ov_members SET storage_mode='inherited_full',diff_status='unchanged';
    """)
    assert overlay.configuration_sources({"mod:7": [_hit()]}) == {"mod:7": ((),)}
    overlay._connection.execute("DELETE FROM ov_detail_records_excluded")
    refs, = overlay.configuration_sources({"mod:7": [_hit()]})["mod:7"]
    assert refs[0]["_inheritance"].complete_series


@pytest.mark.parametrize("sql", [
    "UPDATE ov_binding SET release_version='other'",
    "UPDATE ov_binding SET base_database_sha256='other'",
    "UPDATE ov_binding SET baseline_manifest_sha256='other'",
    "UPDATE ov_binding SET base_build_id='stale'",
    "UPDATE ov_binding SET dataset_id='original'",
    "UPDATE ov_members SET storage_mode='standalone_unverified'",
    "UPDATE ov_members SET mapping_status='ambiguous'",
    "UPDATE ov_members SET diff_status='partial'",
    "UPDATE ov_members SET base_entity_id='mod:7'",
    "INSERT INTO ov_members SELECT 'mod:8',base_entity_id,storage_mode,mapping_status,diff_status FROM ov_members",
    "UPDATE base.entities SET entity_type='shield'",
    "UPDATE temp.entities SET build_id='stale'",
    "UPDATE temp.entities SET entity_type='shield'",
    "UPDATE base.detail_records SET game_version='other'",
    "UPDATE base.detail_records SET build_id='stale'",
    "UPDATE base.detail_records SET visibility='public_only'",
    "UPDATE base.detail_records SET affinity='heavy'",
    "UPDATE base.detail_records SET upgrade_level=3",
    "INSERT INTO base.detail_records SELECT * FROM base.detail_records",
    "DELETE FROM ov_detail_records_excluded",
    "INSERT INTO ov_detail_records_local VALUES ('mod:7','shared','weapon','mod-2',NULL,NULL,'local_only','{}')",
    "UPDATE ov_detail_record_patches SET base_entity_id='mod:7'",
    "UPDATE ov_detail_record_patches SET game_version='1.0'",
    "UPDATE ov_detail_record_patches SET visibility='public_only'",
    "UPDATE ov_detail_record_patches SET context='pve'",
    "UPDATE ov_detail_record_patches SET affinity='heavy'",
    "UPDATE ov_detail_record_patches SET upgrade_level=2",
    "UPDATE ov_detail_record_patches SET row_removed_json='[]'",
    "UPDATE ov_detail_record_patches SET row_removed_json='['",
    "UPDATE ov_detail_record_patches SET row_overrides_json='null'",
    "UPDATE ov_detail_record_patches SET row_overrides_json='[{}]'",
    "UPDATE ov_detail_record_patches SET inherited_row_count=3",
    "UPDATE ov_detail_record_patches SET computed_meta_json='{\"equipment_schema_version\":\"stale\"}'",
    "DROP TABLE ov_detail_record_patches",
])
def test_unbound_ambiguous_suppressed_or_other_scope_is_not_a_baseline_source(overlay, sql):
    overlay._connection.execute(sql)
    assert overlay.configuration_sources({"mod:7": [_hit()]}) == {"mod:7": ((),)}


@pytest.mark.parametrize("change", [
    {"entity_id": "mod:7"}, {"build_id": "p5-current"}, {"context": "pve"}, {"game_version": "mod-2"},
    {"source_refs": []}, {"source_refs": [dict(_REF, game_version="mod-2")]},
    {"source_refs": [dict(_REF, visibility="public_only")]}, {"source_refs": [dict(_REF, _inheritance={})]},
])
def test_baseline_row_and_all_its_pointers_are_checked_in_their_original_scope(overlay, change):
    overlay._connection.execute("UPDATE base.detail_records SET computed_json=? WHERE entity_id='original:34'",
                                (_payload(_row(**change), _row(1), _row(2), _row(0, "heavy")),))
    assert overlay.configuration_sources({"mod:7": [_hit()]}) == {"mod:7": ((),)}


def test_mounted_digest_and_series_filter(overlay):
    rows = list(iter_equipment_source_rows(overlay, ["mod:7"], ["shared"], required_schema="example",
                                           row_filter=lambda row: row["affinity"] == "heavy"))
    assert [bool(refs) for _, _, refs in rows] == [False, True]
    assert rows[1][1]["scaling_coefficients"] == {"faith": 1.3}
    assert not list(iter_equipment_source_rows(overlay, ["mod:7"], ["shared"], required_schema="other"))
    overlay._overlay_base_info["database_sha256"] = "d" * 64
    assert overlay.configuration_sources({"mod:7": [_hit()]}) == {"mod:7": ((),)}


def test_replacement_conflicting_with_patch_is_ambiguous_but_legacy_local_rows_still_work(overlay):
    native = dict(_REF, record_id="mod-7", game_version="mod-2")
    row = _row(entity_id="mod:7", build_id="p5-current", game_version="mod-2", source_refs=[native])
    overlay._connection.execute(
        "INSERT INTO ov_detail_records_local VALUES ('mod:7','shared','weapon','mod-2',NULL,NULL,'local_only',?)",
        (_payload(row),),
    )
    assert overlay.configuration_sources({"mod:7": [_hit()]}) == {"mod:7": ((),)}
    overlay._connection.execute("DROP TABLE ov_detail_record_patches")
    assert overlay.configuration_sources({"mod:7": [_hit()]}) == {"mod:7": ((native,),)}


@pytest.mark.parametrize("count", [1, 2, 3, 21, 63, 64, 65, 128, 129, 400, 401])
def test_source_owners_survive_padding_and_batch_boundaries(overlay, count):
    ids = [f"absent:{n}" for n in range(count - 1)] + ["mod:7"]
    queries = []
    overlay._connection.set_trace_callback(queries.append)
    rows = list(iter_equipment_source_rows(overlay, [*ids, "mod:7"], ["shared"]))
    assert [key for key, _, _ in rows] == [
        ("mod:7", "shared", "standard", 0), ("mod:7", "shared", "heavy", 0),
    ]
    assert all(refs[0]["_inheritance"].owner == "mod:7" for _, _, refs in rows)
    # One native lookup per 400 owners, with bounded groups for the union view.
    assert len(queries) <= 2 * ((count + 399) // 400) + (count - 1) // 64


def test_live_build_id_type_and_owner_form_one_tuple(overlay):
    overlay._connection.executescript("""
        UPDATE temp.entities SET entity_type='shield';
        INSERT INTO temp.entities VALUES ('stale','mod:7','weapon'), ('p5-current','mod:8','weapon');
    """)
    assert not list(iter_equipment_source_rows(overlay, ["mod:7", "mod:8"], ["shared"]))
    overlay._connection.executemany("INSERT INTO temp.entities VALUES ('p5-current','mod:7','weapon')", [(), ()])
    assert not list(iter_equipment_source_rows(overlay, ["mod:7\x00other", "mod:7'"], ["shared"]))
    assert len(list(iter_equipment_source_rows(overlay, ["mod:7", "mod:8"], ["shared"]))) == 2


def test_inheritance_work_is_bounded_by_requested_owners_not_baseline_size(overlay):
    db = overlay._connection
    db.executescript("""
        CREATE UNIQUE INDEX member_id ON ov_members(entity_id);
        CREATE INDEX member_mode ON ov_members(storage_mode,base_entity_id);
        CREATE INDEX member_base ON ov_members(base_entity_id);
        CREATE INDEX base.detail_owner ON detail_records(build_id,entity_id,game_version,context);
        CREATE UNIQUE INDEX base.entity_owner ON entities(build_id,entity_id);
        DROP TABLE temp.entities;
        CREATE TEMP VIEW entities AS
            SELECT 'p5-current' AS build_id, m.entity_id, e.entity_type
            FROM main.ov_members m JOIN base.entities e ON e.entity_id=m.base_entity_id AND e.build_id='p5-original'
            WHERE m.storage_mode='inherited_full'
            UNION ALL
            SELECT 'p5-current', m.entity_id, e.entity_type
            FROM main.ov_members m JOIN base.entities e ON e.entity_id=m.base_entity_id AND e.build_id='p5-original'
            WHERE m.storage_mode='field_override';
    """)
    unrelated = [(f"noise:{i}",) for i in range(4096)]
    db.executemany("INSERT INTO base.entities VALUES ('p5-original',?,'weapon')", unrelated)
    db.executemany("INSERT INTO ov_members VALUES (?1,?1,'inherited_full','matched','unchanged')", unrelated)
    db.executemany("INSERT INTO base.detail_records VALUES "
                   "('p5-original',?,'weapon','shared','1.0','local_only',NULL,NULL,'{}')", unrelated)
    ticks = 0

    def measure() -> int:
        nonlocal ticks
        ticks += 1
        return 0

    db.set_progress_handler(measure, 100)
    try:
        request = ["mod:7", *(f"missing:{i}" for i in range(20))]
        rows = list(iter_equipment_source_rows(overlay, request, ["shared"]))
    finally:
        db.set_progress_handler(None, 0)
    assert len(rows) == 2
    # An accidental build-wide scan visits at least 4096 unrelated records.
    assert ticks < 40

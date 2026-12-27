"""Existing local landmark references are distinct from item and travel destinations."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import FrozenInstanceError, asdict
import json
import os
from pathlib import Path
import sqlite3

import pytest

from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.world_landmarks import WorldReference, world_landmarks


PLACE = "er:place:10000"
ITEM = "er:goods:8109"
BUILD = "test-local"
SOURCE = dict(source_id="local_original_game_geography", game_version="1.17.1", kind="fact",
              license="local-only", usage_restrictions="local")
MARKER = dict(SOURCE, source_id="vanilla_verified_marker", game_version=None)
POINT = dict(role="reference", map_id="m60_42_37_00", map_layer="lands_between",
             x=13.61, y=110.65, z=110.21, label="Local label", note="Local landmark only")
CROP = dict(alt="Private label", caption="Private crop", data_uri="data:image/webp;base64,AAAA")


@pytest.fixture
def local():
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE entry_enrichments(entity_id, build_id, kind, section_json, visibility)")
        repo = object.__new__(DetailReadOnlyRepository)
        repo._closed = repo.public_only = repo._overlay_mode = repo.is_mod_guide = False
        repo._connection = db
        repo.verified_database_identity = (1, 2, 3, 4)
        repo._current_manifest = {
            "schema_version": 2, "active_build_id": BUILD, "database_sha256": "1" * 64,
            "rag_baseline": {"build_id": "search", "database_sha256": "2" * 64},
            "options": {"detail_game_version": "1.17.1", "entry_content": {
                "version": "entry-content-build-v1", "enrichments": "3" * 64,
            }},
        }

        def put(member=PLACE, *, visibility="local_only", build=BUILD, point=None, **changes):
            data = {"positions": [POINT if point is None else point], "map_images": [CROP]}
            section = {"kind": "geography", "availability": "partial", "context": {},
                       "source_refs": [SOURCE], "data": data, **changes}
            db.execute("INSERT INTO entry_enrichments VALUES (?,?,'geography',?,?)",
                       (member, build, json.dumps(section), visibility))

        yield repo, db, put


@pytest.mark.synthetic_contract
def test_keeps_signed_subpixels_layers_members_and_distinct_references_without_private_fields(local):
    repo, _, put = local
    underground = dict(POINT, map_layer="underground")
    shadow = dict(POINT, map_layer="realm_of_shadow", map_id="m61_42_37_00")
    put(data={"positions": [POINT, dict(POINT, y=999), underground, shadow], "map_images": [CROP] * 4})
    put(ITEM, source_refs=[MARKER])
    put("er:place:1", point=dict(POINT, map_id="m60_28_64_00", x=-128, z=128))
    actual = world_landmarks(repo)
    assert len(actual) == len(set(actual)) == 5
    assert WorldReference("er:place:1", "M00", 0, 0) in actual
    assert {p.layer for p in actual if p.member_id == PLACE} == {"M00", "M01", "M10"}
    assert {p.member_id for p in actual if p.layer == "M00"} == {"er:place:1", PLACE, ITEM}
    for point in actual:
        assert set(asdict(point)) == {"member_id", "layer", "x", "y"}
        if point.member_id != "er:place:1":
            assert (point.x, point.y) == pytest.approx((3725.61, 6929.79))
    with pytest.raises(FrozenInstanceError):
        actual[0].x = 0


@pytest.mark.synthetic_contract
def test_ignores_native_positions_variants_unknown_layers_and_off_map_coordinates(local):
    repo, _, put = local
    invalid = [
        {"role": "pickup"}, {"role": "entrance"}, {"role": "grace"}, {"map_layer": None},
        {"map_layer": "unknown"}, {"map_layer": "realm_of_shadow"}, {"map_id": "m61_42_37_00"},
        {"map_id": "m12_01_00_00"}, {"map_id": "m60_42_37_01"}, {"map_id": "m60_42_37"},
        {"x": False}, {"z": "1.2"}, {"y": None}, {"label": ""}, {"withdrawn": True},
        {"x": -3712.1}, {"x": 6784}, {"z": 7040.1}, {"z": -3456},
    ]
    for i, change in enumerate(invalid):
        put(f"er:place:{i}", point=dict(POINT, **change))
    put(ITEM, data={"positions": [dict(POINT, role="pickup"), POINT], "map_images": [CROP]})
    assert [p.member_id for p in world_landmarks(repo)] == [ITEM]


@pytest.mark.synthetic_contract
def test_checks_build_visibility_source_and_image_binding_per_record(local):
    repo, db, put = local
    put(build="other")
    put(visibility="public")
    put("er:creature:1")
    put("er:place:token=not-an-id")
    for change in (
        {"kind": "story"}, {"availability": "no_data"}, {"context": {"dataset_id": "convergence"}},
        {"context": {"game_version": "1.16"}}, {"withdrawn": True}, {"revoked": True},
        {"source_refs": []}, {"source_refs": [None]}, {"source_refs": [MARKER]},
        {"source_refs": [SOURCE, dict(SOURCE, dataset="other")]},
        {"source_refs": [dict(SOURCE, source_id="guide")]}, {"source_refs": [dict(SOURCE, license="")]},
        {"source_refs": [dict(SOURCE, license="pending")]},
        {"source_refs": [dict(SOURCE, usage_restrictions="do not use")]},
        {"source_refs": [dict(SOURCE, game_version=None)]}, {"source_refs": [dict(SOURCE, uses=["public"])]},
        {"source_refs": [dict(SOURCE, reviewed=False)]}, {"source_refs": [dict(SOURCE, kind="opinion")]},
        {"data": {"positions": [POINT]}}, {"data": {"positions": [POINT, POINT], "map_images": [CROP]}},
        {"data": {"positions": [POINT], "map_images": json.dumps([CROP])}},
    ):
        put(**change)
    for crop in (None, 1, "not-a-crop", {}, dict(CROP, caption=""), dict(CROP, reviewed=False),
                 dict(CROP, data_uri=""), dict(CROP, data_uri="https://example.invalid/external.webp")):
        put(data={"positions": [POINT], "map_images": [crop]})
    db.execute("INSERT INTO entry_enrichments VALUES (?,?,'geography','not-json','local_only')", (PLACE, BUILD))
    put(ITEM, source_refs=[SOURCE, MARKER])
    assert [p.member_id for p in world_landmarks(repo)] == [ITEM]


@pytest.mark.synthetic_contract
def test_cache_is_bound_to_the_verified_local_repository_and_evidence_snapshot(local, monkeypatch):
    repo, db, put = local
    put()
    reads = []
    db.set_trace_callback(reads.append)
    first = world_landmarks(repo)
    assert len(first) == 1
    reads.clear()
    assert world_landmarks(repo) is first and not reads
    for key, value in (("_closed", True), ("public_only", True), ("is_mod_guide", True),
                       ("_overlay_mode", True), ("verified_database_identity", None), ("dataset_id", "other")):
        with monkeypatch.context() as patch:
            patch.setattr(repo, key, value, raising=False)
            assert world_landmarks(repo) == ()
    for obj, key, value in (
        (repo._current_manifest, "overlay_base", {}), (repo._current_manifest, "dataset_id", "other"),
        (repo._current_manifest["options"], "detail_game_version", "1.16"),
        (repo._current_manifest["options"]["entry_content"], "withdrawn", True),
        (repo._current_manifest["options"]["entry_content"], "maps", "missing"),
        (repo._current_manifest["rag_baseline"], "revoked", True),
        (repo._current_manifest["rag_baseline"], "database_sha256", ""),
    ):
        with monkeypatch.context() as patch:
            patch.setitem(obj, key, value)
            assert world_landmarks(repo) == ()
    assert not reads
    put(ITEM)
    repo.verified_database_identity = (1, 2, 3, 5)
    assert len(world_landmarks(repo)) == 2
    db.execute("DELETE FROM entry_enrichments")
    repo._current_manifest["options"]["entry_content"]["enrichments"] = "a" * 64
    assert world_landmarks(repo) == ()
    db.execute("DROP TABLE entry_enrichments")
    repo.verified_database_identity = (1, 2, 3, 6)
    assert world_landmarks(repo) == ()
    assert world_landmarks(None) == ()


@pytest.mark.synthetic_contract
def test_rechecks_physical_file_during_read_and_before_each_cache_hit(local, tmp_path):
    repo, db, put = local
    put()
    repo.database_path = tmp_path / "snapshot"
    repo.database_path.write_bytes(b"first")
    repo.verified_database_identity = file_identity(repo.database_path)
    db.set_trace_callback(lambda sql: repo.database_path.write_bytes(b"changed during read"))
    assert world_landmarks(repo) == ()
    db.set_trace_callback(None)
    repo.verified_database_identity = file_identity(repo.database_path)
    assert len(world_landmarks(repo)) == 1
    repo.database_path.write_bytes(b"changed after read")
    assert world_landmarks(repo) == ()
    repo.database_path.unlink()
    assert world_landmarks(repo) == ()


@pytest.mark.private_current
def test_pinned_vanilla_all_layer_coordinates_match_independent_crop_projection():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the local vanilla rag/detail parent")
    with closing(DetailReadOnlyRepository.open_current(Path(root) / "detail")) as repo:
        actual = world_landmarks(repo)
        assert Counter(p.layer for p in actual) == {"M00": 777, "M01": 76, "M10": 108}
        expected = set()
        for member, raw in repo._ro_conn().execute("""
            SELECT entity_id, json_extract(section_json, '$.data.positions') FROM entry_enrichments
            WHERE build_id=? AND visibility='local_only' AND kind='geography'
        """, (repo.build_id,)):
            for point in json.loads(raw):
                if point["role"] != "reference":
                    continue
                area, gx, gz, _ = map(int, point["map_id"][1:].split("_"))
                layer = "M01" if point["map_layer"] == "underground" else "M10" if area == 61 else "M00"
                px = gx * 256 + 128 + point["x"] - 7168
                py = 16640 - (gz * 256 + 128 + point["z"])
                expected.add((member, layer, round(px, 7), round(py, 7)))
        assert {(p.member_id, p.layer, round(p.x, 7), round(p.y, 7)) for p in actual} == expected
        assert len({p.member_id for p in actual if p.member_id.startswith("er:place:")}) == 506
        assert world_landmarks(repo) is actual
    assert world_landmarks(repo) == ()

"""Exact-member local grace map references with independently pinned layer and coordinates."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
from itertools import permutations
import json
import os
from pathlib import Path
import sqlite3

import pytest

from elden_rag.storage import map_graces, world_graces as pins
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.world_landmarks import WorldReference


def _xml(name, rows, defaults=None):
    fields = "".join(f'<field name="{k}" defaultValue="{v}"/>' for k, v in (defaults or {}).items())
    body = "".join("<row " + " ".join(f'{k}="{v}"' for k, v in row.items()) + "/>" for row in rows)
    return (f'<param><game>ER</game><filename>{name}.param</filename><fields>{fields}</fields>'
            f'<rows>{body}</rows></param>').encode()


@pytest.fixture
def local(monkeypatch, tmp_path):
    def pin(key, name, raw):
        path = tmp_path / name
        path.write_bytes(raw)
        monkeypatch.setattr(pins, key, path)
        return sha256(raw).hexdigest()

    policy = {"kind": "fact", "revision": "local-original", "license": "local"}
    pin("_SOURCE", "sources.json", json.dumps({"sources": {"local_regulation": policy}}).encode())
    monkeypatch.setattr(pins, "_REGULATION", pins._digest(policy))
    monkeypatch.setattr(pins, "_registered", lambda db, build: {"approved"})
    monkeypatch.setattr(pins, "snapshot_identity", lambda repo: ("snapshot",))
    languages = [{"lang": "en"}, {"lang": "zh"}]
    monkeypatch.setattr(map_graces, "_LANGUAGES", frozenset(map(pins._digest, languages)))
    table = pin("_CONVERSION", "base.param", b"verified")
    monkeypatch.setattr(pins, "_CONVERSION_SHA", table)
    anchor = dict(id=1, srcAreaNo=12, srcGridXNo=1, srcGridZNo=0, srcPosX=7, srcPosY=1, srcPosZ=2,
                  dstAreaNo=60, dstGridXNo=42, dstGridZNo=37, dstPosX=12, dstPosY=2, dstPosZ=6)

    def conversions(rows):
        raw = _xml("WorldMapLegacyConvParam", rows, dict(isBasePoint=1))
        monkeypatch.setattr(pins, "_CONVERSION_XML_SHA", pin("_CONVERSION_XML", "conv.xml", raw))

    conversions([anchor])
    coords, warps = [], []
    monkeypatch.setattr(pins, "_table", lambda name: coords)
    with closing(sqlite3.connect(":memory:")) as db:
        repo = object.__new__(DetailReadOnlyRepository)
        repo._closed = repo.public_only = repo._overlay_mode = repo.is_mod_guide = False
        repo._connection = db
        repo.verified_database_identity = (1, 2, 3, 4)
        repo._current_manifest = {
            "active_build_id": "edition", "database_sha256": "1" * 64,
            "rag_baseline": {"build_id": "index", "database_sha256": "2" * 64},
            "options": {"detail_game_version": "1.17.1", "entry_content": {
                "version": "entry-content-build-v1", "enrichments": "3" * 64,
            }},
        }
        db.executescript("""
            CREATE TABLE entities(build_id,entity_id,entity_type,name_zh,name_en,source_refs_json,is_dlc);
            CREATE TABLE structured_entities(build_id,entity_key,entity_kind,authoritative_id,name_en,
                payload_json,source_refs_json,content_hash,visibility);
        """)
        for i, (area, gx, gz, mask) in enumerate(((60, 42, 37, "100"), (12, 1, 0, "010"), (61, 42, 37, "001")), 1):
            db.execute("INSERT INTO entities VALUES ('edition',?,'location','同名','Same',?,?)",
                       (f"er:place:{i}", json.dumps(languages), int(area == 61)))
            payload = dict(text_id=i, event_flag_id=100 + i, bonfire_entity_id=10 + i, is_warp_destination=True,
                           disabled=False, area_no=area, grid_x=gx, grid_z=gz, position=dict(x=1.5, y=2, z=3.75))
            source = dict(record_id=str(i), source_id="local_regulation", game_version="1.17.1",
                          revision=map_graces._WARP, visibility="local_only", table="BonfireWarpParam")
            original = dict(entity_key=f"er:grace:{i}", entity_kind="grace", authoritative_id=str(i),
                            name_en="Raw", payload=payload)
            db.execute("INSERT INTO structured_entities VALUES ('edition',?,'grace',?,'Raw',?,?,?,'local_only')",
                       (original["entity_key"], str(i), json.dumps(payload), json.dumps([source]),
                        pins._digest(original)))
            warps.append(dict(id=i, eventflagId=100 + i, bonfireEntityId=10 + i, textId1=i, areaNo=area,
                              gridXNo=gx, gridZNo=gz, posX=1.5, posY=2, posZ=3.75,
                              dispMask00=mask[0], dispMask01=mask[1], dispMask02=mask[2]))
            coords.append(dict(key=str(100 + i), kind="grace", map_id=f"m{area:02}_{gx:02}_{gz:02}_00",
                               name="Same", x=1.5, y=2, z=3.75))

        def save():
            raw = _xml("BonfireWarpParam", warps, dict(iconId=1))
            monkeypatch.setattr(pins, "_WARP", "sha256:" + pin("_WARP_XML", "warp.xml", raw))

        save()
        yield repo, db, warps, coords, save, anchor, conversions


@pytest.mark.synthetic_contract
def test_local_reference_identity_uses_member_and_layer_without_item_coordinates(local):
    repo, _, _, coords, *_ = local
    coords.append(dict(coords[0], kind="item", x=600))
    actual = pins.world_graces(repo)
    assert actual == (
        WorldReference("er:place:1", "M00", 3713.5, 7036.25),
        WorldReference("er:place:2", "M01", 3718.5, 7032.25),
        WorldReference("er:place:3", "M10", 3713.5, 7036.25),
    )
    assert set(asdict(actual[0])) == {"member_id", "layer", "x", "y"}
    assert pins.world_graces(repo) is actual


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", [
    {"iconId": 48}, {"dispMask00": 0}, {"dispMask01": 1}, {"dispMask00": 0, "dispMask02": 1},
    {"textId1": 3}, {"eventflagId": 102}, {"bonfireEntityId": 22}, {"posX": 1.6}, {"gridZNo": 11},
])
def test_inconsistent_source_and_special_warp_are_omitted(local, change):
    repo, _, warps, _, save, *_ = local
    warps[0].update(change)
    save()
    assert {p.layer for p in pins.world_graces(repo)} == {"M01", "M10"}


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", [
    {"x": 2}, {"y": 0}, {"z": "nan"}, {"map_id": "m60_42_37_01"}, {"name": "Another"}, {"kind": "item"}, None,
])
def test_only_one_independent_grace_coordinate_can_verify_a_warp(local, change):
    repo, _, _, coords, *_ = local
    if change:
        coords[0].update(change)
    else:
        coords.append(coords[0])
    assert {p.layer for p in pins.world_graces(repo)} == {"M01", "M10"}


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", [
    {"dstPosX": 60}, {"dstPosY": 10}, {"dstPosZ": 8}, {"dstAreaNo": 61},
])
def test_conversion_disagreement_suppresses_only_that_grid(local, change):
    repo, _, _, _, _, anchor, save = local
    save([anchor, dict(anchor, id=2, **change)])
    assert {p.layer for p in pins.world_graces(repo)} == {"M00", "M10"}


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("axis", ["X", "Y", "Z"])
def test_grace_projection_checks_the_span_of_all_anchors_in_any_order(axis):
    anchor = dict(dstAreaNo=60, dstGridXNo=42, dstGridZNo=37, srcPosX=0, srcPosY=0, srcPosZ=0,
                  dstPosX=0, dstPosY=0, dstPosZ=0)
    for delta, accepted in ((0.04, True), (0.08, False)):
        points = [anchor | {"dstPos" + axis: offset} for offset in (0, -delta, delta)]
        for order in permutations(points):
            result = pins._project("er:place:1", (32, 7, 0), (0, 0, 0), list(order), ("1", "0", "0"), 0)
            assert (result is not None) == accepted


@pytest.mark.synthetic_contract
@pytest.mark.parametrize(("axis", "grid", "edge", "sign"), [
    ("X", 28, -128, 1), ("X", 68, 128, -1),
    ("Z", 64, 128, -1), ("Z", 24, -128, 1),
])
def test_grace_projection_rejects_any_anchor_outside_the_canvas(axis, grid, edge, sign):
    anchor = dict(dstAreaNo=60, dstGridXNo=42, dstGridZNo=37, srcPosX=0, srcPosY=0, srcPosZ=0,
                  dstPosX=0, dstPosY=0, dstPosZ=0)
    anchor["dstGrid" + axis + "No"] = grid
    points = [anchor | {"dstPos" + axis: edge + sign * offset} for offset in (0.02, -0.02)]
    for order in permutations(points):
        assert pins._project("er:place:1", (32, 7, 0), (0, 0, 0), list(order), ("1", "0", "0"), 0) is None


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", [
    "UPDATE structured_entities SET visibility='public' WHERE authoritative_id='1'",
    "UPDATE structured_entities SET content_hash='mismatch' WHERE authoritative_id='1'",
    "UPDATE entities SET is_dlc=1 WHERE entity_id='er:place:1'",
    "UPDATE entities SET source_refs_json='[]' WHERE entity_id='er:place:1'",
    "INSERT INTO structured_entities SELECT * FROM structured_entities WHERE authoritative_id='1'",
])
def test_source_identity_scope_and_uniqueness_are_required(local, change):
    repo, db, *_ = local
    db.execute(change)
    assert {p.layer for p in pins.world_graces(repo)} == {"M01", "M10"}


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("key", ["position", "text_id", "event_flag_id", "grid_x"])
def test_missing_warp_fields_do_not_hide_independent_members(local, key):
    repo, db, *_ = local
    payload = json.loads(db.execute("SELECT payload_json FROM structured_entities WHERE authoritative_id='1'")
                         .fetchone()[0])
    del payload[key]
    original = dict(entity_key="er:grace:1", entity_kind="grace", authoritative_id="1",
                    name_en="Raw", payload=payload)
    db.execute("UPDATE structured_entities SET payload_json=?,content_hash=? WHERE authoritative_id='1'",
               (json.dumps(payload), pins._digest(original)))
    assert {p.layer for p in pins.world_graces(repo)} == {"M01", "M10"}


@pytest.mark.synthetic_contract
def test_never_caches_a_partial_snapshot_during_source_change(local, monkeypatch):
    repo, _, _, coords, *_ = local

    def changing_table(name):
        pins._CONVERSION_XML.unlink()
        return coords

    monkeypatch.setattr(pins, "_table", changing_table)
    assert pins.world_graces(repo) == ()
    monkeypatch.setattr(pins, "_table", lambda name: coords)
    assert {p.layer for p in pins.world_graces(repo)} == {"M00", "M10"}


@pytest.mark.synthetic_contract
def test_warm_hits_drop_changed_conversion_or_unavailable_sources(local, monkeypatch):
    repo, *_ = local
    snapshot = pins.world_grace_snapshot(repo)
    assert snapshot and len(pins.world_graces(repo)) == 3
    for flag in ("public_only", "is_mod_guide", "_overlay_mode", "_closed"):
        with monkeypatch.context() as patch:
            patch.setattr(repo, flag, True)
            assert pins.world_grace_snapshot(repo) is None and pins.world_graces(repo) == ()
    with monkeypatch.context() as patch:
        patch.setattr(pins, "snapshot_identity", lambda _: None)
        assert pins.world_graces(repo) == ()
    pins._CONVERSION_XML.write_bytes(b"changed")
    assert pins.world_grace_snapshot(repo) != snapshot
    assert {p.layer for p in pins.world_graces(repo)} == {"M00", "M10"}
    pins._CONVERSION_XML.unlink()
    assert {p.layer for p in pins.world_graces(repo)} == {"M00", "M10"}
    pins._SOURCE.write_text('{"sources":{"local_regulation":{"withdrawn":true}}}', encoding="utf8")
    assert pins.world_graces(repo) == ()
    pins._WARP_XML.unlink()
    assert pins.world_grace_snapshot(repo) is None and pins.world_graces(repo) == ()


@pytest.mark.private_current
def test_real_graces_retain_only_exact_visible_route_members():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires pinned local vanilla root")
    from elden_rag.application.catalog import CatalogService
    from elden_rag.application.map_routes import _project

    with (closing(DetailReadOnlyRepository.open_current(Path(root) / "detail")) as repo,
          closing(CatalogService(repo)) as catalog):
        routes = _project(catalog, repo)
        members = {g.entity_id for row in routes for g in row.grace_refs if g.identity == "entity"}
        assert len(members) == 386
        active = {p.member_id: p for p in pins.world_graces(repo) if p.member_id in members}
        assert active["er:place:610009"] == WorldReference("er:place:610009", "M00", 3725.61, 6929.79)
        assert "er:place:111000" not in active
        counts = Counter(p.layer for p in active.values())
        if pins._CONVERSION_XML.is_file() and pins._CONVERSION.is_file():
            assert counts == {"M00": 232, "M01": 23, "M10": 94}
            assert active["er:place:120104"].x == pytest.approx(2709.615)
            assert active["er:place:692000"].y == pytest.approx(4172.18)
            selected = [r for r in routes if any(ref.entity_id in active for ref in r.grace_refs)]
            assert (len(selected), len({r.entity_id for r in selected})) == (3485, 994)
        else:
            assert counts == {"M00": 160, "M10": 55}
    assert pins.world_graces(repo) == ()

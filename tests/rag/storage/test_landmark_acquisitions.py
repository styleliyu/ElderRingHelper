"""Only an original positive slot at the measured object may explain a filtered reference."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from elden_rag.storage import landmark_acquisitions as evidence
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.world_landmarks import WorldReference


ARTICLE = "er:goods:10"
MEMBER = "er:goods:11"
KEY = "er-ap:101:80:er:goods:11"
POINT = WorldReference(ARTICLE, "M00", 3713.5, 7036.25)


@pytest.fixture
def local(monkeypatch, tmp_path):
    def pin(name, filename, raw=b"pinned"):
        path = tmp_path / filename
        path.write_bytes(raw)
        monkeypatch.setattr(evidence, name, path)
        return sha256(raw).hexdigest()

    policy = {"kind": "fact", "license": "local"}
    pin("_SOURCE", "sources.json", json.dumps({"sources": {"local_regulation": policy}}).encode())
    monkeypatch.setattr(evidence, "_REGULATION", evidence._digest(policy))
    monkeypatch.setattr(evidence, "snapshot_identity", lambda repo: ("snapshot",))
    refs = POINT, WorldReference(MEMBER, "M00", 3713.5, 7036.25)
    monkeypatch.setattr(evidence, "world_landmarks", lambda repo: refs)
    pin("_LOTS", "lots.xml")
    pin("_CONVERSION", "base.param")
    pin("_CONVERSION_XML", "conversion.xml")
    monkeypatch.setattr(evidence, "_anchors", lambda: {})
    row = {f"lotItemId{i:02}": "0" for i in range(1, 9)}
    row.update(lotItemCategory01="1", lotItemId01="11", lotItemBasePoint01="1000", lotItemNum01="1",
               getItemFlagId="90")
    monkeypatch.setattr(evidence, "_rows", lambda *args: {"80": row})
    table = [dict(table="map", slot="1", lot="80", flag="90", category="1", item_id="11", num="1",
                  name="An unreliable label")]
    monkeypatch.setattr(evidence, "_table", lambda _: table)
    pos = dict(map_id="m60_42_37_00", x=1.5, y=22, z=3.75, note="original", label="label")
    positions = [dict(pos, role="reference", map_layer="lands_between"), dict(pos, role="pickup")]
    treasure = dict(map_id=pos["map_id"], part="a", in_chest=0, start_disabled=0, lot=80,
                    position={k: pos[k] for k in "xyz"})

    def treasures(*records):
        raw = b"\n".join(json.dumps(t).encode() for t in records)
        digest = pin("_TREASURES", "treasures.jsonl", raw)
        manifest = dict(status="collected", scope="local-full", source_kind="local_original_game",
                        files=[dict(path="treasures.jsonl", sha256=digest)])
        bound = pin("_MANIFEST", "manifest.json", json.dumps(manifest).encode())
        monkeypatch.setattr(evidence, "_MANIFEST_SHA", bound)

    treasures(treasure)
    sources, registered = {}, set()
    for tag, key in (
        ("_LOT_SOURCE", "local_regulation"), ("_AP_SOURCE", "er_archipelago_locations"),
        ("_LOCAL_SOURCE", "p10_local_original_game"), ("_GATED_SOURCE", "p10_archipelago_vanilla_tables"),
    ):
        ref = dict(source_id=key, kind="fact", game_version="1.17.1", license="local", usage_restrictions="local")
        sources[tag] = ref
        registered.add(evidence._digest(ref))
        monkeypatch.setattr(evidence, tag, evidence._digest(ref))
    monkeypatch.setattr(evidence, "_registered", lambda *_: registered)
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        repo = object.__new__(DetailReadOnlyRepository)
        repo._closed = repo.public_only = repo._overlay_mode = repo.is_mod_guide = False
        repo._connection = db
        repo.verified_database_identity = (1, 2, 3, 4)
        repo._current_manifest = {
            "active_build_id": "local", "database_sha256": "1" * 64,
            "rag_baseline": {"build_id": "index", "database_sha256": "2" * 64},
            "options": {"detail_game_version": "1.17.1", "entry_content": {
                "version": "entry-content-build-v1", "enrichments": "3" * 64,
            }},
        }
        db.executescript("""
            CREATE TABLE entities(entity_id,identity_id,identity_primary,is_dlc,build_id);
            CREATE TABLE acquisitions(entity_id,acquisition_id,local_param_row_id,source_flag_id,
                                      acquisition_type,source_record_id,verification_status,source_refs_json,build_id);
            CREATE TABLE entry_enrichments(entity_id,section_json,build_id,kind,visibility);
        """)
        db.executemany("INSERT INTO entities VALUES (?, 'alias', ?, 0, 'local')", [(ARTICLE, 1), (MEMBER, 0)])

        def save():
            db.execute("DELETE FROM entry_enrichments")
            db.execute("INSERT INTO entry_enrichments VALUES (?, ?, 'local','geography','local_only')",
                       (ARTICLE, json.dumps({"data": {"positions": positions}})))

        def acquisition(key=KEY, method="pickup", record="101", source="_AP_SOURCE"):
            raw = json.dumps([sources["_LOT_SOURCE"], sources[source]])
            db.execute("INSERT INTO acquisitions VALUES (?,?,'80','90',?,?,'pending_region',?,'local')",
                       (MEMBER, key, method, record, raw))

        acquisition()
        save()
        yield SimpleNamespace(repo=repo, db=db, row=row, table=table, treasure=treasure, treasures=treasures,
                              positions=positions, save=save, acquisition=acquisition, sources=sources,
                              registered=registered, read=lambda: evidence.landmark_acquisitions(repo))


@pytest.mark.synthetic_contract
def test_exact_flat_alias_key_keeps_real_member_and_defends_warm_results(local):
    local.treasures(local.treasure, local.treasure)
    actual = local.read()
    assert actual == {POINT: (MEMBER, KEY)}
    actual.clear()
    assert local.read() == {POINT: (MEMBER, KEY)}
    local.repo._current_manifest["options"]["entry_content"]["withdrawn"] = True
    assert local.read() == {}


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("sql", [
    "UPDATE acquisitions SET source_flag_id='999'",
    "UPDATE acquisitions SET source_record_id='999'",
    "UPDATE acquisitions SET entity_id='er:goods:10'",
    "UPDATE acquisitions SET acquisition_type='chest'",
    "UPDATE acquisitions SET acquisition_type='merchant'",
    "UPDATE acquisitions SET build_id='other'",
    "UPDATE acquisitions SET verification_status='not_proven'",
    "UPDATE acquisitions SET source_refs_json='[]'",
    "UPDATE acquisitions SET source_refs_json=json_set(source_refs_json,'$[1].withdrawn',1)",
    "UPDATE acquisitions SET acquisition_id='er-ap:101:80:er:weapon:11'",
    "UPDATE entities SET identity_primary=1",
    "UPDATE entities SET identity_id='other' WHERE entity_id='er:goods:11'",
    "INSERT INTO acquisitions SELECT * FROM acquisitions",
    "DELETE FROM entry_enrichments",
])
def test_ambiguous_missing_or_wrong_acquisition_does_not_inherit_a_pin(local, sql):
    local.db.execute(sql)
    assert not local.read()


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", [
    {"lotItemBasePoint01": "0"}, {"lotItemNum01": "0"}, {"lotItemCategory01": "2"},
    {"lotItemId01": "12"}, {"getItemFlagId": "91"},
    {"lotItemId02": "29", "lotItemBasePoint02": "1", "lotItemNum02": "1"},
])
def test_positive_unique_slot_and_table_category_are_required(local, change):
    local.row.update(change)
    assert not local.read()


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", [
    {"map_id": "m11_05_00_00"}, {"part": "other"}, {"in_chest": 1}, {"start_disabled": 1},
    {"position": None}, {"position": dict(x=1.5, y=21, z=3.75)},
])
def test_separate_treasure_instances_including_another_world_state_are_ambiguous(local, change):
    local.treasures(local.treasure, dict(local.treasure, **change))
    assert not local.read()


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("source,key,record", [
    ("_LOCAL_SOURCE", "p10-local:chest:80:80:1:er:goods:11", "treasures.jsonl:1"),
    ("_GATED_SOURCE", "p10-event:chest:80:80:1:er:goods:11", "msb_gated_treasures.tsv:80"),
])
def test_chest_requires_a_chest_acquisition_even_with_an_identical_pickup_flag(local, source, key, record):
    local.treasures(dict(local.treasure, in_chest=2, start_disabled=1))
    assert not local.read()
    local.acquisition(key, "chest", record, source)
    local.repo.verified_database_identity = (1, 2, 3, 5)
    assert local.read() == {POINT: (MEMBER, key)}


@pytest.mark.synthetic_contract
def test_projection_rechecks_layer_height_and_native_evidence(local, monkeypatch):
    cave = "m12_01_00_00"
    local.positions[0]["map_layer"] = "underground"
    local.positions[1]["map_id"] = cave
    local.treasures(dict(local.treasure, map_id=cave))
    local.save()
    underground = WorldReference(ARTICLE, "M01", POINT.x, POINT.y)
    monkeypatch.setattr(evidence, "world_landmarks", lambda repo: (underground,))
    origin = dict(dstAreaNo=60, dstGridXNo=42, dstGridZNo=37, srcPosX=0, srcPosY=0, srcPosZ=0,
                  dstPosX=0, dstPosY=0, dstPosZ=0)
    anchors = [origin]
    monkeypatch.setattr(evidence, "_anchors", lambda: {(12, 1, 0): anchors})
    assert local.read() == {underground: (MEMBER, KEY)}
    local.positions.append(dict(local.positions[0], y=40))
    local.save()
    local.repo.verified_database_identity = (1, 2, 3, 5)
    assert not local.read()
    local.positions.pop()
    local.save()
    anchors.append(dict(origin, dstPosY=30))
    local.repo.verified_database_identity = (1, 2, 3, 6)
    assert not local.read()
    anchors.pop()
    evidence._CONVERSION.unlink()
    assert not local.read()


@pytest.mark.synthetic_contract
def test_does_not_use_removed_changed_or_duplicated_evidence(local, monkeypatch):
    assert local.read()
    with monkeypatch.context() as patch:
        patch.setattr(evidence, "snapshot_identity", lambda repo: None)
        assert not local.read()
    local.table.append(local.table[0])
    local.repo.verified_database_identity = (1, 2, 3, 5)
    assert not local.read()
    local.table.pop()
    local.registered.remove(evidence._LOCAL_SOURCE)
    local.repo.verified_database_identity = (1, 2, 3, 6)
    assert not local.read()
    local.registered.add(evidence._LOCAL_SOURCE)
    local.repo.verified_database_identity = (1, 2, 3, 7)
    assert local.read()
    evidence._TREASURES.write_bytes(b"other")
    assert not local.read()
    evidence._MANIFEST.unlink()
    assert not local.read()


@pytest.mark.private_current
def test_pinned_vanilla_binds_only_matching_members_and_visible_routes():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla edition")
    from elden_rag.application.catalog import CatalogService
    from elden_rag.application.map_routes import MapReader
    from elden_rag.storage.local_repairs import LocalRepairPair, use_repairs
    from elden_rag.storage.repository import ReadOnlyRepository

    with (closing(DetailReadOnlyRepository.open_current(Path(root) / "detail")) as repo,
          closing(ReadOnlyRepository.open_current(Path(root) / "rag")) as search,
          closing(CatalogService(repo)) as catalog):
        pair = LocalRepairPair(search, repo)
        with use_repairs((search, pair), (repo, pair)):
            actual = evidence.landmark_acquisitions(repo)
            assert set(actual).issubset(evidence.world_landmarks(repo))
            assert len(actual) == len(set(actual.values()))
            shield = "er:weapon:62520000"
            assert actual[WorldReference(shield, "M00", 4984.191, 5855.128)] == (
                shield, "er-ap:7774623:1047420000:er:weapon:62520000",
            )
            assert not any(point.member_id == "er:protector:980000" for point in actual)
            if not evidence._CONVERSION_XML.is_file() or not evidence._CONVERSION.is_file():
                assert len(actual) == 140
                return
            assert Counter(p.layer for p in actual) == {"M00": 305, "M01": 47}
            assert [(member, key) for p, (member, key) in actual.items() if p.member_id == "er:goods:8109"] == [
                ("er:goods:8174", "p10-local:pickup:14000930:14000930:1:er:goods:8174"),
            ]
            rows = MapReader()._candidates(catalog, repo, {})
            visible = {(r.member_id, r.acquisition_id): r.method for r in rows if r.acquisition_id}
            assert Counter(visible[key] for key in actual.values() if key in visible) == {"pickup": 307, "chest": 33}
    assert not evidence.landmark_acquisitions(repo)

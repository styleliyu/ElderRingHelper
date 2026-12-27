"""Same-frame pickup references. Synthetic fixtures never supply runtime data."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3

import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.map_routes import MapReader
from elden_rag.ingest.player_acquisition import ITEM_LOT_TYPES, file_hash, measured_grace_locations, read_param, read_tsv
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage import map_grace_snapshot as grace


_MEMBER = "er:goods:8"
_ID = "er-ap:77:500:" + _MEMBER
_NEAR, _COORDS, _LOTS = "nearest_grace.tsv", "item_grace_coords.tsv", "flag_lots.tsv"
_INPUTS = {
    _NEAR: "flag\tgrace_name\tgrace_key\tvia\n10\tSame name\t20\t\n",
    _COORDS: "kind\tkey\tmap_id\tx\ty\tz\tname\n"
             "item\t10\tm10_00_00_00\t3\t4\t2\t\n"
             "grace\t20\tm10_00_00_00\t0\t0\t2\tSame name\n"
             "grace\t21\tm10_00_00_00\t0\t1\t2\tSame name\n",
    _LOTS: "flag\ttable\tlot\tslot\tcategory\titem_id\tnum\n10\tmap\t500\t1\t1\t8\t1\n",
}


def _file(name, value):
    raw = value.encode()
    (grace._ROOT / grace._DIR / name).write_bytes(raw)
    grace._TABLES[name] = (sha256(raw).hexdigest(), grace._TABLES[name][1])


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(grace, "_ROOT", tmp_path)
    monkeypatch.setattr(grace, "_TABLES", dict(grace._TABLES))
    (tmp_path / grace._DIR).mkdir(parents=True)
    build, digest = grace._DETAIL
    repo = object.__new__(DetailReadOnlyRepository)
    repo.database_path = tmp_path / "detail.db"
    repo.database_path.write_bytes(b"mock identity")
    repo.verified_database_identity = grace.file_identity(repo.database_path)
    repo._closed = repo.public_only = repo.is_mod_guide = repo._overlay_mode = False
    repo._current_manifest = dict(
        schema_version=2, active_build_id=build, database_sha256=digest,
        options=dict(detail_game_version="1.17.1", entry_content=dict(version="entry-content-build-v1",
                                                                     enrichments="1" * 64)),
        rag_baseline=dict(build_id=grace._RAG[0], database_sha256=grace._RAG[1]),
    )
    with closing(sqlite3.connect(":memory:")) as db:
        repo._connection = db
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE sources(build_id,source_key,source_id,kind,path,revision,captured_at,game_version,
                                 license,usage_restrictions,dataset);
            CREATE TABLE entities(build_id,entity_id,entity_type,name_zh,name_en,source_refs_json);
            CREATE TABLE structured_entities(build_id,entity_key,entity_kind,authoritative_id,name_en,payload_json,
                                             source_refs_json,content_hash,visibility);
            CREATE TABLE acquisitions(build_id,acquisition_id,entity_id,acquisition_type,source_record_id,
                                      source_flag_id,local_param_row_id,verification_status,source_refs_json,
                                      source_tags_json,requirements_json,prerequisites_json);
        """)

        def source(name, path, version=None):
            ref = dict(source_id=name, kind="fact", path=path, revision=grace._REVISION, captured_at="2026-09-27",
                       game_version=version, license="MIT", usage_restrictions="local")
            db.execute("""INSERT INTO sources VALUES (:build,:key,:source_id,:kind,:path,:revision,:captured_at,
                       :game_version,:license,:usage_restrictions,NULL)""", dict(ref, build=build, key=grace._digest(ref)))
            return ref

        lot = source("local_regulation", "params", "exe 2.7.1.0; Steam build 25080141")
        warp = source("local_regulation", "params", "1.17.1")
        texts = [source(f"local_game_{lang}_text", lang, "1.17.1") for lang in ("en", "zh")]
        monkeypatch.setattr(grace, "_LOT_SOURCE", grace._digest(lot))
        monkeypatch.setattr(grace, "_WARP_SOURCE", grace._digest(warp))
        monkeypatch.setattr(grace, "_LANGUAGES", frozenset(map(grace._digest, texts)))
        for name, value in _INPUTS.items():
            table = source("p10_archipelago_vanilla_tables", grace._DIR + name)
            grace._TABLES[name] = ("", grace._digest(table))
            _file(name, value)
        refs = [lot, source("er_archipelago_locations", "locations")]
        db.execute("""INSERT INTO acquisitions VALUES (?, ?, ?, 'pickup','77','10','500','pending_region',
                   ?, '[]', '[]', NULL)""", (build, _ID, _MEMBER, json.dumps(refs)))
        for key, text_id, y in ((20, 100, 0), (21, 101, 1)):
            db.execute("INSERT INTO entities VALUES (?,?,'location','同名','Same name',?)",
                       (build, f"er:place:{text_id}", json.dumps(texts)))
            payload = dict(event_flag_id=key, text_id=text_id, area_no=10, grid_x=0, grid_z=0, disabled=False,
                           is_warp_destination=True, position=dict(x=0, y=y, z=2))
            record = dict(entity_key=f"er:grace:{key}", entity_kind="grace", authoritative_id=str(key),
                          name_en="Synthetic", payload=payload)
            ref = dict(source_id="local_regulation", table="BonfireWarpParam", record_id=str(key),
                       game_version="1.17.1", revision=grace._WARP, visibility="local_only")
            db.execute("""INSERT INTO structured_entities VALUES (?,?, 'grace',?,'Synthetic',?,?,?,'local_only')""",
                       (build, record["entity_key"], str(key), json.dumps(payload), json.dumps([ref]), grace._digest(record)))
        row = repo._decode_row("acquisitions", db.execute("SELECT * FROM acquisitions").fetchone())
        yield repo, db, row


@pytest.mark.synthetic_contract
def test_warp_key_wins_over_a_closer_namesake_and_uses_map_local_xyz(snapshot):
    repo, _, row = snapshot
    assert grace.measured_references(repo, [row]) == {_ID: ("er:place:100", 5)}
    _file(_NEAR, _INPUTS[_NEAR].replace("\t20\t", "\t21\t"))
    assert grace.measured_references(repo, [row]) == {_ID: ("er:place:101", 4)}
    assert not grace.measured_references(repo, [])
    assert not grace.measured_references(repo, [row, row])


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("field", ["entity_id", "source_flag_id", "local_param_row_id", "acquisition_id",
                                    "build_id", "acquisition_type", "source_refs", "source_record_id", "revoked"])
def test_supplied_visible_row_must_still_equal_the_database_member(snapshot, field):
    repo, _, row = snapshot
    row[field] = "other"
    assert not grace.measured_references(repo, [row])


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("name,changed", [
    (_NEAR, _INPUTS[_NEAR].rstrip() + "\tboss_arena\n"),
    (_NEAR, _INPUTS[_NEAR] + "10\tSame name\t20\t\n"),
    (_NEAR, _INPUTS[_NEAR].replace("Same name", "Another")),
    (_COORDS, _INPUTS[_COORDS] + "item\t10\tm10_00_00_00\t3\t4\t2\t\n"),
    (_COORDS, _INPUTS[_COORDS].replace("m10", "m11", 1)),
    (_COORDS, _INPUTS[_COORDS].replace("m10", "m11")),
    (_COORDS, _INPUTS[_COORDS].replace("3\t4", "nan\t4")),
    (_COORDS, _INPUTS[_COORDS].replace("0\t0\t2", "0\t1\t2")),
    (_LOTS, _INPUTS[_LOTS].replace("map", "enemy")),
    (_LOTS, _INPUTS[_LOTS].replace("8\t1", "8\t0")),
    (_LOTS, _INPUTS[_LOTS] + "10\tmap\t501\t1\t1\t9\t1\n"),
    (_LOTS, _INPUTS[_LOTS] + "10\tmap\t500\t1\t1\t9\t1\n"),
    (_LOTS, _INPUTS[_LOTS] + "10\tmap\t500\t2\t1\t8\t1\n"),
])
def test_indirect_ambiguous_or_conflicting_positions_and_lots_are_omitted(snapshot, name, changed):
    repo, _, row = snapshot
    _file(name, changed)
    assert not grace.measured_references(repo, [row])


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("sql", [
    "DELETE FROM sources WHERE path LIKE '%/nearest_grace.tsv'",
    "UPDATE sources SET usage_restrictions='withdrawn' WHERE path LIKE '%/item_grace_coords.tsv'",
    "UPDATE sources SET revision='stale' WHERE path LIKE '%/flag_lots.tsv'",
    "UPDATE sources SET dataset='other' WHERE source_id='local_regulation'",
    "DELETE FROM sources WHERE source_id='er_archipelago_locations'",
    "UPDATE structured_entities SET visibility='hidden'",
    "UPDATE structured_entities SET content_hash='wrong'",
    "INSERT INTO structured_entities SELECT * FROM structured_entities",
    "UPDATE structured_entities SET source_refs_json='[]'",
    "UPDATE entities SET name_en='Other'",
    "UPDATE entities SET source_refs_json='[]'",
])
def test_source_withdrawal_or_inconsistent_database_rows_fail_closed(snapshot, sql):
    repo, db, row = snapshot
    db.execute(sql)
    assert not grace.measured_references(repo, [row])


@pytest.mark.synthetic_contract
def test_even_a_consistently_hashed_disabled_warp_is_unavailable(snapshot):
    repo, db, row = snapshot
    record = dict(db.execute("""SELECT entity_key,entity_kind,authoritative_id,name_en,payload_json
                              FROM structured_entities WHERE authoritative_id='20'""").fetchone())
    payload = record["payload"] = json.loads(record.pop("payload_json"))
    payload["disabled"] = True
    db.execute("UPDATE structured_entities SET payload_json=?, content_hash=? WHERE authoritative_id='20'",
               (json.dumps(payload), grace._digest(record)))
    assert not grace.measured_references(repo, [row])


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("name", list(_INPUTS))
def test_stat_only_identity_and_snapshot_digest_checks_are_separate(snapshot, monkeypatch, name):
    repo, _, row = snapshot
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", lambda *_args, **_kwargs: pytest.fail("opened a file on the cache path"))
        before = grace.snapshot_identity(repo)
        assert before
    path = grace._ROOT / grace._DIR / name
    path.write_bytes(path.read_bytes() + b"\n")
    assert grace.snapshot_identity(repo) != before
    assert not grace.measured_references(repo, [row])
    path.unlink()
    assert grace.snapshot_identity(repo) is None and not grace.measured_references(repo, [row])


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", ["baseline", "detail", "closed", "public", "overlay", "uses", "identity"])
def test_snapshot_requires_local_access_and_the_current_release_pair(snapshot, change):
    repo, _, row = snapshot
    if change == "baseline":
        repo._current_manifest["rag_baseline"]["database_sha256"] = "b" * 64
    elif change == "detail":
        repo._current_manifest["database_sha256"] = "b" * 64
    elif change == "uses":
        repo._current_manifest["options"]["entry_content"]["uses"] = ["display"]
    elif change == "identity":
        repo.verified_database_identity = None
    else:
        setattr(repo, {"public": "public_only", "closed": "_closed", "overlay": "_overlay_mode"}[change], True)
    assert grace.snapshot_identity(repo) is None and not grace.measured_references(repo, [row])


@pytest.mark.synthetic_contract
def test_drift_mid_projection_and_a_linked_table_are_not_trusted(snapshot, monkeypatch):
    repo, _, row = snapshot
    with monkeypatch.context() as patch:
        identities = iter([("a",), ("b",)])
        patch.setattr(grace, "snapshot_identity", lambda _: next(identities))
        assert not grace.measured_references(repo, [row])
    # Windows can deny symlink creation. Simulate the redirected resolution itself.
    path = grace._ROOT / grace._DIR / _LOTS
    original = Path.resolve
    monkeypatch.setattr(Path, "resolve", lambda p, strict=False: (
        path.with_suffix(".other") if p == path else original(p, strict=strict)
    ))
    assert grace.snapshot_identity(repo) is None


@pytest.mark.private_current
def test_current_single_lot_positions_reproduce_local_parameters_and_visible_member_rows():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current vanilla detail and the reviewed private snapshot")
    folder = grace._ROOT / grace._DIR
    manifest = json.loads((folder.parent / "manifest.json").read_bytes())
    assert (manifest["scope"], manifest["license"], manifest["revision"]) == ("local-full", "MIT", grace._REVISION)
    pins = {r["path"]: r["sha256"] for r in manifest["files"]}
    assert file_hash(folder.parent / "LICENSE") == pins["LICENSE"]
    for name, (expected, _) in grace._TABLES.items():
        assert file_hash(folder / name) == expected == pins["greenfield/" + name]
    params = grace._ROOT / "data/sources/eldenring-local-params"
    regulation = "sha256:" + file_hash(params / "regulation.bin")
    warp_path = params / "regulation-bin/BonfireWarpParam.param.xml"
    assert "sha256:" + file_hash(warp_path) == grace._WARP
    warps = read_param(warp_path)
    lots = read_param(params / "regulation-bin/ItemLotParam_map.param.xml")
    lot_counts = Counter(lot["getItemFlagId"] for lot in lots.values())
    with DetailReadOnlyRepository.open_current(Path(root) / "detail") as repo, closing(
        CatalogService(repo, use_prepared=True)
    ) as catalog:
        assert grace.snapshot_identity(repo)
        db = repo._ro_conn()
        places = {r["entity_id"]: dict(r) for r in db.execute("""
            SELECT entity_id,entity_type,name_zh,name_en FROM entities WHERE build_id=? AND entity_type='location'
        """, (repo.build_id,))}
        nearest = read_tsv(folder / _NEAR)
        measured, stats = measured_grace_locations(nearest=nearest, coordinates=read_tsv(folder / _COORDS),
                                                   warps=warps, catalog=places)
        assert stats["measured_reference"] == 2457
        place_id = {r["eventflagId"]: "er:place:" + r["textId1"] for r in warps.values()}
        lookup = {r["flag"]: place_id[r["grace_key"]] for r in nearest if r["flag"] in measured}
        visible = {r.acquisition_id: r for r in MapReader()._candidates(catalog, repo, {}) if r.acquisition_id}
        rows = [r for r in repo.iter_acquisitions() if r["acquisition_id"] in visible]
        matches = grace.measured_references(repo, rows)
        assert len(matches) == 2308 and len({p for p, _ in matches.values()}) == 336
        assert Counter(visible[key].method for key in matches) == {"pickup": 2246, "chest": 62}
        assert Counter(key.split(":")[0] for key in matches) == {"er-ap": 2240, "p10-event": 51, "p10-local": 17}
        slots = grace._slots()
        for row in rows:
            key, flag = row["acquisition_id"], row["source_flag_id"]
            if key not in matches:
                continue
            place, metres = matches[key]
            assert lookup[flag] == place and measured[flag] == f"距赐福“{places[place]['name_zh']}”约 {metres} 米（直线位置参考）"
            assert row["entity_id"] == visible[key].member_id and lot_counts[flag] == 1
            assert any(r["source_id"] == "local_regulation" and r["revision"] == regulation for r in row["source_refs"])
            lot_id = row["local_param_row_id"]
            suffix = slots[flag, lot_id, row["entity_id"]].zfill(2)
            lot = lots[lot_id]
            mapped = ITEM_LOT_TYPES[int(lot["lotItemCategory" + suffix])]
            assert row["entity_id"] == f"er:{mapped}:{lot['lotItemId' + suffix]}" and lot["getItemFlagId"] == flag
            assert int(lot["lotItemNum" + suffix]) > 0 and int(lot["lotItemBasePoint" + suffix]) > 0
        print("visible references", len(matches), "articles", len({visible[key].entity_id for key in matches}))

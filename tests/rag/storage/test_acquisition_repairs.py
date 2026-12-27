"""Exercise two independently opened SQLite readers without any game data."""
from __future__ import annotations

from contextlib import ExitStack, closing
from copy import deepcopy
import hashlib
import json
import sqlite3
from types import MethodType, SimpleNamespace

import pytest

from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage import acquisition_repairs as repair
from elden_rag.storage.overlay import file_identity


SWORD, RING, SHIELD = "er:weapon:81", "er:accessory:82", "er:weapon:83"
OLD = f"er-ap:741:1083:{SHIELD}"
SECOND = f"er-ap:742:1083:{SHIELD}"
TRUE = f"er-ap:743:1083:{SHIELD}"
ROOT = f"p10-boss-reward:1081:1:{SWORD}"
EXTENSION = f"p10-event:boss_reward:1081:1082:2:{RING}"
NO_SHOP = f"p10-shop:7654321:{SWORD}"
FLAG, REGION = "514", "Crown"


def _ref(name, label):
    return dict(source_id=name, kind="fact", path=label, revision="synthetic", captured_at="2026-01-01",
                game_version="1.17.1" if name.startswith("local") else None, license="synthetic",
                usage_restrictions="local test")


REGULATION = _ref("local_regulation", "param")
LOCATION = _ref("er_archipelago_locations", "location")
REWARD = _ref("p10_archipelago_vanilla_tables", "root")
SLOTS = _ref("p10_archipelago_vanilla_tables", "slot")
GEOGRAPHY = _ref("local_original_game_geography", "places")


def _seed(db, build, schema):
    db.executescript("""
        CREATE TABLE build_manifest(build_id, schema_version, manifest_sha256);
        CREATE TABLE sources(source_key,source_id,kind,path,revision,captured_at,game_version,license,
                             usage_restrictions,build_id,dataset);
        CREATE TABLE entities(build_id,entity_id,name_en,name_zh,name_en_normalized,entity_type,identity_id,
                              form_id,verification_status);
        CREATE TABLE entry_enrichments(build_id,entity_id,kind,visibility,section_json);
        CREATE TABLE acquisitions(build_id,acquisition_id PRIMARY KEY,entity_id,source_record_id,
            local_param_row_id,source_flag_id,region,location,verification_status,source_tags_json,
            source_refs_json,acquisition_type,source_entity_id,requirements_json,prerequisites_json,
            earliest_stage,is_repeatable);
    """)
    db.execute("INSERT INTO build_manifest VALUES(?,?,?)", (build, schema, build + "-manifest"))
    for ref in (REGULATION, LOCATION, REWARD, SLOTS):
        db.execute("INSERT INTO sources VALUES(?,?,?,?,?,?,?,?,?,?,NULL)", (repair._digest(ref), *ref.values(), build))
    for eid, title, kind in [
        (SWORD, "Pearl Sword", "weapon"), (RING, "Pearl Ring", "talisman"), (SHIELD, "Pearl Shield", "shield"),
        ("parent", "Crown Plateau", "location"), ("place", "Rose Hall", "location"),
    ]:
        db.execute("INSERT INTO entities VALUES(?,?,?,?,?,?,NULL,NULL,'verified_by_game_id')",
                   (build, eid, title, title, title.casefold(), kind))
    geo = dict(kind="geography", availability="partial", context={"game_version": "1.17.1"},
               source_refs=[GEOGRAPHY],
               data={"links": [dict(relation="region", entity_id="parent", name="Crown Plateau")]})
    db.execute("INSERT INTO entry_enrichments VALUES(?, 'place', 'geography', 'local_only', ?)",
               (build, json.dumps(geo)))
    for key, eid, origin, lot, title, refs in [
        (OLD, SHIELD, "741", "1083", "Pearl Sword", [REGULATION, LOCATION]),
        (SECOND, SHIELD, "742", "1083", "Pearl Ring", [REGULATION, LOCATION]),
        (TRUE, SHIELD, "743", "1083", "Pearl Shield", [REGULATION, LOCATION]),
        (ROOT, SWORD, "BOSS_REWARD_LOT:" + FLAG, "1081", None, [REGULATION, REWARD]),
        (EXTENSION, RING, ROOT, "1082", None, [REGULATION, REWARD, SLOTS]),
    ]:
        db.execute("""
            INSERT INTO acquisitions VALUES(?,?,?,?,?,?,?,?,?,?,?,'boss_reward',NULL,NULL,NULL,NULL,NULL)
        """, (build, key, eid, origin, lot, FLAG, REGION if title else None,
              f"{REGION} :: {title} - around Rose Hall" if title else None,
              "verified_item_id_with_derived_region" if title else "pending_region",
              json.dumps(["Boss"] if title else []), json.dumps(refs)))


@pytest.fixture
def readers(tmp_path, monkeypatch):
    for key, value in (("_REGULATION", REGULATION), ("_LOCATION", LOCATION), ("_REWARD", REWARD),
                       ("_SLOTS", SLOTS), ("_GEOGRAPHY", GEOGRAPHY)):
        monkeypatch.setattr(repair, key, repair._digest(value))
    monkeypatch.setattr(repair, "_BINDINGS", {repair._digest([old, award, FLAG, REGION])
                                             for old, award in ((OLD, ROOT), (SECOND, EXTENSION))})
    with ExitStack() as stack:
        def make(change=None):
            result = []
            for build, schema in (("rag", 1), ("detail", 2)):
                path = tmp_path / f"{build}.sqlite3"
                with closing(sqlite3.connect(path)) as db, db:
                    _seed(db, build, schema)
                    if change:
                        change(db, build)
                db = stack.enter_context(closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)))
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA query_only=ON")
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                manifest = dict(schema_version=schema, manifest_sha256=build + "-manifest", database_sha256=digest)
                monkeypatch.setattr(repair, "_" + build.upper(), (build, digest))
                reader = SimpleNamespace(
                    build_id=build, manifest=manifest, database_path=path, verified_database_identity=file_identity(path),
                    _closed=False, public_only=False, _overlay_mode=False, is_mod_guide=False,
                    _ro_conn=lambda db=db: db, _JSON_COLUMNS=ReadOnlyRepository._JSON_COLUMNS,
                )
                reader._decode_row = MethodType(ReadOnlyRepository._decode_row, reader)
                result.append(reader)
            rag, detail = result
            detail.manifest.update(
                rag_baseline={**rag.manifest, "build_id": rag.build_id},
                options={"detail_game_version": "1.17.1", "player_repair_v2": {"dataset_id": "eldenring"},
                         "location_enemy_completion": {"sources": {"table": repair._MAP_LOTS}}},
            )
            return rag, detail

        yield make


def test_same_registered_pair_reassigns_only_wrong_rows_and_preserves_each_reader(readers):
    rag, detail = readers()
    for repo, counterpart in ((rag, detail), (detail, rag)):
        before = repair._awards(repo)
        plan = repair.acquisition_repairs(repo, counterpart)
        assert plan.excluded == {OLD, SECOND}
        assert plan.project(before[TRUE]) is before[TRUE]
        assert plan.project(before[ROOT]) is before[ROOT]
        for key, member, lot, slot in ((OLD, SWORD, "1081", 1), (SECOND, RING, "1082", 2)):
            source = before[key]
            new_id = f"er-ap:{source['source_record_id']}:{lot}:{member}"
            fixed = plan.project(source)
            assert fixed == plan.replacements[key] == plan.by_id[new_id]
            assert plan.by_entity[member] == (fixed,)
            assert fixed == {
                **source, "acquisition_id": new_id, "local_param_row_id": lot, "entity_id": member,
                "source_tags": ["Boss", f"ItemLotParam_map:{lot}:{slot}"], "location": "around Rose Hall",
            }
            assert fixed["build_id"] == repo.build_id and fixed["source_refs"] == [REGULATION, LOCATION]
            assert not fixed["source_entity_id"] and "Pearl" not in fixed["location"]
            narrow = {k: v for k, v in source.items() if k not in
                      ("build_id", "source_tags", "source_refs", "requirements", "prerequisites")}
            assert plan.project(narrow) == {k: fixed[k] for k in narrow}
            assert plan.project(fixed) == fixed
            fixed["source_refs"].clear()
            assert plan.by_id[new_id]["source_refs"] == [REGULATION, LOCATION]
        assert repair._awards(repo) == before
        for mutation in ({"entity_id": SWORD}, {"build_id": counterpart.build_id}, {"source_flag_id": "999"}):
            wrong = {**before[OLD], **mutation}
            assert plan.project(wrong) is wrong


@pytest.mark.parametrize("role", [0, 1])
@pytest.mark.parametrize("field,value", [
    ("_closed", True), ("public_only", True), ("_overlay_mode", True), ("is_mod_guide", True),
    ("verified_database_identity", None), ("build_id", "unbound"),
])
def test_neither_side_can_expand_access_if_one_reader_is_ineligible(readers, role, field, value):
    pair = readers()
    setattr(pair[role], field, value)
    assert repair.acquisition_repairs(*pair) is None
    assert repair.acquisition_repairs(*reversed(pair)) is None


@pytest.mark.parametrize("field,value", [
    ("database_sha256", "unapproved"), ("schema_version", 1), ("public_only", True), ("profile", "export"),
    ("revoked", True), ("uses", ["export"]), ("dataset_id", "other"), ("manifest_sha256", "different"),
])
def test_public_or_mismatched_manifest_fails_closed(readers, field, value):
    rag, detail = readers()
    detail.manifest[field] = value
    assert repair.acquisition_repairs(rag, detail) is None


def test_detail_must_pin_the_actual_search_mount_and_map_table(readers):
    rag, detail = readers()
    assert repair.acquisition_repairs(detail, None) is None
    assert repair.acquisition_repairs(detail, detail) is None
    original = deepcopy(detail.manifest)
    for scope, patch in (("rag_baseline", {"build_id": "other"}), ("rag_baseline", {"manifest_sha256": "other"}),
                         ("options", {"detail_game_version": "1.17.0"}),
                         ("options", {"player_repair_v2": {"dataset_id": "another"}}),
                         ("options", {"location_enemy_completion": {"sources": {"table": "unapproved"}}})):
        detail.manifest = deepcopy(original)
        detail.manifest[scope].update(patch)
        assert repair.acquisition_repairs(rag, detail) is None
    detail.manifest = original
    detail._ro_conn = rag._ro_conn
    assert repair.acquisition_repairs(rag, detail) is None


@pytest.mark.parametrize("sql,args", [
    ("DELETE FROM sources WHERE source_id='er_archipelago_locations'", ()),
    ("UPDATE sources SET usage_restrictions='revoked' WHERE source_id='local_regulation'", ()),
    ("DELETE FROM acquisitions WHERE acquisition_id=?", (TRUE,)),
    ("UPDATE acquisitions SET source_entity_id='guess' WHERE acquisition_id=?", (ROOT,)),
    ("UPDATE acquisitions SET source_flag_id='123' WHERE acquisition_id=?", (ROOT,)),
    ("UPDATE acquisitions SET source_record_id='unbound' WHERE acquisition_id=?", (ROOT,)),
    ("UPDATE acquisitions SET source_tags_json='[]' WHERE acquisition_id=?", (TRUE,)),
    ("UPDATE acquisitions SET source_refs_json='[]' WHERE acquisition_id=?", (ROOT,)),
    ("UPDATE acquisitions SET requirements_json='[1]' WHERE acquisition_id=?", (TRUE,)),
    ("UPDATE entities SET identity_id='hidden' WHERE entity_id=?", (SHIELD,)),
])
def test_single_side_conflict_or_source_withdrawal_does_not_hide_the_original(readers, sql, args):
    def change(db, build):
        if build == "rag":
            db.execute(sql, args)

    rag, detail = readers(change)
    assert repair.acquisition_repairs(rag, detail) is None
    assert repair.acquisition_repairs(detail, rag) is None


@pytest.mark.parametrize("sql,args", [
    ("DELETE FROM sources WHERE path='slot'", ()),
    ("UPDATE acquisitions SET region='other' WHERE acquisition_id=?", (EXTENSION,)),
    ("UPDATE acquisitions SET location='Crown :: Another Product - around Rose Hall' WHERE acquisition_id=?", (SECOND,)),
    ("UPDATE acquisitions SET source_record_id='unlinked' WHERE acquisition_id=?", (EXTENSION,)),
    ("UPDATE acquisitions SET source_refs_json='[]' WHERE acquisition_id=?", (SECOND,)),
])
def test_invalid_extension_keeps_root_and_independent_product(readers, sql, args):
    rag, detail = readers(lambda db, _: db.execute(sql, args))
    plan = repair.acquisition_repairs(detail, rag)
    assert plan.excluded == {OLD}
    assert set(plan.by_entity) == {SWORD}


def test_another_acquisition_prevents_overwriting_existing_recipient(readers):
    def change(db, build):
        if build == "detail":
            db.execute("INSERT INTO acquisitions(build_id,acquisition_id,entity_id) VALUES(?, 'other', ?)",
                       (build, SWORD))

    assert repair.acquisition_repairs(*readers(change)).excluded == {SECOND}


def _shop_row(db, build):
    db.execute("""INSERT INTO acquisitions(build_id,acquisition_id,entity_id,acquisition_type,source_record_id)
                  VALUES(?,?,?,'remembrance_exchange','closed')""", (build, NO_SHOP, SWORD))


def _exclude_shop(pair, monkeypatch):
    for reader in pair:
        reader.exchange_offers = SimpleNamespace(excluded=frozenset({NO_SHOP}))
    rag, _ = pair
    raw = rag._ro_conn().execute("SELECT * FROM acquisitions WHERE acquisition_id=?", (NO_SHOP,)).fetchone()
    row = rag._decode_row("acquisitions", raw)
    row.pop("build_id")
    monkeypatch.setattr(repair, "_NO_OPENING", repair._digest(row))


@pytest.mark.parametrize("case", [
    "both_closed", "rag_open", "detail_open", "missing_snapshot", "other_row", "different_digest", "separate_pickup",
])
def test_only_the_exact_unavailable_exchange_excluded_by_both_readers_can_be_ignored(readers, monkeypatch, case):
    def change(db, build):
        _shop_row(db, build)
        if case == "other_row" and build == "detail":
            db.execute("UPDATE acquisitions SET source_record_id='changed' WHERE acquisition_id=?", (NO_SHOP,))
        if case == "separate_pickup" and build == "rag":
            db.execute("""INSERT INTO acquisitions(build_id,acquisition_id,entity_id,acquisition_type)
                          VALUES(?, 'pickup', ?, 'pickup')""", (build, SWORD))

    rag, detail = readers(change)
    _exclude_shop((rag, detail), monkeypatch)
    if case in {"rag_open", "detail_open"}:
        reader = rag if case == "rag_open" else detail
        reader.exchange_offers = SimpleNamespace(excluded=frozenset())
    if case == "missing_snapshot":
        detail.exchange_offers = None
    if case == "different_digest":
        monkeypatch.setattr(repair, "_NO_OPENING", "0" * 64)
    expected = {SECOND, OLD} if case == "both_closed" else {SECOND}
    for repo, other in ((rag, detail), (detail, rag)):
        plan = repair.acquisition_repairs(repo, other)
        assert plan.excluded == expected and NO_SHOP not in plan.by_id
        assert set(plan.by_entity) == ({SWORD, RING} if case == "both_closed" else {RING})


@pytest.mark.parametrize("sql", [
    "DELETE FROM entry_enrichments",
    "UPDATE entry_enrichments SET visibility='public_only'",
    "UPDATE entry_enrichments SET section_json='incomplete'",
    "UPDATE entry_enrichments SET section_json=json_set(section_json,'$.revoked',json('true'))",
    "UPDATE entry_enrichments SET section_json=json_set(section_json,'$.data.withdrawn',json('true'))",
    "UPDATE entry_enrichments SET section_json=json_set(section_json,'$.source_refs[0].license','changed')",
    "UPDATE entry_enrichments SET section_json=json_set(section_json,'$.source_refs',json('[]'))",
    "UPDATE entry_enrichments SET section_json=json_set(section_json,'$.context.dataset_id','another')",
    "UPDATE entry_enrichments SET section_json=json_set(section_json,'$.data.links[0].withdrawn',json('true'))",
    "UPDATE entities SET name_en='Different Plateau' WHERE entity_id='parent'",
    "UPDATE acquisitions SET location=replace(location,'around','reward from')",
    "UPDATE acquisitions SET location=replace(location,' - around Rose Hall','')",
])
def test_only_exact_same_region_landmarks_survive_otherwise_keep_derived_area(readers, sql):
    plan = repair.acquisition_repairs(*readers(lambda db, _: db.execute(sql)))
    assert plan.excluded == {OLD, SECOND}
    assert all(r["location"] is None and r["region"] == REGION for r in plan.by_id.values())


def test_unreviewed_flag_and_name_coincidence_does_not_qualify(readers, monkeypatch):
    rag, detail = readers()
    monkeypatch.setattr(repair, "_BINDINGS", frozenset())
    assert repair.acquisition_repairs(rag, detail) is None


@pytest.mark.parametrize("existing", ["none", "location", "both_closed", "only_detail_closed"])
def test_offline_rebuild_independently_rechecks_items_and_slots(readers, monkeypatch, existing):
    from scripts import audit_wiki_acquisition_repairs as audit

    def change(db, build):
        if existing == "location":
            db.execute("UPDATE acquisitions SET location='Already known' WHERE acquisition_id=?", (ROOT,))
        if existing.endswith("_closed"):
            _shop_row(db, build)

    rag, detail = readers(change)
    if existing.endswith("_closed"):
        _exclude_shop((rag, detail), monkeypatch)
        if existing == "only_detail_closed":
            rag.exchange_offers = None
    detail.iter_acquisitions = lambda: (
        detail._decode_row("acquisitions", row) for row in detail._ro_conn().execute("SELECT * FROM acquisitions")
    )
    products = {741: "Pearl Sword", 742: "Pearl Ring", 743: "Pearl Shield"}
    full_ids = {"Pearl Sword": 81, "Pearl Ring": (2 << 28) + 82, "Pearl Shield": 83}
    literals = {
        "LOCATION_ITEM": products, "ITEM_CATALOG": full_ids,
        "LOCATIONS": {REGION: [(f"{REGION} :: {title} - around Rose Hall", key, int(FLAG))
                               for key, title in products.items()]},
        "LOCATION_TAGS": {key: ["Boss"] for key in products}, "SHOP_ROW_IDS": {},
    }
    lots = {}
    for lot, slot, category, item in (("1081", "01", "2", "81"), ("1082", "02", "4", "82"),
                                      ("1083", "01", "2", "83")):
        lots[lot] = {"getItemFlagId": FLAG, "lotItemCategory" + slot: category, "lotItemId" + slot: item,
                     "lotItemBasePoint" + slot: "1000", "lotItemNum" + slot: "1"}
    tables = {"ItemLotParam_map": lots, "ItemLotParam_enemy": {}, "ShopLineupParam": {}}
    monkeypatch.setattr(audit, "_inputs", lambda: ([REGULATION, LOCATION], tables))
    monkeypatch.setattr(audit.p0, "load_python_literal", lambda path, name: literals[name])
    monkeypatch.setattr(audit.p0, "load_json", lambda path: {"items": {FLAG: list(full_ids.values())}})
    recalculated = audit._rebuild(detail, rag)
    expected = {SWORD, RING} if existing in ("none", "both_closed") else {RING}
    assert {row["entity_id"] for row in recalculated.values()} == expected
    if SWORD in expected:
        assert recalculated.keys() == repair._BINDINGS
    lots["1082"]["lotItemNum02"] = "0"
    with pytest.raises(ValueError, match="item and slot disagree"):
        audit._rebuild(detail, rag)


def test_offline_source_check_does_not_accept_a_different_file(tmp_path):
    from scripts.audit_wiki_acquisition_repairs import _check

    source = tmp_path / "input"
    source.write_bytes(b"synthetic")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    _check(source, digest)
    source.write_bytes(b"different")
    with pytest.raises(ValueError, match="input changed"):
        _check(source, digest)

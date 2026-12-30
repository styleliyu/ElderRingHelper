"""Read-only skill reverse lookup against synthetic snapshot and overlay relations."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import json
import sqlite3
import threading

import pytest

from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.repository import RepositoryVersionError
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.skill_owners import SkillOwnerHit, SkillOwnerIndex

pytestmark = pytest.mark.synthetic_contract

SWORD, SHIELD, LOCKED = "er:weapon:1", "er:weapon:2", "er:weapon:3"
SPIN, OTHER, UNLISTED = "er:skill:103", "er:skill:1166", "er:skill:7"
ASH, SECOND = "er:gem:103", "er:gem:7"
_SCHEMA = """
CREATE TABLE entities(build_id, entity_id, entity_type, name_zh);
CREATE TABLE weapon_skill_relations(
    build_id, weapon_entity_id, skill_entity_id, binding_kind, is_primary, slot_role,
    is_default, is_replaceable, compatibility_category, resolution_status,
    gem_entity_ids_json, source_refs_json
);
"""


@contextmanager
def _mount(*, build="one", overlay=False, schema=_SCHEMA):
    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
        db.executescript(schema)
        repo = object.__new__(DetailReadOnlyRepository)
        repo._connection = db
        repo._current_manifest = {"active_build_id": build}
        repo._overlay_mode = overlay
        repo._conn_lock = threading.Lock()
        repo._conn_tls = threading.local()
        repo._serving_reads = None
        repo._extra_connections = []
        repo._closed = False
        repo.public_only = False
        yield repo, db


def _entities(db, build="one"):
    db.executemany("INSERT INTO entities VALUES(?,?,?,?)", [
        (build, entity, kind, "回旋斩")
        for entity, kind in ((SWORD, "weapon"), (SHIELD, "shield"), (LOCKED, "weapon"),
                             (SPIN, "skill"), (OTHER, "skill"), (UNLISTED, "skill"),
                             (ASH, "ash_of_war"), (SECOND, "ash_of_war"))
    ])


def _bind(db, owner=SWORD, skill=SPIN, *, gems=(), build="one", replaceable=True, source='[{"source_id":"row"}]'):
    native = not gems
    db.execute("INSERT INTO weapon_skill_relations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (
        build, owner, skill, "built_in" if native else "ash_compatible", int(native),
        "default_active" if native else "compatible_candidate", int(native), int(replaceable),
        "current_parameter_configuration", "resolved", json.dumps(gems), source,
    ))


def test_separate_default_and_compatible_hits_without_name_or_number_inference():
    with _mount() as (repo, db):
        _entities(db)
        _bind(db)
        _bind(db, gems=[ASH, SECOND, ASH])
        _bind(db, SHIELD, OTHER)
        _bind(db, SHIELD, SPIN, gems=[SECOND])
        _bind(db, LOCKED, SPIN, replaceable=False)
        db.execute("PRAGMA query_only=ON")
        native = SkillOwnerHit("default", SPIN, None)
        first = SkillOwnerHit("compatible", SPIN, ASH)
        second = SkillOwnerHit("compatible", SPIN, SECOND)
        assert repo.eligible_skill_owners([ASH]) == {SWORD: (first,)}
        assert repo.eligible_skill_owners([SECOND]) == {SWORD: (second,), SHIELD: (second,)}
        assert repo.eligible_skill_owners([SPIN], mode="default") == {SWORD: (native,), LOCKED: (native,)}
        assert repo.eligible_skill_owners([SPIN], mode="compatible") == {
            SWORD: (first, second), SHIELD: (second,),
        }
        assert repo.eligible_skill_owners([SPIN, ASH, SPIN]) == {
            SWORD: (native, first, second), SHIELD: (second,), LOCKED: (native,),
        }
        assert repo.eligible_skill_owners([OTHER]) == {SHIELD: (SkillOwnerHit("default", OTHER),)}
        assert repo.eligible_skill_owners([UNLISTED]) == {}
        assert repo.equipment_with_skill_bindings(mode="compatible") == {SWORD, SHIELD}
        assert repo.equipment_with_skill_bindings(mode="default", exclude=(SPIN,)) == {SHIELD}
        assert repo.eligible_weapon_ashes(SWORD) == {ASH, SECOND}
        assert repo.eligible_weapon_ashes(SHIELD) == {SECOND}
        assert repo.eligible_weapon_ashes(LOCKED) == frozenset()
        assert repo.eligible_weapon_ashes(ASH) == frozenset()


def test_default_only_is_not_proof_of_any_ash_or_compatibility():
    with _mount() as (repo, db):
        _entities(db)
        _bind(db)
        assert repo.eligible_skill_owners([SPIN], mode="compatible") is None
        assert repo.eligible_skill_owners([ASH]) is None
        assert repo.eligible_weapon_ashes(SWORD) is None
        assert repo.equipment_with_skill_bindings(mode="compatible") is None
        assert repo.eligible_skill_owners([OTHER], mode="default") == {}
        assert repo.eligible_skill_owners([ASH, SPIN]) == {SWORD: (SkillOwnerHit("default", SPIN),)}


def test_variant_defaults_large_batches_and_mounted_versions_stay_independent():
    with _mount() as (original, db), _mount(build="two") as (mod, other):
        _entities(db)
        _bind(db)
        db.execute("UPDATE weapon_skill_relations SET binding_kind='variant'")
        _entities(other, "two")
        _bind(other, SHIELD, build="two")
        targets = [f"er:skill:missing-{n}" for n in range(1_200)] + [SPIN]
        assert original.eligible_skill_owners(targets) == {SWORD: (SkillOwnerHit("default", SPIN),)}
        assert mod.eligible_skill_owners(targets) == {SHIELD: (SkillOwnerHit("default", SPIN),)}
        assert set(original.eligible_skill_owners([SPIN])) == {SWORD}


@pytest.mark.parametrize("schema", [
    "", "CREATE TABLE weapon_skill_relations(build_id,weapon_entity_id,skill_entity_id);", _SCHEMA,
])
def test_unavailable_or_legacy_schema_fails_closed(schema):
    with _mount(schema=schema) as (repo, _):
        assert repo.eligible_skill_owners([SPIN]) is None


@pytest.mark.parametrize("corrupt", [
    "is_default=1", "is_primary=1", "is_replaceable=0", "binding_kind='built_in'",
    "resolution_status='unresolved'", "compatibility_category=NULL", "gem_entity_ids_json='bad'",
    "gem_entity_ids_json='{}'", "gem_entity_ids_json='[null]'", "source_refs_json='bad'",
    "source_refs_json='[]'", "source_refs_json='[null]'", "source_refs_json='[{}]'",
    """source_refs_json='[{"source_id":"x","kind":"opinion"}]'""",
    """source_refs_json='[{"source_id":"x","reviewed":false}]'""",
    """source_refs_json='[{"source_id":"x","uses":["display"]}]'""",
    """source_refs_json='[{"source_id":"x"},{"i":"y","withdrawn":true}]'""",
])
def test_unproved_ash_relationship_is_not_a_hit(corrupt):
    with _mount() as (repo, db):
        _entities(db)
        _bind(db)
        _bind(db, skill=OTHER, gems=[ASH])
        db.execute(f"UPDATE weapon_skill_relations SET {corrupt} WHERE slot_role='compatible_candidate'")
        assert repo.eligible_skill_owners([SPIN]) == {SWORD: (SkillOwnerHit("default", SPIN),)}
        assert repo.eligible_skill_owners([OTHER]) == {}
        assert repo.eligible_skill_owners([ASH]) is None


def test_conflicting_or_dangling_endpoints_cannot_supply_an_explanation():
    with _mount() as (repo, db):
        _entities(db)
        _bind(db)
        _bind(db, SHIELD, OTHER)
        _bind(db, LOCKED, SPIN, replaceable=False)
        _bind(db, LOCKED, OTHER, gems=[SECOND])
        _bind(db, gems=[ASH, SECOND])
        _bind(db, SHIELD, OTHER, gems=[ASH])
        _bind(db, "er:weapon:unknown", SPIN)
        _bind(db, SECOND, SPIN)
        _bind(db, SHIELD, "er:skill:unknown", gems=[SECOND])
        _bind(db, SHIELD, SPIN, gems=["er:gem:missing", OTHER])
        assert repo.eligible_skill_owners([ASH]) == {}
        assert repo.eligible_skill_owners([SECOND]) == {SWORD: (SkillOwnerHit("compatible", SPIN, SECOND),)}
        assert set(repo.eligible_skill_owners([SPIN])) == {SWORD, LOCKED}


def test_one_read_per_mount_is_thread_safe_and_results_do_not_mutate_the_cache():
    with _mount() as (repo, db):
        _entities(db)
        _entities(db, "other")
        _bind(db)
        _bind(db, SHIELD, OTHER, build="other")
        db.commit()
        db.execute("PRAGMA query_only=ON")
        queries = []
        db.set_trace_callback(queries.append)
        repo.public_only = True
        assert repo.eligible_skill_owners([SPIN]) is None
        repo.public_only = False
        assert repo.eligible_skill_owners([]) == {}
        with pytest.raises(ValueError):
            repo.eligible_skill_owners([SPIN], mode="fuzzy")
        with pytest.raises(ValueError):
            repo.eligible_skill_owners(SPIN)
        assert not queries
        with ThreadPoolExecutor(max_workers=4) as workers:
            results = list(workers.map(lambda _: repo.eligible_skill_owners([SPIN]), range(16)))
        assert all(r == {SWORD: (SkillOwnerHit("default", SPIN),)} for r in results)
        assert sum("SELECT" in q.upper() for q in queries) == 2
        queries.clear()
        results[0].clear()
        assert repo.eligible_skill_owners([SPIN])
        assert repo.eligible_skill_owners([OTHER]) == {}
        assert not queries
        repo.close()
        assert repo._skill_owner_index is None
        with pytest.raises(RepositoryVersionError):
            repo.eligible_skill_owners([SPIN])


def test_overlay_only_reads_removals_overrides_and_local_relations_from_effective_views():
    with _mount(overlay=True, build="mod") as (repo, db):
        _entities(db, "base")
        _bind(db, SWORD, SPIN, build="base")
        _bind(db, SHIELD, SPIN, build="base")
        _bind(db, SHIELD, SPIN, build="base", gems=[ASH, SECOND])
        _bind(db, SWORD, OTHER, build="mod", source='[{"i":"compact"}]')
        db.executescript("""
            UPDATE weapon_skill_relations SET compatibility_category=NULL WHERE slot_role='default_active';
            CREATE TEMP VIEW entities AS
            SELECT 'mod' build_id,entity_id,entity_type FROM main.entities
            WHERE build_id='base' AND entity_id != 'er:gem:7';
            CREATE TEMP VIEW weapon_skill_relations AS
            SELECT 'mod' build_id,weapon_entity_id,skill_entity_id,binding_kind,is_primary,slot_role,
                   is_default,is_replaceable,compatibility_category,resolution_status,
                   gem_entity_ids_json,source_refs_json
            FROM main.weapon_skill_relations WHERE build_id='mod' OR weapon_entity_id='er:weapon:2';
            PRAGMA query_only=ON;
        """)
        assert repo.eligible_skill_owners([SPIN], mode="default") == {SHIELD: (SkillOwnerHit("default", SPIN),)}
        assert repo.eligible_skill_owners([OTHER]) == {SWORD: (SkillOwnerHit("default", OTHER),)}
        assert repo.eligible_skill_owners([ASH]) == {SHIELD: (SkillOwnerHit("compatible", SPIN, ASH),)}
        assert repo.eligible_skill_owners([SECOND]) == {}


def test_attached_database_is_never_a_fallback_for_missing_overlay_views():
    with _mount(overlay=True, schema="") as (repo, db):
        db.execute("ATTACH DATABASE ':memory:' AS base")
        db.executescript(_SCHEMA.replace("CREATE TABLE ", "CREATE TABLE base."))
        _entities(db)
        _bind(db)
        assert repo.eligible_skill_owners([SPIN]) is None


def test_overlay_view_missing_underlying_table_is_unavailable():
    with _mount(overlay=True) as (repo, db):
        db.execute("CREATE TEMP VIEW entities AS SELECT * FROM main.entities")
        db.execute("CREATE TEMP VIEW weapon_skill_relations AS SELECT * FROM main.obsolete")
        assert repo.eligible_skill_owners([SPIN]) is None


def test_contradictory_default_slots_do_not_authorize_compatible_ashes():
    with _mount() as (repo, db):
        _entities(db)
        _bind(db)
        _bind(db, skill=OTHER)
        _bind(db, gems=[ASH])
        assert repo.eligible_skill_owners([SPIN, OTHER, ASH]) is None
        assert repo.skill_bindings({SWORD}, incoming=False, compatible=True) is None


def test_link_lookup_reuses_confirmed_slots_in_both_directions():
    with _mount() as (repo, db):
        _entities(db)
        _bind(db)
        _bind(db, LOCKED, OTHER, replaceable=False)
        _bind(db, skill=OTHER, gems=[ASH, ASH, SECOND])
        _bind(db, LOCKED, SPIN, gems=[ASH])
        _bind(db, SHIELD, SPIN, source='[{"source_id":123}]')
        db.commit()
        db.execute("PRAGMA query_only=ON")
        queries = []
        db.set_trace_callback(queries.append)
        incoming = repo.skill_bindings({OTHER}, incoming=True, compatible=True)
        assert {row.hit.ash_id for row in incoming} == {ASH, SECOND}
        assert all(row.weapon_id == SWORD and row.replaceable for row in incoming)
        queries.clear()
        assert set(repo.skill_bindings({SWORD}, incoming=False, compatible=True)) == set(incoming)
        assert not repo.skill_bindings({LOCKED}, incoming=False, compatible=True)
        assert not repo.skill_bindings({SHIELD}, incoming=False, compatible=False)
        assert not repo.skill_bindings({ASH}, incoming=True, compatible=False)
        assert len(repo.skill_bindings({ASH}, incoming=True, compatible=True)) == 1
        fixed, = repo.skill_bindings({LOCKED}, incoming=False, compatible=False)
        assert fixed.hit.skill_id == OTHER and fixed.hit.ash_id is None and not fixed.replaceable
        assert not queries
        repo.public_only = True
        assert repo.skill_bindings({SWORD}, incoming=False, compatible=True) is None
        repo.public_only = False
        repo.is_mod_guide = True
        assert repo.skill_bindings({SWORD}, incoming=False, compatible=False) is None


def test_infusion_confirms_only_this_default_slot_and_never_authorizes_an_ash():
    with _mount() as (repo, db):
        _entities(db)
        _bind(db, SWORD, SPIN, replaceable=False)
        _bind(db, LOCKED, OTHER, replaceable=False)
        _bind(db, SHIELD, OTHER, replaceable=False)
        _bind(db, SWORD, OTHER, gems=[ASH])
        db.execute("CREATE TABLE detail_records(build_id, entity_id, detail_kind, computed_json, source_refs_json)")
        allowed = '{"inputs":{"infusion_enabled":true}}'
        refs = '[{"i":"detail"}]'
        db.executemany("INSERT INTO detail_records VALUES (?, ?, ?, ?, ?)", [
            ("one", SWORD, "weapon", allowed, refs),
            ("other", LOCKED, "weapon", allowed, refs),
            ("one", LOCKED, "weapon", allowed, '[{"i":"detail","withdrawn":true}]'),
            ("one", SHIELD, "shield", allowed, refs),
            ("one", SHIELD, "shield", '{"inputs":{"infusion_enabled":false}}', refs),
        ])
        db.execute("PRAGMA query_only=ON")
        bindings = repo.skill_bindings({SWORD, LOCKED, SHIELD}, incoming=False, compatible=False)
        assert {row.weapon_id for row in bindings if row.replaceable} == {SWORD}
        default, = repo.skill_bindings({SPIN}, incoming=True, compatible=False)
        assert default in bindings and default.replacement_basis == "infusion_enabled"
        assert repo.skill_bindings({ASH}, incoming=True, compatible=True) is None
        assert repo.skill_bindings({SWORD}, incoming=False, compatible=True) is None


def _views(db):
    db.execute("CREATE TEMP VIEW entities AS SELECT * FROM main.entities")
    db.execute("CREATE TEMP VIEW weapon_skill_relations AS SELECT * FROM main.weapon_skill_relations")


def _paired(db, *, default=None, candidate=None):
    _entities(db)
    standard = '[{"source_id":"local"}]'
    _bind(db, source=standard if default is None else default)
    _bind(db, skill=OTHER, gems=[ASH], source=standard if candidate is None else candidate)
    _bind(db, owner=SHIELD, skill=OTHER)
    _bind(db, owner=SHIELD, skill=SPIN, gems=[SECOND])


def _both_directions(repo, *, slot=True, ash=True):
    expected = {SWORD} if ash else set()
    assert set(repo.eligible_skill_owners([ASH], mode="compatible")) == expected
    assert {b.weapon_id for b in repo.skill_bindings({ASH}, incoming=True, compatible=True)} == expected
    assert {b.weapon_id for b in repo.skill_bindings({SWORD}, incoming=False, compatible=True)} == expected
    assert bool(repo.skill_bindings({SWORD}, incoming=False, compatible=False)) == slot
    assert bool(repo.eligible_weapon_ashes(SWORD)) == ash
    assert repo.equipment_with_skill_bindings(mode="compatible") == {SHIELD} | expected
    assert repo.eligible_weapon_ashes(SHIELD) == {SECOND}


@pytest.mark.parametrize("overlay", [False, True])
@pytest.mark.parametrize("role", ["default", "candidate"])
@pytest.mark.parametrize("damage", [
    {"revoked": True}, {"public_only": True}, {"display_allowed": False}, {"unknown": True},
    {"availability": "no_data"}, {"visibility": "public"}, {"uses": ["local", 1]},
    {"reviewed": 1}, {"revoked": 0}, {"weapon_entity_id": SHIELD}, {"skill_entity_id": UNLISTED},
    {"build_id": "other"}, {"source_id": "one", "i": "two"},
])
def test_a_second_denied_or_foreign_relation_source_cannot_survive_in_either_direction(overlay, role, damage):
    with _mount(overlay=overlay) as (repo, db):
        name = "i" if overlay else "source_id"
        refs = [{name: "a"}, {name: "b", **damage}]
        _paired(db, **{role: json.dumps(refs)})
        if overlay:
            _views(db)
        db.execute("PRAGMA query_only=ON")
        _both_directions(repo, slot=role != "default", ash=False)


@pytest.mark.parametrize("raw", [
    '[{"i":"a","revoked":true,"revoked":false}]',
    '[{"source_id":"a","withdrawn":true,"withdr\\u0061wn":false}]',
    '[{"i":"a","uses":[],"uses":["local"]}]',
    '[{"i":"a","value":NaN}]',
    '[{"source_id":"a","revision":" "}]',
])
def test_ambiguous_json_cannot_hide_denied_ash_sources(raw):
    with _mount() as (repo, db):
        _paired(db, candidate=raw)
        _both_directions(repo, ash=False)


def test_repeated_relation_evidence_is_decoded_once_and_rebound_to_each_exact_owner(monkeypatch):
    with _mount() as (repo, db):
        _entities(db)
        raw = '[{"source_id":"proof","weapon_entity_id":"er:weapon:1","availability":"partial"}]'
        for key in (SWORD, SHIELD, LOCKED):
            _bind(db, owner=key)
            _bind(db, owner=key, skill=OTHER, gems=[ASH], source=raw)
        db.commit()
        db.execute("PRAGMA query_only=ON")
        parsed = []
        decode = json.loads

        def count(value, *args, **kwargs):
            parsed.append(value)
            return decode(value, *args, **kwargs)

        monkeypatch.setattr(json, "loads", count)
        assert set(repo.eligible_skill_owners([ASH])) == {SWORD}
        assert repo.eligible_weapon_ashes(SHIELD) == frozenset()
        assert parsed.count(raw) == 1


@pytest.mark.parametrize("fault", ["revoked", "hidden_peer", "closed_guide", "old_build", "public_only"])
def test_index_rechecks_the_whole_release_between_reads_and_recovers(fault):
    with _mount() as (repo, db):
        _paired(db)
        db.commit()
        original = SkillOwnerIndex.for_repository(repo, None)
        assert original.ashes_for_weapon(SWORD) == {ASH}
        if fault == "revoked":
            repo._current_manifest["options"] = {"revoked": True}
        elif fault == "hidden_peer":
            repo._current_manifest["rag_baseline"] = {"display_allowed": False}
        elif fault == "closed_guide":
            repo.is_mod_guide = True
        elif fault == "old_build":
            repo._current_manifest["active_build_id"] = "old"
        else:
            repo.public_only = True
        denied = SkillOwnerIndex.for_repository(repo, original)
        assert denied.find({ASH}, "compatible") is None
        assert denied.ashes_for_weapon(SWORD) is None
        assert not denied.available
        assert denied.bindings({SWORD}, incoming=False, compatible=True) is None
        repo._current_manifest = {"active_build_id": "one"}
        repo.public_only = repo.is_mod_guide = False
        assert SkillOwnerIndex.for_repository(repo, denied) == original


@pytest.mark.parametrize("overlay", [False, True])
def test_repository_rechecks_permission_and_drops_transaction_slot_on_rollback(overlay):
    with _mount(overlay=overlay) as (repo, db):
        _paired(db)
        if overlay:
            _views(db)
        db.commit()
        _both_directions(repo)
        repo._current_manifest["options"] = {"revoked": True}
        assert repo.eligible_weapon_ashes(SWORD) is None
        assert repo.eligible_skill_owners([ASH]) is None
        assert repo.skill_bindings({SWORD}, incoming=False, compatible=True) is None
        del repo._current_manifest["options"]
        _both_directions(repo)

        db.execute("SAVEPOINT before_edit")
        db.execute("UPDATE main.weapon_skill_relations SET source_refs_json=? "
                   "WHERE weapon_entity_id=? AND slot_role='compatible_candidate'",
                   ('[{"i":"revoked","withdrawn":true}]', SWORD))
        _both_directions(repo, ash=False)
        assert repo._skill_owner_index is None
        db.execute("ROLLBACK TO before_edit")
        _both_directions(repo)
        assert db.in_transaction and repo._skill_owner_index is None
        db.execute("RELEASE before_edit")
        _both_directions(repo)
        assert repo._skill_owner_index is not None


@pytest.mark.parametrize("overlay", [False, True])
def test_revoking_and_rolling_back_a_binding_does_not_keep_either_cached_answer(overlay):
    with _mount(overlay=overlay) as (repo, db):
        _paired(db)
        if overlay:
            _views(db)
        db.commit()
        original = SkillOwnerIndex.for_repository(repo, None)
        assert original.ashes_for_weapon(SWORD) == {ASH}
        db.execute("UPDATE main.weapon_skill_relations SET source_refs_json=? "
                   "WHERE weapon_entity_id=? AND slot_role='compatible_candidate'",
                   ('[{"i":"revoked","withdrawn":true}]', SWORD))
        denied = SkillOwnerIndex.for_repository(repo, original)
        assert not denied.ashes_for_weapon(SWORD)
        assert not denied.find({ASH}, "compatible")
        db.rollback()
        assert SkillOwnerIndex.for_repository(repo, denied) == original


def test_withdrawal_during_relation_lookup_does_not_publish_a_partially_built_index():
    with _mount() as (repo, db):
        _paired(db)

        def change(sql):
            if "FROM main.weapon_skill_relations" in sql:
                repo._current_manifest["withdrawn"] = True

        db.set_trace_callback(change)
        denied = SkillOwnerIndex.for_repository(repo, None)
        assert denied.ashes_for_weapon(SWORD) is None
        db.set_trace_callback(None)
        del repo._current_manifest["withdrawn"]
        assert SkillOwnerIndex.for_repository(repo, denied).ashes_for_weapon(SWORD) == {ASH}


@pytest.mark.parametrize("overlay", [False, True])
@pytest.mark.parametrize("restoring", [False, True])
@pytest.mark.parametrize("query_only", [False, True])
def test_cached_binding_cannot_outlive_rollback_to_open_savepoint(overlay, restoring, query_only):
    with _mount(overlay=overlay) as (repo, db):
        allow, deny = '[{"i":"valid"}]', '[{"i":"valid","revoked":true}]'
        _paired(db, candidate=deny if restoring else allow)
        if overlay:
            _views(db)
        db.commit()
        db.execute("BEGIN")
        db.execute("SAVEPOINT proof")
        db.execute("UPDATE main.weapon_skill_relations SET source_refs_json=? "
                   "WHERE weapon_entity_id=? AND slot_role='compatible_candidate'",
                   (allow if restoring else deny, SWORD))
        if query_only:
            db.execute("PRAGMA query_only=ON")
        first = SkillOwnerIndex.for_repository(repo, None)
        changes = db.total_changes
        db.execute("ROLLBACK TO proof")
        assert db.in_transaction and changes == db.total_changes
        current = SkillOwnerIndex.for_repository(repo, first)
        assert (ASH in first.ashes_for_weapon(SWORD)) == restoring
        assert (ASH in current.ashes_for_weapon(SWORD)) != restoring
        assert (SWORD in current.find({ASH}, "compatible")) != restoring
        assert db.in_transaction
        db.execute("RELEASE proof")
        db.rollback()


def test_owner_index_refreshes_wal_changes_without_repeating_read_only_scans(tmp_path):
    path = tmp_path / "owners.sqlite"
    with _mount() as (repo, _), closing(sqlite3.connect(path)) as writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        writer.executescript(_SCHEMA)
        _paired(writer)
        writer.commit()
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as reader:
            reader.execute("PRAGMA query_only=ON")
            repo.database_path = path
            repo.verified_database_identity = file_identity(path)
            repo._connection = reader
            queries = []
            reader.set_trace_callback(queries.append)
            index = SkillOwnerIndex.for_repository(repo, None)
            for enabled in (True, False, True):
                assert (ASH in index.ashes_for_weapon(SWORD)) == enabled
                queries.clear()
                assert SkillOwnerIndex.for_repository(repo, index) is index
                assert not any("SELECT" in q.upper() for q in queries)
                writer.execute("UPDATE weapon_skill_relations SET source_refs_json=? WHERE weapon_entity_id=? "
                               "AND slot_role='compatible_candidate'", (json.dumps([{"i": "x", "withdrawn": enabled}]), SWORD))
                writer.commit()
                assert file_identity(path) == repo.verified_database_identity
                index = SkillOwnerIndex.for_repository(repo, index)
                assert sum("FROM main.weapon_skill_relations" in q for q in queries) == 1
            assert ASH not in index.ashes_for_weapon(SWORD)


@pytest.mark.parametrize("overlay", [False, True])
@pytest.mark.parametrize("damage", [
    "none", "foreign_version", "foreign_type", "pvp", "wrong_member", "wrong_table", "source_hidden",
    "source_version", "denied_inputs", "input_member", "outer_hidden", "duplicate", "visibility", "true_number",
])
def test_infusion_is_an_exact_current_local_detail_flag_never_a_replacement_edge(overlay, damage):
    with _mount(overlay=overlay) as (repo, db):
        _entities(db)
        _bind(db, SWORD, SPIN, replaceable=False)
        _bind(db, SWORD, OTHER, gems=[ASH])
        db.execute("""CREATE TABLE detail_records(build_id,entity_id,detail_kind,computed_json,
                       source_refs_json,context,game_version,visibility)""")
        repo._current_manifest["options"] = {"detail_game_version": "edition/param"}
        inputs = {"infusion_enabled": True, "parameter_configuration": "1"}
        doc = {"inputs": inputs}
        ref = {"source_id": "local_regulation", "table": "EquipParamWeapon", "record_id": "1"}
        if damage == "wrong_member":
            inputs["parameter_configuration"] = "2"
        elif damage == "wrong_table":
            ref["record_id"] = "2"
        elif damage == "source_hidden":
            ref["revoked"] = True
        elif damage == "source_version":
            ref["game_version"] = "other"
        elif damage == "denied_inputs":
            inputs["source_refs"] = [{"i": "x", "uses": ["public"]}]
        elif damage == "input_member":
            inputs["member_id"] = SHIELD
        elif damage == "outer_hidden":
            doc["withdrawn"] = True
        elif damage == "true_number":
            inputs["infusion_enabled"] = 1
        raw = json.dumps(doc)
        if damage == "duplicate":
            raw = raw[:-1] + ',"inputs":{"infusion_enabled":false}}'
        db.execute("INSERT INTO detail_records VALUES(?,?,?,?,?,?,?,?)", (
            "one", SWORD, "shield" if damage == "foreign_type" else "weapon", raw, json.dumps([ref]),
            "pvp" if damage == "pvp" else "shared", "old" if damage == "foreign_version" else "edition/param",
            "public" if damage == "visibility" else "local_only",
        ))
        if overlay:
            _views(db)
            db.execute("CREATE TEMP VIEW detail_records AS SELECT * FROM main.detail_records")
        db.commit()
        db.execute("PRAGMA query_only=ON")
        owner = SkillOwnerIndex.for_repository(repo, None)
        assert owner.ashes_for_weapon(SWORD) is None
        slot, = owner.bindings({SWORD}, incoming=False, compatible=False)
        assert slot.replaceable == (damage == "none")
        assert slot.replacement_basis == ("infusion_enabled" if damage == "none" else "slot")


@pytest.mark.parametrize("kind", ["convergence", "full", "compact"])
@pytest.mark.parametrize("damage", ["none", "wrong_weapon", "wrong_target", "mixed", "id_disagrees"])
def test_mod_relation_parameters_follow_declared_ids_in_both_directions(kind, damage):
    with _mount(overlay=kind == "compact") as (repo, db):
        prefix = "convergence" if kind == "convergence" else "the-hollow-throne"

        def proof(table, number):
            source = f"{prefix}:{table}:{number}"
            if kind == "convergence":
                return {"source_id": source, "game_version": "convergence-3"}
            if kind == "compact":
                return {"i": source, "t": table, "r": [number]}
            return {"source_id": source, "table": table, "record_ids": [number]}

        first = proof("EquipParamWeapon", "2" if damage == "wrong_weapon" else "1")
        if damage == "id_disagrees":
            first["record_id"] = "99"
        if damage == "mixed":
            first["dataset"] = "other"
        table = "SwordArtsParam" if kind == "convergence" else "EquipParamGem"
        target = proof(table, "77" if damage == "wrong_target" else "103")
        role = "default" if kind == "convergence" else "candidate"
        _paired(db, **{role: json.dumps([first, target])})
        if kind == "compact":
            _views(db)
        _both_directions(repo, slot=kind != "convergence" or damage == "none", ash=damage == "none")


@pytest.mark.parametrize("damage", [
    "missing_identity", "base_release", "base_revoked", "defaults_revoked", "defaults_kind", "defaults_version",
])
def test_compact_source_cannot_outlive_the_verified_overlay_or_its_defaults(damage, tmp_path):
    with _mount(overlay=True) as (repo, db):
        _paired(db, candidate='[{"i":"the-hollow-throne:EquipParamGem:103","t":"EquipParamGem","r":["103"]}]')
        _views(db)
        db.commit()
        db.execute("ATTACH DATABASE ':memory:' AS base")
        db.execute("PRAGMA query_only=ON")
        main = tmp_path / "main"
        base = tmp_path / "base"
        main.write_bytes(b"overlay")
        base.write_bytes(b"baseline")
        repo.database_path = main
        repo.verified_database_identity = file_identity(main)
        release = dict(build_id="base", database_sha256="base-sha", release={"dataset": "eldenring"})
        repo._current_manifest.update(overlay_base=release, database_sha256="test",
                                      options={"detail_game_version": "edition/param"})
        defaults = {"kind": "fact", "dataset": "the-hollow-throne", "game_version": "edition/param"}
        repo._overlay_source_defaults = defaults
        repo._overlay_base_info = dict(release, database_path=base, database_identity=file_identity(base),
                                       source_defaults=defaults)
        index = SkillOwnerIndex.for_repository(repo, None)
        assert index.ashes_for_weapon(SWORD) == {ASH}
        if damage == "missing_identity":
            repo.verified_database_identity = None
        elif damage == "base_release":
            release["release"] = {"dataset": "other"}
        elif damage == "base_revoked":
            repo._overlay_base_info["withdrawn"] = True
        elif damage == "defaults_revoked":
            defaults["revoked"] = True
        elif damage == "defaults_kind":
            defaults["kind"] = "opinion"
        else:
            defaults["game_version"] = "old"
        assert SkillOwnerIndex.for_repository(repo, index).ashes_for_weapon(SWORD) is None


@pytest.mark.parametrize("version", ["convergence-3", "convergence-3/param", "convergence-2"])
def test_relation_release_without_regulation_suffix_still_binds_to_its_own_dataset(version):
    with _mount() as (repo, db):
        repo._current_manifest["options"] = {"detail_game_version": "convergence-3/param"}
        refs = [{"source_id": "convergence:EquipParamWeapon:1", "game_version": version},
                {"source_id": "convergence:SwordArtsParam:103", "game_version": version}]
        _paired(db, default=json.dumps(refs))
        index = SkillOwnerIndex.for_repository(repo, None)
        assert bool(index.ashes_for_weapon(SWORD)) == (version != "convergence-2")

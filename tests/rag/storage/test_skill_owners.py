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
from elden_rag.storage.skill_owners import SkillOwnerHit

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

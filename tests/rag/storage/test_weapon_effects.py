"""Synthetic parameter files and actual matrix selection, without a running app."""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import json
import sqlite3
from unittest.mock import patch
from xml.etree import ElementTree as ET

import pytest

from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.storage import weapon_effects as effects
from elden_rag.storage.detail_repository import DetailReadOnlyRepository


pytestmark = pytest.mark.synthetic_contract
PRIMARY, MEMBER = "er:weapon:10000", "er:weapon:20000"
MEMBERS = (PRIMARY, MEMBER)


def _row(parameter: int, reinforcement: int, affinity: str = "heavy", level: int = 12) -> dict:
    return {
        "upgrade_level": level, "affinity": affinity, "attack_power": {"physical": 100},
        "source_refs": [
            {"source_id": "local_regulation", "visibility": "local_only", "table": table,
             "revision": effects._REVISIONS[table], "record_id": str(key), "game_version": "1.17.1",
             "captured_at": "2026-01-01", "extractor_version": "synthetic"}
            for table, key in (("EquipParamWeapon", parameter), ("ReinforceParamWeapon", reinforcement))
        ],
    }


def _insert(repo, member, row):
    computed = {"equipment": {"schema_version": EQUIPMENT_PROJECTION_VERSION, "rows": [row]}}
    repo._connection.execute(
        "INSERT INTO detail_records VALUES ('detail',?,'1.17.1','shared','weapon',NULL,NULL,'local_only',?)",
        (member, json.dumps(computed)),
    )


@pytest.fixture
def mount(tmp_path, monkeypatch):
    path = tmp_path / "detail.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE sources(build_id,source_key,source_id,kind,path,revision,captured_at,game_version,
                                 license,usage_restrictions,dataset);
            CREATE TABLE detail_records(build_id,entity_id,game_version,context,detail_kind,
                                        affinity,upgrade_level,visibility,computed_json);
        """)
        source = dict(source_id="local_regulation", kind="fact", path="synthetic", revision="test",
                      captured_at="2026-01-01", game_version="1.17.1", license="test", usage_restrictions="local")
        key = effects.sha256_text(effects.canonical_json(source))
        db.execute("INSERT INTO sources VALUES ('detail',?,?,?,?,?,?,?,?,?,NULL)", (key, *source.values()))
        monkeypatch.setattr(effects, "_SOURCE_KEY", key)
        monkeypatch.setattr(effects, "_DETAIL", ("detail", "test"))
        monkeypatch.setattr(effects, "_RAG", ("rag", "test"))
        repo = object.__new__(DetailReadOnlyRepository)
        repo._connection = db
        repo.database_path = path
        repo._closed = repo.public_only = repo.is_mod_guide = repo._overlay_mode = False
        repo._current_manifest = {
            "active_build_id": "detail", "database_sha256": "test", "options": {"detail_game_version": "1.17.1"},
            "rag_baseline": {"build_id": "rag", "database_sha256": "test"},
        }

        def create(*, changes=None, omit_field=None, omit_standard=False):
            xml = ET.Element("param")
            fields = ET.SubElement(xml, "fields")
            for name, kind in {**effects._FIELDS, **effects._MOTION}.items():
                if name != omit_field:
                    default = "1" if name in ("bothHandEquipable", "rightHandEquipable", "isEnhance") else "0"
                    ET.SubElement(fields, "field", name=name, type=kind, defaultValue=default)
            rows = ET.SubElement(xml, "rows")
            ET.SubElement(rows, "row", id="10000")
            if not omit_standard:
                ET.SubElement(rows, "row", id="20000", isDualBlade="1", behaviorVariationId="7")
            heavy = ET.SubElement(rows, "row", id="20100", isEnhance="0", isDualBlade="1", enableMagic="1",
                                  enableMiracle="1", bothHandEquipable="0", rightHandEquipable="0",
                                  reinforceTypeId="6000", swordArtsParamId="42", behaviorVariationId="7")
            heavy.attrib.update(changes or {})
            weapons = tmp_path / effects._WEAPONS
            weapons.parent.mkdir(parents=True, exist_ok=True)
            weapons.write_bytes(ET.tostring(xml))
            revisions = {**effects._REVISIONS, "EquipParamWeapon": "sha256:" + sha256(weapons.read_bytes()).hexdigest()}
            monkeypatch.setattr(effects, "_REVISIONS", revisions)
            tables = [{"name": name, "sha256": rev[7:], "rows": len(rows), "path": effects._WEAPONS}
                      for name, rev in revisions.items()]
            manifest = tmp_path / effects._MANIFEST
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text(json.dumps({"canonical_source": {"regulation_version_code": 11711000},
                                            "tables": tables}), encoding="utf8")
            monkeypatch.setattr(effects, "_MANIFEST_SHA", sha256(manifest.read_bytes()).hexdigest())
            _insert(repo, PRIMARY, _row(10000, 0, "standard", 0))
            _insert(repo, MEMBER, _row(20100, 6012))
            db.commit()
            repo.verified_database_identity = effects.file_identity(path)
            return effects.WeaponEffectReader(tmp_path), repo

        yield create


def _read(reader, repo):
    return reader.read(repo, MEMBERS, affinity="heavy", level=12)


def test_reads_exact_member_and_defaults_once(mount):
    reader, repo = mount()
    with patch.object(effects, "_index", wraps=effects._index) as load:
        first = reader.read(repo, MEMBERS, affinity="standard", level=0)
        selected = _read(reader, repo)
        assert load.call_count == 1
    assert first is not None and first.enhance and first.two_hand and first.right_hand and first.skill_id == 0
    assert selected == effects.WeaponEffectPoint(
        member_id=MEMBER, parameter_id="20100", revision=effects._REVISIONS["EquipParamWeapon"],
        enhance=False, paired=True, two_hand=False, sorcery=True, incantation=True,
        skill_id=42, right_hand=False, same_motion=True, affinity="heavy", upgrade_level=12,
    )
    assert reader.read(repo, (PRIMARY,), affinity="heavy", level=12) is None
    assert reader.read(repo, (MEMBER, MEMBER), affinity="heavy", level=12) is None
    assert reader.read(repo, (MEMBER, "er:goods:2"), affinity="heavy", level=12) is None
    assert reader.read(repo, MEMBERS, affinity="standard", level=False) is None
    assert reader.read(repo, MEMBERS, affinity="heavy", level=11) is None
    _insert(repo, MEMBER, _row(20100, 6012))
    assert _read(reader, repo) is None


@pytest.mark.parametrize("options", [
    {"changes": {name: "0" if name == "isDualBlade" else "5"}}
    for name in (*effects._MOTION, "isDualBlade")
] + [{"omit_field": "wepmotionBothHandId"}, {"omit_standard": True}])
def test_incomplete_or_different_motion_keeps_other_evidence(mount, options):
    result = _read(*mount(**options))
    assert result is not None and not result.same_motion and not result.enhance and result.skill_id == 42


@pytest.mark.parametrize("value", ["true", "2", "0.1", ""])
def test_rejects_ambiguous_flags(mount, value):
    assert _read(*mount(changes={"isEnhance": value})) is None


@pytest.mark.parametrize("relative", [effects._MANIFEST, effects._WEAPONS])
def test_changed_or_missing_input_never_reuses_warm_rows(mount, tmp_path, relative):
    reader, repo = mount()
    assert _read(reader, repo) is not None
    path = tmp_path / relative
    path.write_bytes(path.read_bytes() + b" ")
    assert _read(reader, repo) is None
    path.unlink()
    assert _read(reader, repo) is None


def test_requires_local_version_identity_and_registered_terms_after_cache_hit(mount):
    reader, repo = mount()
    assert _read(reader, repo) is not None
    repo.public_only = True
    assert _read(reader, repo) is None
    repo.public_only = False
    repo._current_manifest["options"]["detail_game_version"] = "1.10"
    assert _read(reader, repo) is None
    repo._current_manifest["options"]["detail_game_version"] = "1.17.1"
    repo.verified_database_identity = None
    assert _read(reader, repo) is None
    repo.verified_database_identity = effects.file_identity(repo.database_path)
    assert _read(reader, repo) is not None
    repo._connection.execute("UPDATE sources SET usage_restrictions='revoked'")
    assert _read(reader, repo) is None


def test_rejects_different_member_wrong_reinforcement_and_stale_revisions(mount):
    reader, repo = mount()
    assert _read(reader, repo) is not None
    for parameter, rate, stale in [(10000, 6012, None), (20100, 12, None), (20100, 6012, 0), (20100, 6012, 1)]:
        repo._connection.execute("DELETE FROM detail_records")
        row = _row(parameter, rate)
        if stale is not None:
            row["source_refs"][stale]["revision"] = "sha256:" + "a" * 64
        _insert(repo, MEMBER, row)
        assert _read(reader, repo) is None


def test_every_reference_must_match_the_original_game_and_table(mount):
    reader, repo = mount()
    row = _row(20100, 6012)
    effect = {**row["source_refs"][0], "table": "SpEffectParam", "revision": effects._REVISIONS["SpEffectParam"]}
    row["source_refs"].append(effect)
    for change in ({}, {"game_version": "1.16"}, {"revision": effects._REVISIONS["EquipParamWeapon"]}):
        repo._connection.execute("DELETE FROM detail_records")
        row["source_refs"][-1] = {**effect, **change}
        _insert(repo, MEMBER, row)
        assert (_read(reader, repo) is None) == bool(change)


def _heavy_zero():
    return _row(20100, 6000, "heavy", 0)


def test_reverse_matches_forward_per_member_including_non_right_hand_variants(mount):
    reader, repo = mount(changes={"isEnhance": "1"})
    _insert(repo, MEMBER, _row(20000, 0, "standard", 0))
    _insert(repo, MEMBER, _heavy_zero())
    expected = tuple(reader.read(repo, (member,), affinity=affinity, level=0)
                     for member, affinity in ((PRIMARY, "standard"), (MEMBER, "standard"), (MEMBER, "heavy")))
    with patch.object(effects, "read_matrix_sources", side_effect=AssertionError("no per-member scans")):
        result = reader.enchantable(repo, MEMBERS)
    assert result == expected
    assert result[-1].affinity == "heavy" and result[-1].parameter_id == "20100"
    assert result[-1].right_hand is False and result[-1].same_motion
    assert all(p.enhance and p.revision == reader.weapon_revision for p in result)


def test_reverse_distinguishes_proven_empty_from_missing_or_ambiguous(mount):
    reader, repo = mount()
    assert reader.enchantable(repo, MEMBERS) is None  # Only +12 exists on the second member.
    _insert(repo, MEMBER, _heavy_zero())
    assert reader.enchantable(repo, (MEMBER,)) == ()
    result = reader.enchantable(repo, MEMBERS)
    assert result and [p.member_id for p in result] == [PRIMARY]
    assert reader.enchantable(repo, (MEMBER, "er:weapon:99999")) is None
    assert reader.enchantable(repo, (MEMBER, MEMBER)) is None
    _insert(repo, MEMBER, _heavy_zero())
    assert reader.enchantable(repo, MEMBERS) is None


@pytest.mark.parametrize("problem", ["owner", "parameter", "level", "revision", "source", "series", "duplicate"])
def test_reverse_rejects_unproven_coordinates_or_conflicting_higher_levels(mount, problem):
    reader, repo = mount(changes={"isEnhance": "1"})
    row = _heavy_zero()
    if problem == "owner":
        row["entity_id"] = PRIMARY
    if problem == "parameter":
        row["source_refs"][0]["record_id"] = "20000"
    if problem == "level":
        row["source_refs"][1]["record_id"] = "6001"
    if problem == "revision":
        row["source_refs"][0]["revision"] = "sha256:" + "a" * 64
    if problem == "source":
        row["source_refs"][1]["source_id"] = "unreviewed"
    if problem == "series":
        _insert(repo, MEMBER, _row(20100, 7011, level=11))
    if problem == "duplicate":
        _insert(repo, MEMBER, _heavy_zero())
    _insert(repo, MEMBER, row)
    assert reader.read(repo, (MEMBER,), affinity="heavy", level=0) is None
    assert reader.enchantable(repo, MEMBERS) is None


def test_reverse_checks_reordered_higher_level_sources_against_the_same_track(mount):
    reader, repo = mount(changes={"isEnhance": "1"})
    _insert(repo, MEMBER, _heavy_zero())
    level = _row(20100, 6001, level=1)
    level["source_refs"].reverse()
    _insert(repo, MEMBER, level)
    assert reader.enchantable(repo, (MEMBER,)) == (reader.read(repo, (MEMBER,), affinity="heavy", level=0),)
    stale = _row(20100, 6002, level=2)
    stale["source_refs"][1]["revision"] = "sha256:" + "a" * 64
    _insert(repo, MEMBER, stale)
    assert reader.read(repo, (MEMBER,), affinity="heavy", level=0) is None
    assert reader.enchantable(repo, (MEMBER,)) is None


def test_reverse_cache_never_reads_matrix_on_hit_and_expires_on_identity_changes(mount):
    reader, repo = mount()
    _insert(repo, MEMBER, _heavy_zero())
    repo._connection.commit()
    repo.verified_database_identity = effects.file_identity(repo.database_path)
    result = reader.enchantable(repo, MEMBERS)
    assert result
    with patch.object(effects, "iter_weapon_bases", side_effect=AssertionError("unexpected rescan")):
        assert reader.enchantable(repo, MEMBERS) is result
        repo._closed = True
        assert reader.enchantable(repo, MEMBERS) is None
    repo._closed = False
    assert reader.enchantable(repo, MEMBERS) == result
    repo.verified_database_identity = None
    assert reader.enchantable(repo, MEMBERS) is None
    repo.verified_database_identity = effects.file_identity(repo.database_path)
    assert reader.enchantable(repo, MEMBERS) == result
    repo._current_manifest["options"]["detail_game_version"] = "1.16"
    assert reader.enchantable(repo, MEMBERS) is None
    repo._current_manifest["options"]["detail_game_version"] = "1.17.1"
    assert reader.enchantable(repo, MEMBERS) == result
    repo._connection.execute("UPDATE sources SET usage_restrictions='revoked'")
    assert reader.enchantable(repo, MEMBERS) is None


@pytest.mark.parametrize("source", [effects._MANIFEST, effects._WEAPONS])
def test_reverse_cache_requires_the_original_files_even_for_empty_results(mount, tmp_path, source):
    reader, repo = mount()
    _insert(repo, MEMBER, _heavy_zero())
    assert reader.enchantable(repo, (MEMBER,)) == ()
    path = tmp_path / source
    path.write_bytes(path.read_bytes() + b" ")
    assert reader.enchantable(repo, (MEMBER,)) is None
    path.unlink()
    assert reader.enchantable(repo, (MEMBER,)) is None


@pytest.mark.parametrize("invalid", [
    {"revoked": True}, {"member_id": PRIMARY}, {"detail_kind": "shield"}, {"equipment_type": "ammo"},
    {"not_applicable_fields": ["affinity"]}, {"not_applicable_fields": ["upgrade_level"]},
])
def test_reverse_requires_the_same_local_member_and_axes_as_the_forward_read(mount, invalid):
    reader, repo = mount(changes={"isEnhance": "1"})
    _insert(repo, MEMBER, {**_heavy_zero(), **invalid})
    assert reader.read(repo, (MEMBER,), affinity="heavy", level=0) is None
    assert reader.enchantable(repo, (MEMBER,)) is None


def test_reverse_does_not_keep_uncommitted_evidence_after_rollback(mount):
    reader, repo = mount(changes={"isEnhance": "1"})
    _insert(repo, MEMBER, _heavy_zero())
    assert reader.enchantable(repo, (MEMBER,))
    changes = repo._connection.total_changes
    repo._connection.rollback()
    assert repo._connection.total_changes == changes
    assert reader.enchantable(repo, (MEMBER,)) is None


@pytest.mark.parametrize("damage", ["outer", "equipment", "duplicate", "escaped", "not_json", "overlay"])
def test_reverse_and_forward_reject_ambiguous_or_withdrawn_base_documents(mount, damage):
    reader, repo = mount(changes={"isEnhance": "1"})
    _insert(repo, MEMBER, _heavy_zero())
    assert reader.enchantable(repo, (MEMBER,))
    body = {"equipment": {"schema_version": EQUIPMENT_PROJECTION_VERSION, "rows": [_heavy_zero()]}}
    if damage == "outer":
        body["withdrawn"] = True
    elif damage == "equipment":
        body["equipment"]["reviewed"] = False
    elif damage == "overlay":
        body["equipment"]["_ov_patch"] = {}
    raw = json.dumps(body)
    if damage == "duplicate":
        raw = raw.replace('"rows":', '"rows": [], "rows":')
    elif damage == "escaped":
        raw = raw.replace('"visibility":', r'"\u0076isibility": "public_only", "visibility":', 1)
    elif damage == "not_json":
        raw = raw.replace('"physical": 100', '"physical": NaN')
    repo._connection.execute("UPDATE detail_records SET computed_json=? WHERE entity_id=? "
                             "AND json_extract(computed_json,'$.equipment.rows[0].upgrade_level')=0", (raw, MEMBER))
    assert reader.read(repo, (MEMBER,), affinity="heavy", level=0) is None
    assert reader.enchantable(repo, (MEMBER,)) is None


def test_reverse_revalidates_revisions_before_reusing_a_warm_match(mount, monkeypatch):
    reader, repo = mount(changes={"isEnhance": "1"})
    _insert(repo, MEMBER, _heavy_zero())
    assert reader.enchantable(repo, (MEMBER,))
    with monkeypatch.context() as change:
        change.setitem(effects._REVISIONS, "EquipParamWeapon", "sha256:" + "e" * 64)
        assert reader.read(repo, (MEMBER,), affinity="heavy", level=0) is None
        assert reader.enchantable(repo, (MEMBER,)) is None
    assert reader.enchantable(repo, (MEMBER,))


def test_reverse_invalidates_when_another_connection_withdraws_a_record_in_the_wal(mount):
    reader, repo = mount(changes={"isEnhance": "1"})
    db = repo._connection
    assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    _insert(repo, MEMBER, _heavy_zero())
    db.commit()
    repo.verified_database_identity = effects.file_identity(repo.database_path)
    db.execute("PRAGMA query_only=ON")
    assert reader.enchantable(repo, (MEMBER,))
    old_version = db.execute("PRAGMA data_version").fetchone()[0]
    old_changes = db.total_changes
    with closing(sqlite3.connect(repo.database_path)) as writer:
        with writer:
            writer.execute("UPDATE detail_records SET computed_json=json_set(computed_json,'$.withdrawn',1) "
                           "WHERE entity_id=?", (MEMBER,))
        assert effects.file_identity(repo.database_path) == repo.verified_database_identity
        assert db.total_changes == old_changes and db.execute("PRAGMA data_version").fetchone()[0] != old_version
        assert reader.enchantable(repo, (MEMBER,)) is None
        with writer:
            writer.execute("UPDATE detail_records SET computed_json=json_remove(computed_json,'$.withdrawn') "
                           "WHERE entity_id=?", (MEMBER,))
        assert reader.enchantable(repo, (MEMBER,))


def test_padded_member_cannot_borrow_a_canonical_weapon_row_in_either_direction(mount):
    reader, repo = mount(changes={"isEnhance": "1"})
    alias = "er:weapon:020000"
    _insert(repo, alias, _heavy_zero())
    assert reader.read(repo, (alias,), affinity="heavy", level=0) is None
    assert reader.enchantable(repo, (alias,)) is None
    _insert(repo, MEMBER, _heavy_zero())
    point = reader.read(repo, (MEMBER,), affinity="heavy", level=0)
    assert point is not None and point.member_id == MEMBER
    assert reader.enchantable(repo, (MEMBER,)) == (point,)


@pytest.mark.parametrize("change", ["permit", "peer", "parameter_file"])
def test_warm_reverse_rechecks_permission_and_identity_after_parameter_lookup(mount, change):
    reader, repo = mount()
    _insert(repo, MEMBER, _heavy_zero())
    first = reader.enchantable(repo, MEMBERS)
    assert first
    original = reader._table
    path = reader._files[-1]
    data = path.read_bytes()

    def withdraw():
        table = original()
        if change == "permit":
            repo.public_only = True
        elif change == "peer":
            repo._current_manifest["rag_baseline"]["revoked"] = True
        else:
            path.write_bytes(data + b" ")
        return table

    with patch.object(reader, "_table", side_effect=withdraw):
        assert reader.enchantable(repo, MEMBERS) is None
        assert reader._reverse is None
    repo.public_only = False
    repo._current_manifest["rag_baseline"].pop("revoked", None)
    if change == "parameter_file":
        path.write_bytes(data)
    assert reader.enchantable(repo, MEMBERS) == first


@pytest.mark.parametrize("change", ["parameter", "affinity", "level", "unknown_source", "ok"])
def test_smithing_rejects_a_rate_from_a_different_branch(change):
    from elden_rag.storage.weapon_matrix import MatrixPoint
    from elden_rag.storage.weapon_smithing import _schedule

    def point(level, parameter, rate):
        sources = (
            ("EquipParamWeapon", parameter, effects._REVISIONS["EquipParamWeapon"]),
            ("ReinforceParamWeapon", rate, effects._REVISIONS["ReinforceParamWeapon"]),
        )
        if change == "unknown_source":
            sources += (("OtherTable", "1", None),)
        affinity = "standard" if change == "affinity" and level else "heavy"
        return MatrixPoint(MEMBER, affinity, level, "recorded", {}, sources)

    material = {f"{name}{i:02}": "-1" for name in ("itemNum", "materialId") for i in range(2, 7)}
    material.update(materialCate01="4", itemNum01="2", materialId01="10100")
    weapon = dict(originEquipWep="20000", reinforceTypeId="6000", materialSetId="0", reinforcePrice="100")
    rates = {str(i): {"materialSetId": "1", "reinforcePriceRate": "2"} for i in (0, 1, 6000, 6001)}
    tables = {
        "EquipParamWeapon": {"20100": weapon, "20000": {**weapon, "reinforceTypeId": "0"}},
        "ReinforceParamWeapon": rates, "EquipMtrlSetParam": {"1": material},
    }
    target = point(True if change == "level" else 1, "20100", "6001")
    if change in ("parameter", "affinity"):
        target = point(1, "20000", "1")
    costs = _schedule((point(0, "20100", "6000"), target), tables)
    if change == "ok":
        only, = costs
        assert only.runes == 200 and only.quantity == 2
    else:
        assert costs is None


@pytest.mark.parametrize("enhance", ["0", "1"])
def test_rollback_to_savepoint_removes_transient_reverse_base_even_for_an_empty_result(mount, enhance):
    reader, repo = mount(changes={"isEnhance": enhance})
    db = repo._connection
    db.execute("BEGIN")
    db.execute("SAVEPOINT proof")
    _insert(repo, MEMBER, _heavy_zero())
    result = reader.enchantable(repo, (MEMBER,))
    assert result is not None and bool(result) == (enhance == "1")
    db.execute("ROLLBACK TO proof")
    assert reader.read(repo, (MEMBER,), affinity="heavy", level=0) is None
    assert reader.enchantable(repo, (MEMBER,)) is None
    assert db.in_transaction

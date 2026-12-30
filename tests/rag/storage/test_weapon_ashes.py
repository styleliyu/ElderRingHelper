"""Signed synthetic vanilla inputs and the actual skill-owner and matrix readers."""
from __future__ import annotations

from copy import copy
from dataclasses import replace
from hashlib import sha256
import json
from threading import Lock
from unittest.mock import patch
from xml.etree import ElementTree as ET

import pytest

from elden_rag.storage import weapon_ashes as ashes, weapon_effects as effects
from elden_rag.storage.shield_ashes import ShieldAshReader
from tests.rag.storage import test_weapon_effects as base


pytestmark = pytest.mark.synthetic_contract
mount = base.mount
OWNER = "er:weapon:30000"
FIRE = ("er:gem:51", "er:skill:900")
SPECIAL = ("er:gem:88", "er:skill:14")


def _bind(repo, monkeypatch):
    db = repo._connection
    repo._conn_lock = Lock()
    repo._skill_owner_index = None
    db.executescript("""
        CREATE TABLE entities(build_id,entity_id,entity_type);
        CREATE TABLE weapon_skill_relations(
            build_id,weapon_entity_id,skill_entity_id,binding_kind,slot_role,is_primary,is_default,
            is_replaceable,compatibility_category,resolution_status,gem_entity_ids_json,source_refs_json);
    """)
    source = dict(source_id="local_regulation", kind="fact", path="fixture", revision="synthetic",
                  captured_at="2026-01-01", game_version="fixture", license="test", usage_restrictions="local")
    key = effects.sha256_text(effects.canonical_json(source))
    db.execute("INSERT INTO sources VALUES ('detail',?,?,?,?,?,?,?,?,?,NULL)", (key, *source.values()))
    monkeypatch.setattr(ashes, "_EDGE_SOURCE", key)
    db.execute("INSERT INTO entities VALUES ('detail',?,'weapon')", (OWNER,))
    edges = []
    for gem, skill in ((None, "er:skill:42"), FIRE, SPECIAL):
        db.execute("INSERT INTO entities VALUES ('detail',?,'skill')", (skill,))
        if gem:
            db.execute("INSERT INTO entities VALUES ('detail',?,'ash_of_war')", (gem,))
        edge = (OWNER, skill, "ash_compatible" if gem else "built_in",
                "compatible_candidate" if gem else "default_active", int(not gem), int(not gem),
                1, "sword", "resolved", json.dumps([gem] if gem else []))
        edges.append(edge)
        db.execute("INSERT INTO weapon_skill_relations VALUES ('detail',?,?,?,?,?,?,?,?,?,?,?)",
                   (*edge, effects.canonical_json([source])))
    monkeypatch.setattr(ashes, "_EDGES_SHA", effects.sha256_text(effects.canonical_json(sorted(edges))))


@pytest.fixture
def setup_ashes(mount, tmp_path, monkeypatch):
    def create(*, weapon=None, branch=None, gem=None, omit=None):
        reader, repo = mount()
        _bind(repo, monkeypatch)
        weapons = tmp_path / effects._WEAPONS
        xml = ET.parse(weapons).getroot()
        for name, kind in ashes.WEAPON_FIELDS.items():
            ET.SubElement(xml.find("fields"), "field", name=name, type=kind, defaultValue="0")
        rows = xml.find("rows")
        for i in range(len(effects.AFFINITIES)):
            row = ET.SubElement(rows, "row", id=str(30000 + i * 100), originEquipWep="30000",
                                gemMountType="2", wepType="5", swordArtsParamId="42")
            row.attrib.update(weapon or {})
            if i == 1:
                row.attrib.update(branch or {})
        # Another row can share the same origin without being a matrix branch.
        ET.SubElement(rows, "row", id="990000", originEquipWep="30000", swordArtsParamId="8")
        weapons.write_bytes(ET.tostring(xml))
        digest = sha256(weapons.read_bytes()).hexdigest()
        monkeypatch.setitem(effects._REVISIONS, "EquipParamWeapon", "sha256:" + digest)

        gems = tmp_path / ashes.GEM_FILE
        xml = ET.Element("param")
        fields = ET.SubElement(xml, "fields")
        for name, kind in ashes._GEM_FIELDS.items():
            if name != omit:
                ET.SubElement(fields, "field", name=name, type=kind,
                              defaultValue="1" if name == "configurableWepAttr00" else "0")
        entries = ET.SubElement(xml, "rows")
        fire = ET.SubElement(entries, "row", id="51", swordArtsParamId="900", defaultWepAttr="4",
                             configurableWepAttr04="1", configurableWepAttr05="1")
        fire.attrib.update(gem or {})
        ET.SubElement(entries, "row", id="88", swordArtsParamId="14", isSpecialSwordArt="1",
                      configurableWepAttr12="1")
        ET.SubElement(entries, "row", id="99", swordArtsParamId="42", configurableWepAttr04="1")
        ET.SubElement(entries, "row", id="101", swordArtsParamId="-1")
        gems.write_bytes(ET.tostring(xml))

        manifest = tmp_path / effects._MANIFEST
        metadata = json.loads(manifest.read_bytes())
        target, = [t for t in metadata["tables"] if t["name"] == "EquipParamWeapon"]
        target.update(sha256=digest, rows=len(rows))
        metadata["tables"].append(dict(name="EquipParamGem", path=ashes.GEM_FILE, rows=len(entries),
                                       sha256=sha256(gems.read_bytes()).hexdigest()))
        manifest.write_text(json.dumps(metadata), encoding="utf8")
        monkeypatch.setattr(effects, "_MANIFEST_SHA", sha256(manifest.read_bytes()).hexdigest())
        for i, affinity in enumerate(effects.AFFINITIES):
            for level in (0, 17):
                base._insert(repo, OWNER, base._row(30000 + i * 100, level, affinity, level))
        repo._connection.commit()
        repo.verified_database_identity = effects.file_identity(repo.database_path)
        return reader, repo

    return create


def _read(reader, repo, affinity="standard", level=0):
    point = reader.read(repo, (OWNER,), affinity=affinity, level=level)
    assert point is not None
    return point


def test_uses_recorded_member_skill_and_bits_only_and_reuses_xml(setup_ashes):
    reader, repo = setup_ashes()
    with (patch.object(effects, "_index", wraps=effects._index) as weapons,
          patch.object(ashes, "read_ashes", wraps=ashes.read_ashes) as gems,
          patch.object(ashes, "verified_edges", wraps=ashes.verified_edges) as edges):
        for name, expected in (("standard", (FIRE, SPECIAL)), ("fire", (FIRE,)),
                               ("flame_art", (FIRE,)), ("occult", (SPECIAL,)), ("blood", ())):
            for level in (0, 17):
                assert reader.compatible_ashes(repo, _read(reader, repo, name, level)) == expected
        assert weapons.call_count == gems.call_count == edges.call_count == 1


def test_special_restriction_only_filters_special_ashes(setup_ashes):
    reader, repo = setup_ashes(weapon={"restrictSpecialSwordArt": "1"})
    assert reader.compatible_ashes(repo, _read(reader, repo)) == (FIRE,)
    assert reader.compatible_ashes(repo, _read(reader, repo, "occult")) == ()


@pytest.mark.parametrize("options", [
    {"weapon": {"gemMountType": "1"}}, {"weapon": {"disableGemAttr": "1"}},
    {"weapon": {"restrictSpecialSwordArt": "2"}}, {"weapon": {"swordArtsParamId": "77"}},
    {"branch": {"swordArtsParamId": "888"}}, {"branch": {"wepType": "12"}},
    {"branch": {"originEquipWep": "10000"}}, {"branch": {"restrictSpecialSwordArt": "1"}},
    {"gem": {"swordArtsParamId": "51"}}, {"gem": {"defaultWepAttr": "12"}},
    {"gem": {"configurableWepAttr04": "2"}}, {"gem": {"configurableWepAttr13": "1"}},
    {"gem": {"isSpecialSwordArt": "true"}}, {"omit": "configurableWepAttr23"},
])
def test_unsafe_slots_and_gem_evidence_do_not_hide_other_effects(setup_ashes, options):
    reader, repo = setup_ashes(**options)
    for name in ("standard", "heavy"):
        assert reader.compatible_ashes(repo, _read(reader, repo, name)) is None


def test_does_not_accept_a_changed_coordinate_or_a_point_from_another_mount(setup_ashes):
    reader, repo = setup_ashes()
    point = _read(reader, repo)
    assert reader.compatible_ashes(repo, point)
    assert reader.compatible_ashes(repo, replace(point, upgrade_level=12)) is None
    assert reader.compatible_ashes(repo, replace(point, upgrade_level=False)) is None
    assert reader.compatible_ashes(repo, replace(point, affinity="fire", parameter_id="30400")) is None
    assert reader.compatible_ashes(repo, replace(point, member_id=base.PRIMARY)) is None
    assert reader.compatible_ashes(copy(repo), point) is None
    assert reader.compatible_ashes(repo, None) is None
    repo.public_only = True
    assert reader.compatible_ashes(repo, point) is None
    repo.public_only = False
    repo._overlay_mode = True
    assert reader.compatible_ashes(repo, point) is None
    repo._overlay_mode = False
    repo._current_manifest["rag_baseline"]["build_id"] = "other"
    assert reader.compatible_ashes(repo, point) is None


@pytest.mark.parametrize("relative", [effects._MANIFEST, effects._WEAPONS, ashes.GEM_FILE])
def test_new_file_identity_requires_reverification(setup_ashes, tmp_path, relative):
    reader, repo = setup_ashes()
    point = _read(reader, repo)
    assert reader.compatible_ashes(repo, point)
    path = tmp_path / relative
    path.write_bytes(path.read_bytes() + b" ")
    assert reader.compatible_ashes(repo, point) is None
    path.unlink()
    assert reader.compatible_ashes(repo, point) is None


@pytest.mark.parametrize("sql", [
    "UPDATE sources SET usage_restrictions='withdrawn' WHERE game_version='fixture'",
    "UPDATE weapon_skill_relations SET source_refs_json='[]' WHERE skill_entity_id='er:skill:14'",
    "DELETE FROM weapon_skill_relations WHERE skill_entity_id='er:skill:900'",
])
def test_revoked_edge_or_source_invalidates_warm_skill_index(setup_ashes, sql):
    reader, repo = setup_ashes()
    point = _read(reader, repo)
    assert reader.compatible_ashes(repo, point)
    repo._connection.execute(sql)
    assert reader.compatible_ashes(repo, point) is None
    assert reader.compatible_ashes(repo, _read(reader, repo)) is None


@pytest.mark.parametrize("change", ["file", "database", "manifest"])
def test_withdrawal_during_selection_discards_the_answer(setup_ashes, tmp_path, change):
    reader, repo = setup_ashes()
    point = _read(reader, repo)
    assert reader.compatible_ashes(repo, point)
    original = ashes.select_ashes

    def withdraw(*args):
        result = original(*args)
        assert result == (FIRE, SPECIAL)
        if change == "file":
            (tmp_path / ashes.GEM_FILE).unlink()
        elif change == "database":
            repo._connection.execute("DELETE FROM weapon_skill_relations")
        else:
            repo._current_manifest["withdrawn"] = True
        return result

    with patch.object(ashes, "select_ashes", side_effect=withdraw):
        assert reader.compatible_ashes(repo, point) is None


def test_incomplete_or_ambiguous_sibling_cannot_establish_a_shared_slot(setup_ashes):
    reader, repo = setup_ashes()
    base._insert(repo, OWNER, base._row(30100, 0, "heavy", 0))
    assert reader.compatible_ashes(repo, _read(reader, repo)) is None
    repo._connection.execute("DELETE FROM detail_records WHERE computed_json LIKE '%heavy%'")
    assert reader.compatible_ashes(repo, _read(reader, repo)) is None


def test_one_matrix_and_correction_read_for_all_affinities_and_no_fallback_level(setup_ashes):
    reader, repo = setup_ashes()
    with (patch.object(effects, "read_matrix_sources", wraps=effects.read_matrix_sources) as read,
          patch.object(effects.weapon_correction, "read_correction_tables", side_effect=ValueError) as tables):
        matrix, points = reader.read_level(repo, (OWNER,), level=17)
        assert len(matrix.points) == 26
        assert tuple(points) == effects.AFFINITIES
        assert read.call_count == tables.call_count == 1
        assert reader.read_level(repo, (OWNER,), level=16)[1] == {}
        assert tables.call_count == 1
    for i, affinity in enumerate(effects.AFFINITIES):
        point = points[affinity]
        assert point.parameter_id == str(30000 + 100 * i) and point.attack_scaling is None
        direct = _read(reader, repo, affinity, 17)
        assert point == direct
        assert reader.compatible_ashes(repo, point) == reader.compatible_ashes(repo, direct)


def _shield(setup_ashes, tmp_path, category="67"):
    _, repo = setup_ashes(weapon={"wepType": category})
    db = repo._connection
    db.execute("UPDATE detail_records SET detail_kind='shield' WHERE entity_id=?", (OWNER,))
    db.execute("UPDATE entities SET entity_type='shield' WHERE entity_id=?", (OWNER,))
    db.commit()
    repo.verified_database_identity = effects.file_identity(repo.database_path)
    return ShieldAshReader(tmp_path), repo


@pytest.mark.parametrize("category", ["65", "67", "69", "90"])
def test_shield_reader_binds_the_same_slot_to_each_recorded_level_and_affinity(setup_ashes, tmp_path, category):
    reader, repo = _shield(setup_ashes, tmp_path, category)
    with (patch.object(effects, "_index", wraps=effects._index) as weapons,
          patch.object(ashes, "read_ashes", wraps=ashes.read_ashes) as gems):
        for name, expected in (("standard", (FIRE, SPECIAL)), ("fire", (FIRE,)),
                               ("occult", (SPECIAL,)), ("blood", ())):
            for level in (0, 17):
                point = reader.read_shield(repo, OWNER, name, level)
                assert point.matches(OWNER, name, level, reader.weapon_revision)
                assert reader.compatible_ashes(repo, point) == expected
                assert reader.compatible_ashes(repo, replace(point, upgrade_level=17 - level)) is None
        assert weapons.call_count == gems.call_count == 1
    for invalid in (False, 0.0, 1, 16, 18, 25, 26):
        assert reader.read_shield(repo, OWNER, "standard", invalid) is None


def test_shield_reader_cannot_lend_a_weapon_category_to_a_shield_record(setup_ashes, tmp_path):
    reader, repo = _shield(setup_ashes, tmp_path, "5")
    assert reader.read_shield(repo, OWNER, "standard", 17) is None


def test_shield_reader_revokes_a_held_proof_on_peer_removal(setup_ashes, tmp_path):
    reader, repo = _shield(setup_ashes, tmp_path)
    point = reader.read_shield(repo, OWNER, "standard", 17)
    assert reader.compatible_ashes(repo, point) == (FIRE, SPECIAL)
    repo._connection.execute("""
        DELETE FROM detail_records WHERE entity_id=?
          AND json_extract(computed_json, '$.equipment.rows[0].affinity')='heavy'
          AND json_extract(computed_json, '$.equipment.rows[0].upgrade_level')=17
    """, (OWNER,))
    assert reader.compatible_ashes(repo, point) is None
    assert reader.read_shield(repo, OWNER, "standard", 17) is None
    intact = reader.read_shield(repo, OWNER, "standard", 0)
    assert reader.compatible_ashes(repo, intact) == (FIRE, SPECIAL)


@pytest.mark.parametrize("shield", [False, True])
@pytest.mark.parametrize("only_level", [0, 17])
@pytest.mark.parametrize("damage", ["intact", "wrong_rate", "wrong_revision", "missing_peer", "foreign_effect"])
def test_every_required_peer_needs_its_own_same_level_parameter_evidence(
    setup_ashes, tmp_path, shield, only_level, damage,
):
    reader, repo = _shield(setup_ashes, tmp_path) if shield else setup_ashes()
    db = repo._connection
    # A sparse matrix still has independent evidence for its one surviving level.
    db.execute("""DELETE FROM detail_records WHERE entity_id=?
                  AND json_extract(computed_json,'$.equipment.rows[0].upgrade_level')!=?""",
               (OWNER, only_level))
    rowid, document = db.execute("""SELECT rowid,computed_json FROM detail_records WHERE entity_id=?
                     AND json_extract(computed_json,'$.equipment.rows[0].affinity')='heavy'""",
                                 (OWNER,)).fetchone()
    data = json.loads(document)
    sources = data["equipment"]["rows"][0]["source_refs"]
    if damage == "wrong_rate":
        sources[1]["record_id"] = str(only_level + 100)
    elif damage == "wrong_revision":
        sources[1]["revision"] = "sha256:" + "7" * 64
    elif damage == "foreign_effect":
        sources.append(dict(sources[0], table="SpEffectParam", revision="sha256:" + "8" * 64))
    elif damage == "missing_peer":
        db.execute("DELETE FROM detail_records WHERE rowid=?", (rowid,))
    db.execute("UPDATE detail_records SET computed_json=? WHERE rowid=?", (json.dumps(data), rowid))

    def read(level):
        if shield:
            return reader.read_shield(repo, OWNER, "standard", level)
        return reader.read(repo, (OWNER,), affinity="standard", level=level)

    assert read(17 - only_level) is None
    point = read(only_level)
    if damage == "intact":
        assert point is not None
        assert reader.compatible_ashes(repo, point) == (FIRE, SPECIAL)
    elif shield:
        assert point is None
    else:
        assert point is not None
        assert reader.compatible_ashes(repo, point) is None


def test_shared_slot_checks_each_member_only_once_per_level(setup_ashes):
    reader, repo = setup_ashes()
    with patch.object(ashes, "stable_slot", wraps=ashes.stable_slot) as stable:
        _, points = reader.read_level(repo, (OWNER,), level=17)
        assert len(points) == 13
        assert stable.call_count == 1
        assert reader.compatible_ashes(repo, points["standard"]) == (FIRE, SPECIAL)
        assert reader.compatible_ashes(repo, points["fire"]) == (FIRE,)
        assert reader.compatible_ashes(repo, points["blood"]) == ()
        _, bases = reader.read_level(repo, (OWNER,), level=0)
        assert len(bases) == 13 and stable.call_count == 2


@pytest.mark.parametrize("shield", [False, True])
@pytest.mark.parametrize("evidence", ["peer", "edge"])
def test_rollback_to_savepoint_drops_temporary_sibling_and_edge_proof(setup_ashes, tmp_path, shield, evidence):
    reader, repo = _shield(setup_ashes, tmp_path) if shield else setup_ashes()
    db = repo._connection
    db.execute("BEGIN")
    if evidence == "peer":
        table, column = "detail_records", "computed_json"
        condition = ("entity_id=? AND json_extract(computed_json,'$.equipment.rows[0].affinity')='heavy' "
                     "AND json_extract(computed_json,'$.equipment.rows[0].upgrade_level')=0")
        params = (OWNER,)
    else:
        table, column = "weapon_skill_relations", "compatibility_category"
        condition = "weapon_entity_id=? AND skill_entity_id=?"
        params = (OWNER, FIRE[1])
    (rowid, good), = db.execute(f"SELECT rowid,{column} FROM {table} WHERE {condition}", params)
    db.execute(f"UPDATE {table} SET {column}='unverified' WHERE rowid=?", (rowid,))
    db.execute("SAVEPOINT proof")
    db.execute(f"UPDATE {table} SET {column}=? WHERE rowid=?", (good, rowid))
    point = reader.read_shield(repo, OWNER, "standard", 0) if shield else _read(reader, repo)
    assert reader.compatible_ashes(repo, point) == (FIRE, SPECIAL)
    db.execute("ROLLBACK TO proof")
    assert reader.compatible_ashes(repo, point) is None
    assert db.in_transaction

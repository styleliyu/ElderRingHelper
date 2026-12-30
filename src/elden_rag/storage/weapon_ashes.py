"""Vanilla Ash affinity evidence, separate from temporary weapon enchantment."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET

from elden_rag.storage.map_points import _file
from elden_rag.storage.overlay import canonical_json, sha256_text
from elden_rag.storage.weapon_matrix import AFFINITIES, MatrixSources

if TYPE_CHECKING:
    from elden_rag.storage.detail_repository import DetailReadOnlyRepository
    from elden_rag.storage.weapon_effects import WeaponEffectPoint


GEM_FILE = "data/sources/eldenring-local-params/extracted/EquipParamGem.param.xml"
# Same registered regulation and same resolved slots and alternatives in both
# pinned builds. The digest excludes the layer's build ID and binds no text.
_EDGE_SOURCE = "def49fe2519e9b1dd7e95ed65b8a8ff5d4ae44182df7e1c2639aeed16b7d4bc5"
_EDGES_SHA = "155ff8866d70df6619651ac421c647eacb395aad4efcdf191c1b1f059d0f8ee5"
WEAPON_FIELDS = {
    "originEquipWep": "s32", "wepType": "u16", "gemMountType": "u8",
    "disableGemAttr": "u8", "restrictSpecialSwordArt": "u8",
}
_ATTRS = tuple(f"configurableWepAttr{i:02d}" for i in range(24))
_GEM_FIELDS = {
    **dict.fromkeys(_ATTRS, "u8"), "isSpecialSwordArt": "u8",
    "swordArtsParamId": "s32", "defaultWepAttr": "u8",
}


@dataclass(frozen=True, slots=True)
class Ash:
    skill: str
    special: bool
    affinities: frozenset[str]


def verified_edges(repository: DetailReadOnlyRepository) -> bool:
    """Check the common edge set once per verified mount, before using SkillOwnerIndex."""
    db = repository._ro_conn()
    records = db.execute("""
        SELECT source_id,kind,path,revision,captured_at,game_version,license,usage_restrictions
        FROM main.sources WHERE build_id=? AND source_key=? AND dataset IS NULL
          AND source_id='local_regulation' AND kind='fact' LIMIT 2
    """, (repository.build_id, _EDGE_SOURCE)).fetchall()
    if len(records) != 1 or sha256_text(canonical_json(dict(records[0]))) != _EDGE_SOURCE:
        return False
    reference = canonical_json([dict(records[0])])
    edges = []
    for row in db.execute("""
        SELECT weapon_entity_id,skill_entity_id,binding_kind,slot_role,is_primary,is_default,
               is_replaceable,compatibility_category,resolution_status,gem_entity_ids_json,source_refs_json
        FROM main.weapon_skill_relations WHERE build_id=?
    """, (repository.build_id,)):
        if row[-1] != reference:
            return False
        edges.append(row[:-1])
    return sha256_text(canonical_json(sorted(edges))) == _EDGES_SHA


def read_ashes(manifest: Path, digest: str, gems: Path) -> dict[str, Ash]:
    info = json.loads(_file(manifest, digest))
    table, = (row for row in info["tables"] if row["name"] == "EquipParamGem")
    if (info["canonical_source"]["regulation_version_code"] != 11711000
            or table["path"] != GEM_FILE or not 0 < table["rows"] <= 1024):
        raise ValueError("invalid gem table")
    root = ET.fromstring(_file(gems, table["sha256"]))
    defaults = {}
    for field in root.findall("./fields/field"):
        name = field.get("name")
        if name not in _GEM_FIELDS:
            continue
        if name in defaults or field.get("type") != _GEM_FIELDS[name]:
            raise ValueError("ambiguous gem field")
        defaults[name] = field.attrib["defaultValue"]
    if defaults.keys() != _GEM_FIELDS.keys():
        raise ValueError("missing gem fields")

    result = {}
    seen = set()
    for row in root.findall("./rows/row"):
        key = row.attrib["id"]
        ash = f"er:gem:{key}"
        if ash in seen or not re.fullmatch("0|[1-9][0-9]{0,9}", key):
            raise ValueError("invalid gem row")
        seen.add(ash)
        values = {name: row.get(name, default) for name, default in defaults.items()}
        if (any(values[name] not in ("0", "1") for name in (*_ATTRS, "isSpecialSwordArt"))
                or not re.fullmatch("[1-9][0-9]{0,9}", values["swordArtsParamId"])
                or not re.fullmatch("[0-9]{1,2}", values["defaultWepAttr"])):
            # The table also contains unused rows without a valid skill.
            continue
        enabled = {i for i, name in enumerate(_ATTRS) if values[name] == "1"}
        if not {0, int(values["defaultWepAttr"])} <= enabled or max(enabled) >= len(AFFINITIES):
            continue
        result[ash] = Ash(
            "er:skill:" + values["swordArtsParamId"], values["isSpecialSwordArt"] == "1",
            frozenset(AFFINITIES[i] for i in enabled),
        )
    if len(seen) != table["rows"]:
        raise ValueError("incomplete gem table")
    return result


def stable_slot(
    point: WeaponEffectPoint, matrix: MatrixSources, level: int, weapons: dict[str, dict[str, int]],
) -> bool:
    # The index describes one slot per member. Some vanilla variants change
    # that skill. Use only the matrix's actual row references to compare them.
    base_id = point.member_id.removeprefix("er:weapon:")
    base = weapons.get(base_id, {})
    if (base.get("originEquipWep") != int(base_id) or base.get("gemMountType") != 2
            or base.get("disableGemAttr") != 0 or base.get("restrictSpecialSwordArt") not in (0, 1)
            or base.get("swordArtsParamId") != point.skill_id):
        return False
    verified = set()
    for branch in matrix.points:
        if branch.member_id != point.member_id or branch.level != level:
            continue
        if branch.state != "recorded" or branch.affinity in verified:
            return False
        key = point.bound_parameter(weapons, point.member_id, branch.affinity, level, branch.sources)
        if key is None:
            return False
        row = weapons[key]
        if (row.get("swordArtsParamId") != point.skill_id
                or any(k not in row or row[k] != base.get(k) for k in WEAPON_FIELDS)):
            return False
        verified.add(branch.affinity)
    return verified == set(AFFINITIES)


def select_ashes(
    repository: DetailReadOnlyRepository, point: WeaponEffectPoint,
    restrict_special: bool, gems: dict[str, Ash],
) -> tuple[tuple[str, str], ...] | None:
    member = point.member_id
    defaults = repository.skill_bindings({member}, incoming=False, compatible=False)
    candidates = repository.skill_bindings({member}, incoming=False, compatible=True)
    active = f"er:skill:{point.skill_id}"
    if not defaults or len(defaults) != 1 or not candidates:
        return None
    slot = defaults[0]
    if (slot.weapon_id != member or slot.replaceable is not True or slot.replacement_basis != "slot"
            or slot.hit.mode != "default" or slot.hit.skill_id != active or slot.hit.ash_id is not None):
        return None
    result = []
    for binding in candidates:
        hit = binding.hit
        if (binding.weapon_id != member or binding.replaceable is not True or binding.replacement_basis != "slot"
                or hit.mode != "compatible" or hit.ash_id is None or hit.skill_id == active):
            return None
        gem = gems[hit.ash_id]
        if gem.skill != hit.skill_id:
            return None
        if point.affinity in gem.affinities and not (gem.special and restrict_special):
            result.append((hit.ash_id, hit.skill_id))
    return tuple(sorted(result))

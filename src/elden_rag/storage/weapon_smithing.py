"""Read the upgrade costs of one recorded vanilla weapon or shield branch."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path
import re
from threading import Lock
from xml.etree import ElementTree as ET

from elden_rag.storage import weapon_effects as effects
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_points import _file
from elden_rag.storage.weapon_matrix import AFFINITIES, MatrixPoint, matches_weapon_parameter, read_matrix_sources


_PARAMS = "data/sources/eldenring-local-params/regulation-bin/"
_FILES = {
    "EquipParamWeapon": effects._WEAPONS,
    "ReinforceParamWeapon": _PARAMS + "ReinforceParamWeapon.param.xml",
    "EquipMtrlSetParam": _PARAMS + "EquipMtrlSetParam.param.xml",
}
_FIELDS = {
    "EquipParamWeapon": {
        "originEquipWep": "s32", "reinforceTypeId": "s16", "materialSetId": "s32", "reinforcePrice": "s32",
    },
    "ReinforceParamWeapon": {"materialSetId": "u8", "reinforcePriceRate": "f32"},
    "EquipMtrlSetParam": {
        f"{field}{i:02}": kind
        for i in range(1, 7)
        for field, kind in (("materialId", "s32"), ("itemNum", "s8"), ("materialCate", "u8"))
    },
}
_Table = dict[str, dict[str, str]]


@dataclass(frozen=True, slots=True)
class UpgradeCost:
    level: int
    material_id: str
    quantity: int
    runes: int | None


def _load(root: Path) -> dict[str, _Table]:
    manifest = json.loads(_file(root / effects._MANIFEST, effects._MANIFEST_SHA))
    if manifest["canonical_source"]["regulation_version_code"] != 11711000:
        raise ValueError("wrong regulation")
    result = {}
    for name, path in _FILES.items():
        table, = (t for t in manifest["tables"] if t["name"] == name)
        if (table["path"] != path or not 0 < table["rows"] <= 4096
                or name in effects._REVISIONS and "sha256:" + table["sha256"] != effects._REVISIONS[name]):
            raise ValueError("invalid smithing source")
        xml = ET.fromstring(_file(root / path, table["sha256"]))
        fields = _FIELDS[name]
        defaults = {}
        for field in xml.findall("./fields/field"):
            key = field.get("name")
            if key not in fields:
                continue
            if key in defaults or field.get("type") != fields[key]:
                raise ValueError("ambiguous smithing field")
            defaults[key] = field.attrib["defaultValue"]
        if defaults.keys() != fields.keys():
            raise ValueError("missing smithing fields")
        rows = {}
        for row in xml.findall("./rows/row"):
            key = row.attrib["id"]
            if key in rows:
                raise ValueError("duplicate smithing row")
            rows[key] = {k: row.get(k, default) for k, default in defaults.items()}
        if len(rows) != table["rows"]:
            raise ValueError("incomplete smithing table")
        result[name] = rows
    return result


def _runes(base: str, rate: str) -> int | None:
    if not re.fullmatch(r"[0-9]+", base) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", rate):
        return None
    price = int(base) * Decimal(rate)
    return int(price) if price > 0 and price == price.to_integral_value() else None


def _schedule(points: tuple[MatrixPoint, ...], tables: dict[str, _Table]) -> tuple[UpgradeCost, ...] | None:
    if not points:
        return None
    member, affinity = points[0].member_id, points[0].affinity
    rates = tables["ReinforceParamWeapon"]
    costs = []
    for level, point in enumerate(points):
        if (point.state != "recorded" or type(point.level) is not int or point.level != level
                or point.member_id != member or point.affinity != affinity
                or any(table not in effects._REVISIONS or effects._REVISIONS[table] != rev
                       for table, _, rev in point.sources)):
            return None
        weapon_id, = (key for table, key, _ in point.sources if table == "EquipParamWeapon")
        rate_id, = (key for table, key, _ in point.sources if table == "ReinforceParamWeapon")
        if not matches_weapon_parameter(member, affinity, weapon_id):
            return None
        weapon = tables["EquipParamWeapon"][weapon_id]
        first = int(weapon["reinforceTypeId"])
        if (weapon["originEquipWep"] != point.member_id.removeprefix("er:weapon:") or first < 0
                or rate_id != str(first + level) or rate_id not in rates or str(first + len(points)) in rates):
            return None
        if level == 0:
            continue
        # The target row supplies the offset and price multiplier. The displayed
        # maxReinforceLevel can differ from the actual step on a somber track.
        rate = rates[rate_id]
        material_base, offset = int(weapon["materialSetId"]), int(rate["materialSetId"])
        if material_base < 0 or offset <= 0:
            return None
        material = tables["EquipMtrlSetParam"][str(material_base + offset)]
        if (material["materialCate01"] != "4" or int(material["materialId01"]) <= 0
                or int(material["itemNum01"]) <= 0
                or any(material[f"materialId{i:02}"] != "-1" or material[f"itemNum{i:02}"] != "-1"
                       for i in range(2, 7))):
            return None
        costs.append(UpgradeCost(
            level, "er:goods:" + material["materialId01"], int(material["itemNum01"]),
            _runes(weapon["reinforcePrice"], rate["reinforcePriceRate"]),
        ))
    return tuple(costs)


class WeaponSmithingReader:
    """Only cache signed parameters. Resolve the member and its levels on each read."""

    def __init__(self, project_root: Path) -> None:
        self._root = project_root.absolute()
        self._paths = tuple(self._root / path for path in (effects._MANIFEST, *_FILES.values()))
        self._lock = Lock()
        self._identity: tuple | None = None
        self._tables: dict[str, _Table] = {}

    def _stamp(self) -> tuple:
        return tuple(effects._identity(path) for path in self._paths)

    def read(
        self, repository: DetailReadOnlyRepository, member: str, *, affinity: str = "standard",
        shield: bool = False,
    ) -> tuple[UpgradeCost, ...] | None:
        """Return target levels in order. An empty sequence certifies a +0-only branch."""
        try:
            if (not effects._valid_members((member,)) or affinity not in AFFINITIES
                    or not effects._approved(repository)):
                return None
            mount = effects._mount(repository)
            matrix = read_matrix_sources(repository, (member,), shield=shield)
            if matrix is None or matrix.game_version != effects._VERSION:
                return None
            points = tuple(p for p in matrix.points if p.affinity == affinity)
            if not points or any(p.member_id != member for p in points):
                return None
            with self._lock:
                identity = self._stamp()
                if identity != self._identity:
                    tables = _load(self._root)
                    if identity != self._stamp():
                        return None
                    self._tables, self._identity = tables, identity
                tables = self._tables
            costs = _schedule(points, tables)
            if (mount != effects._mount(repository) or not effects._approved(repository)
                    or identity != self._stamp()):
                return None
            return costs
        except effects._INVALID:
            return None

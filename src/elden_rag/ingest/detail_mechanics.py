"""Allow-listed import and normalization of local Elden Ring Param data.

Only the fields declared in :data:`PARAM_IMPORT_WHITELIST` cross the XML
boundary.  The importer never returns a raw row and validates the source
manifest before reading the selected tables.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from elden_rag.domain.detail_mechanics import (
    DETAIL_FORMULA_VERSION,
    DETAIL_GAME_VERSION,
    DETAIL_WHITELIST_VERSION,
    DetailImportRejection,
    DetailImportResult,
    DetailParamImportManifest,
    MechanicalEffect,
    MechanicalRecord,
    ParamSourceRef,
)
from elden_rag.domain.p0 import Entity
from elden_rag.ingest.equipment import project_equipment
from elden_rag.ingest.param_xml import read_param_xml


_ROOT = Path(__file__).resolve().parents[3]
_LOCAL_PARAM_ROOT = _ROOT / "data" / "sources" / "eldenring-local-params"
_DEFAULT_SOURCE_MANIFEST = _ROOT / "data" / "sources" / "detail-structured" / "source_manifest.json"

# This is intentionally a small, explicit projection allow-list.  Adding a
# Param field requires a code review and a corresponding normalized output
# field; a wildcard or ``row.attrib`` copy is forbidden.
PARAM_IMPORT_WHITELIST: dict[str, frozenset[str]] = {
    "EquipParamWeapon": frozenset(
        {
            "weight",
            "attackBasePhysics",
            "attackBaseMagic",
            "attackBaseFire",
            "attackBaseThunder",
            "attackBaseDark",
            "attackBaseStamina",
            "correctStrength",
            "correctAgility",
            "correctMagic",
            "correctFaith",
            "correctLuck",
            "properStrength",
            "properAgility",
            "properMagic",
            "properFaith",
            "properLuck",
            "physGuardCutRate",
            "magGuardCutRate",
            "fireGuardCutRate",
            "thunGuardCutRate",
            "darkGuardCutRate",
            "poisonGuardResist",
            "diseaseGuardResist",
            "bloodGuardResist",
            "curseGuardResist",
            "sleepGuardResist",
            "freezeGuardResist",
            "madnessGuardResist",
            "staminaGuardDef",
            "guardBaseRepel",
            "attackBaseRepel",
            "guardLevel",
            "reinforceTypeId",
            "attackElementCorrectId",
            "swordArtsParamId",
            "spEffectBehaviorId0",
            "spEffectBehaviorId1",
            "spEffectBehaviorId2",
            "residentSpEffectId",
            "residentSpEffectId1",
            "residentSpEffectId2",
            "wepType",
            "weaponCategory",
            "atkAttribute",
            "atkAttribute2",
            "staminaConsumptionRate",
            "isEnhance",
            "isCustom",
            "gemMountType",
            "disableGemAttr",
            "isDualBlade",
            "enableMagic",
            "enableMiracle",
            "enableGuard",
            "enableParry",
            "rightHandEquipable",
            "leftHandEquipable",
            "bothHandEquipable",
            "spAttribute",
            "rarity",
            "maxArrowQuantity",
            "arrowBoltEquipId",
            "correctType_Physics",
            "correctType_Magic",
            "correctType_Fire",
            "correctType_Thunder",
            "correctType_Dark",
            "correctType_Poison",
            "correctType_Blood",
            "correctType_Sleep",
            "correctType_Madness",
        }
    ),
    "EquipParamProtector": frozenset(
        {
            "weight",
            "defensePhysics",
            "defenseMagic",
            "defenseFire",
            "defenseThunder",
            "defenseDark",
            "defenseSlash",
            "defenseBlow",
            "defenseThrust",
            "neutralDamageCutRate",
            "slashDamageCutRate",
            "blowDamageCutRate",
            "thrustDamageCutRate",
            "magicDamageCutRate",
            "fireDamageCutRate",
            "thunderDamageCutRate",
            "darkDamageCutRate",
            "resistPoison",
            "resistDisease",
            "resistBlood",
            "resistCurse",
            "resistFreeze",
            "resistSleep",
            "resistMadness",
            "toughnessCorrectRate",
            "residentSpEffectId",
            "residentSpEffectId2",
            "residentSpEffectId3",
            "protectorCategory",
            "reinforceTypeId",
            "materialSetId",
            "partsDamageRate",
            "durability",
            "durabilityMax",
            "headEquip",
            "bodyEquip",
            "armEquip",
            "legEquip",
            "rarity",
        }
    ),
    "EquipParamAccessory": frozenset(
        {
            "weight",
            "behaviorId",
            "residentSpEffectId1",
            "residentSpEffectId2",
            "residentSpEffectId3",
            "residentSpEffectId4",
            "accessoryCategory",
            "refCategory",
            "spEffectCategory",
            "refId",
            "rarity",
        }
    ),
    "Magic": frozenset(
        {
            "mp",
            "stamina",
            "mp_charge",
            "stamina_charge",
            "requirementIntellect",
            "requirementFaith",
            "requirementLuck",
            "slotLength",
            "behaviorId",
            "mtrlItemId",
            "replaceMagicId",
            "refCategory1",
            "refCategory2",
            "refCategory3",
            "refCategory4",
            "refCategory5",
            "refCategory6",
            "refCategory7",
            "refCategory8",
            "refCategory9",
            "refCategory10",
            "refId1",
            "refId2",
            "refId3",
            "refId4",
            "refId5",
            "refId6",
            "refId7",
            "refId8",
            "refId9",
            "refId10",
            "hasSpEffectType",
            "spEffectCategory",
            "isEnchant",
            "isShieldEnchant",
            "ezStateBehaviorType",
            "consumeType1",
            "consumeType2",
            "consumeType3",
            "consumeType4",
            "consumeType5",
            "consumeType6",
            "consumeType7",
            "consumeType8",
            "consumeType9",
            "consumeType10",
        }
    ),
    "ReinforceParamWeapon": frozenset(
        {
            "physicsAtkRate",
            "magicAtkRate",
            "fireAtkRate",
            "thunderAtkRate",
            "darkAtkRate",
            "staminaAtkRate",
            "saWeaponAtkRate",
            "correctStrengthRate",
            "correctAgilityRate",
            "correctMagicRate",
            "correctFaithRate",
            "correctLuckRate",
            "physicsGuardCutRate",
            "magicGuardCutRate",
            "fireGuardCutRate",
            "thunderGuardCutRate",
            "darkGuardCutRate",
            "poisonGuardResistRate",
            "diseaseGuardResistRate",
            "bloodGuardResistRate",
            "curseGuardResistRate",
            "sleepGuardDefRate",
            "freezeGuardDefRate",
            "madnessGuardDefRate",
            "staminaGuardDefRate",
            "spEffectId1",
            "spEffectId2",
            "spEffectId3",
            "materialSetId",
            "maxReinforceLevel",
            "reinforcePriceRate",
            "baseChangePriceRate",
            "baseAtkRate",
        }
    ),
    "CalcCorrectGraph": frozenset(
        {
            "stageMaxVal0",
            "stageMaxVal1",
            "stageMaxVal2",
            "stageMaxVal3",
            "stageMaxVal4",
            "stageMaxGrowVal0",
            "stageMaxGrowVal1",
            "stageMaxGrowVal2",
            "stageMaxGrowVal3",
            "stageMaxGrowVal4",
            "adjPt_maxGrowVal0",
            "adjPt_maxGrowVal1",
            "adjPt_maxGrowVal2",
            "adjPt_maxGrowVal3",
            "adjPt_maxGrowVal4",
            "init_inclination_soul",
            "adjustment_value",
            "boundry_inclination_soul",
            "boundry_value",
        }
    ),
    "AttackElementCorrectParam": frozenset(
        {
            *{
                f"is{attribute}Correct_by{damage}"
                for damage in ("Physics", "Magic", "Fire", "Thunder", "Dark")
                for attribute in ("Strength", "Dexterity", "Magic", "Faith", "Luck")
            },
            *{
                f"overwrite{attribute}CorrectRate_by{damage}"
                for damage in ("Physics", "Magic", "Fire", "Thunder", "Dark")
                for attribute in ("Strength", "Dexterity", "Magic", "Faith", "Luck")
            },
        }
    ),
    "EquipParamCustomWeapon": frozenset({"baseWepId", "gemId", "reinforceLv"}),
    "SpEffectParam": frozenset(
        {
            "maxHpRate",
            "maxMpRate",
            "maxStaminaRate",
            "slashDamageCutRate",
            "blowDamageCutRate",
            "thrustDamageCutRate",
            "neutralDamageCutRate",
            "magicDamageCutRate",
            "fireDamageCutRate",
            "thunderDamageCutRate",
            "darkDamageCutRate",
            "physicsAttackRate",
            "magicAttackRate",
            "fireAttackRate",
            "thunderAttackRate",
            "darkAttackRate",
            "physicsAttackPowerRate",
            "magicAttackPowerRate",
            "fireAttackPowerRate",
            "thunderAttackPowerRate",
            "darkAttackPowerRate",
            "poizonAttackPower",
            "diseaseAttackPower",
            "bloodAttackPower",
            "freezeAttackPower",
            "sleepAttackPower",
            "madnessAttackPower",
            "curseAttackPower",
            "registPoizonChangeRate",
            "registDiseaseChangeRate",
            "registBloodChangeRate",
            "registFreezeChangeRate",
            "registMadnessChangeRate",
            "changeStrengthPoint",
            "changeAgilityPoint",
            "changeMagicPoint",
            "changeFaithPoint",
            "changeLuckPoint",
        }
    ),
}

PARAM_TABLE_ORDER = tuple(PARAM_IMPORT_WHITELIST)

_ENTITY_TABLES = {
    "Weapon": ("EquipParamWeapon", "weapon"),
    "Protector": ("EquipParamProtector", "armor"),
    "Accessory": ("EquipParamAccessory", "talisman"),
    "Goods": ("Magic", None),
}
_DAMAGE_TYPES = (
    ("attackBasePhysics", "physical"),
    ("attackBaseMagic", "magic"),
    ("attackBaseFire", "fire"),
    ("attackBaseThunder", "lightning"),
    ("attackBaseDark", "holy"),
    ("attackBaseStamina", "stamina"),
)
_WEAPON_SCALING = (
    ("correctStrength", "strength"),
    ("correctAgility", "dexterity"),
    ("correctMagic", "intelligence"),
    ("correctFaith", "faith"),
    ("correctLuck", "arcane"),
)
_WEAPON_REQUIREMENTS = (
    ("properStrength", "strength"),
    ("properAgility", "dexterity"),
    ("properMagic", "intelligence"),
    ("properFaith", "faith"),
    ("properLuck", "arcane"),
)
_WEAPON_GUARD_CUTS = (
    ("physGuardCutRate", "physical"),
    ("magGuardCutRate", "magic"),
    ("fireGuardCutRate", "fire"),
    ("thunGuardCutRate", "lightning"),
    ("darkGuardCutRate", "holy"),
)
_WEAPON_STATUS_RESISTANCE = (
    ("poisonGuardResist", "poison"),
    ("diseaseGuardResist", "scarlet_rot"),
    ("bloodGuardResist", "bleed"),
    ("curseGuardResist", "death_blight"),
    ("freezeGuardResist", "frost"),
    ("sleepGuardResist", "sleep"),
    ("madnessGuardResist", "madness"),
)
_ATTACK_ELEMENT_NAMES = {
    "Physics": "physical",
    "Magic": "magic",
    "Fire": "fire",
    "Thunder": "lightning",
    "Dark": "holy",
}
_ATTRIBUTE_NAMES = {
    "Strength": "strength",
    "Dexterity": "dexterity",
    "Magic": "intelligence",
    "Faith": "faith",
    "Luck": "arcane",
}
_GRAPH_FIELDS = {
    "physical": "correctType_Physics",
    "magic": "correctType_Magic",
    "fire": "correctType_Fire",
    "lightning": "correctType_Thunder",
    "holy": "correctType_Dark",
    "poison": "correctType_Poison",
    "bleed": "correctType_Blood",
    "sleep": "correctType_Sleep",
    "madness": "correctType_Madness",
}
_EFFECT_FIELD_NAMES = {
    "maxHpRate": "max_hp_rate",
    "maxMpRate": "max_fp_rate",
    "maxStaminaRate": "max_stamina_rate",
    "slashDamageCutRate": "slash_damage_cut_rate",
    "blowDamageCutRate": "blow_damage_cut_rate",
    "thrustDamageCutRate": "thrust_damage_cut_rate",
    "neutralDamageCutRate": "neutral_damage_cut_rate",
    "magicDamageCutRate": "magic_damage_cut_rate",
    "fireDamageCutRate": "fire_damage_cut_rate",
    "thunderDamageCutRate": "lightning_damage_cut_rate",
    "darkDamageCutRate": "holy_damage_cut_rate",
    "physicsAttackRate": "physical_attack_rate",
    "magicAttackRate": "magic_attack_rate",
    "fireAttackRate": "fire_attack_rate",
    "thunderAttackRate": "lightning_attack_rate",
    "darkAttackRate": "holy_attack_rate",
    "physicsAttackPowerRate": "physical_attack_power_rate",
    "magicAttackPowerRate": "magic_attack_power_rate",
    "fireAttackPowerRate": "fire_attack_power_rate",
    "thunderAttackPowerRate": "lightning_attack_power_rate",
    "darkAttackPowerRate": "holy_attack_power_rate",
    "poizonAttackPower": "poison_attack_power",
    "diseaseAttackPower": "scarlet_rot_attack_power",
    "bloodAttackPower": "bleed_attack_power",
    "freezeAttackPower": "frost_attack_power",
    "sleepAttackPower": "sleep_attack_power",
    "madnessAttackPower": "madness_attack_power",
    "registPoizonChangeRate": "poison_resistance_rate",
    "registDiseaseChangeRate": "scarlet_rot_resistance_rate",
    "registBloodChangeRate": "bleed_resistance_rate",
    "registFreezeChangeRate": "frost_resistance_rate",
    "registMadnessChangeRate": "madness_resistance_rate",
    "changeStrengthPoint": "strength_delta",
    "changeAgilityPoint": "dexterity_delta",
    "changeMagicPoint": "intelligence_delta",
    "changeFaithPoint": "faith_delta",
    "changeLuckPoint": "arcane_delta",
}
_RAW_KEY_RE = re.compile(
    r"(?:^|_)(?:raw|raw_param|raw_fields|all_fields|param_row|path|file)(?:$|_)",
    re.IGNORECASE,
)


class DetailParamImportError(ValueError):
    """Raised when the declared allow-listed Param input is not coherent."""


@dataclass(frozen=True, slots=True)
class _ParamRow:
    record_id: str
    values: dict[str, Any]
    defaults: dict[str, Any]


@dataclass(frozen=True, slots=True)
class _ParamTable:
    name: str
    path: Path
    sha256: str
    rows: dict[str, _ParamRow]
    defaults: dict[str, Any]


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _parse_scalar(raw: str | None, type_name: str | None = None) -> Any:
    if raw is None or raw == "":
        return None
    text = str(raw).strip()
    if text.startswith("[") and text.endswith("]"):
        return tuple(_parse_scalar(item, None) for item in text[1:-1].split("|"))
    lowered = (type_name or "").casefold()
    if lowered.startswith("f") or "float" in lowered:
        try:
            value = float(text)
        except ValueError:
            return text
        return value if math.isfinite(value) else None
    if lowered.startswith(("u", "s", "i")) or lowered in {"bool", "boolean"}:
        try:
            return int(float(text))
        except ValueError:
            return text
    try:
        number = float(text)
    except ValueError:
        return text
    return int(number) if number.is_integer() else number


def _read_param_table(
    name: str, path: Path, expected_sha256: str | None, *, allowed: frozenset[str] | None = None,
) -> _ParamTable:
    try:
        root, actual_hash = read_param_xml(path)
    except (OSError, ET.ParseError) as exc:
        raise DetailParamImportError(f"cannot parse {name}: {exc}") from exc
    if expected_sha256 is not None and actual_hash != expected_sha256:
        raise DetailParamImportError(f"hash mismatch for {name}")
    allowed = PARAM_IMPORT_WHITELIST[name] if allowed is None else allowed
    selected = sorted(allowed)
    definitions = {
        str(field.attrib.get("name")): field.attrib
        for field in root.findall("./fields/field")
        if field.attrib.get("name") in allowed
    }
    defaults = {
        field_name: _parse_scalar(
            definition.get("defaultValue"), definition.get("type")
        )
        for field_name, definition in definitions.items()
    }
    rows: dict[str, _ParamRow] = {}
    for row in root.findall("./rows/row"):
        record_id = str(row.attrib.get("id") or "").strip()
        if not record_id:
            raise DetailParamImportError(f"{name} contains a row without an ID")
        if record_id in rows:
            raise DetailParamImportError(f"{name} contains duplicate row ID {record_id}")
        values: dict[str, Any] = {}
        for field_name in selected:
            definition = definitions.get(field_name, {})
            raw = row.attrib.get(field_name)
            if raw is None:
                values[field_name] = defaults.get(field_name)
            else:
                values[field_name] = _parse_scalar(raw, definition.get("type"))
        rows[record_id] = _ParamRow(record_id, values, dict(defaults))
    return _ParamTable(name, path, actual_hash, rows, defaults)


def _as_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return int(value) if isinstance(value, bool) else None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _number_map(row: _ParamRow, mapping: Iterable[tuple[str, str]], *, scale: float = 1.0) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for source, target in mapping:
        value = _as_float(row.values.get(source))
        result[target] = None if value is None else value * scale
    return result


def _int_map(row: _ParamRow, mapping: Iterable[tuple[str, str]]) -> dict[str, Any]:
    return {target: _as_int(row.values.get(source)) for source, target in mapping}


def _bool_map(row: _ParamRow, fields: Iterable[tuple[str, str]]) -> dict[str, bool | None]:
    result: dict[str, bool | None] = {}
    for source, target in fields:
        value = row.values.get(source)
        result[target] = None if value is None else bool(_as_int(value))
    return result


def _positive_id(value: Any) -> int | None:
    number = _as_int(value)
    return number if number is not None and number > 0 else None


def _dedupe_ints(values: Iterable[Any]) -> tuple[int, ...]:
    return tuple(sorted({number for value in values if (number := _positive_id(value)) is not None}))


def _safe_projection(value: Any) -> Any:
    """Reject accidental raw-key insertion in nested normalized maps."""

    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, item in value.items():
            text = str(key)
            if _RAW_KEY_RE.search(text):
                raise DetailParamImportError(f"forbidden raw projection key: {text}")
            result[text] = _safe_projection(item)
        return result
    if isinstance(value, (list, tuple)):
        return tuple(_safe_projection(item) for item in value)
    return value


class DetailParamImporter:
    """Read the declared local Param subset and produce normalized records."""

    def __init__(
        self,
        param_root: Path | str = _LOCAL_PARAM_ROOT,
        source_manifest_path: Path | str = _DEFAULT_SOURCE_MANIFEST,
        *,
        game_version: str = DETAIL_GAME_VERSION,
        contexts: Iterable[str] = ("shared",),
        verify_hash: bool = True,
    ) -> None:
        self.param_root = Path(param_root).resolve()
        self.source_manifest_path = Path(source_manifest_path).resolve()
        self.game_version = str(game_version).strip()
        if not self.game_version:
            raise ValueError("game_version must not be empty")
        if self.game_version != DETAIL_GAME_VERSION:
            raise ValueError(
                f"detail Param importer only supports game version {DETAIL_GAME_VERSION}"
            )
        context_values: Iterable[str] = (contexts,) if isinstance(contexts, str) else contexts
        self.contexts = tuple(dict.fromkeys(str(value).strip() for value in context_values))
        if not self.contexts or any(value not in {"shared", "pve", "pvp"} for value in self.contexts):
            raise ValueError("contexts must contain shared, pve or pvp")
        self.verify_hash = bool(verify_hash)
        self._manifest: dict[str, Any] | None = None
        self._table_descriptors: dict[str, dict[str, Any]] = {}
        self._tables: dict[str, _ParamTable] = {}
        self._source_manifest_sha256 = ""
        self._extractor_version = "unknown"
        self._captured_at = "unknown"

    @property
    def input_manifest(self) -> DetailParamImportManifest:
        if not self._tables:
            self._load_tables()
        return DetailParamImportManifest(
            whitelist_version=DETAIL_WHITELIST_VERSION,
            game_version=self.game_version,
            extractor_version=self._extractor_version,
            source_manifest_sha256=self._source_manifest_sha256,
            table_hashes={name: self._tables[name].sha256 for name in PARAM_TABLE_ORDER},
            table_rows={name: len(self._tables[name].rows) for name in PARAM_TABLE_ORDER},
        )

    @property
    def table_paths(self) -> tuple[Path, ...]:
        """Return the validated paths for the allow-listed tables only."""

        if not self._tables:
            self._load_tables()
        return tuple(self._tables[name].path for name in PARAM_TABLE_ORDER)

    @property
    def source_manifest(self) -> dict[str, Any]:
        """Return the validated source manifest metadata without row data."""

        if not self._tables:
            self._load_tables()
        return dict(self._manifest or {})

    def load(self, entities: Iterable[Entity | Mapping[str, Any]] | None = None) -> DetailImportResult:
        self._load_tables()
        selected_entities = tuple(self._load_default_entities() if entities is None else entities)
        records: list[MechanicalRecord] = []
        rejected: list[DetailImportRejection] = []
        supported = 0
        for entity in sorted(selected_entities, key=lambda value: self._entity_text(value, "entity_id")):
            entity_id = self._entity_text(entity, "entity_id")
            game_id = self._entity_text(entity, "game_id")
            kind = self._detail_kind(entity)
            if kind is None or not game_id:
                continue
            supported += 1
            try:
                records.extend(self._records_for_entity(entity, entity_id, game_id, kind))
            except (DetailParamImportError, ValueError, TypeError) as exc:
                rejected.append(DetailImportRejection(entity_id=entity_id or game_id, reason=str(exc)))
        records.sort(key=lambda record: record.record_id)
        manifest = self.input_manifest
        counts = {
            "entities_seen": len(selected_entities),
            "supported_entities": supported,
            "records": len(records),
            "rejected": len(rejected),
            "tables": len(self._tables),
        }
        return DetailImportResult(
            records=tuple(records), manifest=manifest, counts=counts, rejected=tuple(rejected)
        )

    import_records = load
    load_records = load

    def _load_tables(self) -> None:
        if self._tables:
            return
        try:
            manifest = self.source_manifest_path.read_bytes()
            raw = json.loads(manifest.decode("utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise DetailParamImportError(f"invalid detail source manifest: {exc}") from exc
        if not isinstance(raw, dict) or raw.get("schema_version") != 1:
            raise DetailParamImportError("detail source manifest must use schema_version=1")
        source = raw.get("canonical_source")
        if not isinstance(source, dict):
            raise DetailParamImportError("detail source manifest has no canonical_source")
        canonical_hash = str(source.get("sha256") or "").lower()
        if len(canonical_hash) != 64 or any(char not in "0123456789abcdef" for char in canonical_hash):
            raise DetailParamImportError("canonical source hash is invalid")
        code = source.get("regulation_version_code")
        if code is not None:
            try:
                snapshot_code = int(code)
            except (TypeError, ValueError) as exc:
                raise DetailParamImportError("detail Param snapshot version code is invalid") from exc
            if snapshot_code != 11711000:
                raise DetailParamImportError("detail Param snapshot is not regulation 1.17.1")
        descriptors = {
            str(item.get("name")): item
            for item in raw.get("tables", ())
            if isinstance(item, dict) and item.get("name")
        }
        missing = [name for name in PARAM_TABLE_ORDER if name not in descriptors]
        if missing:
            raise DetailParamImportError("source manifest is missing tables: " + ", ".join(missing))
        loaded: dict[str, _ParamTable] = {}
        for name in PARAM_TABLE_ORDER:
            descriptor = descriptors[name]
            relative = Path(str(descriptor.get("path") or ""))
            if relative.is_absolute():
                candidates = (relative.resolve(),)
            else:
                candidates = tuple(
                    dict.fromkeys(
                        candidate.resolve()
                        for candidate in (
                            self.param_root / relative,
                            self.source_manifest_path.parent / relative,
                            _ROOT / relative,
                        )
                    )
                )
            path = next(
                (
                    candidate
                    for candidate in candidates
                    if candidate.is_file() and candidate.is_relative_to(self.param_root)
                ),
                candidates[0],
            )
            try:
                path.relative_to(self.param_root)
            except ValueError as exc:
                raise DetailParamImportError(f"allow-listed table escapes param root: {name}") from exc
            expected_hash = str(descriptor.get("sha256") or "").lower()
            if len(expected_hash) != 64 or any(char not in "0123456789abcdef" for char in expected_hash):
                raise DetailParamImportError(f"invalid hash for {name}")
            if not path.is_file():
                raise DetailParamImportError(f"missing allow-listed table: {path}")
            table = _read_param_table(name, path, expected_hash if self.verify_hash else None)
            declared_rows = descriptor.get("rows")
            if declared_rows is not None and int(declared_rows) != len(table.rows):
                raise DetailParamImportError(
                    f"row count mismatch for {name}: {len(table.rows)} != {declared_rows}"
                )
            loaded[name] = table
        self._manifest = raw
        self._source_manifest_sha256 = hashlib.sha256(manifest).hexdigest()
        self._extractor_version = str(source.get("extractor") or "unknown")
        self._captured_at = str(raw.get("generated_at") or "unknown")
        self._table_descriptors = descriptors
        self._tables = loaded

    def _load_default_entities(self) -> tuple[Entity, ...]:
        path = _ROOT / "data" / "p0" / "entities.jsonl"
        try:
            with path.open("r", encoding="utf-8") as handle:
                return tuple(Entity.model_validate_json(line) for line in handle if line.strip())
        except (OSError, UnicodeError, ValueError) as exc:
            raise DetailParamImportError(f"cannot load P0 entities: {exc}") from exc

    @staticmethod
    def _entity_text(entity: Entity | Mapping[str, Any], field: str) -> str:
        if isinstance(entity, Mapping):
            return str(entity.get(field) or "").strip()
        return str(getattr(entity, field, "") or "").strip()

    def _detail_kind(self, entity: Entity | Mapping[str, Any]) -> str | None:
        entity_type = self._entity_text(entity, "entity_type")
        if entity_type == "shield":
            return "shield"
        if entity_type == "weapon":
            subcategory = self._entity_text(entity, "subcategory").casefold()
            if subcategory in {"ammo", "arrow", "arrows", "bolt", "bolts"}:
                return "ammo"
            return "weapon"
        if entity_type in {"armor", "talisman", "sorcery", "incantation"}:
            return entity_type
        return None

    def _records_for_entity(self, entity: Entity | Mapping[str, Any], entity_id: str, game_id: str, kind: str) -> list[MechanicalRecord]:
        prefix, _, record_id = game_id.partition(":")
        table_info = _ENTITY_TABLES.get(prefix)
        if table_info is None:
            raise DetailParamImportError(f"unsupported Param prefix for {entity_id}: {prefix}")
        table_name = table_info[0]
        row = self._tables[table_name].rows.get(record_id)
        if row is None:
            raise DetailParamImportError(f"missing {table_name} row {record_id}")
        base, multipliers, scaling, computed, effects, source_refs = self._normalize_row(
            row, table_name, kind
        )
        result: list[MechanicalRecord] = []
        for context in self.contexts:
            payload = {
                "entity_id": entity_id,
                "detail_kind": kind,
                "game_version": self.game_version,
                "context": context,
                "upgrade_level": None,
                "affinity": None,
                "base": base,
                "multipliers": multipliers,
                "scaling": scaling,
                "computed": self._contextual_computed(computed, context),
                "effects": [effect.model_dump(mode="json") for effect in effects],
                "source_refs": [ref.model_dump(mode="json") for ref in source_refs],
                "visibility": "local_only",
            }
            digest = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()[:32]
            result.append(MechanicalRecord(record_id=f"detail:{digest}", **payload))
        return result

    def _normalize_row(
        self, row: _ParamRow, table_name: str, kind: str
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], tuple[MechanicalEffect, ...], tuple[ParamSourceRef, ...]]:
        refs: list[ParamSourceRef] = [self._source_ref(table_name, row.record_id)]
        if table_name == "EquipParamWeapon":
            base = self._weapon_base(row, kind)
            multipliers, multiplier_rows = self._weapon_multipliers(row)
            refs.extend(self._source_ref("ReinforceParamWeapon", item.record_id) for item in multiplier_rows)
            scaling, scaling_refs = self._weapon_scaling(row)
            refs.extend(scaling_refs)
            custom = self._custom_variants(row.record_id)
            multipliers["custom_variants"] = custom[0]
            refs.extend(custom[1])
            effect_ids = self._effect_ids(row, multiplier_rows, "weapon")
            effects, effect_refs = self._effects(effect_ids)
            refs.extend(effect_refs)
            computed = self._weapon_computed(base, multipliers, scaling)
        elif table_name == "EquipParamProtector":
            base = self._armor_base(row)
            multipliers = {}
            scaling = {}
            effect_ids = self._effect_ids(row, (), "armor")
            effects, effect_refs = self._effects(effect_ids)
            refs.extend(effect_refs)
            computed = self._unavailable_computed("armor reinforcement and final mitigation require a separate validated projection")
        elif table_name == "EquipParamAccessory":
            base = self._talisman_base(row)
            multipliers = {}
            scaling = {}
            effects, effect_refs = self._effects(self._effect_ids(row, (), "talisman"))
            refs.extend(effect_refs)
            computed = self._unavailable_computed("talisman effects are not expanded beyond the allow-list")
        elif table_name == "Magic":
            base = self._spell_base(row, kind)
            multipliers = {}
            scaling = {}
            effects, effect_refs = self._effects(())
            refs.extend(effect_refs)
            computed = self._unavailable_computed("spell damage depends on catalyst, player attributes and behavior data")
        else:  # pragma: no cover - table names are fixed by the allow-list
            raise DetailParamImportError(f"unsupported detail table: {table_name}")
        refs = self._unique_refs(refs)
        if kind in {"weapon", "shield", "ammo", "armor"}:
            computed["equipment"] = project_equipment(row, kind, self._tables, self._source_ref)
        return (
            _safe_projection(base),
            _safe_projection(multipliers),
            _safe_projection(scaling),
            _safe_projection(computed),
            effects,
            tuple(refs),
        )

    def _weapon_base(self, row: _ParamRow, kind: str) -> dict[str, Any]:
        return {
            "weight": _as_float(row.values.get("weight")),
            "attack": _number_map(row, _DAMAGE_TYPES),
            "requirements": _number_map(row, _WEAPON_REQUIREMENTS),
            "guard_absorption": _number_map(row, _WEAPON_GUARD_CUTS),
            "status_resistance": _number_map(row, _WEAPON_STATUS_RESISTANCE),
            "guard": {
                "stamina": _as_float(row.values.get("staminaGuardDef")),
                "repel": _as_int(row.values.get("guardBaseRepel")),
                "attack_repel": _as_int(row.values.get("attackBaseRepel")),
                "level": _as_int(row.values.get("guardLevel")),
            },
            "categories": {
                "weapon_type": _as_int(row.values.get("wepType")),
                "weapon_category": _as_int(row.values.get("weaponCategory")),
                "attack_attribute": _as_int(row.values.get("atkAttribute")),
                "attack_attribute_secondary": _as_int(row.values.get("atkAttribute2")),
                "rarity": _as_int(row.values.get("rarity")),
            },
            "references": {
                "reinforce_type_id": _as_int(row.values.get("reinforceTypeId")),
                "attack_element_correct_id": _as_int(row.values.get("attackElementCorrectId")),
                "sword_arts_param_id": _as_int(row.values.get("swordArtsParamId")),
                "arrow_bolt_equip_id": _as_int(row.values.get("arrowBoltEquipId")),
            },
            "flags": {
                "detail_kind": kind,
                **_bool_map(
                    row,
                    (
                        ("isEnhance", "is_enhance"),
                        ("isCustom", "is_custom"),
                        ("isDualBlade", "is_dual_blade"),
                        ("enableMagic", "sorcery_tool"),
                        ("enableMiracle", "incantation_tool"),
                        ("enableGuard", "can_guard"),
                        ("enableParry", "can_parry"),
                        ("rightHandEquipable", "right_hand_equipable"),
                        ("leftHandEquipable", "left_hand_equipable"),
                        ("bothHandEquipable", "both_hand_equipable"),
                    ),
                ),
            },
            "stamina_consumption_rate": _as_float(row.values.get("staminaConsumptionRate")),
        }

    def _armor_base(self, row: _ParamRow) -> dict[str, Any]:
        return {
            "weight": _as_float(row.values.get("weight")),
            "defense": _number_map(
                row,
                (
                    ("defensePhysics", "physical"),
                    ("defenseMagic", "magic"),
                    ("defenseFire", "fire"),
                    ("defenseThunder", "lightning"),
                    ("defenseDark", "holy"),
                    ("defenseSlash", "slash"),
                    ("defenseBlow", "blow"),
                    ("defenseThrust", "thrust"),
                ),
            ),
            "damage_cuts": _number_map(
                row,
                (
                    ("neutralDamageCutRate", "neutral"),
                    ("slashDamageCutRate", "slash"),
                    ("blowDamageCutRate", "blow"),
                    ("thrustDamageCutRate", "thrust"),
                    ("magicDamageCutRate", "magic"),
                    ("fireDamageCutRate", "fire"),
                    ("thunderDamageCutRate", "lightning"),
                    ("darkDamageCutRate", "holy"),
                ),
            ),
            "resistances": _number_map(
                row,
                (
                    ("resistPoison", "poison"),
                    ("resistDisease", "scarlet_rot"),
                    ("resistBlood", "bleed"),
                    ("resistCurse", "death_blight"),
                    ("resistFreeze", "frost"),
                    ("resistSleep", "sleep"),
                    ("resistMadness", "madness"),
                ),
            ),
            "toughness_correction": _as_float(row.values.get("toughnessCorrectRate")),
            "categories": {
                "protector": _as_int(row.values.get("protectorCategory")),
                "rarity": _as_int(row.values.get("rarity")),
            },
            "references": {
                "reinforce_type_id": _as_int(row.values.get("reinforceTypeId")),
                "material_set_id": _as_int(row.values.get("materialSetId")),
            },
            "slots": _bool_map(
                row,
                (
                    ("headEquip", "head"),
                    ("bodyEquip", "body"),
                    ("armEquip", "arms"),
                    ("legEquip", "legs"),
                ),
            ),
            "durability": {
                "current": _as_float(row.values.get("durability")),
                "maximum": _as_float(row.values.get("durabilityMax")),
            },
        }

    def _talisman_base(self, row: _ParamRow) -> dict[str, Any]:
        return {
            "weight": _as_float(row.values.get("weight")),
            "categories": {
                "accessory": _as_int(row.values.get("accessoryCategory")),
                "reference": _as_int(row.values.get("refCategory")),
                "effect": _as_int(row.values.get("spEffectCategory")),
                "rarity": _as_int(row.values.get("rarity")),
            },
            "references": {"behavior_id": _as_int(row.values.get("behaviorId"))},
        }

    def _spell_base(self, row: _ParamRow, kind: str) -> dict[str, Any]:
        return {
            "spell_type": kind,
            "cost": {
                "fp": _as_float(row.values.get("mp")),
                "stamina": _as_float(row.values.get("stamina")),
                "fp_charge": _as_float(row.values.get("mp_charge")),
                "stamina_charge": _as_float(row.values.get("stamina_charge")),
            },
            "requirements": _number_map(
                row,
                (
                    ("requirementIntellect", "intelligence"),
                    ("requirementFaith", "faith"),
                    ("requirementLuck", "arcane"),
                ),
            ),
            "slots": _as_float(row.values.get("slotLength")),
            "references": {
                "behavior_id": _as_int(row.values.get("behaviorId")),
                "material_item_id": _as_int(row.values.get("mtrlItemId")),
                "replace_magic_id": _as_int(row.values.get("replaceMagicId")),
                "ref_ids": _dedupe_ints(
                    row.values.get(f"refId{index}") for index in range(1, 11)
                ),
            },
            "flags": _bool_map(
                row,
                (
                    ("isEnchant", "is_enchant"),
                    ("isShieldEnchant", "is_shield_enchant"),
                    ("hasSpEffectType", "has_sp_effect"),
                ),
            ),
        }

    def _weapon_multipliers(self, row: _ParamRow) -> tuple[dict[str, Any], tuple[_ParamRow, ...]]:
        reinforce_type_id = _as_int(row.values.get("reinforceTypeId"))
        if reinforce_type_id is None or reinforce_type_id < 0:
            return {"reinforcement": ()}, ()
        table = self._tables["ReinforceParamWeapon"]
        selected: list[_ParamRow] = []
        next_id = reinforce_type_id
        while True:
            value = table.rows.get(str(next_id))
            if value is None:
                break
            selected.append(value)
            next_id += 1
        levels: list[dict[str, Any]] = []
        for level, value in enumerate(selected):
            levels.append(
                {
                    "level": level,
                    "game_max_reinforce_level": _as_int(value.values.get("maxReinforceLevel")),
                    "attack": _number_map(
                        value,
                        (
                            ("physicsAtkRate", "physical"),
                            ("magicAtkRate", "magic"),
                            ("fireAtkRate", "fire"),
                            ("thunderAtkRate", "lightning"),
                            ("darkAtkRate", "holy"),
                            ("staminaAtkRate", "stamina"),
                        ),
                    ),
                    "scaling": _number_map(
                        value,
                        (
                            ("correctStrengthRate", "strength"),
                            ("correctAgilityRate", "dexterity"),
                            ("correctMagicRate", "intelligence"),
                            ("correctFaithRate", "faith"),
                            ("correctLuckRate", "arcane"),
                        ),
                    ),
                    "guard": _number_map(
                        value,
                        (
                            ("physicsGuardCutRate", "physical"),
                            ("magicGuardCutRate", "magic"),
                            ("fireGuardCutRate", "fire"),
                            ("thunderGuardCutRate", "lightning"),
                            ("darkGuardCutRate", "holy"),
                            ("staminaGuardDefRate", "stamina"),
                        ),
                    ),
                    "status": _number_map(
                        value,
                        (
                            ("poisonGuardResistRate", "poison"),
                            ("diseaseGuardResistRate", "scarlet_rot"),
                            ("bloodGuardResistRate", "bleed"),
                            ("curseGuardResistRate", "death_blight"),
                            ("sleepGuardDefRate", "sleep"),
                            ("freezeGuardDefRate", "frost"),
                            ("madnessGuardDefRate", "madness"),
                        ),
                    ),
                    "status_effect_offsets": {
                        "slot_1": _as_int(value.values.get("spEffectId1")),
                        "slot_2": _as_int(value.values.get("spEffectId2")),
                        "slot_3": _as_int(value.values.get("spEffectId3")),
                    },
                    "material_set_id": _as_int(value.values.get("materialSetId")),
                    "price_rate": _as_float(value.values.get("reinforcePriceRate")),
                    "source_row_id": value.record_id,
                }
            )
        return {"reinforcement": tuple(levels)}, tuple(selected)

    def _custom_variants(self, base_weapon_id: str) -> tuple[tuple[dict[str, Any], ...], tuple[ParamSourceRef, ...]]:
        table = self._tables["EquipParamCustomWeapon"]
        variants: list[dict[str, Any]] = []
        refs: list[ParamSourceRef] = []
        for value in sorted(table.rows.values(), key=lambda item: item.record_id):
            if str(_as_int(value.values.get("baseWepId"))) != str(_as_int(base_weapon_id)):
                continue
            variants.append(
                {
                    "variant_id": value.record_id,
                    "gem_id": _as_int(value.values.get("gemId")),
                    "reinforce_level": _as_int(value.values.get("reinforceLv")),
                }
            )
            refs.append(self._source_ref("EquipParamCustomWeapon", value.record_id))
        return tuple(variants), tuple(refs)

    def _weapon_scaling(self, row: _ParamRow) -> tuple[dict[str, Any], tuple[ParamSourceRef, ...]]:
        graph_ids = {
            damage: _as_int(row.values.get(field_name))
            for damage, field_name in _GRAPH_FIELDS.items()
        }
        graph_ids = {key: value for key, value in graph_ids.items() if value is not None}
        graphs: dict[str, Any] = {}
        refs: list[ParamSourceRef] = []
        graph_table = self._tables["CalcCorrectGraph"]
        for damage, graph_id in sorted(graph_ids.items()):
            graph_row = graph_table.rows.get(str(graph_id))
            if graph_row is None:
                continue
            stages = []
            for index in range(5):
                stages.append(
                    {
                        "max_value": _as_float(graph_row.values.get(f"stageMaxVal{index}")),
                        "max_grow_percent": _as_float(graph_row.values.get(f"stageMaxGrowVal{index}")),
                        "max_grow_value": (
                            None
                            if _as_float(graph_row.values.get(f"stageMaxGrowVal{index}")) is None
                            else _as_float(graph_row.values.get(f"stageMaxGrowVal{index}")) / 100
                        ),
                        "adjustment_point": _as_float(graph_row.values.get(f"adjPt_maxGrowVal{index}")),
                    }
                )
            graph_key = str(graph_id)
            current = graphs.get(graph_key)
            if current is None:
                graphs[graph_key] = {
                    "damage_types": (damage,),
                    "stages": tuple(stages),
                    "source_row_id": graph_row.record_id,
                }
            else:
                damage_types = list(current["damage_types"])
                if damage not in damage_types:
                    damage_types.append(damage)
                current["damage_types"] = tuple(sorted(damage_types))
            refs.append(self._source_ref("CalcCorrectGraph", graph_row.record_id))
        rule_id = _as_int(row.values.get("attackElementCorrectId"))
        rules: dict[str, Any] = {}
        if rule_id is not None:
            rule_table = self._tables["AttackElementCorrectParam"]
            rule_row = rule_table.rows.get(str(rule_id))
            if rule_row is not None:
                refs.append(self._source_ref("AttackElementCorrectParam", rule_row.record_id))
                for source_damage, output_damage in sorted(_ATTACK_ELEMENT_NAMES.items()):
                    attrs: dict[str, Any] = {}
                    for source_attribute, output_attribute in sorted(_ATTRIBUTE_NAMES.items()):
                        enabled = _as_int(
                            rule_row.values.get(
                                f"is{source_attribute}Correct_by{source_damage}"
                            )
                        )
                        if not enabled:
                            continue
                        overwrite = _as_int(
                            rule_row.values.get(
                                f"overwrite{source_attribute}CorrectRate_by{source_damage}"
                            )
                        )
                        attrs[output_attribute] = True if overwrite == -1 else (
                            None if overwrite is None else overwrite / 100
                        )
                    if attrs:
                        rules[output_damage] = attrs
        return (
            {
                "base_attribute_scaling": _number_map(row, _WEAPON_SCALING, scale=0.01),
                "base_attribute_scaling_percent": _number_map(row, _WEAPON_SCALING),
                "graph_ids": graph_ids,
                "graphs": graphs,
                "attack_element_correct_id": rule_id,
                "attack_element_rules": rules,
            },
            tuple(refs),
        )

    def _weapon_computed(
        self,
        base: Mapping[str, Any],
        multipliers: Mapping[str, Any],
        scaling: Mapping[str, Any],
    ) -> dict[str, Any]:
        base_attack = base.get("attack") if isinstance(base.get("attack"), Mapping) else {}
        base_scaling = (
            scaling.get("base_attribute_scaling")
            if isinstance(scaling.get("base_attribute_scaling"), Mapping)
            else {}
        )
        levels = multipliers.get("reinforcement", ())
        attack_by_level: list[dict[str, Any]] = []
        scaling_by_level: list[dict[str, Any]] = []
        for level in levels if isinstance(levels, (list, tuple)) else ():
            attack_rates = level.get("attack", {}) if isinstance(level, Mapping) else {}
            scaling_rates = level.get("scaling", {}) if isinstance(level, Mapping) else {}
            attack_by_level.append(
                {
                    key: (
                        None
                        if value is None or attack_rates.get(key) is None
                        else value * attack_rates[key]
                    )
                    for key, value in base_attack.items()
                }
            )
            scaling_by_level.append(
                {
                    key: (
                        None
                        if value is None or scaling_rates.get(key) is None
                        else value * scaling_rates[key]
                    )
                    for key, value in base_scaling.items()
                }
            )
        return {
            "status": "partial",
            "formula_version": DETAIL_FORMULA_VERSION,
            "reason": "player attributes, target defense and final AR inputs are not supplied",
            "inputs": {
                "player_attributes": None,
                "target_defense": None,
                "two_handing": None,
                "affinity": None,
            },
            "values": {
                "base_attack_by_upgrade": tuple(attack_by_level),
                "attribute_scaling_by_upgrade": tuple(scaling_by_level),
            },
        }

    @staticmethod
    def _contextual_computed(computed: Mapping[str, Any], context: str) -> dict[str, Any]:
        result = json.loads(_canonical(computed))
        inputs = result.setdefault("inputs", {})
        if isinstance(inputs, dict):
            inputs["context"] = context
        return result

    @staticmethod
    def _unavailable_computed(reason: str) -> dict[str, Any]:
        return {
            "status": "unavailable",
            "formula_version": DETAIL_FORMULA_VERSION,
            "reason": reason,
            "inputs": {"player_attributes": None},
            "values": {},
        }

    def _effect_ids(
        self, row: _ParamRow, reinforce_rows: Iterable[_ParamRow], kind: str
    ) -> tuple[int, ...]:
        if kind == "weapon":
            direct = [
                row.values.get(field)
                for field in (
                    "spEffectBehaviorId0",
                    "spEffectBehaviorId1",
                    "spEffectBehaviorId2",
                    "residentSpEffectId",
                    "residentSpEffectId1",
                    "residentSpEffectId2",
                )
            ]
        elif kind == "armor":
            direct = [
                row.values.get(field)
                for field in ("residentSpEffectId", "residentSpEffectId2", "residentSpEffectId3")
            ]
        elif kind == "talisman":
            direct = [row.values.get(f"residentSpEffectId{index}") for index in range(1, 5)]
        else:
            direct = []
        effect_ids = set(_dedupe_ints(direct))
        if kind == "weapon":
            base_effects = tuple(effect_ids)
            for reinforce in reinforce_rows:
                offsets = tuple(
                    _as_int(reinforce.values.get(f"spEffectId{index}")) or 0
                    for index in range(1, 4)
                )
                for base_id in base_effects:
                    effect_ids.update(
                        base_id + offset for offset in offsets if base_id + offset > 0
                    )
        return tuple(sorted(effect_ids))

    def _effects(self, effect_ids: Iterable[int]) -> tuple[tuple[MechanicalEffect, ...], tuple[ParamSourceRef, ...]]:
        table = self._tables["SpEffectParam"]
        effects: list[MechanicalEffect] = []
        refs: list[ParamSourceRef] = []
        for effect_id in sorted(set(effect_ids)):
            row = table.rows.get(str(effect_id))
            if row is None:
                effects.append(MechanicalEffect(effect_id=effect_id, status="unresolved"))
                continue
            fields: dict[str, int | float | bool | str] = {}
            for source_name, output_name in sorted(_EFFECT_FIELD_NAMES.items()):
                value = row.values.get(source_name)
                default = row.defaults.get(source_name)
                if value is not None and (default is None or value != default):
                    if isinstance(value, (int, float, bool, str)):
                        fields[output_name] = value
            effects.append(
                MechanicalEffect(
                    effect_id=effect_id,
                    status="interpreted" if fields else "uninterpreted",
                    fields=fields,
                    source_row_id=row.record_id,
                )
            )
            refs.append(self._source_ref("SpEffectParam", row.record_id))
        return tuple(effects), tuple(refs)

    def _source_ref(self, table: str, record_id: str) -> ParamSourceRef:
        return ParamSourceRef(
            source_id="local_regulation",
            table=table,
            record_id=str(record_id),
            revision="sha256:" + self._tables[table].sha256,
            captured_at=self._captured_at,
            game_version=self.game_version,
            extractor_version=self._extractor_version,
            visibility="local_only",
        )

    @staticmethod
    def _unique_refs(refs: Iterable[ParamSourceRef]) -> list[ParamSourceRef]:
        unique: dict[tuple[str, str], ParamSourceRef] = {}
        for ref in refs:
            unique[(ref.table, ref.record_id)] = ref
        return [unique[key] for key in sorted(unique)]


# Neutral aliases make the import boundary discoverable to callers that use
# either the “Param importer” or “mechanics importer” vocabulary.
DetailMechanicsImporter = DetailParamImporter
ParamImporter = DetailParamImporter


def load_detail_mechanics(
    entities: Iterable[Entity | Mapping[str, Any]] | None = None,
    **kwargs: Any,
) -> DetailImportResult:
    return DetailParamImporter(**kwargs).load(entities)


__all__ = [
    "DetailMechanicsImporter",
    "DetailParamImportError",
    "DetailParamImporter",
    "PARAM_IMPORT_WHITELIST",
    "PARAM_TABLE_ORDER",
    "ParamImporter",
    "load_detail_mechanics",
]

"""P8-P1 importer for bounded, non-RAG structured Param facts."""

from __future__ import annotations

import hashlib
import json
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from elden_rag.domain.detail_mechanics import DETAIL_GAME_VERSION, ParamSourceRef
from elden_rag.domain.p0 import Entity
from elden_rag.domain.structured_data import (
    STRUCTURED_RULES_VERSION,
    StructuredDataImportResult,
    StructuredDataManifest,
    StructuredEntity,
    StructuredFact,
    StructuredIssue,
)
from elden_rag.ingest.param_xml import read_param_xml


_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_PARAM_ROOT = _ROOT / "data" / "sources" / "eldenring-local-params"
_DEFAULT_SOURCE_MANIFEST = _ROOT / "data" / "sources" / "detail-structured" / "source_manifest.json"

STRUCTURED_TABLE_ORDER = (
    "BonfireWarpParam",
    "WorldMapPointParam",
    "BuddyParam",
    "BuddyStoneParam",
    "EquipParamGoods",
)

_REVIEWED_TABLE_DESCRIPTORS: dict[str, dict[str, str | int]] = {
    "BonfireWarpParam": {
        "path": "regulation-bin/BonfireWarpParam.param.xml",
        "rows": 422,
        "sha256": "d80f9aa8e6a652446dfdf91b5cda0fe7b981c2c29e0b1e862393c41e046f3cf8",
    }
}

STRUCTURED_FIELD_WHITELIST: dict[str, frozenset[str]] = {
    "BonfireWarpParam": frozenset(
        {
            "paramdexName",
            "disableParam_NT",
            "eventflagId",
            "bonfireEntityId",
            "bonfireSubCategoryId",
            "areaNo",
            "gridXNo",
            "gridZNo",
            "posX",
            "posY",
            "posZ",
            "textId1",
        }
    ),
    "WorldMapPointParam": frozenset(
        {
            "paramdexName",
            "disableParam_NT",
            "eventFlagId",
            "iconId",
            "isAreaIcon",
            "isEnableNoText",
            "areaNo",
            "gridXNo",
            "gridZNo",
            "posX",
            "posY",
            "posZ",
            "textId1",
            "textId3",
            "entryFEType",
        }
    ),
    "BuddyParam": frozenset(
        {
            "paramdexName",
            "disableParam_NT",
            "npcParamId",
            "npcThinkParamId",
            "npcParamId_ridden",
            "npcThinkParamId_ridden",
            "triggerSpEffectId",
        }
    ),
    "BuddyStoneParam": frozenset(
        {
            "paramdexName",
            "disableParam_NT",
            "buddyId",
            "talkChrEntityId",
            "eliminateTargetEntityId",
            "summonedEventFlagId",
            "dopingSpEffectId",
            "overwriteActivateRegionEntityId",
        }
    ),
    "EquipParamGoods": frozenset(
        {
            "paramdexName",
            "refId_default",
            "goodsType",
            "refCategory",
            "useLimitSummonBuddy",
        }
    ),
}

# DLC goods references and BuddyParam groups no longer share a simple numeric
# prefix.  These nine pairs are reviewed from the 1.17.1 Param snapshot; they
# deliberately replace name matching with an explicit authoritative-ID map.
_DLC_BUDDY_GROUPS = {
    20_201_000: 30_100_000,
    20_202_000: 30_200_000,
    20_204_000: 30_400_000,
    20_205_000: 30_600_000,
    20_207_000: 30_800_000,
    20_210_000: 31_100_000,
    20_211_000: 31_200_000,
    20_214_000: 31_500_000,
    20_217_000: 31_600_000,
}


class StructuredDataImportError(ValueError):
    pass


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _text(value: Any) -> str:
    return str(value or "").strip()


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _float_or_none(value: Any) -> float | None:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _issue(
    kind: str,
    table: str,
    record_id: str,
    field: str,
    detail: str,
    referenced_value: Any | None = None,
) -> StructuredIssue:
    payload = [kind, table, record_id, field, None if referenced_value is None else str(referenced_value), detail]
    return StructuredIssue(
        issue_key="issue:" + hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()[:32],
        issue_kind=kind,
        table=table,
        record_id=record_id,
        field=field,
        referenced_value=None if referenced_value is None else str(referenced_value),
        detail=detail,
    )


def buddy_group_id(goods_reference_id: int) -> int | None:
    """Translate the two reviewed goods ID namespaces to a BuddyParam group."""

    if 1 <= goods_reference_id < 20_000_000:
        return goods_reference_id * 100
    return _DLC_BUDDY_GROUPS.get(goods_reference_id)


class StructuredDataImporter:
    def __init__(
        self,
        param_root: Path | str = _DEFAULT_PARAM_ROOT,
        source_manifest_path: Path | str = _DEFAULT_SOURCE_MANIFEST,
        *,
        game_version: str = DETAIL_GAME_VERSION,
        verify_hash: bool = True,
    ) -> None:
        self.param_root = Path(param_root).resolve()
        self.source_manifest_path = Path(source_manifest_path).resolve()
        self.game_version = _text(game_version)
        self.verify_hash = bool(verify_hash)
        if self.game_version != DETAIL_GAME_VERSION:
            raise ValueError(f"structured importer only supports game version {DETAIL_GAME_VERSION}")
        self._tables: dict[str, dict[str, dict[str, str]]] = {}
        self._table_paths: dict[str, Path] = {}
        self._table_hashes: dict[str, str] = {}
        self._manifest: dict[str, Any] = {}
        self._source_manifest_sha256 = ""
        self._captured_at = "unknown"
        self._extractor_version = "unknown"

    @property
    def table_paths(self) -> tuple[Path, ...]:
        if not self._tables:
            self._load_tables()
        return tuple(self._table_paths[name] for name in STRUCTURED_TABLE_ORDER)

    @property
    def input_manifest(self) -> StructuredDataManifest:
        if not self._tables:
            self._load_tables()
        return StructuredDataManifest(
            game_version=self.game_version,
            source_manifest_sha256=self._source_manifest_sha256,
            table_hashes={name: self._table_hashes[name] for name in STRUCTURED_TABLE_ORDER},
            table_rows={name: len(self._tables[name]) for name in STRUCTURED_TABLE_ORDER},
        )

    def load(
        self, entities: Iterable[Entity | Mapping[str, Any]]
    ) -> StructuredDataImportResult:
        self._load_tables()
        selected_entities = tuple(entities)
        raw_entities: list[StructuredEntity] = []
        raw_facts: list[StructuredFact] = []
        issues: list[StructuredIssue] = []
        region_refs: dict[int, list[ParamSourceRef]] = {}

        for table_name, kind, key_prefix in (
            ("BonfireWarpParam", "grace", "grace"),
            ("WorldMapPointParam", "map_point", "map_point"),
        ):
            for record_id, row in sorted(self._tables[table_name].items(), key=lambda item: int(item[0])):
                if record_id == "0":
                    continue
                name = _text(row.get("paramdexName"))
                if not name:
                    issues.append(
                        _issue("missing_name", table_name, record_id, "paramdexName", "named canonical location was not emitted")
                    )
                    continue
                area_no = _int(row.get("areaNo"), -1)
                source_ref = self._source_ref(table_name, record_id)
                entity_key = f"er:{key_prefix}:{record_id}"
                payload: dict[str, Any] = {
                    "area_no": area_no,
                    "grid_x": _int(row.get("gridXNo")),
                    "grid_z": _int(row.get("gridZNo")),
                    "position": {
                        "x": _float_or_none(row.get("posX")),
                        "y": _float_or_none(row.get("posY")),
                        "z": _float_or_none(row.get("posZ")),
                    },
                    "disabled": bool(_int(row.get("disableParam_NT"))),
                }
                if table_name == "BonfireWarpParam":
                    payload.update(
                        {
                            "is_warp_destination": True,
                            "event_flag_id": _int(row.get("eventflagId")),
                            "bonfire_entity_id": _int(row.get("bonfireEntityId")),
                            "subcategory_id": _int(row.get("bonfireSubCategoryId")),
                            "text_id": _int(row.get("textId1"), -1),
                        }
                    )
                else:
                    payload.update(
                        {
                            "event_flag_id": _int(row.get("eventFlagId")),
                            "icon_id": _int(row.get("iconId")),
                            "is_area_icon": bool(_int(row.get("isAreaIcon"))),
                            "entry_type": _int(row.get("entryFEType")),
                            "text_ids": tuple(
                                value
                                for value in (_int(row.get("textId1"), -1), _int(row.get("textId3"), -1))
                                if value >= 0
                            ),
                        }
                    )
                raw_entities.append(self._entity(entity_key, kind, record_id, name, payload, (source_ref,)))
                if area_no < 0:
                    issues.append(
                        _issue("sentinel_reference", table_name, record_id, "areaNo", "location has no usable area reference", area_no)
                    )
                    continue
                region_key = f"er:region:{area_no}"
                region_refs.setdefault(area_no, []).append(source_ref)
                raw_facts.append(
                    self._fact("located_in_region", entity_key, region_key, {"area_no": area_no}, (source_ref,))
                )

        for area_no, refs in sorted(region_refs.items()):
            raw_entities.append(
                self._entity(
                    f"er:region:{area_no}",
                    "region",
                    str(area_no),
                    f"Area {area_no}",
                    {"area_no": area_no},
                    tuple(refs),
                )
            )

        buddy_rows = self._tables["BuddyParam"]
        buddy_groups: dict[int, list[str]] = {}
        for record_id, row in sorted(buddy_rows.items(), key=lambda item: int(item[0])):
            buddy_id = _int(record_id)
            if buddy_id <= 0:
                continue
            name = _text(row.get("paramdexName"))
            npc_id = _int(row.get("npcParamId"), -1)
            if not name or npc_id < 0:
                issues.append(
                    _issue(
                        "missing_name" if not name else "sentinel_reference",
                        "BuddyParam",
                        record_id,
                        "paramdexName" if not name else "npcParamId",
                        "summon row is retained in the raw input count but is not a canonical summon",
                        None if not name else npc_id,
                    )
                )
                continue
            source_ref = self._source_ref("BuddyParam", record_id)
            entity_key = f"er:buddy:{record_id}"
            raw_entities.append(
                self._entity(
                    entity_key,
                    "summon",
                    record_id,
                    name,
                    {
                        "npc_param_id": npc_id,
                        "npc_think_param_id": _int(row.get("npcThinkParamId"), -1),
                        "ridden_npc_param_id": _int(row.get("npcParamId_ridden"), -1),
                        "trigger_sp_effect_id": _int(row.get("triggerSpEffectId"), -1),
                    },
                    (source_ref,),
                )
            )
            buddy_groups.setdefault(buddy_id - (buddy_id % 100), []).append(entity_key)

        goods_rows = self._tables["EquipParamGoods"]
        spirit_count = 0
        for entity in sorted(selected_entities, key=lambda value: self._entity_text(value, "entity_id")):
            if self._entity_text(entity, "entity_type") != "spirit_ash":
                continue
            spirit_count += 1
            entity_id = self._entity_text(entity, "entity_id")
            game_id = self._entity_text(entity, "game_id")
            goods_id = game_id.rsplit(":", 1)[-1]
            goods = goods_rows.get(goods_id)
            if goods is None:
                issues.append(_issue("orphan_reference", "EquipParamGoods", goods_id, "id", "spirit ash entity has no goods row", goods_id))
                continue
            reference_id = _int(goods.get("refId_default"), -1)
            group_id = self._buddy_group_id(reference_id)
            if group_id is None:
                issues.append(_issue("sentinel_reference", "EquipParamGoods", goods_id, "refId_default", "unsupported spirit-ash reference namespace", reference_id))
                continue
            targets = buddy_groups.get(group_id, [])
            if not targets:
                issues.append(_issue("orphan_reference", "EquipParamGoods", goods_id, "refId_default", "resolved BuddyParam group is missing", group_id))
                continue
            goods_ref = self._source_ref("EquipParamGoods", goods_id)
            for target in targets:
                buddy_ref = next(item.source_refs[0] for item in raw_entities if item.entity_key == target)
                raw_facts.append(
                    self._fact(
                        "spirit_ash_summons",
                        entity_id,
                        target,
                        {"goods_id": goods_id, "goods_reference_id": reference_id, "buddy_group_id": group_id},
                        (goods_ref, buddy_ref),
                    )
                )

        buddy_stone_links = 0
        for record_id, row in sorted(self._tables["BuddyStoneParam"].items(), key=lambda item: int(item[0])):
            buddy_id = _int(row.get("buddyId"))
            if buddy_id <= 0:
                continue
            buddy_stone_links += 1
            target_key = f"er:buddy:{buddy_id}"
            if not any(item.entity_key == target_key for item in raw_entities):
                issues.append(_issue("orphan_reference", "BuddyStoneParam", record_id, "buddyId", "BuddyStoneParam references a missing BuddyParam row", buddy_id))

        canonical_entities, entity_issues = self._dedupe_entities(raw_entities)
        valid_endpoints = {
            self._entity_text(entity, "entity_id") for entity in selected_entities
        }
        valid_endpoints.update(entity.entity_key for entity in canonical_entities)
        endpoint_checked_facts: list[StructuredFact] = []
        for fact in raw_facts:
            missing = next(
                (
                    endpoint
                    for endpoint in (fact.source_entity_key, fact.target_entity_key)
                    if endpoint not in valid_endpoints
                ),
                None,
            )
            if missing is None:
                endpoint_checked_facts.append(fact)
                continue
            ref = fact.source_refs[0]
            issues.append(
                _issue(
                    "orphan_reference",
                    ref.table,
                    ref.record_id,
                    "fact_endpoint",
                    "canonical fact endpoint was not published",
                    missing,
                )
            )
        canonical_facts, fact_issues = self._dedupe_facts(endpoint_checked_facts)
        issues.extend(entity_issues)
        issues.extend(fact_issues)
        issues = sorted({item.issue_key: item for item in issues}.values(), key=lambda item: item.issue_key)
        manifest = self.input_manifest
        counts = {
            "raw_rows": sum(manifest.table_rows.values()),
            "raw_bonfire_rows": manifest.table_rows["BonfireWarpParam"],
            "raw_map_point_rows": manifest.table_rows["WorldMapPointParam"],
            "raw_buddy_rows": manifest.table_rows["BuddyParam"],
            "raw_buddy_stone_rows": manifest.table_rows["BuddyStoneParam"],
            "spirit_ash_entities_seen": spirit_count,
            "canonical_entities": len(canonical_entities),
            "canonical_facts": len(canonical_facts),
            "issues": len(issues),
            "buddy_stone_links": buddy_stone_links,
        }
        return StructuredDataImportResult(
            entities=tuple(canonical_entities),
            facts=tuple(canonical_facts),
            issues=tuple(issues),
            manifest=manifest,
            counts=counts,
        )

    def _buddy_group_id(self, reference_id: int) -> int | None:
        return buddy_group_id(reference_id)

    def _load_tables(self) -> None:
        if self._tables:
            return
        try:
            manifest = self.source_manifest_path.read_bytes()
            raw = json.loads(manifest.decode("utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise StructuredDataImportError(f"invalid structured source manifest: {exc}") from exc
        source = raw.get("canonical_source") if isinstance(raw, dict) else None
        if not isinstance(source, dict) or raw.get("schema_version") != 1:
            raise StructuredDataImportError("structured source manifest must use schema_version=1 and declare canonical_source")
        descriptors = {
            _text(item.get("name")): item
            for item in raw.get("tables", ())
            if isinstance(item, dict) and item.get("name")
        }
        for name, descriptor in _REVIEWED_TABLE_DESCRIPTORS.items():
            descriptors.setdefault(name, descriptor)
        missing = [name for name in STRUCTURED_TABLE_ORDER if name not in descriptors]
        if missing:
            raise StructuredDataImportError("source manifest is missing tables: " + ", ".join(missing))
        tables, paths, hashes = {}, {}, {}
        for name in STRUCTURED_TABLE_ORDER:
            descriptor = descriptors[name]
            relative = Path(_text(descriptor.get("path")))
            candidates = (relative.resolve(),) if relative.is_absolute() else (
                (self.param_root / relative).resolve(),
                (self.source_manifest_path.parent / relative).resolve(),
                (_ROOT / relative).resolve(),
            )
            path = next((candidate for candidate in candidates if candidate.is_file()), candidates[0])
            if not path.is_relative_to(self.param_root):
                raise StructuredDataImportError(f"allow-listed table escapes param root: {name}")
            expected_hash = _text(descriptor.get("sha256")).lower()
            try:
                root, actual_hash = read_param_xml(path)
            except (OSError, ET.ParseError) as exc:
                raise StructuredDataImportError(f"cannot parse {name}: {exc}") from exc
            if self.verify_hash and actual_hash != expected_hash:
                raise StructuredDataImportError(f"hash mismatch for {name}")
            rows: dict[str, dict[str, str]] = {}
            allowed = STRUCTURED_FIELD_WHITELIST[name]
            for element in root.findall("./rows/row"):
                record_id = _text(element.attrib.get("id"))
                if not record_id or record_id in rows:
                    raise StructuredDataImportError(f"{name} has a missing or duplicate row ID")
                rows[record_id] = {
                    key: value for key, value in element.attrib.items() if key in allowed
                }
            declared_rows = _int(descriptor.get("rows"), -1)
            if declared_rows != len(rows):
                raise StructuredDataImportError(f"row count mismatch for {name}: {len(rows)} != {declared_rows}")
            tables[name], paths[name], hashes[name] = rows, path, actual_hash
            del root
        self._source_manifest_sha256 = hashlib.sha256(manifest).hexdigest()
        self._captured_at = _text(raw.get("generated_at")) or "unknown"
        self._extractor_version = _text(source.get("extractor")) or "unknown"
        self._manifest = raw
        self._table_paths, self._table_hashes = paths, hashes
        # _tables is also the completion flag used on retry.
        self._tables = tables

    def _source_ref(self, table: str, record_id: str) -> ParamSourceRef:
        return ParamSourceRef(
            source_id="local_regulation",
            table=table,
            record_id=record_id,
            revision="sha256:" + self._table_hashes[table],
            captured_at=self._captured_at,
            game_version=self.game_version,
            extractor_version=self._extractor_version,
        )

    @staticmethod
    def _entity_text(entity: Entity | Mapping[str, Any], field: str) -> str:
        return _text(entity.get(field)) if isinstance(entity, Mapping) else _text(getattr(entity, field, ""))

    @staticmethod
    def _unique_refs(refs: Iterable[ParamSourceRef]) -> tuple[ParamSourceRef, ...]:
        return tuple(sorted({(ref.table, ref.record_id, ref.revision): ref for ref in refs}.values(), key=lambda ref: (ref.table, ref.record_id, ref.revision)))

    def _entity(self, key: str, kind: str, authoritative_id: str, name: str, payload: dict[str, Any], refs: tuple[ParamSourceRef, ...]) -> StructuredEntity:
        core = {"entity_key": key, "entity_kind": kind, "authoritative_id": authoritative_id, "name_en": name, "payload": payload}
        return StructuredEntity(**core, source_refs=self._unique_refs(refs), content_hash=hashlib.sha256(_canonical(core).encode("utf-8")).hexdigest())

    def _fact(self, fact_type: str, source: str, target: str, payload: dict[str, Any], refs: tuple[ParamSourceRef, ...]) -> StructuredFact:
        identity = [fact_type, source, target]
        core = {"fact_type": fact_type, "source_entity_key": source, "target_entity_key": target, "payload": payload}
        return StructuredFact(
            fact_key="fact:" + hashlib.sha256(_canonical(identity).encode("utf-8")).hexdigest()[:32],
            **core,
            source_refs=self._unique_refs(refs),
            content_hash=hashlib.sha256(_canonical(core).encode("utf-8")).hexdigest(),
        )

    def _dedupe_entities(self, values: Iterable[StructuredEntity]) -> tuple[list[StructuredEntity], list[StructuredIssue]]:
        merged: dict[str, StructuredEntity] = {}
        conflicts: set[str] = set()
        issues: list[StructuredIssue] = []
        for value in sorted(values, key=lambda item: (item.entity_key, item.content_hash)):
            current = merged.get(value.entity_key)
            if current is None:
                merged[value.entity_key] = value
            elif current.content_hash == value.content_hash:
                merged[value.entity_key] = current.model_copy(update={"source_refs": self._unique_refs((*current.source_refs, *value.source_refs))})
            else:
                conflicts.add(value.entity_key)
                issues.append(_issue("entity_conflict", value.source_refs[0].table, value.source_refs[0].record_id, "entity_key", "canonical entity key has conflicting content", value.entity_key))
        return [value for key, value in sorted(merged.items()) if key not in conflicts], issues

    def _dedupe_facts(self, values: Iterable[StructuredFact]) -> tuple[list[StructuredFact], list[StructuredIssue]]:
        merged: dict[str, StructuredFact] = {}
        conflicts: set[str] = set()
        issues: list[StructuredIssue] = []
        for value in sorted(values, key=lambda item: (item.fact_key, item.content_hash)):
            current = merged.get(value.fact_key)
            if current is None:
                merged[value.fact_key] = value
            elif current.content_hash == value.content_hash:
                merged[value.fact_key] = current.model_copy(update={"source_refs": self._unique_refs((*current.source_refs, *value.source_refs))})
            else:
                conflicts.add(value.fact_key)
                issues.append(_issue("fact_conflict", value.source_refs[0].table, value.source_refs[0].record_id, "fact_key", "canonical fact key has conflicting content", value.fact_key))
        return [value for key, value in sorted(merged.items()) if key not in conflicts], issues


__all__ = [
    "STRUCTURED_FIELD_WHITELIST",
    "STRUCTURED_TABLE_ORDER",
    "StructuredDataImportError",
    "StructuredDataImporter",
    "buddy_group_id",
]

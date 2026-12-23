"""Source-bound Convergence normalization, retaining raw inputs separately.

FMG patch order follows the message-table patch model (base, DLC1, DLC2;
null does not replace text, empty text does). Conflicting occurrences remain
unresolved. No vanilla inputs, names, row labels or reviewed mappings are read.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any
import xml.etree.ElementTree as ET

from elden_rag.domain.p0 import Entity, NumericStat, SourceRef, TextDocument, WeaponSkillBinding
from elden_rag.domain.detail_mechanics import MechanicalRecord
from elden_rag.ingest.detail_mechanics import (
    DetailParamImporter, PARAM_IMPORT_WHITELIST, _ParamRow, _ParamTable, _parse_scalar,
)
from elden_rag.ingest.structured_data import StructuredDataImporter, STRUCTURED_FIELD_WHITELIST
from elden_rag.storage.detail_builder import DetailSQLiteBuilder, DetailDataQualityReport
from elden_rag.storage.sqlite_builder import BuildIntegrityError
from elden_rag.ingest.equipment import project_equipment, ATTRIBUTE_FIELDS, ATTACK_FIELDS
from elden_rag.ingest.convergence_places import collect_place_bindings, place_enrichments
from elden_rag.ingest.convergence_affinities import affinity_groups
from elden_rag.ingest.convergence_sources import collect_assets, npc_bindings, acquisition_records, guide_acquisitions
from elden_rag.ingest.convergence_npc_display import merge_npc_display
from elden_rag.domain.item_categories import item_category


DATASET = "convergence"
VERSION = "3.0.2.0"
FORMULA = "convergence-regulation-11711000-v1"
EMPTY_NAMES = {"", "%null%", "dummy", "dlc dummy", "[error]", "<error>", "<?null?>", "(dummytext)", "*****"}


def display_text(value: str) -> str:
    """Remove recognized FMG font markup for presentation, never execute HTML."""
    return re.sub(r"</?font\b[^>]*>", "", value, flags=re.IGNORECASE).strip()


def sha256(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def save_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path: Path, records: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in records:
            stream.write((row.model_dump_json() if hasattr(row, "model_dump_json") else json.dumps(row, ensure_ascii=False)) + "\n")


@dataclass(frozen=True)
class TextRow:
    table: str
    record_id: str
    text: str | None
    source_file: str
    row_index: int
    layer: int


def read_texts(root: Path, language: str) -> tuple[dict[tuple[str, str], TextRow], list[dict[str, Any]]]:
    return read_text_directory(root / 'decoded/msg' / language, root / 'decoded')


def read_text_directory(directory: Path, relative_to: Path) -> tuple[dict[tuple[str, str], TextRow], list[dict[str, Any]]]:
    candidates: dict[tuple[str, str], dict[int, list[TextRow]]] = defaultdict(lambda: defaultdict(list))
    issues = []
    for path in sorted(directory.rglob("*.fmg.xml")):
        table = path.name.removesuffix(".fmg.xml")
        match = re.fullmatch(r"(.+?)(?:_dlc0([12]))?", table)
        family, layer = match[1], int(match[2] or 0)
        for index, node in enumerate(ET.parse(path).getroot().findall("./entries/text")):
            text = node.text or ""
            if text == "%null%":
                text = None
            row = TextRow(family, node.attrib["id"], text,
                          path.relative_to(relative_to).as_posix(), index, layer)
            candidates[(family, row.record_id)][layer].append(row)
    resolved = {}
    for key, layers in sorted(candidates.items()):
        for layer in sorted(layers, reverse=True):
            rows = [row for row in layers[layer] if row.text is not None]
            if not rows:
                continue
            # A derived view can retain identical provenance occurrences; raw rows
            # are neither rewritten nor globally deduplicated.
            if len({row.text for row in rows}) != 1:
                issues.append({"kind": "conflicting_text", "table": key[0], "id": key[1], "layer": layer,
                               "occurrences": len(rows), "status": "unresolved"})
            else:
                resolved[key] = rows[0]
            break
    return resolved, issues


def read_param(root: Path, name: str, fields: frozenset[str] | None = None, *, duplicate_issues: list | None = None) -> _ParamTable:
    path = root / f"{name}.param.xml"
    tree = ET.parse(path).getroot()
    definitions = {node.attrib["name"]: node.attrib for node in tree.findall("./fields/field")}
    selected = fields if fields is not None else frozenset(definitions)
    defaults = {key: _parse_scalar(definitions[key].get("defaultValue"), definitions[key].get("type")) for key in selected if key in definitions}
    rows, duplicates = {}, set()
    for node in tree.findall("./rows/row"):
        key = node.attrib["id"]
        if key in rows or key in duplicates:
            if duplicate_issues is None:
                raise ValueError(f"duplicate parameter identity in {name}: {key}")
            if key not in duplicates:
                duplicate_issues.append({"kind": "conflicting_parameter_row", "table": name, "id": key})
            duplicates.add(key)
            rows.pop(key, None)
            continue
        values = {key: _parse_scalar(node.attrib[key], definitions.get(key, {}).get("type")) if key in node.attrib else defaults.get(key) for key in selected}
        rows[key] = _ParamRow(key, values, dict(defaults))
    return _ParamTable(name, path, sha256(path), rows, defaults)


def validate_manifest(path: Path) -> dict[str, Any]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    source = manifest.get("canonical_source", {})
    if manifest.get("dataset_id") != DATASET or manifest.get("package_version") != VERSION or source.get("regulation_version_code") != 11711000:
        raise ValueError("unsupported or foreign Convergence source manifest")
    if not re.fullmatch(r"[a-f0-9]{64}", source.get("sha256", "")):
        raise ValueError("Convergence regulation binding is missing")
    return manifest


def prune_non_primary_form_documents(
    entities: list[Entity],
    documents: list[TextDocument],
) -> tuple[list[Entity], list[TextDocument], dict[str, int]]:
    """Keep primary-identity retrieval docs only; preserve non-primary entities for detail/aliases."""
    pruned_entities = 0
    candidate_removed: set[str] = set()
    kept_referenced: set[str] = set()
    updated: list[Entity] = []
    for entity in entities:
        is_non_primary_form = (
            entity.identity_id is not None
            and not entity.identity_primary
            and (
                (entity.form_id or "").startswith(("affinity:", "reinforcement:"))
                or entity.identity_id.startswith("er:identity:entry:convergence:goods-appearance:")
            )
        )
        if is_non_primary_form:
            pruned_entities += 1
            candidate_removed.update(entity.evidence_document_ids)
            updated.append(entity.model_copy(update={"evidence_document_ids": ()}))
        else:
            kept_referenced.update(entity.evidence_document_ids)
            updated.append(entity)
    removed_ids = candidate_removed - kept_referenced
    kept_documents = [doc for doc in documents if doc.id not in removed_ids]
    report = {
        "pruned_non_primary_form_entities": pruned_entities,
        "pruned_non_primary_form_documents": len(documents) - len(kept_documents),
    }
    return updated, kept_documents, report


def group_goods_appearance_replacements(
    entities: list[Entity], table: _ParamTable, parameter_ref: Any,
) -> list[Entity]:
    """Give a Goods record and its verified display replacement one article."""
    by_id = {row.entity_id.removeprefix("er:goods:"): row for row in entities
             if row.entity_id.startswith("er:goods:")}
    replacements = {key: str(row.values["appearanceReplaceItemId"]) for key, row in table.rows.items()
                    if isinstance(row.values.get("appearanceReplaceItemId"), int)
                    and row.values["appearanceReplaceItemId"] > 0}
    inbound = Counter(replacements.values())
    updates = {}
    for key, target in replacements.items():
        primary, replacement = by_id.get(key), by_id.get(target)
        if not primary or not replacement or key == target or target not in table.rows:
            continue
        if key in inbound or target in replacements or inbound[target] != 1:
            continue
        if primary.identity_id or replacement.identity_id or not primary.description or not primary.name_zh:
            continue
        fields = ("entity_type", "subcategory", "name_zh", "name_en", "description")
        if any(getattr(primary, name) != getattr(replacement, name) for name in fields):
            continue
        identity = f"er:identity:entry:convergence:goods-appearance:{key}"
        refs = (parameter_ref(table.name, key), parameter_ref(table.name, target))
        for entity in (primary, replacement):
            updates[entity.entity_id] = entity.model_copy(update={
                "identity_id": identity, "identity_primary": entity is primary,
                "source_refs": tuple(dict.fromkeys((*entity.source_refs, *refs))),
            })
    return [updates.get(entity.entity_id, entity) for entity in entities]


def reinforcement_groups(table: _ParamTable, named_ids: set[str], issues: list[dict]) -> dict[str, tuple[str, int]]:
    """Group complete named summon chains; retain unnamed inbound references as gaps."""
    rows = {key: row for key, row in table.rows.items() if key in named_ids and row.values.get("goodsType") in {7, 8}}
    unnamed_inbound = [{"id": key, "target": str(row.values["reinforceGoodsId"])} for key, row in table.rows.items()
                       if key not in named_ids and row.values.get("goodsType") in {7, 8}
                       and str(row.values.get("reinforceGoodsId")) in rows]
    if unnamed_inbound:
        issues.append({"kind": "unnamed_reinforcement_inbound", "records": unnamed_inbound})
    neighbors: dict[str, set[str]] = defaultdict(set)
    invalid: set[str] = set()
    for key, row in rows.items():
        target = row.values.get("reinforceGoodsId", -1)
        if target == -1:
            continue
        destination = str(target)
        if destination not in rows or destination == key:
            invalid.add(key)
            neighbors[key]
        else:
            neighbors[key].add(destination)
            neighbors[destination].add(key)
    result, visited = {}, set()
    for key in sorted(neighbors, key=int):
        if key in visited:
            continue
        pending, members = [key], set()
        while pending:
            current = pending.pop()
            if current in members:
                continue
            members.add(current)
            pending.extend(neighbors[current] - members)
        visited.update(members)
        incoming = Counter(str(rows[item].values.get("reinforceGoodsId", -1)) for item in members)
        roots = [item for item in members if incoming[item] == 0]
        if (members & invalid or not members <= named_ids or len(roots) != 1
                or any(incoming[item] > 1 for item in members)
                or len({rows[item].values["goodsType"] for item in members}) != 1):
            issues.append({"kind": "reinforcement_chain_unresolved", "ids": sorted(members, key=int)})
            continue
        chain, current = [], roots[0]
        while current in members and current not in chain:
            chain.append(current)
            current = str(rows[current].values.get("reinforceGoodsId", -1))
        if current != "-1" or len(chain) != len(members):
            issues.append({"kind": "reinforcement_chain_unresolved", "ids": sorted(members, key=int)})
            continue
        if len(chain) > 1:
            result.update({item: (chain[0], level) for level, item in enumerate(chain)})
    return result


def normalize(raw_root: Path, output: Path) -> dict[str, Any]:
    raw_root, output = raw_root.resolve(), output.resolve()
    if output.exists() or output.is_relative_to(raw_root) or raw_root.is_relative_to(output):
        raise ValueError("normalization requires a new independent output directory")
    parameter_root = raw_root / "decoded/regulation-bin"
    chinese, issues = read_texts(raw_root, "zhocn")
    english, english_issues = read_texts(raw_root, "engus")
    issues.extend(english_issues)
    families = {
        "Weapon": ("weapon", "EquipParamWeapon", "weapon"),
        "Protector": ("protector", "EquipParamProtector", "armor"),
        "Accessory": ("accessory", "EquipParamAccessory", "talisman"),
        "Goods": ("goods", "EquipParamGoods", "item"),
        "Gem": ("gem", "EquipParamGem", "ash_of_war"),
        "Arts": ("skill", "SwordArtsParam", "skill"),
        "Npc": ("npc", None, "npc"), "Place": ("place", None, "location"),
    }
    tables = {name: read_param(parameter_root, name) for name in {row[1] for row in families.values() if row[1]}
              | {"Magic", "ReinforceParamWeapon", "BonfireWarpParam", "WorldMapPointParam", "BonfireWarpSubCategoryParam",
                 "NpcParam", "ItemLotParam_map", "ShopLineupParam", "EquipMtrlSetParam", "GestureParam"}}
    tables["ItemLotParam_enemy"] = read_param(parameter_root, "ItemLotParam_enemy", duplicate_issues=issues)
    named_goods = {key[1] for key, value in chinese.items() if key[0] == "GoodsName"
                   and display_text(value.text or "").casefold() not in EMPTY_NAMES
                   and not (key[1] in tables["Magic"].rows and tables["Magic"].rows[key[1]].values.get("ezStateBehaviorType") in {0, 1})
                   and not re.match(r"^(?:\[error\]|\[dummy\]|<error>)", display_text(value.text or ""), re.I)}
    reinforcement = reinforcement_groups(tables["EquipParamGoods"], named_goods, issues)
    required = set(PARAM_IMPORT_WHITELIST) | set(STRUCTURED_FIELD_WHITELIST) | set(tables)
    descriptors = []
    for name in sorted(required):
        path = parameter_root / f"{name}.param.xml"
        descriptors.append({"name": name, "path": path.name, "sha256": sha256(path),
                            "rows": len(ET.parse(path).getroot().findall("./rows/row"))})
    output.mkdir(parents=True, exist_ok=False)
    source_manifest_path = output / "source-manifest.json"
    save_json(source_manifest_path, {"schema_version": 1, "dataset_id": DATASET, "package_version": VERSION,
        "generated_at": "2026-10-25", "canonical_source": {"sha256": sha256(raw_root / "sources/mod/regulation.bin"),
            "regulation_version_code": 11711000, "extractor": "WitchyBND-2.15/raw-preserved"}, "tables": descriptors})
    entities, documents, stats = [], [], []
    text_hashes: dict[str, str] = {}
    def text_hash(file: str) -> str:
        if file not in text_hashes:
            text_hashes[file] = sha256(raw_root / "decoded" / file)
        return text_hashes[file]
    def reference(row: TextRow) -> SourceRef:
        language_suffix = ":en" if "engus/" in row.source_file else ""
        return SourceRef(source_id=f"convergence:{row.table}:{row.record_id}:{row.layer}{language_suffix}", kind="fact",
            path=f"local://convergence/{row.source_file}#row={row.row_index}", revision="sha256:" + text_hash(row.source_file),
            captured_at="2026-10-25", game_version=f"convergence-{VERSION}",
            license="专有游戏与 Mod 原文", usage_restrictions="local-full")
    def map_parameter_ref(table: str, key: str) -> SourceRef:
        return SourceRef(source_id=f"convergence:{table}:{key}", kind="fact", path=f"local://convergence/{table}#{key}",
            revision="sha256:" + tables[table].sha256, captured_at="2026-10-25", game_version=f"convergence-{VERSION}",
            license="专有游戏与 Mod 参数", usage_restrictions="local-full")
    place_bindings, ui_state_keys, place_issues = collect_place_bindings(tables, chinese, display_text, reference, map_parameter_ref)
    issues.extend(place_issues)
    asset_hashes = {}
    def asset_ref(path: Path, locator: str) -> SourceRef:
        relative = path.relative_to(raw_root / "decoded-assets").as_posix()
        if relative not in asset_hashes:
            asset_hashes[relative] = sha256(path)
        return SourceRef(source_id=f"convergence:asset:{relative}:{locator}", kind="fact",
            path=f"local://convergence/decoded-assets/{relative}#{locator}", revision="sha256:" + asset_hashes[relative],
            captured_at="2026-10-25", game_version=f"convergence-{VERSION}",
            license="专有游戏与 Mod 地图和事件", usage_restrictions="local-full")
    treasures, placements, healthbars = collect_assets(raw_root, asset_ref)
    npc_links = npc_bindings(tables["NpcParam"], placements, healthbars)
    gestures = defaultdict(list)
    for key, row in tables['GestureParam'].rows.items():
        if isinstance(row.values.get('itemId'), int) and row.values['itemId'] >= 0:
            gestures[str(row.values['itemId'])].append(key)
    for family, (prefix, param_name, default_kind) in families.items():
        record_ids = sorted({key[1] for key in chinese if key[0] == family + "Name"}, key=int)
        for record_id in record_ids:
            title = chinese[(family + "Name", record_id)]
            name = display_text(title.text or "")
            if (family + "Name", record_id) in ui_state_keys:
                continue
            if name.casefold() in EMPTY_NAMES:
                continue
            if re.match(r"^(?:\[error\]|\[dummy\]|<error>)", name, re.IGNORECASE):
                issues.append({"kind": "placeholder_name", "family": family, "id": record_id, "source_file": title.source_file})
                continue
            entity_id = f"er:{prefix}:{record_id}"
            parameter = tables[param_name].rows.get(record_id) if param_name else None
            if (family == "Weapon" and parameter is None and record_id.isdigit()
                    and int(record_id) % 10000 != 0):
                base_weapon_id = str((int(record_id) // 10000) * 10000)
                if base_weapon_id in tables["EquipParamWeapon"].rows or ("WeaponName", base_weapon_id) in chinese:
                    issues.append({
                        "kind": "orphan_weapon_affinity_text",
                        "entity_id": entity_id,
                        "base_id": base_weapon_id,
                        "id": record_id,
                        "source_file": title.source_file,
                    })
                    continue
            if (family == "Goods" and parameter is None and record_id.isdigit()
                    and 200 <= int(record_id) <= 235):
                has_active_flask = any(
                    str(fid) in tables["EquipParamGoods"].rows
                    and ("GoodsName", str(fid)) in chinese
                    and display_text(chinese[("GoodsName", str(fid))].text or "") == name
                    for fid in range(1000, 1076)
                )
                if has_active_flask:
                    issues.append({
                        "kind": "orphan_legacy_flask_text",
                        "entity_id": entity_id,
                        "id": record_id,
                        "source_file": title.source_file,
                    })
                    continue
            values = parameter.values if parameter else {}
            kind, subcategory = default_kind, default_kind
            game_id = f"{family}:{record_id}" if parameter else None
            if family == "Weapon":
                if values.get("wepType") in {65, 67, 69, 90}:
                    kind = "shield"
                elif values.get("wepType") in {81, 83, 85, 86}:
                    subcategory = "arrow" if values.get("wepType") in {81, 83} else "bolt"
            if family == "Goods":
                magic = tables["Magic"].rows.get(record_id)
                # Named Goods rows can collide with unrelated Magic IDs (8000
                # is a stonesword key). These spell categories are from this
                # Mod's own Goods/Magic rows, including its extended schools.
                if magic and magic.values.get("ezStateBehaviorType") in {0, 1} and values.get('goodsType') in {None, 5, 16, 17, 18}:
                    kind = "sorcery" if magic.values["ezStateBehaviorType"] == 0 else "incantation"
                    game_id = f"Goods:{record_id}"
                    values = magic.values
                elif values.get("goodsType") in {7, 8}:
                    kind = "spirit_ash"
                elif values.get("goodsType") in {2, 14}:
                    kind = "material"
                elif values.get("isConsume") == 1:
                    kind = "consumable"
                subcategory = kind
            if not parameter and param_name:
                issues.append({"kind": "name_without_parameter", "entity_id": entity_id, "table": param_name, "id": record_id})
            npc_link = npc_links.get(record_id) if family == "Npc" else None
            if family == "Npc":
                if npc_link and npc_link["kind"]:
                    kind = subcategory = npc_link["kind"]
                else:
                    issues.append({"kind": "npc_classification_unresolved", "entity_id": entity_id, "id": record_id})
            body_rows = [chinese[key] for suffix in ("Caption", "Info", "Info2", "Effect", "Dialog") if (key := (family + suffix, record_id)) in chinese and chinese[key].text and chinese[key].text.strip().casefold() not in EMPTY_NAMES]
            description = "\n\n".join(display_text(row.text) for row in body_rows if row.text.strip().casefold() not in EMPTY_NAMES) or None
            en = english.get((family + "Name", record_id))
            name_en = display_text(en.text) if en and en.text and en.text.strip().casefold() not in EMPTY_NAMES else None
            english_rows = [english[key] for suffix in ("Name", "Caption", "Info", "Info2", "Effect", "Dialog")
                            if (key := (family + suffix, record_id)) in english
                            and english[key].text and english[key].text.strip().casefold() not in EMPTY_NAMES]
            refs = [reference(title), *(reference(row) for row in (*body_rows, *english_rows))]
            if family == 'Goods' and record_id in gestures:
                subcategory = 'items.gestures'
                refs.extend(map_parameter_ref('GestureParam', key) for key in gestures[record_id])
            document_id = f"convergence:entry:{prefix}:{record_id}"
            fragment_ids = (*tuple(f"{document_id}:{row.table}" for row in (title, *body_rows)),
                            *tuple(f"{document_id}:{row.table}:en" for row in english_rows))
            subcategory = item_category({"entity_type": kind, "subcategory": subcategory,
                                         "name_zh": name, "description": description}) or subcategory
            chain = reinforcement.get(record_id) if family == "Goods" and kind == "spirit_ash" else None
            entity = Entity(schema_version=1, entity_id=entity_id, game_id=game_id, entity_type=kind,
                subcategory=subcategory, name_zh=name, name_en=name_en, aliases=(), is_dlc=None,
                identity_id=f"er:identity:entry:convergence:goods:{chain[0]}" if chain else None,
                identity_primary=chain is not None and chain[1] == 0,
                form_id=f"reinforcement:{chain[1]}" if chain else None,
                form_aliases=tuple(value for value in (name, name_en) if value) if chain and chain[1] > 0 else (),
                description=description, verification_status="verified_by_game_id" if game_id else "verified_source_record_identity",
                evidence_document_ids=fragment_ids, source_refs=tuple(refs))
            entities.append(entity)
            for fragment in (title, *body_rows):
                documents.append(TextDocument(schema_version=1, id=f"{document_id}:{fragment.table}", category="法魂词条", subcategory=kind,
                    language="zh-CN", title=name, text=fragment.text,
                    metadata={"dataset_id": DATASET, "package_version": VERSION, "source_layer": fragment.layer,
                              "content_scope": "unresolved", "publicly_releasable": False},
                    source={"dataset": DATASET, "file": fragment.source_file, "license": "专有游戏与 Mod 内容",
                            "record_ids": [record_id], "repository_url": None, "revision": "sha256:" + text_hash(fragment.source_file),
                            "table": fragment.table, "url": f"local://convergence/{fragment.source_file}#row={fragment.row_index}"}))
            for fragment in english_rows:
                documents.append(TextDocument(schema_version=1, id=f"{document_id}:{fragment.table}:en", category="法魂词条", subcategory=kind,
                    language="en", title=name_en or name, text=fragment.text,
                    metadata={"dataset_id": DATASET, "package_version": VERSION, "source_layer": fragment.layer,
                              "content_scope": "unresolved", "publicly_releasable": False},
                    source={"dataset": DATASET, "file": fragment.source_file, "license": "专有游戏与 Mod 内容",
                            "record_ids": [record_id], "repository_url": None, "revision": "sha256:" + text_hash(fragment.source_file),
                            "table": fragment.table, "url": f"local://convergence/{fragment.source_file}#row={fragment.row_index}"}))
            if parameter or kind in {"sorcery", "incantation"}:
                # Include only directly sourced numeric fields; equipment damage
                # and dependencies are separately projected in detail records.
                numeric = {}
                for source, label in (("weight", "重量"), ("attackBasePhysics", "基础物理攻击"),
                    ("attackBaseMagic", "基础魔力攻击"), ("attackBaseFire", "基础火攻击"),
                    ("attackBaseThunder", "基础雷攻击"), ("attackBaseDark", "基础圣攻击"),
                    ("mp", "消耗专注值"), ("slotLength", "记忆格数")):
                    if isinstance(values.get(source), (int, float)):
                        numeric[label] = values[source]
                if kind == "spirit_ash" and isinstance(values.get("consumeMP"), (int, float)) and values["consumeMP"] >= 0:
                    numeric["消耗专注值"] = values["consumeMP"]
                if chain:
                    numeric["强化等级"] = chain[1]
                actual_table = "Magic" if kind in {"sorcery", "incantation"} else param_name
                parameter_ref = SourceRef(source_id=f"convergence:{actual_table}:{record_id}", kind="fact",
                    path=f"local://convergence/{param_name}#{record_id}", revision="sha256:" + tables[param_name].sha256,
                    captured_at="2026-10-25", game_version=f"convergence-{VERSION}", license="专有游戏与 Mod 参数", usage_restrictions="local-full")
                # A spell uses the actual Magic row rather than its goods metadata.
                if kind in {"sorcery", "incantation"}:
                    parameter_ref = parameter_ref.model_copy(update={"source_id": f"convergence:Magic:{record_id}",
                        "path": f"local://convergence/Magic#{record_id}", "revision": "sha256:" + tables["Magic"].sha256})
                if numeric:
                    numeric_id = document_id + ":numeric"
                    actual_table = "Magic" if kind in {"sorcery", "incantation"} else param_name
                    documents.append(TextDocument(schema_version=1, id=numeric_id, category="法魂参数", subcategory=kind,
                        language="zh-CN", title=name, text=f"{name}：自身参数基础值（不含角色加成或实战伤害）：" + json.dumps(numeric, ensure_ascii=False),
                        metadata={"dataset_id": DATASET, "package_version": VERSION, "content_scope": "unresolved", "publicly_releasable": False},
                        source={"dataset": DATASET, "file": f"regulation-bin/{actual_table}.param.xml", "license": "专有游戏与 Mod 参数",
                                "record_ids": [record_id], "repository_url": None, "revision": parameter_ref.revision,
                                "table": actual_table, "url": parameter_ref.path}))
                    entities[-1] = entity.model_copy(update={"evidence_document_ids": (*fragment_ids, numeric_id)})
                damage, requirements, scaling, upgrade = None, None, None, chain[1] if chain else None
                numeric_refs = [parameter_ref]
                if family == "Weapon" and parameter:
                    requirements = {key: values.get("proper" + suffix) for key, suffix in ATTRIBUTE_FIELDS.items()}
                    rate = tables["ReinforceParamWeapon"].rows.get(str(values.get("reinforceTypeId")))
                    if rate:
                        upgrade = 0
                        damage = {key: values["attackBase" + suffix] * rate.values[suffix.lower() + "AtkRate"]
                            if isinstance(values.get("attackBase" + suffix), (int, float)) and isinstance(rate.values.get(suffix.lower() + "AtkRate"), (int, float)) else None
                            for key, suffix in ATTACK_FIELDS.items()}
                        scaling = {key: values["correct" + suffix] * rate.values["correct" + suffix + "Rate"] / 100
                            if isinstance(values.get("correct" + suffix), (int, float)) and isinstance(rate.values.get("correct" + suffix + "Rate"), (int, float)) else None
                            for key, suffix in ATTRIBUTE_FIELDS.items()}
                        numeric_refs.append(parameter_ref.model_copy(update={"source_id": f"convergence:ReinforceParamWeapon:{rate.record_id}",
                            "path": f"local://convergence/ReinforceParamWeapon#{rate.record_id}", "revision": "sha256:" + tables["ReinforceParamWeapon"].sha256}))
                elif kind in {"sorcery", "incantation"}:
                    requirements = {"intelligence": values.get("requirementIntellect"), "faith": values.get("requirementFaith"), "arcane": values.get("requirementLuck")}
                stats.append(NumericStat(schema_version=1, entity_id=entity_id, game_version=f"convergence-{VERSION}", context="shared",
                    damage_types=damage, requirements=requirements, scaling=scaling, weight=values.get("weight"),
                    fp_cost=(values["consumeMP"] if isinstance(values.get("consumeMP"), (int, float)) and values["consumeMP"] >= 0 else None)
                        if kind == "spirit_ash" else values.get("mp"),
                    stamina_cost=values.get("stamina"), status_buildup=None, upgrade_level=upgrade, affinity=None, source_refs=tuple(numeric_refs)))
    weapon_names = {e.entity_id.rsplit(":", 1)[1]: e.name_zh for e in entities
                    if e.entity_id.startswith("er:weapon:") and e.name_zh}
    weapon_names_en = {e.entity_id.rsplit(":", 1)[1]: e.name_en for e in entities
                       if e.entity_id.startswith("er:weapon:") and e.name_en}
    affinities = affinity_groups(tables["EquipParamWeapon"], weapon_names, issues, names_en=weapon_names_en)
    for index, entity in enumerate(entities):
        key = entity.entity_id.rsplit(":", 1)[1]
        affinity = affinities.get(key) if entity.entity_id.startswith("er:weapon:") else None
        if affinity:
            root_id, modifier = affinity
            ref = map_parameter_ref("EquipParamWeapon", key)
            entity = entity.model_copy(update={"identity_id":f"er:identity:entry:convergence:weapon:{root_id}",
                "identity_primary":key == root_id,"form_id":f"affinity:{modifier}",
                "form_aliases":tuple(v for v in (entity.name_zh,entity.name_en) if v) if key != root_id else (),
                "source_refs":(*entity.source_refs,ref)})
        link = npc_links.get(key) if entity.entity_id.startswith("er:npc:") else None
        if link:
            refs = [*(map_parameter_ref("NpcParam", row.record_id) for row in link["rows"]), *link["asset_refs"]]
            unique = {ref.source_id: ref for ref in refs}
            doc_id = f"convergence:entry:npc:{key}:binding"
            if unique:
                first = next(iter(unique.values()))
                documents.append(TextDocument(schema_version=1,id=doc_id,category="法魂人物参数",subcategory=entity.entity_type,
                    language="zh-CN",title=entity.name_zh or entity.name_en or entity.entity_id,
                    text=f"{entity.name_zh or entity.name_en}：{link['reason']} 已绑定 {len(link['rows'])} 条 NPC 参数；不同配置的数值不能混用。",
                    metadata={"dataset_id":DATASET,"source_refs":[r.model_dump(mode="json") for r in unique.values()],"publicly_releasable":False},
                    source={"dataset":DATASET,"file":"regulation-bin/NpcParam.param.xml" if link["rows"] else first.path,
                        "record_ids":[row.record_id for row in link["rows"]],"revision":first.revision,
                        "table":"NpcParam" if link["rows"] else "EMEVD","license":first.license,"url":first.path,"repository_url":None}))
                entity = entity.model_copy(update={"source_refs":tuple({r.source_id:r for r in (*entity.source_refs,*refs)}.values()),
                    "evidence_document_ids":(*entity.evidence_document_ids,doc_id)})
        entities[index] = entity
    acquisitions, acquisition_issues = acquisition_records(entities,tables,treasures,map_parameter_ref)
    issues.extend(acquisition_issues)
    guide_rows, guide_issues = guide_acquisitions(entities, documents)
    acquisitions.extend(guide_rows)
    issues.extend(guide_issues)
    by_acquisition = defaultdict(list)
    for row in acquisitions:
        by_acquisition[(row.entity_id,row.acquisition_type)].append(row)
    entity_index = {e.entity_id:i for i,e in enumerate(entities)}
    for (entity_id, acquisition_type), rows in sorted(by_acquisition.items()):
        entity = entities[entity_index[entity_id]]
        sample = sorted(rows, key=lambda row: "convergence_in_game_guide" not in row.source_tags)[:3]
        refs = {ref.source_id:ref for row in sample for ref in row.source_refs}
        first = next(iter(refs.values()))
        doc_id = f"convergence:entry:{entity_id.removeprefix('er:')}:acquisition:{acquisition_type}"
        labels = {
            "merchant": "购买线索",
            "enemy_drop": "NPC 掉落线索",
            "chest": "宝箱线索",
            "pickup": "拾取线索",
            "unknown": "获取线索",
            "remembrance_exchange": "追忆兑换配置",
        }
        snippets = list(dict.fromkeys(condition["summary_zh"] for row in sample for condition in (*row.prerequisites,*(row.requirements or ()))))
        documents.append(TextDocument(schema_version=1,id=doc_id,category="法魂获取配置",subcategory=entity.entity_type,
            language="zh-CN",title=entity.name_zh or entity.name_en or entity.entity_id,
            text=f"{entity.name_zh or entity.name_en}：{labels.get(acquisition_type, '获取线索')}，共有 {len(rows)} 条来源配置。示例：" + "\n".join(snippets),
            metadata={"dataset_id":DATASET,"source_refs":[ref.model_dump(mode="json") for ref in refs.values()],"publicly_releasable":False},
            source={"dataset":DATASET,"file":first.path,"record_ids":[row.local_param_row_id for row in sample],
                "revision":first.revision,"table":"Acquisition","license":first.license,"url":first.path,"repository_url":None}))
        entities[entity_index[entity_id]] = entity.model_copy(update={"evidence_document_ids":(*entity.evidence_document_ids,doc_id)})
    geography = place_enrichments(entities, place_bindings)
    geography_by_id = {row["entity_id"]: row for row in geography}
    for index, entity in enumerate(entities):
        enrichment = geography_by_id.get(entity.entity_id)
        if not enrichment:
            continue
        rows = place_bindings[entity.entity_id.rsplit(":", 1)[1]]
        sources = {ref.source_id: ref for row in rows for ref in row["sources"]}
        document_id = f"convergence:entry:place:{entity.entity_id.rsplit(':', 1)[1]}:geography"
        first = next(iter(sources.values()))
        table_name, record_id = first.source_id.removeprefix("convergence:").split(":", 1)
        documents.append(TextDocument(schema_version=1, id=document_id, category="法魂地点参数", subcategory="location",
            language="zh-CN", title=entity.name_zh or entity.name_en or entity.entity_id,
            text=f"{entity.name_zh or entity.name_en}：" + enrichment["section"]["data"]["coverage_note"]
                + "\n标记参考位置：" + json.dumps(enrichment["section"]["data"]["positions"], ensure_ascii=False),
            metadata={"dataset_id": DATASET, "source_refs": [ref.model_dump(mode="json") for ref in sources.values()],
                      "content_scope": "unresolved", "publicly_releasable": False},
            source={"dataset": DATASET, "file": f"regulation-bin/{table_name}.param.xml", "license": "专有游戏与 Mod 参数",
                    "record_ids": [record_id], "repository_url": None, "revision": first.revision,
                    "table": table_name, "url": first.path}))
        entities[index] = entity.model_copy(update={"source_refs": tuple({ref.source_id: ref for ref in (*entity.source_refs, *sources.values())}.values()),
            "evidence_document_ids": (*entity.evidence_document_ids, document_id)})
    entities = group_goods_appearance_replacements(entities, tables["EquipParamGoods"], map_parameter_ref)
    entities, documents, geography, npc_display_merge = merge_npc_display(entities, documents, geography)
    entities, documents, form_doc_prune = prune_non_primary_form_documents(entities, documents)
    class_report: dict[str, int] = {"classes": 0, "guide_items_total": 0, "guide_items_bound": 0}
    if (parameter_root / "CharaInitParam.param.xml").is_file():
        from elden_rag.ingest.starting_classes import build_convergence_starting_classes

        tables["CharaInitParam"] = read_param(parameter_root, "CharaInitParam")
        class_entities, class_docs, class_enrichments, class_report = build_convergence_starting_classes(
            tables["CharaInitParam"],
            chinese,
            english,
            entities,
            reference,
            map_parameter_ref,
            text_hash,
            dataset=DATASET,
            version=VERSION,
        )
        entities.extend(class_entities)
        documents.extend(class_docs)
        geography.extend(class_enrichments)
    save_json(output / "npc-display-merge.json", npc_display_merge)
    save_json(output / "data/normalized/enrichments.json", geography)
    p0 = output / "data/p0"
    write_jsonl(p0 / "entities.jsonl", sorted(entities, key=lambda row: row.entity_id))
    write_jsonl(p0 / "pve_stats.jsonl", stats)
    by_id = {entity.entity_id: entity for entity in entities}
    bindings = []
    for entity in entities:
        if not entity.entity_id.startswith("er:weapon:") or not entity.game_id:
            continue
        row_id = entity.entity_id.rsplit(":", 1)[1]
        row = tables["EquipParamWeapon"].rows[row_id]
        skill_id = str(row.values.get("swordArtsParamId"))
        target = f"er:skill:{skill_id}"
        if target not in by_id or skill_id not in tables["SwordArtsParam"].rows:
            continue
        origin = tables["EquipParamWeapon"].rows.get(str(row.values.get("originEquipWep")), row)
        replaceable = bool(
            origin.values.get("gemMountType") == 2
            and origin.values.get("disableGemAttr") == 0
        )
        refs = tuple(SourceRef(source_id=f"convergence:{table}:{key}", kind="fact", path=f"local://convergence/{table}#{key}",
            revision="sha256:" + tables[table].sha256, captured_at="2026-10-25", game_version=f"convergence-{VERSION}",
            license="专有游戏与 Mod 参数", usage_restrictions="local-full") for table, key in (("EquipParamWeapon", row_id), ("SwordArtsParam", skill_id)))
        bindings.append(WeaponSkillBinding(schema_version=1, relation_id=f"convergence:skill:{row_id}:{skill_id}",
            weapon_entity_id=entity.entity_id, skill_entity_id=target, binding_kind="built_in", is_primary=True,
            is_replaceable=replaceable, compatibility_category="current_parameter_configuration", source_refs=refs))
    write_jsonl(p0 / "weapon_skill_relations.jsonl", bindings)
    write_jsonl(p0 / "acquisitions.jsonl", acquisitions)
    for name in ("theme_tags", "character_relationships", "reviews"):
        write_jsonl(p0 / f"{name}.jsonl", [])
    write_jsonl(output / "data/normalized/documents.jsonl", documents)
    save_json(p0 / "quality_report.json", {"schema_version": 1, "counts": {
        "entities.jsonl": len(entities), "pve_stats.jsonl": len(stats), "acquisitions.jsonl": len(acquisitions),
        "theme_tags.jsonl": 0, "character_relationships.jsonl": 0, "reviews.jsonl": 0,
        "weapon_skill_relations.jsonl": len(bindings)},
        "legacy_source_audit": {"legacy_documents": {"documents_total": len(documents)}},
        "confirmed_gaps": [f"{key}: {value}" for key, value in sorted(Counter(row["kind"] for row in issues).items())]})
    save_json(output / "normalization-report.json", {"dataset_id": DATASET, "entities": len(entities), "documents": len(documents),
        "bound_location_entries": sum(row["entity_id"].startswith("er:place:") for row in geography),
        "npc_reference_marker_entries": sum(row["entity_id"].startswith("er:npc:") for row in geography),
        "excluded_ui_state_labels": len(ui_state_keys),
        "reinforcement_groups": len({root for root, _ in reinforcement.values()}), "reinforcement_members": len(reinforcement),
        "numeric_rows": len(stats), "counts_by_type": dict(Counter(row.entity_type for row in entities)),
        "npc_parameter_names_bound":sum(e.entity_id.startswith("er:npc:") and bool(npc_links.get(e.entity_id.rsplit(":",1)[1],{}).get("rows")) for e in entities),
        "npc_source_names_bound":sum(e.entity_id.startswith("er:npc:") and e.entity_id.rsplit(":",1)[1] in npc_links for e in entities),
        "acquisitions":len(acquisitions),"acquisition_entities":len({r.entity_id for r in acquisitions}),
        "affinity_groups":len({root for root,_ in affinities.values()}),"affinity_members":len(affinities),
        "primary_identity_doc_prune": form_doc_prune,
        "starting_classes": class_report,
        "npc_display_merge": {key: value for key, value in npc_display_merge.items() if key not in {"groups", "place_to_npc"}},
        "weapon_skill_bindings": len(bindings),
        "issues_by_kind": dict(Counter(row["kind"] for row in issues)), "issues": issues,
        "raw_deduplicated": False, "vanilla_compared": False, "patch_policy": "base-dlc1-dlc2/non-null-overlay-v1"})
    return {"entities": len(entities), "documents": len(documents), "numeric_rows": len(stats)}


class ConvergenceParamImporter(DetailParamImporter):
    """Reuse the field/formula projection only with a separate Mod binding."""
    def __init__(self, param_root: Path, source_manifest_path: Path) -> None:
        super().__init__(param_root=param_root, source_manifest_path=source_manifest_path)
        validate_manifest(self.source_manifest_path)
        self.game_version = f"convergence-{VERSION}/regulation-11711000"
        self.gaps: list[dict[str, str]] = []

    def _load_tables(self) -> None:
        if self._tables:
            return
        raw = validate_manifest(self.source_manifest_path)
        descriptors = {row["name"]: row for row in raw["tables"]}
        self._manifest = raw
        self._source_manifest_sha256 = sha256(self.source_manifest_path)
        self._extractor_version = raw["canonical_source"]["extractor"]
        self._captured_at = raw["generated_at"]
        for name, allowed in PARAM_IMPORT_WHITELIST.items():
            table = read_param(self.param_root, name, allowed)
            if table.sha256 != descriptors[name]["sha256"] or len(table.rows) != descriptors[name]["rows"]:
                raise ValueError(f"Convergence parameter source mismatch: {name}")
            self._tables[name] = table
        self._table_descriptors = descriptors

    def _normalize_row(self, row: Any, table_name: str, kind: str):
        if table_name != "EquipParamWeapon":
            return super()._normalize_row(row, table_name, kind)
        # Preserve each named Param identity as its own configuration. Never
        # synthesize Mod affinity relationships from vanilla row offsets.
        equipment = project_equipment(row, kind, self._tables, self._source_ref, include_affinities=False)
        refs = {(table_name, row.record_id): self._source_ref(table_name, row.record_id)}
        for variant in equipment["rows"]:
            for source in variant["source_refs"]:
                refs[(source["table"], source["record_id"])] = self._source_ref(source["table"], source["record_id"])
        scaling = {"base_attribute_scaling": {key: value / 100 if isinstance(value := row.values.get("correct" + suffix), (int, float)) else None for key, suffix in ATTRIBUTE_FIELDS.items()}}
        origin = self._tables["EquipParamWeapon"].rows.get(str(row.values.get("originEquipWep")), row)
        infusion_enabled = origin.values.get("gemMountType") in {1, 2} and origin.values.get("disableGemAttr") == 0
        computed = {"formula_version": FORMULA, "inputs": {"parameter_configuration": row.record_id, "infusion_enabled": infusion_enabled},
                    "status": "partial", "equipment": equipment,
                    "reason": "装备自身数值；角色加成、实战伤害与跨参数质变对应关系未计算。"}
        return self._weapon_base(row, kind), {}, scaling, computed, (), tuple(refs[key] for key in sorted(refs))

    def _records_for_entity(self, entity: Any, entity_id: str, game_id: str, kind: str) -> list[MechanicalRecord]:
        try:
            return super()._records_for_entity(entity, entity_id, game_id, kind)
        except ValueError as error:
            # Broken dependencies cannot erase independently sourced base values.
            prefix, record_id = game_id.split(":", 1)
            table = {"Weapon": "EquipParamWeapon", "Protector": "EquipParamProtector", "Accessory": "EquipParamAccessory", "Goods": "Magic"}[prefix]
            row = self._tables[table].rows[record_id]
            base = self._weapon_base(row, kind) if prefix == "Weapon" else self._armor_base(row) if prefix == "Protector" else self._talisman_base(row) if prefix == "Accessory" else self._spell_base(row, kind)
            self.gaps.append({"entity_id": entity_id, "reason": str(error)})
            return [MechanicalRecord(record_id="detail:" + hashlib.sha256(entity_id.encode()).hexdigest()[:32],
                entity_id=entity_id, detail_kind=kind, game_version=self.game_version, context="shared", base=base,
                computed={"formula_version": FORMULA, "inputs": {"dependency_status": "unresolved"}, "status": "unavailable"},
                source_refs=(self._source_ref(table, record_id),))]


class ConvergenceStructuredImporter(StructuredDataImporter):
    def _buddy_group_id(self, reference_id: int) -> int | None:
        # No original game's manually reviewed DLC groups are used for a Mod.
        candidate = reference_id * 100
        return candidate if 0 < reference_id < 20_000_000 and str(candidate) in self._tables["BuddyParam"] else None

    def __init__(self, param_root: Path, source_manifest_path: Path) -> None:
        super().__init__(param_root, source_manifest_path)
        validate_manifest(self.source_manifest_path)
        self.game_version = f"convergence-{VERSION}/regulation-11711000"

    def _load_tables(self) -> None:
        if self._tables:
            return
        raw = validate_manifest(self.source_manifest_path)
        descriptors = {row["name"]: row for row in raw["tables"]}
        self._manifest = raw
        self._captured_at, self._extractor_version = raw["generated_at"], raw["canonical_source"]["extractor"]
        for name, allowed in STRUCTURED_FIELD_WHITELIST.items():
            table = read_param(self.param_root, name, allowed)
            if table.sha256 != descriptors[name]["sha256"] or len(table.rows) != descriptors[name]["rows"]:
                raise ValueError(f"Convergence structured source mismatch: {name}")
            # Paramdex/editor names are not game text. Their absence remains a
            # source gap; no vanilla reviewed labels or DLC lookup maps enter.
            self._tables[name] = {key: {field: str(value) for field, value in row.values.items() if value is not None} for key, row in table.rows.items()}
            self._table_paths[name], self._table_hashes[name] = table.path, table.sha256


class ConvergenceDetailBuilder(DetailSQLiteBuilder):
    def __init__(self, *, rag_manifest_path: Path, **kwargs: Any) -> None:
        self.rag_manifest_path = rag_manifest_path.resolve()
        super().__init__(**kwargs)
        self.detail_importer = ConvergenceParamImporter(Path(kwargs["param_root"]), Path(kwargs["source_manifest_path"]))
        self.structured_importer = ConvergenceStructuredImporter(Path(kwargs["param_root"]), Path(kwargs["source_manifest_path"]))

    def _load_assets(self):
        from elden_rag.storage import ReadOnlyRepository
        assets = super()._load_assets()
        with ReadOnlyRepository.open_manifest(self.rag_manifest_path) as repository:
            return replace(assets, build_id=repository.build_id)

    def _rag_baseline(self, assets):
        manifest = json.loads(self.rag_manifest_path.read_text(encoding="utf-8"))
        documents_hash, chunks_hash = sha256(self.documents_path), sha256(self.rag_build_dir / "chunks.jsonl")
        expected_documents = next(row["sha256"] for row in manifest["input_manifest"]["files"] if row["role"] == "documents")
        expected_chunks = next(row["sha256"] for row in manifest["source_artifacts"] if row["path"].endswith("/chunks.jsonl"))
        if (manifest["build_id"] != assets.build_id or expected_documents != documents_hash or expected_chunks != chunks_hash
                or manifest["counts"]["chunks"] != len(assets.chunks)
                or manifest["counts"]["p0_documents"] != len(assets.snapshot.documents)):
            raise BuildIntegrityError("Convergence detail inputs differ from their RAG baseline")
        return {"build_id": assets.build_id, "build_manifest_sha256": sha256(self.rag_manifest_path),
                "manifest_sha256": manifest["manifest_sha256"], "database_sha256": manifest["database_sha256"],
                "documents_sha256": documents_hash, "chunks_sha256": chunks_hash,
                "document_count": len(assets.snapshot.documents), "chunk_count": len(assets.chunks)}

    def _quality_report(self, **values: Any) -> DetailDataQualityReport:
        imported, assets = values["detail_import"], values["assets"]
        entity_map = {row.entity_id: row for row in assets.snapshot.entities}
        owners = set(entity_map)
        if not owners or not imported.records or imported.rejected:
            raise BuildIntegrityError("Convergence canonical/mechanical input is incomplete")
        checked = 0
        for row in imported.records:
            if row.entity_id not in owners or row.game_version != self.detail_importer.game_version:
                raise BuildIntegrityError("foreign Convergence mechanical record")
            for source in row.source_refs:
                if source.revision != "sha256:" + imported.manifest.table_hashes[source.table]:
                    raise BuildIntegrityError("mechanical provenance differs from selected parameters")
            # Locate the actual source by entity game_id: source_refs are sorted.
            entity = entity_map[row.entity_id]
            prefix, record_id = entity.game_id.split(":", 1)
            table = {"Weapon": "EquipParamWeapon", "Protector": "EquipParamProtector", "Accessory": "EquipParamAccessory", "Goods": "Magic"}[prefix]
            expected = self.detail_importer._tables[table].rows[record_id].values.get("weight")
            actual = row.base.get("weight")
            if expected is not None and actual is not None and not math.isclose(float(expected), float(actual), abs_tol=1e-6):
                raise BuildIntegrityError("Convergence weight projection differs from source")
            checked += 1
        return DetailDataQualityReport(build_id=values["build_id"], game_version=imported.manifest.game_version,
            counts=values["counts"], table_hashes=values["table_hashes"],
            checks=("convergence_source_binding_verified", "canonical_ownership_verified", "numeric_source_values_verified", "raw_sources_retained"),
            mechanics_goldens={"source_records_checked": checked, "unresolved_dependencies": len(self.detail_importer.gaps)},
            crafting={"enabled": False}, relations={"total": len(assets.snapshot.relationships)},
            structured_data=values["structured_import"].counts, quest={"enabled": False},
            rag_baseline=values["rag_baseline"], public_boundary={"local_only_detail_records": len(imported.records)})

    def _local_source_ref(self) -> SourceRef:
        raw = validate_manifest(self.detail_importer.source_manifest_path)
        return SourceRef(source_id="convergence_regulation", kind="fact", path="local://convergence/regulation.bin",
            revision="sha256:" + raw["canonical_source"]["sha256"], captured_at="2026-10-25",
            game_version=self.detail_importer.game_version, license="专有游戏与 Mod 资料", usage_restrictions="local-full")

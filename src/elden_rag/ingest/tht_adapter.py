"""Standalone standard-knowledge adapter for The Hollow Throne (重回巅峰) standard mode.

Reads only verified WitchyBND XML extractions of standard-mode inputs, never mixes
randomizer files or unreviewed vanilla English text, and writes directly into the
canonical third-normal-form store via ``Writer``.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from typing import Any
import xml.etree.ElementTree as ET

from elden_rag.domain.item_categories import item_category
from elden_rag.ingest.convergence import EMPTY_NAMES, TextRow, display_text, read_param
from elden_rag.ingest.convergence_sources import LOT_TYPES, MATERIAL_TYPES, SHOP_TYPES
from elden_rag.ingest.equipment import AFFINITIES, ATTRIBUTE_FIELDS, project_equipment
from elden_rag.ingest.knowledge import Writer, encode
from elden_rag.ingest.standard_equipment import GROUPS
from elden_rag.ingest.starting_classes import VANILLA_CLASS_IDS, _extract_starting_gear, _extract_stats
from elden_rag.ingest.tht_audit import DATASET_ID, MOD_VERSION, file_sha256
from elden_rag.ingest.tht_placeholders import (
    classify_placeholder_disposition,
    is_placeholder_text,
    resolve_fmg_layer,
    verify_reviewed_mislabeled_evidence,
)


THT_RELEASE_VERSION = "tht-1.17.1-2026.09.28/regulation-11711000"
THT_FORMULA_VERSION = "tht-standard-regulation-11711000-v1"
THT_LICENSE = "专有游戏与重回巅峰 Mod 内容（仅用于学习交流，不作商业用途）"
THT_USAGE_RESTRICTIONS = "local-only"
OMNIPOTENT_SHOP_MIN_ID = 9_080_000

WEAPON_SKILL_COMPATIBILITY: dict[int, tuple[str, str]] = {
    1: ("dagger", "canMountWep_Dagger"),
    3: ("straight_sword", "canMountWep_SwordNormal"),
    5: ("greatsword", "canMountWep_SwordLarge"),
    7: ("colossal_sword", "canMountWep_SwordGigantic"),
    9: ("curved_sword", "canMountWep_SaberNormal"),
    11: ("curved_greatsword", "canMountWep_SaberLarge"),
    13: ("katana", "canMountWep_katana"),
    14: ("twinblade", "canMountWep_SwordDoubleEdge"),
    15: ("thrusting_sword", "canMountWep_SwordPierce"),
    16: ("heavy_thrusting_sword", "canMountWep_RapierHeavy"),
    17: ("axe", "canMountWep_AxeNormal"),
    19: ("greataxe", "canMountWep_AxeLarge"),
    21: ("hammer", "canMountWep_HammerNormal"),
    23: ("great_hammer", "canMountWep_HammerLarge"),
    24: ("flail", "canMountWep_Flail"),
    25: ("spear", "canMountWep_SpearNormal"),
    28: ("great_spear", "canMountWep_SpearHeavy"),
    29: ("halberd", "canMountWep_SpearAxe"),
    31: ("reaper", "canMountWep_Sickle"),
    35: ("fist", "canMountWep_Knuckle"),
    37: ("claw", "canMountWep_Claw"),
    39: ("whip", "canMountWep_Whip"),
    41: ("colossal_weapon", "canMountWep_AxhammerLarge"),
    50: ("light_bow", "canMountWep_BowSmall"),
    51: ("bow", "canMountWep_BowNormal"),
    53: ("greatbow", "canMountWep_BowLarge"),
    55: ("crossbow", "canMountWep_ClossBow"),
    56: ("ballista", "canMountWep_Ballista"),
    57: ("glintstone_staff", "canMountWep_Staff"),
    59: ("dual_catalyst", "canMountWep_Sorcery"),
    61: ("sacred_seal", "canMountWep_Talisman"),
    65: ("small_shield", "canMountWep_ShieldSmall"),
    67: ("medium_shield", "canMountWep_ShieldNormal"),
    69: ("greatshield", "canMountWep_ShieldLarge"),
    87: ("torch", "canMountWep_Torch"),
    88: ("hand_to_hand", "canMountWep_HandToHand"),
    89: ("perfume_bottle", "canMountWep_PerfumeBottle"),
    90: ("thrusting_shield", "canMountWep_ThrustingShield"),
    91: ("throwing_blade", "canMountWep_ThrowingWeapon"),
    92: ("backhand_blade", "canMountWep_ReverseHandSword"),
    93: ("light_greatsword", "canMountWep_LightGreatsword"),
    94: ("great_katana", "canMountWep_GreatKatana"),
    95: ("beast_claw", "canMountWep_BeastClaw"),
}

_FMG_TAG_RE = re.compile(r"</?(?:font|color|size|b|i|u)(?:\s+[^>]*)?>", re.IGNORECASE)
_THT_SCALING_ROW_MIN = 100
_THT_SCALING_ROW_MAX = 119
_FULLWIDTH_GRADE_MAP = str.maketrans("ＵＳＡＢＣＤＥ＋－", "USABCDE+-")


def strip_fmg_rich_text(text: str | None) -> str:
    """Strip FMG rich-text markup (e.g. ``<font color=...>``) while preserving readable text."""
    if not text:
        return ""
    cleaned = _FMG_TAG_RE.sub("", display_text(text))
    cleaned = re.sub(r"[ \t]+", " ", cleaned).strip()
    return cleaned


@dataclass
class _DisplayTexts:
    """Keep rich display strings separate from ordinary FMG identity resolution."""
    effects: dict[str, tuple[int, str]] = field(default_factory=dict)
    menu: dict[str, tuple[int, str]] = field(default_factory=dict)

    def collect(self, relative: Path, root: ET.Element) -> None:
        weapon = relative.match("*WeaponEffect*.fmg.xml")
        if not weapon and not relative.match("*GR_MenuText*.fmg.xml"):
            return
        by_id = self.effects if weapon else self.menu
        # Parent archive or workspace names cannot set the input's DLC layer.
        name = relative.as_posix().lower()
        layer = 2 if "dlc02" in name else 1 if "dlc01" in name else 0
        for node in root.findall("./entries/text"):
            rid = node.attrib.get("id")
            raw = "".join(node.itertext())
            if not rid or not raw or raw.strip() == "%null%":
                continue
            cleaned = strip_fmg_rich_text(raw)
            if not cleaned or (weapon and _is_placeholder(cleaned)):
                continue
            prev = by_id.get(rid)
            if prev is None or layer >= prev[0]:
                by_id[rid] = (layer, cleaned)

    def weapon_effects(self) -> dict[str, str]:
        keys = sorted(self.effects, key=lambda key: int(key) if key.isdigit() else 0)
        return {key: self.effects[key][1] for key in keys}

    def menu_texts(self) -> dict[str, str]:
        return {key: value for key, (_, value) in self.menu.items()}


def _display_files(zh_dir: Path | None, pattern: str) -> _DisplayTexts:
    display = _DisplayTexts()
    if zh_dir is None or not zh_dir.is_dir():
        return display
    for xml_path in sorted(zh_dir.rglob(pattern)):
        try:
            root = ET.parse(xml_path).getroot()
        except ET.ParseError:
            continue
        display.collect(xml_path.relative_to(zh_dir), root)
    return display


def read_tht_weapon_effects(zh_dir: Path | None) -> dict[str, str]:
    """Read and sanitize THT/vanilla passive effect descriptions."""
    return _display_files(zh_dir, "*WeaponEffect*.fmg.xml").weapon_effects()


def read_tht_scaling_thresholds(
    reg_dir: Path | None,
    zh_dir: Path | None = None,
    *,
    menu_texts: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Read THT's 20-tier weapon scaling grade thresholds from ``MenuValueTableParam`` 100..119.

    Returns rows sorted in descending threshold order (highest grade first).
    Does NOT modify shared equipment computation modules.
    """
    if reg_dir is None:
        return []
    param_path = reg_dir / "MenuValueTableParam.param.xml"
    if not param_path.is_file():
        return []
    table = read_param(reg_dir, "MenuValueTableParam", fields=frozenset({"value", "textId", "compareType"}))
    if menu_texts is None:
        menu_texts = _display_files(zh_dir, "*GR_MenuText*.fmg.xml").menu_texts()
    rows: list[dict[str, Any]] = []
    for row_id in range(_THT_SCALING_ROW_MIN, _THT_SCALING_ROW_MAX + 1):
        rec = table.rows.get(str(row_id))
        if rec is None:
            # Vanilla uses contiguous 100..106 (leaving 107..109 absent and 110..119 for unrelated UI IDs),
            # whereas THT populates contiguous 100..119. Stop at the first gap after row 100.
            if rows:
                break
            continue
        val = rec.values.get("value")
        tid = rec.values.get("textId")
        if not isinstance(val, (int, float)):
            continue
        text_id_str = str(int(tid)) if isinstance(tid, (int, float)) else str(tid or "")
        grade = menu_texts.get(text_id_str) or ""
        grade_ascii = grade.translate(_FULLWIDTH_GRADE_MAP).strip() if grade else ""
        rows.append({
            "row_id": row_id,
            "min_value": int(val) if float(val).is_integer() else float(val),
            "text_id": text_id_str,
            "grade": grade or None,
            "grade_ascii": grade_ascii or None,
            "compare_type": rec.values.get("compareType"),
        })
    rows.sort(key=lambda item: (-float(item["min_value"]), int(item["row_id"])))
    return rows


def classify_tht_scaling_grade(
    coefficient: float | int,
    thresholds: list[dict[str, Any]],
) -> str:
    """Classify a raw weapon scaling coefficient using THT's 20-tier MenuValueTableParam thresholds."""
    if not thresholds:
        return "-"
    ordered = sorted(thresholds, key=lambda item: (-float(item["min_value"]), int(item["row_id"])))
    coeff = float(coefficient)
    for tier in ordered:
        if coeff >= float(tier["min_value"]):
            return str(tier.get("grade_ascii") or tier.get("grade") or "-")
    last = ordered[-1]
    return str(last.get("grade_ascii") or last.get("grade") or "-")

_SHOP_COST_CURRENCIES: dict[int, tuple[str, str]] = {
    0: ("merchant", "runes"),
    1: ("merchant", "dragon_heart"),
    2: ("merchant", "starlight_shard"),
    3: ("remembrance_exchange", "remembrance"),
    4: ("ash_duplication", "lost_ashes_of_war"),
    5: ("dragon_communion_exchange", "dragon_heart"),
}

_STATUS_STANDARD_KEY = {
    "poison": "poison",
    "scarlet_rot": "scarlet_rot",
    "bleed": "bleed",
    "frost": "frost",
    "sleep": "sleep",
    "madness": "madness",
    "death_blight": "death",
}


class ThtAdapterError(ValueError):
    """Raised when standard-mode inputs fail integrity or schema checks."""


@dataclass
class SourceStats:
    raw_count: int = 0
    dedup_count: int = 0
    imported_count: int = 0
    rejected_count: int = 0
    unmapped_count: int = 0
    rejection_reasons: Counter[str] = field(default_factory=Counter)

    def to_dict(self) -> dict[str, Any]:
        return {
            "raw_count": self.raw_count,
            "dedup_count": self.dedup_count,
            "imported_count": self.imported_count,
            "rejected_count": self.rejected_count,
            "unmapped_count": self.unmapped_count,
            "rejection_reasons": dict(sorted(self.rejection_reasons.items())),
        }


def _norm_name(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def _is_placeholder(text: str) -> bool:
    return is_placeholder_text(text)


def _read_tht_texts(
    directory: Path, relative_to: Path, *, display: _DisplayTexts | None = None,
) -> tuple[dict[tuple[str, str], TextRow], list[dict[str, Any]]]:
    """Read FMG XML layers (base < dlc01 < dlc02) via audited layer resolution rules."""
    candidates: dict[tuple[str, str], dict[int, list[TextRow]]] = defaultdict(lambda: defaultdict(list))
    issues: list[dict[str, Any]] = []
    for path in sorted(directory.rglob("*.fmg.xml")):
        table = path.name.removesuffix(".fmg.xml")
        match = re.fullmatch(r"(.+?)(?:_dlc0([12]))?", table)
        if not match:
            continue
        family, layer = match[1], int(match[2] or 0)
        root = ET.parse(path).getroot()
        if display is not None:
            display.collect(path.relative_to(directory), root)
        source_file = path.relative_to(relative_to).as_posix()
        for index, node in enumerate(root.findall("./entries/text")):
            text = node.text or ""
            if text == "%null%":
                text = None
            row = TextRow(family, node.attrib["id"], text, source_file, index, layer)
            candidates[(family, row.record_id)][layer].append(row)
        del root
    resolved: dict[tuple[str, str], TextRow] = {}
    for key, layers in sorted(candidates.items()):
        winner, issue = resolve_fmg_layer(layers)
        if issue is not None:
            issues.append(issue)
        elif winner is not None:
            resolved[key] = winner
    return resolved, issues


def _read_tht_display_texts(
    directory: Path, relative_to: Path,
) -> tuple[dict[tuple[str, str], TextRow], list[dict[str, Any]], dict[str, str], dict[str, str]]:
    display = _DisplayTexts()
    texts, issues = _read_tht_texts(directory, relative_to, display=display)
    return texts, issues, display.weapon_effects(), display.menu_texts()


def _record_issue(
    writer: Writer,
    anomalies: list[dict[str, Any]],
    *,
    kind: str,
    source_table: str,
    record_id: str,
    field_name: str,
    value: Any,
    detail: str,
) -> None:
    locator = f"{source_table}#{record_id}"
    issue_key = f"tht:{kind}:{source_table}:{record_id}:{field_name}"
    writer.db.execute(
        "INSERT OR IGNORE INTO import_issues VALUES(?,?,?,?,?,?,?,?)",
        (writer.key, issue_key, kind, source_table, record_id, field_name,
         None if value is None else str(value), detail),
    )
    if len(anomalies) < 500:
        anomalies.append({
            "kind": kind,
            "source_table": source_table,
            "record_id": record_id,
            "field": field_name,
            "locator": locator,
            "value": None if value is None else str(value),
            "detail": detail,
        })


def _make_source_ref(
    *,
    source_id: str,
    path: str,
    revision: str,
    table: str,
    record_id: str,
    dataset_id: str = DATASET_ID,
    release_version: str = THT_RELEASE_VERSION,
    license_str: str = THT_LICENSE,
    usage_restrictions: str = THT_USAGE_RESTRICTIONS,
) -> dict[str, Any]:
    return {
        "dataset": dataset_id,
        "source_id": source_id,
        "kind": "fact",
        "file": path,
        "path": f"local://{dataset_id}/{path}#{record_id}",
        "revision": revision,
        "record_ids": [record_id],
        "table": table,
        "game_version": release_version,
        "license": license_str,
        "usage_restrictions": usage_restrictions,
    }


def _param_source_ref_obj(
    table: str,
    record_id: str,
    table_sha: str,
    *,
    dataset_id: str = DATASET_ID,
    release_version: str = THT_RELEASE_VERSION,
):
    from elden_rag.domain.detail_mechanics import ParamSourceRef

    return ParamSourceRef(
        source_id=f"{dataset_id}:{table}:{record_id}",
        table=table,
        record_id=record_id,
        revision=f"sha256:{table_sha}",
        captured_at="2026-12-20",
        game_version=release_version,
        extractor_version="WitchyBND-3.0.1.0",
        visibility="local_only",
    )


def _spirit_ash_chains(
    goods_table: Any,
    valid_goods_ids: set[str],
) -> dict[str, tuple[str, int]]:
    rows = {
        rid: row
        for rid, row in goods_table.rows.items()
        if rid in valid_goods_ids and row.values.get("goodsType") in {7, 8}
    }
    neighbors: dict[str, set[str]] = defaultdict(set)
    invalid: set[str] = set()
    for rid, row in rows.items():
        nxt = row.values.get("reinforceGoodsId", -1)
        if not isinstance(nxt, int) or nxt == -1:
            continue
        dst = str(nxt)
        if dst not in rows or dst == rid:
            invalid.add(rid)
            neighbors[rid]
        else:
            neighbors[rid].add(dst)
            neighbors[dst].add(rid)

    result: dict[str, tuple[str, int]] = {}
    visited: set[str] = set()
    for rid in sorted(neighbors, key=int):
        if rid in visited:
            continue
        stack, members = [rid], set()
        while stack:
            cur = stack.pop()
            if cur in members:
                continue
            members.add(cur)
            stack.extend(neighbors[cur] - members)
        visited.update(members)
        incoming = Counter(str(rows[m].values.get("reinforceGoodsId", -1)) for m in members)
        roots = [m for m in members if incoming[m] == 0]
        if (members & invalid) or len(roots) != 1 or any(incoming[m] > 1 for m in members):
            continue
        chain, cur = [], roots[0]
        while cur in members and cur not in chain:
            chain.append(cur)
            cur = str(rows[cur].values.get("reinforceGoodsId", -1))
        if cur == "-1" and len(chain) == len(members) and len(chain) > 1:
            for lvl, member_id in enumerate(chain):
                result[member_id] = (chain[0], lvl)
    return result


def _weapon_affinity_groups(
    weapon_table: Any,
    named_weapon_ids: set[str],
) -> dict[str, tuple[str, str]]:
    """Map weapon row_id -> (root_id, affinity_name) using verified originEquipWep & 100-step offsets."""
    groups: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for rid in sorted(named_weapon_ids, key=int):
        row = weapon_table.rows.get(rid)
        if row is None:
            continue
        origin = row.values.get("originEquipWep")
        if not isinstance(origin, int) or origin <= 0:
            continue
        root_id = str(origin)
        if root_id not in named_weapon_ids or root_id not in weapon_table.rows:
            continue
        diff = int(rid) - origin
        if diff == 0:
            groups[root_id].append((rid, "standard"))
        elif diff > 0 and diff % 100 == 0 and (diff // 100) < len(AFFINITIES):
            groups[root_id].append((rid, AFFINITIES[diff // 100]))

    result: dict[str, tuple[str, str]] = {}
    for root_id, members in groups.items():
        if len(members) > 1 and any(m[0] == root_id for m in members):
            for member_id, affinity in members:
                result[member_id] = (root_id, affinity)
    return result


def _goods_appearance_replacement_groups(
    goods_candidates: dict[str, dict[str, Any]],
    goods_table: Any,
    *,
    identity_namespace: str = DATASET_ID,
) -> dict[str, tuple[str, int, tuple[str, str]]]:
    """Group verified 1-to-1 EquipParamGoods.appearanceReplaceItemId pairs under dataset's own identity."""
    replacements = {
        rid: str(row.values["appearanceReplaceItemId"])
        for rid, row in goods_table.rows.items()
        if isinstance(row.values.get("appearanceReplaceItemId"), int)
        and row.values["appearanceReplaceItemId"] > 0
    }
    inbound = Counter(replacements.values())
    grouped: dict[str, tuple[str, int, tuple[str, str]]] = {}
    for key, target in sorted(replacements.items(), key=lambda kv: int(kv[0])):
        primary = goods_candidates.get(key)
        replacement = goods_candidates.get(target)
        if not primary or not replacement or key == target or target not in goods_table.rows:
            continue
        if key in inbound or target in replacements or inbound[target] != 1:
            continue
        if primary["identity_id"] or replacement["identity_id"]:
            continue
        if not primary["name_zh"] or not primary["description"]:
            continue
        if any(
            primary[field] != replacement[field]
            for field in ("entity_type", "subcategory", "name_zh", "name_en", "description")
        ):
            continue
        identity = f"er:identity:entry:{identity_namespace}:goods-appearance:{key}"
        pair = (key, target)
        grouped[key] = (identity, 1, pair)
        grouped[target] = (identity, 0, pair)
    return grouped


def _is_valid_place_id(
    record_id: str,
    referenced_place_ids: set[str],
) -> tuple[bool, str | None]:
    rid = int(record_id)
    if 90000 <= rid <= 90099:
        return False, "map_legend_ui_label"
    if rid >= 9_000_000:
        return False, "map_marker_ui_label"
    if record_id in referenced_place_ids or rid < 90000 or (100000 <= rid < 9_000_000):
        return True, None
    return False, "unclassified_place_id"


def import_tht_standard(
    writer: Writer,
    decoded_standard_root: Path,
    *,
    expected_regulation_sha256: str | None = None,
) -> dict[str, Any]:
    """Import verified The Hollow Throne standard-mode extractions into the standard store."""
    root = decoded_standard_root.resolve()
    return import_regulation_standard(
        writer,
        reg_bin=root / "regulation.bin",
        reg_dir=root / "regulation-bin",
        zh_dir=root / "msg/zhocn",
        tw_dir=root / "msg/zhotw",
        en_dir=None,
        text_relative_root=root,
        dataset_id=DATASET_ID,
        release_version=THT_RELEASE_VERSION,
        formula_version=THT_FORMULA_VERSION,
        license_str=THT_LICENSE,
        usage_restrictions=THT_USAGE_RESTRICTIONS,
        identity_namespace=DATASET_ID,
        route_prefix="tht",
        expected_regulation_sha256=expected_regulation_sha256,
    )


def import_regulation_standard(
    writer: Writer,
    *,
    reg_bin: Path,
    reg_dir: Path,
    zh_dir: Path,
    tw_dir: Path | None = None,
    en_dir: Path | None = None,
    text_relative_root: Path | None = None,
    dataset_id: str = DATASET_ID,
    release_version: str = THT_RELEASE_VERSION,
    formula_version: str = THT_FORMULA_VERSION,
    license_str: str = THT_LICENSE,
    usage_restrictions: str = THT_USAGE_RESTRICTIONS,
    identity_namespace: str = DATASET_ID,
    route_prefix: str = "tht",
    expected_regulation_sha256: str | None = None,
) -> dict[str, Any]:
    """Generic standard-mode regulation+FMG extractor shared by Vanilla 1.17.1 baseline and Mods."""
    reg_bin = reg_bin.resolve()
    reg_dir = reg_dir.resolve()
    zh_dir = zh_dir.resolve()
    tw_dir = tw_dir.resolve() if tw_dir is not None else None
    en_dir = en_dir.resolve() if en_dir is not None else None
    zh_rel_root = text_relative_root.resolve() if text_relative_root is not None else zh_dir.parent

    if not reg_bin.is_file() or not reg_dir.is_dir() or not zh_dir.is_dir():
        raise ThtAdapterError("decoded standard directory is missing regulation.bin, regulation-bin, or msg/zhocn")

    reg_sha = file_sha256(reg_bin)
    if expected_regulation_sha256 and reg_sha != expected_regulation_sha256:
        raise ThtAdapterError(
            f"regulation.bin digest mismatch: expected {expected_regulation_sha256}, got {reg_sha}"
        )

    bnd_xml = reg_dir / "_witchy-bnd4.xml"
    reg_version = ET.parse(bnd_xml).getroot().findtext("version") if bnd_xml.is_file() else None
    if reg_version != "11711000":
        raise ThtAdapterError(f"unsupported regulation version code: {reg_version}")

    stats_by_source: dict[str, SourceStats] = defaultdict(SourceStats)
    anomalies: list[dict[str, Any]] = []

    zh_texts, zh_text_issues, weapon_effect_texts, menu_texts = _read_tht_display_texts(zh_dir, zh_rel_root)
    tw_texts, tw_text_issues = _read_tht_texts(tw_dir, zh_rel_root) if (tw_dir is not None and tw_dir.is_dir()) else ({}, [])
    en_rel_root = en_dir.parent if en_dir is not None else zh_rel_root
    en_texts, en_text_issues = _read_tht_texts(en_dir, en_rel_root) if (en_dir is not None and en_dir.is_dir()) else ({}, [])
    for issue in (*zh_text_issues, *tw_text_issues, *en_text_issues):
        _record_issue(
            writer,
            anomalies,
            kind=issue["kind"],
            source_table=str(issue.get("table", "FMG")),
            record_id=str(issue.get("id", "unknown")),
            field_name="text",
            value=issue.get("occurrences"),
            detail="conflicting non-null FMG entries at same patch layer",
        )

    text_file_hashes: dict[tuple[Path, str], str] = {}

    def text_ref(row: TextRow, *, base_root: Path = zh_rel_root) -> dict[str, Any]:
        hkey = (base_root, row.source_file)
        if hkey not in text_file_hashes:
            text_file_hashes[hkey] = file_sha256(base_root / row.source_file)
        return _make_source_ref(
            source_id=f"{dataset_id}:{row.table}:{row.record_id}:L{row.layer}",
            path=row.source_file,
            revision="sha256:" + text_file_hashes[hkey],
            table=row.table,
            record_id=row.record_id,
            dataset_id=dataset_id,
            release_version=release_version,
            license_str=license_str,
            usage_restrictions=usage_restrictions,
        )

    table_field_whitelists: dict[str, frozenset[str] | None] = {
        "EquipParamWeapon": frozenset({
            "weight", "attackBasePhysics", "attackBaseMagic", "attackBaseFire", "attackBaseThunder", "attackBaseDark",
            "attackBaseStamina", "properStrength", "properAgility", "properMagic", "properFaith", "properLuck",
            "correctStrength", "correctAgility", "correctMagic", "correctFaith", "correctLuck",
            "physGuardCutRate", "magGuardCutRate", "fireGuardCutRate", "thunGuardCutRate", "darkGuardCutRate",
            "staminaGuardDef", "reinforceTypeId", "attackElementCorrectId", "swordArtsParamId",
            "spEffectBehaviorId0", "spEffectBehaviorId1", "spEffectBehaviorId2",
            "residentSpEffectId", "residentSpEffectId1", "residentSpEffectId2",
            "spEffectMsgId0", "spEffectMsgId1", "spEffectMsgId2",
            "wepType", "gemMountType", "disableGemAttr", "originEquipWep", "iconId", "isEnhance",
        }),
        "EquipParamProtector": frozenset({
            "weight", "defensePhysics", "defenseMagic", "defenseFire", "defenseThunder", "defenseDark",
            "defenseSlash", "defenseBlow", "defenseThrust", "neutralDamageCutRate", "slashDamageCutRate",
            "blowDamageCutRate", "thrustDamageCutRate", "magicDamageCutRate", "fireDamageCutRate",
            "thunderDamageCutRate", "darkDamageCutRate", "resistPoison", "resistDisease", "resistBlood",
            "resistCurse", "resistFreeze", "resistSleep", "resistMadness", "toughnessCorrectRate",
            "headEquip", "bodyEquip", "armEquip", "legEquip", "iconIdM", "iconIdF",
        }),
        "EquipParamAccessory": frozenset({
            "weight", "refId", "residentSpEffectId1", "residentSpEffectId2",
            "residentSpEffectId3", "residentSpEffectId4", "iconId",
        }),
        "EquipParamGoods": frozenset({
            "goodsType", "isConsume", "consumeMP", "consumeHP", "reinforceGoodsId",
            "appearanceReplaceItemId", "refId_default", "iconId",
        }),
        "EquipParamGem": frozenset({
            "swordArtsParamId", "iconId",
            *(mount_col for _, mount_col in WEAPON_SKILL_COMPATIBILITY.values()),
        }),
        "Magic": frozenset({
            "ezStateBehaviorType", "mp", "stamina", "slotLength",
            "requirementIntellect", "requirementFaith", "requirementLuck",
        }),
        "SwordArtsParam": frozenset({
            "textId", "useMagicPoint_L1", "useMagicPoint_L2", "useMagicPoint_R1", "useMagicPoint_R2",
        }),
        "ReinforceParamWeapon": frozenset({
            "physicsAtkRate", "magicAtkRate", "fireAtkRate", "thunderAtkRate", "darkAtkRate",
            "correctStrengthRate", "correctAgilityRate", "correctMagicRate", "correctFaithRate", "correctLuckRate",
            "physicsGuardCutRate", "magicGuardCutRate", "fireGuardCutRate", "thunderGuardCutRate", "darkGuardCutRate",
            "staminaGuardDefRate", "spEffectId1", "spEffectId2", "spEffectId3",
        }),
        "EquipParamCustomWeapon": frozenset({"baseWepId", "gemId", "reinforceLv"}),
        "SpEffectParam": frozenset({
            "poizonAttackPower", "diseaseAttackPower", "bloodAttackPower", "freezeAttackPower",
            "sleepAttackPower", "madnessAttackPower", "curseAttackPower", "spCategory",
        }),
        "CharaInitParam": frozenset({
            "soulLv", "baseVit", "baseWil", "baseEnd", "baseStr", "baseDex", "baseMag", "baseFai", "baseLuc",
            "equip_Wep_Right", "equip_Subwep_Right", "equip_Wep_Left", "equip_Subwep_Left",
            "equip_Helm", "equip_Armer", "equip_Gaunt", "equip_Leg",
            "equip_Arrow", "arrowNum", "equip_SubArrow", "subArrowNum", "equip_Bolt", "boltNum",
            *(f"equip_Spell_{i:02d}" for i in range(1, 8)),
            *(f"item_{i:02d}" for i in range(1, 11)),
            *(f"itemNum_{i:02d}" for i in range(1, 11)),
            *(f"secondaryItem_{i:02d}" for i in range(1, 7)),
            *(f"secondaryItemNum_{i:02d}" for i in range(1, 7)),
        }),
        "ShopLineupParam": frozenset({
            "equipId", "equipType", "value", "costType", "sellQuantity", "eventFlag_forRelease",
            "eventFlag_forStock", "mtrlId", "setNum",
        }),
        "ShopLineupParam_Recipe": frozenset({
            "equipId", "equipType", "setNum", "mtrlId", "eventFlag_forRelease",
        }),
        "EquipMtrlSetParam": frozenset({
            *(f"materialId{i:02d}" for i in range(1, 7)),
            *(f"materialCate{i:02d}" for i in range(1, 7)),
            *(f"itemNum{i:02d}" for i in range(1, 7)),
        }),
        "ItemLotParam_map": frozenset({
            "getItemFlagId", "cumulateReset",
            *(f"lotItemId{i:02d}" for i in range(1, 9)),
            *(f"lotItemCategory{i:02d}" for i in range(1, 9)),
            *(f"lotItemNum{i:02d}" for i in range(1, 9)),
            *(f"lotItemBasePoint{i:02d}" for i in range(1, 9)),
            *(f"cumulateLotPoint{i:02d}" for i in range(1, 9)),
        }),
        "ItemLotParam_enemy": frozenset({
            "cumulateReset",
            *(f"lotItemId{i:02d}" for i in range(1, 9)),
            *(f"lotItemCategory{i:02d}" for i in range(1, 9)),
            *(f"lotItemNum{i:02d}" for i in range(1, 9)),
            *(f"lotItemBasePoint{i:02d}" for i in range(1, 9)),
            *(f"cumulateLotPoint{i:02d}" for i in range(1, 9)),
        }),
        "NpcParam": frozenset({"nameId", "itemLotId_enemy", "itemLotId_map"}),
        "BonfireWarpParam": frozenset({"textId1", "bonfireSubCategoryId"}),
        "WorldMapPointParam": frozenset({"textId1", "textId3"}),
        "BuddyParam": frozenset({"npcParamId"}),
        "GestureParam": frozenset({"itemId"}),
    }
    duplicate_param_issues: list[dict[str, Any]] = []
    tables = {}
    for table_name, allowed_fields in table_field_whitelists.items():
        t_issues: list[dict[str, Any]] = []
        tables[table_name] = read_param(reg_dir, table_name, fields=allowed_fields, duplicate_issues=t_issues)
        duplicate_param_issues.extend(t_issues)
        for dup in t_issues:
            stats_by_source[table_name].rejected_count += 1
            stats_by_source[table_name].rejection_reasons["duplicate_param_row"] += 1
            _record_issue(
                writer,
                anomalies,
                kind="duplicate_param_row",
                source_table=table_name,
                record_id=str(dup["id"]),
                field_name="id",
                value=dup["id"],
                detail="duplicate parameter row quarantined",
            )

    def param_ref(table_name: str, record_id: str) -> dict[str, Any]:
        return _make_source_ref(
            source_id=f"{dataset_id}:{table_name}:{record_id}",
            path=f"regulation-bin/{table_name}.param.xml",
            revision="sha256:" + tables[table_name].sha256,
            table=table_name,
            record_id=record_id,
            dataset_id=dataset_id,
            release_version=release_version,
            license_str=license_str,
            usage_restrictions=usage_restrictions,
        )

    def param_ref_obj(table_name: str, record_id: str):
        return _param_source_ref_obj(
            table_name, record_id, tables[table_name].sha256,
            dataset_id=dataset_id, release_version=release_version,
        )

    # Pre-compute referenced Place IDs from BonfireWarpParam & WorldMapPointParam
    referenced_place_ids: set[str] = set()
    for row in tables["BonfireWarpParam"].rows.values():
        tid = row.values.get("textId1")
        if isinstance(tid, int) and tid > 0:
            referenced_place_ids.add(str(tid))
    for row in tables["WorldMapPointParam"].rows.values():
        for col in ("textId1", "textId3"):
            tid = row.values.get(col)
            if isinstance(tid, int) and tid > 0:
                referenced_place_ids.add(str(tid))

    gestures_by_goods: dict[str, list[str]] = defaultdict(list)
    for gid, row in tables["GestureParam"].rows.items():
        item_id = row.values.get("itemId")
        if isinstance(item_id, int) and item_id >= 0:
            gestures_by_goods[str(item_id)].append(gid)

    # Pre-compute valid Weapon/Goods IDs for affinity and reinforcement grouping
    valid_weapon_ids = {
        rid for (fam, rid), row in zh_texts.items()
        if fam == "WeaponName" and not _is_placeholder(display_text(row.text or ""))
        and rid in tables["EquipParamWeapon"].rows
    }
    weapon_affinities = _weapon_affinity_groups(tables["EquipParamWeapon"], valid_weapon_ids)

    valid_goods_ids = {
        rid for (fam, rid), row in zh_texts.items()
        if fam == "GoodsName" and not _is_placeholder(display_text(row.text or ""))
        and rid in tables["EquipParamGoods"].rows
        and not (
            rid in tables["Magic"].rows
            and tables["Magic"].rows[rid].values.get("ezStateBehaviorType") in {0, 1}
            and tables["EquipParamGoods"].rows[rid].values.get("goodsType") in {None, 5, 16, 17, 18}
        )
    }
    ash_chains = _spirit_ash_chains(tables["EquipParamGoods"], valid_goods_ids)

    # 1. Import entities & names across all standard families
    families = (
        ("Weapon", "weapon", "EquipParamWeapon", "weapon"),
        ("Protector", "protector", "EquipParamProtector", "armor"),
        ("Accessory", "accessory", "EquipParamAccessory", "talisman"),
        ("Goods", "goods", "EquipParamGoods", "item"),
        ("Gem", "gem", "EquipParamGem", "ash_of_war"),
        ("Arts", "skill", "SwordArtsParam", "skill"),
        ("Npc", "npc", None, "npc"),
        ("Place", "place", None, "location"),
    )

    entities_meta: dict[str, dict[str, Any]] = {}
    named_param_ids: dict[str, set[str]] = defaultdict(set)
    pending_entities: list[dict[str, Any]] = []
    goods_candidates: dict[str, dict[str, Any]] = {}
    placeholder_dispositions: list[dict[str, Any]] = []

    for family, prefix, param_name, default_kind in families:
        fmg_name = f"{family}Name"
        src_stat = stats_by_source[fmg_name]
        family_ids = sorted({rid for (fam, rid) in zh_texts if fam == fmg_name}, key=int)
        src_stat.raw_count = len(family_ids)
        src_stat.dedup_count = len(family_ids)

        for rid in family_ids:
            title_row = zh_texts[(fmg_name, rid)]
            raw_name_zh = display_text(title_row.text or "")
            entity_id = f"er:{prefix}:{rid}"
            param_row = tables[param_name].rows.get(rid) if param_name else None
            name_zh = raw_name_zh
            if _is_placeholder(raw_name_zh):
                cap_row = zh_texts.get((f"{family}Caption", rid))
                cap_text = display_text(cap_row.text or "") if (cap_row and cap_row.text) else None
                reviewed_disp = verify_reviewed_mislabeled_evidence(
                    entity_id,
                    dataset_id=dataset_id,
                    param_values=param_row.values if param_row is not None else None,
                    caption_text=cap_text,
                )
                if reviewed_disp is not None and reviewed_disp.reviewed_name_zh:
                    name_zh = reviewed_disp.reviewed_name_zh
                    placeholder_dispositions.append(reviewed_disp.to_dict())
                    _record_issue(
                        writer,
                        anomalies,
                        kind=reviewed_disp.disposition,
                        source_table=fmg_name,
                        record_id=rid,
                        field_name="text",
                        value=title_row.text,
                        detail=reviewed_disp.reason,
                    )
                else:
                    excl_disp = classify_placeholder_disposition(
                        entity_id,
                        raw_name_zh or title_row.text,
                        family=family,
                        record_id=rid,
                    )
                    src_stat.rejected_count += 1
                    src_stat.rejection_reasons[excl_disp.disposition] += 1
                    placeholder_dispositions.append(excl_disp.to_dict())
                    _record_issue(
                        writer,
                        anomalies,
                        kind=excl_disp.disposition,
                        source_table=fmg_name,
                        record_id=rid,
                        field_name="text",
                        value=title_row.text,
                        detail=excl_disp.reason,
                    )
                    continue

            if family == "Place":
                ok_place, reject_reason = _is_valid_place_id(rid, referenced_place_ids)
                if not ok_place:
                    src_stat.rejected_count += 1
                    src_stat.rejection_reasons[reject_reason or "invalid_place"] += 1
                    _record_issue(
                        writer,
                        anomalies,
                        kind=reject_reason or "invalid_place",
                        source_table=fmg_name,
                        record_id=rid,
                        field_name="id",
                        value=name_zh,
                        detail="map marker annotation or UI legend excluded from location entities",
                    )
                    continue

            if family == "Weapon" and param_row is None and rid.isdigit() and int(rid) % 10000 != 0:
                base_id = str((int(rid) // 10000) * 10000)
                if base_id in tables["EquipParamWeapon"].rows or ("WeaponName", base_id) in zh_texts:
                    src_stat.rejected_count += 1
                    src_stat.rejection_reasons["orphan_weapon_affinity_text"] += 1
                    _record_issue(
                        writer,
                        anomalies,
                        kind="orphan_weapon_affinity_text",
                        source_table=fmg_name,
                        record_id=rid,
                        field_name="id",
                        value=name_zh,
                        detail=f"orphan weapon affinity text without EquipParamWeapon row (base={base_id})",
                    )
                    continue

            if family == "Goods" and param_row is None and rid.isdigit() and 200 <= int(rid) <= 235:
                src_stat.rejected_count += 1
                src_stat.rejection_reasons["orphan_legacy_flask_text"] += 1
                _record_issue(
                    writer,
                    anomalies,
                    kind="orphan_legacy_flask_text",
                    source_table=fmg_name,
                    record_id=rid,
                    field_name="id",
                    value=name_zh,
                    detail="deprecated flask text without EquipParamGoods row",
                )
                continue

            if param_name and param_row is None:
                # Special case: spell in Magic without Goods row is rare; check before rejecting
                if not (family == "Goods" and rid in tables["Magic"].rows):
                    src_stat.rejected_count += 1
                    src_stat.rejection_reasons["missing_param_row"] += 1
                    _record_issue(
                        writer,
                        anomalies,
                        kind="missing_param_row",
                        source_table=fmg_name,
                        record_id=rid,
                        field_name="id",
                        value=name_zh,
                        detail=f"named FMG row has no matching {param_name} parameter row",
                    )
                    continue

            values = param_row.values if param_row else {}
            kind, subcategory = default_kind, default_kind
            game_id = f"{family}:{rid}" if param_row is not None else f"{family}:{rid}"
            if param_name and param_row is not None:
                named_param_ids[param_name].add(rid)

            if family == "Weapon":
                wep_type = values.get("wepType")
                if wep_type in {65, 67, 69, 90}:
                    kind = "shield"
                    subcategory = "shield"
                elif wep_type in {81, 83, 85, 86}:
                    kind = "weapon"
                    subcategory = "arrow" if wep_type in {81, 83} else "bolt"
            elif family == "Goods":
                magic_row = tables["Magic"].rows.get(rid)
                if (
                    magic_row is not None
                    and magic_row.values.get("ezStateBehaviorType") in {0, 1}
                    and values.get("goodsType") in {None, 5, 16, 17, 18}
                ):
                    kind = "sorcery" if magic_row.values["ezStateBehaviorType"] == 0 else "incantation"
                    subcategory = kind
                    named_param_ids["Magic"].add(rid)
                elif values.get("goodsType") in {7, 8}:
                    kind = "spirit_ash"
                    subcategory = "spirit_ash"
                elif values.get("goodsType") in {2, 14}:
                    kind = "material"
                    subcategory = "material"
                elif values.get("isConsume") == 1:
                    kind = "consumable"
                    subcategory = "consumable"

            body_rows = [
                zh_texts[key]
                for suffix in ("Caption", "Info", "Info2", "Effect", "Dialog")
                if (key := (f"{family}{suffix}", rid)) in zh_texts
                and zh_texts[key].text
                and not _is_placeholder(display_text(zh_texts[key].text or ""))
            ]
            description = "\n\n".join(display_text(r.text or "") for r in body_rows) or None
            if family == "Goods" and rid in gestures_by_goods:
                subcategory = "items.gestures"
            else:
                subcategory = (
                    item_category({"entity_type": kind, "subcategory": subcategory,
                                   "name_zh": name_zh, "description": description})
                    or subcategory
                )

            refs = [text_ref(title_row), *(text_ref(r) for r in body_rows)]
            if param_name and param_row is not None:
                refs.append(param_ref(param_name, rid))
            if kind in {"sorcery", "incantation"} and rid in tables["Magic"].rows:
                refs.append(param_ref("Magic", rid))

            identity_id: str | None = None
            form_id: str | None = None
            primary_flag = 1
            if family == "Weapon" and rid in weapon_affinities:
                root_id, aff_name = weapon_affinities[rid]
                identity_id = f"er:identity:entry:{identity_namespace}:weapon:{root_id}"
                form_id = f"affinity:{aff_name}"
                primary_flag = 1 if rid == root_id else 0
            elif family == "Goods" and kind == "spirit_ash" and rid in ash_chains:
                root_id, level = ash_chains[rid]
                identity_id = f"er:identity:entry:{identity_namespace}:goods:{root_id}"
                form_id = f"reinforcement:{level}"
                primary_flag = 1 if level == 0 else 0

            name_en: str | None = None
            en_row = en_texts.get((fmg_name, rid))
            if en_row and en_row.text:
                cand_en = display_text(en_row.text)
                if not _is_placeholder(cand_en):
                    name_en = cand_en
                    refs.append(text_ref(en_row, base_root=en_rel_root))

            tw_row = tw_texts.get((fmg_name, rid))
            name_tw: str | None = None
            if tw_row and tw_row.text:
                cand_tw = display_text(tw_row.text)
                if not _is_placeholder(cand_tw) and _norm_name(cand_tw) != _norm_name(name_zh):
                    name_tw = cand_tw

            pending = {
                "entity_id": entity_id,
                "family": family,
                "record_id": rid,
                "entity_type": kind,
                "subcategory": subcategory,
                "game_id": game_id,
                "identity_id": identity_id,
                "form_id": form_id,
                "primary_flag": primary_flag,
                "description": description,
                "verification_status": "verified_by_game_id" if param_row is not None else "verified_source_record_identity",
                "name_zh": name_zh,
                "name_en": name_en,
                "name_tw": name_tw,
                "refs": refs,
            }
            pending_entities.append(pending)
            if family == "Goods":
                goods_candidates[rid] = pending
            src_stat.imported_count += 1

    appearance_groups = _goods_appearance_replacement_groups(
        goods_candidates, tables["EquipParamGoods"], identity_namespace=identity_namespace
    )
    for rid, (identity, primary_flag, (src_rid, dst_rid)) in appearance_groups.items():
        pending = goods_candidates[rid]
        pending["identity_id"] = identity
        pending["primary_flag"] = primary_flag
        seen_src_ids = {ref["source_id"] for ref in pending["refs"]}
        for ref in (param_ref("EquipParamGoods", src_rid), param_ref("EquipParamGoods", dst_rid)):
            if ref["source_id"] not in seen_src_ids:
                pending["refs"].append(ref)
                seen_src_ids.add(ref["source_id"])

    for pending in pending_entities:
        entity_id = pending["entity_id"]
        name_zh = pending["name_zh"]
        writer.entity({
            "entity_id": entity_id,
            "entity_type": pending["entity_type"],
            "subcategory": pending["subcategory"],
            "game_id": pending["game_id"],
            "identity_id": pending["identity_id"],
            "form_id": pending["form_id"],
            "identity_primary": pending["primary_flag"],
            "is_dlc": None,
            "description": pending["description"],
            "verification_status": pending["verification_status"],
            "name_zh": name_zh,
            "name_en": pending["name_en"],
            "name_zh_normalized": _norm_name(name_zh),
            "name_en_normalized": _norm_name(pending["name_en"]) if pending["name_en"] else None,
            "source_refs_json": json.dumps(pending["refs"], ensure_ascii=False),
        })
        if pending["name_tw"]:
            writer.db.execute(
                "INSERT OR IGNORE INTO names VALUES(?,?,?,?,?,?)",
                (writer.key, entity_id, "variant_zh_hant", "zh-Hant", pending["name_tw"], _norm_name(pending["name_tw"])),
            )
        entities_meta[entity_id] = {
            "entity_id": entity_id,
            "family": pending["family"],
            "record_id": pending["record_id"],
            "entity_type": pending["entity_type"],
            "subcategory": pending["subcategory"],
            "name_zh": name_zh,
            "name_en": pending["name_en"],
            "identity_id": pending["identity_id"],
            "form_id": pending["form_id"],
            "primary_flag": pending["primary_flag"],
            "description": pending["description"],
        }

    # Resolve SwordArtsParam rows whose ArtsName lives at row.textId (e.g. 4990->503 Kick, 8000->4200 Shield Strike)
    sa_table = tables["SwordArtsParam"]
    for rid in sorted(sa_table.rows, key=int):
        if rid in named_param_ids["SwordArtsParam"]:
            continue
        text_id = sa_table.rows[rid].values.get("textId")
        if not isinstance(text_id, int) or text_id <= 0:
            continue
        title_row = zh_texts.get(("ArtsName", str(text_id)))
        if title_row is None or _is_placeholder(display_text(title_row.text or "")):
            continue
        name_zh = display_text(title_row.text or "")
        body_rows = [
            zh_texts[key]
            for suffix in ("Caption", "Info", "Info2")
            if (key := (f"Arts{suffix}", str(text_id))) in zh_texts
            and zh_texts[key].text
            and not _is_placeholder(display_text(zh_texts[key].text or ""))
        ]
        description = "\n\n".join(display_text(r.text or "") for r in body_rows) or None
        refs = [param_ref("SwordArtsParam", rid), text_ref(title_row), *(text_ref(r) for r in body_rows)]
        entity_id = f"er:skill:{rid}"
        name_en_sa: str | None = None
        en_sa_row = en_texts.get(("ArtsName", str(text_id)))
        if en_sa_row and en_sa_row.text and not _is_placeholder(display_text(en_sa_row.text)):
            name_en_sa = display_text(en_sa_row.text)
            refs.append(text_ref(en_sa_row, base_root=en_rel_root))
        writer.entity({
            "entity_id": entity_id,
            "entity_type": "skill",
            "subcategory": "skill",
            "game_id": f"Arts:{rid}",
            "identity_id": None,
            "form_id": None,
            "identity_primary": 1,
            "is_dlc": None,
            "description": description,
            "verification_status": "verified_by_game_id",
            "name_zh": name_zh,
            "name_en": name_en_sa,
            "name_zh_normalized": _norm_name(name_zh),
            "name_en_normalized": _norm_name(name_en_sa) if name_en_sa else None,
            "source_refs_json": json.dumps(refs, ensure_ascii=False),
        })
        tw_row = tw_texts.get(("ArtsName", str(text_id)))
        if tw_row and tw_row.text:
            name_tw = display_text(tw_row.text)
            if not _is_placeholder(name_tw) and _norm_name(name_tw) != _norm_name(name_zh):
                writer.db.execute(
                    "INSERT OR IGNORE INTO names VALUES(?,?,?,?,?,?)",
                    (writer.key, entity_id, "variant_zh_hant", "zh-Hant", name_tw, _norm_name(name_tw)),
                )
        named_param_ids["SwordArtsParam"].add(rid)
        entities_meta[entity_id] = {
            "entity_id": entity_id,
            "family": "Arts",
            "record_id": rid,
            "entity_type": "skill",
            "subcategory": "skill",
            "name_zh": name_zh,
            "name_en": name_en_sa,
            "identity_id": None,
            "form_id": None,
            "primary_flag": 1,
            "description": description,
        }

    # Audit unnamed parameter rows across core equipment/goods/gem/arts/magic tables
    for param_table, fam_label in (
        ("EquipParamWeapon", "Weapon"),
        ("EquipParamProtector", "Protector"),
        ("EquipParamAccessory", "Accessory"),
        ("EquipParamGoods", "Goods"),
        ("EquipParamGem", "Gem"),
        ("SwordArtsParam", "Arts"),
        ("Magic", "Goods"),
    ):
        p_stat = stats_by_source[param_table]
        p_table = tables[param_table]
        p_stat.raw_count = len(p_table.rows) + p_stat.rejected_count
        p_stat.dedup_count = len(p_table.rows)
        for rid in sorted(p_table.rows, key=int):
            if rid in named_param_ids[param_table]:
                p_stat.imported_count += 1
            else:
                p_stat.rejected_count += 1
                p_stat.rejection_reasons["unnamed_param_row"] += 1
                _record_issue(
                    writer,
                    anomalies,
                    kind="unnamed_param_row",
                    source_table=param_table,
                    record_id=rid,
                    field_name="id",
                    value=rid,
                    detail=f"parameter row has no valid {fam_label}Name entry",
                )

    # 2. Import 12 starting classes (CharaInitParam 3000..3011)
    chara_stat = stats_by_source["CharaInitParam"]
    chara_table = tables["CharaInitParam"]
    chara_stat.raw_count = len(VANILLA_CLASS_IDS)
    chara_stat.dedup_count = len(VANILLA_CLASS_IDS)
    desc_by_class_name: dict[str, tuple[str, TextRow]] = {}
    for rid_int in range(297130, 297142):
        rid = str(rid_int)
        n_row = zh_texts.get(("GR_MenuText", rid))
        d_row = zh_texts.get(("GR_LineHelp", rid))
        if n_row and n_row.text and d_row and d_row.text:
            desc_by_class_name[display_text(n_row.text)] = (display_text(d_row.text), d_row)
    fallback_names = {
        (fam, rid): display_text(row.text or "")
        for (fam, rid), row in zh_texts.items()
        if fam in {"WeaponName", "ProtectorName", "GoodsName"} and row.text
    }

    for idx, cid in enumerate(VANILLA_CLASS_IDS):
        if cid not in chara_table.rows:
            chara_stat.rejected_count += 1
            chara_stat.rejection_reasons["missing_class_row"] += 1
            continue
        menu_id = str(288100 + idx)
        menu_row = zh_texts.get(("GR_MenuText", menu_id))
        if not menu_row or not menu_row.text:
            chara_stat.rejected_count += 1
            chara_stat.rejection_reasons["missing_class_name"] += 1
            _record_issue(
                writer, anomalies, kind="missing_class_name", source_table="CharaInitParam",
                record_id=cid, field_name="GR_MenuText", value=menu_id, detail="missing class display name",
            )
            continue
        name_zh = display_text(menu_row.text)
        desc_pair = desc_by_class_name.get(name_zh)
        description = desc_pair[0] if desc_pair else None
        values = chara_table.rows[cid].values
        level, c_stats = _extract_stats(values)
        equipment, spells, items = _extract_starting_gear(values, entities_meta, fallback_names=fallback_names)
        refs = [param_ref("CharaInitParam", cid), text_ref(menu_row)]
        if desc_pair:
            refs.append(text_ref(desc_pair[1]))
        eid = f"er:class:{cid}"
        name_en_cls: str | None = None
        en_menu = en_texts.get(("GR_MenuText", menu_id))
        if en_menu and en_menu.text and not _is_placeholder(display_text(en_menu.text)):
            name_en_cls = display_text(en_menu.text)
            refs.append(text_ref(en_menu, base_root=en_rel_root))
        writer.entity({
            "entity_id": eid,
            "entity_type": "class",
            "subcategory": "class",
            "game_id": f"CharaInit:{cid}",
            "identity_id": None,
            "form_id": None,
            "identity_primary": 1,
            "is_dlc": 0,
            "description": description,
            "verification_status": "verified_by_game_id",
            "name_zh": name_zh,
            "name_en": name_en_cls,
            "name_zh_normalized": _norm_name(name_zh),
            "name_en_normalized": _norm_name(name_en_cls) if name_en_cls else None,
            "source_refs_json": json.dumps(refs, ensure_ascii=False),
        })
        tw_menu = tw_texts.get(("GR_MenuText", menu_id))
        if tw_menu and tw_menu.text:
            tw_name = display_text(tw_menu.text)
            if not _is_placeholder(tw_name) and _norm_name(tw_name) != _norm_name(name_zh):
                writer.db.execute(
                    "INSERT OR IGNORE INTO names VALUES(?,?,?,?,?,?)",
                    (writer.key, eid, "variant_zh_hant", "zh-Hant", tw_name, _norm_name(tw_name)),
                )
        proof = writer.evidence(refs)
        extras = {
            "summary": description,
            "primary_stats": [],
            "recommended_weapons": [],
            "armor_sets": [],
            "spell_runes": [],
            "guide_note_ids": [],
        }
        writer.db.execute(
            "INSERT INTO classes VALUES(?,?,?,?,?,?)",
            (writer.key, eid, level, encode(c_stats), encode(extras), proof),
        )
        for cat_name, group_items in (
            ("starting_equipment", equipment),
            ("starting_spells", spells),
            ("starting_items", items),
        ):
            for pos, item in enumerate(group_items):
                if item.entity_id is None:
                    chara_stat.unmapped_count += 1
                    _record_issue(
                        writer, anomalies, kind="unmapped_starting_item", source_table="CharaInitParam",
                        record_id=cid, field_name=item.slot, value=item.name,
                        detail="starting gear name retained without linked entity",
                    )
                writer.db.execute(
                    "INSERT INTO starting_items VALUES(?,?,?,?,?,?,?,?,?)",
                    (writer.key, eid, cat_name, pos, item.slot, item.slot_label, item.name, item.entity_id, item.quantity),
                )
        entities_meta[eid] = {
            "entity_id": eid, "family": "Class", "record_id": cid, "entity_type": "class",
            "subcategory": "class", "name_zh": name_zh, "name_en": name_en_cls, "primary_flag": 1,
        }
        chara_stat.imported_count += 1

    # 3. Configurations, Measurements, Mechanics (same-config, affinity & upgrade-level exact)
    scaling_thresholds = read_tht_scaling_thresholds(reg_dir, menu_texts=menu_texts)
    del menu_texts
    config_count = 0
    measurement_count = 0
    mechanic_count = 0

    def _insert_measurements(cfg_id: str, group: str, values_map: dict[str, Any]) -> None:
        nonlocal measurement_count
        allowed_keys, unit = GROUPS[group]
        for attr, val in values_map.items():
            std_attr = _STATUS_STANDARD_KEY.get(attr, attr) if group == "status_buildup" else attr
            if std_attr not in allowed_keys or val is None or isinstance(val, bool) or not isinstance(val, (int, float)):
                continue
            if not math.isfinite(val):
                continue
            if group == "requirements":
                if val < 0 or not float(val).is_integer():
                    continue
                val = int(val)
            writer.db.execute(
                "INSERT INTO measurements VALUES(?,?,?,?,?,?)",
                (writer.key, cfg_id, group, std_attr, float(val), unit),
            )
            measurement_count += 1

    for eid, meta in sorted(entities_meta.items()):
        fam = meta["family"]
        rid = meta["record_id"]
        kind = meta["entity_type"]
        subcat = meta["subcategory"]

        if fam == "Weapon":
            row = tables["EquipParamWeapon"].rows[rid]
            is_ammo = subcat in {"arrow", "bolt"}
            proj_kind = "ammo" if is_ammo else ("shield" if kind == "shield" else "weapon")
            eq: dict[str, Any] | None = None
            if meta["primary_flag"] == 1:
                include_aff = not is_ammo
                eq = project_equipment(row, proj_kind, tables, param_ref_obj, include_affinities=include_aff)
            else:
                # Populate concrete variant's own reinforcement matrix so direct variant lookups
                # never produce empty computed_json or zero stats.
                eq = project_equipment(row, proj_kind, tables, param_ref_obj, include_affinities=False)
                variant_aff = str(meta.get("form_id") or "").removeprefix("affinity:").strip() or None
                if variant_aff and eq and isinstance(eq.get("rows"), list):
                    for variant_row in eq["rows"]:
                        if variant_row.get("affinity") is None:
                            variant_row["affinity"] = variant_aff
            if meta["primary_flag"] == 1 and eq is not None:
                eq_rows = eq["rows"]
                # Index anchor levels per affinity (base +0, mid-tier, and max upgrade) in configurations
                # while keeping the full 0..max_level table inside mechanics.computed.equipment.rows.
                by_affinity: dict[str | None, list[dict[str, Any]]] = defaultdict(list)
                for variant in eq_rows:
                    by_affinity[variant.get("affinity")].append(variant)
                selected_variants: list[dict[str, Any]] = []
                for aff_rows in by_affinity.values():
                    if len(aff_rows) <= 3:
                        selected_variants.extend(aff_rows)
                    else:
                        selected_variants.extend([aff_rows[0], aff_rows[len(aff_rows) // 2], aff_rows[-1]])
                for variant in selected_variants:
                    aff = variant.get("affinity")
                    lvl = variant.get("upgrade_level")
                    cfg_key = f"{eid}:{aff or ''}:{lvl if lvl is not None else -1}:shared"
                    cfg_id = "stat:" + sha256(cfg_key.encode()).hexdigest()[:32]
                    v_refs = [
                        _make_source_ref(
                            source_id=s["source_id"],
                            path=f"regulation-bin/{s['table']}.param.xml",
                            revision=s["revision"],
                            table=s["table"],
                            record_id=s["record_id"],
                            dataset_id=dataset_id,
                            release_version=release_version,
                            license_str=license_str,
                            usage_restrictions=usage_restrictions,
                        )
                        for s in variant["source_refs"]
                    ]
                    proof = writer.evidence(v_refs)
                    weight_val = variant.get("weight")
                    writer.db.execute(
                        "INSERT INTO configurations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (writer.key, eid, release_version, "shared", meta.get("form_id"), aff,
                         lvl, cfg_id, weight_val if (weight_val is not None and weight_val >= 0) else None,
                         None, None, proof),
                    )
                    config_count += 1
                    _insert_measurements(cfg_id, "requirements", variant.get("requirements") or {})
                    _insert_measurements(cfg_id, "scaling", variant.get("scaling_coefficients") or {})
                    _insert_measurements(cfg_id, "damage_types", variant.get("attack_power") or {})
                    _insert_measurements(cfg_id, "status_buildup", variant.get("status_buildup") or {})

            # Mechanic record holds base weapon metadata; full equipment matrix lives on primary form
            w_vals = row.values
            wep_effect_msgs: list[dict[str, Any]] = []
            for msg_slot in ("spEffectMsgId0", "spEffectMsgId1", "spEffectMsgId2"):
                msg_id = w_vals.get(msg_slot)
                if isinstance(msg_id, int) and msg_id > 0:
                    msg_text = weapon_effect_texts.get(str(msg_id))
                    if msg_text:
                        wep_effect_msgs.append({"slot": msg_slot, "msg_id": msg_id, "text": msg_text})
            base_payload = {
                "weight": w_vals.get("weight"),
                "categories": {
                    "weapon_type": WEAPON_SKILL_COMPATIBILITY.get(int(w_vals.get("wepType") or -1), (str(w_vals.get("wepType")), ""))[0],
                    "wep_type_code": w_vals.get("wepType"),
                },
                "gem_mount_type": w_vals.get("gemMountType"),
                "disable_gem_attr": w_vals.get("disableGemAttr"),
                "is_enhance": w_vals.get("isEnhance"),
                "sword_arts_param_id": w_vals.get("swordArtsParamId"),
                "attack_element_correct_id": w_vals.get("attackElementCorrectId"),
                "reinforce_type_id": w_vals.get("reinforceTypeId"),
                "icon_id": w_vals.get("iconId"),
                **({"weapon_effects": wep_effect_msgs} if wep_effect_msgs else {}),
            }
            effects_payload = [
                {"slot": s_field, "sp_effect_id": w_vals.get(s_field)}
                for s_field in ("spEffectBehaviorId0", "spEffectBehaviorId1", "spEffectBehaviorId2",
                                "residentSpEffectId", "residentSpEffectId1", "residentSpEffectId2")
                if isinstance(w_vals.get(s_field), int) and w_vals[s_field] > 0
            ]
            m_proof = writer.evidence([param_ref("EquipParamWeapon", rid)])
            m_id = "mech:" + sha256(f"{eid}:shared".encode()).hexdigest()[:32]
            computed_json = encode({"formula_version": formula_version, "equipment": eq}) if eq is not None else None
            writer.db.execute(
                "INSERT INTO mechanics VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, eid, release_version, "shared", None, None, proj_kind, m_id,
                 encode(base_payload), encode({}), encode({}),
                 computed_json,
                 encode(effects_payload), m_proof),
            )
            mechanic_count += 1

        elif fam == "Protector":
            row = tables["EquipParamProtector"].rows[rid]
            eq = project_equipment(row, "armor", tables, param_ref_obj, include_affinities=False)
            p_vals = row.values
            cfg_id = "stat:" + sha256(f"{eid}:shared".encode()).hexdigest()[:32]
            proof = writer.evidence([param_ref("EquipParamProtector", rid)])
            wt = p_vals.get("weight")
            writer.db.execute(
                "INSERT INTO configurations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, eid, release_version, "shared", None, None, None, cfg_id,
                 float(wt) if isinstance(wt, (int, float)) and wt >= 0 else None, None, None, proof),
            )
            config_count += 1
            m_id = "mech:" + sha256(f"{eid}:armor:shared".encode()).hexdigest()[:32]
            slots = {
                "head": p_vals.get("headEquip") == 1,
                "chest": p_vals.get("bodyEquip") == 1,
                "arms": p_vals.get("armEquip") == 1,
                "legs": p_vals.get("legEquip") == 1,
            }
            writer.db.execute(
                "INSERT INTO mechanics VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, eid, release_version, "shared", None, None, "armor", m_id,
                 encode({"weight": wt, "armor_slots": slots, "icon_id_m": p_vals.get("iconIdM"), "icon_id_f": p_vals.get("iconIdF")}),
                 encode({}), encode({}), encode({"formula_version": formula_version, "equipment": eq}),
                 encode([]), proof),
            )
            mechanic_count += 1

        elif fam == "Accessory":
            row = tables["EquipParamAccessory"].rows[rid]
            a_vals = row.values
            refs = [param_ref("EquipParamAccessory", rid)]
            linked_effects = []
            for ef_field in ("refId", "residentSpEffectId1", "residentSpEffectId2", "residentSpEffectId3", "residentSpEffectId4"):
                ef_id = a_vals.get(ef_field)
                if isinstance(ef_id, int) and ef_id > 0:
                    ef_row = tables["SpEffectParam"].rows.get(str(ef_id))
                    if ef_row is not None:
                        refs.append(param_ref("SpEffectParam", str(ef_id)))
                        linked_effects.append({"slot": ef_field, "sp_effect_id": ef_id, "present": True})
                    else:
                        linked_effects.append({"slot": ef_field, "sp_effect_id": ef_id, "present": False})
            proof = writer.evidence(refs)
            cfg_id = "stat:" + sha256(f"{eid}:shared".encode()).hexdigest()[:32]
            wt = a_vals.get("weight")
            writer.db.execute(
                "INSERT INTO configurations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, eid, release_version, "shared", None, None, None, cfg_id,
                 float(wt) if isinstance(wt, (int, float)) and wt >= 0 else None, None, None, proof),
            )
            config_count += 1
            m_id = "mech:" + sha256(f"{eid}:talisman:shared".encode()).hexdigest()[:32]
            writer.db.execute(
                "INSERT INTO mechanics VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, eid, release_version, "shared", None, None, "talisman", m_id,
                 encode({"weight": wt, "ref_id": a_vals.get("refId"), "icon_id": a_vals.get("iconId")}),
                 encode({}), encode({}), None, encode(linked_effects), proof),
            )
            mechanic_count += 1

        elif fam == "Goods" and kind in {"sorcery", "incantation"} and rid in tables["Magic"].rows:
            m_vals = tables["Magic"].rows[rid].values
            refs = [param_ref("Magic", rid)]
            if rid in tables["EquipParamGoods"].rows:
                refs.append(param_ref("EquipParamGoods", rid))
            proof = writer.evidence(refs)
            cfg_id = "stat:" + sha256(f"{eid}:shared".encode()).hexdigest()[:32]
            mp_val = m_vals.get("mp")
            sta_val = m_vals.get("stamina")
            writer.db.execute(
                "INSERT INTO configurations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, eid, release_version, "shared", None, None, None, cfg_id, None,
                 float(mp_val) if isinstance(mp_val, (int, float)) and mp_val >= 0 else None,
                 float(sta_val) if isinstance(sta_val, (int, float)) and sta_val >= 0 else None, proof),
            )
            config_count += 1
            _insert_measurements(cfg_id, "requirements", {
                "intelligence": m_vals.get("requirementIntellect"),
                "faith": m_vals.get("requirementFaith"),
                "arcane": m_vals.get("requirementLuck"),
            })
            m_id = "mech:" + sha256(f"{eid}:{kind}:shared".encode()).hexdigest()[:32]
            writer.db.execute(
                "INSERT INTO mechanics VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, eid, release_version, "shared", None, None, kind, m_id,
                 encode({
                     "mp": mp_val, "stamina": sta_val, "slot_length": m_vals.get("slotLength"),
                     "requirement_intellect": m_vals.get("requirementIntellect"),
                     "requirement_faith": m_vals.get("requirementFaith"),
                     "requirement_luck": m_vals.get("requirementLuck"),
                     "icon_id": tables["EquipParamGoods"].rows[rid].values.get("iconId") if rid in tables["EquipParamGoods"].rows else None,
                 }),
                 encode({}), encode({}), None, encode([]), proof),
            )
            mechanic_count += 1

        elif fam == "Goods" and kind == "spirit_ash" and rid in tables["EquipParamGoods"].rows:
            g_vals = tables["EquipParamGoods"].rows[rid].values
            proof = writer.evidence([param_ref("EquipParamGoods", rid)])
            lvl = ash_chains[rid][1] if rid in ash_chains else 0
            cfg_id = "stat:" + sha256(f"{eid}:shared:{lvl}".encode()).hexdigest()[:32]
            mp_val = g_vals.get("consumeMP")
            writer.db.execute(
                "INSERT INTO configurations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, eid, release_version, "shared", meta.get("form_id"), None, lvl, cfg_id, None,
                 float(mp_val) if isinstance(mp_val, (int, float)) and mp_val >= 0 else None, None, proof),
            )
            config_count += 1

    # 4. Defaults, Ashes, Compatible Ashes (strictly derived from EquipParamWeapon + EquipParamGem)
    ash_rows_by_skill: dict[str, list[tuple[str, Any]]] = defaultdict(list)
    gem_stat = stats_by_source["EquipParamGem"]
    ashes_imported = 0
    for rid in sorted(named_param_ids["EquipParamGem"], key=int):
        ash_eid = f"er:gem:{rid}"
        row = tables["EquipParamGem"].rows[rid]
        skill_id = row.values.get("swordArtsParamId")
        skill_eid = f"er:skill:{skill_id}" if isinstance(skill_id, int) else ""
        if skill_eid not in entities_meta:
            gem_stat.unmapped_count += 1
            _record_issue(
                writer, anomalies, kind="unmapped_ash_skill", source_table="EquipParamGem",
                record_id=rid, field_name="swordArtsParamId", value=skill_id,
                detail="ash of war references missing or unnamed SwordArtsParam skill",
            )
            continue
        writer.db.execute("INSERT INTO ashes VALUES(?,?,?)", (writer.key, ash_eid, skill_eid))
        ash_rows_by_skill[str(skill_id)].append((ash_eid, row))
        ashes_imported += 1

    defaults_imported = 0
    compatible_imported = 0
    wep_skill_stat = stats_by_source["WeaponSkillBinding"]
    for eid, meta in sorted(entities_meta.items()):
        if meta["family"] != "Weapon" or meta["primary_flag"] != 1 or meta["subcategory"] in {"arrow", "bolt"}:
            continue
        wep_skill_stat.raw_count += 1
        wep_skill_stat.dedup_count += 1
        rid = meta["record_id"]
        w_vals = tables["EquipParamWeapon"].rows[rid].values
        skill_id = w_vals.get("swordArtsParamId")
        skill_eid = f"er:skill:{skill_id}" if isinstance(skill_id, int) and skill_id >= 0 else ""
        if skill_eid not in entities_meta:
            wep_skill_stat.unmapped_count += 1
            _record_issue(
                writer, anomalies, kind="unmapped_weapon_default_skill", source_table="EquipParamWeapon",
                record_id=rid, field_name="swordArtsParamId", value=skill_id,
                detail="weapon default skill ID has no named skill entity",
            )
            continue
        cat_rule = WEAPON_SKILL_COMPATIBILITY.get(int(w_vals.get("wepType") or -1))
        # gemMountType==2 allows swapping Ashes of War even when disableGemAttr==1
        # (e.g. bows, staves, seals, torches and certain shields cannot be infused
        # with elemental affinities, yet still mount compatible Ashes of War).
        replaceable = 1 if (w_vals.get("gemMountType") == 2 and cat_rule is not None) else 0
        proof = writer.evidence([param_ref("EquipParamWeapon", rid), param_ref("SwordArtsParam", str(skill_id))])
        writer.db.execute("INSERT INTO defaults VALUES(?,?,?,?,?)", (writer.key, eid, skill_eid, replaceable, proof))
        defaults_imported += 1
        wep_skill_stat.imported_count += 1

        if replaceable == 1 and cat_rule is not None:
            cat_slug, mount_col = cat_rule
            for cand_skill_id, gem_pairs in sorted(ash_rows_by_skill.items(), key=lambda kv: int(kv[0])):
                for ash_eid, gem_row in gem_pairs:
                    if gem_row.values.get(mount_col) == 1:
                        c_proof = writer.evidence([
                            param_ref("EquipParamWeapon", rid),
                            param_ref("EquipParamGem", ash_eid.rsplit(":", 1)[1]),
                        ])
                        writer.db.execute(
                            "INSERT OR IGNORE INTO compatible_ashes VALUES(?,?,?,?,?)",
                            (writer.key, eid, ash_eid, cat_slug, c_proof),
                        )
                        compatible_imported += 1

    # Shared material set resolver for both ShopLineupParam (purchases/exchanges) and ShopLineupParam_Recipe (crafting)
    mtrl_table = tables["EquipMtrlSetParam"]

    def _resolve_material_set(
        mtrl_id: Any,
        *,
        owner_table: str,
        owner_rid: str,
        owner_stat: SourceStats,
        issue_prefix: str,
    ) -> tuple[dict[str, int], bool]:
        """Return (material_eid -> qty, had_missing_or_unmapped)."""
        if not isinstance(mtrl_id, int) or mtrl_id < 0:
            return {}, False
        mtrl_row = mtrl_table.rows.get(str(mtrl_id))
        if mtrl_row is None:
            owner_stat.rejection_reasons["missing_material_set"] += 1
            _record_issue(
                writer,
                anomalies,
                kind="missing_material_set",
                source_table=owner_table,
                record_id=owner_rid,
                field_name="mtrlId",
                value=mtrl_id,
                detail="EquipMtrlSetParam row not found",
            )
            return {}, True
        mat_totals: dict[str, int] = {}
        missing_any = False
        for slot in range(1, 7):
            m_id = mtrl_row.values.get(f"materialId{slot:02d}")
            m_cate = mtrl_row.values.get(f"materialCate{slot:02d}")
            m_num = mtrl_row.values.get(f"itemNum{slot:02d}")
            if not isinstance(m_id, int) or m_id <= 0 or not isinstance(m_num, int) or m_num <= 0:
                continue
            m_prefix = MATERIAL_TYPES.get(m_cate)
            m_eid = f"er:{m_prefix}:{m_id}" if m_prefix else ""
            if m_eid not in entities_meta:
                missing_any = True
                owner_stat.unmapped_count += 1
                _record_issue(
                    writer,
                    anomalies,
                    kind=f"unmapped_{issue_prefix}_material",
                    source_table="EquipMtrlSetParam",
                    record_id=str(mtrl_id),
                    field_name=f"materialId{slot:02d}",
                    value=m_eid or m_id,
                    detail=f"{owner_table} {owner_rid} ingredient not mapped",
                )
                continue
            mat_totals[m_eid] = mat_totals.get(m_eid, 0) + m_num
        return mat_totals, missing_any

    # 5. Acquisition routes: ShopLineupParam (separate regular merchant/exchanges vs omnipotent merchant)
    shop_stat = stats_by_source["ShopLineupParam"]
    shop_table = tables["ShopLineupParam"]
    shop_stat.raw_count = len(shop_table.rows)
    shop_stat.dedup_count = len(shop_table.rows)
    for rid, row in sorted(shop_table.rows.items(), key=lambda kv: int(kv[0])):
        vals = row.values
        eq_type = vals.get("equipType")
        eq_id = vals.get("equipId")
        prefix = SHOP_TYPES.get(eq_type) if isinstance(eq_type, int) else None
        rid_int = int(rid)
        if rid_int >= OMNIPOTENT_SHOP_MIN_ID:
            # Grace omnipotent merchant is a global Mod mechanic, not per-item acquisition routes.
            shop_stat.rejected_count += 1
            shop_stat.rejection_reasons["omnipotent_merchant_mod_mechanic"] += 1
            continue
        if not prefix or not isinstance(eq_id, int) or eq_id <= 0:
            shop_stat.rejected_count += 1
            shop_stat.rejection_reasons["invalid_shop_target"] += 1
            continue
        target_eid = f"er:{prefix}:{eq_id}"
        if target_eid not in entities_meta:
            shop_stat.unmapped_count += 1
            _record_issue(
                writer, anomalies, kind="unmapped_shop_target", source_table="ShopLineupParam",
                record_id=rid, field_name="equipId", value=target_eid,
                detail="shop lineup references unnamed or excluded entity",
            )
            continue
        cost_type = int(vals.get("costType") or 0)
        method, currency = _SHOP_COST_CURRENCIES.get(cost_type, ("merchant", f"cost_type_{cost_type}"))
        mtrl_id = vals.get("mtrlId")
        out_qty_raw = vals.get("setNum")
        out_qty = int(out_qty_raw) if isinstance(out_qty_raw, int) and out_qty_raw > 0 else 1
        mat_totals, missing_mat = _resolve_material_set(
            mtrl_id,
            owner_table="ShopLineupParam",
            owner_rid=rid,
            owner_stat=shop_stat,
            issue_prefix="shop",
        )
        if mat_totals and method == "merchant":
            mat_names = " ".join(str(entities_meta[m].get("name_zh") or "") for m in mat_totals)
            if "追忆" in mat_names:
                method = "remembrance_exchange"
            elif "龙心脏" in mat_names:
                method = "dragon_communion_exchange"
        tags = ["standard_shop", f"cost_type:{cost_type}"]
        if mat_totals:
            tags.append(f"mtrl_id:{mtrl_id}")
        if missing_mat:
            tags.append("missing_material")
        sell_qty = vals.get("sellQuantity")
        repeatable = 1 if (isinstance(sell_qty, int) and sell_qty < 0) else 0
        flag_val = vals.get("eventFlag_forRelease")
        flag_str = str(flag_val) if isinstance(flag_val, int) and flag_val > 0 else None
        route_id = f"{route_prefix}:shop:{rid}"
        proof_refs = [param_ref("ShopLineupParam", rid)]
        if isinstance(mtrl_id, int) and mtrl_id >= 0 and str(mtrl_id) in mtrl_table.rows:
            proof_refs.append(param_ref("EquipMtrlSetParam", str(mtrl_id)))
        proof = writer.evidence(proof_refs)
        writer.db.execute(
            "INSERT INTO routes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (writer.key, route_id, target_eid, method, None, None, None,
             None, repeatable, rid, flag_str, f"ShopLineupParam:{rid}",
             encode(tags), "verified_param_row", proof),
        )
        req_seq = 0
        price_val = vals.get("value")
        # Emit currency condition when price > 0, or when price == 0 with no material set (legacy pure-currency row)
        if isinstance(price_val, int) and (price_val > 0 or (price_val == 0 and not mat_totals)):
            writer.db.execute(
                "INSERT INTO conditions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, route_id, "requirements", req_seq, None, price_val, currency, out_qty, None,
                 f"标价 {price_val} ({currency})", f"ShopLineupParam:{rid}:value", None, None),
            )
            req_seq += 1
        for mat_eid, qty in sorted(mat_totals.items()):
            mat_name = entities_meta[mat_eid].get("name_zh") or mat_eid
            writer.db.execute(
                "INSERT INTO conditions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, route_id, "requirements", req_seq, mat_eid, qty, "material", out_qty, None,
                 f"需 {mat_name} ×{qty}", f"EquipMtrlSetParam:{mtrl_id}:{mat_eid}", None, None),
            )
            req_seq += 1
        if isinstance(sell_qty, int) and sell_qty > 0:
            writer.db.execute(
                "INSERT INTO conditions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, route_id, "requirements", req_seq, None, sell_qty, "stock_limit", out_qty, None,
                 f"限购 {sell_qty} 次", f"ShopLineupParam:{rid}:sellQuantity", None, None),
            )
            req_seq += 1
        if flag_str is not None:
            writer.db.execute(
                "INSERT INTO conditions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, route_id, "prerequisites", 0, None, None, None, None, None,
                 f"解锁事件旗标 {flag_str}", f"ShopLineupParam:{rid}:eventFlag_forRelease", None, None),
            )
        shop_stat.imported_count += 1

    # 6. Crafting: ShopLineupParam_Recipe + EquipMtrlSetParam (reusing shared material resolver, separate from shops)
    recipe_stat = stats_by_source["ShopLineupParam_Recipe"]
    recipe_table = tables["ShopLineupParam_Recipe"]
    recipe_stat.raw_count = len(recipe_table.rows)
    recipe_stat.dedup_count = len(recipe_table.rows)
    ingredients_imported = 0
    for rid, row in sorted(recipe_table.rows.items(), key=lambda kv: int(kv[0])):
        vals = row.values
        prefix = SHOP_TYPES.get(vals.get("equipType"))
        eq_id = vals.get("equipId")
        mtrl_id = vals.get("mtrlId")
        out_qty = int(vals.get("setNum") or 1)
        if not prefix or not isinstance(eq_id, int) or eq_id <= 0 or out_qty <= 0:
            recipe_stat.rejected_count += 1
            recipe_stat.rejection_reasons["invalid_recipe_product"] += 1
            continue
        product_eid = f"er:{prefix}:{eq_id}"
        if product_eid not in entities_meta:
            recipe_stat.unmapped_count += 1
            _record_issue(
                writer, anomalies, kind="unmapped_recipe_product", source_table="ShopLineupParam_Recipe",
                record_id=rid, field_name="equipId", value=product_eid, detail="recipe product entity missing",
            )
            continue
        if not isinstance(mtrl_id, int) or mtrl_id < 0 or str(mtrl_id) not in mtrl_table.rows:
            recipe_stat.rejected_count += 1
            _resolve_material_set(
                mtrl_id if isinstance(mtrl_id, int) and mtrl_id >= 0 else 0,
                owner_table="ShopLineupParam_Recipe",
                owner_rid=rid,
                owner_stat=recipe_stat,
                issue_prefix="recipe",
            )
            continue
        mat_totals, _missing_mat = _resolve_material_set(
            mtrl_id,
            owner_table="ShopLineupParam_Recipe",
            owner_rid=rid,
            owner_stat=recipe_stat,
            issue_prefix="recipe",
        )
        if not mat_totals:
            recipe_stat.rejected_count += 1
            recipe_stat.rejection_reasons["empty_ingredients"] += 1
            continue
        flag_val = vals.get("eventFlag_forRelease")
        unlock_flag = flag_val if isinstance(flag_val, int) and flag_val > 0 else None
        recipe_id = f"er:recipe:{rid}"
        c_proof = writer.evidence([param_ref("ShopLineupParam_Recipe", rid), param_ref("EquipMtrlSetParam", str(mtrl_id))])
        writer.db.execute(
            "INSERT INTO crafts VALUES(?,?,?,?,?,?,?,?,?)",
            (writer.key, recipe_id, product_eid, out_qty, release_version,
             unlock_flag, "flag_gated" if unlock_flag else "not_required", None, c_proof),
        )
        for mat_eid, qty in sorted(mat_totals.items()):
            writer.db.execute(
                "INSERT INTO ingredients VALUES(?,?,?,?,?)",
                (writer.key, recipe_id, mat_eid, qty, c_proof),
            )
            ingredients_imported += 1
        recipe_stat.imported_count += 1

    def _row_has_positive_weight(vals: Mapping[str, Any]) -> bool:
        for s in range(1, 9):
            iid = vals.get(f"lotItemId{s:02d}")
            if not isinstance(iid, int) or iid <= 0:
                continue
            bp = vals.get(f"lotItemBasePoint{s:02d}")
            cp = vals.get(f"cumulateLotPoint{s:02d}")
            if (isinstance(bp, (int, float)) and bp > 0) or (isinstance(cp, (int, float)) and cp > 0):
                return True
        return False

    def _slot_is_zero_weight(vals: Mapping[str, Any], slot: int, *, row_weighted: bool) -> bool:
        if not row_weighted:
            return False
        bp_key = f"lotItemBasePoint{slot:02d}"
        cp_key = f"cumulateLotPoint{slot:02d}"
        if bp_key not in vals and cp_key not in vals:
            return False
        bp = vals.get(bp_key)
        cp = vals.get(cp_key)
        bp_num = int(bp) if isinstance(bp, (int, float)) else 0
        cp_num = int(cp) if isinstance(cp, (int, float)) else 0
        return bp_num <= 0 and cp_num <= 0

    # 7. Map item lots (ItemLotParam_map -> routes with method='map_lot', filtering zero-weight slots)
    map_lot_stat = stats_by_source["ItemLotParam_map"]
    map_lot_table = tables["ItemLotParam_map"]
    map_lot_stat.raw_count = len(map_lot_table.rows)
    map_lot_stat.dedup_count = len(map_lot_table.rows)
    map_valid_routes = 0
    for rid, row in sorted(map_lot_table.rows.items(), key=lambda kv: int(kv[0])):
        vals = row.values
        flag_val = vals.get("getItemFlagId")
        flag_str = str(flag_val) if isinstance(flag_val, int) and flag_val > 0 else None
        row_weighted = _row_has_positive_weight(vals)
        row_had_item = False
        for slot in range(1, 9):
            item_id = vals.get(f"lotItemId{slot:02d}")
            item_cat = vals.get(f"lotItemCategory{slot:02d}")
            item_num = vals.get(f"lotItemNum{slot:02d}")
            if not isinstance(item_id, int) or item_id <= 0:
                continue
            prefix = LOT_TYPES.get(item_cat) if isinstance(item_cat, int) else None
            if not prefix:
                continue
            if _slot_is_zero_weight(vals, slot, row_weighted=row_weighted):
                map_lot_stat.rejected_count += 1
                map_lot_stat.rejection_reasons["zero_weight_slot"] += 1
                continue
            target_eid = f"er:{prefix}:{item_id}"
            if target_eid not in entities_meta:
                map_lot_stat.unmapped_count += 1
                continue
            route_id = f"{route_prefix}:map_lot:{rid}:{slot}"
            proof = writer.evidence([param_ref("ItemLotParam_map", rid)])
            writer.db.execute(
                "INSERT INTO routes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, route_id, target_eid, "map_lot", None, None, None, None,
                 0 if flag_str else None, rid, flag_str, f"ItemLotParam_map:{rid}:{slot}",
                 encode(["map_lot"]), "verified_param_row", proof),
            )
            qty = item_num if isinstance(item_num, int) and item_num > 0 else 1
            writer.db.execute(
                "INSERT INTO conditions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, route_id, "requirements", 0, None, None, None, qty, None,
                 f"地图掉落表 ItemLotParam_map#{rid} 槽位 {slot}（数量 {qty}）",
                 f"ItemLotParam_map:{rid}:slot{slot}", None, None),
            )
            row_had_item = True
            map_valid_routes += 1
        if row_had_item:
            map_lot_stat.imported_count += 1
        else:
            map_lot_stat.rejected_count += 1
            map_lot_stat.rejection_reasons["no_mapped_item_slot"] += 1

    # 8. Enemy drops (NpcParam -> ItemLotParam_enemy group boundaries -> drops & verifiable enemy_drop routes)
    drop_stat = stats_by_source["ItemLotParam_enemy"]
    enemy_lot_table = tables["ItemLotParam_enemy"]
    npc_table = tables["NpcParam"]
    drop_stat.raw_count = len(enemy_lot_table.rows)
    drop_stat.dedup_count = len(enemy_lot_table.rows)

    referenced_enemy_roots: set[int] = {
        int(npc_row.values["itemLotId_enemy"])
        for npc_row in npc_table.rows.values()
        if isinstance(npc_row.values.get("itemLotId_enemy"), int) and npc_row.values["itemLotId_enemy"] > 0
    }
    enemy_group_rows: dict[int, list[int]] = {}
    for root_id in sorted(referenced_enemy_roots):
        if str(root_id) not in enemy_lot_table.rows:
            continue
        group_ids = [root_id]
        nxt = root_id + 1
        while str(nxt) in enemy_lot_table.rows and nxt not in referenced_enemy_roots:
            group_ids.append(nxt)
            nxt += 1
        enemy_group_rows[root_id] = group_ids

    drop_agg: dict[tuple[str, str], tuple[set[str], set[str]]] = {}
    enemy_route_agg: dict[tuple[int, int, int, str], tuple[set[str], str | None, int]] = {}
    for npc_rid, npc_row in npc_table.rows.items():
        name_id = npc_row.values.get("nameId")
        lot_id = npc_row.values.get("itemLotId_enemy")
        if not isinstance(lot_id, int) or lot_id <= 0:
            continue
        group_ids = enemy_group_rows.get(lot_id)
        if not group_ids:
            drop_stat.unmapped_count += 1
            continue
        creature_eid: str | None = (
            f"er:npc:{name_id}"
            if isinstance(name_id, int) and name_id > 0 and f"er:npc:{name_id}" in entities_meta
            else None
        )
        for cur_lot_id in group_ids:
            lot_row = enemy_lot_table.rows[str(cur_lot_id)]
            vals = lot_row.values
            enemy_row_weighted = _row_has_positive_weight(vals)
            for slot in range(1, 9):
                item_id = vals.get(f"lotItemId{slot:02d}")
                item_cat = vals.get(f"lotItemCategory{slot:02d}")
                item_num = vals.get(f"lotItemNum{slot:02d}")
                if not isinstance(item_id, int) or item_id <= 0:
                    continue
                prefix = LOT_TYPES.get(item_cat) if isinstance(item_cat, int) else None
                if not prefix:
                    continue
                if _slot_is_zero_weight(vals, slot, row_weighted=enemy_row_weighted):
                    drop_stat.rejected_count += 1
                    drop_stat.rejection_reasons["zero_weight_slot"] += 1
                    continue
                item_eid = f"er:{prefix}:{item_id}"
                if item_eid not in entities_meta:
                    drop_stat.unmapped_count += 1
                    continue
                if creature_eid is not None:
                    pair = (creature_eid, item_eid)
                    if pair not in drop_agg:
                        drop_agg[pair] = (set(), set())
                    drop_agg[pair][0].add(npc_rid)
                    drop_agg[pair][1].add(str(cur_lot_id))
                qty = item_num if isinstance(item_num, int) and item_num > 0 else 1
                rkey = (lot_id, cur_lot_id, slot, item_eid)
                if rkey not in enemy_route_agg:
                    enemy_route_agg[rkey] = (set(), creature_eid, qty)
                enemy_route_agg[rkey][0].add(npc_rid)
                if enemy_route_agg[rkey][1] is None and creature_eid is not None:
                    enemy_route_agg[rkey] = (enemy_route_agg[rkey][0], creature_eid, qty)

    for (creature_eid, item_eid), (npc_rows, lot_rows) in sorted(drop_agg.items()):
        sorted_npcs = sorted(npc_rows, key=int)
        sorted_lots = sorted(lot_rows, key=int)
        refs = [param_ref("NpcParam", sorted_npcs[0]), param_ref("ItemLotParam_enemy", sorted_lots[0])]
        writer.db.execute(
            "INSERT INTO drops VALUES(?,?,?,?,?,?)",
            (writer.key, creature_eid, item_eid, encode(sorted_npcs), encode(sorted_lots), writer.evidence(refs)),
        )
        drop_stat.imported_count += 1

    enemy_routes_imported = 0
    for (root_lot_id, cur_lot_id, slot, item_eid), (npc_rows, creature_eid, qty) in sorted(enemy_route_agg.items()):
        sorted_npcs = sorted(npc_rows, key=int)
        route_id = f"{route_prefix}:enemy_drop:{root_lot_id}:{cur_lot_id}:{slot}"
        tags = ["enemy_drop", f"lot_group:{root_lot_id}", *(f"npc_param:{rid}" for rid in sorted_npcs)]
        if creature_eid is None:
            tags.append("unnamed_npc")
        refs = [param_ref("NpcParam", sorted_npcs[0]), param_ref("ItemLotParam_enemy", str(cur_lot_id))]
        writer.db.execute(
            "INSERT OR IGNORE INTO routes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                writer.key,
                route_id,
                item_eid,
                "enemy_drop",
                creature_eid,
                None,
                None,
                None,
                1,
                str(cur_lot_id),
                None,
                f"ItemLotParam_enemy:{cur_lot_id}:{slot}",
                encode(tags),
                "verified_param_row",
                writer.evidence(refs),
            ),
        )
        enemy_routes_imported += 1

    # Sanity check: ensure zero ambiguous primary identity groups in this release
    ambiguous = writer.db.execute(
        "SELECT identity_id, members, primaries FROM ambiguous_primaries WHERE release=?",
        (writer.key,),
    ).fetchall()
    if ambiguous:
        raise ThtAdapterError(f"ambiguous primary identity groups detected: {[dict(r) for r in ambiguous[:5]]}")

    counts_by_type = dict(sorted(Counter(m["entity_type"] for m in entities_meta.values()).items()))
    return {
        "schema_version": 1,
        "dataset_id": dataset_id,
        "release": release_version,
        "mod_version": MOD_VERSION if dataset_id == DATASET_ID else release_version,
        "regulation_sha256": reg_sha,
        "regulation_version_code": reg_version,
        "totals": {
            "entities": len(entities_meta),
            "primary_entities": sum(1 for m in entities_meta.values() if m["primary_flag"] == 1),
            "goods_appearance_groups": len(appearance_groups) // 2,
            "counts_by_type": counts_by_type,
            "configurations": config_count,
            "measurements": measurement_count,
            "mechanics": mechanic_count,
            "defaults": defaults_imported,
            "ashes": ashes_imported,
            "compatible_ashes": compatible_imported,
            "crafts": recipe_stat.imported_count,
            "ingredients": ingredients_imported,
            "drops": drop_stat.imported_count,
            "map_routes": map_valid_routes,
            "enemy_routes": enemy_routes_imported,
            "shop_routes": shop_stat.imported_count,
            "classes": chara_stat.imported_count,
            "ambiguous_primaries": 0,
            "import_issues_recorded": writer.db.execute(
                "SELECT count(*) FROM import_issues WHERE release=?", (writer.key,)
            ).fetchone()[0],
        },
        "coverage_status": {
            "shops": "parsed",
            "recipes": "parsed",
            "map_lots": "parsed",
            "enemy_drops": "parsed",
            "starting_classes": "parsed",
            "weapon_effects_fmg": "parsed" if weapon_effect_texts else "absent",
            "scaling_thresholds_table": "parsed" if scaling_thresholds else "absent",
            "emevd_boss_and_quest_events": "uncovered_no_parser",
            "talk_esd_quests": "uncovered_no_parser",
        },
        "tht_specific": {
            "weapon_effects_count": len(weapon_effect_texts),
            "scaling_thresholds_count": len(scaling_thresholds),
            "scaling_thresholds": scaling_thresholds,
        },
        "sources": {k: v.to_dict() for k, v in sorted(stats_by_source.items())},
        "placeholder_dispositions": {
            "admitted_active_count": sum(
                1 for d in placeholder_dispositions if d["disposition"] == "upstream_mislabeled_active"
            ),
            "excluded_count": sum(
                1 for d in placeholder_dispositions if d["disposition"] != "upstream_mislabeled_active"
            ),
            "counts_by_disposition": dict(
                sorted(Counter(d["disposition"] for d in placeholder_dispositions).items())
            ),
            "records": placeholder_dispositions,
        },
        "anomaly_samples": anomalies,
    }

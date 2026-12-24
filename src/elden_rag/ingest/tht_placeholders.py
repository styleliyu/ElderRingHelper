"""Placeholder detection, FMG patch layering, and audited disposition registry for THT.

Separates pure placeholder/layering rules and reviewed upstream-mislabeled dispositions
from ``tht_adapter.py`` so every boundary case is independently testable and traceable.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any, Literal

from elden_rag.ingest.convergence import EMPTY_NAMES, TextRow

DispositionKind = Literal[
    "upstream_mislabeled_active",
    "omnipotent_merchant_only_cut_content",
    "unused_vanilla_cut_content",
    "weapon_affinity_placeholder",
    "unreviewed_placeholder",
]

# Exact dummy/empty patch markers (with no gameplay body text) that must not overwrite
# valid text from a lower FMG patch layer (base < dlc01 < dlc02).
_LAYER_DUMMY_RE = re.compile(
    r"^(?:%null%|dummy|dlc dummy|\[dummy\]|<dummy>|\[error\]|<error>|<\?null\?>|\(dummytext\)|\*+)$",
    re.IGNORECASE,
)

# Technical marker prefixes that indicate cut/internal/error FMG rows even when followed
# by trailing body text (e.g. "[ERROR]死眠长裤", "[DUMMY]测试物品", "<ERROR>foo").
_PREFIX_PLACEHOLDER_RE = re.compile(r"^(?:\[error\]|\[dummy\]|<error>)", re.IGNORECASE)


@dataclass(frozen=True)
class PlaceholderDisposition:
    entity_id: str
    disposition: DispositionKind
    raw_name_zh: str | None
    reviewed_name_zh: str | None
    reviewed_name_en: str | None
    reason: str
    evidence_refs: tuple[str, ...] = ()
    disambiguation_hint_zh: str | None = None
    disambiguation_hint_en: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "disposition": self.disposition,
            "raw_name_zh": self.raw_name_zh,
            "reviewed_name_zh": self.reviewed_name_zh,
            "reviewed_name_en": self.reviewed_name_en,
            "reason": self.reason,
            "evidence_refs": list(self.evidence_refs),
            "disambiguation_hint_zh": self.disambiguation_hint_zh,
            "disambiguation_hint_en": self.disambiguation_hint_en,
        }


# Explicitly reviewed upstream-mislabeled entries with independent parameter, text, and
# non-omnipotent acquisition evidence proving real in-game implementation in THT standard mode.
REVIEWED_UPSTREAM_MISLABELED_ENTITIES: dict[str, PlaceholderDisposition] = {
    "er:goods:8156": PlaceholderDisposition(
        entity_id="er:goods:8156",
        disposition="upstream_mislabeled_active",
        raw_name_zh="[ERROR]墓地乌鸦的信",
        reviewed_name_zh="墓地乌鸦的信",
        reviewed_name_en=None,
        reason=(
            "重回巅峰修复咖列废案支线，主动补写原本为空的 GoodsCaption、"
            "修改 EquipParamGoods(goodsType: 1→12, iconId: 0→294, rarity: 1→2) "
            "并新增地图拾取 ItemLotParam_map#1038430030 (flag 1030300803)；作者遗留原版 [ERROR] 名称前缀。"
        ),
        evidence_refs=(
            "GoodsCaption#8156",
            "EquipParamGoods#8156",
            "ItemLotParam_map#1038430030",
            "er:mechanic:tht-restored-cut-quests",
        ),
        disambiguation_hint_zh="咖列支线 · 鸟爪上的暗语信",
        disambiguation_hint_en="Kalé Quest · Bird-Talon Cipher Letter",
    ),
    "er:goods:8181": PlaceholderDisposition(
        entity_id="er:goods:8181",
        disposition="upstream_mislabeled_active",
        raw_name_zh="[ERROR]墓地乌鸦的信",
        reviewed_name_zh="墓地乌鸦的信",
        reviewed_name_en=None,
        reason=(
            "重回巅峰修复咖列废案支线，主动补写原本为空的 GoodsCaption、"
            "修改 EquipParamGoods(iconId: 0→294, rarity: 1→2) "
            "并新增地图拾取 ItemLotParam_map#11002000 (flag 1030300805)；作者遗留原版 [ERROR] 名称前缀。"
        ),
        evidence_refs=(
            "GoodsCaption#8181",
            "EquipParamGoods#8181",
            "ItemLotParam_map#11002000",
            "er:mechanic:tht-restored-cut-quests",
        ),
        disambiguation_hint_zh="咖列支线 · 王城地底来信",
        disambiguation_hint_en="Kalé Quest · Subterranean Leyndell Letter",
    ),
}

# Explicitly audited excluded placeholders from the 81 [ERROR] rows found in THT v1.17.1:
# - 7 cut armor/talisman rows appearing ONLY in the grace omnipotent merchant (>=9080000) with
#   zero text/param edits from vanilla (quarantined under Policy 2A).
# - 24 unused vanilla cut-content rows with zero Mod edits.
# - 48 weapon affinity FMG placeholders (4 roots x 12 affinities); primary weapons already
#   project full affinity matrices directly from EquipParamWeapon when gemMountType enables it.
_OMNIPOTENT_MERCHANT_ONLY_CUT_ITEMS: dict[str, tuple[str, str]] = {
    "er:protector:1930300": ("[ERROR]死眠长裤", "ShopLineupParam#9118390 (omnipotent merchant only; vanilla headEquip=1 cut armor)"),
    "er:protector:700000": ("[ERROR]勇士额带", "ShopLineupParam#9112140 (omnipotent merchant only; zero vanilla param/text edits)"),
    "er:protector:700100": ("[ERROR]勇士战袍", "ShopLineupParam#9115020 (omnipotent merchant only; zero vanilla param/text edits)"),
    "er:protector:700200": ("[ERROR]勇士腕套", "ShopLineupParam#9116740 (omnipotent merchant only; zero vanilla param/text edits)"),
    "er:protector:700300": ("[ERROR]勇士绑腿", "ShopLineupParam#9118380 (omnipotent merchant only; zero vanilla param/text edits)"),
    "er:protector:701000": ("[ERROR]勇士皮盔", "ShopLineupParam#9112150 (omnipotent merchant only; zero vanilla param/text edits)"),
    "er:accessory:6100": ("[ERROR]纠缠脐带", "ShopLineupParam#9121550 (omnipotent merchant only; zero vanilla param/text edits)"),
}

_UNUSED_VANILLA_CUT_ITEMS: dict[str, tuple[str, str]] = {
    "er:protector:702000": ("[ERROR]勇士战袍（轻装）", "原版未实装废案，THT 文本/参数/商店均零改动"),
    "er:goods:480": ("[ERROR]附绳结冰壶", "原版未实装废案消耗品，THT 零改动"),
    "er:goods:1220": ("[ERROR]抗死肉干", "原版未实装废案消耗品，THT 零改动"),
    "er:goods:1350": ("[ERROR]抗死白肉干", "原版未实装废案消耗品，THT 零改动"),
    "er:goods:1570": ("[ERROR]附绳结冰油脂", "原版未实装废案消耗品，THT 零改动"),
    "er:goods:3020": ("[ERROR]米兰达的祈祷", "原版废案残留（仅原版废弃掉落表 #30），THT 零改动"),
    "er:goods:3300": ("[ERROR]圣水油脂", "原版未实装废案消耗品，THT 零改动"),
    "er:goods:8102": ("[ERROR]透光床帘恩惠", "原版未实装废案消耗品，THT 零改动"),
    "er:goods:8130": ("[ERROR]菈雅的项链", "原版废弃槽位（原版废弃地图表 #100810），THT 零改动"),
    "er:goods:8147": ("[ERROR]“银色泪滴”阿史米", "原版未实装阿史米废案支线残留，THT 未恢复该支线且零改动"),
    "er:goods:8189": ("[ERROR]伊吉的自白信", "原版未实装废案文本，THT 零改动"),
    "er:goods:8192": ("[ERROR]阿史米的蜕壳", "原版未实装阿史米废案支线残留，THT 零改动"),
    "er:goods:8195": ("[ERROR]“银蛹”阿史米", "原版未实装阿史米废案支线残留，THT 零改动"),
    "er:goods:8706": ("[ERROR]文件：关于大棺木", "原版未实装废案文件，THT 零改动"),
    "er:goods:8756": ("[ERROR]文件：关于大棺木", "原版未实装废案文件，THT 零改动"),
    "er:goods:8863": ("[ERROR]黄金律法原本", "原版未实装废案祷告书，THT 零改动"),
    "er:goods:8934": ("[ERROR]流浪商人的铃珠【１１】", "原版废弃铃珠槽位（原版废弃地图表 #119065），THT 零改动"),
    "er:goods:9195": ("[ERROR]说明：多人联机游玩", "原版未实装说明占位，THT 零改动"),
    "er:goods:9304": ("[ERROR]亡命战士的制作笔记【５】", "原版未实装废案制作笔记，THT 零改动"),
    "er:goods:9324": ("[ERROR]武器工匠的制作笔记【５】", "原版未实装废案制作笔记，THT 零改动"),
    "er:goods:9362": ("[ERROR]传道士的制作笔记【３】", "原版未实装废案制作笔记，THT 零改动"),
    "er:goods:9381": ("[ERROR]调香师的制作笔记【１】", "原版未实装废案制作笔记，THT 零改动"),
    "er:goods:9382": ("[ERROR]调香师的制作笔记【２】", "原版未实装废案制作笔记，THT 零改动"),
    "er:goods:9393": ("[ERROR]调香师的制作笔记【１３】", "原版未实装废案制作笔记，THT 零改动"),
}

_WEAPON_AFFINITY_PLACEHOLDER_ROOTS: dict[int, str] = {
    9080000: "蛇骨刀（主武器已直接按 EquipParamWeapon 投影全部 12 种质变数值，[ERROR] 派生实体隔离）",
    17070000: "大树矛（主武器已直接按 EquipParamWeapon 投影全部 12 种质变数值，[ERROR] 派生实体隔离）",
    23020000: "巨型棍棒（THT 中不可质变，12 条 [ERROR] 派生槽位为原版废弃占位）",
    23130000: "山妖大槌（主武器已直接按 EquipParamWeapon 投影全部 12 种质变数值，[ERROR] 派生实体隔离）",
}

REVIEWED_EXCLUDED_PLACEHOLDERS: dict[str, PlaceholderDisposition] = {}
for _eid, (_raw, _ev) in _OMNIPOTENT_MERCHANT_ONLY_CUT_ITEMS.items():
    REVIEWED_EXCLUDED_PLACEHOLDERS[_eid] = PlaceholderDisposition(
        entity_id=_eid,
        disposition="omnipotent_merchant_only_cut_content",
        raw_name_zh=_raw,
        reviewed_name_zh=None,
        reviewed_name_en=None,
        reason=f"原版未完工废案装备，仅在赐福万能商人上架且文本/参数零改动；按策略 2A 排除隔离（{_ev}）。",
        evidence_refs=(_ev.split(" ", 1)[0],),
    )
for _eid, (_raw, _reason) in _UNUSED_VANILLA_CUT_ITEMS.items():
    REVIEWED_EXCLUDED_PLACEHOLDERS[_eid] = PlaceholderDisposition(
        entity_id=_eid,
        disposition="unused_vanilla_cut_content",
        raw_name_zh=_raw,
        reviewed_name_zh=None,
        reviewed_name_en=None,
        reason=_reason,
    )
for _root_id, _root_reason in _WEAPON_AFFINITY_PLACEHOLDER_ROOTS.items():
    for _step in range(1, 13):
        _var_eid = f"er:weapon:{_root_id + _step * 100}"
        REVIEWED_EXCLUDED_PLACEHOLDERS[_var_eid] = PlaceholderDisposition(
            entity_id=_var_eid,
            disposition="weapon_affinity_placeholder",
            raw_name_zh=None,
            reviewed_name_zh=None,
            reviewed_name_en=None,
            reason=_root_reason,
            evidence_refs=(f"EquipParamWeapon#{_root_id}",),
        )


def is_placeholder_text(text: str | None) -> bool:
    """Return True if *text* is empty, an exact dummy token, or starts with a technical error marker."""
    if text is None:
        return True
    stripped = text.strip()
    if not stripped:
        return True
    if stripped.casefold() in EMPTY_NAMES:
        return True
    if _LAYER_DUMMY_RE.match(stripped):
        return True
    if _PREFIX_PLACEHOLDER_RE.match(stripped):
        return True
    return False


def is_layer_dummy_slot(text: str) -> bool:
    """Return True ONLY for pure dummy/placeholder patch slots without trailing gameplay text.

    Used during FMG layer resolution so a DLC patch slot like ``DLC dummy`` does not erase a
    valid lower-layer entry (e.g. ``ArtsName#10`` = ``无战技``), whereas an explicit empty
    string ``""`` (higher-layer deletion) or ``[ERROR]旧名`` does NOT fall back to lower layers.
    """
    stripped = text.strip()
    if not stripped:
        return False
    return bool(_LAYER_DUMMY_RE.match(stripped))


def resolve_fmg_layer(
    layers: Mapping[int, Sequence[TextRow]],
) -> tuple[TextRow | None, dict[str, Any] | None]:
    """Resolve one FMG (family, record_id) across patch layers (base=0 < dlc01=1 < dlc02=2).

    Rules:
    - ``text is None`` (encoded as ``%null%`` in XML) means absent at this layer -> inherit lower.
    - Explicit empty string ``""`` means deleted at this layer -> stop and return empty row.
    - Pure dummy patch slots (e.g. ``DLC dummy``) are skipped if a lower layer has valid text;
      otherwise the highest dummy slot is returned for downstream audit logging.
    - Conflicting non-null texts at the same effective layer return ``(None, conflict_issue)``.
    """
    fallback_placeholder: TextRow | None = None
    for layer in sorted(layers, reverse=True):
        rows = [row for row in layers[layer] if row.text is not None]
        if not rows:
            continue
        non_dummy = [row for row in rows if not is_layer_dummy_slot(row.text or "")]
        if not non_dummy:
            if fallback_placeholder is None:
                fallback_placeholder = rows[0]
            continue
        distinct = {row.text for row in non_dummy}
        if len(distinct) != 1:
            sample = non_dummy[0]
            return None, {
                "kind": "conflicting_text",
                "table": sample.table,
                "id": sample.record_id,
                "layer": layer,
                "occurrences": len(non_dummy),
                "status": "unresolved",
            }
        return non_dummy[0], None
    return fallback_placeholder, None


def verify_reviewed_mislabeled_evidence(
    entity_id: str,
    *,
    dataset_id: str,
    param_values: Mapping[str, Any] | None,
    caption_text: str | None,
) -> PlaceholderDisposition | None:
    """Admit a reviewed upstream-mislabeled entry ONLY when dataset and independent evidence match."""
    if dataset_id != "the-hollow-throne":
        return None
    disp = REVIEWED_UPSTREAM_MISLABELED_ENTITIES.get(entity_id)
    if disp is None:
        return None
    if not caption_text or is_placeholder_text(caption_text):
        return None
    if entity_id in ("er:goods:8156", "er:goods:8181"):
        icon_id = (param_values or {}).get("iconId")
        if icon_id != 294:
            return None
        if entity_id == "er:goods:8156" and (param_values or {}).get("goodsType") != 12:
            return None
    return disp


def classify_placeholder_disposition(
    entity_id: str,
    raw_name_zh: str | None,
    *,
    family: str = "",
    record_id: str = "",
) -> PlaceholderDisposition:
    """Return the audited disposition for an excluded placeholder row."""
    existing = REVIEWED_EXCLUDED_PLACEHOLDERS.get(entity_id)
    if existing is not None:
        if existing.raw_name_zh is None and raw_name_zh is not None:
            return PlaceholderDisposition(
                entity_id=existing.entity_id,
                disposition=existing.disposition,
                raw_name_zh=raw_name_zh,
                reviewed_name_zh=existing.reviewed_name_zh,
                reviewed_name_en=existing.reviewed_name_en,
                reason=existing.reason,
                evidence_refs=existing.evidence_refs,
            )
        return existing
    if family == "Weapon" and record_id.isdigit() and int(record_id) % 10000 != 0:
        return PlaceholderDisposition(
            entity_id=entity_id,
            disposition="weapon_affinity_placeholder",
            raw_name_zh=raw_name_zh,
            reviewed_name_zh=None,
            reviewed_name_en=None,
            reason="带占位前缀的武器质变派生槽位，排除隔离以免污染公开索引与别名。",
        )
    return PlaceholderDisposition(
        entity_id=entity_id,
        disposition="unreviewed_placeholder",
        raw_name_zh=raw_name_zh,
        reviewed_name_zh=None,
        reviewed_name_en=None,
        reason="带技术占位标记且无独立实装证据，按保守策略隔离排除。",
    )

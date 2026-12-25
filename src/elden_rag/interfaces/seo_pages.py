"""Server-side rendered clean-URL HTML pages and dynamic sitemaps for SEO/GEO.

Crawlers and AI search engines often skip JavaScript execution and ignore URL
fragments (``#/entry/...``).  This module renders zero-JS semantic HTML pages
with JSON-LD structured data, canonical links, and dynamic XML sitemaps directly
from the active read-only ``CatalogService`` and ``KnowledgeFacade``.
"""

from __future__ import annotations

from datetime import date
import html
import json
import os
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response

from elden_rag.application.acquisition_presentation import (
    UNCONFIRMED_ACQUISITION_EN,
    UNCONFIRMED_ACQUISITION_ZH,
    collapse_grace_distances,
    format_condition_texts,
    format_region_and_location,
    needs_location_placeholder,
    sanitize_acquisition_dict,
)
from elden_rag.application.comparison_coverage import coverage_text
from elden_rag.application.diff_presentation import (
    localized_diff_field_label,
    project_public_dataset_diff_dict,
)
from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.facade import EntryDetailRequest, FacadeErrorCode, KnowledgeFacadeError

_SITE_NAME = "交界地手记 · 艾尔登法环资料库"
_SITE_NAME_EN = "Lands Between Compendium · Elden Ring Knowledge Base"
_DATASET_LABELS = {
    "eldenring": "游戏原版",
    "convergence": "法魂 Mod（The Convergence）",
    "the-hollow-throne": "重回巅峰 Mod（The Hollow Throne）",
}
_DATASET_LABELS_EN = {
    "eldenring": "Base Game",
    "convergence": "The Convergence Mod",
    "the-hollow-throne": "The Hollow Throne Mod",
}
_TYPE_LABELS_EN = {
    "weapon": "Weapon",
    "shield": "Shield",
    "ammo": "Ammo",
    "armor": "Armor",
    "talisman": "Talisman",
    "sorcery": "Sorcery",
    "incantation": "Incantation",
    "spell": "Spell",
    "ash_of_war": "Ash of War",
    "skill": "Skill",
    "spirit_ash": "Spirit Ash",
    "consumable": "Consumable",
    "material": "Material",
    "item": "Item",
    "character": "Character",
    "other_npc": "Other NPC",
    "npc": "NPC",
    "boss": "Boss",
    "creature": "Creature",
    "location": "Location",
    "class": "Starting Class",
    "mechanic": "Mechanic",
}
_DIFF_STATUS_LABELS_EN = {
    "added": "Mod Added",
    "modified": "Mod Changed",
    "unchanged": "Unchanged",
    "partial": "Partial Diff",
}
_DIFF_FIELD_LABELS_EN = {
    "attackBasePhysics": "Base Physical Attack",
    "attackBaseMagic": "Base Magic Attack",
    "attackBaseFire": "Base Fire Attack",
    "attackBaseThunder": "Base Lightning Attack",
    "attackBaseDark": "Base Holy Attack",
    "correctStrength": "Strength Scaling",
    "correctAgility": "Dexterity Scaling",
    "correctMagic": "Intelligence Scaling",
    "correctFaith": "Faith Scaling",
    "correctLuck": "Arcane Scaling",
    "properStrength": "Strength Req",
    "properAgility": "Dexterity Req",
    "properMagic": "Intelligence Req",
    "properFaith": "Faith Req",
    "properLuck": "Arcane Req",
    "weight": "Weight",
    "bleed": "Blood Loss Buildup",
    "frost": "Frostbite Buildup",
    "poison": "Poison Buildup",
    "scarlet_rot": "Scarlet Rot Buildup",
    "sleep": "Sleep Buildup",
    "madness": "Madness Buildup",
    "death_blight": "Death Blight Buildup",
}
_TYPE_LABELS = {
    "weapon": "武器",
    "shield": "盾牌",
    "ammo": "箭矢／弩箭",
    "armor": "防具",
    "talisman": "护符",
    "sorcery": "魔法",
    "incantation": "祷告",
    "spell": "法术",
    "ash_of_war": "战灰",
    "skill": "战技",
    "spirit_ash": "骨灰",
    "consumable": "消耗品",
    "material": "制作材料",
    "item": "物品",
    "character": "人物",
    "other_npc": "其他 NPC",
    "npc": "NPC",
    "boss": "首领",
    "creature": "生物／敌人",
    "location": "地点",
    "class": "初始职业",
    "mechanic": "机制",
}
_DIFF_STATUS_LABELS = {
    "added": "Mod 新增",
    "modified": "Mod 改动",
    "unchanged": "与原版一致",
    "partial": "部分对照",
}
_STAT_LABELS = {
    "physical": "物理",
    "magic": "魔力",
    "fire": "火",
    "lightning": "雷",
    "holy": "圣",
    "strength": "力气",
    "dexterity": "灵巧",
    "intelligence": "智力",
    "faith": "信仰",
    "arcane": "感应",
    "weight": "重量",
    "fp_cost": "专注值消耗",
    "stamina_cost": "精力消耗",
    "slots": "记忆空格",
    "poise": "强韧度",
    "critical": "致命一击",
    "strike": "打击",
    "slash": "斩击",
    "pierce": "突刺",
    "bleed": "出血",
    "frost": "冻伤",
    "poison": "中毒",
    "scarlet_rot": "猩红腐败",
    "sleep": "催眠",
    "madness": "发狂",
    "death_blight": "死亡咒死",
}
_STAT_LABELS_EN = {
    "physical": "Physical",
    "magic": "Magic",
    "fire": "Fire",
    "lightning": "Lightning",
    "holy": "Holy",
    "strength": "Strength",
    "dexterity": "Dexterity",
    "intelligence": "Intelligence",
    "faith": "Faith",
    "arcane": "Arcane",
    "weight": "Weight",
    "fp_cost": "FP Cost",
    "stamina_cost": "Stamina Cost",
    "slots": "Memory Slots",
    "poise": "Poise",
    "critical": "Critical",
    "strike": "Strike",
    "slash": "Slash",
    "pierce": "Pierce",
    "bleed": "Bleed",
    "frost": "Frostbite",
    "poison": "Poison",
    "scarlet_rot": "Scarlet Rot",
    "sleep": "Sleep",
    "madness": "Madness",
    "death_blight": "Death Blight",
}


def _public_base_url(request: Request) -> str:
    configured = os.environ.get("ELDEN_RAG_PUBLIC_BASE_URL", "").strip().rstrip("/")
    if configured:
        return configured
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}".rstrip("/")


def _escape(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def _json_ld_script(payload: dict[str, Any]) -> str:
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script type="application/ld+json">{serialized}</script>'


def _dataset_label(dataset_id: str, lang: str = "zh") -> str:
    if lang == "en":
        return _DATASET_LABELS_EN.get(dataset_id, dataset_id)
    return _DATASET_LABELS.get(dataset_id, dataset_id)


def _type_label(entity_type: str | None, lang: str = "zh") -> str:
    if not entity_type:
        return "Entry" if lang == "en" else "词条"
    if lang == "en":
        return _TYPE_LABELS_EN.get(entity_type, entity_type)
    return _TYPE_LABELS.get(entity_type, entity_type)


def _with_lang(path: str, lang: str) -> str:
    if lang != "en":
        return path
    sep = "&" if "?" in path else "?"
    return f"{path}{sep}lang=en"


def _entry_path(dataset_id: str, entity_id: str, lang: str = "zh") -> str:
    encoded = quote(entity_id, safe="")
    base = f"/entries/{encoded}" if dataset_id == "eldenring" else f"/datasets/{dataset_id}/entries/{encoded}"
    return _with_lang(base, lang)


def _catalog_path(dataset_id: str, lang: str = "zh") -> str:
    base = "/entries/" if dataset_id == "eldenring" else f"/datasets/{dataset_id}/entries/"
    return _with_lang(base, lang)


def _spa_entry_url(dataset_id: str, entity_id: str, lang: str = "zh") -> str:
    encoded = quote(entity_id, safe="")
    params = []
    if dataset_id != "eldenring":
        params.append(f"dataset={quote(dataset_id, safe='')}")
    if lang == "en":
        params.append("lang=en")
    query = f"?{'&'.join(params)}" if params else ""
    return f"/ui/{query}#/entry/{encoded}"


def _spa_home_url(dataset_id: str, lang: str = "zh") -> str:
    params = []
    if dataset_id != "eldenring":
        params.append(f"dataset={quote(dataset_id, safe='')}")
    if lang == "en":
        params.append("lang=en")
    query = f"?{'&'.join(params)}" if params else ""
    return f"/ui/{query}"


def _base_styles(dataset_id: str) -> str:
    accent = "#4cd3a5" if dataset_id == "convergence" else "#d9b76c"
    accent_bg = "rgba(76,211,165,0.12)" if dataset_id == "convergence" else "rgba(217,183,108,0.12)"
    return (
        f":root{{--bg:#0e0f10;--card:#15171a;--border:#262a30;--text:#e8e6df;--muted:#9ca3af;--accent:{accent};--accent-bg:{accent_bg};}}"
        "*{box-sizing:border-box}"
        "body{margin:0;background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,'Segoe UI',Roboto,'Noto Sans SC',sans-serif;line-height:1.65}"
        "a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}"
        "header{border-bottom:1px solid var(--border);background:#121417;padding:14px 20px}"
        ".wrap{max-width:960px;margin:0 auto;padding:0 16px}"
        ".topbar{display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between}"
        ".brand{font-weight:700;color:var(--text);font-size:1.05rem}"
        ".nav{display:flex;flex-wrap:wrap;gap:14px;font-size:.92rem}"
        "main{padding:24px 16px 48px}"
        ".crumb{font-size:.88rem;color:var(--muted);margin-bottom:16px}"
        ".card{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:18px 20px;margin-bottom:16px}"
        ".hero{display:flex;flex-wrap:wrap;gap:18px;align-items:flex-start;justify-content:space-between}"
        ".hero img{width:144px;height:144px;object-fit:contain;border-radius:8px;border:1px solid var(--border);background:#0b0c0e}"
        "h1{margin:6px 0 4px;font-size:1.75rem;color:var(--accent);line-height:1.25}"
        "h2{margin:0 0 12px;font-size:1.15rem;color:var(--text);border-bottom:1px solid var(--border);padding-bottom:6px}"
        ".en{color:var(--muted);font-size:1rem;margin:0 0 12px}"
        ".badges{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:6px}"
        ".badge{display:inline-block;padding:2px 9px;border-radius:999px;font-size:.8rem;background:var(--accent-bg);color:var(--accent);border:1px solid var(--border)}"
        ".actions{display:flex;flex-wrap:wrap;gap:10px;margin-top:12px}"
        ".btn{display:inline-block;padding:6px 14px;border-radius:6px;border:1px solid var(--accent);background:var(--accent-bg);color:var(--accent);font-size:.9rem;font-weight:600}"
        ".btn-secondary{border-color:var(--border);background:transparent;color:var(--text)}"
        "table{width:100%;border-collapse:collapse;font-size:.92rem;margin-top:6px}"
        "th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--border)}"
        "th{color:var(--muted);font-weight:600}"
        "ul.list{list-style:none;padding:0;margin:0;display:grid;gap:8px}"
        "ul.list li{display:flex;justify-content:space-between;gap:12px;padding:10px 12px;border:1px solid var(--border);border-radius:8px;background:#121417}"
        ".muted{color:var(--muted)}"
        ".pager{display:flex;gap:12px;align-items:center;margin-top:18px;font-size:.92rem}"
        "footer{border-top:1px solid var(--border);padding:18px 16px;color:var(--muted);font-size:.85rem;text-align:center}"
    )


def _render_shell(
    *,
    dataset_id: str,
    title: str,
    description: str,
    canonical_url: str,
    body_html: str,
    lang: str = "zh",
    alternate_zh_url: str | None = None,
    alternate_en_url: str | None = None,
    robots: str = "index, follow",
    og_image: str | None = None,
    json_ld: dict[str, Any] | None = None,
    extra_head: str = "",
) -> str:
    is_en = lang == "en"
    site_name = _SITE_NAME_EN if is_en else _SITE_NAME
    og_image_tags = ""
    if og_image:
        og_image_tags = (
            f'<meta property="og:image" content="{_escape(og_image)}" />'
            f'<meta name="twitter:image" content="{_escape(og_image)}" />'
        )
    hreflang_tags = ""
    if alternate_zh_url:
        hreflang_tags += f'<link rel="alternate" hreflang="zh-CN" href="{_escape(alternate_zh_url)}" />'
    if alternate_en_url:
        hreflang_tags += f'<link rel="alternate" hreflang="en" href="{_escape(alternate_en_url)}" />'
    ld_html = _json_ld_script(json_ld) if json_ld else ""
    ds_label = _dataset_label(dataset_id, lang)
    switch_href = alternate_zh_url if is_en else alternate_en_url
    switch_link = (
        f'<a href="{_escape(switch_href)}">{"简体中文" if is_en else "English"}</a>'
        if switch_href
        else ""
    )
    return (
        "<!doctype html>"
        f'<html lang="{"en" if is_en else "zh-CN"}">'
        "<head>"
        '<meta charset="UTF-8" />'
        '<meta name="viewport" content="width=device-width, initial-scale=1.0" />'
        f'<meta name="robots" content="{_escape(robots)}" />'
        f"<title>{_escape(title)}</title>"
        f'<meta name="description" content="{_escape(description)}" />'
        f'<link rel="canonical" href="{_escape(canonical_url)}" />'
        f"{hreflang_tags}"
        '<meta property="og:type" content="article" />'
        f'<meta property="og:locale" content="{"en_US" if is_en else "zh_CN"}" />'
        f'<meta property="og:site_name" content="{_escape(site_name)}" />'
        f'<meta property="og:url" content="{_escape(canonical_url)}" />'
        f'<meta property="og:title" content="{_escape(title)}" />'
        f'<meta property="og:description" content="{_escape(description)}" />'
        f"{og_image_tags}"
        '<meta name="twitter:card" content="summary" />'
        f'<meta name="twitter:title" content="{_escape(title)}" />'
        f'<meta name="twitter:description" content="{_escape(description)}" />'
        f"{extra_head}"
        f"{ld_html}"
        f"<style>{_base_styles(dataset_id)}</style>"
        "</head>"
        "<body>"
        "<header><div class=\"wrap topbar\">"
        f'<a class="brand" href="{_escape(_spa_home_url(dataset_id, lang))}">{_escape(site_name)} · {_escape(ds_label)}</a>'
        '<nav class="nav">'
        f'<a href="{_escape(_spa_home_url(dataset_id, lang))}">{"Interactive Search" if is_en else "交互检索界面"}</a>'
        f'<a href="{_escape(_catalog_path(dataset_id, lang))}">{"Directory" if is_en else "词条目录"}</a>'
        f'<a href="{_escape(_catalog_path("eldenring", lang))}">{"Base Game" if is_en else "游戏原版目录"}</a>'
        f'<a href="{_escape(_catalog_path("convergence", lang))}">{"Convergence Mod" if is_en else "法魂 Mod 目录"}</a>'
        f"{switch_link}"
        "</nav>"
        "</div></header>"
        f'<main class="wrap">{body_html}</main>'
        "<footer><div class=\"wrap\">"
        f"{_escape(site_name)} · "
        '<a href="https://beian.miit.gov.cn/">皖ICP备2026039197号-2</a>'
        "</div></footer>"
        "</body></html>"
    )


def _format_kv_table(pairs: list[tuple[str, Any]]) -> str:
    rows = [
        f"<tr><th>{_escape(k)}</th><td>{_escape(v)}</td></tr>"
        for k, v in pairs
        if v is not None and v != "" and v != []
    ]
    if not rows:
        return ""
    return f"<table><tbody>{''.join(rows)}</tbody></table>"


def _render_dataset_diff_section(data: dict[str, Any], dataset_id: str, lang: str = "zh") -> str:
    if dataset_id == "eldenring" or str(data.get("dataset_id") or "") == "eldenring":
        return ""
    is_en = lang == "en"
    projected = project_public_dataset_diff_dict(data)
    diff_items = projected.get("diff_items") or []
    if not diff_items:
        return ""
    status = projected.get("status")
    status_label = (
        _DIFF_STATUS_LABELS_EN.get(str(status), str(status or ""))
        if is_en
        else _DIFF_STATUS_LABELS.get(str(status), str(status or ""))
    )
    paired_ds = projected.get("paired_dataset_id")
    paired_id = projected.get("paired_entity_id")
    mod_dataset_id = str(projected.get("dataset_id") or dataset_id)
    mod_label = _dataset_label(mod_dataset_id, lang)
    paired_name = (
        (projected.get("paired_name_en") or projected.get("paired_name_zh") or paired_id)
        if is_en
        else (projected.get("paired_name_zh") or projected.get("paired_name_en") or paired_id)
    )
    parts: list[str] = []
    if status_label:
        parts.append(f"<p>{'Status: ' if is_en else '对比状态：'}<strong>{_escape(status_label)}</strong>")
        if paired_ds and paired_id:
            parts.append(
                f' · {"Paired entry: " if is_en else "对应条目："}'
                f'<a href="{_escape(_entry_path(str(paired_ds), str(paired_id), lang))}">'
                f"{_escape(_dataset_label(str(paired_ds), lang))} - {_escape(paired_name)}</a>"
            )
        parts.append("</p>")
    rows = []
    for item in diff_items:
        if not isinstance(item, dict):
            continue
        field_key = str(item.get("field") or "")
        label = localized_diff_field_label(field_key, is_en=is_en)
        if not label:
            continue
        unit = str(item.get("unit") or "")
        vanilla = item.get("vanilla_value")
        mod_val = item.get("mod_value")
        v_text = "—" if vanilla is None else f"{vanilla}{unit}"
        m_text = "—" if mod_val is None else f"{mod_val}{unit}"
        delta = item.get("delta") or "—"
        rows.append(
            "<tr>"
            f"<td>{_escape(label)}</td>"
            f"<td>{_escape(v_text)}</td>"
            f"<td>{_escape(m_text)}</td>"
            f"<td>{_escape(delta)}</td>"
            "</tr>"
        )
    if not rows:
        return ""
    headers = ("Field", "Base Game", mod_label, "Delta") if is_en else ("字段", "游戏原版", mod_label, "变化")
    parts.append(
        f"<table><thead><tr><th>{_escape(headers[0])}</th><th>{_escape(headers[1])}</th><th>{_escape(headers[2])}</th><th>{_escape(headers[3])}</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )
    heading = (
        f"Diff vs. Base Game · {len(rows)}"
        if is_en
        else f"与原版差异对照 · {len(rows)} 项改动"
    )
    return f'<section class="card"><h2>{_escape(heading)}</h2>{"".join(parts)}</section>'


def _extract_english_description(
    sections: list[Any],
    entity_id: str,
    name_en: str,
) -> str:
    candidates: list[tuple[int, str]] = []
    for sec in sections:
        if not isinstance(sec, dict) or sec.get("kind") != "evidence":
            continue
        items = (sec.get("data") or {}).get("items")
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or item.get("language") != "en":
                continue
            text_val = str(item.get("text") or "").strip()
            if not text_val:
                continue
            owner = item.get("owner_entity_id")
            if owner and str(owner) != entity_id:
                continue
            source_summary = str(item.get("source_summary") or "")
            evidence_kind = str(item.get("evidence_kind") or "")
            rank = (0 if source_summary.startswith("游戏内英文文本") else 10) + (
                0 if evidence_kind in ("物品说明", "人物说明") else 1
            )
            candidates.append((rank, text_val))
    if not candidates:
        return ""
    candidates.sort(key=lambda pair: pair[0])
    chosen = candidates[0][1]
    if "\n\n" in chosen and name_en:
        head, rest = chosen.split("\n\n", 1)
        head_norm = head.strip().lower()
        name_norm = name_en.strip().lower()
        if rest.strip() and head_norm in (name_norm, f"{name_norm} ashes"):
            return rest.strip()
    return chosen


def _render_stats_section(kind: str, data: dict[str, Any], lang: str = "zh") -> str:
    is_en = lang == "en"
    stats = data.get("stats")
    if not isinstance(stats, list) or not stats:
        return ""
    first = stats[0]
    if not isinstance(first, dict):
        return ""
    stat_labels = _STAT_LABELS_EN if is_en else _STAT_LABELS
    group_specs = (
        (
            ("damage_types", "Attack - "),
            ("attack_power", "Attack - "),
            ("attack", "Attack - "),
            ("defense", "Defense - "),
            ("damage_negation", "Negation - "),
            ("negation", "Negation - "),
            ("resistances", "Resistance - "),
            ("resistance", "Resistance - "),
            ("requirements", "Requirement - "),
            ("scaling", "Scaling - "),
            ("scaling_coefficients", "Scaling - "),
        )
        if is_en
        else (
            ("damage_types", "攻击 - "),
            ("attack_power", "攻击 - "),
            ("attack", "攻击 - "),
            ("defense", "防御 - "),
            ("damage_negation", "减伤率 - "),
            ("negation", "减伤率 - "),
            ("resistances", "抗性 - "),
            ("resistance", "抗性 - "),
            ("requirements", "能力需求 - "),
            ("scaling", "能力补正 - "),
            ("scaling_coefficients", "能力补正 - "),
        )
    )
    pairs: list[tuple[str, Any]] = []
    seen_labels: set[str] = set()
    for group_key, prefix in group_specs:
        group = first.get(group_key)
        if isinstance(group, dict):
            for k, v in group.items():
                if v is not None and v != 0 and v != 0.0 and v != "":
                    label = f"{prefix}{stat_labels.get(k, k)}"
                    if label in seen_labels:
                        continue
                    seen_labels.add(label)
                    val_str = f"{v:.1f}" if isinstance(v, float) else str(v)
                    pairs.append((label, val_str))
    for scalar_key in ("weight", "fp_cost", "stamina_cost", "slots", "poise", "critical"):
        v = first.get(scalar_key)
        if v is not None and v != "":
            pairs.append((stat_labels.get(scalar_key, scalar_key), v))
    table = _format_kv_table(pairs)
    if not table:
        return ""
    titles = (
        {
            "weapon": "Base Weapon Stats",
            "armor": "Base Armor Stats",
            "spell": "Base Spell Stats",
            "equipment": "Base Equipment Stats",
        }
        if is_en
        else {
            "weapon": "武器基础数值",
            "armor": "防具基础数值",
            "spell": "法术基础数值",
            "equipment": "装备基础数值",
        }
    )
    fallback_title = "Base Stats" if is_en else "基础数值"
    return f'<section class="card"><h2>{titles.get(kind, fallback_title)}</h2>{table}</section>'


_ACQ_TYPE_LABELS = {
    "pickup": "拾取",
    "map_lot": "地图拾取",
    "chest": "宝箱",
    "merchant": "商人购买",
    "enemy_drop": "敌人掉落",
    "boss_reward": "首领奖励",
    "remembrance_exchange": "追忆兑换",
    "dragon_communion_exchange": "龙飨兑换",
    "ash_duplication": "战灰复制",
    "quest_reward": "任务奖励",
    "crafting": "制作",
    "starting_equipment": "初始装备",
    "unknown": "获取方式",
}
_ACQ_TYPE_LABELS_EN = {
    "pickup": "Pickup",
    "map_lot": "Map Pickup",
    "chest": "Chest",
    "merchant": "Merchant",
    "enemy_drop": "Enemy Drop",
    "boss_reward": "Boss Reward",
    "remembrance_exchange": "Remembrance Exchange",
    "dragon_communion_exchange": "Dragon Communion",
    "ash_duplication": "Ash Duplication",
    "quest_reward": "Quest Reward",
    "crafting": "Crafting",
    "starting_equipment": "Starting Equipment",
    "unknown": "Acquisition",
}


def _render_acquisition_section(data: dict[str, Any] | None, lang: str = "zh") -> str:
    is_en = lang == "en"
    heading = "Acquisition" if is_en else "如何获得"
    fallback = UNCONFIRMED_ACQUISITION_EN if is_en else UNCONFIRMED_ACQUISITION_ZH
    records = data.get("records") if isinstance(data, dict) else None
    if not isinstance(records, list) or not records:
        return f'<section class="card"><h2>{heading}</h2><p class="muted">{_escape(fallback)}</p></section>'
    items: list[str] = []
    for raw_rec in records[:25]:
        if not isinstance(raw_rec, dict):
            continue
        rec = sanitize_acquisition_dict(raw_rec)
        if rec is None:
            continue
        acq_type = str(rec.get("acquisition_type") or "unknown")
        type_label = (_ACQ_TYPE_LABELS_EN if is_en else _ACQ_TYPE_LABELS).get(acq_type, acq_type)
        if is_en:
            loc = rec.get("location") or rec.get("location_zh") or ""
            reg = rec.get("region") or rec.get("region_zh") or ""
        else:
            loc = rec.get("location_zh") or rec.get("location") or ""
            reg = rec.get("region_zh") or rec.get("region") or ""
        if isinstance(loc, str) and "距赐福" in loc:
            loc = collapse_grace_distances(loc)
        place_text = format_region_and_location(
            str(reg) if reg else None,
            str(loc) if loc else None,
        )
        place_parts = [place_text] if place_text else []
        if not place_parts and needs_location_placeholder(rec):
            place_parts.append("Location pending verification" if is_en else "地点待核实")
        req_texts = format_condition_texts(rec.get("requirements"), is_en=is_en)
        pre_texts = format_condition_texts(rec.get("prerequisites"), is_en=is_en)
        notes = str(rec.get("notes")).strip() if isinstance(rec.get("notes"), str) and rec.get("notes").strip() else ""
        summary_parts = [type_label, *place_parts, *req_texts, *pre_texts]
        if notes:
            summary_parts.append(notes)
        if summary_parts:
            items.append(f"<li>{_escape(' · '.join(summary_parts))}</li>")
    if not items:
        return f'<section class="card"><h2>{heading}</h2><p class="muted">{_escape(fallback)}</p></section>'
    return f'<section class="card"><h2>{heading}</h2><ul>{"".join(items)}</ul></section>'


def _render_skill_section(data: dict[str, Any], dataset_id: str, lang: str = "zh") -> str:
    is_en = lang == "en"
    records = data.get("records")
    if not isinstance(records, list) or not records:
        return ""
    blocks: list[str] = []
    for rec in records[:10]:
        if not isinstance(rec, dict):
            continue
        name_zh = rec.get("name_zh") or ""
        name_en = rec.get("name_en") or ""
        name = (name_en or name_zh) if is_en else (name_zh or name_en)
        desc = (rec.get("description_en") or rec.get("description") or "") if is_en else (rec.get("description") or "")
        eid = rec.get("entity_id")
        title_html = (
            f'<a href="{_escape(_entry_path(dataset_id, str(eid), lang))}">{_escape(name)}</a>'
            if eid and name
            else _escape(name)
        )
        en_html = f' <span class="muted">({_escape(name_en)})</span>' if (not is_en and name_en and name_en != name) else ""
        desc_html = f"<p>{_escape(desc).replace(chr(10), '<br />')}</p>" if desc else ""
        if title_html or desc_html:
            blocks.append(f"<div><strong>{title_html}</strong>{en_html}{desc_html}</div>")
    if not blocks:
        return ""
    heading = "Associated Skills" if is_en else "关联战技"
    return f'<section class="card"><h2>{heading}</h2>{"".join(blocks)}</section>'


def _render_relationships_section(data: dict[str, Any], dataset_id: str, lang: str = "zh") -> str:
    is_en = lang == "en"
    rels = data.get("relations") or data.get("items") or []
    if not isinstance(rels, list) or not rels:
        return ""
    items: list[str] = []
    for rel in rels[:20]:
        if not isinstance(rel, dict):
            continue
        target_id = rel.get("target_entity_id") or rel.get("entity_id")
        target_name = (
            (rel.get("target_name_en") or rel.get("name_en") or rel.get("target_name_zh") or rel.get("name_zh") or target_id or "")
            if is_en
            else (rel.get("target_name_zh") or rel.get("name_zh") or rel.get("target_name_en") or rel.get("name_en") or target_id or "")
        )
        rel_type = rel.get("relation_type") or rel.get("kind") or ""
        summary = rel.get("summary") or ""
        if not target_name:
            continue
        link = (
            f'<a href="{_escape(_entry_path(dataset_id, str(target_id), lang))}">{_escape(target_name)}</a>'
            if target_id
            else _escape(target_name)
        )
        extra = (f" ({_escape(rel_type)})" if is_en else f"（{_escape(rel_type)}）") if rel_type else ""
        desc = (f": {_escape(summary)}" if is_en else f"：{_escape(summary)}") if summary else ""
        items.append(f"<li>{link}{extra}{desc}</li>")
    if not items:
        return ""
    heading = "Related Entries" if is_en else "关联词条"
    return f'<section class="card"><h2>{heading}</h2><ul>{"".join(items)}</ul></section>'


def _render_starting_class_section(data: dict[str, Any], dataset_id: str, lang: str = "zh") -> str:
    is_en = lang == "en"
    parts: list[str] = []
    summary = (data.get("summary_en") or data.get("summary") or data.get("description")) if is_en else (data.get("summary") or data.get("description"))
    if summary:
        parts.append(f"<p>{_escape(summary).replace(chr(10), '<br />')}</p>")
    groups = (
        (("equipment", "Starting Gear"), ("guide_items", "Class Guide Recommendations"))
        if is_en
        else (("equipment", "初始装备"), ("guide_items", "职业导引推荐"))
    )
    for list_key, label in groups:
        entries = data.get(list_key)
        if isinstance(entries, list) and entries:
            li = []
            for item in entries[:30]:
                if isinstance(item, dict):
                    name = (
                        (item.get("name_en") or item.get("name") or item.get("name_zh") or item.get("label") or "")
                        if is_en
                        else (item.get("name_zh") or item.get("name") or item.get("label") or "")
                    )
                    eid = item.get("entity_id")
                    if eid and name:
                        li.append(f'<li><a href="{_escape(_entry_path(dataset_id, str(eid), lang))}">{_escape(name)}</a></li>')
                    elif name:
                        li.append(f"<li>{_escape(name)}</li>")
            if li:
                parts.append(f"<h3>{label}</h3><ul>{''.join(li)}</ul>")
    if not parts:
        return ""
    heading = "Starting Class Guide" if is_en else "初始职业导引"
    return f'<section class="card"><h2>{heading}</h2>{"".join(parts)}</section>'


def _render_mechanic_section(data: dict[str, Any], dataset_id: str, lang: str = "zh") -> str:
    is_en = lang == "en"
    parts: list[str] = []
    summary = data.get("summary")
    if isinstance(summary, str) and summary.strip():
        parts.append(f"<p>{_escape(summary).replace(chr(10), '<br />')}</p>")
    applies_to = data.get("applies_to")
    if isinstance(applies_to, list) and applies_to:
        joined = (", " if is_en else "、").join(str(x) for x in applies_to if x)
        if joined:
            label = "Applies to" if is_en else "适用范围"
            parts.append(f"<p><strong>{label}：</strong>{_escape(joined)}</p>")
    rules = data.get("rules")
    if isinstance(rules, list) and rules:
        li: list[str] = []
        for rule in rules[:30]:
            if not isinstance(rule, dict):
                continue
            title = str(rule.get("title") or "").strip()
            desc = str(rule.get("description") or "").strip()
            trig = str(rule.get("trigger") or "").strip()
            eff = str(rule.get("effect") or "").strip()
            detail_bits = [bit for bit in (trig, desc, eff) if bit]
            exceptions = rule.get("exceptions")
            if isinstance(exceptions, list):
                label = "Exceptions" if is_en else "例外"
                detail_bits.extend(f"{label} · {value.strip()}" for value in exceptions
                                   if isinstance(value, str) and value.strip())
            if title or detail_bits:
                head = f"<strong>{_escape(title)}</strong>" if title else ""
                body = _escape(" · ".join(detail_bits)) if detail_bits else ""
                sep = (": " if is_en else "：") if (head and body) else ""
                li.append(f"<li>{head}{sep}{body}</li>")
        if li:
            parts.append(f"<h3>{'Rules & Triggers' if is_en else '规则与触发条件'}</h3><ul>{''.join(li)}</ul>")
    thresholds = data.get("thresholds")
    if isinstance(thresholds, list) and thresholds:
        rows = [row for row in thresholds[:40] if isinstance(row, dict)]
        titles = ("Tier", "Range", "Effect", "Note") if is_en else ("档位", "区间/阈值", "效果/值", "说明")
        fields = ("label", "range_display", "value_display", "note")
        columns = [(key, title) for key, title in zip(fields, titles) if any(row.get(key) for row in rows)]
        if columns:
            headers = "".join(f"<th>{title}</th>" for _, title in columns)
            body = []
            for row in rows:
                cells = "".join(f"<td>{_escape(row.get(key) or '')}</td>" for key, _ in columns)
                body.append(f"<tr>{cells}</tr>")
            parts.append(
                f"<h3>{'Thresholds' if is_en else '数值与分界表'}</h3>"
                f"<table><thead><tr>{headers}</tr></thead><tbody>{''.join(body)}</tbody></table>"
            )
    limitations = data.get("limitations")
    if isinstance(limitations, list) and limitations:
        li = [f"<li>{_escape(x)}</li>" for x in limitations[:20] if x]
        if li:
            parts.append(f"<h3>{'Limitations & Exceptions' if is_en else '限制与例外'}</h3><ul>{''.join(li)}</ul>")
    vanilla_cmp = data.get("vanilla_comparison")
    if isinstance(vanilla_cmp, str) and vanilla_cmp.strip():
        parts.append(f"<h3>{'Comparison vs. Base Game' if is_en else '原版对比'}</h3><p>{_escape(vanilla_cmp)}</p>")
    global_impacts = data.get("global_impacts")
    if isinstance(global_impacts, list) and global_impacts:
        li = [f"<li>{_escape(x)}</li>" for x in global_impacts[:20] if x]
        if li:
            parts.append(f"<h3>{'Global Impacts' if is_en else '全局影响'}</h3><ul>{''.join(li)}</ul>")
    related = data.get("related_entities")
    if isinstance(related, list) and related:
        li = []
        for item in related[:30]:
            if not isinstance(item, dict):
                continue
            eid = item.get("entity_id")
            name = (
                (item.get("name_en") or item.get("name_zh") or eid or "")
                if is_en
                else (item.get("name_zh") or item.get("name_en") or eid or "")
            )
            role = str(item.get("role") or "").strip()
            suffix = (f" ({_escape(role)})" if is_en else f"（{_escape(role)}）") if role else ""
            if eid and name:
                li.append(f'<li><a href="{_escape(_entry_path(dataset_id, str(eid), lang))}">{_escape(name)}</a>{suffix}</li>')
        if li:
            parts.append(f"<h3>{'Related Entries' if is_en else '相关词条'}</h3><ul>{''.join(li)}</ul>")
    if not parts:
        return ""
    heading = "Game Mechanic" if is_en else "机制规则"
    return f'<section class="card"><h2>{heading}</h2>{"".join(parts)}</section>'


def _render_entry_html(
    *,
    detail_dict: dict[str, Any],
    dataset_id: str,
    base_url: str,
    lang: str = "zh",
) -> str:
    is_en = lang == "en"
    site_name = _SITE_NAME_EN if is_en else _SITE_NAME
    entry = detail_dict.get("entry") or {}
    entity_id = str(entry.get("entity_id") or "")
    name_zh = str(entry.get("name_zh") or entry.get("name_en") or entity_id)
    name_en = str(entry.get("name_en") or "")
    primary_name = name_en if (is_en and name_en) else name_zh
    secondary_name = "" if (is_en and name_en) else (name_en if (not is_en and name_en and name_en != name_zh) else "")
    entity_type = entry.get("entity_type")
    type_label = _type_label(entity_type, lang)
    ds_label = _dataset_label(dataset_id, lang)
    is_dlc = entry.get("is_dlc")

    zh_url = f"{base_url}{_entry_path(dataset_id, entity_id, 'zh')}"
    en_url = f"{base_url}{_entry_path(dataset_id, entity_id, 'en')}"
    canonical_url = en_url if is_en else zh_url
    title_name = f"{primary_name} ({secondary_name})" if secondary_name else primary_name
    title = f"{title_name} - {ds_label} {type_label} | {site_name}"

    raw_desc = str(entry.get("description") or "").strip()
    sections = detail_dict.get("sections") or []
    if is_en:
        en_desc = _extract_english_description(sections, entity_id, name_en)
        if en_desc:
            raw_desc = en_desc
    paired_link_html = ""
    diff_summary_html = ""
    diff_count = 0
    mod_diff_status: str | None = None
    for sec in sections:
        if (
            dataset_id != "eldenring"
            and sec.get("kind") == "dataset_diff"
            and isinstance(sec.get("data"), dict)
            and str(sec["data"].get("dataset_id") or "") != "eldenring"
        ):
            projected_diff = project_public_dataset_diff_dict(sec["data"])
            diff_items = projected_diff.get("diff_items") or []
            diff_count = len(diff_items)
            diff_summary = coverage_text(projected_diff.get("coverage_kind"), is_en=is_en)
            if diff_summary:
                diff_summary_html = f'<p class="coverage">{_escape(diff_summary)}</p>'
            status_val = projected_diff.get("status")
            mod_diff_status = str(status_val) if isinstance(status_val, str) else None
            p_ds = projected_diff.get("paired_dataset_id")
            p_id = projected_diff.get("paired_entity_id")
            if p_ds and p_id:
                p_ds_str = str(p_ds)
                if is_en:
                    label = "View Base Game Entry" if p_ds_str == "eldenring" else f"View {_dataset_label(p_ds_str, lang)} Version"
                else:
                    label = "查看游戏原版对应词条" if p_ds_str == "eldenring" else f"查看{_dataset_label(p_ds_str, lang)}版本"
                paired_link_html = (
                    f'<a class="btn btn-secondary" href="{_escape(_entry_path(p_ds_str, str(p_id), lang))}">'
                    f"{_escape(label)}</a>"
                )
        if not raw_desc and sec.get("kind") in ("overview", "biography") and isinstance(sec.get("data"), dict):
            raw_desc = str(sec["data"].get("description") or sec["data"].get("summary") or "").strip()

    flat_desc = " ".join(raw_desc.split())
    if is_en:
        if diff_count > 0:
            meta_desc = f"Elden Ring {ds_label} {type_label}: {title_name}, with {diff_count} parameter changes compared across datasets. {flat_desc}"
        else:
            meta_desc = f"Elden Ring {ds_label} {type_label}: {title_name} — structured stats, acquisition, and references. {flat_desc}"
    else:
        if diff_count > 0:
            meta_desc = f"艾尔登法环{ds_label}「{title_name}」（{type_label}），含 {diff_count} 项跨版本参数差异对照。{flat_desc}"
        else:
            meta_desc = f"艾尔登法环{ds_label}「{title_name}」（{type_label}）结构化资料、数值与获取方式。{flat_desc}"
    meta_desc = meta_desc[:220]

    image_obj = detail_dict.get("image")
    og_image: str | None = None
    hero_img_html = ""
    if isinstance(image_obj, dict):
        img_url = (image_obj.get("detail") or {}).get("url") or (image_obj.get("thumbnail") or {}).get("url")
        if img_url:
            og_image = img_url if str(img_url).startswith("http") else f"{base_url}{img_url}"
            hero_img_html = f'<img src="{_escape(img_url)}" alt="{_escape(primary_name)}" loading="eager" />'

    badges = [f'<span class="badge">{_escape(ds_label)}</span>', f'<span class="badge">{_escape(type_label)}</span>']
    disambig = (
        str(entry.get("disambiguation_hint_en") or entry.get("disambiguation_hint") or "").strip()
        if is_en
        else str(entry.get("disambiguation_hint") or "").strip()
    )
    if disambig:
        badges.append(f'<span class="badge">{_escape(disambig)}</span>')
    if is_dlc is True:
        badges.append(f'<span class="badge">{"Shadow of the Erdtree DLC" if is_en else "黄金树幽影 DLC"}</span>')
    elif is_dlc is False:
        badges.append(f'<span class="badge">{"Base Game" if is_en else "游戏本体"}</span>')
    if dataset_id != "eldenring" and mod_diff_status in ("added", "modified", "unchanged", "partial"):
        status_text = (
            _DIFF_STATUS_LABELS_EN.get(mod_diff_status, mod_diff_status)
            if is_en
            else _DIFF_STATUS_LABELS.get(mod_diff_status, mod_diff_status)
        )
        badge_text = (
            f"{status_text} · {diff_count}"
            if (is_en and diff_count > 0)
            else (f"{status_text} · {diff_count} 项" if (not is_en and diff_count > 0) else status_text)
        )
        badges.append(f'<span class="badge">{_escape(badge_text)}</span>')

    hero_html = (
        '<nav class="crumb">'
        f'<a href="{_escape(_spa_home_url(dataset_id, lang))}">{"Home" if is_en else "首页"}</a> / '
        f'<a href="{_escape(_catalog_path(dataset_id, lang))}">{f"{_escape(ds_label)} Directory" if is_en else f"{_escape(ds_label)}目录"}</a> / '
        f"<span>{_escape(primary_name)}</span>"
        "</nav>"
        '<section class="card hero">'
        "<div>"
        f'<div class="badges">{"".join(badges)}</div>'
        f"<h1>{_escape(primary_name)}</h1>"
        f'{f"<p class=en>{_escape(secondary_name)}</p>" if secondary_name else ""}'
        f"{diff_summary_html}"
        '<div class="actions">'
        f'<a class="btn" href="{_escape(_spa_entry_url(dataset_id, entity_id, lang))}">{"Open in Interactive App" if is_en else "在交互检索界面中打开"}</a>'
        f"{paired_link_html}"
        "</div>"
        "</div>"
        f"{hero_img_html}"
        "</section>"
    )

    section_html_parts: list[str] = []
    if raw_desc:
        section_html_parts.append(
            f'<section class="card"><h2>{"Description" if is_en else "物品说明"}</h2><p>{_escape(raw_desc).replace(chr(10), "<br />")}</p></section>'
        )

    for sec in sections:
        if not isinstance(sec, dict):
            continue
        kind = str(sec.get("kind") or "")
        avail = str(sec.get("availability") or "")
        if kind == "acquisition" and avail == "no_data":
            section_html_parts.append(_render_acquisition_section(None, lang))
            continue
        if avail not in ("available", "partial"):
            continue
        data = sec.get("data")
        if not isinstance(data, dict):
            continue
        if kind == "dataset_diff":
            section_html_parts.append(_render_dataset_diff_section(data, dataset_id, lang))
        elif kind in ("weapon", "armor", "spell", "equipment"):
            section_html_parts.append(_render_stats_section(kind, data, lang))
        elif kind == "acquisition":
            section_html_parts.append(_render_acquisition_section(data, lang))
        elif kind == "skill":
            section_html_parts.append(_render_skill_section(data, dataset_id, lang))
        elif kind == "relationship_summary":
            section_html_parts.append(_render_relationships_section(data, dataset_id, lang))
        elif kind == "starting_class":
            section_html_parts.append(_render_starting_class_section(data, dataset_id, lang))
        elif kind == "mechanic":
            section_html_parts.append(_render_mechanic_section(data, dataset_id, lang))

    json_ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Article",
                "headline": title_name,
                "name": title_name,
                "inLanguage": "en" if is_en else "zh-CN",
                "description": meta_desc,
                "url": canonical_url,
                "isPartOf": {"@type": "WebSite", "name": site_name, "url": f"{base_url}{_spa_home_url(dataset_id, lang)}"},
                **({"image": og_image} if og_image else {}),
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Home" if is_en else "首页", "item": f"{base_url}{_spa_home_url(dataset_id, lang)}"},
                    {"@type": "ListItem", "position": 2, "name": f"{ds_label} Directory" if is_en else f"{ds_label}目录", "item": f"{base_url}{_catalog_path(dataset_id, lang)}"},
                    {"@type": "ListItem", "position": 3, "name": primary_name, "item": canonical_url},
                ],
            },
        ],
    }

    return _render_shell(
        dataset_id=dataset_id,
        title=title,
        description=meta_desc,
        canonical_url=canonical_url,
        alternate_zh_url=zh_url,
        alternate_en_url=en_url,
        lang=lang,
        body_html=hero_html + "".join(part for part in section_html_parts if part),
        og_image=og_image,
        json_ld=json_ld,
    )


def _iter_catalog_entity_ids(catalog: CatalogService) -> list[str]:
    with catalog.lock:
        rows = catalog.db.execute("SELECT id FROM entity ORDER BY name, id").fetchall()
    return [str(row[0]) for row in rows]


def _build_urlset_xml(urls: list[tuple[str, str, str]]) -> str:
    today = date.today().isoformat()
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, changefreq, priority in urls:
        lines.append(
            f"  <url><loc>{_escape(loc)}</loc><lastmod>{today}</lastmod>"
            f"<changefreq>{changefreq}</changefreq><priority>{priority}</priority></url>"
        )
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def _build_sitemapindex_xml(sitemap_urls: list[str]) -> str:
    today = date.today().isoformat()
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc in sitemap_urls:
        lines.append(f"  <sitemap><loc>{_escape(loc)}</loc><lastmod>{today}</lastmod></sitemap>")
    lines.append("</sitemapindex>")
    return "\n".join(lines) + "\n"


def install_seo_routes(app: FastAPI, *, dataset_id: str) -> None:
    """Register clean-URL SSR entry/catalog pages and dynamic XML sitemaps."""

    @app.get("/entries", include_in_schema=False)
    @app.get("/entries/", include_in_schema=False)
    def seo_catalog_page(
        request: Request,
        page: int = Query(default=1, ge=1, le=1000),
        entity_type: str | None = Query(default=None, alias="type"),
        mod_diff: str = Query(default="all"),
        lang: str = Query(default="zh"),
    ) -> HTMLResponse:
        active_lang = "en" if lang == "en" else "zh"
        is_en = active_lang == "en"
        catalog: CatalogService | None = getattr(request.app.state, "catalog_service", None)
        if catalog is None:
            raise HTTPException(status_code=503, detail="catalog is not ready")
        limit = 100
        offset = (page - 1) * limit
        allowed_diff = (
            "all"
            if dataset_id == "eldenring"
            else (mod_diff if mod_diff in ("all", "changed", "added", "modified", "unchanged", "partial") else "all")
        )
        query_obj = CatalogQuery(
            types=[entity_type] if entity_type else [],
            mod_diff=allowed_diff,  # type: ignore[arg-type]
            offset=offset,
            limit=limit,
        )
        result = catalog.browse(query_obj)
        items = result.get("items") or []
        total = int(result.get("total") or 0)
        total_pages = max(1, (total + limit - 1) // limit)
        base_url = _public_base_url(request)
        ds_label = _dataset_label(dataset_id, active_lang)

        query_suffix_parts = []
        if entity_type:
            query_suffix_parts.append(f"type={quote(entity_type, safe='')}")
        if allowed_diff != "all":
            query_suffix_parts.append(f"mod_diff={quote(allowed_diff, safe='')}")
        raw_catalog_path = "/entries/" if dataset_id == "eldenring" else f"/datasets/{dataset_id}/entries/"

        def _page_href(p: int, target_lang: str = active_lang) -> str:
            parts = list(query_suffix_parts)
            if p > 1:
                parts.append(f"page={p}")
            if target_lang == "en":
                parts.append("lang=en")
            return f"{raw_catalog_path}?{'&'.join(parts)}" if parts else raw_catalog_path

        zh_url = f"{base_url}{_page_href(page, 'zh')}"
        en_url = f"{base_url}{_page_href(page, 'en')}"
        canonical_url = en_url if is_en else zh_url
        extra_head_parts = []
        if page > 1:
            extra_head_parts.append(f'<link rel="prev" href="{_escape(base_url + _page_href(page - 1))}" />')
        if page < total_pages:
            extra_head_parts.append(f'<link rel="next" href="{_escape(base_url + _page_href(page + 1))}" />')

        filter_links = [
            f'<a class="badge" href="{_escape(_with_lang(raw_catalog_path, active_lang))}">{"All" if is_en else "全部"} ({total})</a>',
        ]
        for t_key in ("weapon", "armor", "talisman", "sorcery", "incantation", "ash_of_war", "spirit_ash", "boss", "character", "class"):
            filter_links.append(
                f'<a class="badge" href="{_escape(_with_lang(f"{raw_catalog_path}?type={t_key}", active_lang))}">{_escape(_type_label(t_key, active_lang))}</a>'
            )
        if dataset_id != "eldenring":
            filter_links.append(
                f'<a class="badge" href="{_escape(_with_lang(f"{raw_catalog_path}?mod_diff=changed", active_lang))}">{"Mod Added / Changed Only" if is_en else "只看 Mod 新增／改动"}</a>'
            )

        rows_html = []
        for item in items:
            eid = str(item.get("id") or "")
            name_zh = str(item.get("name") or eid)
            name_en = catalog.article_names_en.get(eid) or ""
            primary = name_en if (is_en and name_en) else name_zh
            secondary = "" if (is_en and name_en) else (name_en if (not is_en and name_en and name_en != name_zh) else "")
            t_label = _type_label(item.get("type") or item.get("entity_type"), active_lang)
            hint_text = (
                str(item.get("disambiguation_hint_en") or item.get("disambiguation_hint") or "").strip()
                if is_en
                else str(item.get("disambiguation_hint") or "").strip()
            )
            sub_span = f' <span class="muted">{_escape(secondary)}</span>' if secondary else ""
            hint_span = f' <span class="muted">· {_escape(hint_text)}</span>' if hint_text else ""
            rows_html.append(
                "<li>"
                f'<span><a href="{_escape(_entry_path(dataset_id, eid, active_lang))}">{_escape(primary)}</a>{sub_span}{hint_span}</span>'
                f'<span class="badge">{_escape(t_label)}</span>'
                "</li>"
            )

        pager_parts = []
        if page > 1:
            pager_parts.append(f'<a class="btn btn-secondary" href="{_escape(_page_href(page - 1))}">{"Previous" if is_en else "上一页"}</a>')
        pager_parts.append(
            f'<span class="muted">{f"Page {page} / {total_pages} ({total} entries)" if is_en else f"第 {page} / {total_pages} 页（共 {total} 条）"}</span>'
        )
        if page < total_pages:
            pager_parts.append(f'<a class="btn btn-secondary" href="{_escape(_page_href(page + 1))}">{"Next" if is_en else "下一页"}</a>')

        body = (
            '<section class="card">'
            f"<h1>{f'Elden Ring · {_escape(ds_label)} Entry Directory' if is_en else f'艾尔登法环 · {_escape(ds_label)}词条目录'}</h1>"
            f'<p class="muted">{f"Browse all {total} structured entries for {_escape(ds_label)} with zero-JS crawler support." if is_en else f"收录 {_escape(ds_label)} 结构化中文词条共 {total} 条，支持搜索引擎与 AI 爬虫直接索引阅读。"}</p>'
            f'<div class="badges">{"".join(filter_links)}</div>'
            "</section>"
            f'<section class="card"><ul class="list">{"".join(rows_html)}</ul>'
            f'<div class="pager">{"".join(pager_parts)}</div></section>'
        )
        site_name = _SITE_NAME_EN if is_en else _SITE_NAME
        title = f"{ds_label} Directory (Page {page}) | {site_name}" if is_en else f"{ds_label}词条目录（第 {page} 页）| {site_name}"
        desc = (
            f"Browse all {total} structured entries in Elden Ring {ds_label}: weapons, armor, talismans, spells, ashes of war, classes, and cross-mod diffs."
            if is_en
            else f"浏览艾尔登法环{ds_label}全部 {total} 条结构化中文词条，涵盖武器、防具、护符、法术、战灰、职业导引与跨版本差异对照。"
        )
        return HTMLResponse(
            _render_shell(
                dataset_id=dataset_id,
                title=title,
                description=desc,
                canonical_url=canonical_url,
                alternate_zh_url=zh_url,
                alternate_en_url=en_url,
                lang=active_lang,
                body_html=body,
                extra_head="".join(extra_head_parts),
            )
        )

    @app.get("/entries/{entity_id:path}", include_in_schema=False)
    def seo_entry_page(
        entity_id: str,
        request: Request,
        lang: str = Query(default="zh"),
    ) -> HTMLResponse:
        active_lang = "en" if lang == "en" else "zh"
        is_en = active_lang == "en"
        facade = getattr(request.app.state, "knowledge_facade", None)
        if facade is None:
            raise HTTPException(status_code=503, detail="knowledge service is not ready")
        base_url = _public_base_url(request)
        try:
            detail = facade.get_entry_detail(EntryDetailRequest(entity_id=entity_id))
        except KnowledgeFacadeError as exc:
            if exc.code == FacadeErrorCode.NOT_FOUND:
                site_name = _SITE_NAME_EN if is_en else _SITE_NAME
                not_found_html = _render_shell(
                    dataset_id=dataset_id,
                    title=f"{'Entry Not Found' if is_en else '词条未找到'} | {site_name}",
                    description="The requested entry could not be found." if is_en else "请求的词条不存在或已下线。",
                    canonical_url=f"{base_url}{_catalog_path(dataset_id, active_lang)}",
                    lang=active_lang,
                    robots="noindex, follow",
                    body_html=(
                        f'<section class="card"><h1>{"Entry Not Found" if is_en else "词条未找到"}</h1>'
                        f'<p>{"Entry not found. Return to " if is_en else "未找到指定词条。你可以返回 "}'
                        f'<a href="{_escape(_catalog_path(dataset_id, active_lang))}">{_escape(_dataset_label(dataset_id, active_lang))}{" Directory" if is_en else "词条目录"}</a>'
                        f'{" or " if is_en else " 或 "}'
                        f'<a href="{_escape(_spa_home_url(dataset_id, active_lang))}">{"Interactive Search" if is_en else "交互检索首页"}</a>.</p></section>'
                    ),
                )
                return HTMLResponse(not_found_html, status_code=404)
            raise HTTPException(status_code=503, detail=exc.message) from exc

        image_store = getattr(request.app.state, "entry_images", None)
        if image_store is not None:
            detail = detail.model_copy(
                update={"image": image_store.get(detail.entry.entity_id, build_id=detail.build_id)}
            )
        html_doc = _render_entry_html(
            detail_dict=detail.model_dump(mode="json"),
            dataset_id=dataset_id,
            base_url=base_url,
            lang=active_lang,
        )
        return HTMLResponse(html_doc, headers={"Cache-Control": "public, max-age=3600"})

    if dataset_id == "eldenring":

        @app.get("/sitemap-{target_dataset}.xml", include_in_schema=False)
        def dynamic_dataset_sitemap(target_dataset: str, request: Request) -> Response:
            base_url = _public_base_url(request)
            if target_dataset == "eldenring":
                target_app = request.app
            else:
                dataset_apps = getattr(request.app.state, "dataset_apps", {})
                target_app = dataset_apps.get(target_dataset)
                if target_app is None:
                    raise HTTPException(status_code=404, detail="dataset sitemap not found")
            catalog: CatalogService | None = getattr(target_app.state, "catalog_service", None)
            if catalog is None:
                raise HTTPException(status_code=503, detail="catalog is not ready")
            urls: list[tuple[str, str, str]] = [
                (f"{base_url}{_spa_home_url(target_dataset)}", "weekly", "1.0" if target_dataset == "eldenring" else "0.9"),
                (f"{base_url}{_catalog_path(target_dataset)}", "weekly", "0.9"),
            ]
            for eid in _iter_catalog_entity_ids(catalog):
                urls.append((f"{base_url}{_entry_path(target_dataset, eid)}", "monthly", "0.8"))
            return Response(
                content=_build_urlset_xml(urls),
                media_type="application/xml; charset=utf-8",
                headers={"Cache-Control": "public, max-age=3600"},
            )

        @app.get("/sitemap.xml", include_in_schema=False)
        def dynamic_root_sitemap(request: Request) -> Response:
            base_url = _public_base_url(request)
            catalog: CatalogService | None = getattr(request.app.state, "catalog_service", None)
            if catalog is None:
                raise HTTPException(status_code=503, detail="catalog is not ready")
            dataset_apps = getattr(request.app.state, "dataset_apps", {})
            if dataset_apps:
                sitemap_urls = [f"{base_url}/sitemap-eldenring.xml"]
                for key in sorted(dataset_apps.keys()):
                    sitemap_urls.append(f"{base_url}/sitemap-{key}.xml")
                return Response(
                    content=_build_sitemapindex_xml(sitemap_urls),
                    media_type="application/xml; charset=utf-8",
                    headers={"Cache-Control": "public, max-age=3600"},
                )
            urls: list[tuple[str, str, str]] = [
                (f"{base_url}/ui/", "weekly", "1.0"),
                (f"{base_url}/entries/", "weekly", "0.9"),
            ]
            for eid in _iter_catalog_entity_ids(catalog):
                urls.append((f"{base_url}{_entry_path('eldenring', eid)}", "monthly", "0.8"))
            return Response(
                content=_build_urlset_xml(urls),
                media_type="application/xml; charset=utf-8",
                headers={"Cache-Control": "public, max-age=3600"},
            )

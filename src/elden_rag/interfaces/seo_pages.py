"""Server-side rendered clean-URL HTML pages and dynamic sitemaps for SEO/GEO.

Crawlers and AI search engines often skip JavaScript execution and ignore URL
fragments (``#/entry/...``).  This module renders zero-JS semantic HTML pages
with JSON-LD structured data, canonical links, and dynamic XML sitemaps directly
from the active read-only ``CatalogService`` and ``KnowledgeFacade``.
"""

from __future__ import annotations

from collections.abc import Callable
import html
import json
import math
import re
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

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
from elden_rag.application.entry_chapters import (
    compose_entry, displayable, displayable_record, entry_displayable, section_id,
)
from elden_rag.application.facade import EntryDetailRequest, FacadeErrorCode, KnowledgeFacadeError
from elden_rag.application.quest_labels import _label
from elden_rag.domain.entry_detail import CatalogFilterLink, CatalogNavigation
from elden_rag.interfaces.catalog_titles import browse_titles
from elden_rag.interfaces.guide_text import GuideTextParts, guide_text_parts, visible_guide_links
from elden_rag.interfaces.public_detail import (
    base_reference_current, entry_target_visibility, guide_references_current, restrict_unbound_detail,
)
from elden_rag.interfaces.public_read import GAME_DATASETS, ReadAccess, current_entry_images
from elden_rag.interfaces.seo_entry_reading import (
    TopicPassage, catalog_attribute_label, chapter_target_titles, entry_reading_links, interactive_chapter_id,
)
from elden_rag.interfaces.seo_guide_links import EXCERPT_ID, GUIDE_LINK_STYLE, render_guide_links
from elden_rag.interfaces.seo_publication import catalog_node, catalog_version, directory_schema, guide_citations
from elden_rag.interfaces.seo_urls import (
    PublicCatalog,
    _SITE_NAME,
    _SITE_NAME_EN,
    _catalog_path,
    _dataset_label,
    _entry_path,
    _public_base_url,
    _spa_entry_url,
    _spa_home_url,
    _with_lang,
    current_catalogs,
    listed_article,
)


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
    "ammo": "弹药",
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
    "guard_boost": "防御强度",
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
    "guard_boost": "Guard Boost",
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


def _escape(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _json_ld_script(payload: dict[str, Any]) -> str:
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script type="application/ld+json">{serialized}</script>'


def _type_label(entity_type: str | None, lang: str = "zh") -> str:
    if not entity_type:
        return "Entry" if lang == "en" else "词条"
    if lang == "en":
        return _TYPE_LABELS_EN.get(entity_type, entity_type)
    return _TYPE_LABELS.get(entity_type, entity_type)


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
        ".chapters{margin:0 0 16px;gap:6px 18px}.chapters a{padding:4px 0}"
        ".card:target{border-color:var(--accent);scroll-margin-top:12px}"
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
        "@media(max-width:48rem){"
        "header{padding:10px 0 6px}.topbar{gap:4px}.brand{font-size:1rem;line-height:1.45;overflow-wrap:anywhere}"
        ".topbar>.nav{flex:0 1 100%;min-width:0;flex-wrap:nowrap;overflow-x:auto;scroll-padding-inline:6px;"
        "scrollbar-width:thin;scrollbar-color:var(--accent) var(--border);"
        "background:linear-gradient(#121417,#121417) right/24px 100% no-repeat local,"
        "linear-gradient(to left,var(--accent-bg),transparent) right/24px 100% no-repeat}"
        ".topbar>.nav a{display:inline-flex;flex:none;align-items:center;min-height:44px;white-space:nowrap}"
        ".topbar>.nav a:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}}"
        "@media(max-width:36rem){"
        ".hero:has(>img){display:grid;grid-template-columns:minmax(0,1fr) auto;gap:0;padding:14px;overflow-wrap:anywhere}"
        ".hero:has(>img)>div{display:contents}.hero :is(.badges,.edition,.coverage,.actions){grid-column:1/-1}"
        ".hero :is(h1,.en){grid-column:1}.hero img{grid-area:2/2/4/3;align-self:center;margin-inline-start:12px;"
        "width:clamp(5rem,24vw,7rem);height:auto;aspect-ratio:1}"
        "#section-dataset-diff{padding-inline:12px}"
        "#section-dataset-diff table{table-layout:fixed;font-variant-numeric:tabular-nums}"
        "#section-dataset-diff :is(th,td){padding-inline:4px;overflow-wrap:anywhere}"
        "#section-dataset-diff th:first-child{width:32%}}"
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
    catalogs: tuple[PublicCatalog, ...] = (),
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
    ds_label = _current_publication(catalogs, dataset_id).label(lang)
    other_catalogs = "".join(
        f'<a href="{_escape(_catalog_path(item.dataset_id, lang))}">{_escape(item.label(lang))}</a>'
        for item in catalogs if item.dataset_id != dataset_id
    )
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
        f'<meta property="og:type" content="{"article" if json_ld and "@graph" in json_ld else "website"}" />'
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
        f"{other_catalogs}"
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


def _chapter_card(kind: str, heading: str, body: str) -> str:
    return f'<section class="card" id="{section_id(kind)}"><h2>{_escape(heading)}</h2>{body}</section>'


_GUIDE_TEXT_STYLE = (
    "<style>.guide-text{overflow-wrap:anywhere;scroll-margin-top:16px}"
    ".guide-text p{margin:0;max-width:76ch;line-height:1.8;white-space:pre-line}"
    ".guide-text p+p{margin-top:12px;padding-inline-start:14px;border-inline-start:2px solid var(--accent)}"
    ".guide-text table{margin-top:16px;table-layout:fixed;border-top:1px solid var(--border)}"
    ".guide-text th,.guide-text td{vertical-align:top;white-space:pre-line;padding:10px}"
    ".guide-text th{width:30%;color:var(--accent)}.guide-text td{font-variant-numeric:tabular-nums}"
    "@media(max-width:540px){.guide-text :is(table,tbody,tr,th,td){display:block;width:100%}"
    ".guide-text th{padding:10px 0 2px;border-bottom:0}.guide-text td{padding:0 0 10px}}</style>"
)


def _guide_state(app: FastAPI | None, dataset: str) -> Any:
    if app is None:
        return None
    state = app.state
    if getattr(state, "dataset_id", None) != dataset:
        child = (getattr(state, "dataset_apps", None) or {}).get(dataset)
        state = getattr(child, "state", None)
    return state if getattr(state, "dataset_id", None) == dataset else None


def _guide_layout(
    state: Any, dataset: str, build_id: str | None,
    entity_id: str, lang: str, raw_desc: str, links: list[dict[str, Any]],
) -> GuideTextParts | None:
    if state is None or not build_id:
        return None
    quotes = tuple(link["evidence_" + lang] for link in links if link["evidence_id"] == entity_id)
    parts = guide_text_parts(state, dataset, build_id, entity_id, lang, raw_desc, quotes=quotes)
    return parts if parts is not None and parts.source_text == raw_desc else None


def _structured_guide_text(parts: GuideTextParts, anchor: str) -> str:
    prose = " ".join(f"<p>{_escape(text)}</p>" for text in (parts.intro, *parts.notes))
    rows = " ".join(
        f'<tr><th scope="row">{_escape(label)}</th> <td>{_escape(value)}</td></tr>'
        for label, value in parts.rows
    )
    table = f" <table><tbody>{rows}</tbody></table>" if rows else ""
    return f'<div class="guide-text"{anchor}>{prose}{table}</div>'


def _render_dataset_diff_section(data: dict[str, Any], dataset_id: str, lang: str = "zh") -> str:
    if dataset_id == "eldenring" or str(data.get("dataset_id") or "") == "eldenring":
        return ""
    return _render_projected_diff(project_public_dataset_diff_dict(data), dataset_id, lang)


def _render_projected_diff(
    projected: dict[str, Any], dataset_id: str, lang: str, *, reference_path: str = "",
) -> str:
    is_en = lang == "en"
    diff_items = projected.get("diff_items") or []
    if not diff_items:
        return ""
    status = projected.get("status")
    status_label = (
        _DIFF_STATUS_LABELS_EN.get(str(status), str(status or ""))
        if is_en
        else _DIFF_STATUS_LABELS.get(str(status), str(status or ""))
    )
    mod_dataset_id = str(projected.get("dataset_id") or dataset_id)
    mod_label = _dataset_label(mod_dataset_id, lang)
    parts: list[str] = []
    if status_label:
        parts.append(f"<p>{'Status: ' if is_en else '对比状态：'}<strong>{_escape(status_label)}</strong>")
        if reference_path:
            name = projected.get(f"paired_name_{lang}") or projected.get("paired_name_zh" if is_en else "paired_name_en")
            parts.append(
                f' · {"Referenced base game entry: " if is_en else "本篇引用的原版词条："}'
                f'<a href="{_escape(reference_path)}">{_escape(name or _dataset_label("eldenring", lang))}</a>'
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
    return _chapter_card("dataset_diff", heading, "".join(parts))


def _render_stats_section(kind: str, data: dict[str, Any], lang: str = "zh") -> str:
    is_en = lang == "en"
    stats = data.get("stats")
    if not isinstance(stats, list) or not stats:
        return ""
    first = stats[0]
    if not displayable_record(first):
        return ""
    stat_labels = _STAT_LABELS_EN if is_en else _STAT_LABELS
    modern = first.get("projection_version") == "p10-equipment-v1"
    groups = (
        ("attack_power" if modern else "damage_types", "攻击", "Attack"),
        ("defense", "防御", "Defense"),
        ("damage_negation", "减伤率", "Negation"),
        ("resistances", "抗性", "Resistance"),
        ("requirements", "能力需求", "Requirement"),
        ("scaling_coefficients" if modern else "scaling", "能力补正", "Scaling"),
    )
    if kind != "armor":
        groups += (("status_buildup", "异常累积（基础值）", "Base status buildup"),)
    if modern and kind == "weapon":
        groups += (("guard_absorption", "防御减伤率", "Guarded damage negation"),)
    excluded = first.get("not_applicable_fields") or ()
    pairs: list[tuple[str, Any]] = []
    for key, zh, en in groups:
        group = first.get(key)
        if key in excluded or not displayable_record(group):
            continue
        for field, value in group.items():
            if (field not in stat_labels or type(value) not in (int, float)
                    or not math.isfinite(value) or f"{key}.{field}" in excluded):
                continue
            if key == "status_buildup" and field not in {
                "poison", "scarlet_rot", "bleed", "frost", "sleep", "madness", "death_blight",
            }:
                continue
            if key == "guard_absorption" and field not in {"physical", "magic", "fire", "lightning", "holy"}:
                continue
            suffix = "%" if key in ("damage_negation", "guard_absorption") else ""
            pairs.append((f"{en if is_en else zh} - {stat_labels[field]}", f"{value}{suffix}"))
    fields = ("weight", "fp_cost", "stamina_cost", "slots", "poise", "critical")
    if modern and kind == "weapon":
        fields += ("guard_boost",)
    for key in fields:
        value = first.get(key)
        if key not in excluded and type(value) in (int, float) and math.isfinite(value):
            if key == "fp_cost" and data.get("equipment_type") == "spirit_ash" and value < 0:
                continue
            pairs.append((stat_labels[key], value))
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
    return _chapter_card(kind, titles.get(kind, fallback_title), table)


_ACQ_TYPE_LABELS = {
    "pickup": "拾取",
    "author_guide": "作者说明",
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
    "author_guide": "Author’s Guide",
    "map_lot": "World Pickup",
    "chest": "Chest",
    "merchant": "Merchant",
    "enemy_drop": "Enemy Drop",
    "boss_reward": "Boss Reward",
    "remembrance_exchange": "Remembrance Exchange",
    "dragon_communion_exchange": "Dragon Communion Exchange",
    "ash_duplication": "Ash of War Duplication",
    "quest_reward": "Quest Reward",
    "crafting": "Crafting",
    "starting_equipment": "Starting Equipment",
    "unknown": "Acquisition",
}
_ACQUISITION_SOURCES = {
    "er_quest_tracker": "er-quest-tracker · mhogeveen",
    "questpath_lang_zh_cn": "QuestPath-Lang · QuestPath contributors",
    "questpath_lang_en": "QuestPath-Lang · QuestPath contributors",
}


def _render_acquisition_section(
    data: dict[str, Any] | None, lang: str = "zh", *, has_tags: bool = False, dataset_id: str = "",
    target_titles: dict[str, str] | None = None,
) -> str:
    is_en = lang == "en"
    heading = "Acquisition" if is_en else "如何获得"
    fallback = UNCONFIRMED_ACQUISITION_EN if is_en else UNCONFIRMED_ACQUISITION_ZH
    empty = "" if has_tags else _chapter_card("acquisition", heading, f'<p class="muted">{_escape(fallback)}</p>')
    records = data.get("records") if isinstance(data, dict) else None
    if not isinstance(records, list) or not records:
        return empty
    items: list[str] = []
    for raw_rec in records[:25]:
        if not isinstance(raw_rec, dict):
            continue
        rec = sanitize_acquisition_dict(raw_rec)
        if rec is None:
            continue
        acq_type = str(rec.get("acquisition_type") or "unknown")
        labels = _ACQ_TYPE_LABELS_EN if is_en else _ACQ_TYPE_LABELS
        type_label = labels.get(acq_type, labels["unknown"])
        if acq_type == "quest_reward" and rec.get("via_dialogue") is True:
            type_label = "Dialogue reward" if is_en else "对话奖励"
        elif acq_type == "enemy_drop" and rec.get("via_npc") is True:
            type_label = "NPC drop" if is_en else "NPC 掉落"
        elif acq_type == "merchant" and rec.get("unconfirmed_merchant") is True:
            type_label = "Merchant unconfirmed" if is_en else "商人待确认"
        guide_step = (
            dataset_id == "eldenring" and acq_type == "quest_reward"
            and str(rec.get("acquisition_id")).startswith("er:quest-acquisition:")
            and not (rec.get("location") or rec.get("location_zh"))
            and {"er_quest_tracker", "p9_full_mapping"} <= {
                ref.get("source_id") for ref in rec.get("source_refs") or ()
                if isinstance(ref, dict) and ref.get("kind") == "fact"
            }
        )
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
        if guide_step:
            type_label = "Quest clue" if is_en else "支线获取线索"
            if reg:
                place_parts = [f"Guide region: {reg}" if is_en else f"攻略关联地区为{reg}"]
            place_parts.append("Check the quest step for the exact location." if is_en else "具体地点请核对步骤说明。")
        elif not place_parts and needs_location_placeholder(rec):
            place_parts.append("Location pending verification" if is_en else "地点待核实")
        req_texts = format_condition_texts(rec.get("requirements"), is_en=is_en)
        pre_texts = format_condition_texts(rec.get("prerequisites"), is_en=is_en)
        summary_parts = [type_label, *place_parts, *req_texts, *pre_texts]
        if rec.get("is_repeatable") is True:
            summary_parts.append("Repeatable" if is_en else "可重复获得")
        elif rec.get("is_repeatable") is False:
            summary_parts.append("One-time only" if is_en else "不可重复获得")
        summary = _escape(" · ".join(summary_parts))
        actor = rec.get("source_entity_id")
        if isinstance(actor, str) and target_titles and actor in target_titles:
            target = _entry_path(dataset_id, actor, lang)
            summary += f' · <a href="{_escape(target)}">{_escape(target_titles[actor])}</a>'
        sources = dict.fromkeys(
            label for ref in rec.get("source_refs") or ()
            if isinstance(ref, dict) and (label := _ACQUISITION_SOURCES.get(ref.get("source_id")))
        )
        if sources:
            prefix = "Source" if is_en else "来源"
            summary += f' <small class="muted">{prefix} · {_escape(" / ".join(sources))}</small>'
        items.append(f"<li>{summary}</li>")
    if not items:
        return empty
    return _chapter_card("acquisition", heading, f'<ul>{"".join(items)}</ul>')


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
        desc = rec.get("description_en" if is_en else "description")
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
    return _chapter_card("skill", heading, "".join(blocks))


def _render_relationships_section(
    data: dict[str, Any], dataset_id: str, lang: str = "zh", *, target_titles: dict[str, str] | None = None,
) -> str:
    is_en = lang == "en"
    if "related_entity_ids" in data:
        ids = data["related_entity_ids"]
        if not isinstance(ids, list) or not target_titles:
            return ""
        visible = dict.fromkeys(eid for eid in ids if isinstance(eid, str) and eid in target_titles)
        if not visible:
            return ""
        links = [
            f'<a href="{_escape(_entry_path(dataset_id, eid, lang))}">{_escape(target_titles[eid])}</a>'
            for eid in list(visible)[:20]
        ]
        heading = "Related Entries" if is_en else "关联词条"
        return _chapter_card("relationship_summary", heading, f'<div class="nav">{"".join(links)}</div>')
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
    return _chapter_card("relationship_summary", heading, f'<ul>{"".join(items)}</ul>')


_CLASS_ATTRIBUTES = (
    ("vigor", "生命力", "Vigor"), ("mind", "集中力", "Mind"), ("endurance", "耐力", "Endurance"),
    *((key, _STAT_LABELS[key], _STAT_LABELS_EN[key]) for key in
      ("strength", "dexterity", "intelligence", "faith", "arcane")),
)
_CLASS_SLOTS = {
    "right_hand": ("右手武器", "Right hand"), "right_hand_2": ("右手副武器", "Right hand 2"),
    "left_hand": ("左手装备", "Left hand"), "left_hand_2": ("左手副装备", "Left hand 2"),
    "ammo": ("弹药", "Ammo"), "helm": ("头盔", "Helm"), "chest": ("铠甲", "Chest"),
    "gauntlets": ("臂甲", "Gauntlets"), "legs": ("腿甲", "Legs"),
}


def _render_starting_class_section(
    data: dict[str, Any], dataset_id: str, lang: str = "zh", *, visible: Callable[[str], bool] | None = None,
) -> str:
    is_en = lang == "en"
    if data.get("dataset_id") != dataset_id or type(data.get("level")) is not int or data["level"] < 1:
        return ""
    parts: list[str] = []
    summary = data.get("summary")
    if isinstance(summary, str) and summary.strip():
        parts.append(f"<p>{_escape(summary).replace(chr(10), '<br />')}</p>")
    pairs = [("Starting level" if is_en else "初始等级", data["level"])]
    stats = data.get("stats")
    if displayable_record(stats):
        for key, zh, en in _CLASS_ATTRIBUTES:
            value = stats.get(key)
            if type(value) is int:
                pairs.append((en if is_en else zh, value))
    parts.append(_format_kv_table(pairs))
    groups = (
        ("starting_equipment", "初始装备", "Starting gear"),
        ("starting_spells", "初始法术", "Starting spells"),
        ("starting_items", "携带道具", "Starting items"),
    )
    for list_key, zh, en in groups:
        entries = data.get(list_key)
        if not isinstance(entries, list):
            continue
        rows = []
        for item in entries:
            if not displayable_record(item) or item.get("dataset_id", dataset_id) != dataset_id:
                continue
            eid, slot = item.get("entity_id"), item.get("slot")
            if eid is not None and (not isinstance(eid, str) or not eid or not visible or not visible(eid)):
                continue
            name = item.get("name_en") if is_en and item.get("name_en") else item.get("name")
            if not isinstance(name, str) or not _label(name) or not isinstance(slot, str):
                continue
            label = ""
            if list_key == "starting_equipment":
                if slot not in _CLASS_SLOTS:
                    continue
                label = _CLASS_SLOTS[slot][is_en]
            elif list_key == "starting_spells" and (match := re.fullmatch(r"spell_([1-9][0-9]?)", slot)):
                label = f"Slot {match[1]}" if is_en else f"法术槽 {match[1]}"
            prefix = f'<span class="muted">{label} · </span>' if label else ""
            title = _escape(name)
            if eid:
                title = f'<a href="{_escape(_entry_path(dataset_id, eid, lang))}">{title}</a>'
            quantity = item.get("quantity")
            count = f" ×{quantity}" if type(quantity) is int and quantity > 1 else ""
            rows.append(f"<li>{prefix}{title}{count}</li>")
        if rows:
            parts.append(f"<h3>{en if is_en else zh}</h3><ul>{''.join(rows)}</ul>")
    heading = "Starting class stats and gear" if is_en else "职业属性与开局装备"
    return _chapter_card("starting_class", heading, "".join(parts))


_MECHANIC_LABELS = {
    "mode": {"randomizer": ("随机模式", "Randomizer mode"), "challenge": ("挑战模式", "Challenge mode")},
    "evidence_level": {
        "game_param": ("游戏数值", "Game stats"), "game_text": ("游戏说明", "In-game text"),
        "author_manual": ("作者教程", "Author’s guide"), "pending": ("待核实", "Pending verification"),
    },
}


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
    labels = [
        choices[value][is_en] for key, choices in _MECHANIC_LABELS.items()
        if isinstance(value := data.get(key), str) and value in choices
    ]
    if labels:
        parts.insert(0, f'<p class="muted">{" · ".join(labels)}</p>')
    heading = "Game Mechanic" if is_en else "机制规则"
    return _chapter_card("mechanic", heading, "".join(parts))


def _current_publication(catalogs: tuple[PublicCatalog, ...], dataset_id: str) -> PublicCatalog:
    return next((item for item in catalogs if item.dataset_id == dataset_id), PublicCatalog(dataset_id))


def _filter_label(link: CatalogFilterLink, lang: str) -> str | None:
    facet, value = link.facet, link.value
    if not _label(value):
        return None
    if facet == "types":
        return _type_label(value, lang)
    if facet == "acquisition_types":
        if value == "quest_reward":
            return "Quest clues" if lang == "en" else "支线获取线索"
        methods = _ACQ_TYPE_LABELS_EN if lang == "en" else _ACQ_TYPE_LABELS
        return methods.get(value) or _label(link.label) or value.replace("_", " ").capitalize()
    if facet == "effects":
        return (_STAT_LABELS_EN if lang == "en" else _STAT_LABELS).get(value)
    return catalog_attribute_label(link, lang)


def _render_catalog_navigation(nav: CatalogNavigation, edition: PublicCatalog, lang: str) -> tuple[str, bool]:
    if not nav.filters or nav.filters[0].facet != "types":
        return "", False
    is_en = lang == "en"
    dataset = edition.dataset_id
    kind = nav.filters[0].value
    groups: dict[str, list[str]] = {}
    acquisition_region = False
    filters = nav.filters[:1] if edition.is_guide else nav.filters
    for tag in filters:
        label = _filter_label(tag, lang)
        if not label:
            continue
        if tag.facet == "types":
            path = _with_lang(_catalog_path(dataset) + "?" + urlencode({"type": kind}), lang)
        else:
            # Each link adds exactly one facet to the type. No region/method pair is implied.
            query = urlencode({"type": kind, tag.facet: tag.value})
            path = f"{_spa_home_url(dataset, lang)}#/search?{query}"
        group = "attributes"
        if tag.facet == "acquisition_types":
            group = "methods"
        elif tag.facet in ("regions", "place_regions"):
            group = "regions"
            acquisition_region = acquisition_region or tag.facet == "regions"
        groups.setdefault(group, []).append(f'<a class="badge" href="{_escape(path)}">{_escape(label)}</a>')
    body = []
    for group, zh, en in (
        ("attributes", "类型", "Type") if edition.is_guide else ("attributes", "分类与特征", "Attributes"),
        ("methods", "获取标签", "Acquisition tags"),
        ("regions", "地区标签", "Region tags"),
    ):
        if tags := groups.get(group):
            body.append(f'<div class="badges"><strong>{en if is_en else zh}</strong>{"".join(tags)}</div>')
    if "methods" in groups or acquisition_region:
        note = ("Use these tags as separate filters. They do not establish an acquisition route."
                if is_en else "标签仅供分类查找，不能据此确定获取路线。")
        body.append(f'<p class="muted">{note}</p>')
    peers = []
    for peer in nav.peers:
        name = _label(peer.name_en) if is_en else None
        name = name or _label(peer.name)
        if name and _label(peer.id) and edition.can_link(peer.id):
            peers.append(f'<a href="{_escape(_entry_path(dataset, peer.id, lang))}">{_escape(name)}</a>')
    if peers:
        body.append(f'<h3>{"Similar entries" if is_en else "同类词条"}</h3><div class="nav">{"".join(peers)}</div>')
    if not body:
        return "", False
    heading = "Browse by attribute" if is_en else "按特征查找"
    if edition.is_guide:
        heading = "Browse by type" if is_en else "按类型浏览"
    return _chapter_card("catalog_navigation", heading, "".join(body)), "methods" in groups


def _render_topic_passages(passages: tuple[TopicPassage, ...], article: str, lang: str) -> str:
    body = []
    types = _TYPE_LABELS_EN if lang == "en" else _TYPE_LABELS
    for card, chapter, peers in passages:
        query = urlencode({"set": card.slug, "pick": article})
        path = f'{_spa_home_url("eldenring", lang)}#/topic/collections?{query}'
        title, heading, text = ((card.title_en, chapter.label_en, chapter.blurb_en) if lang == "en"
                                else (card.title, chapter.label, chapter.blurb))
        body.append(f'<h3><a href="{_escape(path)}">{_escape(title)} · {_escape(heading)}</a></h3>'
                    f'<p>{_escape(text)}</p>')
        if peers and all(peer.kind in types for peer in peers):
            label = "In this section" if lang == "en" else "同节阅读"
            links = "".join(
                f'<a href="{_escape(_entry_path("eldenring", peer.entity_id, lang))}">'
                f'{types[peer.kind]} · {_escape(peer.name)}</a>' for peer in peers
            )
            body.append(f'<div class="nav"><strong>{label}</strong>{links}</div>')
    return _chapter_card("topic_reading", "Related topics" if lang == "en" else "专题阅读", "".join(body))


_CHAPTER_LABELS = {
    "weapon": ("武器数值", "Weapon stats"), "armor": ("防具数值", "Armor stats"),
    "equipment": ("装备数值", "Equipment stats"), "spell": ("法术数值", "Spell stats"),
    "mechanic": ("机制", "Mechanics"), "starting_class": ("职业与开局装备", "Starting class"),
    "skill": ("关联战技", "Skills"), "acquisition": ("获取", "Acquisition"),
    "relationship_summary": ("关联词条", "Related entries"), "overview": ("说明", "Description"),
    "dataset_diff": ("原版对照", "Comparison"), "guide_links": ("指南关联", "Guide links"),
    "evidence": ("来源", "Sources"),
    "catalog_navigation": ("按特征查找", "Browse by attribute"), "topic_reading": ("专题阅读", "Related topics"),
}


def _chapter_label(kind: str, *, guide: bool, is_en: bool) -> str:
    if guide and kind == "catalog_navigation":
        return "Browse by type" if is_en else "按类型浏览"
    if guide and kind == "overview":
        return "Gameplay notes" if is_en else "玩法说明"
    return _CHAPTER_LABELS[kind][is_en]


def _chapter_links(kinds: list[str], path: str, *, is_en: bool, guide: bool = False) -> str:
    if len(kinds) < 2:
        return ""
    links = "".join(
        f'<a href="{_escape(path)}#{section_id(kind)}">{_chapter_label(kind, guide=guide, is_en=is_en)}</a>'
        for kind in kinds
    )
    label = "Entry sections" if is_en else "词条章节"
    return f'<nav class="nav chapters" aria-label="{label}">{links}</nav>'


_CHAPTER_OPEN_STYLE = (
    "<style>.chapter-open{float:inline-end;display:inline-flex;align-items:center;min-height:44px;"
    "margin:-6px 0 0 12px;font-size:.88rem;text-decoration:underline;text-underline-offset:.22em}"
    ".chapter-open:focus-visible{outline:2px solid var(--accent);outline-offset:2px}"
    ".chapter-open+h2{scroll-margin-top:12px;overflow-wrap:anywhere}</style>"
)


_EN_SENTENCE_END = re.compile(r"""(?:[!?]|(?<!\b(?:St|Mt))\.)["'’”)\]]*(?=\s)""")


def _entry_meta_description(prefix: str, summary: str, *, is_en: bool) -> str:
    limit = 220
    text = prefix + summary
    if not is_en or len(text) <= limit:
        return text[:limit]

    # Skip the title and look one character past the limit to distinguish e.g. a decimal point.
    endings = _EN_SENTENCE_END.finditer(text, len(prefix), limit + 1)
    end = max((match.end() for match in endings), default=0)
    if end >= limit // 2:
        return text[:end]

    spaces = re.finditer(r"\s+", text[:limit])
    end = max((match.start() for match in spaces), default=limit - 1)
    return text[:end].rstrip(" ,;:·–—.!?…") + "…"


def _render_entry_html(
    *,
    detail_dict: dict[str, Any],
    dataset_id: str,
    base_url: str,
    lang: str = "zh",
    catalogs: tuple[PublicCatalog, ...] = (),
    app: FastAPI | None = None,
) -> str:
    edition = _current_publication(catalogs, dataset_id)
    version = catalog_version(edition, lang)
    is_en = lang == "en"
    site_name = _SITE_NAME_EN if is_en else _SITE_NAME
    entry = detail_dict.get("entry") or {}
    entity_id = str(entry.get("entity_id") or "")
    name_zh = str(entry.get("name_zh") or entry.get("name_en") or entity_id)
    name_en = str(entry.get("name_en") or "")
    primary_name = name_en if (is_en and name_en) else name_zh
    secondary_name = "" if (is_en and name_en) else (name_en if (not is_en and name_en and name_en != name_zh) else "")
    entity_type = entry.get("entity_type")
    if entity_type == "weapon" and entry.get("detail_kind") == "ammo":
        entity_type = "ammo"
    type_label = _type_label(entity_type, lang)
    ds_label = edition.label(lang)
    is_dlc = entry.get("is_dlc")

    zh_url = f"{base_url}{_entry_path(dataset_id, entity_id, 'zh')}"
    en_url = f"{base_url}{_entry_path(dataset_id, entity_id, 'en')}"
    canonical_url = en_url if is_en else zh_url
    app_url = _spa_entry_url(dataset_id, entity_id, lang)
    title_name = f"{primary_name} ({secondary_name})" if secondary_name else primary_name
    title = f"{title_name} - {ds_label} {type_label} | {site_name}"

    guide = edition.is_guide
    editions = {item.dataset_id: item for item in catalogs}
    target_visible = entry_target_visibility(editions, dataset_id, entity_id, edition.can_link)
    reading = compose_entry(
        detail_dict, dataset_id=dataset_id, lang=lang, guide=guide,
        target_visible=target_visible,
    )
    raw_desc = reading.description
    can_open = bool(entity_id and edition.can_link(entity_id))
    # Guide citations in the interactive reader belong to its primary overview.
    has_guide_overview = bool(guide and raw_desc and not is_en)
    guide_parts = None
    guide_links = ""
    visible_links = []
    display_desc = raw_desc
    navigation = None
    passages: tuple[TopicPassage, ...] = ()
    if guide and raw_desc and can_open:
        other = compose_entry(
            detail_dict, dataset_id=dataset_id, lang="zh" if is_en else "en", guide=True,
            target_visible=target_visible,
        )
        if other.description:
            has_guide_overview = True
            zh, en = (other.description, raw_desc) if is_en else (raw_desc, other.description)
            state = _guide_state(app, dataset_id)
            visible_links = visible_guide_links(state, detail_dict, edition, zh, en)
            guide_parts = _guide_layout(
                state, dataset_id, detail_dict.get("build_id"), entity_id, lang, raw_desc, visible_links,
            )
            if guide_parts:
                display_desc = guide_parts.body
            if visible_links:
                guide_links = render_guide_links(
                    {**detail_dict, "guide_links": visible_links}, dataset_id, lang, display_desc,
                    target_visible=edition.can_link,
                )
    elif (app is not None and not raw_desc and can_open
          and (not dataset_id.endswith("-guide") or guide and entry.get("subcategory") == "mod_guide")):
        other = compose_entry(
            detail_dict, dataset_id=dataset_id, lang="zh" if is_en else "en", guide=guide,
            target_visible=target_visible,
        )
        if not other.description:
            navigation, passages = entry_reading_links(
                app, dataset_id, entity_id, detail_dict.get("build_id"), edition=edition, lang=lang,
            )
    citations = guide_citations(reading.guide_sources)
    diff = reading.data("dataset_diff")
    diff_count = len(diff.get("diff_items", ()))
    mod_diff_status = diff.get("status")
    diff_summary = coverage_text(diff.get("coverage_kind"), is_en=is_en)
    diff_summary_html = f'<p class="coverage">{_escape(diff_summary)}</p>' if diff_summary else ""
    reference_path = reference_link_html = ""
    if cited_id := diff.get("paired_entity_id"):
        reference_path = _entry_path("eldenring", cited_id, lang)
        label = "View referenced base game entry ↗" if is_en else "查看本篇引用的原版词条 ↗"
        reference_link_html = (
            f'<a class="btn btn-secondary" href="{_escape(reference_path)}">'
            f"{_escape(label)}</a>"
        )
    flat_desc = " ".join(display_desc.split()) if guide_parts else reading.summary
    if passages:
        card, chapter, _ = passages[0]
        flat_desc = (f"{card.title_en} · {chapter.blurb_en}" if is_en else f"《{card.title}》{chapter.blurb}")
    if is_en:
        if diff_count > 0:
            prefix = f"Elden Ring {ds_label} {type_label}: {title_name}, with {diff_count} changes compared across datasets. "
        else:
            prefix = f"Elden Ring · {ds_label} · {type_label} · {title_name}. "
    else:
        if diff_count > 0:
            prefix = f"艾尔登法环{ds_label}「{title_name}」（{type_label}），含 {diff_count} 项跨版本差异对照。"
        else:
            prefix = f"艾尔登法环{ds_label}「{title_name}」（{type_label}）。"
    if version:
        prefix = f"{version} · {prefix}"
    meta_desc = _entry_meta_description(prefix, flat_desc, is_en=is_en)

    image_obj = detail_dict.get("image")
    og_image: str | None = None
    hero_img_html = ""
    if not dataset_id.endswith("-guide") and displayable(image_obj):
        resource = image_obj.get("detail") or image_obj.get("thumbnail")
        img_url = resource.get("url") if displayable(resource) else None
        if img_url:
            og_image = img_url if str(img_url).startswith("http") else f"{base_url}{img_url}"
            hero_img_html = f'<img src="{_escape(img_url)}" alt="{_escape(primary_name)}" loading="eager" />'

    badges = [f'<span class="badge">{_escape(ds_label)}</span>', f'<span class="badge">{_escape(type_label)}</span>']
    disambig = (
        str(entry.get("disambiguation_hint_en") or entry.get("disambiguation_hint") or "").strip()
        if is_en
        else str(entry.get("disambiguation_hint") or "").strip()
    )
    if disambig and not (dataset_id in GAME_DATASETS and entity_type == "location"):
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
        f'{f"<p class=edition>{_escape(version)}</p>" if version else ""}'
        f"{diff_summary_html}"
        '<div class="actions">'
        f'<a class="btn" href="{_escape(app_url)}">{"Open in Interactive App" if is_en else "在交互检索界面中打开"}</a>'
        f"{reference_link_html}"
        "</div>"
        "</div>"
        f"{hero_img_html}"
        "</section>"
    )

    section_html_parts: list[str] = []
    chapter_kinds: list[str] = []
    chapter_style = ""

    def add_chapter(kind: str, rendered: str, anchor: str | None = None) -> None:
        nonlocal chapter_style
        if not rendered:
            return
        if anchor and can_open:
            href = app_url + "?" + urlencode({"anchor": anchor, "readFrom": section_id(kind)})
            label = _chapter_label(kind, guide=guide, is_en=is_en)
            title = f"Open in app · {label}" if is_en else f"在交互页打开「{label}」"
            action = "Open in app" if is_en else "交互页打开"
            link = f'<a class="chapter-open" href="{_escape(href)}" aria-label="{_escape(title)}">{action}</a>'
            # Both card renderers own the first h2. Keep its text, ID and citation targets intact.
            rendered = rendered.replace("<h2", link + "<h2", 1)
            chapter_style = _CHAPTER_OPEN_STYLE
        section_html_parts.append(rendered)
        chapter_kinds.append(kind)

    if passages:
        # Each passage already opens the precise collection chapter at this entry.
        add_chapter("topic_reading", _render_topic_passages(passages, entity_id, lang))
    has_method_tags = False
    if navigation:
        catalog_html, has_method_tags = _render_catalog_navigation(navigation, edition, lang)
        add_chapter("catalog_navigation", catalog_html, section_id("catalog_navigation"))
    target_titles = chapter_target_titles(app, edition, entity_id, detail_dict.get("build_id"), reading, lang)
    for chapter in reading.chapters:
        kind, data = chapter.kind, chapter.data
        rendered = ""
        if kind == "overview":
            heading = "Description" if is_en else "物品说明"
            if guide:
                heading = "Gameplay notes" if is_en else "玩法说明"
            anchor = f' id="{EXCERPT_ID}"' if guide_links else ""
            body = (_structured_guide_text(guide_parts, anchor) if guide_parts
                    else f'<p{anchor}>{_escape(display_desc).replace(chr(10), "<br />")}</p>')
            rendered = _chapter_card(kind, heading, body)
        elif kind == "dataset_diff":
            rendered = _render_projected_diff(data, dataset_id, lang, reference_path=reference_path)
        elif kind in ("weapon", "armor", "spell", "equipment"):
            rendered = _render_stats_section(kind, data, lang)
        elif kind == "acquisition":
            rendered = _render_acquisition_section(
                data, lang, has_tags=has_method_tags, dataset_id=dataset_id, target_titles=target_titles,
            )
        elif kind == "skill":
            rendered = _render_skill_section(data, dataset_id, lang)
        elif kind == "relationship_summary":
            rendered = _render_relationships_section(data, dataset_id, lang, target_titles=target_titles)
        elif kind == "starting_class":
            rendered = _render_starting_class_section(
                data, dataset_id, lang,
                visible=edition.can_link if can_open and (edition.binding or edition.entry_visible) else None,
            )
        elif kind == "mechanic":
            rendered = _render_mechanic_section(data, dataset_id, lang)
        target = interactive_chapter_id(chapter, guide=guide, detail_kind=entry.get("detail_kind"))
        if kind == "overview" and guide:
            if not has_guide_overview:
                target = None
            elif guide_links:
                target = EXCERPT_ID
        add_chapter(kind, rendered, target)
    if guide_links:
        add_chapter("guide_links", guide_links, section_id("guide_links"))
    if citations:
        links = []
        for ref in citations:
            link_label = " · ".join(filter(None, (ref["name"], ref.get("version"))))
            links.append(f'<li><a rel="noreferrer" href="{_escape(ref["url"])}">{_escape(link_label)}</a></li>')
        sources = _chapter_card("evidence", "Sources" if is_en else "资料来源", f'<ul>{"".join(links)}</ul>')
        add_chapter("evidence", sources, section_id("evidence") if has_guide_overview else None)
    directory = _chapter_links(chapter_kinds, _entry_path(dataset_id, entity_id, lang), is_en=is_en, guide=guide)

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
                "@id": canonical_url + "#article",
                "mainEntityOfPage": canonical_url,
                "articleSection": type_label,
                "isPartOf": catalog_node(edition, base_url, lang),
                **({"citation": citations} if citations else {}),
                **({"version": edition.release} if edition.release else {}),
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

    rendered = _render_shell(
        dataset_id=dataset_id,
        title=title,
        description=meta_desc,
        canonical_url=canonical_url,
        alternate_zh_url=zh_url,
        alternate_en_url=en_url,
        lang=lang,
        body_html=hero_html + directory + "".join(section_html_parts),
        og_image=og_image,
        json_ld=json_ld,
        extra_head=chapter_style + (_GUIDE_TEXT_STYLE if guide_parts else "") + (GUIDE_LINK_STYLE if guide_links else ""),
        catalogs=catalogs,
    )
    if cited_id and not base_reference_current(
        editions, dataset_id, entity_id, cited_id, state=_guide_state(app, dataset_id),
    ):
        raise HTTPException(503, "reference unavailable", headers={"Cache-Control": "no-store"})
    if visible_links and not guide_references_current(_guide_state(app, dataset_id), edition, entry, visible_links):
        raise HTTPException(503, "reference unavailable", headers={"Cache-Control": "no-store"})
    return rendered


def _page_catalogs(app: FastAPI, dataset_id: str) -> tuple[PublicCatalog, ...]:
    catalogs = current_catalogs(app)
    if (any(item.dataset_id == dataset_id for item in getattr(app.state, "public_catalogs", ()))
            and not any(item.dataset_id == dataset_id for item in catalogs)):
        raise HTTPException(404, "catalogue unavailable", headers={"Cache-Control": "no-store"})
    return catalogs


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
        catalogs = _page_catalogs(request.app, dataset_id)
        access = ReadAccess.capture(request, dataset_id=dataset_id, force_public=True)
        edition = _current_publication(catalogs, dataset_id)
        allowed_diff = (
            "all"
            if dataset_id == "eldenring" or edition.is_guide
            else (mod_diff if mod_diff in ("all", "changed", "added", "modified", "unchanged", "partial") else "all")
        )
        query_obj = CatalogQuery(
            types=[entity_type] if entity_type else [],
            mod_diff=allowed_diff,  # type: ignore[arg-type]
            offset=offset,
            limit=limit,
        )
        result = browse_titles(catalog, query_obj) if access.titles_only else catalog.browse(query_obj)
        rows = result.get("items") or []

        def directory_links(site: PublicCatalog) -> dict[str, bool]:
            # _page_catalogs has checked each edition once for the entire page.
            # Only membership and per-entry visibility vary from row to row.
            if site.binding is not None and site.binding.app is not request.app:
                raise HTTPException(503, "catalogue unavailable", headers={"Cache-Control": "no-store"})
            detail = getattr(request.app.state, "knowledge_facade", None) is not None
            return {
                eid: detail and (site.entry_visible is None or site.entry_visible(eid))
                for row in rows if displayable_record(row) and (eid := row.get("id"))
                and listed_article(catalog, eid) == eid
            }

        targets = directory_links(edition)
        items = [row for row in rows if displayable_record(row) and row.get("id") in targets]
        total: int | None = int(result.get("total") or 0)
        filtered = len(rows) != len(items)
        if filtered:
            # A page cannot vouch for the aggregate count across other pages.
            total = len(items) if offset == 0 and total == len(rows) else None
        total_pages = max(1, (total + limit - 1) // limit) if total is not None else page
        if page > total_pages:
            raise HTTPException(status_code=404, detail="catalog page not found")
        version = catalog_version(edition, active_lang)
        base_url = _public_base_url(request)
        ds_label = edition.label(active_lang)

        query_suffix_parts = []
        if entity_type:
            query_suffix_parts.append(f"type={quote(entity_type, safe='')}")
        if allowed_diff != "all":
            query_suffix_parts.append(f"mod_diff={quote(allowed_diff, safe='')}")
        raw_catalog_path = _catalog_path(dataset_id)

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
            f'<a class="badge" href="{_escape(_with_lang(raw_catalog_path, active_lang))}">{"All" if is_en else "全部"}</a>',
        ]
        filter_types = ("weapon", "armor", "talisman", "sorcery", "incantation", "ash_of_war",
                        "spirit_ash", "boss", "character", "class")
        if edition.is_guide:
            facets = (result.get("facets") or {}).get("types") or ()
            visible_types = {item.get("type") for item in items}
            filter_types = tuple(
                f["value"] for f in facets if displayable_record(f) and f.get("count")
                and f.get("value") in _TYPE_LABELS_EN and (not filtered or f["value"] in visible_types)
            )
        for t_key in filter_types:
            filter_links.append(
                f'<a class="badge" href="{_escape(_with_lang(f"{raw_catalog_path}?type={t_key}", active_lang))}">{_escape(_type_label(t_key, active_lang))}</a>'
            )
        if dataset_id != "eldenring" and not edition.is_guide:
            filter_links.append(
                f'<a class="badge" href="{_escape(_with_lang(f"{raw_catalog_path}?mod_diff=changed", active_lang))}">{"Mod Added / Changed Only" if is_en else "只看 Mod 新增／改动"}</a>'
            )

        rows_html = []
        links = []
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
            if dataset_id in GAME_DATASETS and item.get("type") == "location":
                hint_text = ""
            hint_span = f' <span class="muted">· {_escape(hint_text)}</span>' if hint_text else ""
            path = _entry_path(dataset_id, eid, active_lang) if targets[eid] else None
            links.append((primary, path))
            name = f'<a href="{_escape(path)}">{_escape(primary)}</a>' if path else _escape(primary)
            rows_html.append(
                "<li>"
                f'<span>{name}{sub_span}{hint_span}</span>'
                f'<span class="badge">{_escape(t_label)}</span>'
                "</li>"
            )

        pager_parts = []
        if page > 1:
            pager_parts.append(f'<a class="btn btn-secondary" href="{_escape(_page_href(page - 1))}">{"Previous" if is_en else "上一页"}</a>')
        if total is not None:
            progress = f"Page {page} / {total_pages}" if is_en else f"第 {page} / {total_pages} 页"
            pager_parts.append(f'<span class="muted">{progress}</span>')
        if page < total_pages:
            pager_parts.append(f'<a class="btn btn-secondary" href="{_escape(_page_href(page + 1))}">{"Next" if is_en else "下一页"}</a>')

        site_name = _SITE_NAME_EN if is_en else _SITE_NAME
        heading = f"Elden Ring · {ds_label} Entry Directory" if is_en else f"艾尔登法环 · {ds_label}词条目录"
        suffix = f"Page {page}" if is_en else f"第 {page} 页"
        if entity_type:
            heading += f" · {_type_label(entity_type, active_lang)}"
        if allowed_diff != "all":
            labels = _DIFF_STATUS_LABELS_EN if is_en else _DIFF_STATUS_LABELS
            heading += " · " + labels.get(allowed_diff, "Added or changed" if is_en else "新增或改动")
        title = f"{heading} · {suffix} | {site_name}"
        if total is None:
            intro = "Visible entries on this page" if is_en else "仅列出本页可见词条"
        else:
            intro = f"{total} entries" if is_en else f"共 {total} 条"
        if version:
            intro += " · " + version
        desc = f"{heading} · {intro} · {suffix}"
        visible_intro = intro if total is None else version
        intro_html = f'<p class="muted">{_escape(visible_intro)}</p>' if visible_intro else ""
        body = (
            '<section class="card">'
            f"<h1>{_escape(heading)}</h1>"
            f"{intro_html}"
            f'<div class="badges">{"".join(filter_links)}</div>'
            "</section>"
            f'<section class="card"><ul class="list">{"".join(rows_html)}</ul>'
            f'<div class="pager">{"".join(pager_parts)}</div></section>'
        )
        response = HTMLResponse(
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
                catalogs=catalogs,
                robots="index, follow" if items else "noindex, follow",
                json_ld=directory_schema(
                    edition, base_url=base_url, lang=active_lang, canonical=canonical_url,
                    title=title, description=desc, entries=links, offset=offset, total=total,
                ),
            ),
            headers={"Cache-Control": "public, no-cache, must-revalidate"},
        )
        current = _current_publication(_page_catalogs(request.app, dataset_id), dataset_id)
        if current != edition or directory_links(current) != targets:
            raise HTTPException(503, "catalogue changed", headers={"Cache-Control": "no-store"})
        access.require_current(request)
        return response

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
        catalogs = _page_catalogs(request.app, dataset_id)
        access = ReadAccess.capture(request, dataset_id=dataset_id, force_public=True)
        base_url = _public_base_url(request)
        try:
            catalog = getattr(request.app.state, "catalog_service", None)
            article = listed_article(catalog, entity_id) if catalog is not None else entity_id
            if not article:
                raise KnowledgeFacadeError(FacadeErrorCode.NOT_FOUND)
            detail = facade.get_entry_detail(EntryDetailRequest(entity_id=entity_id))
            detail_dict = detail.model_dump(mode="json")
            if (not entry_displayable(detail_dict)
                    or catalog is not None and listed_article(catalog, detail_dict["entry"]["entity_id"]) != article):
                raise KnowledgeFacadeError(FacadeErrorCode.NOT_FOUND)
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
                    catalogs=catalogs,
                    body_html=(
                        f'<section class="card"><h1>{"Entry Not Found" if is_en else "词条未找到"}</h1>'
                        f'<p>{"Entry not found. Return to " if is_en else "未找到指定词条。你可以返回 "}'
                        f'<a href="{_escape(_catalog_path(dataset_id, active_lang))}">{_escape(_dataset_label(dataset_id, active_lang))}{" Directory" if is_en else "词条目录"}</a>'
                        f'{" or " if is_en else " 或 "}'
                        f'<a href="{_escape(_spa_home_url(dataset_id, active_lang))}">{"Interactive Search" if is_en else "交互检索首页"}</a>.</p></section>'
                    ),
                )
                return HTMLResponse(not_found_html, status_code=404, headers={"Cache-Control": "no-store"})
            raise HTTPException(status_code=503, detail=exc.message) from exc

        restricted = restrict_unbound_detail(request.app.state, detail_dict)
        image_store = current_entry_images(
            request.app.state, dataset_id, public=True, titles_only=restricted or access.titles_only,
        )
        # Only expose the image store's binding for this exact build. Atlas
        # media needs independent publication review.
        detail_dict.pop("image", None)
        if image_store is not None:
            image = image_store.get(detail.entry.entity_id, build_id=detail.build_id)
            if image is not None:
                detail_dict["image"] = image.model_dump(mode="json")
        html_doc = _render_entry_html(
            detail_dict=detail_dict,
            app=None if restricted else request.app,
            catalogs=_page_catalogs(request.app, dataset_id),
            dataset_id=dataset_id,
            base_url=base_url,
            lang=active_lang,
        )
        access.require_current(request)
        if catalog is not None and any(
            listed_article(catalog, eid) != article
            for eid in {entity_id, detail_dict["entry"]["entity_id"]}
        ):
            raise HTTPException(404, "entry unavailable", headers={"Cache-Control": "no-store"})
        return HTMLResponse(html_doc, headers={"Cache-Control": "public, no-cache, must-revalidate"})

    if dataset_id == "eldenring":
        from elden_rag.interfaces.seo_discovery import install_discovery_routes

        install_discovery_routes(app)

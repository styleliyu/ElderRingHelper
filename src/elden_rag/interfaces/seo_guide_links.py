"""Localized, same-edition HTML for reviewed guide links from the detail envelope."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from html import escape
import re
from typing import Any

from elden_rag.application.entry_chapters import displayable_record
from elden_rag.domain.guide import (
    GuideIngredient, GuideRecipeQuantities, guide_id, guide_link_text, guide_link_types,
    guide_recipe, guide_recipe_quote,
)
from elden_rag.interfaces.seo_urls import _entry_path


EXCERPT_ID = "guide-excerpt"
GUIDE_LINK_STYLE = (
    "<style>.guide-links ul{list-style:none;margin:0;padding:0;overflow-wrap:anywhere}"
    ".guide-links li+li{border-top:1px solid var(--border);margin-top:16px;padding-top:16px}"
    ".guide-links h3{font-size:1rem;margin:0}.guide-links li p{margin:6px 0}"
    ".guide-links blockquote{margin:10px 0;padding-left:12px;border-left:3px solid var(--accent)}</style>"
)
_PRIVATE = re.compile(
    r"\[redacted\]|\\|[a-z]:/|(?:^|\s)\.{0,2}/\w|(?:artifacts|data|private)/"
    r"|/(?:home|tmp|Users|var)/|ELDEN_RAG_|Traceback \(most recent call last\)"
    r"|\b[\w.-]+\.(?:jsonl?|sqlite3?|toml)\b|\bp[1-9]-[0-9a-f]{16}\b|\b[0-9a-f]{32,}\b",
    re.I,
)


def _local(entity_id: Any, kind: Any, dataset: str) -> bool:
    prefix = f"er:{kind}:{dataset}-"
    if not isinstance(entity_id, str) or not entity_id.startswith(prefix):
        return False
    slug = entity_id[len(prefix):]
    return len(slug) <= 80 and bool(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug))


def displayable_guide_link(link: Any, entry: dict[str, Any], dataset: str) -> bool:
    if not displayable_record(link) or link.get("source_type") != "mod_guide":
        return False
    other = link.get("entity_id")
    if (
        link.get("reviewed", True) is not True or link.get("dataset_id", dataset) != dataset
        or link.get("direction") not in ("incoming", "outgoing") or other == entry["entity_id"]
        or not _local(other, link.get("entity_type"), dataset)
        or link.get("evidence_id") not in (entry["entity_id"], other)
    ):
        return False
    source, target = (entry, link) if link["direction"] == "outgoing" else (link, entry)
    if not guide_link_types(link.get("kind"), source.get("entity_type"), target.get("entity_type")):
        return False
    if link["kind"] != "crafting_ingredient" and link.get("recipe") is not None:
        return False
    text = [link.get(field) for field in ("name_zh", "name_en", "evidence_zh", "evidence_en")]
    qualifiers = (link.get("qualifier_zh"), link.get("qualifier_en"))
    if qualifiers != (None, None):
        text.extend(qualifiers)
    return all(guide_link_text(value) and not _PRIVATE.search(value) for value in text)


def _heading(kind: str, source: str, target: str, en: bool) -> str:
    if kind == "default_skill":
        return (f"The default skill for {source} is {target}. Check separately whether it can be replaced."
                if en else f"{source}的自带战技是{target}。能否更换需另行确认。")
    if kind == "fixed_skill":
        return (f"{source} has {target} as a fixed skill. It cannot be replaced."
                if en else f"{source}的固定战技是{target}，无法更换。")
    if kind == "compatible_ash":
        return f"{source} can equip {target}." if en else f"{source}可装配战灰{target}。"
    if kind == "recipe_unlock":
        return f"Learn to craft {source} from {target}." if en else f"阅读{target}后可解锁{source}的制作配方。"
    return f"Further reading · {target}" if en else f"延伸阅读 · {target}"


def _recipe_row(
    entry: dict[str, Any], links: list[dict[str, Any]], dataset: str, lang: str, description: str,
) -> str:
    incoming = links[0]["direction"] == "incoming"
    product = links[0] if incoming else entry
    if not all(guide_link_text(entry.get(k)) and not _PRIVATE.search(entry[k]) for k in ("name_zh", "name_en")):
        return ""
    targets = [entry] if incoming else links
    if len(targets) != len(links) or any(link["evidence_id"] != product["entity_id"] for link in links):
        return ""
    quote = links[0]["evidence_" + lang]
    if not incoming and not guide_recipe_quote(quote, description):
        return ""
    edges = [
        GuideIngredient(target["entity_id"], target["name_zh"], target["name_en"], link["evidence_zh"],
                        link["evidence_en"], link.get("qualifier_zh"), link.get("qualifier_en"))
        for target, link in zip(targets, links)
    ]
    try:
        amounts = guide_recipe(product["name_zh"], product["name_en"], edges, incoming=incoming)
        if any(GuideRecipeQuantities.model_validate(link.get("recipe")) != amounts[target["entity_id"]]
               for target, link in zip(targets, links)):
            return ""
    except ValueError:
        return ""

    def label(article: dict[str, Any]) -> str:
        name = escape(article["name_" + lang])
        if article is entry:
            return name
        path = escape(_entry_path(dataset, article["entity_id"], lang))
        return f'<a href="{path}">{name}</a>'

    output = next(iter(amounts.values())).output_quantity
    by_id = {target["entity_id"]: target for target in targets}
    materials = " + ".join(f"{label(by_id[eid])} ×{qty.ingredient_quantity}" for eid, qty in amounts.items())
    caption = "Requires" if lang == "en" else "所需材料"
    if incoming:
        caption = "Used per batch" if lang == "en" else "每批消耗"
    heading = f"Craft {label(product)} ×{output}" if lang == "en" else f"制作{label(product)} ×{output}"
    witness = escape(_entry_path(dataset, product["entity_id"], lang) + "#" + EXCERPT_ID)
    citation = "Recipe source" if lang == "en" else "配方出处"
    return (
        f'<li><h3>{heading}</h3><p>{caption} {materials}</p>'
        f'<blockquote lang="{"en" if lang == "en" else "zh-CN"}" cite="{witness}">{escape(quote)}</blockquote>'
        f'<a href="{witness}">{citation}</a></li>'
    )


def render_guide_links(
    detail: dict[str, Any], dataset: str, lang: str, description: str, *,
    target_visible: Callable[[str], bool] | None = None,
) -> str:
    links = detail.get("guide_links")
    entry = detail.get("entry")
    if (not isinstance(links, list) or not links or detail.get("profile", "local-full") != "local-full"
            or not isinstance(entry, dict) or entry.get("subcategory") != "mod_guide"):
        return ""
    try:
        guide_id(dataset)
    except ValueError:
        return ""
    current = entry.get("name_" + lang)
    if (not _local(entry.get("entity_id"), entry.get("entity_type"), dataset)
            or not guide_link_text(current) or _PRIVATE.search(current)):
        return ""
    en = lang == "en"
    rows = []
    recipes: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for link in links:
        if not displayable_guide_link(link, entry, dataset):
            continue
        if target_visible is not None and not target_visible(link["entity_id"]):
            continue
        if link["kind"] == "crafting_ingredient":
            product = link["entity_id"] if link["direction"] == "incoming" else entry["entity_id"]
            recipes[product].append(link)
            continue
        quote = link["evidence_" + lang]
        local = link["evidence_id"] == entry["entity_id"]
        if local and quote not in description:
            continue
        other = escape(link["name_" + lang])
        path = _entry_path(dataset, link["entity_id"], lang)
        anchor = f'<a href="{escape(path)}">{other}</a>'
        source, target = escape(current), anchor
        if link["direction"] == "incoming" and link["kind"] != "related":
            source, target = target, source
        heading = _heading(link["kind"], source, target, en)
        scope = link.get("qualifier_" + lang)
        qualifier = f'<p><strong>{"Applies to" if en else "适用范围"}</strong> {escape(scope)}</p>' if scope else ""
        witness = escape(_entry_path(dataset, link["evidence_id"], lang) + "#" + EXCERPT_ID)
        caption = ("Source entry" if en else "原句出处") + " · " + (escape(current) if local else other)
        rows.append(
            f'<li><h3>{heading}</h3>{qualifier}'
            f'<blockquote lang="{"en" if en else "zh-CN"}" cite="{witness}">{escape(quote)}</blockquote>'
            f'<a href="{witness}">{caption}</a></li>'
        )
    rows.extend(row for group in recipes.values() if (row := _recipe_row(entry, group, dataset, lang, description)))
    if not rows:
        return ""
    note = ("Each link cites one guide entry. Check game data and in-game behavior separately."
            if en else "每条关联都引用一篇指南的原句。游戏参数和实测结果需另行核对。")
    return (
        f'<section class="card guide-links"><h2 id="section-guide-links">{"Guide links" if en else "指南关联"}</h2>'
        f'<p class="muted">{note}</p><ul>{"".join(rows)}</ul></section>'
    )

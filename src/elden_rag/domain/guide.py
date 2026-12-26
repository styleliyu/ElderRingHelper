"""Shared identity and source-link rules for independent mod guides."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import re
from typing import Literal, get_args
from urllib.parse import parse_qsl, urlsplit

from pydantic import Field

from .p0 import EntityType, StrictModel


_GUIDE_ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*-guide")
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}")
_QUERY_KEYS = {"tab", "file_id", "BH", "v", "category", "t"}
_ENTITY_TYPES = get_args(EntityType)
_CRAFTING_TYPES = ("item", "consumable", "material")
GuideLinkKind = Literal[
    "default_skill", "fixed_skill", "compatible_ash", "related", "crafting_ingredient", "recipe_unlock",
]
GUIDE_LINK_KINDS = get_args(GuideLinkKind)
GUIDE_LINK_TEXT_LIMIT = 1500


def guide_link_types(kind: str, source: str, target: str) -> bool:
    if kind == "crafting_ingredient":
        return source in _CRAFTING_TYPES and target in _CRAFTING_TYPES
    if kind == "recipe_unlock":
        return source in _CRAFTING_TYPES and target == "item"
    if kind == "related":
        return source in _ENTITY_TYPES and target in _ENTITY_TYPES
    if kind not in GUIDE_LINK_KINDS or source not in ("weapon", "shield"):
        return False
    return target == ("ash_of_war" if kind == "compatible_ash" else "skill")


def guide_link_text(value: object) -> bool:
    return (isinstance(value, str) and 0 < len(value) <= GUIDE_LINK_TEXT_LIMIT
            and value.strip() == value and not re.search(r"[\x00-\x1f\x7f]", value))


def guide_recipe_quote(quote: str, text: str) -> bool:
    # A truncated last count or missing final ingredient is still a substring.
    return re.search(re.escape(quote) + r"(?!\d|[.,，]\d|\s*\+)", text) is not None


def guide_link_evidence(
    evidence_zh: str, evidence_en: str, summary_zh: str, summary_en: str, *, recipe: bool = False,
) -> bool:
    for quote, text in ((evidence_zh, summary_zh), (evidence_en, summary_en)):
        if not guide_link_text(quote) or not isinstance(text, str) or quote not in text:
            return False
        if recipe and not guide_recipe_quote(quote, text):
            return False
    return True


class GuideRecipeQuantities(StrictModel):
    output_quantity: int = Field(strict=True, gt=0)
    ingredient_quantity: int = Field(strict=True, gt=0)


@dataclass(frozen=True, slots=True)
class GuideIngredient:
    target_id: str
    name_zh: str
    name_en: str
    evidence_zh: str
    evidence_en: str
    qualifier_zh: str | None
    qualifier_en: str | None


def _formula(text: str) -> list[tuple[str, int]]:
    output, arrow, ingredients = text.partition(" ← ")
    if not arrow or not guide_link_text(text):
        raise ValueError("missing complete crafting formula")
    result = []
    for part in (output, *ingredients.split(" + ")):
        name, separator, amount = part.rpartition(" ×")
        if (not separator or not guide_link_text(name) or " ← " in name or " ×" in name
                or not re.fullmatch(r"[1-9][0-9]*", amount)):
            raise ValueError("invalid crafting name or quantity")
        result.append((name, int(amount)))
    return result


def guide_recipe(
    product_zh: str, product_en: str, edges: Sequence[GuideIngredient], *, incoming: bool = False,
) -> dict[str, GuideRecipeQuantities]:
    """Verify one complete formula. An incoming article shows only its own ingredient."""
    if not edges:
        raise ValueError("missing crafting ingredients")
    first = edges[0]
    zh, en = _formula(first.evidence_zh), _formula(first.evidence_en)
    if (zh[0][0], en[0][0]) != (product_zh, product_en) or [q for _, q in zh] != [q for _, q in en]:
        raise ValueError("crafting product or bilingual quantities do not match")
    amounts = {(z, e): q for (z, q), (e, _) in zip(zh[1:], en[1:])}
    by_name = {(edge.name_zh, edge.name_en): edge for edge in edges}
    if (len(amounts) != len(zh) - 1 or len(by_name) != len(edges)
            or len(edges) != (1 if incoming else len(amounts)) or not by_name.keys() <= amounts.keys()):
        raise ValueError("duplicate or missing crafting ingredients")
    result = {}
    for names, count in amounts.items():
        edge = by_name.get(names)
        if edge is None:
            continue
        if (edge.target_id in result or edge.evidence_zh != first.evidence_zh
                or edge.evidence_en != first.evidence_en or edge.qualifier_zh != f"×{count}"
                or edge.qualifier_en != edge.qualifier_zh):
            raise ValueError("crafting ingredient does not match the shared formula")
        result[edge.target_id] = GuideRecipeQuantities(output_quantity=zh[0][1], ingredient_quantity=count)
    return result


def guide_id(value: str) -> str:
    if len(value) > 48 or not _GUIDE_ID.fullmatch(value):
        raise ValueError("invalid independent guide id")
    return value


def public_guide_host(host: str) -> bool:
    return bool(_HOST.fullmatch(host)) and not host.endswith((".local", ".internal", ".localhost"))


def public_guide_url(value: str) -> bool:
    if (not value.startswith("https://") or len(value) > 1024
            or re.search(r"[\s\\\x00-\x1f\x7f]", value)):
        return False
    try:
        parsed = urlsplit(value)
        if not parsed.hostname or parsed.netloc != parsed.hostname or not public_guide_host(parsed.hostname):
            return False
        pairs = parse_qsl(parsed.query, strict_parsing=True, keep_blank_values=True, max_num_fields=8)
    except ValueError:
        return False
    return all(key in _QUERY_KEYS and re.fullmatch(r"[A-Za-z0-9._-]{1,80}", item) for key, item in pairs)

"""Count catalog gaps separately for source entities, articles and displayable rows."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from hashlib import sha256
import re
from typing import Any

from elden_rag.ingest.tht_adapter import OMNIPOTENT_SHOP_MIN_ID


Row = Mapping[str, Any]
_SHOP_METHODS = frozenset({"merchant", "remembrance_exchange", "ash_duplication", "dragon_communion_exchange"})
_SHOP_RECORD = re.compile(r"^ShopLineupParam[:#](\d+)(?:\D|$)")
_REVIEW_PRIORITY = ("weapon", "armor", "talisman", "consumable", "spirit_ash")


def is_global_merchant(method: str, parameter: str | None, locator: str | None) -> bool:
    if method == "omnipotent_merchant":
        return True
    match = _SHOP_RECORD.match(str(locator or ""))
    if match and int(match[1]) >= OMNIPOTENT_SHOP_MIN_ID:
        return True
    return (method in _SHOP_METHODS and str(parameter).isdecimal()
            and int(str(parameter)) >= OMNIPOTENT_SHOP_MIN_ID)


def _filtered_reason(row: Row) -> str:
    """Triage labels describe missing evidence, never assign an acquisition method."""
    method = row["acquisition_type"]
    if method in _SHOP_METHODS:
        return "unmapped_shop"
    if method == "enemy_drop":
        return "missing_actor"
    if method in {"pickup", "chest", "map_lot"}:
        return "unmapped_location"
    if method in {"boss_reward", "quest_reward"}:
        return "unresolved_trigger"
    if method == "unknown":
        return "unknown_method"
    return "no_actionable_fields"


@dataclass
class AcquisitionAudit:
    totals: Counter[str] = field(default_factory=Counter)
    reasons: Counter[str] = field(default_factory=Counter)
    diagnostics: Counter[str] = field(default_factory=Counter)
    methods_filtered: Counter[str] = field(default_factory=Counter)
    entities: set[str] = field(default_factory=set)
    kept_entities: set[str] = field(default_factory=set)
    articles: set[str] = field(default_factory=set)
    kept_articles: set[str] = field(default_factory=set)
    review: dict[str, list[dict[str, str]]] = field(default_factory=dict)

    @property
    def filtered_entities(self) -> set[str]:
        return self.entities - self.kept_entities

    @property
    def filtered_articles(self) -> set[str]:
        return self.articles - self.kept_articles

    def report(self) -> dict:
        return {
            "totals": self.totals, "filtered_by_reason": self.reasons,
            "filtered_by_method": self.methods_filtered, "diagnostics": self.diagnostics,
            "entities": len(self.entities), "entities_kept": len(self.kept_entities),
            "entities_fully_filtered": len(self.filtered_entities),
            "articles": len(self.articles), "articles_kept": len(self.kept_articles),
            "articles_fully_filtered": len(self.filtered_articles),
        }


def _article_owners(members: Mapping[str, Sequence[str]]) -> dict[str, str]:
    owners: dict[str, str] = {}
    for article, variants in members.items():
        for entity in (article, *variants):
            if owners.setdefault(entity, article) != article:
                raise ValueError("multiple article owners for one entity")
    return owners


def audit_acquisitions(
    rows: Iterable[Row], members: Mapping[str, Sequence[str]], *,
    dataset: str, build_id: str, project: Callable[[Row], object | None],
) -> AcquisitionAudit:
    """Project each row once. Keep repeated evidence separate until reviewed."""
    owners = _article_owners(members)
    audit = AcquisitionAudit()
    routes: set[str] = set()
    locators: set[tuple] = set()
    for row in rows:
        entity, route, method = row["entity_id"], row["acquisition_id"], row["acquisition_type"]
        if row["build_id"] != build_id or entity not in owners or not route or route in routes:
            raise ValueError("foreign build, orphan entity or duplicate acquisition")
        routes.add(route)
        owner = owners[entity]
        param, record = row.get("local_param_row_id"), row.get("source_record_id")
        if dataset == "the-hollow-throne" and is_global_merchant(method, param, record):
            raise ValueError("unexpected global merchant item route")
        if not row.get("source_refs"):
            audit.diagnostics["source_missing"] += 1
        actor = row.get("source_entity_id")
        if actor and actor not in owners:
            audit.diagnostics["actor_outside_catalog"] += 1
        if record:
            key = (entity, method, actor, param, record)
            if key in locators:
                audit.diagnostics["repeated_locator"] += 1
            locators.add(key)
        audit.totals["rows"] += 1
        audit.entities.add(entity)
        audit.articles.add(owner)
        if project(row) is not None:
            audit.totals["kept"] += 1
            audit.kept_entities.add(entity)
            audit.kept_articles.add(owner)
            continue
        if "audit:prerequisites_sanitized" in (row.get("source_tags") or ()):
            audit.diagnostics["prerequisites_removed"] += 1
        reason = _filtered_reason(row)
        audit.reasons[reason] += 1
        audit.methods_filtered[method] += 1
        audit.review.setdefault(owner, []).append({
            "entity": entity, "route": route, "method": method, "reason": reason,
        })
    return audit


def sample_gaps(articles: Mapping[str, str], *, limit: int) -> list[str]:
    """Round-robin deterministic sampling by category, independent of database row order."""
    if limit < 1:
        raise ValueError("positive sample size required")
    groups: dict[str, list[str]] = defaultdict(list)
    for entity, category in articles.items():
        groups[category].append(entity)
    for group in groups.values():
        group.sort(key=lambda key: sha256(key.encode()).digest(), reverse=True)
    order = [*_REVIEW_PRIORITY, *sorted(set(groups) - set(_REVIEW_PRIORITY))]
    sample = []
    while len(sample) < min(limit, len(articles)):
        for kind in order:
            if groups[kind]:
                sample.append(groups[kind].pop())
                if len(sample) == limit:
                    break
    return sample


def catalog_gaps(rows: Sequence[Row], imaged: set[str]) -> dict:
    """Count only the selected catalog, without guessing that same-name records match."""
    by_id = {row["id"]: row for row in rows}
    if len(by_id) != len(rows) or not imaged <= by_id.keys():
        raise ValueError("duplicate catalog entry or unknown image binding")
    groups: dict[tuple, list[str]] = defaultdict(list)
    missing_english, missing_images = [], []
    for key, row in sorted(by_id.items()):
        groups[(row["type"], row["name"], row.get("disambiguation_hint"))].append(key)
        if not str(row.get("name_en") or "").strip():
            missing_english.append(key)
        if key not in imaged:
            missing_images.append(key)
    return {
        "articles": len(rows), "imaged": len(imaged),
        "missing_english": Counter(by_id[k]["type"] for k in missing_english),
        "missing_english_ids": missing_english,
        "missing_images": Counter(by_id[k]["type"] for k in missing_images),
        "missing_image_ids": missing_images,
        "collision_groups": [members for members in groups.values() if len(members) > 1],
    }

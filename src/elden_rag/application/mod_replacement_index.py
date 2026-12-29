"""Search explicit, reciprocal replacements from the two mounted article catalogues."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from unicodedata import normalize
from typing import Any

from elden_rag.application.catalog import CatalogService
from elden_rag.domain.mod_items import ModItem, ModReplacement
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.map_routes import _local_source


class ReplacementEntry(StrictModel):
    entity_id: str
    entity_type: str
    name_zh: str
    name_en: str
    is_dlc: bool | None


class ReplacementPair(StrictModel):
    original: ReplacementEntry
    mod: ReplacementEntry


class ReplacementPage(StrictModel):
    dataset_id: str
    build_id: str
    version: str
    base_build_id: str
    base_version: str
    total: int
    offset: int
    limit: int
    counts: dict[str, int]
    items: tuple[ReplacementPair, ...]


@dataclass(frozen=True, slots=True)
class ReplacementLibrary:
    dataset: str
    version: str
    catalog: CatalogService
    links: Mapping[str, tuple[ModReplacement, ...]]

    def entry(self, entity_id: str, row: Mapping[str, Any] | None) -> ReplacementEntry | None:
        catalog = self.catalog
        if (not row or row.get("entity_id") != entity_id or row.get("build_id") != catalog.build_id
                or catalog.article_for_member(entity_id) != entity_id
                or entity_id not in catalog.member_ids.get(entity_id, ())
                or catalog._member_dlc.get(entity_id) != row.get("is_dlc")
                or row.get("availability", "available") not in ("available", "partial")
                or row.get("withdrawn") or row.get("revoked") or row.get("reviewed") is False):
            return None
        zh, en = catalog.article_names.get(entity_id), catalog.article_names_en.get(entity_id)
        kind = row.get("entity_type")
        if (not zh or not en or zh != row.get("name_zh") or en != row.get("name_en")
                or tuple(catalog.article_types.get(entity_id, ())) != (kind,)):
            return None
        refs = row.get("source_refs")
        if not refs or any(not isinstance(ref, dict) or ref.get("withdrawn") or ref.get("revoked")
                           or ref.get("reviewed") is False for ref in refs):
            return None
        if self.dataset == "eldenring":
            if not all(_local_source(ref) for ref in refs):
                return None
        elif (row.get("subcategory") != "mod_guide" or row.get("verification_status") != "reviewed"
                or any(ref.get("dataset") != self.dataset or ref.get("table") != "mod_guide"
                       or ref.get("record_ids") != [entity_id] for ref in refs)):
            return None
        return ReplacementEntry(
            entity_id=entity_id, entity_type=kind, name_zh=zh, name_en=en, is_dlc=row.get("is_dlc"),
        )


def _reciprocal(
    base: ReplacementLibrary, guide: ReplacementLibrary, original: ReplacementEntry, mod: ReplacementEntry,
) -> bool:
    forward = guide.links.get(mod.entity_id, ())
    reverse = [item for item in base.links.get(original.entity_id, ())
               if item.dataset == guide.dataset and item.entity_id == mod.entity_id]
    if len(forward) != 1 or len(reverse) != 1 or original.entity_type != mod.entity_type:
        return False
    left, right = forward[0], reverse[0]
    return (left.direction == "replaces" and right.direction == "replaced_by"
            and left.version == right.version == guide.version
            and left.dataset == base.dataset and left.entity_id == original.entity_id
            and left.name == original.name_zh and left.name_en == original.name_en
            and right.name == mod.name_zh and right.name_en == mod.name_en)


def _key(value: str) -> str:
    return "".join(normalize("NFKC", value).casefold().replace("’", "'").split())


def replacement_index(
    base: ReplacementLibrary,
    guide: ReplacementLibrary,
    cards: Mapping[str, ModItem],
    *,
    q: str,
    entity_type: str | None,
    entity_ids: frozenset[str],
    offset: int,
    limit: int,
) -> ReplacementPage:
    # Resolve the complete set before filtering. A user-supplied ID or query
    # cannot disambiguate a missing or ambiguous bilingual declaration.
    claims = base.catalog.replacements_for(guide.dataset, cards)
    selected = {mod: original for mod, original in claims.items()
                if not entity_ids or mod in entity_ids or original in entity_ids}
    originals = base.catalog.repository.get_entities_many(selected.values())
    mods = guide.catalog.repository.get_entities_many(selected)
    query = _key(q)
    terms = [_key(term) for term in q.split()]
    counts: Counter[str] = Counter()
    matches: list[tuple[tuple, ReplacementPair]] = []
    for mod_id, base_id in selected.items():
        original = base.entry(base_id, originals.get(base_id))
        mod = guide.entry(mod_id, mods.get(mod_id))
        if not original or not mod or not _reciprocal(base, guide, original, mod):
            continue
        titles = tuple(_key(name) for name in (original.name_zh, original.name_en, mod.name_zh, mod.name_en))
        if not all(any(term in name for name in titles) for term in terms):
            continue
        counts[mod.entity_type] += 1
        if entity_type is None or mod.entity_type == entity_type:
            rank = (query not in titles, titles[0], titles[2], base_id, mod_id)
            matches.append((rank, ReplacementPair(original=original, mod=mod)))
    matches.sort(key=lambda item: item[0])
    return ReplacementPage(
        dataset_id=guide.dataset, build_id=guide.catalog.build_id, version=guide.version,
        base_build_id=base.catalog.build_id, base_version=base.version, counts=dict(counts),
        total=len(matches), offset=offset, limit=limit,
        items=tuple(pair for _, pair in matches[offset:offset + limit]),
    )

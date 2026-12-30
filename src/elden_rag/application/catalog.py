"""Complete entity browsing, independent of ranked retrieval and its Top-K budget.

The immutable repository is projected once into indexed, read-only SQLite tables.
No proprietary source is opened beyond the repository selected by the caller.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping
from contextlib import nullcontext
from itertools import islice, zip_longest
import hashlib
import inspect
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
from threading import RLock
from typing import TYPE_CHECKING, Annotated, Any, Literal
from unicodedata import normalize

from pydantic import BaseModel, ConfigDict, Field, model_validator

from elden_rag.application.catalog_binding import (
    correct_place_hint, guide_only_locations, install_place_view, matches_catalog_binding, reviewed_game_catalog,
)
from elden_rag.application.catalog_builder import CatalogBuilder, PROJECTION_FIELDS, REGION_ALIASES
from elden_rag.application.catalog_conditions import NumericCondition, STAT_FIELDS, numeric_sql
from elden_rag.application.entry_chapters import public_use_restricted
from elden_rag.application.guide_title_search import matches_guide_title
from elden_rag.application.mod_replacements import verified_replacements
from elden_rag.application.search_public_stats import released_measurements
from elden_rag.domain.acquisition import QUEST_REGION_MEMBERS, quest_reward_region_conflict
from elden_rag.domain.item_categories import ITEM_CATEGORY_LABELS
from elden_rag.retrieval.acquisition_language import canonical_catalog_regions
from elden_rag.retrieval.base import normalize_query
from elden_rag.retrieval.conditions import FIELD_LABELS, NumericPredicate
from elden_rag.storage.armor_slots import reviewed_slot_changes
from elden_rag.storage.local_repairs import active_repairs, repair_revision
from elden_rag.storage.map_routes import acquisition_evidence

if TYPE_CHECKING:
    from elden_rag.application.mod_item_traits import ModItemTraits
    from elden_rag.domain.mod_items import ModItem

_FACET_CACHE_MAX = 256
_NAME_LOOKUP_LIMIT = 256
_CORRECTED_PICKUP_METHODS = frozenset({"chest", "quest_reward", "enemy_drop"})
_REPAIRED_METHODS = _CORRECTED_PICKUP_METHODS | {"pickup", "boss_reward"}
_AcquisitionBuckets = tuple[dict[str, frozenset[str]], dict[str, dict[str, frozenset[str]]]]
_PROJECTION_VERSION = 3
_GUIDE_ROLES = {
    "crafting_ingredient": ("craftable", "ingredient"),
    "recipe_unlock": ("needs_book", "recipe_book"),
    "fixed_skill": ("fixed_art", "bound_art"),
    "default_skill": ("default_art", "bound_art"),
    "compatible_ash": ("custom_art", "bound_art"),
}
_GUIDE_ROLE_LABELS = {
    "craftable": "有制作配方", "ingredient": "可作材料", "needs_book": "需解锁笔记", "recipe_book": "制作笔记",
    "fixed_art": "固定战技装备", "default_art": "自带战技装备", "custom_art": "有已知兼容战灰", "bound_art": "有已知对应装备的战技或战灰",
    "shop_stock": "商人库存", "smithing_budget": "强化材料预算", "upgrade_attack": "强化攻击力",
    "controls": "操作与连段", "forms": "形态与切换", "combat_tips": "战斗提示",
    "encounter_reference": "首领战场", "replacement_slot": "替换关系", "armor_set": "同阶套装",
}


def _literal_name(value: str) -> str:
    """Fold width and case without joining words or collapsing repeated spaces."""
    return normalize("NFKC", value).casefold()


def _display_name(value: str) -> str:
    return " ".join(_literal_name(value).split())


def _close_catalog_readers(readers: Iterable[Any], *, primary: BaseException | None = None) -> None:
    """Attempt every owned close, keeping an interrupted open as the primary failure."""
    failures = []
    for reader in readers:
        try:
            reader.close()
        except BaseException as exc:
            failures.append(exc)
    if failures:
        _raise_catalog_failures(primary, failures)


def _raise_catalog_failures(primary: BaseException | None, failures: list[BaseException]) -> None:
    if primary is None:
        primary = failures.pop(0)
    if failures:
        if primary.__cause__ is not None:
            failures.insert(0, primary.__cause__)
        raise primary from BaseExceptionGroup("Catalog cleanup failures", failures)
    raise primary


_WEAPON_BRANCH_TYPES = ('weapon', 'shield', 'ammo')
_CHARACTER_BRANCH_TYPES = ('character', 'boss', 'creature', 'other_npc', 'npc')
_CATALOG_CATEGORIES = {
    'classes': ('class',),
    'weapons': _WEAPON_BRANCH_TYPES,
    'armor': ('armor',),
    'talismans': ('talisman',),
    'arts': ('ash_of_war', 'skill'),
    'spells': ('sorcery', 'incantation'),
    'spirits': ('spirit_ash',),
    'characters': ('character', 'other_npc'),
    'creatures': ('creature', 'boss'),
    'locations': ('location',),
    'items': ('material', 'consumable', 'item'),
    'mechanics': ('mechanic',),
}


def _projection_rules() -> str:
    """Bind stored rows to writer rules without coupling them to browsing code."""
    paths = (
        Path(__file__).with_name('catalog_builder.py'),
        Path(__file__).with_name('catalog_conditions.py'),
        Path(__file__).with_name('location_disambiguation.py'),
        Path(__file__).with_name('mechanic_presentation.py'),
        Path(__file__).parents[1] / 'domain/item_categories.py',
        Path(__file__).parents[1] / 'domain/location_names.py',
    )
    sources = [path.read_text(encoding='utf-8') for path in paths]
    sources.append(inspect.getsource(normalize_query))
    return hashlib.sha256('\0'.join(sources).encode('utf-8')).hexdigest()


class CatalogFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    illustrated: bool = Field(default=False, strict=True)
    guide_roles: list[Literal[
        "craftable", "ingredient", "needs_book", "recipe_book", "fixed_art", "default_art", "custom_art", "bound_art",
        "shop_stock", "smithing_budget", "upgrade_attack", "controls", "forms", "combat_tips",
        "encounter_reference", "replacement_slot", "armor_set",
    ]] = Field(default_factory=list, max_length=len(_GUIDE_ROLE_LABELS))
    weapon_types: list[str] = Field(default_factory=list, max_length=50)
    effects: list[str] = Field(default_factory=list, max_length=8)
    effect_match: Literal["any", "all"] = "any"
    regions: list[str] = Field(default_factory=list, max_length=100)
    acquisition_types: list[str] = Field(default_factory=list, max_length=20)
    factions: list[str] = Field(default_factory=list, max_length=50)
    subcategories: list[str] = Field(default_factory=list, max_length=50)
    armor_slots: list[str] = Field(default_factory=list, max_length=4)
    place_regions: list[str] = Field(default_factory=list, max_length=100)
    mod_diff: Literal["all", "changed", "added", "modified", "unchanged", "partial"] = "all"
    numeric_conditions: list[NumericCondition] = Field(default_factory=list, max_length=20)


class CatalogQuery(CatalogFilters):
    query: str = Field(default="", max_length=200)
    name_only: bool = Field(default=False, strict=True)
    exact_names: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list, max_length=2)
    sort: Literal["default", "name_asc", "name_desc", "name_en_asc", "name_en_desc"] = "default"
    types: list[str] = Field(default_factory=list, max_length=20)
    scope: Literal["all", "base", "dlc"] = "all"
    offset: int = Field(default=0, ge=0, le=1000000)
    limit: int = Field(default=30, ge=1, le=100)
    require_all_terms: bool = False

    @model_validator(mode="after")
    def check_name_mode(self) -> CatalogQuery:
        if self.name_only and (self.require_all_terms or self.exact_names):
            raise ValueError("name_only cannot be combined with require_all_terms or exact_names")
        return self

    @property
    def selected_types(self) -> tuple[str, ...]:
        if self.types:
            return tuple(self.types)
        if self.weapon_types or self.effects:
            return ("weapon",)
        if self.factions:
            return ("character", "boss", "creature", "other_npc")
        return ()


def _public_names_only(repository: Any) -> bool:
    """Determine the public guide boundary without changing the local projection."""
    if getattr(repository, "is_mod_guide", False) is not True:
        return False
    try:
        if getattr(repository, "public_only", False) is True:
            return getattr(repository, "verified_public_release", False) is not True
        found = False
        for ref in repository.iter_guide_source_notices():
            if not isinstance(ref, dict) or public_use_restricted(ref):
                return True
            found = True
        return not found
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error):
        return True


class CatalogService:
    # Identity-only projections may supply a reverse index and titles without
    # enumerating every member. Only a loaded inventory can prove a withdrawal.
    _indexed_members: dict[str, tuple[str, ...]] | None = None
    _public_reader: Any = None

    def __init__(self, repository: Any, *, use_prepared: bool = True) -> None:
        self.repository = repository
        self.build_id = repository.build_id
        self._public_reader = repository if getattr(repository, "public_only", False) is True else None
        self.public_names_only = _public_names_only(repository)
        self.lock = RLock()
        self._cache_lock = RLock()
        self._conn_lock = RLock()
        self._name_lock = RLock()
        self._name_variants: dict[str, tuple[str, ...]] = {}
        self._name_variant_members: dict[str, tuple[str, ...]] = {}
        self._name_candidates: dict[str, str] | None = None
        self._facet_cache: OrderedDict[str, dict[str, list[dict[str, Any]]]] = OrderedDict()
        self._numeric_cache: OrderedDict[str, frozenset[str]] = OrderedDict()
        self._thread_local = threading.local()
        self._thread_conns: list[sqlite3.Connection] = []
        self._db_uri: str | None = None
        self._place_name_length: int | None = None
        self.prepared = False
        self._inv_facet: dict[str, dict[str, frozenset[str]]] = {}
        self._inv_acq_region: dict[str, frozenset[str]] = {}
        self._inv_acq_method: dict[str, frozenset[str]] = {}
        self._guide_acquisitions = False
        self._guide_numbers: str | None = None
        self._illustrated: frozenset[str] = frozenset()
        self._illustrated_json = "[]"
        self._summary: dict[str, Any] | None = None
        self._inv_acq_by_region: dict[str, dict[str, frozenset[str]]] = {}
        self._inv_acq_by_method: dict[str, dict[str, frozenset[str]]] = {}
        self._scope_base_ids: frozenset[str] = frozenset()
        self._scope_dlc_ids: frozenset[str] = frozenset()
        self._weapon_branch_ids: frozenset[str] = frozenset()
        self._character_branch_ids: frozenset[str] = frozenset()
        self._canonical_by_member: dict[str, str] = {}
        self._member_dlc: dict[str, int | None] = {}
        self._all_entity_ids: frozenset[str] = frozenset()
        self._sorted_rows: tuple[dict[str, Any], ...] = ()

        self._closed = False
        try:
            if not (use_prepared and self._open_prepared()):
                self.db = sqlite3.connect(":memory:", check_same_thread=False)
                self.db.row_factory = sqlite3.Row
                for field, value in CatalogBuilder(repository, self.db).build().items():
                    setattr(self, field, value)
            self._load_memory_facet_index()
        except BaseException as exc:
            if hasattr(self, 'db'):
                _close_catalog_readers((self,), primary=exc)
            raise

    def _load_memory_facet_index(self) -> None:
        """Load compact immutable inverted indexes from SQLite for C-speed lock-free dynamic facets."""
        inv_facet: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        for row in self.db.execute('SELECT entity_id, kind, value FROM facet'):
            inv_facet[row[1]][row[2]].add(row[0])
        # Prepared catalogs can predate the slot review. Only replace an existing
        # unambiguous membership, and leave the read-only projection untouched.
        slots = inv_facet.get("armor_slot")
        changes = reviewed_slot_changes(self.repository) if self.prepared and slots else {}
        self._corrected_armor_slots = bool(changes)
        if slots:
            for member, slot in changes.items():
                if self.member_ids.get(member) != (member,):
                    continue
                previous = {part for part, ids in slots.items() if member in ids}
                for part in previous:
                    slots[part].remove(member)
                if slot and previous in ({"head"}, {slot}):
                    slots[slot].add(member)
        self._inv_facet = {
            kind: {val: frozenset(eids) for val, eids in sorted(buckets.items())}
            for kind, buckets in inv_facet.items()
        }

        base_ids: set[str] = set()
        dlc_ids: set[str] = set()
        sorted_rows: list[dict[str, Any]] = []
        for row in self.db.execute('SELECT id, name, type, dlc, scope_flags FROM entity ORDER BY name, id'):
            eid = row[0]
            flags = int(row[4] or 0)
            if flags & 1:
                base_ids.add(eid)
            if flags & 2:
                dlc_ids.add(eid)
            sorted_rows.append({'id': eid, 'name': row[1], 'type': row[2], 'dlc': row[3]})
        self._scope_base_ids = frozenset(base_ids)
        self._scope_dlc_ids = frozenset(dlc_ids)
        self._sorted_rows = tuple(sorted_rows)
        # Explicit name orders stay independent of artwork and stable across page breaks.
        by_id = sorted(sorted_rows, key=lambda row: row["id"])

        def english_title(row: dict[str, Any]) -> str:
            return (self.article_names_en.get(row["id"]) or row["name"]).casefold()

        self._orders = {
            "default": self._sorted_rows,
            "name_asc": self._sorted_rows,
            "name_desc": tuple(sorted(by_id, key=lambda row: row["name"], reverse=True)),
            "name_en_asc": tuple(sorted(by_id, key=english_title)),
            "name_en_desc": tuple(sorted(by_id, key=english_title, reverse=True)),
        }
        self._all_entity_ids = frozenset(r['id'] for r in sorted_rows)
        names: dict[str, set[str]] = defaultdict(set)
        for row in sorted_rows:
            for name in (row["name"], self.article_names_en.get(row["id"])):
                if name:
                    names[_display_name(name)].add(row["id"])
        self._primary_names = {key: frozenset(ids) for key, ids in names.items()}

        type_buckets = self._inv_facet.get('type', {})
        self._type_counts = {kind: len(ids) for kind, ids in type_buckets.items()}

        def article_ids(types: tuple[str, ...]) -> frozenset[str]:
            return frozenset().union(*(type_buckets.get(kind, ()) for kind in types))

        # One article may be both creature and boss. Counts describe the whole
        # dataset even when a search or a filter temporarily excludes a category.
        categories = {key: article_ids(types) for key, types in _CATALOG_CATEGORIES.items()}
        self._category_counts = {'all': len(self._all_entity_ids), **{k: len(v) for k, v in categories.items()}}
        self._weapon_branch_ids = categories['weapons']
        self._character_branch_ids = article_ids(_CHARACTER_BRANCH_TYPES)

        # Keep the original tuples for the immutable projection. An article can
        # be unlisted while the index, facet buckets and cached pages still exist.
        self._indexed_members = self.member_ids.copy()
        self._canonical_by_member = {
            member_id: cid
            for cid, members in self.member_ids.items()
            for member_id in members
        }
        self._place_titles = {
            cid: tuple(normalize_query(title) for title in (self.article_names[cid], self.article_names_en[cid]) if title)
            for cid in type_buckets.get("location", ())
        }
        self._non_place_members = frozenset(
            mid for mid, cid in self._canonical_by_member.items() if cid not in self._place_titles
        ) if self._place_titles else None
        offers = getattr(self.repository, "exchange_offers", None)
        self._corrected_exchanges = bool(offers and offers.excluded)
        rows = self.db.execute('SELECT entity_id, region, method FROM acquisition')
        if self._corrected_exchanges:
            # The prepared catalog stores article and region, without the acquisition ID.
            visible = {(self.article_for_member(member), REGION_ALIASES.get(region, region) or '')
                       for member, region in offers.offered}
            rows = (row for row in rows if row[2] != "remembrance_exchange" or (row[0], row[1]) in visible)
        conflicts = self._unsupported_quest_regions()
        self._corrected_quest_regions = {region for _, region in conflicts}
        if conflicts:
            rows = ((eid, None if method == "quest_reward" and (eid, region) in conflicts else region, method)
                    for eid, region, method in rows)
        self._index_acquisitions(rows)
        self._member_dlc = {
            row[0]: row[1]
            for row in self.db.execute('SELECT id, dlc FROM member')
        }
        if getattr(self.repository, "is_mod_guide", False) and callable(reader := getattr(self.repository, "guide_links", None)):
            self._index_guide_roles(reader())

    def article_for_member(self, member: str) -> str | None:
        article = self._canonical_by_member.get(member)
        if article is None or article not in self.article_names or article not in self._all_entity_ids:
            return None
        if self._indexed_members is not None and member not in self._listed_members(article):
            return None
        return article

    def _listed_members(self, article: str) -> tuple[str, ...]:
        registry = getattr(self, "member_ids", None)
        members = registry.get(article) if registry is not None else None
        if (not isinstance(members, tuple) or article not in members
                or article not in self.article_names or article not in self._all_entity_ids):
            return ()
        if self._indexed_members is not None and members is self._indexed_members.get(article):
            return members
        # A changed group may withdraw an existing member, never adopt one
        # from a different article or silently promote a new canonical ID.
        return tuple(mid for mid in members if self._canonical_by_member.get(mid) == article)

    def _full_inventory(self) -> bool:
        return (self._indexed_members is not None and getattr(self, "member_ids", None) == self._indexed_members
                and self.article_names.keys() == self._all_entity_ids)

    def _listed_articles(self) -> frozenset[str]:
        if self._full_inventory():
            return self._all_entity_ids
        return frozenset(cid for cid in self._all_entity_ids if self._listed_members(cid))

    def _withdrawn_variants(self) -> dict[str, set[str]]:
        """Only surviving articles need their folded text checked against live members."""
        if self._indexed_members is None or getattr(self, "member_ids", None) == self._indexed_members:
            return {}
        return {
            cid: missing for cid, indexed in self._indexed_members.items()
            if len(indexed) > 1 and (listed := self._listed_members(cid))
            and (missing := set(indexed).difference(listed))
        }

    def _scope_exclusions(self, scope: str) -> set[str]:
        # scope_flags is an OR over the members present at build time.
        wanted = int(scope == "dlc")
        return {
            owner for owner in self._withdrawn_variants()
            if not any(self._member_dlc.get(mid) == wanted for mid in self._listed_members(owner))
        }

    def _unsupported_quest_regions(self) -> set[tuple[str, str]]:
        """The prepared catalogue folds members and discards acquisition IDs. Check every owner of a pair."""
        repo = self.repository
        if (getattr(repo, "public_only", False) or getattr(repo, "is_mod_guide", False)
                or getattr(repo, "_overlay_mode", False)):
            return set()
        articles = {owner for eid in QUEST_REGION_MEMBERS if (owner := self.article_for_member(eid))}
        if not articles:
            return set()
        members = {member for owner in articles for member in self._listed_members(owner)}
        lookup = getattr(repo, "acquisitions_for_entities", None)
        if callable(lookup):
            records = (row for batch in lookup(sorted(members)).values() for row in batch)
        else:
            records = (row for row in repo.iter_acquisitions() if row["entity_id"] in members)
        conflicts, supported = set(), set()
        for row in records:
            if row.get("acquisition_type") != "quest_reward" or not (region := row.get("region")):
                continue
            owner = self._canonical_by_member[row["entity_id"]]
            bucket = conflicts if quest_reward_region_conflict(row) else supported
            bucket.add((owner, REGION_ALIASES.get(region, region)))
        return conflicts - supported

    def replacements_for(self, dataset: str, items: Mapping[str, ModItem]) -> dict[str, str]:
        return verified_replacements(
            dataset, items, self.article_names,
            {key: name for key, name in self.article_names_en.items() if name},
            base_types={key: kinds[0] for key, kinds in self.article_types.items() if len(kinds) == 1},
            base_dlc=self._member_dlc,
        )

    def _index_acquisitions(self, rows: Iterable[tuple[str, str | None, str | None]]) -> None:
        acq_reg: dict[str, set[str]] = defaultdict(set)
        acq_met: dict[str, set[str]] = defaultdict(set)
        acq_by_reg: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        acq_by_met: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        # The projection folds members and geographic links into article rows.
        # Keep their multiplicity before deduplication. None counts every region, "" only unlocated rows.
        self._pickup_counts: Counter[tuple[str, str | None]] = Counter()
        self._untyped_regions: set[tuple[str, str]] = set()
        self._repaired_acquisitions: dict[bool, tuple[str, _AcquisitionBuckets]] = {}
        for eid, region, method in rows:
            if method == "pickup":
                self._pickup_counts[eid, region or ""] += 1
                self._pickup_counts[eid, None] += 1
            if region:
                acq_reg[region].add(eid)
                if method and method != 'unknown':
                    acq_by_reg[region][method].add(eid)
                else:
                    self._untyped_regions.add((eid, region))
            if method and method != 'unknown':
                acq_met[method].add(eid)
                if region:
                    acq_by_met[method][region].add(eid)
        self._inv_acq_region = {r: frozenset(s) for r, s in sorted(acq_reg.items())}
        self._inv_acq_method = {m: frozenset(s) for m, s in sorted(acq_met.items())}
        self._inv_acq_by_region = {
            r: {m: frozenset(s) for m, s in sorted(m_map.items())}
            for r, m_map in sorted(acq_by_reg.items())
        }
        self._inv_acq_by_method = {
            m: {r: frozenset(s) for r, s in sorted(r_map.items())}
            for m, r_map in sorted(acq_by_met.items())
        }

    def _index_guide_roles(self, links: Collection[Any]) -> None:
        roles: dict[str, set[str]] = defaultdict(set)
        for link in links:
            pair = _GUIDE_ROLES.get(link.kind)
            if pair and link.source_id in self._all_entity_ids and link.target_id in self._all_entity_ids:
                roles[pair[0]].add(link.source_id)
                roles[pair[1]].add(link.target_id)
        self._inv_facet["guide_role"] = {
            key: frozenset(roles[key]) for key in _GUIDE_ROLE_LABELS if key in roles
        }

    def bind_guide_topics(self, topics: Mapping[str, Collection[str]]) -> None:
        """Add facts from the bound cards without replacing roles established by guide links."""
        if not getattr(self.repository, "is_mod_guide", False) or not topics.keys() <= self._all_entity_ids:
            raise ValueError("unbound guide topics")
        linked_roles = {role for pair in _GUIDE_ROLES.values() for role in pair}
        buckets: dict[str, set[str]] = defaultdict(set)
        for eid, labels in topics.items():
            for key in labels:
                if key in linked_roles or key not in _GUIDE_ROLE_LABELS:
                    raise ValueError("invalid guide topic")
                buckets[key].add(eid)
        current = self._inv_facet.get("guide_role", {})
        self._inv_facet["guide_role"] = {
            key: current[key] if key in linked_roles else frozenset(buckets[key])
            for key in _GUIDE_ROLE_LABELS if (key in linked_roles and key in current) or key in buckets
        }
        self._facet_cache.clear()
        self._summary = None

    def bind_illustrations(self, articles: Collection[str]) -> None:
        """Use only images resolved for this build. Text-only entries remain browsable."""
        ids = frozenset(articles)
        if not ids <= self._all_entity_ids:
            raise ValueError("illustration outside the catalog")
        self._illustrated = ids
        self._illustrated_json = json.dumps(sorted(ids))
        priority = ("weapon", "spirit_ash", "talisman", "incantation", "armor", "sorcery",
                    "shield", "ash_of_war", "consumable", "material", "item")
        groups: dict[str, list[dict[str, Any]]] = {kind: [] for kind in priority}
        text_only = []
        for row in self._sorted_rows:
            if row["id"] in ids:
                groups.setdefault(row["type"], []).append(row)
            else:
                text_only.append(row)
        # Interleave types within the illustrated part of the gallery, once before paging.
        ordered = [row for batch in zip_longest(*groups.values()) for row in batch if row is not None]
        self._orders["default"] = tuple(ordered + text_only)
        self._facet_cache.clear()
        self._summary = None

    def bind_guide_acquisitions(
        self, by_article: Mapping[str, Collection[str]], *,
        regions: Mapping[str, Mapping[str, str]] | None = None,
    ) -> None:
        """Mount verified guide tags once, before serving, without inventing game rows."""
        regions = regions or {}
        if any(eid not in by_article or not pairs.keys() <= set(by_article[eid])
               for eid, pairs in regions.items()):
            raise ValueError("guide region outside the reviewed acquisition path")
        if not by_article:
            return
        if self._guide_acquisitions or self._inv_acq_region or self._inv_acq_method:
            raise ValueError("guide methods must not override acquisition data")
        if not by_article.keys() <= self._all_entity_ids:
            raise ValueError("unbound guide acquisition")
        self._index_acquisitions(
            (eid, regions.get(eid, {}).get(method), method)
            for eid, values in by_article.items() for method in values
        )
        self._guide_acquisitions = True
        self._facet_cache.clear()
        self._summary = None

    @property
    def uses_guide_traits(self) -> bool:
        return self._guide_numbers is not None

    def bind_guide_traits(self, traits: Mapping[str, ModItemTraits]) -> None:
        """Attach reviewed facts to this edition without modifying its read-only game tables."""
        if not getattr(self.repository, "is_mod_guide", False) or self.uses_guide_traits:
            raise ValueError("guide traits require an unbound guide catalog")
        if not traits.keys() <= self._all_entity_ids:
            raise ValueError("unbound guide trait")
        if (self._inv_facet.get("weapon_type") or self._inv_facet.get("armor_slot")
                or any(self.numeric_fields.values())):
            raise ValueError("guide traits must not override parameter rows")
        numbers: dict[str, dict[str, float]] = {}
        fields: dict[str, set[str]] = defaultdict(set)
        buckets: dict[str, dict[str, set[str]]] = {
            "weapon_type": defaultdict(set), "armor_slot": defaultdict(set),
        }
        for row in self._sorted_rows:
            eid, kind = row["id"], row["type"]
            item = traits.get(eid)
            if item is None:
                continue
            if item.weapon_type is not None:
                if kind not in {"weapon", "shield", "ammo"}:
                    raise ValueError("weapon classification on a non-weapon")
                buckets["weapon_type"][item.weapon_type].add(eid)
            if item.armor_slot is not None:
                if kind != "armor":
                    raise ValueError("armor slot on a non-armor article")
                buckets["armor_slot"][item.armor_slot].add(eid)
            if item.numbers:
                if not item.numbers.keys() <= set(STAT_FIELDS):
                    raise ValueError("unknown guide numeric field")
                numbers[eid] = item.numbers
                fields[kind].update(item.numbers)
        self._guide_numbers = json.dumps(numbers, allow_nan=False, separators=(",", ":"))
        self.numeric_fields = dict(fields)
        for facet, values in buckets.items():
            self._inv_facet[facet] = {k: frozenset(ids) for k, ids in sorted(values.items())}
        self._numeric_cache.clear()
        self._facet_cache.clear()
        self._summary = None

    def eligible_guide_numbers(
        self, conditions: Mapping[str, Any], entity_types: tuple[str, ...],
    ) -> frozenset[str] | None:
        """Return the union of complete verified branches, or None for an unsupported condition."""
        branches = conditions.get("branches")
        if not self.uses_guide_traits or not branches or not all(branches):
            return None
        weapon_types = [str(value) for value in conditions.get("weapon_types", ())]
        slots = conditions.get("armor_slots") or []
        if ((weapon_types and not self._inv_facet.get("weapon_type"))
                or (slots and not self._inv_facet.get("armor_slot"))):
            return None
        matching: set[str] = set()
        for branch in branches:
            fields = {row["field"] for row in branch}
            if not any(fields <= recorded for kind, recorded in self.numeric_fields.items()
                       if not entity_types or kind in entity_types):
                return None
            # Each SQL predicate in this AND sees the same card. Missing fields
            # remain NULL, including when the comparison is against zero.
            try:
                query = CatalogQuery(types=list(entity_types), weapon_types=weapon_types, armor_slots=slots,
                                     numeric_conditions=branch)
            except ValueError:
                return None
            matching.update(self.eligible_entity_ids(query))
        return frozenset(matching)

    def summary(self) -> dict[str, Any]:
        """The full inventory for registry discovery, independent of any current filter."""
        cacheable = active_repairs(self.repository) is None and self._full_inventory()
        summary = self._summary if cacheable else None
        if summary is None:
            result = self.browse(CatalogQuery(limit=1))
            summary = {key: result[key] for key in (
                "total", "category_counts", "type_counts", "numeric_fields", "mod_diff_applicable",
                "facets", "category_labels",
            )}
            if not cacheable:
                return {**summary, "illustrated": result["illustrated"]}
            self._summary = summary
        return {**summary, "illustrated": len(self._illustrated)}

    def _conn_context(self):
        """Cache a read-only connection per thread and register it before shutdown."""
        with self._conn_lock:
            if self._closed:
                raise sqlite3.ProgrammingError("catalog is closed")
            if not self.prepared or self._db_uri is None:
                return self.db, self.lock
            conn = getattr(self._thread_local, 'conn', None)
            if conn is None:
                conn = sqlite3.connect(self._db_uri, uri=True, check_same_thread=False)
                try:
                    conn.row_factory = sqlite3.Row
                    conn.execute('PRAGMA cache_size=-16384')
                    conn.execute('PRAGMA temp_store=MEMORY')
                    if self._place_name_length is not None:
                        install_place_view(conn, self._place_name_length)
                    conn.execute('PRAGMA query_only=ON')
                    self._thread_conns.append(conn)
                    self._thread_local.conn = conn
                except BaseException as exc:
                    if self._thread_conns and self._thread_conns[-1] is conn:
                        self._thread_conns.pop()
                    if getattr(self._thread_local, 'conn', None) is conn:
                        del self._thread_local.conn
                    _close_catalog_readers((conn,), primary=exc)
                    raise
            return conn, nullcontext()

    def resolve_regions(self, values: list[str]) -> list[str]:
        """Only acquisition regions are filter keys. Place labels also include unrelated locations."""
        regions, _ = self._acquisition_buckets(by_region=True)
        labels = {region: self.region_labels.get(region, region) for region in regions}
        return canonical_catalog_regions(values, labels)

    def _projection_path(self) -> Path | None:
        database = getattr(self.repository, 'database_path', None)
        return Path(database).with_name('catalog.sqlite3') if database is not None else None

    def _projection_binding(self) -> dict[str, Any]:
        return {
            'version': _PROJECTION_VERSION,
            'build_id': self.build_id,
            'database_sha256': getattr(self.repository, 'manifest', {}).get('database_sha256'),
            'public_only': bool(getattr(self.repository, 'public_only', False)),
            'rules': _projection_rules(),
        }

    def _open_prepared(self) -> bool:
        path = self._projection_path()
        if path is None or not path.is_file():
            return False
        db = None
        failure = None
        try:
            uri = path.resolve().as_uri() + '?mode=ro'
            db = sqlite3.connect(uri, uri=True, check_same_thread=False)
            rows = db.execute('SELECT payload FROM catalog_projection LIMIT 2').fetchall()
            if len(rows) != 1:
                raise ValueError('expected one catalog projection')
            payload = json.loads(rows[0][0])
            metadata = payload['metadata']
            expected = self._projection_binding()
            binding = payload.get('binding')
            guide_places_verified = (
                binding != expected and getattr(self.repository, 'is_mod_guide', False) is True
                and guide_only_locations(db, metadata, getattr(self.repository, 'guide_dataset_id', None))
            )
            place_length = None
            if not matches_catalog_binding(binding, expected, guide_places_verified=guide_places_verified):
                if not getattr(self.repository, 'is_mod_guide', False) and reviewed_game_catalog(path, binding, expected):
                    place_length = correct_place_hint(db, metadata)
                    install_place_view(db, place_length)
                else:
                    logging.getLogger(__name__).info('Prepared catalog version changed; rebuilding from the selected repository')
                    return False
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            if not {'entity', 'facet', 'acquisition', 'numeric_row', 'member'} <= tables:
                raise ValueError('incomplete catalog projection')
            if set(metadata) != set(PROJECTION_FIELDS) or not all(isinstance(v, dict) for v in metadata.values()):
                raise ValueError('invalid catalog projection metadata')
            for field in PROJECTION_FIELDS:
                setattr(self, field, metadata[field])
            self.member_ids = {key: tuple(value) for key, value in self.member_ids.items()}
            self.numeric_fields = {key: set(value) for key, value in self.numeric_fields.items()}
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            self._place_name_length = place_length
            self.prepared, self._db_uri = True, uri
            self.db = db
            return True
        except BaseException as exc:
            failure = exc
            if not isinstance(exc, (sqlite3.Error, OSError, ValueError, KeyError, TypeError, AttributeError)):
                raise
            logging.getLogger(__name__).warning('Prepared catalog is invalid; rebuilding from the selected repository')
            return False
        finally:
            # The constructor can close only the handle it has adopted.
            if db is not None and getattr(self, "db", None) is not db:
                _close_catalog_readers((db,), primary=failure)

    def write_projection(self) -> Path:
        """Prepare this derived read-only catalog outside service startup."""
        path = self._projection_path()
        if path is None:
            raise ValueError('catalog preparation requires a selected repository file')
        if path.resolve() == Path(self.repository.database_path).resolve():
            raise ValueError('catalog projection cannot overwrite the source repository')
        if self.prepared:
            return path
        metadata = {field: getattr(self, field) for field in PROJECTION_FIELDS}
        metadata['numeric_fields'] = {key: sorted(value) for key, value in self.numeric_fields.items()}
        payload = json.dumps({'binding': self._projection_binding(), 'metadata': metadata}, ensure_ascii=False)
        fd, temporary = tempfile.mkstemp(prefix='.catalog-', suffix='.sqlite3', dir=path.parent)
        try:
            os.close(fd)
            destination = sqlite3.connect(temporary)
            try:
                self.db.backup(destination)
                destination.execute('CREATE TABLE IF NOT EXISTS catalog_projection(payload TEXT NOT NULL)')
                destination.execute('DELETE FROM catalog_projection')
                destination.execute('INSERT INTO catalog_projection VALUES(?)', (payload,))
                destination.commit()
            except BaseException as exc:
                _close_catalog_readers((destination,), primary=exc)
                raise
            # A failed close must not publish the new projection.
            destination.close()
            os.replace(temporary, path)
        except BaseException as exc:
            try:
                Path(temporary).unlink(missing_ok=True)
            except BaseException as cleanup:
                _raise_catalog_failures(exc, [cleanup])
            raise
        return path

    def close(self) -> None:
        with self._conn_lock:
            if self._closed:
                return
            self._closed = True
            self._thread_local = threading.local()
            readers, self._thread_conns = self._thread_conns, []
            _close_catalog_readers((*readers, self.db))

    def _released_numeric_ids(self, request: CatalogQuery) -> frozenset[str]:
        # Public projections deliberately store no private numeric rows. Only
        # the original release can supply measurements, on this request.
        reader = self._public_reader
        if reader is None or reader is not self.repository or self._closed:
            return frozenset()
        owners = frozenset(self._canonical_by_member)
        verified = released_measurements(reader, self.build_id, owners)
        if reader is not self.repository or self._closed:
            return frozenset()
        predicates = tuple(NumericPredicate(**item.model_dump()) for item in request.numeric_conditions)
        return frozenset(
            owner for owner, records in verified.items()
            if self.article_for_member(owner) == owner and any(
                row.get("context") in ("shared", "pve") and row.get("affinity") in (None, "standard")
                and (row.get("upgrade_level") is None
                     or type(row["upgrade_level"]) is int and row["upgrade_level"] == 0)
                and all(predicate.matches(row) for predicate in predicates)
                for row in records.values()
            )
        )

    def _numeric_ids(self, request: CatalogQuery) -> frozenset[str]:
        if not self.uses_guide_traits and (self._public_reader is not None
                                           or getattr(self.repository, "public_only", False)):
            return self._released_numeric_ids(request)
        complete = self._full_inventory()
        cache_key = json.dumps(
            {
                'nc': [row.model_dump() for row in request.numeric_conditions],
                'ef': request.effects,
                'em': request.effect_match,
            },
            sort_keys=True,
            separators=(',', ':'),
        )
        with self._cache_lock:
            cached = self._numeric_cache.get(cache_key)
            if cached is not None:
                self._numeric_cache.move_to_end(cache_key)
                return cached if complete else frozenset(mid for mid in cached if self.article_for_member(mid))
        checks, args = numeric_sql(request.numeric_conditions)
        if self.uses_guide_traits:
            # Use exactly the same predicates as native numeric_row, including SQL NULL for unknowns.
            source = '(SELECT key AS entity_id, value AS payload FROM json_each(?))'
            args.insert(0, self._guide_numbers)
        else:
            source = 'numeric_row'
        conn, ctx = self._conn_context()
        with ctx:
            matches = {row[0] for row in conn.execute(f'SELECT entity_id FROM {source} n WHERE ' + checks, args)}
        matcher = getattr(self.repository, 'matching_equipment_configurations', None)
        if not self.uses_guide_traits and callable(matcher):
            effects = tuple(NumericPredicate('status_buildup.' + effect, 'gt', 0) for effect in request.effects
                            if 'status_buildup.' + effect in FIELD_LABELS)
            branches = (effects,) if request.effect_match == 'all' else tuple((p,) for p in effects)
            manual = tuple(NumericPredicate(**row.model_dump()) for row in request.numeric_conditions)
            sourced, equipment_ids = matcher(
                branches=branches,
                manual=manual,
                entity_ids=frozenset(mid for cid in self._all_entity_ids for mid in self._listed_members(cid)),
                contexts=frozenset(('shared', 'pve')),
                include_configurations=False,
            )
            matches.difference_update(equipment_ids)
            matches.update(sourced)
        result = frozenset(matches)
        if not complete:
            # A partially enumerated equipment pass must not poison a later restoration.
            return frozenset(mid for mid in result if self.article_for_member(mid))
        with self._cache_lock:
            self._numeric_cache[cache_key] = result
            self._numeric_cache.move_to_end(cache_key)
            while len(self._numeric_cache) > 128:
                self._numeric_cache.popitem(last=False)
        return result

    def _named_articles(self, names: list[str]) -> set[str]:
        return set().union(*(self._primary_names.get(_display_name(name), ()) for name in names))

    def _load_name_variants(self, missing: set[str]) -> None:
        """Read original spellings once per article, switching to one scan for broad queries."""
        reader = getattr(self.repository, "iter_alias_records", None)
        lookup = getattr(self.repository, "aliases_for_entity", None)
        count = sum(len(self._listed_members(cid)) for cid in missing)
        scan = callable(reader) and (not callable(lookup) or count > _NAME_LOOKUP_LIMIT)
        if scan:
            missing.update(self._listed_articles() - self._name_variants.keys())
        members = {cid: self._listed_members(cid) for cid in missing}
        variants: dict[str, set[str]] = {cid: set() for cid in missing}
        pending = {mid for cid, group in members.items() for mid in group if mid != cid}

        def add(mid: str, row: Mapping[str, Any]) -> None:
            cid = self.article_for_member(mid)
            value = row.get("alias") or row.get("alias_text")
            kind = row.get("alias_type", "alias")
            if cid not in variants or not value:
                return
            if kind in ("name_zh", "name_en"):
                if mid == cid:
                    return
                pending.discard(mid)
            elif kind not in ("alias", "form_alias", "shared_alias", "evidence_alias"):
                return
            if value != self.article_names[cid] and value != self.article_names_en[cid]:
                variants[cid].add(value)

        if scan:
            for row in reader():
                add(row["entity_id"], row)
        elif callable(lookup):
            for cid in missing:
                for mid in members[cid]:
                    for row in lookup(mid):
                        add(mid, row)
        # Some repositories expose aliases separately from their member names.
        if pending:
            entities = getattr(self.repository, "iter_catalog_entities", None) or self.repository.iter_entities
            for member in entities():
                mid = member["entity_id"]
                if mid in pending:
                    for field in ("name_zh", "name_en"):
                        add(mid, {"alias_type": field, "alias": member.get(field)})
                    if not pending:
                        break
        self._name_variants.update({
            cid: tuple(sorted(values, key=lambda v: (len(v), v.casefold(), v)))
            for cid, values in variants.items()
        })
        self._name_variant_members.update(members)

    def _matching_place_titles(self, query: str, *, all_terms: bool = False) -> set[str]:
        key = normalize_query(query)
        terms = key.split() if all_terms else (key,)
        return {
            cid for cid, titles in self._place_titles.items()
            if key and all(any(term in title for title in titles) for term in terms)
        }

    def public_search_members(
        self, query: str, *, all_terms: bool = False, released: bool = False,
    ) -> frozenset[str] | None:
        """Restrict location hits, including folded members, before ranking and facet relaxation."""
        complete = self._full_inventory()
        if self._non_place_members is None and complete:
            return None
        places = self._matching_place_titles(query, all_terms=all_terms)
        if released and not all_terms:
            # A verified release can answer a question naming several articles.
            # Admit only complete, delimited catalogue titles, never aliases or hints.
            text = f" {normalize_query(query)} "
            places.update(
                cid for cid, titles in self._place_titles.items()
                if any(title and f" {title} " in text for title in titles)
            )
        if not complete:
            return frozenset(
                mid for cid in self._all_entity_ids if cid not in self._place_titles or cid in places
                for mid in self._listed_members(cid)
            )
        if not places:
            return self._non_place_members
        return self._non_place_members.union(member for cid in places for member in self._listed_members(cid))

    def _public_browse_ids(self, query: str) -> frozenset[str]:
        # Stored entity.names includes local aliases and bilingual geographic hints.
        conn, ctx = self._conn_context()
        with ctx:
            others = {row[0] for row in conn.execute(
                "SELECT id FROM entity WHERE type <> 'location' AND instr(names, ?) > 0", (query.strip().casefold(),)
            ) if row[0] not in self._place_titles}
        matches = others | self._matching_place_titles(query)
        if changed := self._withdrawn_variants().keys() & matches:
            matches.difference_update(changed - self._name_matches(query, public_places=True).keys())
        return frozenset(cid for cid in matches if self._listed_members(cid))

    def _name_matches(self, query: str, *, public_places: bool = False) -> dict[str, str | None]:
        needle = _literal_name(query.strip())
        numbered = re.compile(re.escape(needle) + r"(?!\d)") if re.search(r"\+\s*\d+$", needle) else None

        def matches(name: str) -> bool:
            key = _literal_name(name)
            return needle in key and (not numbered or numbered.search(key) is not None)

        found: dict[str, str | None] = {}
        aliases = getattr(self.repository, "aliases_for_entity", None)
        # Projected names can contain location hints. Use them only to narrow
        # candidates, then require one actual title or alias to match in full.
        if self._name_candidates is None:
            conn, ctx = self._conn_context()
            with ctx, self._name_lock:
                if self._name_candidates is None:
                    self._name_candidates = {
                        eid: _literal_name(names) for eid, names in conn.execute("SELECT id,names FROM entity")
                    }
        candidates = set()
        for eid, title in self.article_names.items():
            if not self._listed_members(eid):
                continue
            name_en = self.article_names_en[eid]
            if matches(title) or matches(name_en or ""):
                found[eid] = None
            elif public_places and eid in self._place_titles:
                continue
            elif matches_guide_title(eid, title, name_en, needle, aliases):
                found[eid] = None
            elif needle in self._name_candidates[eid]:
                candidates.add(eid)
        if not candidates:
            return found
        with self._name_lock:
            missing = {cid for cid in candidates if self._name_variant_members.get(cid) != self._listed_members(cid)}
            if missing:
                self._load_name_variants(missing)
            for eid in candidates:
                for name in self._name_variants[eid]:
                    if matches(name):
                        found[eid] = name
                        break
        return found

    def _predicates(
        self,
        request: CatalogQuery,
        *,
        numeric_ids: frozenset[str] | None = None,
        skip_dim: str | None = None,
    ) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        args: list[Any] = []

        def selected(column: str, values: list[str] | tuple[str, ...]) -> str:
            args.extend(values)
            return column + ' IN (' + ','.join('?' for _ in values) + ')'

        def facet_match(kind: str, values: list[str]) -> str:
            if ((kind == "armor_slot" and self._corrected_armor_slots)
                    or (self.uses_guide_traits and kind in {"weapon_type", "armor_slot"})):
                buckets = self._inv_facet[kind]
                ids = set().union(*(buckets.get(value, ()) for value in values))
                args.append(json.dumps(sorted(ids)))
                return 'e.id IN (SELECT value FROM json_each(?))'
            predicate = selected('f.value', values)
            return f"EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='{kind}' AND {predicate})"

        types = () if skip_dim == 'types' else request.selected_types
        if types:
            has_legacy_npc = 'npc' in types
            display_vals = list(dict.fromkeys([*types, *(['other_npc'] if has_legacy_npc else [])]))
            if has_legacy_npc:
                pred_disp = selected('f.value', display_vals)
                clauses.append(
                    "(EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='type' AND " + pred_disp + ")"
                    " OR EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='raw_type' AND f.value='npc'))"
                )
            else:
                predicate = selected('f.value', display_vals)
                clauses.append("EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='type' AND " + predicate + ')')

        if request.scope != 'all':
            clauses.append('(e.scope_flags & ?)<>0')
            args.append(2 if request.scope == 'dlc' else 1)
            if excluded := self._scope_exclusions(request.scope):
                clauses.append('e.id NOT IN (SELECT value FROM json_each(?))')
                args.append(json.dumps(sorted(excluded)))
        if request.illustrated:
            clauses.append('e.id IN (SELECT value FROM json_each(?))')
            args.append(self._illustrated_json)
        if request.guide_roles and skip_dim != 'guide_roles':
            buckets = self._inv_facet.get('guide_role', {})
            ids = set().union(*(buckets.get(role, ()) for role in request.guide_roles))
            clauses.append('e.id IN (SELECT value FROM json_each(?))')
            args.append(json.dumps(sorted(ids)))
        if request.exact_names:
            clauses.append('e.id IN (SELECT value FROM json_each(?))')
            args.append(json.dumps(sorted(self._named_articles(request.exact_names))))
        if request.query.strip() and request.name_only:
            clauses.append('e.id IN (SELECT value FROM json_each(?))')
            args.append(json.dumps(sorted(self._name_matches(request.query))))
        elif request.query.strip() and not request.require_all_terms:
            clauses.append('instr(e.names,?)>0')
            args.append(request.query.strip().casefold())
            if changed := self._withdrawn_variants():
                # The stored name string combines titles and aliases from every form.
                hidden = changed.keys() - self._name_matches(request.query).keys()
                if hidden:
                    clauses.append('e.id NOT IN (SELECT value FROM json_each(?))')
                    args.append(json.dumps(sorted(hidden)))
        if request.query.strip() and request.require_all_terms and not request.numeric_conditions:
            terms = normalize_query(request.query).split()
            text_checks = ' AND '.join('instr(m.text,?)>0' for _ in terms)
            args.extend(terms)
            if changed := self._withdrawn_variants():
                text_checks += ' AND m.id NOT IN (SELECT value FROM json_each(?))'
                args.append(json.dumps(sorted(set().union(*changed.values()))))
            if request.scope != 'all':
                text_checks += ' AND m.dlc=?'
                args.append(1 if request.scope == 'dlc' else 0)
            clauses.append('EXISTS(SELECT 1 FROM member m WHERE m.canonical_id=e.id AND ' + text_checks + ')')

        if request.subcategories and skip_dim != 'subcategories':
            choices = ' OR '.join("(f.value=? OR instr(f.value,? || '.')=1)" for _ in request.subcategories)
            clauses.append("EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='subcategory' AND (" + choices + '))')
            for value in request.subcategories:
                args.extend((value, value))

        if request.numeric_conditions:
            if numeric_ids is None:
                numeric_ids = self._numeric_ids(request)
            args.append(json.dumps(sorted(numeric_ids)))
            member_scope = ''
            if request.scope != 'all':
                member_scope = ' AND m.dlc=?'
                args.append(1 if request.scope == 'dlc' else 0)
            if request.query.strip() and request.require_all_terms:
                terms = normalize_query(request.query).split()
                member_scope += ''.join(' AND instr(m.text,?)>0' for _ in terms)
                args.extend(terms)
            clauses.append('EXISTS(SELECT 1 FROM member m WHERE m.canonical_id=e.id '
                           'AND m.id IN (SELECT value FROM json_each(?))' + member_scope + ')')

        for dim, kind, values in [
            ('armor_slots', 'armor_slot', request.armor_slots),
            ('place_regions', 'place_region', request.place_regions),
        ]:
            if values and skip_dim != dim:
                clauses.append(facet_match(kind, values))

        if request.mod_diff != 'all' and skip_dim != 'mod_diff':
            diff_values = ['added', 'modified'] if request.mod_diff == 'changed' else [request.mod_diff]
            predicate = selected('f.value', diff_values)
            clauses.append("EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='mod_diff' AND " + predicate + ')')

        wep_branch_check = "NOT EXISTS(SELECT 1 FROM facet ft WHERE ft.entity_id=e.id AND ft.kind='type' AND ft.value IN ('weapon','shield','ammo'))"
        for dim, kind, values in [('weapon_types', 'weapon_type', request.weapon_types), ('effects', 'effect', request.effects)]:
            if skip_dim == dim:
                continue
            groups = [[v] for v in values] if kind == 'effect' and request.effect_match == 'all' else [values]
            for group in groups:
                if group:
                    clauses.append(f"({wep_branch_check} OR {facet_match(kind, group)})")

        if request.factions and skip_dim != 'factions':
            predicate = selected('f.value', request.factions)
            char_branch_check = "NOT EXISTS(SELECT 1 FROM facet ft WHERE ft.entity_id=e.id AND ft.kind='type' AND ft.value IN ('character','boss','creature','other_npc','npc'))"
            clauses.append(
                f"({char_branch_check} OR EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='faction' AND {predicate}))"
            )

        regions = request.regions if skip_dim != "regions" else []
        methods = request.acquisition_types if skip_dim != "acquisition_types" else []
        if regions or methods:
            if (self._guide_acquisitions or (self._corrected_exchanges and 'remembrance_exchange' in methods)
                    or (not self._corrected_quest_regions.isdisjoint(regions)
                        and (not methods or "quest_reward" in methods))
                    or ((not methods or not _REPAIRED_METHODS.isdisjoint(methods) or (regions and "merchant" in methods))
                        and active_repairs(self.repository) is not None)):
                matches = self._acquisition_matches(regions, methods)
                clauses.append('e.id IN (SELECT value FROM json_each(?))')
                args.append(json.dumps(sorted(matches)))
            else:
                acquisition = []
                if regions:
                    acquisition.append(selected('a.region', regions))
                if methods:
                    acquisition.append(selected('a.method', methods))
                clauses.append('EXISTS(SELECT 1 FROM acquisition a WHERE a.entity_id=e.id AND ' + ' AND '.join(acquisition) + ')')

        where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
        return where, args

    def _numeric_canonical_ids(self, request: CatalogQuery, numeric_ids: frozenset[str]) -> frozenset[str]:
        if request.scope == 'all':
            return frozenset(self._canonical_by_member[mid] for mid in numeric_ids if mid in self._canonical_by_member)
        want_dlc = 1 if request.scope == 'dlc' else 0
        return frozenset(
            self._canonical_by_member[mid]
            for mid in numeric_ids
            if mid in self._canonical_by_member and self._member_dlc.get(mid) == want_dlc
        )

    def _matching_canonical_ids(
        self,
        request: CatalogQuery,
        *,
        numeric_ids: frozenset[str] | None = None,
        skip_dim: str | None = None,
        base_canonical_ids: frozenset[str] | None = None,
    ) -> set[str]:
        # Fast C-set path when no text query is needed (covers both pure facet and numeric browsing!)
        if not request.query.strip():
            eff_base = base_canonical_ids
            if request.numeric_conditions:
                nids = self._numeric_ids(request) if numeric_ids is None else numeric_ids
                num_canon = self._numeric_canonical_ids(request, nids)
                eff_base = num_canon if eff_base is None else (eff_base & num_canon)
            return self._matching_canonical_ids_mem(
                request,
                skip_dim=skip_dim,
                base_canonical_ids=eff_base,
            )
        where, args = self._predicates(request, numeric_ids=numeric_ids, skip_dim=skip_dim)
        if not where:
            return set(base_canonical_ids) if base_canonical_ids is not None else set(self._all_entity_ids)
        conn, ctx = self._conn_context()
        with ctx:
            ids = {row[0] for row in conn.execute('SELECT id FROM entity e' + where, args)}
        if base_canonical_ids is not None:
            ids.intersection_update(base_canonical_ids)
        return ids

    def _matching_canonical_ids_mem(
        self,
        request: CatalogQuery,
        *,
        skip_dim: str | None = None,
        base_canonical_ids: frozenset[str] | None = None,
    ) -> set[str]:
        """Exact in-memory set-algebra equivalent of `_predicates` for facet/scope filtering."""
        if request.scope == 'dlc':
            cur = set(self._scope_dlc_ids if base_canonical_ids is None else (self._scope_dlc_ids & base_canonical_ids))
        elif request.scope == 'base':
            cur = set(self._scope_base_ids if base_canonical_ids is None else (self._scope_base_ids & base_canonical_ids))
        else:
            cur = set(self._all_entity_ids if base_canonical_ids is None else base_canonical_ids)

        if request.scope != 'all':
            cur.difference_update(self._scope_exclusions(request.scope))
        if request.illustrated:
            cur.intersection_update(self._illustrated)
        if request.guide_roles and skip_dim != 'guide_roles':
            roles = self._inv_facet.get('guide_role', {})
            cur.intersection_update(set().union(*(roles.get(role, ()) for role in request.guide_roles)))
        if request.exact_names:
            cur.intersection_update(self._named_articles(request.exact_names))
        types = () if skip_dim == 'types' else request.selected_types
        if types:
            type_buckets = self._inv_facet.get('type', {})
            allowed: set[str] = set()
            for t in types:
                allowed.update(type_buckets.get(t, ()))
                if t == 'npc':
                    allowed.update(type_buckets.get('other_npc', ()))
                    allowed.update(self._inv_facet.get('raw_type', {}).get('npc', ()))
            cur.intersection_update(allowed)
            if not cur:
                return cur

        if request.subcategories and skip_dim != 'subcategories':
            sub_buckets = self._inv_facet.get('subcategory', {})
            allowed = set()
            prefixes = tuple(v + '.' for v in request.subcategories)
            exact = set(request.subcategories)
            for val, bucket in sub_buckets.items():
                if val in exact or any(val.startswith(p) for p in prefixes):
                    allowed.update(bucket)
            cur.intersection_update(allowed)
            if not cur:
                return cur

        for dim, kind, values in (
            ('armor_slots', 'armor_slot', request.armor_slots),
            ('place_regions', 'place_region', request.place_regions),
        ):
            if values and skip_dim != dim:
                buckets = self._inv_facet.get(kind, {})
                allowed = set()
                for v in values:
                    allowed.update(buckets.get(v, ()))
                cur.intersection_update(allowed)
                if not cur:
                    return cur

        if request.mod_diff != 'all' and skip_dim != 'mod_diff':
            diff_values = ('added', 'modified') if request.mod_diff == 'changed' else (request.mod_diff,)
            buckets = self._inv_facet.get('mod_diff', {})
            allowed = set()
            for v in diff_values:
                allowed.update(buckets.get(v, ()))
            cur.intersection_update(allowed)
            if not cur:
                return cur

        for dim, kind, values in (
            ('weapon_types', 'weapon_type', request.weapon_types),
            ('effects', 'effect', request.effects),
        ):
            if not values or skip_dim == dim:
                continue
            buckets = self._inv_facet.get(kind, {})
            groups = [[v] for v in values] if kind == 'effect' and request.effect_match == 'all' else [values]
            for group in groups:
                matched_wep: set[str] = set()
                for v in group:
                    matched_wep.update(buckets.get(v, ()))
                # Weapon-specific facets apply to weapon-branch entities; non-weapon entities pass through.
                cur.difference_update((cur & self._weapon_branch_ids) - matched_wep)
                if not cur:
                    return cur

        if request.factions and skip_dim != 'factions':
            buckets = self._inv_facet.get('faction', {})
            matched_char: set[str] = set()
            for v in request.factions:
                matched_char.update(buckets.get(v, ()))
            cur.difference_update((cur & self._character_branch_ids) - matched_char)
            if not cur:
                return cur

        regs = () if skip_dim == 'regions' else tuple(request.regions)
        mets = () if skip_dim == 'acquisition_types' else tuple(request.acquisition_types)
        if regs or mets:
            cur.intersection_update(self._acquisition_matches(regs, mets))
        return cur

    def _move_pickups(
        self, updates: Mapping[str, dict[str, Any]], withheld: Collection[tuple[str, str]],
        flat: dict[str, frozenset[str]],
        paired: dict[str, dict[str, frozenset[str]]], *, by_region: bool,
    ) -> None:
        by_owner: dict[tuple[str, str], list[str | None]] = defaultdict(list)
        for member, region in withheld:
            owner = self.article_for_member(member)
            if owner:
                by_owner[owner, REGION_ALIASES.get(region, region)].append(None)
        for key, row in updates.items():
            method = row.get("acquisition_type")
            if (row.get("build_id") != self.build_id or row.get("acquisition_id") != key
                    or method not in _CORRECTED_PICKUP_METHODS or not acquisition_evidence(row)):
                continue
            owner = self.article_for_member(row.get("entity_id", ""))
            if owner:
                region = row.get("region")
                by_owner[owner, REGION_ALIASES.get(region, region) or ""].append(method)

        # Batch changes by bucket so many rows of one article still contribute a single hit.
        changes: dict[tuple[str, str | None], set[str]] = defaultdict(set)
        moved: Counter[str] = Counter()
        for (owner, region), methods in by_owner.items():
            count = self._pickup_counts[owner, region]
            if len(methods) > count:
                continue
            if region:
                if len(methods) == count:
                    changes["pickup", region].add(owner)
                for method in methods:
                    if method:
                        changes[method, region].add(owner)
            if not by_region:
                moved[owner] += len(methods)
                for method in methods:
                    if method:
                        changes[method, None].add(owner)
        for owner, count in moved.items():
            if count == self._pickup_counts[owner, None]:
                changes["pickup", None].add(owner)

        for (method, region), owners in changes.items():
            if region is None:
                index, key = flat, method
            else:
                first, key = (region, method) if by_region else (method, region)
                index = paired[first] = paired.get(first, {}).copy()
            current = index.get(key, frozenset())
            index[key] = current - owners if method == "pickup" else current | owners

    def _acquisition_buckets(self, *, by_region: bool) -> _AcquisitionBuckets:
        flat, paired = ((self._inv_acq_region, self._inv_acq_by_region) if by_region
                        else (self._inv_acq_method, self._inv_acq_by_method))
        plan = active_repairs(self.repository)
        if plan is None:
            return flat, paired
        revision = repair_revision(self.repository)
        # Corrections are bound to source members. A partial view can neither
        # use the original corrected buckets nor replace them for later reads.
        cacheable = self._full_inventory()
        if cacheable:
            with self._cache_lock:
                cached = self._repaired_acquisitions.get(by_region)
                if cached is not None and cached[0] == revision:
                    return cached[1]

        # Each direction keeps one read-only view per current revision.
        flat, paired = flat.copy(), paired.copy()
        if plan.method_updates or plan.withheld_pickups:
            self._move_pickups(plan.method_updates, plan.withheld_pickups.values(), flat, paired, by_region=by_region)
        # Withholding a method alone leaves its region intact. Count only fully excluded pickup rows.
        withdrawn: Counter[tuple[str, str]] = Counter()
        if by_region:
            for key in plan.withheld_pickups.keys() & plan.excluded:
                member, region = plan.withheld_pickups[key]
                if region and (owner := self.article_for_member(member)):
                    withdrawn[owner, REGION_ALIASES.get(region, region)] += 1
        # The reviewed shops retain their method elsewhere. A different method can still support the region.
        for member, region in plan.removed_merchant_regions:
            owner = self.article_for_member(member)
            if owner is None or self._listed_members(owner) != (member,):
                continue
            region = REGION_ALIASES.get(region, region)
            first, second = (region, "merchant") if by_region else ("merchant", region)
            links = paired.get(first, {})
            if owner not in links.get(second, ()):
                continue
            paired[first] = {**links, second: links[second] - {owner}}
            if by_region:
                withdrawn.setdefault((owner, region), 0)
        for (owner, region), count in withdrawn.items():
            if (count == self._pickup_counts[owner, region] and (owner, region) not in self._untyped_regions
                    and not any(owner in members for members in paired[region].values())):
                flat[region] = flat[region] - {owner}
        # Add only supported destinations. Unlocated menus still count towards the merchant method.
        for key, row in (plan.by_id | plan.merchant_updates).items():
            region, method = row.get("region"), row.get("acquisition_type")
            expected = "merchant" if key in plan.merchant_updates else "boss_reward"
            if (row.get("build_id") != self.build_id or row.get("acquisition_id") != key
                    or method != expected or not region or not acquisition_evidence(row)):
                continue
            owner = self.article_for_member(row.get("entity_id", ""))
            if owner is None:
                continue
            region = REGION_ALIASES.get(region, region)
            first, second = (region, method) if by_region else (method, region)
            flat[first] = flat.get(first, frozenset()) | {owner}
            links = paired.get(first, {})
            paired[first] = {**links, second: links.get(second, frozenset()) | {owner}}
        result = (flat, paired)
        if cacheable:
            with self._cache_lock:
                self._repaired_acquisitions[by_region] = revision, result
        return result

    def _acquisition_matches(self, regions: Collection[str], methods: Collection[str]) -> set[str]:
        index, paired = self._acquisition_buckets(by_region=bool(regions))
        if regions and methods:
            return set().union(*(paired.get(region, {}).get(method, ()) for region in regions for method in methods))
        return set().union(*(index.get(key, ()) for key in regions or methods))

    def _facet_cache_key(self, request: CatalogQuery, base_canonical_ids: frozenset[str] | None) -> str | None:
        if base_canonical_ids is not None or (request.numeric_conditions and (
                self._public_reader is not None or getattr(self.repository, "public_only", False))):
            return None
        payload = request.model_dump(exclude={'offset', 'limit', 'sort'})
        if revision := repair_revision(self.repository):
            payload['acquisition_repairs'] = revision
        return json.dumps(payload, sort_keys=True, separators=(',', ':'))

    def _aggregate_dim_from_ids(
        self,
        entity_ids: set[str],
        kind: str,
        *,
        selected_values: list[str] | tuple[str, ...] = (),
        label_map: dict[str, str] | None = None,
        subcategory_labels: bool = False,
    ) -> list[dict[str, Any]]:
        buckets = self._inv_facet.get(kind, {})
        selected_set = set(selected_values)
        items: list[dict[str, Any]] = []
        all_keys = sorted(buckets.keys() | selected_set) if selected_set else buckets.keys()
        for val in all_keys:
            bucket = buckets.get(val)
            cnt = len(entity_ids.intersection(bucket)) if (bucket and entity_ids) else 0
            if cnt == 0 and val not in selected_set:
                continue
            entry: dict[str, Any] = {'value': val, 'count': cnt}
            if label_map is not None:
                entry['label'] = label_map.get(val, val)
            elif subcategory_labels:
                entry['label'] = ITEM_CATEGORY_LABELS.get(val.removeprefix('items.'), val)
            items.append(entry)
        return items

    def _aggregate_acquisition_dim(
        self,
        entity_ids: set[str],
        *,
        target: Literal['region', 'method'],
        constrained_methods: set[str] | None = None,
        constrained_regions: set[str] | None = None,
        selected_values: list[str] | tuple[str, ...] = (),
    ) -> list[dict[str, Any]]:
        selected_set = set(selected_values)
        items: list[dict[str, Any]] = []
        buckets, paired = self._acquisition_buckets(by_region=target == 'region')
        if target == 'region':
            if not constrained_methods:
                keys = sorted(buckets.keys() | selected_set) if selected_set else buckets.keys()
                for val in keys:
                    bucket = buckets.get(val)
                    cnt = len(entity_ids.intersection(bucket)) if (bucket and entity_ids) else 0
                    if cnt > 0 or val in selected_set:
                        items.append({'value': val, 'count': cnt})
            else:
                # Union of matching method buckets per region (same-route constraint)
                keys = sorted(paired.keys() | selected_set)
                for reg in keys:
                    m_map = paired.get(reg)
                    cnt = 0
                    if m_map and entity_ids:
                        if len(constrained_methods) == 1:
                            only_m = next(iter(constrained_methods))
                            b = m_map.get(only_m)
                            cnt = len(entity_ids.intersection(b)) if b else 0
                        else:
                            matched: set[str] = set()
                            for m in constrained_methods:
                                b = m_map.get(m)
                                if b:
                                    matched.update(entity_ids.intersection(b))
                            cnt = len(matched)
                    if cnt > 0 or reg in selected_set:
                        items.append({'value': reg, 'count': cnt})
        else:
            if not constrained_regions:
                keys = sorted(buckets.keys() | selected_set) if selected_set else buckets.keys()
                for val in keys:
                    bucket = buckets.get(val)
                    cnt = len(entity_ids.intersection(bucket)) if (bucket and entity_ids) else 0
                    if cnt > 0 or val in selected_set:
                        items.append({'value': val, 'count': cnt})
            else:
                keys = sorted(paired.keys() | selected_set)
                for met in keys:
                    r_map = paired.get(met)
                    cnt = 0
                    if r_map and entity_ids:
                        if len(constrained_regions) == 1:
                            only_r = next(iter(constrained_regions))
                            b = r_map.get(only_r)
                            cnt = len(entity_ids.intersection(b)) if b else 0
                        else:
                            matched = set()
                            for r in constrained_regions:
                                b = r_map.get(r)
                                if b:
                                    matched.update(entity_ids.intersection(b))
                            cnt = len(matched)
                    if cnt > 0 or met in selected_set:
                        items.append({'value': met, 'count': cnt})
        return items

    def _compute_facets(
        self,
        request: CatalogQuery,
        *,
        numeric_ids: frozenset[str] | None = None,
        base_canonical_ids: frozenset[str] | None = None,
        current_ids: set[str] | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        cache_key = self._facet_cache_key(request, base_canonical_ids)
        if cache_key is not None:
            with self._cache_lock:
                cached = self._facet_cache.get(cache_key)
                if cached is not None:
                    self._facet_cache.move_to_end(cache_key)
                    return {k: [dict(opt) for opt in opts] for k, opts in cached.items()}

        if current_ids is None:
            current_ids = self._matching_canonical_ids(
                request,
                numeric_ids=numeric_ids,
                base_canonical_ids=base_canonical_ids,
            )

        def ids_without(dim: str, is_active: bool) -> set[str]:
            if not is_active:
                return current_ids
            # Recompute numeric_ids only when skipping effects with an equipment matcher
            alt_numeric = numeric_ids
            if dim == 'effects' and request.numeric_conditions and callable(getattr(self.repository, 'matching_equipment_configurations', None)):
                alt_numeric = self._numeric_ids(request.model_copy(update={'effects': []}))
            return self._matching_canonical_ids(
                request,
                numeric_ids=alt_numeric,
                skip_dim=dim,
                base_canonical_ids=base_canonical_ids,
            )

        # Types: strip explicit/implicit type selection so users can switch/combine categories
        type_active = bool(request.selected_types)
        type_ids = ids_without('types', type_active)
        selected_types_for_display = [t for t in request.types if t != 'npc']
        types_facet = self._aggregate_dim_from_ids(type_ids, 'type', selected_values=selected_types_for_display)

        # Weapon types (multi-select OR -> strip own predicate)
        wt_ids = ids_without('weapon_types', bool(request.weapon_types))
        weapon_types_facet = self._aggregate_dim_from_ids(wt_ids, 'weapon_type', selected_values=request.weapon_types)

        # Effects: OR strips self; ALL keeps self so every option reflects exact intersection count
        if request.effect_match == 'all':
            eff_ids = current_ids
        else:
            eff_ids = ids_without('effects', bool(request.effects))
        effects_facet = self._aggregate_dim_from_ids(eff_ids, 'effect', selected_values=request.effects)

        # Acquisitions: same-row (same-route) constraint between regions and acquisition_types
        reg_ids = ids_without('regions', bool(request.regions))
        regions_facet = self._aggregate_acquisition_dim(
            reg_ids,
            target='region',
            constrained_methods=set(request.acquisition_types) if request.acquisition_types else None,
            selected_values=request.regions,
        )
        acq_ids = ids_without('acquisition_types', bool(request.acquisition_types))
        acq_types_facet = self._aggregate_acquisition_dim(
            acq_ids,
            target='method',
            constrained_regions=set(request.regions) if request.regions else None,
            selected_values=request.acquisition_types,
        )

        # Remaining facet dimensions (multi-select OR -> strip own predicate)
        factions_facet = self._aggregate_dim_from_ids(
            ids_without('factions', bool(request.factions)),
            'faction',
            selected_values=request.factions,
            label_map=self.faction_labels,
        )
        subcategories_facet = self._aggregate_dim_from_ids(
            ids_without('subcategories', bool(request.subcategories)),
            'subcategory',
            selected_values=request.subcategories,
            subcategory_labels=True,
        )
        armor_slots_facet = self._aggregate_dim_from_ids(
            ids_without('armor_slots', bool(request.armor_slots)),
            'armor_slot',
            selected_values=request.armor_slots,
        )
        place_regions_facet = self._aggregate_dim_from_ids(
            ids_without('place_regions', bool(request.place_regions)),
            'place_region',
            selected_values=request.place_regions,
            label_map=self.region_labels,
        )
        mod_diff_selected = (
            [request.mod_diff]
            if request.mod_diff not in ('all', 'changed')
            else []
        )
        mod_diff_facet = self._aggregate_dim_from_ids(
            ids_without('mod_diff', request.mod_diff != 'all'),
            'mod_diff',
            selected_values=mod_diff_selected,
        )

        facets = {
            'types': types_facet,
            'weapon_types': weapon_types_facet,
            'effects': effects_facet,
            'regions': regions_facet,
            'acquisition_types': acq_types_facet,
            'factions': factions_facet,
            'subcategories': subcategories_facet,
            'armor_slots': armor_slots_facet,
            'place_regions': place_regions_facet,
            'mod_diff': mod_diff_facet,
        }
        if self._inv_facet.get("guide_role"):
            facets["guide_roles"] = self._aggregate_dim_from_ids(
                ids_without("guide_roles", bool(request.guide_roles)), "guide_role",
                selected_values=request.guide_roles, label_map=_GUIDE_ROLE_LABELS,
            )

        if cache_key is not None:
            with self._cache_lock:
                self._facet_cache[cache_key] = facets
                self._facet_cache.move_to_end(cache_key)
                while len(self._facet_cache) > _FACET_CACHE_MAX:
                    self._facet_cache.popitem(last=False)
            return {k: [dict(opt) for opt in opts] for k, opts in facets.items()}
        return facets

    def facets_for_query(
        self,
        request: CatalogQuery,
        *,
        base_entity_ids: frozenset[str],
    ) -> dict[str, list[dict[str, Any]]]:
        """Compute dynamic facets restricted to a set of strong-matched search entity IDs."""
        facets, _ = self.facets_and_matches(request, base_entity_ids=base_entity_ids)
        return facets

    def facets_and_matches(
        self, request: CatalogQuery, *, base_entity_ids: frozenset[str],
    ) -> tuple[dict[str, list[dict[str, Any]]], set[str]]:
        """Return both relaxed facet counts and the articles matching every active filter."""
        canonical_base = frozenset(
            owner for eid in base_entity_ids if (owner := self.article_for_member(eid)) is not None
        )
        if request.name_only and request.query.strip():
            canonical_base = canonical_base.intersection(self._name_matches(request.query))
        numeric_ids = self._numeric_ids(request) if request.numeric_conditions else None
        selected = request.model_copy(update={'query': ''})
        current = self._matching_canonical_ids(selected, numeric_ids=numeric_ids, base_canonical_ids=canonical_base)
        facets = self._compute_facets(
            selected, numeric_ids=numeric_ids, base_canonical_ids=canonical_base, current_ids=current,
        )
        return facets, current

    def eligible_entity_ids(self, request: CatalogQuery) -> frozenset[str]:
        """Resolve the entire selected range, without a page or Top-K budget."""
        numeric_ids = self._numeric_ids(request) if request.numeric_conditions else None
        where, args = self._predicates(
            request if request.require_all_terms or request.name_only else request.model_copy(update={"query": ""}),
            numeric_ids=numeric_ids,
        )
        conn, ctx = self._conn_context()
        if not where and not request.require_all_terms and not request.numeric_conditions and self._full_inventory():
            return frozenset(self._canonical_by_member)
        if request.numeric_conditions or request.require_all_terms:
            member_checks: list[str] = []
            if request.numeric_conditions:
                member_checks.append('m.id IN (SELECT value FROM json_each(?))')
                args.append(json.dumps(sorted(numeric_ids)))
            if request.require_all_terms:
                terms = normalize_query(request.query).split()
                member_checks.extend('instr(m.text,?)>0' for _ in terms)
                args.extend(terms)
            if request.scope != 'all':
                member_checks.append('m.dlc=?')
                args.append(1 if request.scope == 'dlc' else 0)
            suffix = (' AND ' if where else ' WHERE ') + ' AND '.join(member_checks) if member_checks else ''
            with ctx:
                rows = conn.execute(
                    'SELECT m.id, m.canonical_id FROM member m JOIN entity e ON e.id=m.canonical_id' + where + suffix, args,
                )
                return frozenset(mid for mid, owner in rows if self.article_for_member(mid) == owner)
        with ctx:
            rows = conn.execute('SELECT id FROM entity e' + where, args).fetchall()
        return frozenset(member for row in rows for member in self._listed_members(row['id']))

    def names_for_browse(self, sort: str) -> Iterator[dict[str, Any]]:
        """Read only catalogue identities, without gallery priority or private search fields."""
        if self._closed:
            return
        for row in self._orders["name_asc" if sort == "default" else sort]:
            eid = row["id"]
            if not self._listed_members(eid):
                continue
            yield {
                "id": eid, "name": row["name"], "type": row["type"], "dlc": row["dlc"],
                "name_en": self.article_names_en[eid], "types": list(self.article_types[eid]),
            }

    def nearby_articles(self, article: str, request: CatalogQuery) -> Iterator[dict[str, Any]]:
        """Alternate next and previous matches in name order, independent of gallery paging."""
        if self._closed or not self._listed_members(article):
            return
        matches = self._matching_canonical_ids(request)
        if article not in matches or len(matches) < 2:
            return
        rows = self._sorted_rows
        index = bisect_left(rows, (self.article_names[article], article), key=lambda row: (row["name"], row["id"]))
        if index == len(rows) or rows[index]["id"] != article:
            return

        def walk(indices: range) -> Iterator[dict[str, Any]]:
            for i in indices:
                row = rows[i]
                if row["id"] in matches and self._listed_members(row["id"]):
                    yield {**row, "name_en": self.article_names_en.get(row["id"])}

        after = walk(range(index + 1, len(rows)))
        before = walk(range(index - 1, -1, -1))
        for pair in zip_longest(after, before):
            for item in pair:
                if item is not None:
                    yield item

    def browse(
        self, request: CatalogQuery, *, title_ids: frozenset[str] | None = None, public_places: bool = False,
    ) -> dict[str, Any]:
        numeric_ids = self._numeric_ids(request) if request.numeric_conditions else None
        matches: dict[str, str | None] = {}
        base_ids = None
        if public_places and self._place_titles and title_ids is None and request.query.strip() and not request.name_only:
            if request.require_all_terms:
                # A separately released reader may search approved non-location text.
                places = self._matching_place_titles(request.query, all_terms=True)
                base_ids = self._all_entity_ids.difference(self._place_titles).union(places)
            else:
                title_ids = self._public_browse_ids(request.query)
        if title_ids is not None or (request.name_only and request.query.strip()):
            if title_ids is None:
                matches = self._name_matches(request.query, public_places=public_places)
                base_ids = frozenset(matches)
            else:
                base_ids = self._all_entity_ids & title_ids
            request = request.model_copy(update={"query": "", "require_all_terms": False})
        inventory = self._listed_articles()
        if inventory is not self._all_entity_ids:
            # Limit all relaxed dimensions too. A scoped query bypasses the
            # full-projection cache until the original membership is restored.
            base_ids = inventory if base_ids is None else base_ids & inventory
        all_id_set = self._matching_canonical_ids(request, numeric_ids=numeric_ids, base_canonical_ids=base_ids)
        total = len(all_id_set)
        order = self._orders[request.sort]
        end = request.offset + request.limit
        if total == len(order):
            rows = order[request.offset:end]
        else:
            matched = (row for row in order if row["id"] in all_id_set)
            rows = list(islice(matched, request.offset, end)) if request.offset < total else []
        facets = self._compute_facets(
            request,
            numeric_ids=numeric_ids,
            current_ids=all_id_set,
            base_canonical_ids=base_ids,
        )
        type_unfiltered_total: int | None = None
        if request.selected_types:
            type_buckets = self._inv_facet.get('type', {})
            allowed_type_ids: set[str] = set()
            for t in request.selected_types:
                allowed_type_ids.update(type_buckets.get(t, ()))
                if t == 'npc':
                    allowed_type_ids.update(type_buckets.get('other_npc', ()))
                    allowed_type_ids.update(self._inv_facet.get('raw_type', {}).get('npc', ()))
            type_unfiltered_total = len(allowed_type_ids & inventory)
        type_counts = self._type_counts
        category_counts = self._category_counts
        if inventory is not self._all_entity_ids:
            # Inventory counts ignore the query and page, but exclude unlisted
            # articles. An article carrying two roles counts once per category.
            buckets = self._inv_facet.get("type", {})
            type_counts = {kind: len(ids & inventory) for kind, ids in buckets.items() if not ids.isdisjoint(inventory)}
            category_counts = {"all": len(inventory)}
            for key, kinds in _CATALOG_CATEGORIES.items():
                category_counts[key] = len(inventory.intersection(set().union(*(buckets.get(k, ()) for k in kinds))))
        mod_diff_applicable = any(
            opt.get('value') in {'added', 'modified', 'unchanged'} and opt.get('count', 0) > 0
            for opt in facets.get('mod_diff', ())
        )
        return {
            'build_id': self.build_id,
            'total': total,
            'offset': request.offset,
            'limit': request.limit,
            'type_unfiltered_total': type_unfiltered_total,
            'category_counts': dict(category_counts),
            'illustrated': len(self._illustrated & inventory),
            'type_counts': dict(type_counts),
            'mod_diff_applicable': mod_diff_applicable,
            'items': [
                {
                    **r,
                    'name_en': self.article_names_en[r['id']],
                    'types': self.article_types[r['id']],
                    **({"matched_name": variant} if (variant := matches.get(r["id"])) else {}),
                    **(
                        {
                            'disambiguation_hint': self.article_disambiguation[r['id']].get('zh'),
                            'disambiguation_hint_en': self.article_disambiguation[r['id']].get('en'),
                        }
                        if r['id'] in self.article_disambiguation and not (public_places and r['id'] in self._place_titles)
                        else {}
                    ),
                    **({'mod_diff': self.mod_diff_statuses[r['id']]} if r['id'] in self.mod_diff_statuses else {}),
                }
                for r in rows
            ],
            'facets': facets,
            'numeric_fields': {
                kind: [field for field in STAT_FIELDS if field in fields]
                for kind, fields in self.numeric_fields.items()
            },
            'category_labels': {'items.' + key: value for key, value in ITEM_CATEGORY_LABELS.items()},
        }

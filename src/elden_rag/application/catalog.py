"""Complete entity browsing, independent of ranked retrieval and its Top-K budget.

The immutable repository is projected once into indexed, read-only SQLite tables.
No proprietary source is opened beyond the repository selected by the caller.
"""
from __future__ import annotations

from collections import Counter, OrderedDict, defaultdict
from contextlib import closing, nullcontext
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
from threading import RLock
from typing import Any, Literal
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field

from elden_rag.application.catalog_binding import matches_catalog_binding
from elden_rag.application.catalog_conditions import NumericCondition, STAT_FIELDS, numeric_sql, scalar
from elden_rag.application.mechanic_presentation import player_mechanic_text
from elden_rag.application.location_disambiguation import (
    build_location_disambiguation,
    clean_location_name,
    load_repository_geography_map,
)
from elden_rag.domain.item_categories import ITEM_CATEGORY_LABELS, item_category
from elden_rag.retrieval.acquisition_language import canonical_catalog_regions
from elden_rag.retrieval.base import normalize_query
from elden_rag.retrieval.conditions import FIELD_LABELS, NumericPredicate

REGION_ALIASES = {
    'Liurnia of the Lakes': 'Liurnia', '湖之利耶尼亚': 'Liurnia',
    'Altus Plateau': 'Altus', 'Weeping Peninsula': 'Weeping',
    'Gravesite Plain': 'Gravesite', '王城罗德尔': 'Leyndell',
    'Crumbling Farum Azula': 'Farum Azula', '逐渐崩毁的法姆·亚兹拉': 'Farum Azula',
    '逐渐崩毁的法姆亚兹拉': 'Farum Azula',
}

_PROJECTION_FIELDS = (
    'faction_labels', 'region_labels', 'article_links', 'article_names',
    'article_names_en', 'article_disambiguation', 'member_ids', 'article_types', 'equipment_hints',
    'numeric_fields', 'mod_diff_statuses', 'npc_classification_evidence',
)

_FACET_CACHE_MAX = 256
_PROJECTION_VERSION = 3

_WEAPON_BRANCH_TYPES = ('weapon', 'shield', 'ammo')
_CHARACTER_BRANCH_TYPES = ('character', 'boss', 'creature', 'other_npc', 'npc')


def _projection_rules() -> str:
    # These files define the persisted catalog's columns, categorization and
    # numeric projection. A changed rule must never reuse an older catalog.
    paths = (
        Path(__file__),
        Path(__file__).with_name('catalog_conditions.py'),
        Path(__file__).with_name('location_disambiguation.py'),
        Path(__file__).with_name('mechanic_presentation.py'),
        Path(__file__).parents[1] / 'domain/item_categories.py',
    )
    return hashlib.sha256(''.join(path.read_text(encoding='utf-8') for path in paths).encode('utf-8')).hexdigest()


def _classify_npc_display_type(
    member: dict[str, Any],
    *,
    reviews: dict[str, dict[str, Any]],
    faction_entity_ids: set[str],
    group_explicit_types: set[str],
) -> tuple[str, str | None]:
    """Resolve canonical display_type for an entity while preserving source type semantics.

    Entities whose source type is `npc` are never guessed as `boss` without explicit
    evidence; unverified `npc` rows are categorized as `other_npc`.
    """
    raw_type = str(member.get('entity_type') or '')
    sub = str(member.get('subcategory') or '').strip().casefold()
    if raw_type != 'npc':
        return ('ammo' if sub in {'arrow', 'bolt'} else raw_type), None

    eid = str(member['entity_id'])
    rev = reviews.get(eid) or {}
    rev_cls = str(rev.get('classification') or '').strip().casefold()
    if rev_cls == 'boss':
        return 'boss', 'character_directory_review:boss'
    if rev_cls in {'character', 'merchant', 'npc_character', 'friendly_npc', 'lore_identity'}:
        return 'character', f'character_directory_review:{rev_cls}'
    if rev_cls in {'creature', 'enemy', 'mob'}:
        return 'creature', f'character_directory_review:{rev_cls}'

    if sub == 'boss':
        return 'boss', 'subcategory:boss'
    if sub in {'character', 'merchant', 'friendly_npc', 'lore_identity'}:
        return 'character', f'subcategory:{sub}'
    if sub in {'creature', 'enemy'}:
        return 'creature', f'subcategory:{sub}'

    if eid in faction_entity_ids:
        return 'character', 'faction_membership'

    for explicit in ('character', 'boss', 'creature'):
        if explicit in group_explicit_types:
            return explicit, f'identity_group_member:{explicit}'

    return 'other_npc', 'no_sufficient_classification_evidence'


class CatalogFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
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
    types: list[str] = Field(default_factory=list, max_length=20)
    scope: Literal["all", "base", "dlc"] = "all"
    offset: int = Field(default=0, ge=0, le=1000000)
    limit: int = Field(default=30, ge=1, le=100)
    require_all_terms: bool = False

    @property
    def selected_types(self) -> tuple[str, ...]:
        if self.types:
            return tuple(self.types)
        if self.weapon_types or self.effects:
            return ("weapon",)
        if self.factions:
            return ("character", "boss", "creature", "other_npc")
        return ()


class CatalogService:
    def __init__(self, repository: Any, *, use_prepared: bool = True) -> None:
        self.repository = repository
        self.build_id = repository.build_id
        self.lock = RLock()
        self._cache_lock = RLock()
        self._conn_lock = RLock()
        self._facet_cache: OrderedDict[str, dict[str, list[dict[str, Any]]]] = OrderedDict()
        self._numeric_cache: OrderedDict[str, frozenset[str]] = OrderedDict()
        self._thread_local = threading.local()
        self._thread_conns: list[sqlite3.Connection] = []
        self._db_uri: str | None = None
        self.prepared = False
        self._inv_facet: dict[str, dict[str, frozenset[str]]] = {}
        self._inv_acq_region: dict[str, frozenset[str]] = {}
        self._inv_acq_method: dict[str, frozenset[str]] = {}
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

        if use_prepared and self._open_prepared():
            self._load_memory_facet_index()
            return

        self.faction_labels: dict[str, str] = {}
        self.region_labels: dict[str, str] = {}
        self.npc_classification_evidence: dict[str, str] = {}
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE entity(id TEXT PRIMARY KEY, name TEXT, type TEXT, dlc INTEGER, names TEXT, scope_flags INTEGER);
            CREATE TABLE facet(entity_id TEXT, kind TEXT, value TEXT, PRIMARY KEY(entity_id,kind,value));
            CREATE TABLE acquisition(entity_id TEXT, region TEXT, method TEXT);
            CREATE TABLE numeric_row(entity_id TEXT, context TEXT, payload TEXT);
            CREATE TABLE member(id TEXT PRIMARY KEY, canonical_id TEXT, type TEXT, dlc INTEGER, text TEXT);
        """)
        entities = list(getattr(repository, 'iter_catalog_entities', repository.iter_entities)())
        aliases_by_entity: dict[str, list[str]] = {}
        alias_reader = getattr(repository, 'iter_alias_records', None)
        if alias_reader:
            for alias in sorted(alias_reader(), key=lambda row: (
                row['entity_id'], {'name_zh': 0, 'name_en': 1}.get(row['alias_type'], 2),
                row['alias_type'], row['alias_id'],
            )):
                aliases_by_entity.setdefault(alias['entity_id'], []).append(str(alias.get('alias') or ''))
        ids = {e['entity_id'] for e in entities}
        public_only = bool(getattr(repository, 'public_only', False))

        # Collect verified NPC classification evidence without guessing bosses.
        reviews: dict[str, dict[str, Any]] = {}
        rev_reader = getattr(repository, 'character_directory_reviews', None)
        if callable(rev_reader):
            reviews.update(rev_reader() or {})
        overlay_roles = getattr(repository, 'overlay_npc_roles', None)
        if overlay_roles and not public_only:
            by_id = {e['entity_id']: e for e in entities}
            for entity_id, role, identity, primary in overlay_roles():
                reviews.setdefault(entity_id, {'classification': role})
                entity = by_id.get(entity_id)
                if identity and entity and not entity.get('identity_id'):
                    # Keep distinct forms and roles separate even within a shared lore identity.
                    entity['identity_id'] = f"er:identity:entry:overlay:npc:{identity}:{role}:{entity['name_zh']}"
                    entity['identity_primary'] = primary
        faction_rows: list[dict[str, Any]] = []
        faction_entity_ids: set[str] = set()
        faction_reader = getattr(repository, 'iter_character_factions', None)
        if faction_reader and not public_only:
            for row in faction_reader():
                if row['entity_id'] in ids:
                    faction_rows.append(row)
                    faction_entity_ids.add(row['entity_id'])
        groups: dict[str, list[dict]] = {}
        for e in entities:
            groups.setdefault(e.get('identity_id') or e['entity_id'], []).append(e)
        canonical_ids: dict[str, str] = {}
        self.article_links: dict[str, str] = {}
        self.article_names: dict[str, str] = {}
        self.article_names_en: dict[str, str | None] = {}
        self.article_disambiguation: dict[str, dict[str, str]] = {}
        self.member_ids: dict[str, tuple[str, ...]] = {}
        self.article_types: dict[str, list[str]] = {}
        self.equipment_hints: dict[str, dict] = {}
        self.mod_diff_statuses: dict[str, str] = {}

        # Pre-compute evidence-backed location name sanitization & disambiguation hints
        geo_map = {} if public_only else load_repository_geography_map(repository)
        loc_clean_names, loc_hints = build_location_disambiguation(entities, geo_map)
        self.article_disambiguation.update(loc_hints)

        for members in groups.values():
            id_parts = str(members[0].get('identity_id') or '').split(':')
            npc_display = (len(id_parts) >= 6 and id_parts[:3] == ['er', 'identity', 'entry']
                           and id_parts[3] != 'eldenring' and id_parts[4] == 'npc')
            e = min(members, key=lambda row: ((not row.get('identity_primary'), row['entity_id']) if npc_display else
                                              (row['entity_type'] != 'character', not row.get('identity_primary'), row['entity_id'])))
            self.member_ids[e['entity_id']] = tuple(row['entity_id'] for row in members)
            raw_display_zh = e.get('name_zh')
            if e.get('entity_type') == 'location':
                display_zh = loc_clean_names.get(e['entity_id']) or clean_location_name(raw_display_zh, e.get('name_en'))
            elif e.get('entity_type') == 'mechanic':
                display_zh = player_mechanic_text(raw_display_zh)
            else:
                display_zh = raw_display_zh
            self.article_names[e['entity_id']] = display_zh or e.get('name_en') or e['entity_id']
            self.article_names_en[e['entity_id']] = e.get('name_en')
            if str(e.get('identity_id') or '').startswith('er:identity:entry:'):
                for member in members:
                    self.article_links[member['entity_id']] = e['entity_id']

            group_explicit = {
                str(row['entity_type']) for row in members if row.get('entity_type') in {'character', 'boss', 'creature'}
            }
            display_types_set: set[str] = set()
            raw_types_set: set[str] = set()
            primary_display_type = ''
            for row in members:
                raw_t = str(row.get('entity_type') or '')
                raw_types_set.add(raw_t)
                disp_t, ev = _classify_npc_display_type(
                    row,
                    reviews=reviews,
                    faction_entity_ids=faction_entity_ids,
                    group_explicit_types=group_explicit,
                )
                display_types_set.add(disp_t)
                if ev:
                    self.npc_classification_evidence[e['entity_id']] = ev
                if row['entity_id'] == e['entity_id']:
                    primary_display_type = disp_t

            categories = sorted(display_types_set)
            category = primary_display_type or (categories[0] if categories else str(e['entity_type']))
            self.article_types[e['entity_id']] = categories
            names: list[str] = []
            flags = 0
            for member in members:
                canonical_ids[member['entity_id']] = e['entity_id']
                names.extend([member.get('name_zh') or '', member.get('name_en') or ''])
                if alias_reader:
                    names.extend(aliases_by_entity.get(member['entity_id'], ()))
                else:
                    aliases = repository.aliases_for_entity(member['entity_id']) if hasattr(repository, 'aliases_for_entity') else ()
                    aliases_by_entity[member['entity_id']] = [str(a.get('alias') or a.get('alias_text') or '') for a in aliases]
                    names.extend(aliases_by_entity[member['entity_id']])
                flags |= 0 if member.get('is_dlc') is None else 2 if member.get('is_dlc') else 1
                member_names = [member.get('name_zh') or '', member.get('name_en') or '',
                                *aliases_by_entity.get(member['entity_id'], ())]
                description = member.get('description')
                if 'description' not in member and hasattr(repository, 'get_entity'):
                    full = repository.get_entity(member['entity_id'])
                    description = (full or {}).get('description')
                self.db.execute('INSERT INTO member VALUES(?,?,?,?,?)', (
                    member['entity_id'], e['entity_id'], member['entity_type'], member.get('is_dlc'),
                    normalize_query('\n'.join([*member_names, description or ''])),
                ))
                subcategory = item_category({**member, 'description': description}) or member.get('subcategory')
                if subcategory:
                    self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)',
                                    (e['entity_id'], 'subcategory', subcategory))
            hint_entry = self.article_disambiguation.get(e['entity_id'])
            if hint_entry:
                names.extend([hint_entry.get('zh') or '', hint_entry.get('en') or ''])
            self.db.execute('INSERT INTO entity VALUES(?,?,?,?,?,?)', (
                e['entity_id'], self.article_names[e['entity_id']],
                category, e.get('is_dlc'), '\n'.join(names).casefold(), flags,
            ))
            for value in categories:
                self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)', (e['entity_id'], 'type', value))
            for raw_t in sorted(raw_types_set):
                self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)', (e['entity_id'], 'raw_type', raw_t))

        description_reader = getattr(repository, 'iter_catalog_descriptions', None)
        if description_reader and not public_only:
            for owner, text in description_reader():
                self.db.execute('UPDATE member SET text=text || char(10) || ? WHERE id=?', (normalize_query(text), owner))
        self.numeric_fields: dict[str, set[str]] = {}
        by_id = {e['entity_id']: e for e in entities}
        equipment_numeric_ids: set[str] = set()

        def add_numeric(row: dict[str, Any]) -> None:
            eid = row['entity_id']
            if eid not in ids or row.get('context') not in ('shared', 'pve'):
                return
            w_parts = str(by_id[eid].get('identity_id') or '').split(':')
            if (len(w_parts) >= 6 and w_parts[:3] == ['er', 'identity', 'entry']
                    and w_parts[3] != 'eldenring' and w_parts[4] == 'weapon'
                    and canonical_ids[eid] != eid):
                return
            if row.get('affinity') not in (None, 'standard') or row.get('upgrade_level') not in (None, 0):
                return
            values = {field: scalar(row, field) for field in STAT_FIELDS}
            values = {key: value for key, value in values.items() if value is not None}
            if not values:
                return
            self.db.execute('INSERT INTO numeric_row VALUES(?,?,?)', (eid, row['context'], json.dumps(values)))
            self.numeric_fields.setdefault(by_id[eid]['entity_type'], set()).update(values)

        for row in (() if public_only else getattr(repository, 'iter_retrieval_acquisitions', repository.iter_acquisitions)()):
            if row['entity_id'] in ids:
                self.db.execute('INSERT INTO acquisition VALUES(?,?,?)', (
                    canonical_ids[row['entity_id']],
                    REGION_ALIASES.get(row.get('region'), row.get('region')) or '',
                    row.get('acquisition_type') or '',
                ))
        enrichments = getattr(repository, 'enrichments_for_entity', None)
        if enrichments and not public_only:
            geography: dict[str, Any] = {}
            geography_reader = getattr(repository, 'iter_catalog_geography', None)
            if geography_reader:
                geography = {eid: links for eid, links in geography_reader() if eid in ids}
            else:
                for eid in ids:
                    for section in enrichments(eid):
                        if section.get('kind') == 'geography':
                            geography[eid] = (section.get('data') or {}).get('links', [])
            mod_diff_reader = getattr(repository, 'iter_catalog_mod_diff', None)
            if mod_diff_reader:
                for eid, status in mod_diff_reader():
                    if eid in canonical_ids and status:
                        cid = canonical_ids[eid]
                        self.mod_diff_statuses[cid] = status
                        self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)', (cid, 'mod_diff', status))
            else:
                for eid in ids:
                    for section in enrichments(eid):
                        if section.get('kind') == 'dataset_diff':
                            status = (section.get('data') or {}).get('status')
                            if status:
                                cid = canonical_ids[eid]
                                self.mod_diff_statuses[cid] = str(status)
                                self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)', (cid, 'mod_diff', str(status)))

            def regions_for(eid: str, visited: frozenset[str] = frozenset()) -> set[str]:
                if eid in visited:
                    return set()
                result: set[str] = set()
                for link in geography.get(eid, []):
                    if link.get('relation') != 'region':
                        continue
                    parent = link['entity_id']
                    region = by_id.get(parent, {})
                    if region.get('entity_type') != 'location':
                        continue
                    name = region.get('name_en') or region.get('name_zh')
                    if name:
                        value = REGION_ALIASES.get(name, name)
                        result.add(value)
                        self.region_labels[value] = region.get('name_zh') or name
                    result.update(regions_for(parent, visited | {eid}))
                return result

            for eid, links in geography.items():
                if by_id.get(eid, {}).get('entity_type') == 'location':
                    for region in regions_for(eid):
                        self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)', (canonical_ids[eid], 'place_region', region))
                for link in links:
                    if link.get('relation') != 'location':
                        continue
                    note = link.get('note') or ''
                    method = 'chest' if note.startswith('宝箱；') else 'pickup' if note.startswith('场景宝物；') else ''
                    for region in regions_for(link['entity_id']):
                        self.db.execute('INSERT INTO acquisition VALUES(?,?,?)', (canonical_ids[eid], region, method))

        reader = getattr(repository, 'iter_catalog_weapons', None) or getattr(repository, 'iter_detail_records', None)
        if reader and not public_only:
            weapon_names = Counter(normalize_query(name) for eid, name in self.article_names.items()
                                   if 'weapon' in self.article_types[eid])
            for row in reader():
                source_id = row['entity_id']
                if source_id not in ids or row['detail_kind'] not in ('weapon', 'shield', 'ammo'):
                    continue
                eid = canonical_ids[source_id]
                category = (row.get('base') or {}).get('categories', {}).get('weapon_type')
                hint = {"weapon_type": category, "weight": (row.get("base") or {}).get("weight")}
                if row.get('context') == 'shared':
                    self.equipment_hints[source_id] = hint
                else:
                    self.equipment_hints.setdefault(source_id, hint)
                if category is not None and source_id == eid:
                    self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)', (eid, 'weapon_type', str(category)))
                for variant in (row.get('computed') or {}).get('equipment', {}).get('rows', []):
                    if row.get('context'):
                        add_numeric({**variant, 'entity_id': source_id, 'context': row['context']})
                        equipment_numeric_ids.add(source_id)
                    if source_id != eid or variant.get('affinity') not in (None, 'standard') or variant.get('upgrade_level') != 0:
                        continue
                    if row['detail_kind'] == 'weapon' and row.get('context') == 'shared' and weapon_names[normalize_query(self.article_names[eid])] > 1:
                        for field in ('attack_power', 'status_buildup'):
                            positive = {key: value for key, value in (variant.get(field) or {}).items()
                                        if isinstance(value, (int, float)) and value > 0}
                            if positive:
                                self.equipment_hints[source_id][field] = positive
                    for effect, amount in variant.get('status_buildup', {}).items():
                        if isinstance(amount, (int, float)) and amount > 0:
                            self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)', (eid, 'effect', effect))
        stat_reader = getattr(repository, 'iter_stats', None)
        if stat_reader and not public_only:
            for row in stat_reader():
                eid = row['entity_id']
                if eid not in equipment_numeric_ids:
                    add_numeric(row)
        subtype_reader = getattr(repository, 'iter_catalog_armor_slots', None)
        if subtype_reader and not public_only:
            for row in subtype_reader():
                if row['entity_id'] in ids:
                    for slot, equipped in row['slots'].items():
                        if equipped is True:
                            self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)', (canonical_ids[row['entity_id']], 'armor_slot', slot))
        for row in faction_rows:
            self.faction_labels[row['faction_id']] = row['label']
            self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)',
                            (canonical_ids[row['entity_id']], 'faction', row['faction_id']))

        self.db.executescript("""
            CREATE INDEX entity_type ON entity(type,dlc,name,id);
            CREATE INDEX facet_lookup ON facet(kind,value,entity_id);
            CREATE INDEX facet_entity ON facet(entity_id,kind,value);
            CREATE INDEX acquisition_lookup ON acquisition(entity_id,region,method);
            CREATE INDEX numeric_entity ON numeric_row(entity_id,context);
            CREATE INDEX member_canonical ON member(canonical_id);
        """)
        self.db.commit()
        self.db.execute('PRAGMA query_only=ON')
        self._load_memory_facet_index()

    def _load_memory_facet_index(self) -> None:
        """Load compact immutable inverted indexes from SQLite for C-speed lock-free dynamic facets."""
        inv_facet: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        for row in self.db.execute('SELECT entity_id, kind, value FROM facet'):
            inv_facet[row[1]][row[2]].add(row[0])
        self._inv_facet = {
            kind: {val: frozenset(eids) for val, eids in sorted(buckets.items())}
            for kind, buckets in inv_facet.items()
        }

        acq_reg: dict[str, set[str]] = defaultdict(set)
        acq_met: dict[str, set[str]] = defaultdict(set)
        acq_by_reg: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        acq_by_met: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        for row in self.db.execute('SELECT entity_id, region, method FROM acquisition'):
            eid, region, method = row[0], row[1], row[2]
            if region:
                acq_reg[region].add(eid)
                if method and method != 'unknown':
                    acq_by_reg[region][method].add(eid)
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
        self._all_entity_ids = frozenset(r['id'] for r in sorted_rows)

        type_buckets = self._inv_facet.get('type', {})
        wep_set: set[str] = set()
        for t in _WEAPON_BRANCH_TYPES:
            wep_set.update(type_buckets.get(t, ()))
        self._weapon_branch_ids = frozenset(wep_set)

        char_set: set[str] = set()
        for t in _CHARACTER_BRANCH_TYPES:
            char_set.update(type_buckets.get(t, ()))
        self._character_branch_ids = frozenset(char_set)

        self._canonical_by_member = {
            member_id: cid
            for cid, members in self.member_ids.items()
            for member_id in members
        }
        self._member_dlc = {
            row[0]: row[1]
            for row in self.db.execute('SELECT id, dlc FROM member')
        }

    def _conn_context(self):
        """Return (connection, context_manager) using thread-local read-only connections for prepared DBs."""
        if self.prepared and self._db_uri is not None:
            conn = getattr(self._thread_local, 'conn', None)
            if conn is None:
                conn = sqlite3.connect(self._db_uri, uri=True, check_same_thread=False)
                conn.row_factory = sqlite3.Row
                conn.execute('PRAGMA query_only=ON')
                conn.execute('PRAGMA cache_size=-16384')
                conn.execute('PRAGMA temp_store=MEMORY')
                self._thread_local.conn = conn
                with self._conn_lock:
                    self._thread_conns.append(conn)
            return conn, nullcontext()
        return self.db, self.lock

    def resolve_regions(self, values: list[str]) -> list[str]:
        """Only acquisition regions are filter keys. Place labels also include unrelated locations."""
        labels = {region: self.region_labels.get(region, region) for region in self._inv_acq_region}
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
        try:
            uri = 'file:' + quote(path.as_posix(), safe='/:%') + '?mode=ro'
            db = sqlite3.connect(uri, uri=True, check_same_thread=False)
            row = db.execute('SELECT payload FROM catalog_projection').fetchone()
            payload = json.loads(row[0]) if row else {}
            if not matches_catalog_binding(payload.get('binding'), self._projection_binding()):
                db.close()
                logging.getLogger(__name__).info('Prepared catalog version changed; rebuilding from the selected repository')
                return False
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            if not {'entity', 'facet', 'acquisition', 'numeric_row', 'member'} <= tables:
                raise ValueError('incomplete catalog projection')
            metadata = payload['metadata']
            if set(metadata) != set(_PROJECTION_FIELDS) or not all(isinstance(v, dict) for v in metadata.values()):
                raise ValueError('invalid catalog projection metadata')
            for field in _PROJECTION_FIELDS:
                setattr(self, field, metadata[field])
            self.member_ids = {key: tuple(value) for key, value in self.member_ids.items()}
            self.numeric_fields = {key: set(value) for key, value in self.numeric_fields.items()}
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            self.db, self.prepared, self._db_uri = db, True, uri
            return True
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, AttributeError):
            if db is not None:
                db.close()
            logging.getLogger(__name__).warning('Prepared catalog is invalid; rebuilding from the selected repository')
            return False

    def write_projection(self) -> Path:
        """Prepare this derived read-only catalog outside service startup."""
        path = self._projection_path()
        if path is None:
            raise ValueError('catalog preparation requires a selected repository file')
        if path.resolve() == Path(self.repository.database_path).resolve():
            raise ValueError('catalog projection cannot overwrite the source repository')
        if self.prepared:
            return path
        metadata = {field: getattr(self, field) for field in _PROJECTION_FIELDS}
        metadata['numeric_fields'] = {key: sorted(value) for key, value in self.numeric_fields.items()}
        payload = json.dumps({'binding': self._projection_binding(), 'metadata': metadata}, ensure_ascii=False)
        fd, temporary = tempfile.mkstemp(prefix='.catalog-', suffix='.sqlite3', dir=path.parent)
        os.close(fd)
        try:
            with closing(sqlite3.connect(temporary)) as destination:
                self.db.backup(destination)
                destination.execute('CREATE TABLE IF NOT EXISTS catalog_projection(payload TEXT NOT NULL)')
                destination.execute('DELETE FROM catalog_projection')
                destination.execute('INSERT INTO catalog_projection VALUES(?)', (payload,))
                destination.commit()
            os.replace(temporary, path)
        finally:
            if Path(temporary).exists():
                Path(temporary).unlink()
        return path

    def close(self) -> None:
        with self._conn_lock:
            for conn in self._thread_conns:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
            self._thread_conns.clear()
        self.db.close()

    def _numeric_ids(self, request: CatalogQuery) -> frozenset[str]:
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
                return cached
        checks, args = numeric_sql(request.numeric_conditions)
        conn, ctx = self._conn_context()
        with ctx:
            matches = {row[0] for row in conn.execute('SELECT entity_id FROM numeric_row n WHERE ' + checks, args)}
        matcher = getattr(self.repository, 'matching_equipment_configurations', None)
        if callable(matcher):
            effects = tuple(NumericPredicate('status_buildup.' + effect, 'gt', 0) for effect in request.effects
                            if 'status_buildup.' + effect in FIELD_LABELS)
            branches = (effects,) if request.effect_match == 'all' else tuple((p,) for p in effects)
            manual = tuple(NumericPredicate(**row.model_dump()) for row in request.numeric_conditions)
            sourced, equipment_ids = matcher(
                branches=branches,
                manual=manual,
                entity_ids=frozenset(eid for ids in self.member_ids.values() for eid in ids),
                contexts=frozenset(('shared', 'pve')),
                include_configurations=False,
            )
            matches.difference_update(equipment_ids)
            matches.update(sourced)
        result = frozenset(matches)
        with self._cache_lock:
            self._numeric_cache[cache_key] = result
            self._numeric_cache.move_to_end(cache_key)
            while len(self._numeric_cache) > 128:
                self._numeric_cache.popitem(last=False)
        return result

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
        if request.query.strip() and not request.require_all_terms:
            clauses.append('instr(e.names,?)>0')
            args.append(request.query.strip().casefold())
        if request.query.strip() and request.require_all_terms and not request.numeric_conditions:
            terms = normalize_query(request.query).split()
            text_checks = ' AND '.join('instr(m.text,?)>0' for _ in terms)
            args.extend(terms)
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
                predicate = selected('f.value', values)
                clauses.append("EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='" + kind + "' AND " + predicate + ')')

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
                    predicate = selected('f.value', group)
                    clauses.append(
                        f"({wep_branch_check} OR EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='{kind}' AND {predicate}))"
                    )

        if request.factions and skip_dim != 'factions':
            predicate = selected('f.value', request.factions)
            char_branch_check = "NOT EXISTS(SELECT 1 FROM facet ft WHERE ft.entity_id=e.id AND ft.kind='type' AND ft.value IN ('character','boss','creature','other_npc','npc'))"
            clauses.append(
                f"({char_branch_check} OR EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='faction' AND {predicate}))"
            )

        acquisition: list[str] = []
        if request.regions and skip_dim != 'regions':
            acquisition.append(selected('a.region', request.regions))
        if request.acquisition_types and skip_dim != 'acquisition_types':
            acquisition.append(selected('a.method', request.acquisition_types))
        if acquisition:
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
        if regs and mets:
            allowed = set()
            for r in regs:
                m_map = self._inv_acq_by_region.get(r)
                if m_map:
                    for m in mets:
                        allowed.update(m_map.get(m, ()))
            cur.intersection_update(allowed)
        elif regs:
            allowed = set()
            for r in regs:
                allowed.update(self._inv_acq_region.get(r, ()))
            cur.intersection_update(allowed)
        elif mets:
            allowed = set()
            for m in mets:
                allowed.update(self._inv_acq_method.get(m, ()))
            cur.intersection_update(allowed)
        return cur

    def _facet_cache_key(self, request: CatalogQuery, base_canonical_ids: frozenset[str] | None) -> str | None:
        if base_canonical_ids is not None:
            return None
        payload = request.model_dump(exclude={'offset', 'limit'})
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
        if target == 'region':
            if not constrained_methods:
                buckets = self._inv_acq_region
                keys = sorted(buckets.keys() | selected_set) if selected_set else buckets.keys()
                for val in keys:
                    bucket = buckets.get(val)
                    cnt = len(entity_ids.intersection(bucket)) if (bucket and entity_ids) else 0
                    if cnt > 0 or val in selected_set:
                        items.append({'value': val, 'count': cnt})
            else:
                # Union of matching method buckets per region (same-route constraint)
                keys = sorted(self._inv_acq_by_region.keys() | selected_set)
                for reg in keys:
                    m_map = self._inv_acq_by_region.get(reg)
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
                buckets = self._inv_acq_method
                keys = sorted(buckets.keys() | selected_set) if selected_set else buckets.keys()
                for val in keys:
                    bucket = buckets.get(val)
                    cnt = len(entity_ids.intersection(bucket)) if (bucket and entity_ids) else 0
                    if cnt > 0 or val in selected_set:
                        items.append({'value': val, 'count': cnt})
            else:
                keys = sorted(self._inv_acq_by_method.keys() | selected_set)
                for met in keys:
                    r_map = self._inv_acq_by_method.get(met)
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
        canonical_base = frozenset(
            self._canonical_by_member.get(eid, eid)
            for eid in base_entity_ids
            if self._canonical_by_member.get(eid, eid) in self._all_entity_ids
        )
        numeric_ids = self._numeric_ids(request) if request.numeric_conditions else None
        return self._compute_facets(
            request.model_copy(update={'query': ''}),
            numeric_ids=numeric_ids,
            base_canonical_ids=canonical_base,
        )

    def eligible_entity_ids(self, request: CatalogQuery) -> frozenset[str]:
        """Resolve the entire selected range, without a page or Top-K budget."""
        numeric_ids = self._numeric_ids(request) if request.numeric_conditions else None
        where, args = self._predicates(
            request.model_copy(update={"query": request.query if request.require_all_terms else ""}),
            numeric_ids=numeric_ids,
        )
        conn, ctx = self._conn_context()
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
                return frozenset(row[0] for row in conn.execute(
                    'SELECT m.id FROM member m JOIN entity e ON e.id=m.canonical_id' + where + suffix, args))
        with ctx:
            rows = conn.execute('SELECT id FROM entity e' + where, args).fetchall()
        return frozenset(member for row in rows for member in self.member_ids[row['id']])

    def browse(self, request: CatalogQuery) -> dict[str, Any]:
        numeric_ids = self._numeric_ids(request) if request.numeric_conditions else None
        if not request.query.strip():
            eff_base = self._numeric_canonical_ids(request, numeric_ids) if numeric_ids is not None else None
            all_id_set = self._matching_canonical_ids_mem(request, base_canonical_ids=eff_base)
            total = len(all_id_set)
            rows: list[dict[str, Any]] = []
            if total > request.offset:
                skipped = 0
                end = request.offset + request.limit
                for row in self._sorted_rows:
                    if row['id'] not in all_id_set:
                        continue
                    if skipped < request.offset:
                        skipped += 1
                        continue
                    rows.append(row)
                    if skipped + len(rows) >= end:
                        break
        else:
            where, args = self._predicates(request, numeric_ids=numeric_ids)
            conn, ctx = self._conn_context()
            with ctx:
                all_ids = [row[0] for row in conn.execute('SELECT id FROM entity e' + where, args)]
                total = len(all_ids)
                db_rows = conn.execute(
                    'SELECT id,name,type,dlc FROM entity e' + where + ' ORDER BY name,id LIMIT ? OFFSET ?',
                    [*args, request.limit, request.offset],
                ).fetchall()
            all_id_set = set(all_ids)
            rows = [dict(r) for r in db_rows]
        facets = self._compute_facets(
            request,
            numeric_ids=numeric_ids,
            current_ids=all_id_set,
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
            type_unfiltered_total = len(allowed_type_ids)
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
            'mod_diff_applicable': mod_diff_applicable,
            'items': [
                {
                    **r,
                    'name_en': self.article_names_en[r['id']],
                    'types': self.article_types[r['id']],
                    **(
                        {
                            'disambiguation_hint': self.article_disambiguation[r['id']].get('zh'),
                            'disambiguation_hint_en': self.article_disambiguation[r['id']].get('en'),
                        }
                        if r['id'] in self.article_disambiguation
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

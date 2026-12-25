"""Build the immutable browse projection from the caller's selected repository."""
from __future__ import annotations

from collections import Counter
import json
import sqlite3
from typing import Any

from elden_rag.application.catalog_conditions import STAT_FIELDS, scalar
from elden_rag.application.mechanic_presentation import player_mechanic_text
from elden_rag.application.location_disambiguation import (
    build_location_disambiguation,
    clean_location_name,
    load_repository_geography_map,
)
from elden_rag.domain.item_categories import item_category
from elden_rag.retrieval.base import normalize_query

REGION_ALIASES = {
    'Liurnia of the Lakes': 'Liurnia', '湖之利耶尼亚': 'Liurnia',
    'Altus Plateau': 'Altus', 'Weeping Peninsula': 'Weeping',
    'Gravesite Plain': 'Gravesite', '王城罗德尔': 'Leyndell',
    'Crumbling Farum Azula': 'Farum Azula', '逐渐崩毁的法姆·亚兹拉': 'Farum Azula',
    '逐渐崩毁的法姆亚兹拉': 'Farum Azula',
}

PROJECTION_FIELDS = (
    'faction_labels', 'region_labels', 'article_links', 'article_names',
    'article_names_en', 'article_disambiguation', 'member_ids', 'article_types', 'equipment_hints',
    'numeric_fields', 'mod_diff_statuses', 'npc_classification_evidence',
)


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


class CatalogBuilder:
    """Materialize one catalog. The caller owns the connection and its lifetime."""

    def __init__(self, repository: Any, db: sqlite3.Connection) -> None:
        self.db = db
        self.repository = repository
        self.public_only = bool(getattr(repository, 'public_only', False))
        self.entities = list(getattr(repository, 'iter_catalog_entities', repository.iter_entities)())
        self.by_id = {e['entity_id']: e for e in self.entities}
        self.canonical_ids: dict[str, str] = {}
        self.faction_rows: list[dict[str, Any]] = []
        self.faction_labels: dict[str, str] = {}
        self.region_labels: dict[str, str] = {}
        self.npc_classification_evidence: dict[str, str] = {}
        self.article_links: dict[str, str] = {}
        self.article_names: dict[str, str] = {}
        self.article_names_en: dict[str, str | None] = {}
        self.article_disambiguation: dict[str, dict[str, str]] = {}
        self.member_ids: dict[str, tuple[str, ...]] = {}
        self.article_types: dict[str, list[str]] = {}
        self.equipment_hints: dict[str, dict] = {}
        self.mod_diff_statuses: dict[str, str] = {}
        self.numeric_fields: dict[str, set[str]] = {}

    def build(self) -> dict[str, Any]:
        self.db.executescript("""
            CREATE TABLE entity(id TEXT PRIMARY KEY, name TEXT, type TEXT, dlc INTEGER, names TEXT, scope_flags INTEGER);
            CREATE TABLE facet(entity_id TEXT, kind TEXT, value TEXT, PRIMARY KEY(entity_id,kind,value));
            CREATE TABLE acquisition(entity_id TEXT, region TEXT, method TEXT);
            CREATE TABLE numeric_row(entity_id TEXT, context TEXT, payload TEXT);
            CREATE TABLE member(id TEXT PRIMARY KEY, canonical_id TEXT, type TEXT, dlc INTEGER, text TEXT);
        """)
        self._articles()
        self._acquisitions()
        self._equipment()
        self._factions()
        self._finish()
        return {field: getattr(self, field) for field in PROJECTION_FIELDS}

    def _reviews(self) -> dict[str, dict[str, Any]]:
        repository = self.repository
        # Collect verified NPC classification evidence without guessing bosses.
        reviews: dict[str, dict[str, Any]] = {}
        rev_reader = getattr(repository, 'character_directory_reviews', None)
        if callable(rev_reader):
            reviews.update(rev_reader() or {})
        overlay_roles = getattr(repository, 'overlay_npc_roles', None)
        if overlay_roles and not self.public_only:
            for entity_id, role, identity, primary in overlay_roles():
                reviews.setdefault(entity_id, {'classification': role})
                entity = self.by_id.get(entity_id)
                if identity and entity and not entity.get('identity_id'):
                    # Keep distinct forms and roles separate even within a shared lore identity.
                    entity['identity_id'] = f"er:identity:entry:overlay:npc:{identity}:{role}:{entity['name_zh']}"
                    entity['identity_primary'] = primary
        return reviews

    def _faction_members(self) -> set[str]:
        faction_entity_ids: set[str] = set()
        faction_reader = getattr(self.repository, 'iter_character_factions', None)
        if faction_reader and not self.public_only:
            for row in faction_reader():
                if row['entity_id'] in self.by_id:
                    self.faction_rows.append(row)
                    faction_entity_ids.add(row['entity_id'])
        return faction_entity_ids

    def _articles(self) -> None:
        repository = self.repository
        entities = self.entities
        public_only = self.public_only
        aliases_by_entity: dict[str, list[str]] = {}
        alias_reader = getattr(repository, 'iter_alias_records', None)
        if alias_reader:
            for alias in sorted(alias_reader(), key=lambda row: (
                row['entity_id'], {'name_zh': 0, 'name_en': 1}.get(row['alias_type'], 2),
                row['alias_type'], row['alias_id'],
            )):
                aliases_by_entity.setdefault(alias['entity_id'], []).append(str(alias.get('alias') or ''))
        reviews = self._reviews()
        faction_entity_ids = self._faction_members()
        groups: dict[str, list[dict]] = {}
        for e in entities:
            groups.setdefault(e.get('identity_id') or e['entity_id'], []).append(e)
        canonical_ids = self.canonical_ids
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

    def _acquisitions(self) -> None:
        repository = self.repository
        public_only = self.public_only
        canonical_ids = self.canonical_ids
        by_id = self.by_id
        ids = set(by_id)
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

    def _add_numeric(self, row: dict[str, Any]) -> None:
        eid = row['entity_id']
        if eid not in self.by_id or row.get('context') not in ('shared', 'pve'):
            return
        w_parts = str(self.by_id[eid].get('identity_id') or '').split(':')
        if (len(w_parts) >= 6 and w_parts[:3] == ['er', 'identity', 'entry']
                and w_parts[3] != 'eldenring' and w_parts[4] == 'weapon'
                and self.canonical_ids[eid] != eid):
            return
        if row.get('affinity') not in (None, 'standard') or row.get('upgrade_level') not in (None, 0):
            return
        values = {field: scalar(row, field) for field in STAT_FIELDS}
        values = {key: value for key, value in values.items() if value is not None}
        if not values:
            return
        self.db.execute('INSERT INTO numeric_row VALUES(?,?,?)', (eid, row['context'], json.dumps(values)))
        self.numeric_fields.setdefault(self.by_id[eid]['entity_type'], set()).update(values)

    def _equipment(self) -> None:
        repository = self.repository
        public_only = self.public_only
        canonical_ids = self.canonical_ids
        ids = self.by_id.keys()
        equipment_numeric_ids: set[str] = set()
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
                        self._add_numeric({**variant, 'entity_id': source_id, 'context': row['context']})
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
                    self._add_numeric(row)
        subtype_reader = getattr(repository, 'iter_catalog_armor_slots', None)
        if subtype_reader and not public_only:
            for row in subtype_reader():
                if row['entity_id'] in ids:
                    for slot, equipped in row['slots'].items():
                        if equipped is True:
                            self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)', (canonical_ids[row['entity_id']], 'armor_slot', slot))

    def _factions(self) -> None:
        for row in self.faction_rows:
            self.faction_labels[row['faction_id']] = row['label']
            self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)',
                            (self.canonical_ids[row['entity_id']], 'faction', row['faction_id']))

    def _finish(self) -> None:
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

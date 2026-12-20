"""Complete entity browsing, independent of ranked retrieval and its Top-K budget.

The immutable repository is projected once into indexed, read-only SQLite tables.
No proprietary source is opened beyond the repository selected by the caller.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import sqlite3
import json
import hashlib
import logging
import os
from pathlib import Path
import tempfile
from threading import RLock
from typing import Any, Literal
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field
from elden_rag.application.catalog_conditions import NumericCondition, STAT_FIELDS, scalar, numeric_sql
from elden_rag.retrieval.conditions import NumericPredicate, FIELD_LABELS
from elden_rag.retrieval.base import normalize_query
from elden_rag.domain.item_categories import item_category, ITEM_CATEGORY_LABELS

REGION_ALIASES = {
    'Liurnia of the Lakes': 'Liurnia', '湖之利耶尼亚': 'Liurnia',
    'Altus Plateau': 'Altus', 'Weeping Peninsula': 'Weeping',
    'Gravesite Plain': 'Gravesite', '王城罗德尔': 'Leyndell',
    'Crumbling Farum Azula': 'Farum Azula', '逐渐崩毁的法姆·亚兹拉': 'Farum Azula',
    '逐渐崩毁的法姆亚兹拉': 'Farum Azula',
}

_PROJECTION_FIELDS = ('faction_labels', 'region_labels', 'article_links', 'article_names',
                      'article_names_en', 'member_ids', 'article_types', 'equipment_hints',
                      'numeric_fields', 'mod_diff_statuses')


def _projection_rules() -> str:
    # These files define the persisted catalog's columns, categorization and
    # numeric projection. A changed rule must never reuse an older catalog.
    paths = (Path(__file__), Path(__file__).with_name('catalog_conditions.py'),
             Path(__file__).parents[1] / 'domain/item_categories.py')
    return hashlib.sha256(''.join(path.read_text(encoding='utf-8') for path in paths).encode('utf-8')).hexdigest()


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
            return ("character", "boss", "creature")
        return ()


class CatalogService:
    def __init__(self, repository: Any, *, use_prepared: bool = True) -> None:
        self.repository = repository
        self.build_id = repository.build_id
        self.lock = RLock()
        self.prepared = False
        if use_prepared and self._open_prepared():
            return
        self.faction_labels: dict[str, str] = {}
        self.region_labels: dict[str, str] = {}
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
        groups: dict[str, list[dict]] = {}
        for e in entities:
            groups.setdefault(e.get('identity_id') or e['entity_id'], []).append(e)
        canonical_ids = {}
        self.article_links: dict[str, str] = {}
        self.article_names: dict[str, str] = {}
        self.article_names_en: dict[str, str | None] = {}
        self.member_ids: dict[str, tuple[str, ...]] = {}
        self.article_types = {}
        self.equipment_hints: dict[str, dict] = {}
        self.mod_diff_statuses: dict[str, str] = {}
        for members in groups.values():
            id_parts = str(members[0].get('identity_id') or '').split(':')
            npc_display = (len(id_parts) >= 6 and id_parts[:3] == ['er', 'identity', 'entry']
                           and id_parts[3] != 'eldenring' and id_parts[4] == 'npc')
            e = min(members, key=lambda row: ((not row.get('identity_primary'), row['entity_id']) if npc_display else
                                            (row['entity_type'] != 'character', not row.get('identity_primary'), row['entity_id'])))
            self.member_ids[e['entity_id']] = tuple(row['entity_id'] for row in members)
            self.article_names[e['entity_id']] = e.get('name_zh') or e.get('name_en') or e['entity_id']
            self.article_names_en[e['entity_id']] = e.get('name_en')
            if str(e.get('identity_id') or '').startswith('er:identity:entry:'):
                for member in members:
                    self.article_links[member['entity_id']] = e['entity_id']
            categories = sorted({'ammo' if row.get('subcategory') in {'arrow', 'bolt'} else row['entity_type'] for row in members})
            category = 'ammo' if e.get('subcategory') in {'arrow', 'bolt'} else e['entity_type']
            self.article_types[e['entity_id']] = categories
            names = []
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
            self.db.execute('INSERT INTO entity VALUES(?,?,?,?,?,?)', (
                e['entity_id'], e.get('name_zh') or e.get('name_en') or e['entity_id'],
                category, e.get('is_dlc'), '\n'.join(names).casefold(), flags,
            ))
            for value in categories:
                self.db.execute('INSERT INTO facet VALUES(?,?,?)', (e['entity_id'], 'type', value))
        public_only = bool(getattr(repository, 'public_only', False))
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
                    canonical_ids[row['entity_id']], REGION_ALIASES.get(row.get('region'), row.get('region')) or '', row.get('acquisition_type') or '',
                ))
        # Native geography already carries explicit place->region and item->place
        # edges. Follow only those edges, never infer a cave from coordinate proximity.
        enrichments = getattr(repository, 'enrichments_for_entity', None)
        if enrichments and not getattr(repository, 'public_only', False):
            geography = {}
            by_id = {e['entity_id']: e for e in entities}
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
                result = set()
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
        faction_reader = getattr(repository, 'iter_character_factions', None)
        subtype_reader = getattr(repository, 'iter_catalog_armor_slots', None)
        if subtype_reader and not public_only:
            for row in subtype_reader():
                if row['entity_id'] in ids:
                    for slot, equipped in row['slots'].items():
                        if equipped is True:
                            self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)', (canonical_ids[row['entity_id']], 'armor_slot', slot))
        if faction_reader and not public_only:
            for row in faction_reader():
                if row['entity_id'] in ids:
                    self.faction_labels[row['faction_id']] = row['label']
                    self.db.execute('INSERT OR IGNORE INTO facet VALUES(?,?,?)',
                                    (canonical_ids[row['entity_id']], 'faction', row['faction_id']))
        self.db.executescript("""
            CREATE INDEX entity_type ON entity(type,dlc,name,id);
            CREATE INDEX facet_lookup ON facet(kind,value,entity_id);
            CREATE INDEX acquisition_lookup ON acquisition(entity_id,region,method);
            CREATE INDEX numeric_entity ON numeric_row(entity_id,context);
            CREATE INDEX member_canonical ON member(canonical_id);
        """)
        self.db.commit()
        self.db.execute('PRAGMA query_only=ON')

    def _projection_path(self) -> Path | None:
        database = getattr(self.repository, 'database_path', None)
        return Path(database).with_name('catalog.sqlite3') if database is not None else None

    def _projection_binding(self) -> dict[str, Any]:
        return {'version': 1, 'build_id': self.build_id,
                'database_sha256': getattr(self.repository, 'manifest', {}).get('database_sha256'),
                'public_only': bool(getattr(self.repository, 'public_only', False)), 'rules': _projection_rules()}

    def _open_prepared(self) -> bool:
        path = self._projection_path()
        if path is None or not path.is_file():
            return False
        db = None
        try:
            db = sqlite3.connect('file:' + quote(path.as_posix(), safe='/:%') + '?mode=ro', uri=True, check_same_thread=False)
            row = db.execute('SELECT payload FROM catalog_projection').fetchone()
            payload = json.loads(row[0]) if row else {}
            if payload.get('binding') != self._projection_binding():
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
            self.db, self.prepared = db, True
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
        self.db.close()

    def _numeric_ids(self, request: CatalogQuery) -> frozenset[str]:
        checks, args = numeric_sql(request.numeric_conditions)
        with self.lock:
            matches = {row[0] for row in self.db.execute('SELECT entity_id FROM numeric_row n WHERE ' + checks, args)}
        matcher = getattr(self.repository, 'matching_equipment_configurations', None)
        if callable(matcher):
            effects = tuple(NumericPredicate('status_buildup.' + effect, 'gt', 0) for effect in request.effects
                            if 'status_buildup.' + effect in FIELD_LABELS)
            branches = (effects,) if request.effect_match == 'all' else tuple((p,) for p in effects)
            manual = tuple(NumericPredicate(**row.model_dump()) for row in request.numeric_conditions)
            sourced, equipment_ids = matcher(branches=branches, manual=manual,
                entity_ids=frozenset(eid for ids in self.member_ids.values() for eid in ids),
                contexts=frozenset(('shared', 'pve')), include_configurations=False)
            matches.difference_update(equipment_ids)
            matches.update(sourced)
        return frozenset(matches)

    def _predicates(self, request: CatalogQuery, *, numeric_ids: frozenset[str] | None = None) -> tuple[str, list[Any]]:
        clauses, args = [], []

        def selected(column: str, values: list[str]) -> str:
            args.extend(values)
            return column + ' IN (' + ','.join('?' for _ in values) + ')'

        types = request.selected_types
        if types:
            predicate = selected('f.value', types)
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
        if request.subcategories:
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
        for kind, values in [('armor_slot', request.armor_slots), ('place_region', request.place_regions)]:
            if values:
                predicate = selected('f.value', values)
                clauses.append("EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='" + kind + "' AND " + predicate + ')')
        if request.mod_diff != 'all':
            diff_values = ['added', 'modified'] if request.mod_diff == 'changed' else [request.mod_diff]
            predicate = selected('f.value', diff_values)
            clauses.append("EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='mod_diff' AND " + predicate + ')')
        for kind, values in [('weapon_type', request.weapon_types), ('effect', request.effects)]:
            groups = [[v] for v in values] if kind == 'effect' and request.effect_match == 'all' else [values]
            for group in groups:
                if group:
                    predicate = selected('f.value', group)
                    # Weapon-specific facets apply to the weapon branch of a cross-category union.
                    clauses.append("(e.type NOT IN ('weapon','shield','ammo') OR EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='" + kind + "' AND " + predicate + '))')
        if request.factions:
            predicate = selected('f.value', request.factions)
            clauses.append("(e.type NOT IN ('character','boss','creature') OR EXISTS(SELECT 1 FROM facet f WHERE f.entity_id=e.id AND f.kind='faction' AND " + predicate + '))')
        acquisition = []
        if request.regions:
            acquisition.append(selected('a.region', request.regions))
        if request.acquisition_types:
            acquisition.append(selected('a.method', request.acquisition_types))
        if acquisition:
            clauses.append('EXISTS(SELECT 1 FROM acquisition a WHERE a.entity_id=e.id AND ' + ' AND '.join(acquisition) + ')')
        where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
        return where, args

    def eligible_entity_ids(self, request: CatalogQuery) -> frozenset[str]:
        """Resolve the entire selected range, without a page or Top-K budget."""
        numeric_ids = self._numeric_ids(request) if request.numeric_conditions else None
        where, args = self._predicates(request.model_copy(update={"query": request.query if request.require_all_terms else ""}), numeric_ids=numeric_ids)
        if request.numeric_conditions or request.require_all_terms:
            member_checks = []
            if request.numeric_conditions:
                member_checks.append('m.id IN (SELECT value FROM json_each(?))')
                args.append(json.dumps(sorted(numeric_ids)))
            if request.require_all_terms:
                terms = normalize_query(request.query).split()
                member_checks.extend('instr(m.text,?)>0' for _ in terms)
                args.extend(terms)
            if request.scope != 'all':
                member_checks.append('m.dlc=?'); args.append(1 if request.scope == 'dlc' else 0)
            suffix = (' AND ' if where else ' WHERE ') + ' AND '.join(member_checks) if member_checks else ''
            with self.lock:
                return frozenset(row[0] for row in self.db.execute(
                    'SELECT m.id FROM member m JOIN entity e ON e.id=m.canonical_id' + where + suffix, args))
        with self.lock:
            rows = self.db.execute('SELECT id FROM entity e' + where, args).fetchall()
        return frozenset(member for row in rows for member in self.member_ids[row['id']])

    def browse(self, request: CatalogQuery) -> dict[str, Any]:
        where, args = self._predicates(request)
        with self.lock:
            total = self.db.execute('SELECT count(*) FROM entity e' + where, args).fetchone()[0]
            rows = self.db.execute('SELECT id,name,type,dlc FROM entity e' + where + ' ORDER BY name,id LIMIT ? OFFSET ?', [*args, request.limit, request.offset]).fetchall()
            facets = {
                'types': self._options("SELECT value,count(*) FROM facet WHERE kind='type' GROUP BY value"),
                'weapon_types': self._options("SELECT value,count(*) FROM facet WHERE kind='weapon_type' GROUP BY value"),
                'effects': self._options("SELECT value,count(*) FROM facet WHERE kind='effect' GROUP BY value"),
                'regions': self._options("SELECT region,count(DISTINCT entity_id) FROM acquisition WHERE region<>'' GROUP BY region"),
                'acquisition_types': self._options("SELECT method,count(DISTINCT entity_id) FROM acquisition WHERE method NOT IN ('','unknown') GROUP BY method"),
                'factions': self._options("SELECT value,count(*) FROM facet WHERE kind='faction' GROUP BY value"),
                'subcategories': self._options("SELECT value,count(*) FROM facet WHERE kind='subcategory' GROUP BY value"),
                'armor_slots': self._options("SELECT value,count(*) FROM facet WHERE kind='armor_slot' GROUP BY value"),
                'place_regions': self._options("SELECT value,count(*) FROM facet WHERE kind='place_region' GROUP BY value"),
                'mod_diff': self._options("SELECT value,count(*) FROM facet WHERE kind='mod_diff' GROUP BY value"),
            }
            for option in facets['factions']:
                option['label'] = self.faction_labels.get(option['value'], option['value'])
            for option in facets['subcategories']:
                option['label'] = ITEM_CATEGORY_LABELS.get(option['value'].removeprefix('items.'), option['value'])
            for option in facets['place_regions']:
                option['label'] = self.region_labels.get(option['value'], option['value'])
        return {'build_id': self.build_id, 'total': total, 'offset': request.offset, 'limit': request.limit,
                'items': [{**dict(r), 'name_en': self.article_names_en[r['id']], 'types': self.article_types[r['id']],
                           **({'mod_diff': self.mod_diff_statuses[r['id']]} if r['id'] in self.mod_diff_statuses else {})}
                          for r in rows], 'facets': facets,
                'numeric_fields': {kind: [field for field in STAT_FIELDS if field in fields]
                                   for kind, fields in self.numeric_fields.items()},
                'category_labels': {'items.' + key: value for key, value in ITEM_CATEGORY_LABELS.items()}}

    def _options(self, sql: str) -> list[dict[str, Any]]:
        return [{'value': r[0], 'count': r[1]} for r in self.db.execute(sql)]

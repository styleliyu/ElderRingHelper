"""Structured theme, acquisition and numeric-stat retrieval."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import hashlib
import inspect
import json
import logging
import os
import tempfile
from functools import cached_property, lru_cache
from collections.abc import Callable, Mapping
from types import MappingProxyType
from pathlib import Path
import re
from typing import Any

from elden_rag.domain.acquisition import DISPUTED_PLACE_MEMBERS, disputed_acquisition_field
from elden_rag.retrieval.base import (
    Candidate,
    SearchRequest,
    StructuredFilters,
    allowed_stat_contexts,
    coerce_request,
    content_scope_allows,
    normalize_query,
    numeric_bounds_allow,
    shared_game_search,
)
from elden_rag.retrieval.ranking import RankingConfig, load_ranking_config
from elden_rag.retrieval.readers import StructuredReader
from elden_rag.retrieval.weight_evidence import verified_weight_tags
from elden_rag.retrieval.conditions import NumericPredicate


_ROOT = Path(__file__).resolve().parents[3]
_PROJECTION_FIELDS = ('_entities', '_anchor_values', '_facts', '_acquisitions', '_stats', '_row_indexes',
                      '_stat_field_index', '_acquisition_field_indexes', '_entity_anchor_index', '_index_stats')
_CJK_OR_WORD = re.compile(r"[^\w\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002FA1F]+", re.UNICODE)
_ASCII_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_CJK_RUN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002FA1F]+")
_SKIP_INDEX_ROW_KEYS = frozenset({"source_refs", "payload", "requirements", "prerequisites", "source_tags"})

_THEME_TERMS: dict[str, frozenset[str]] = {
    "fire": frozenset({"fire", "flame", "火", "火焰", "火属性"}),
    "black_flame": frozenset({"black_flame", "black flame", "blackflame", "黑焰", "黑炎"}),
    "frenzied_flame": frozenset({"frenzied_flame", "frenzied flame", "癫火"}),
    "magma": frozenset({"magma", "lava", "熔岩", "岩浆"}),
}
_RELATION_TERMS: dict[str, frozenset[str]] = {
    "actual_fire_damage": frozenset({"actual_fire_damage", "火焰伤害", "火属性伤害"}),
    "fire_ability": frozenset({"fire_ability", "火焰能力"}),
    "fire_boosting_equipment": frozenset({"fire_boosting_equipment", "提升火属性攻击力"}),
    "fire_defense": frozenset({"fire_defense", "火焰防御", "火属性防御"}),
    "fire_spell": frozenset({"fire_spell", "火焰魔法", "火焰祷告"}),
    "fire_throwable": frozenset({"fire_throwable", "火焰投掷物"}),
    "flame_skill": frozenset({"flame_skill", "火焰战技"}),
    "lore_or_appearance_only": frozenset({"lore_or_appearance_only", "外观", "传说"}),
}
_REGION_TERMS: dict[str, tuple[str, ...]] = {
    "宁姆格福": ("Limgrave",),
    "利耶尼亚": ("Liurnia",),
    "盖利德": ("Caelid",),
    "亚坛高原": ("Altus Plateau",),
    "巨人山顶": ("Mountaintops of the Giants",),
    "地下世界": ("Underground", "Ainsel River", "Siofra River"),
    "蒙格温王朝": ("Mohgwyn Palace",),
}
_LOCATION_TERMS: dict[str, tuple[str, ...]] = {
    "城": ("castle",),
    "塔": ("tower",),
    "沼泽": ("swamp", "marsh"),
    "岸": ("shore",),
    "河": ("river",),
    "洞窟": ("cave",),
    "遗迹": ("ruins",),
    "井": ("well",),
    "教堂": ("church",),
    "大道": ("road",),
    "墓地": ("graveyard",),
    "大桥": ("bridge",),
    "高原": ("plateau",),
    "山顶": ("mountaintops",),
    "断崖": ("cliff",),
    "小黄金树": ("minor erdtree",),
    "屋": ("shack",),
}
_PLACE_DESCRIPTORS = {
    "火焰": ("火焰", "烈火", "熏火", "燃烧", "fire", "flame", "flames", "smoldering", "smouldering"),
}
_STAT_CUES = frozenset({
    "重量", "weight", "fp", "法力", "专注", "耐力", "stamina", "属性", "数值", "攻击力",
    "要求", "需求", "物理", "魔力", "火", "雷", "圣", "出血", "冻伤", "冰冻", "中毒",
    "腐败", "猩红腐败", "睡眠", "癫火", "死诞", "死亡异常",
})

_NESTED_STAT_FIELDS = frozenset({"damage_types", "status_buildup"})
_STAT_ENTITY_SELECTORS: dict[str, tuple[str, ...]] = {
    "大剑": ("大剑", "greatsword"),
    "greatsword": ("大剑", "greatsword"),
}


def _stat_value(row: Mapping[str, Any], field: str) -> Any:
    root, separator, child = field.partition(".")
    if not separator:
        return row.get(field)
    if root not in _NESTED_STAT_FIELDS or not child:
        return None
    value = row.get(root)
    return value.get(child) if isinstance(value, Mapping) else None


@lru_cache(maxsize=8192)
def _norm(value: Any) -> str:
    return normalize_query(str(value)) if value is not None else ""


@lru_cache(maxsize=8192)
def _compact(value: Any) -> str:
    """Remove punctuation for entity anchors embedded in natural questions."""

    return "".join(character for character in _norm(value) if character.isalnum() or ord(character) >= 0x3400)


def _field_matches(query: str, value: Any, translations: frozenset[str] = frozenset()) -> bool:
    """An explicit tag filter must name the field or one of its aliases."""
    key, field = _norm(query), _norm(value)
    return bool(key and field and (key == field or key in translations))


def _tag_matcher(terms: Mapping[str, frozenset[str]]) -> Callable[[str], frozenset[str]]:
    # Match the longest alias in each family, e.g. "black flame" before "flame".
    names = {alias: key for key, aliases in terms.items() for alias in aliases}
    patterns = [
        rf"(?<![a-z0-9_]){re.escape(name)}(?![a-z0-9_])" if name.isascii() else re.escape(name)
        for name in sorted(names, key=len, reverse=True)
    ]
    matcher = re.compile("|".join(patterns))

    @lru_cache(maxsize=1024)
    def matches(query: str) -> frozenset[str]:
        return frozenset(names[match[0]] for match in matcher.finditer(query))

    return matches


_query_themes = _tag_matcher(_THEME_TERMS)
_query_relations = _tag_matcher(_RELATION_TERMS)


def theme_relation(value: str | None) -> bool:
    # fire_buff is a P0 relation without a translated query alias.
    return bool(value) and (_norm(value) == "fire_buff" or any(
        _field_matches(value, key, aliases) for key, aliases in _RELATION_TERMS.items()
    ))


def _required_tags(
    row: Mapping[str, Any], *, theme: str | None, subtype: str | None, relation: str | None,
) -> list[str] | None:
    """A single included fact must prove all requested labels."""
    family, kind, role = (_norm(row.get(key)) for key in ("theme", "subtype", "relation"))
    hits = []
    if theme:
        if _field_matches(theme, family, _THEME_TERMS.get(family, frozenset())):
            hits.append("theme")
        elif _field_matches(theme, kind, _THEME_TERMS.get(kind, frozenset())):
            hits.append("theme.subtype")
        else:
            return None
    if subtype:
        if not _field_matches(subtype, kind, _THEME_TERMS.get(kind, frozenset())):
            return None
        hits.append("theme.subtype")
    if relation:
        if not _field_matches(relation, role, _RELATION_TERMS.get(role, frozenset())):
            return None
        hits.append("theme.relation")
    return hits


def _acquisition_matches(query: str, value: Any, query_aliases: tuple[str, ...] = ()) -> bool:
    """Region and site translations belong to the query, not the stored field."""
    text, field = _norm(query), _norm(value)
    return bool(text and field and (
        text in field or field in text or any(_norm(alias) in field for alias in query_aliases)
    ))


def _query_aliases(
    query: str,
    mapping: Mapping[str, tuple[str, ...]],
) -> tuple[str, ...]:
    normalized = _norm(query)
    return tuple(
        alias
        for key, aliases in mapping.items()
        if _norm(key) in normalized
        for alias in aliases
    )


def _query_expansions(request: SearchRequest) -> tuple[str, ...]:
    """Add fixed bilingual metadata aliases for structured row lookup."""

    values = [request.normalized_query]
    values.extend(_query_aliases(request.normalized_query, _REGION_TERMS))
    values.extend(_query_aliases(request.normalized_query, _LOCATION_TERMS))
    for field, raw_value in request.filters.values():
        value = str(raw_value)
        values.append(value)
        if field == "region":
            values.extend(_REGION_TERMS.get(_norm(value), ()))
        elif field == "location":
            values.extend(_LOCATION_TERMS.get(_norm(value), ()))
    return tuple(dict.fromkeys(value for value in values if _norm(value)))


def _row_text_matches(query: str, values: tuple[Any, ...]) -> bool:
    normalized_values = tuple(_norm(value) for value in values if value is not None)
    if not normalized_values:
        return False
    if any(query in value or value in query for value in normalized_values):
        return True
    tokens = tuple(
        token for token in (_CJK_OR_WORD.sub(" ", query).split()) if len(token) >= 2
    )
    return bool(tokens) and any(token in value for token in tokens for value in normalized_values)


def _index_tokens(value: Any) -> tuple[str, ...]:
    """Create stable word/CJK n-gram keys for the immutable row index."""

    normalized = _norm(value)
    if not normalized:
        return ()
    values: set[str] = set(_ASCII_TOKEN_RE.findall(normalized))
    for run in _CJK_RUN_RE.findall(normalized):
        n = len(run)
        values.add(run)
        values.update(run)
        if n >= 2:
            for i in range(n - 1):
                values.add(run[i : i + 2])
            if n >= 3:
                for i in range(n - 2):
                    values.add(run[i : i + 3])
                if n >= 4:
                    for i in range(n - 3):
                        values.add(run[i : i + 4])
    return tuple(values)


def _make_build_tokenizer() -> Callable[[Any], tuple[str, ...]]:
    """Create a construction-scoped unbounded dict cache that is freed as soon as __init__ returns."""
    cache: dict[Any, tuple[str, ...]] = {}
    ascii_findall = _ASCII_TOKEN_RE.findall
    cjk_findall = _CJK_RUN_RE.findall

    def tokenize(value: Any) -> tuple[str, ...]:
        if value is None:
            return ()
        val_type = type(value)
        key = value if val_type is str else (val_type, value)
        hit = cache.get(key)
        if hit is not None:
            return hit
        if val_type is str:
            if value.isascii():
                normalized = value.lower()
                result = tuple(dict.fromkeys(ascii_findall(normalized)))
                cache[key] = result
                return result
            normalized = normalize_query(value)
        elif val_type is int or val_type is float:
            normalized = str(value).lower()
            result = tuple(dict.fromkeys(ascii_findall(normalized)))
            cache[key] = result
            return result
        else:
            normalized = normalize_query(str(value))
        if not normalized:
            cache[key] = ()
            return ()
        hit_norm = cache.get(normalized)
        if hit_norm is not None:
            cache[key] = hit_norm
            return hit_norm
        values: set[str] = set(ascii_findall(normalized))
        for run in cjk_findall(normalized):
            n = len(run)
            values.add(run)
            values.update(run)
            if n >= 2:
                for i in range(n - 1):
                    values.add(run[i : i + 2])
                if n >= 3:
                    for i in range(n - 2):
                        values.add(run[i : i + 3])
                    if n >= 4:
                        for i in range(n - 3):
                            values.add(run[i : i + 4])
        result = tuple(values)
        cache[normalized] = result
        cache[key] = result
        return result

    return tokenize


def _index_row_values(row: Mapping[str, Any]) -> tuple[Any, ...]:
    values: list[Any] = []
    for key, value in row.items():
        if key in _SKIP_INDEX_ROW_KEYS:
            continue
        if isinstance(value, (str, int, float)):
            values.append(value)
    return tuple(values)


_COMPATIBLE_STRUCTURED_V1_RULES = (
    # Both player-v5 writers have identical fields. Only the request scope flag changed.
    '7387a2526026b568952367b7b6d9e87e0866c3a7f330a259a31ee6f6f9f66d4e',
    'ad1980c4404ee10df549253c76f235527335f30699f17512e57867d29d979294',
    '383fc292aa9e914bbe9473500b56674e71917998277f898b037b26afdee32f89',
    'def8c67f071101961351abeb9a26360a630b2d848e5d20ce3e101e855922b905',
    # Player-v4 has the same stored rows and postings. Route constraints operate at query time.
    '49394e83963b98d01a065151bb2b47fff1090f283464503241fc0f30fe1ca034',
)


@dataclass(frozen=True, slots=True)
class _AcquisitionRows:
    """Request-local changes at the original projection offsets, preserving row order."""

    original: tuple[Mapping[str, Any], ...]
    hidden: set[int]
    replacements: dict[int, Mapping[str, Any]]
    method_updates: dict[int, Mapping[str, Any]]

    def __getitem__(self, offset: int) -> Mapping[str, Any]:
        return self.replacements.get(offset) or self.method_updates.get(offset) or self.original[offset]

    def update_postings(self, offsets: set[int], matches: Callable[[Mapping[str, Any]], bool]) -> None:
        # Both the old owner's postings and any changed field tokens must disappear.
        offsets.difference_update(self.hidden, self.replacements)
        offsets.update(index for index, row in self.replacements.items() if matches(row))

    def update_tokens(self, offsets: set[int], tokens: set[str]) -> None:
        def matches(row: Mapping[str, Any]) -> bool:
            return any(not tokens.isdisjoint(_index_tokens(value)) for value in _index_row_values(row))

        self.update_postings(offsets, matches)
        # Method codes are single ASCII tokens. All owner, region and site postings remain valid.
        for index, row in self.method_updates.items():
            if row.get("acquisition_type") in tokens:
                offsets.add(index)
            elif index in offsets and self.original[index].get("acquisition_type") in tokens and not matches(row):
                offsets.remove(index)


class StructuredRetriever:
    """Read facts, acquisition rows and safe numeric contexts from SQLite.

    The channel never infers a relationship from text co-occurrence.  It only
    emits rows owned by the structured ``facts``, ``acquisitions`` and ``stats``
    tables and keeps each source row ID in ``evidence_ids``.
    """

    channel = "structured"

    def __init__(
        self,
        repository: StructuredReader,
        *,
        ranking_config: RankingConfig | None = None,
        ranking_config_path: Path | str | None = None,
        evidence_limit: int = 12,
        use_prepared: bool = True,
        mount_context: Any | None = None,
    ) -> None:
        if evidence_limit < 1 or evidence_limit > 10000:
            raise ValueError("evidence_limit must be between 1 and 10000")
        self.repository = repository
        self.ranking = ranking_config or load_ranking_config(
            ranking_config_path or _ROOT / "config" / "rag" / "ranking.toml"
        )
        self.evidence_limit = evidence_limit
        self.prepared = False
        self._prepared_path: Path | None = None
        self._prepared_file_sha256: str | None = None
        if use_prepared and self._open_prepared(mount_context=mount_context):
            return
        entity_rows = (
            repository.iter_retrieval_entities()
            if hasattr(repository, "iter_retrieval_entities")
            else repository.iter_entities()
        )
        self._entities = {row["entity_id"]: row for row in entity_rows}
        aliases: dict[str, list[str]] = defaultdict(list)
        for row in getattr(repository, "iter_retrieval_aliases", repository.iter_alias_records)():
            aliases[row["entity_id"]].append(_norm(row["alias"]))
        self._anchor_values = {
            entity_id: tuple(
                (value, _compact(value))
                for value in dict.fromkeys((
                    _norm(entity.get("name_zh")), _norm(entity.get("name_en")),
                    *aliases.get(entity_id, ()),
                )) if len(_compact(value)) >= 2
            ) for entity_id, entity in self._entities.items()
        }
        # The repository is immutable.  Decode structured rows once so every
        # warm query does not re-run thousands of SQLite row conversions.
        self._facts = tuple(
            repository.iter_retrieval_facts()
            if hasattr(repository, "iter_retrieval_facts")
            else repository.iter_facts()
        )
        self._acquisitions = tuple(
            repository.iter_retrieval_acquisitions()
            if hasattr(repository, "iter_retrieval_acquisitions")
            else repository.iter_acquisitions()
        )
        self._stats = tuple(
            repository.iter_retrieval_stats()
            if hasattr(repository, "iter_retrieval_stats")
            else repository.iter_stats()
        )
        # Repeated field values only need tokenizing once during construction.
        # The cache is local: it does not remain resident for queries.
        index_tokens = _make_build_tokenizer()
        self._entity_index_tokens = {
            entity_id: frozenset(token for value in (
                entity.get("name_zh"), entity.get("name_en"), *aliases.get(entity_id, ()),
            ) for token in index_tokens(value))
            for entity_id, entity in self._entities.items()
        }
        self._row_indexes = {
            "facts": self._build_row_index(self._facts, tokenize=index_tokens),
            "acquisitions": self._build_row_index(self._acquisitions, tokenize=index_tokens),
            "stats": self._build_row_index(self._stats, tokenize=index_tokens),
        }
        self._stat_field_index = MappingProxyType(
            {
                field: tuple(
                    index for index, row in enumerate(self._stats)
                    if _stat_value(row, field) is not None
                )
                for field in (
                    "weight", "fp_cost", "stamina_cost", "upgrade_level", "requirements",
                    "damage_types.physical", "damage_types.magic", "damage_types.fire",
                    "damage_types.lightning", "damage_types.holy", "status_buildup.bleed",
                    "status_buildup.frost", "status_buildup.poison", "status_buildup.scarlet_rot",
                    "status_buildup.sleep", "status_buildup.madness", "status_buildup.death_blight",
                )
            }
        )
        # P2.5 multi-keyword acquisition repair needs to inspect a wider
        # structured budget than ordinary P1, but it must not turn that
        # budget into a scan of every fact/stat row that happens to share a
        # common CJK bigram.  Keep field-specific immutable indexes for the
        # metadata dimensions that can narrow an acquisition association.
        self._acquisition_field_indexes = {
            field: self._build_field_index(self._acquisitions, field, tokenize=index_tokens)
            for field in ("region", "location", "acquisition_type")
        }
        # Share name postings across row kinds instead of copying every alias
        # onto every fact, acquisition and stat row. Association narrowing
        # still excludes overly broad single-character/short Latin tokens.
        self._entity_anchor_index = self._build_entity_anchor_index()
        del self._entity_index_tokens
        self._index_stats = {
            name: {
                "rows": len(rows),
                "keys": len(index["by_token"]),
                "entities": len(index["by_entity"]),
            }
            for name, rows in (
                ("facts", self._facts),
                ("acquisitions", self._acquisitions),
                ("stats", self._stats),
            )
            for index in (self._row_indexes[name],)
        }

    @property
    def index_stats(self) -> Mapping[str, Mapping[str, int]]:
        """Return immutable construction statistics for performance reports."""

        return MappingProxyType(
            {
                name: MappingProxyType(dict(values))
                for name, values in self._index_stats.items()
            }
        )

    def _projection_path(self) -> Path | None:
        database = getattr(self.repository, 'database_path', None)
        return Path(database).with_name('structured-search.json') if database is not None else None

    def _overlay_projection_path(self) -> Path | None:
        database = getattr(self.repository, 'database_path', None)
        return Path(database).with_name('structured-overlay.json') if database is not None else None

    def _projection_binding(self) -> dict[str, Any]:
        return {'version': 1, 'build_id': self.repository.build_id,
                'database_sha256': getattr(self.repository, 'manifest', {}).get('database_sha256'),
                'public_only': bool(getattr(self.repository, 'public_only', False)),
                'rules': _PROJECTION_RULES}

    def _open_prepared(self, *, mount_context: Any | None = None) -> bool:
        ov_path = self._overlay_projection_path()
        if ov_path is not None and ov_path.is_file():
            if self._open_overlay_prepared(ov_path, mount_context=mount_context):
                return True
        path = self._projection_path()
        if path is None or not path.is_file():
            return False
        try:
            raw_bytes = path.read_bytes()
            payload = json.loads(raw_bytes.decode('utf-8'))
            expected = self._projection_binding()
            actual = payload.get('binding')
            if not _matches_binding(actual, expected):
                logging.getLogger(__name__).info('Prepared structured search version changed; rebuilding from the selected repository')
                return False
            data = payload['data']
            if set(data) != set(_PROJECTION_FIELDS):
                raise ValueError('incomplete structured search projection')
            self._entities = data['_entities']
            self._anchor_values = {key: tuple(tuple(pair) for pair in value) for key, value in data['_anchor_values'].items()}
            self._facts, self._acquisitions, self._stats = (tuple(data[key]) for key in ('_facts', '_acquisitions', '_stats'))
            def postings(value):
                return MappingProxyType({key: tuple(rows) for key, rows in value.items()})
            self._row_indexes = {name: MappingProxyType({kind: postings(values) for kind, values in index.items()})
                                 for name, index in data['_row_indexes'].items()}
            self._stat_field_index = postings(data['_stat_field_index'])
            self._acquisition_field_indexes = {key: postings(value) for key, value in data['_acquisition_field_indexes'].items()}
            self._entity_anchor_index = postings(data['_entity_anchor_index'])
            self._index_stats = data['_index_stats']
            self._prepared_path = path.resolve()
            self._prepared_file_sha256 = hashlib.sha256(raw_bytes).hexdigest()
            self.prepared = True
            return True
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            logging.getLogger(__name__).warning('Prepared structured search is invalid; rebuilding from the selected repository')
            return False

    def _open_overlay_prepared(self, ov_path: Path, *, mount_context: Any | None = None) -> bool:
        """Load compact disk overlay delta + shared base structured-search.json."""
        try:
            payload = json.loads(ov_path.read_text(encoding='utf-8'))
            expected = {**self._projection_binding(), 'version': 2, 'overlay': True}
            actual = payload.get('binding')
            if not _matches_binding(actual, expected):
                return False
            base_info = payload.get('base_binding') or {}
            expected_base_sha = str(base_info['sha256'])
            base_path = self.repository.resolve_projection_base(
                str(base_info['path']), sha256=expected_base_sha, mount_context=mount_context,
            )

            # Prefer the already-mounted immutable base StructuredRetriever (same mount & verified SHA-256)
            # to avoid re-parsing the ~15 MB base JSON into temporary Python dicts.
            shared_base = (
                mount_context.find_shared_structured_retriever(
                    base_path=base_path,
                    expected_sha256=expected_base_sha,
                )
                if mount_context is not None
                else None
            )
            delta = payload['delta']
            reused_eids_list = delta['reused_entity_ids']
            reused_anchor_eids = delta['reused_anchor_entity_ids']
            reused_acq_eids_list = delta['reused_acquisition_entity_ids']

            if shared_base is not None:
                base_entities = shared_base._entities
                base_anchors = shared_base._anchor_values
                base_acquisitions = shared_base._acquisitions
                base_stats = shared_base._stats
            else:
                base_data = json.loads(base_path.read_text(encoding='utf-8'))['data']
                base_entities = base_data['_entities']
                base_anchors = base_data['_anchor_values']
                base_acquisitions = base_data['_acquisitions']
                base_stats = base_data['_stats']

            reused_eids = set(reused_eids_list)
            entities = (
                {eid: base_entities[eid] for eid in reused_eids_list if eid in base_entities}
                if reused_eids_list
                else {}
            )
            entities.update(delta['local_entities'])
            self._entities = entities

            if shared_base is not None:
                anchors: dict[str, tuple[tuple[str, str], ...]] = {
                    eid: base_anchors[eid]
                    for eid in reused_anchor_eids
                    if eid in base_anchors
                }
            else:
                anchors = {
                    eid: tuple(tuple(pair) for pair in base_anchors[eid])
                    for eid in reused_anchor_eids
                    if eid in base_anchors
                }
            for eid, pairs in delta['local_anchor_values'].items():
                anchors[eid] = tuple(tuple(pair) for pair in pairs)
            self._anchor_values = anchors

            if reused_acq_eids_list:
                removed_acqs = set(delta['removed_acquisition_ids'])
                reused_acq_eids = set(reused_acq_eids_list)
                acqs = [
                    row for row in base_acquisitions
                    if row['entity_id'] in reused_acq_eids and row['acquisition_id'] not in removed_acqs
                ]
                acqs.extend(delta['local_acquisitions'])
                acqs.sort(key=lambda r: r['acquisition_id'])
            else:
                acqs = list(delta['local_acquisitions'])
                acqs.sort(key=lambda r: r['acquisition_id'])
            self._acquisitions = tuple(acqs)

            if reused_eids:
                excluded_stat_keys = {tuple(pair) for pair in delta['excluded_stat_keys']}
                stats = [
                    row for row in base_stats
                    if row['entity_id'] in reused_eids and (row['entity_id'], row['context']) not in excluded_stat_keys
                ]
                stats.extend(delta['local_stats'])
                stats.sort(key=lambda r: r['stat_id'])
            else:
                stats = list(delta['local_stats'])
                stats.sort(key=lambda r: r['stat_id'])
            self._stats = tuple(stats)
            self._facts = tuple(delta.get('local_facts') or ())

            # Build lightweight in-memory lookup indexes from merged rows
            index_tokens = _make_build_tokenizer()
            self._row_indexes = {
                'facts': self._build_row_index(self._facts, tokenize=index_tokens),
                'acquisitions': self._build_row_index(self._acquisitions, tokenize=index_tokens),
                'stats': self._build_row_index(self._stats, tokenize=index_tokens),
            }
            self._stat_field_index = MappingProxyType({
                field: tuple(i for i, row in enumerate(self._stats) if _stat_value(row, field) is not None)
                for field in (
                    'weight', 'fp_cost', 'stamina_cost', 'upgrade_level', 'requirements',
                    'damage_types.physical', 'damage_types.magic', 'damage_types.fire',
                    'damage_types.lightning', 'damage_types.holy', 'status_buildup.bleed',
                    'status_buildup.frost', 'status_buildup.poison', 'status_buildup.scarlet_rot',
                    'status_buildup.sleep', 'status_buildup.madness', 'status_buildup.death_blight',
                )
            })
            self._acquisition_field_indexes = {
                field: self._build_field_index(self._acquisitions, field, tokenize=index_tokens)
                for field in ('region', 'location', 'acquisition_type')
            }
            self._entity_anchor_index = self._build_entity_anchor_index_from_anchors(tokenize=index_tokens)
            self._index_stats = {
                name: {'rows': len(rows), 'keys': len(index['by_token']), 'entities': len(index['by_entity'])}
                for name, rows in (('facts', self._facts), ('acquisitions', self._acquisitions), ('stats', self._stats))
                for index in (self._row_indexes[name],)
            }
            self.prepared = True
            return True
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            logging.getLogger(__name__).warning('Prepared overlay structured search invalid; rebuilding from repository')
            return False

    def write_overlay_projection(self, *, base_projection_path: Path) -> Path:
        """Write compact disk delta structured-overlay.json bound to base structured-base.json."""
        ov_path = self._overlay_projection_path()
        if ov_path is None:
            raise ValueError('overlay structured projection requires repository database_path')
        base_resolved = base_projection_path.resolve()
        base_bytes = base_resolved.read_bytes()
        base_sha = hashlib.sha256(base_bytes).hexdigest()
        base_data = json.loads(base_bytes)['data']
        del base_bytes
        base_entities = base_data['_entities']
        base_anchors = {k: tuple(tuple(p) for p in v) for k, v in base_data['_anchor_values'].items()}
        base_acqs = {r['acquisition_id']: r for r in base_data['_acquisitions']}
        base_stats = {(r['entity_id'], r['context']): r for r in base_data['_stats']}

        reused_eids: list[str] = []
        local_entities: dict[str, Any] = {}
        for eid, ent in sorted(self._entities.items()):
            if base_entities.get(eid) == ent:
                reused_eids.append(eid)
            else:
                local_entities[eid] = ent

        reused_anchor_eids: list[str] = []
        local_anchors: dict[str, Any] = {}
        for eid, pairs in sorted(self._anchor_values.items()):
            if base_anchors.get(eid) == pairs:
                reused_anchor_eids.append(eid)
            else:
                local_anchors[eid] = [list(p) for p in pairs]

        mod_acq_map = {r['acquisition_id']: r for r in self._acquisitions}
        reused_acq_eids = sorted({r['entity_id'] for aid, r in mod_acq_map.items() if base_acqs.get(aid) == r})
        reused_acq_eid_set = set(reused_acq_eids)
        removed_acq_ids = sorted(
            aid for aid, r in base_acqs.items()
            if r['entity_id'] in reused_acq_eid_set and mod_acq_map.get(aid) != r
        )
        local_acqs = [
            r for aid, r in sorted(mod_acq_map.items())
            if not (r['entity_id'] in reused_acq_eid_set and base_acqs.get(aid) == r)
        ]

        reused_eid_set = set(reused_eids)
        mod_stat_map = {(r['entity_id'], r['context']): r for r in self._stats}
        excluded_stat_keys = sorted(
            [eid, ctx] for (eid, ctx), br in base_stats.items()
            if eid in reused_eid_set and mod_stat_map.get((eid, ctx)) != br
        )
        local_stats = [
            r for (eid, ctx), r in sorted(mod_stat_map.items())
            if not (eid in reused_eid_set and base_stats.get((eid, ctx)) == r)
        ]

        rel_base = self.repository.relative_projection_base(base_resolved)

        payload = {
            'binding': {**self._projection_binding(), 'version': 2, 'overlay': True},
            'base_binding': {'path': rel_base, 'sha256': base_sha},
            'delta': {
                'reused_entity_ids': reused_eids,
                'local_entities': local_entities,
                'reused_anchor_entity_ids': reused_anchor_eids,
                'local_anchor_values': local_anchors,
                'reused_acquisition_entity_ids': reused_acq_eids,
                'removed_acquisition_ids': removed_acq_ids,
                'local_acquisitions': local_acqs,
                'excluded_stat_keys': excluded_stat_keys,
                'local_stats': local_stats,
                'local_facts': list(self._facts),
            },
        }
        fd, temporary = tempfile.mkstemp(prefix='.structured-ov-', suffix='.json', dir=ov_path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as handle:
                json.dump(payload, handle, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            os.replace(temporary, ov_path)
        finally:
            if Path(temporary).exists():
                Path(temporary).unlink()
        return ov_path

    def write_projection(self) -> Path:
        """Prepare immutable row/name postings as part of dataset construction."""
        path = self._projection_path()
        if path is None:
            raise ValueError('structured search preparation requires a selected repository file')
        if self.prepared:
            return path
        def mapping(value):
            if isinstance(value, Mapping):
                return dict(value)
            raise TypeError(f'unsupported structured projection value: {type(value).__name__}')
        payload = {'binding': self._projection_binding(), 'data': {key: getattr(self, key) for key in _PROJECTION_FIELDS}}
        fd, temporary = tempfile.mkstemp(prefix='.structured-', suffix='.json', dir=path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as handle:
                json.dump(payload, handle, ensure_ascii=False, separators=(',', ':'), default=mapping, allow_nan=False)
            os.replace(temporary, path)
        finally:
            if Path(temporary).exists():
                Path(temporary).unlink()
        return path

    def eligible_numeric_entities(self, request: SearchRequest) -> frozenset[str]:
        """Apply numeric bounds before any channel's candidate budget."""
        field = request.filters.stat_field
        if field not in self._stat_field_index or field == "requirements":
            raise ValueError("numeric bounds require a supported scalar stat_field")
        contexts = allowed_stat_contexts(request.stat_context)
        return frozenset(
            row["entity_id"] for index in self._stat_field_index[field]
            for row in (self._stats[index],)
            if row.get("context") in contexts and self._eligible(request, row["entity_id"]) is not None
            and numeric_bounds_allow(row, request.filters)
        )

    def _public_theme(self, row: Mapping[str, Any]) -> Mapping[str, Any]:
        if row.get("fact_type") != "theme_tag":
            return row
        if row.get("basis") == "game_text":
            return {}
        # P0 derives the fire subtype from title + description even for parameter facts.
        # The damage remains valid. Only a visible title can support a special subtype.
        subtype = row.get("subtype")
        if (row.get("basis") == "structured_mechanism" and row.get("theme") == "fire"
                and subtype in _THEME_TERMS and subtype != "fire"):
            entity = self._entities.get(row["entity_id"], {})
            if not any(subtype in _query_themes(_norm(entity.get(k))) for k in ("name_zh", "name_en")):
                return {**row, "subtype": None}
        return row

    def eligible_theme_entities(
        self, request: SearchRequest, explicit: StructuredFilters,
    ) -> frozenset[str] | None:
        """Apply caller-selected themes to every channel, including exact names."""
        shared = shared_game_search(request, self.repository)
        facts = [(row, self._public_theme(row) if shared else row) for row in self._facts
                 if row.get("fact_type") == "theme_tag" and row.get("include_in_build")]

        def known_tag(value: str, field: str, terms: Mapping[str, frozenset[str]]) -> bool:
            keys = set(terms) | {_norm(view.get(field)) for _, view in facts if view}
            return any(_field_matches(value, key, terms.get(key, frozenset())) for key in keys)

        # Subtype also carries non-theme classes. Include dataset-specific
        # labels even when no translation is registered for them.
        subtype = explicit.subtype
        owner_type = None
        if subtype and not known_tag(subtype, "subtype", _THEME_TERMS):
            owner_type = _norm(subtype)
            subtype = None
        selected_relation = shared and theme_relation(explicit.relation)
        if not explicit.theme and not subtype and not selected_relation:
            return None
        if request.stat_context == "pvp":
            return frozenset()
        relation = explicit.relation
        if relation and not selected_relation and not known_tag(relation, "relation", _RELATION_TERMS):
            relation = None
        matched = (
            row for row, view in facts
            if view and (owner := self._eligible(request, row["entity_id"])) is not None
            and (not owner_type or owner_type == owner["entity_type"])
            and _required_tags(view, theme=explicit.theme, subtype=subtype, relation=relation)
        )
        if request.filters._named_shared_weight:
            return frozenset(self._weight_tags(request, tuple(matched)))
        return frozenset(row["entity_id"] for row in matched)

    def matching_configurations(
        self, request: SearchRequest, branches: tuple[tuple[NumericPredicate, ...], ...],
    ) -> dict[str, tuple[dict[str, Any], ...]]:
        """Every conjunction is evaluated on one source row, never joined across forms."""
        allowed = request.allowed_entity_ids
        if allowed is not None and not allowed:
            return {}
        contexts = allowed_stat_contexts(request.stat_context)
        matches: dict[str, list[dict[str, Any]]] = defaultdict(list)
        rows = self._stats
        if allowed is not None and len(allowed) < len(self._entities):
            # Each stat has one owner. Restore source order across interleaved owners.
            by_entity = self._row_indexes["stats"]["by_entity"]
            positions = sorted(i for eid in allowed for i in by_entity.get(eid, ()))
            rows = (self._stats[i] for i in positions)
        for row in rows:
            eid = row['entity_id']
            if row.get('context') not in contexts or self._eligible(request, eid) is None:
                continue
            if not all(p.matches(row) for p in request.numeric_conditions) or not numeric_bounds_allow(row, request.filters):
                continue
            hit_branches = [i for i, branch in enumerate(branches) if all(p.matches(row) for p in branch)]
            if branches and not hit_branches:
                continue
            matches[eid].append({
                'stat_id': row['stat_id'], 'context': row.get('context'),
                'affinity': row.get('affinity'), 'upgrade_level': row.get('upgrade_level'),
                'branches': hit_branches,
                'values': {key: row.get(key) for key in ('weight', 'requirements', 'fp_cost', 'stamina_cost', 'status_buildup')},
            })
        return {eid: tuple(rows) for eid, rows in matches.items()}

    def entity_metadata(self, entity_id: str) -> Mapping[str, Any]:
        return self._entities.get(entity_id, {})

    def eligible_entity_ids(self, request: SearchRequest) -> frozenset[str]:
        allowed = request.allowed_entity_ids
        ids = allowed if allowed is not None and len(allowed) < len(self._entities) else self._entities
        return frozenset(eid for eid in ids if self._eligible(request, eid) is not None)

    @cached_property
    def _acquisition_offsets(self) -> dict[str, int]:
        # Cache only immutable source positions. Visibility may change between requests.
        return {row["acquisition_id"]: i for i, row in enumerate(self._acquisitions)}

    @cached_property
    def _disputed_place_fields(self) -> dict[int, str]:
        """Bind compact postings to the complete source rows once per immutable repository."""
        repo = self.repository
        if (getattr(repo, "public_only", False) or getattr(repo, "is_mod_guide", False)
                or getattr(repo, "_overlay_mode", False)):
            return {}
        by_entity = self._row_indexes["acquisitions"]["by_entity"]
        offsets = {i for eid in DISPUTED_PLACE_MEMBERS for i in by_entity.get(eid, ())}
        if not offsets:
            return {}
        lookup = getattr(repo, "acquisitions_for_entities", None)
        if callable(lookup):
            records = (row for batch in lookup(sorted(DISPUTED_PLACE_MEMBERS)).values() for row in batch)
        else:
            records = repo.iter_acquisitions()
        # The first request might already have corrected the acquisition method.
        if repairs := getattr(repo, "acquisition_repairs", None):
            records = map(repairs.original, records)
        conflicts = {row["acquisition_id"]: (row, field) for row in records
                     if (field := disputed_acquisition_field(row))}
        disputed = {}
        # Older compact rows can omit verification fields. An explicit disagreement
        # with the full record must never override a later review or a concrete place.
        for i in offsets:
            row = self._acquisitions[i]
            if conflict := conflicts.get(row["acquisition_id"]):
                source, field = conflict
                if all(value == source.get(key) for key, value in row.items()):
                    disputed[i] = field
        return disputed

    def _acquisition_rows(self) -> _AcquisitionRows:
        visibility = getattr(self.repository, "acquisition_visibility", None)
        if visibility is None:
            visibility = (None, getattr(self.repository, "excluded_acquisition_ids", ()))
        repairs, excluded = visibility
        rows = _AcquisitionRows(self._acquisitions, set(), {}, {})
        if repairs is not None:
            # A menu can keep its owner and ID while changing both region and location tokens.
            for old_id in (*repairs.replacements, *repairs.merchant_updates, *repairs.method_updates,
                           *repairs.withheld_merchant_places, *repairs.withheld_pickups):
                offset = self._acquisition_offsets.get(old_id)
                if offset is None:
                    continue
                row = repairs.project(self._acquisitions[offset])
                if row["acquisition_id"] not in excluded:
                    method_only = old_id in repairs.method_updates or old_id in repairs.withheld_pickups
                    changed = rows.method_updates if method_only else rows.replacements
                    changed[offset] = row
        if excluded:
            offsets = self._acquisition_offsets
            rows.hidden.update(offsets[key] for key in excluded if key in offsets)
            rows.hidden.difference_update(rows.replacements)
        for offset, field in self._disputed_place_fields.items():
            original = self._acquisitions[offset]
            row = rows[offset]
            if offset not in rows.hidden and row["acquisition_id"] == original["acquisition_id"]:
                rows.method_updates.pop(offset, None)
                rows.replacements[offset] = {**row, field: None}
        return rows

    def matching_acquisition_ids(
        self, request: SearchRequest, predicate: Callable[[Mapping[str, Any]], bool],
    ) -> dict[str, set[str]]:
        """Keep route identities for a later check against complete source rows."""
        matches: dict[str, set[str]] = {}
        allowed = request.allowed_entity_ids
        if allowed is not None and not allowed:
            return matches
        rows = self._acquisition_rows()
        if allowed is not None and len(allowed) < len(self._entities):
            # Retained pages recheck only their owners. A moved row has no posting under its new owner.
            by_entity = self._row_indexes["acquisitions"]["by_entity"]
            selected = {index for eid in allowed for index in by_entity.get(eid, ())}
            rows.update_postings(selected, lambda row: row["entity_id"] in allowed)
            indices = sorted(selected)
        else:
            indices = range(len(self._acquisitions))
        for index in indices:
            if index in rows.hidden:
                continue
            row = rows[index]
            eid = row["entity_id"]
            if self._eligible(request, eid) is not None and predicate(row):
                matches.setdefault(eid, set()).add(row["acquisition_id"])
        return matches

    def acquisition_keyword_matches(
        self, request: SearchRequest, terms: tuple[str, ...],
    ) -> tuple[Candidate, ...]:
        """Require one acquisition row to cover the region and every remaining clue."""
        regions = set(terms) & _REGION_TERMS.keys()
        clues = tuple(term for term in terms if term not in regions)
        if len(regions) != 1 or len(clues) < 2 or request.stat_context == "pvp":
            return ()
        region = next(iter(regions))
        region_names = tuple(_norm(value) for value in (region, *_REGION_TERMS[region]))
        site_query = any(term in _LOCATION_TERMS for term in clues)
        postings = self._acquisition_field_indexes["region"]
        indices = {index for name in region_names for token in _index_tokens(name) for index in postings.get(token, ())}

        def contains(text: str, term: str) -> bool:
            if term.isascii():
                return bool(re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text))
            return term in text

        matches: dict[str, Candidate] = {}
        rows = self._acquisition_rows()
        rows.update_postings(indices, lambda row: _norm(row.get("region")) in region_names)
        for index in sorted(indices):
            row = rows[index]
            eid = str(row["entity_id"])
            if _norm(row.get("region")) not in region_names or self._eligible(request, eid) is None:
                continue
            if request.filters.acquisition_type and not _acquisition_matches(
                request.filters.acquisition_type, row.get("acquisition_type"),
            ):
                continue
            location = _norm(row.get("location"))
            if not location:
                continue
            site = location.rsplit(" - ", 1)[-1]
            names = tuple(value for value, _ in self._anchor_values.get(eid, ()))
            if site_query:
                covered = all(any(contains(site, variant) for variant in
                                  (term, *_LOCATION_TERMS.get(term, ()), *_PLACE_DESCRIPTORS.get(term, ())))
                              for term in clues)
            else:
                covered = all(contains(location, term) or any(contains(name, term) for name in names)
                              for term in clues)
            if covered:
                matches.setdefault(eid, Candidate(
                    entity_id=eid, channel=self.channel,
                    matched_fields=("acquisition.region", "acquisition.location" if site_query else "acquisition.entity"),
                    raw_score=self.ranking.weight("structured_acquisition_location"),
                    evidence_ids=(str(row["acquisition_id"]),), build_id=self.repository.build_id,
                    reasons=("同一获取记录覆盖区域和其余关键词",),
                    diagnostics={"acquisition_keyword_match": True, "surface_matched_terms": terms},
                ))
        return tuple(matches.values())[:request.limit]

    def retrieve(self, request: SearchRequest | str, **kwargs: Any) -> tuple[Candidate, ...]:
        association_only = kwargs.pop("association_only", False)
        if type(association_only) is not bool:
            raise TypeError("association_only must be boolean")
        request = coerce_request(request, **kwargs)
        if request.allowed_entity_ids is not None and not request.allowed_entity_ids:
            return ()
        aggregates: dict[str, dict[str, Any]] = {}
        facts, acquisitions, stats = self._candidate_rows(
            request,
            association_only=association_only,
        )
        if request.filters._named_shared_weight:
            # The owner may have survived on a different, independently valid tag.
            verified = self._weight_tags(request, tuple(
                row for row in facts if row["entity_id"] in (request.allowed_entity_ids or ())
                and row.get("fact_type") == "theme_tag" and row.get("include_in_build")
            ))
            facts = tuple(row for row in facts if row in verified.get(row["entity_id"], ()))
        for row in facts:
            self._consider_fact(request, row, aggregates)
        for row in acquisitions:
            self._consider_acquisition(request, row, aggregates)
        for row in stats:
            self._consider_stat(request, row, aggregates)

        candidates: list[Candidate] = []
        # Only materialize the requested winners. Broad numeric filters can
        # match thousands of rows, whose diagnostic objects are never used.
        selected = sorted(aggregates.items(), key=lambda item: (-item[1]["score"], item[0]))[:request.limit]
        for entity_id, aggregate in selected:
            evidence_ids = tuple(dict.fromkeys(aggregate["evidence_ids"]))[: self.evidence_limit]
            rows = tuple(dict.fromkeys(aggregate["rows"]))[: self.evidence_limit]
            candidates.append(
                Candidate(
                    entity_id=entity_id,
                    channel=self.channel,
                    matched_fields=tuple(sorted(aggregate["matched_fields"])),
                    raw_score=float(aggregate["score"]),
                    evidence_ids=evidence_ids,
                    build_id=self.repository.build_id,
                    reasons=tuple(aggregate["reasons"]),
                    diagnostics={
                        "query": request.normalized_query,
                        "entity_type": self._entities[entity_id].get("entity_type", "unknown"),
                        "name_zh": self._entities[entity_id].get("name_zh"),
                        "name_en": self._entities[entity_id].get("name_en"),
                        "game_id": self._entities[entity_id].get("game_id"),
                        "identity_id": self._entities[entity_id].get("identity_id"),
                        "form_id": self._entities[entity_id].get("form_id"),
                        "identity_primary": self._entities[entity_id].get("identity_primary"),
                        "is_dlc": bool(self._entities[entity_id].get("is_dlc")),
                        "structured_rows": rows,
                        "stat_context": request.stat_context,
                        "content_scope": request.content_scope,
                        "ranking_config_version": self.ranking.config_version,
                        "ranking_config_sha256": self.ranking.sha256,
                        "evidence_count": len(evidence_ids),
                    },
                )
            )
        candidates.sort(key=lambda item: (-item.raw_score, item.entity_id))
        return tuple(candidates[: request.limit])

    def _eligible(self, request: SearchRequest, entity_id: str) -> dict[str, Any] | None:
        if request.allowed_entity_ids is not None and entity_id not in request.allowed_entity_ids:
            return None
        entity = self._entities.get(entity_id)
        if entity is None:
            return None
        if request.entity_types and entity["entity_type"] not in request.entity_types:
            return None
        if not content_scope_allows(entity.get("is_dlc"), request.content_scope):
            return None
        return entity

    def _build_row_index(
        self,
        rows: tuple[Mapping[str, Any], ...],
        *, tokenize: Callable[[Any], tuple[str, ...]] = _index_tokens,
    ) -> Mapping[str, Mapping[str, tuple[int, ...]]]:
        by_token: dict[str, list[int]] = {}
        by_entity: dict[str, list[int]] = {}
        skip_keys = _SKIP_INDEX_ROW_KEYS
        for index, row in enumerate(rows):
            entity_id = row.get("entity_id")
            if entity_id:
                eid_str = str(entity_id)
                e_bucket = by_entity.get(eid_str)
                if e_bucket is None:
                    by_entity[eid_str] = [index]
                elif e_bucket[-1] != index:
                    e_bucket.append(index)
            for key, value in row.items():
                if key in skip_keys or not isinstance(value, (str, int, float)):
                    continue
                for token in tokenize(value):
                    t_bucket = by_token.get(token)
                    if t_bucket is None:
                        by_token[token] = [index]
                    elif t_bucket[-1] != index:
                        t_bucket.append(index)
        return MappingProxyType(
            {
                "by_token": MappingProxyType(
                    {key: tuple(values) for key, values in by_token.items()}
                ),
                "by_entity": MappingProxyType(
                    {key: tuple(values) for key, values in by_entity.items()}
                ),
            }
        )

    def _build_field_index(
        self,
        rows: tuple[Mapping[str, Any], ...],
        field: str,
        *, tokenize: Callable[[Any], tuple[str, ...]] = _index_tokens,
    ) -> Mapping[str, tuple[int, ...]]:
        by_token: dict[str, list[int]] = {}
        for index, row in enumerate(rows):
            for token in tokenize(row.get(field)):
                t_bucket = by_token.get(token)
                if t_bucket is None:
                    by_token[token] = [index]
                elif t_bucket[-1] != index:
                    t_bucket.append(index)
        return MappingProxyType(
            {key: tuple(values) for key, values in by_token.items()}
        )

    def _build_entity_anchor_index(self) -> Mapping[str, tuple[str, ...]]:
        by_token: dict[str, list[str]] = {}
        for entity_id in sorted(self._entity_index_tokens):
            eid_str = str(entity_id)
            for token in self._entity_index_tokens[entity_id]:
                bucket = by_token.get(token)
                if bucket is None:
                    by_token[token] = [eid_str]
                elif bucket[-1] != eid_str:
                    bucket.append(eid_str)
        return MappingProxyType(
            {key: tuple(values) for key, values in by_token.items()}
        )

    def _build_entity_anchor_index_from_anchors(
        self,
        *, tokenize: Callable[[Any], tuple[str, ...]] = _index_tokens,
    ) -> Mapping[str, tuple[str, ...]]:
        by_token: dict[str, list[str]] = {}
        for entity_id in sorted(self._anchor_values):
            eid_str = str(entity_id)
            for value, _compact_v in self._anchor_values[entity_id]:
                for token in tokenize(value):
                    bucket = by_token.get(token)
                    if bucket is None:
                        by_token[token] = [eid_str]
                    elif bucket[-1] != eid_str:
                        bucket.append(eid_str)
        return MappingProxyType(
            {key: tuple(values) for key, values in by_token.items()}
        )

    @staticmethod
    def _is_entity_anchor_token(token: str) -> bool:
        if not token:
            return False
        if any("\u3400" <= character <= "\u9fff" for character in token):
            return len(token) >= 2
        return len(token) >= 3

    def _acquisition_query_field_terms(
        self,
        request: SearchRequest,
        field: str,
        mapping: Mapping[str, tuple[str, ...]],
    ) -> tuple[str, ...]:
        query = request.normalized_query
        terms: list[str] = []
        # Natural-language metadata cues, e.g. ``盖利德`` -> ``Caelid`` or
        # ``教堂`` -> ``church``.
        terms.extend(_query_aliases(query, mapping))
        for key, aliases in mapping.items():
            if _norm(key) in query:
                terms.append(key)
                terms.extend(aliases)
            if any(_norm(alias) in query for alias in aliases):
                terms.append(key)
                terms.extend(aliases)
        filter_value = getattr(request.filters, field, None)
        if filter_value is not None:
            value = str(filter_value)
            terms.append(value)
            terms.extend(mapping.get(_norm(value), ()))
        return tuple(dict.fromkeys(value for value in terms if _norm(value)))

    def _candidate_acquisition_rows(
        self,
        request: SearchRequest,
        rows: _AcquisitionRows,
    ) -> tuple[tuple[Mapping[str, Any], ...], bool]:
        """Return a narrow acquisition row set for P2.5 association lookup.

        The second return value says whether a recognized region/location
        cue allowed safe narrowing.  If it is false, callers retain the
        historical candidate-row path so theme-only and unfamiliar metadata
        queries do not lose P1 structured behavior.
        """

        field_terms = {
            field: self._acquisition_query_field_terms(
                request,
                field,
                _REGION_TERMS if field == "region" else _LOCATION_TERMS,
            )
            for field in ("region", "location")
        }
        field_tokens = {
            field: {token for term in terms for token in _index_tokens(term)}
            for field, terms in field_terms.items() if terms
        }
        selected = {
            offset for field, tokens in field_tokens.items() for token in tokens
            for offset in self._acquisition_field_indexes[field].get(token, ())
        }

        # Preserve entity-owned acquisition rows when a query names the item
        # in addition to a region/location.  This matters for multilingual
        # aliases whose acquisition row stores only English metadata.
        # A supplied method such as "chest" can also appear in an armor name.
        method = _norm(request.filters.acquisition_type)
        query_tokens = {
            token
            for value in _query_expansions(request)
            for token in _index_tokens(value)
            if token != method and self._is_entity_anchor_token(token)
        }
        anchor_ids = {
            entity_id
            for token in query_tokens
            for entity_id in self._entity_anchor_index.get(token, ())
        }
        if anchor_ids:
            selected.update(
                row_index
                for entity_id in anchor_ids
                for row_index in self._row_indexes["acquisitions"]["by_entity"].get(entity_id, ())
            )

        if not field_tokens and not anchor_ids:
            return (), False
        rows.update_postings(selected, lambda row: row["entity_id"] in anchor_ids or any(
            not tokens.isdisjoint(_index_tokens(row.get(field))) for field, tokens in field_tokens.items()
        ))
        return tuple(rows[index] for index in sorted(selected)), True

    def _candidate_rows(
        self,
        request: SearchRequest,
        *,
        association_only: bool = False,
    ) -> tuple[
        tuple[Mapping[str, Any], ...],
        tuple[Mapping[str, Any], ...],
        tuple[Mapping[str, Any], ...],
    ]:
        acquisitions = self._acquisition_rows()
        if association_only:
            acquisition_rows, narrowed = self._candidate_acquisition_rows(request, acquisitions)
            if narrowed:
                # P2.5's association route is only a narrow supplement.  Do
                # not let unrelated theme/stat rows consume its fixed
                # structured fetch budget.
                return (), acquisition_rows, ()

        query_tokens: set[str] = set()
        for value in _query_expansions(request):
            query_tokens.update(_index_tokens(value))
        entity_ids: set[str] = {
            entity_id for token in query_tokens
            for entity_id in self._entity_anchor_index.get(token, ())
        }
        row_sets: dict[str, set[int]] = {}
        rows_by_name = {
            "facts": self._facts,
            "acquisitions": acquisitions,
            "stats": self._stats,
        }
        indexes = self._row_indexes
        if self._facts and shared_game_search(request, self.repository):
            # Keep the original offsets for live weight verification. Hidden postings must
            # neither seed an owner nor return when expanding a title or numeric match.
            public = self._build_row_index(tuple(self._public_theme(row) for row in self._facts))
            indexes = {**indexes, "facts": public}
        for name, rows in rows_by_name.items():
            index = indexes[name]
            selected: set[int] = set()
            by_token = index["by_token"]
            for token in query_tokens:
                selected.update(by_token.get(token, ()))
            if name == "facts":
                # A translated alias need not appear in the indexed evidence.
                for text in (request.normalized_query, request.filters.theme, request.filters.subtype,
                             request.filters.relation):
                    if text:
                        for key in _query_themes(_norm(text)) | _query_relations(_norm(text)):
                            selected.update(by_token.get(key, ()))
            if name == "acquisitions":
                acquisitions.update_tokens(selected, query_tokens)
            for row_index in selected:
                entity_id = str(rows[row_index].get("entity_id") or "")
                if entity_id:
                    entity_ids.add(entity_id)
            row_sets[name] = selected

        stat_field = request.filters.stat_field
        if stat_field:
            selected_stats = set(self._stat_field_index.get(stat_field, ()))
            selector_terms = next(
                (
                    terms
                    for cue, terms in _STAT_ENTITY_SELECTORS.items()
                    if _norm(cue) in request.normalized_query
                ),
                (),
            )
            if selector_terms:
                selected_stats = {
                    index
                    for index in selected_stats
                    if any(
                        _norm(term)
                        in _norm(
                            " ".join(
                                str(value or "")
                                for value in (
                                    self._entities.get(
                                        str(self._stats[index].get("entity_id") or ""), {}
                                    ).get("name_zh"),
                                    self._entities.get(
                                        str(self._stats[index].get("entity_id") or ""), {}
                                    ).get("name_en"),
                                )
                            )
                        )
                        for term in selector_terms
                    )
                }
            # An explicit mechanism filter owns this structured pass. Theme
            # and acquisition rows must not leak in merely because they share
            # a common query token such as “火” or “大”.
            row_sets["facts"].clear()
            row_sets["acquisitions"].clear()
            row_sets["stats"] = selected_stats
            entity_ids.clear()

        # An entity anchor should expose every owned structured row, even if
        # the row itself contains no copy of the display name.
        if entity_ids and not stat_field:
            for name in row_sets:
                row_sets[name].update(
                    index
                    for entity_id in entity_ids
                    for index in indexes[name]["by_entity"].get(entity_id, ())
                )
            acquisitions.update_postings(
                row_sets["acquisitions"], lambda row: row["entity_id"] in entity_ids,
            )
        return tuple(
            tuple(rows[index] for index in sorted(row_sets[name]))
            for name, rows in rows_by_name.items()
        )  # type: ignore[return-value]

    def _entity_anchor(self, entity_id: str, query: str) -> str | None:
        compact_query = _compact(query)
        matches = [
            value for value, compact in self._anchor_values[entity_id]
            if compact in compact_query
        ]
        return max(matches, key=lambda value: (len(value), value)) if matches else None

    def _add(
        self,
        aggregates: dict[str, dict[str, Any]],
        *,
        entity_id: str,
        score: float,
        fields: tuple[str, ...],
        evidence_id: str,
        reason: str,
        row_kind: str,
    ) -> None:
        current = aggregates.setdefault(
            entity_id,
            {"score": 0.0, "matched_fields": set(), "evidence_ids": [], "reasons": [], "rows": []},
        )
        current["score"] = max(float(current["score"]), score) + (0.01 if current["evidence_ids"] else 0.0)
        current["matched_fields"].update(fields)
        if evidence_id not in current["evidence_ids"]:
            current["evidence_ids"].append(evidence_id)
        if reason not in current["reasons"]:
            current["reasons"].append(reason)
        if row_kind not in current["rows"]:
            current["rows"].append(row_kind)

    def matching_theme_facts(self, request: SearchRequest, entity_id: str) -> tuple[Mapping[str, Any], ...]:
        """Inspect an owner's matching projection rows before score and evidence limits."""
        indices = self._row_indexes["facts"]["by_entity"].get(entity_id, ())
        rows = (self._facts[index] for index in indices)
        matched = tuple(row for row in rows if self._fact_fields(request, row))
        if request.filters._named_shared_weight:
            matched = self._weight_tags(request, matched).get(entity_id, ())
        if shared_game_search(request, self.repository):
            return tuple(self._public_theme(row) for row in matched)
        return matched

    def _weight_tags(
        self, request: SearchRequest, rows: tuple[Mapping[str, Any], ...],
    ) -> dict[str, tuple[Mapping[str, Any], ...]]:
        tags: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for row in rows:
            tags[row["entity_id"]].append(row)
        positions = self._row_indexes["stats"]["by_entity"]
        stats = {eid: tuple(self._stats[i] for i in positions.get(eid, ())
                            if self._stats[i].get("context") == "shared") for eid in tags}
        return verified_weight_tags(
            self.repository, tags, stats,
            public=not request.allow_local_descriptions or getattr(self.repository, "public_only", False),
        )

    def _fact_fields(self, request: SearchRequest, row: Mapping[str, Any]) -> tuple[str, ...]:
        if request.stat_context == "pvp":
            # An explicit PvP request must not silently fall back to
            # context-free theme/acquisition rows.
            return ()
        if shared_game_search(request, self.repository):
            row = self._public_theme(row)
        if row.get("fact_type") != "theme_tag" or not row.get("include_in_build"):
            return ()
        entity = self._eligible(request, str(row["entity_id"]))
        if entity is None:
            return ()
        query = request.normalized_query
        filters = request.filters
        # The planner also uses subtype for a result class ("types of weapons").
        # Such a class restricts the owner and supplies no theme evidence.
        subtype_filter = filters.subtype
        if subtype_filter in request.entity_types and subtype_filter == entity.get("entity_type"):
            subtype_filter = None
        hits = _required_tags(row, theme=filters.theme, subtype=subtype_filter, relation=filters.relation)
        if hits is None:
            return ()
        themes = _query_themes(query)
        for name, field, required, aliases, cues in (
            ("theme", "theme", filters.theme, _THEME_TERMS, themes),
            ("theme.subtype", "subtype", subtype_filter, _THEME_TERMS, themes),
            ("theme.relation", "relation", filters.relation, _RELATION_TERMS, _query_relations(query)),
        ):
            value = _norm(row.get(field))
            if not required and (value in cues or (
                    value and value not in aliases and value in _ASCII_TOKEN_RE.findall(query)
            )):
                hits.append(name)
        evidence = _norm(row.get("evidence"))
        if not hits and evidence and _row_text_matches(query, (evidence,)):
            hits.append("theme.evidence")
        return tuple(dict.fromkeys(hits))

    def _consider_fact(self, request: SearchRequest, row: dict[str, Any], aggregates: dict[str, dict[str, Any]]) -> None:
        hits = self._fact_fields(request, row)
        if not hits:
            return
        score = max(
            self.ranking.weight(
                {"theme": "structured_theme", "theme.subtype": "structured_theme_subtype", "theme.relation": "structured_theme_relation", "theme.evidence": "structured_theme"}[hit]
            )
            for hit in hits
        )
        anchor = self._entity_anchor(str(row["entity_id"]), request.normalized_query)
        if anchor:
            score += self._anchor_bonus(anchor)
        self._add(
            aggregates,
            entity_id=str(row["entity_id"]),
            score=score,
            fields=hits,
            evidence_id=str(row["fact_id"]),
            reason=f"结构化主题命中: {', '.join(hits)}",
            row_kind=f"fact:{row['fact_id']}",
        )

    def _consider_acquisition(self, request: SearchRequest, row: dict[str, Any], aggregates: dict[str, dict[str, Any]]) -> None:
        if request.stat_context == "pvp":
            return
        entity_id = str(row["entity_id"])
        if self._eligible(request, entity_id) is None:
            return
        query = request.normalized_query
        filters = request.filters
        anchor = self._entity_anchor(entity_id, query)
        hits: list[str] = []
        for name, field, required, mapping in (
            ("acquisition.location", "location", filters.location, _LOCATION_TERMS),
            ("acquisition.region", "region", filters.region, _REGION_TERMS),
            ("acquisition.type", "acquisition_type", filters.acquisition_type, {}),
        ):
            aliases = mapping.get(_norm(required), ()) if required else _query_aliases(query, mapping)
            if _acquisition_matches(required or query, row.get(field), aliases):
                hits.append(name)
            elif required:
                return
        if anchor:
            hits.append("acquisition.entity")
        if not hits:
            return
        score_map = {
            "acquisition.location": "structured_acquisition_location",
            "acquisition.region": "structured_acquisition_region",
            "acquisition.type": "structured_acquisition_type",
            "acquisition.entity": "structured_acquisition_entity",
        }
        score = max(self.ranking.weight(score_map[hit]) for hit in hits)
        if anchor:
            score += self._anchor_bonus(anchor)
        self._add(
            aggregates,
            entity_id=entity_id,
            score=score,
            fields=tuple(hits),
            evidence_id=str(row["acquisition_id"]),
            reason=f"结构化获取命中: {', '.join(hits)}",
            row_kind=f"acquisition:{row['acquisition_id']}",
        )

    def _consider_stat(self, request: SearchRequest, row: dict[str, Any], aggregates: dict[str, dict[str, Any]]) -> None:
        context = str(row.get("context") or "")
        if context not in allowed_stat_contexts(request.stat_context):
            return
        entity_id = str(row["entity_id"])
        if self._eligible(request, entity_id) is None:
            return
        filters = request.filters
        field = filters.stat_field
        if field and field not in self._stat_field_index:
            raise ValueError(f"unsupported stat_field: {field}")
        if field:
            value = _stat_value(row, field)
            if field == "requirements":
                if not isinstance(value, dict) or not value:
                    return
                if filters.stat_min is not None or filters.stat_max is not None:
                    raise ValueError("stat_min/stat_max cannot be used with requirements")
            else:
                if not isinstance(value, (int, float)):
                    return
                if filters.stat_min is not None and value < filters.stat_min:
                    return
                if filters.stat_max is not None and value > filters.stat_max:
                    return
        query = request.normalized_query
        anchor = self._entity_anchor(entity_id, query)
        query_stat = bool(field) or any(_norm(cue) in query for cue in _STAT_CUES)
        # A bare numeric cue such as "重量" has no safe entity scope.  It is
        # intentionally not a wildcard over every stat row.
        if not anchor and not field:
            return
        hits: list[str] = []
        if anchor:
            hits.append("stat.entity")
        if field or query_stat:
            hits.append("stat.value")
        score = max(
            self.ranking.weight("structured_stat_name") if hit == "stat.entity" else self.ranking.weight("structured_stat")
            for hit in hits
        )
        if anchor:
            score += self._anchor_bonus(anchor)
        self._add(
            aggregates,
            entity_id=entity_id,
            score=score,
            fields=tuple(hits),
            evidence_id=str(row["stat_id"]),
            reason=(
                f"结构化数值命中: {', '.join(hits)}; field={field or 'unspecified'}; "
                f"context={context}"
            ),
            row_kind=f"stat:{row['stat_id']}",
        )

    def _anchor_bonus(self, anchor: str) -> float:
        # Longer exact name/alias anchors are more specific than a shared
        # short alias such as "火焰啊"; this is still a channel-local weight.
        length_factor = 1.0 + min(len(_compact(anchor)), 24) / 24.0
        return self.ranking.weight("structured_acquisition_entity", 0.0) * length_factor


def _projection_rules() -> str:
    """Bind materialized rows and postings independently of request-time options."""
    builder = StructuredRetriever
    functions = (
        normalize_query, _norm, _compact, _stat_value, _index_tokens, _make_build_tokenizer,
        builder.__init__, builder._build_row_index, builder._build_field_index,
        builder._build_entity_anchor_index, builder._build_entity_anchor_index_from_anchors,
        builder.write_projection, builder.write_overlay_projection,
    )
    inputs = (
        _PROJECTION_FIELDS, sorted(_SKIP_INDEX_ROW_KEYS), sorted(_NESTED_STAT_FIELDS),
        [(pattern.pattern, pattern.flags) for pattern in (_ASCII_TOKEN_RE, _CJK_RUN_RE)],
        [inspect.getsource(fn) for fn in functions],
    )
    return hashlib.sha256(json.dumps(inputs, separators=(",", ":")).encode()).hexdigest()


_PROJECTION_RULES = _projection_rules()
_VERIFIED_V1_WRITER = "0bea0c9a6f23294eee53a3dfa956051e979876305ec0496615099f6b73885160"


def _matches_binding(actual: Any, expected: Mapping[str, Any]) -> bool:
    if not isinstance(actual, dict) or actual.keys() != expected.keys():
        return False
    if any(type(actual[key]) is not type(value) or actual[key] != value
           for key, value in expected.items() if key != "rules"):
        return False
    return actual["rules"] == expected["rules"] or (
        expected["rules"] == _VERIFIED_V1_WRITER and actual["rules"] in _COMPATIBLE_STRUCTURED_V1_RULES
    )


__all__ = ["StructuredRetriever"]

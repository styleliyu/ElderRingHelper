"""Structured theme, acquisition and numeric-stat retrieval."""

from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import logging
import os
import tempfile
from functools import lru_cache
from collections.abc import Callable, Mapping
from types import MappingProxyType
from pathlib import Path
import re
from typing import Any

from elden_rag.retrieval.base import (
    Candidate,
    SearchRequest,
    StructuredFilters,
    allowed_stat_contexts,
    coerce_request,
    content_scope_allows,
    normalize_query,
    numeric_bounds_allow,
)
from elden_rag.retrieval.ranking import RankingConfig, load_ranking_config
from elden_rag.storage.repository import ReadOnlyRepository
from elden_rag.retrieval.conditions import NumericPredicate


_ROOT = Path(__file__).resolve().parents[3]
_PROJECTION_FIELDS = ('_entities', '_anchor_values', '_facts', '_acquisitions', '_stats', '_row_indexes',
                      '_stat_field_index', '_acquisition_field_indexes', '_entity_anchor_index', '_index_stats')
_CJK_OR_WORD = re.compile(r"[^\w\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002FA1F]+", re.UNICODE)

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
    normalized = _norm(value)
    if normalized and (normalized in query or query in normalized):
        return True
    normalized_query = _norm(query)
    return any(
        term
        and (
            _norm(term) in normalized_query
            or normalized_query in _norm(term)
            or _norm(term) in normalized
            or normalized in _norm(term)
        )
        for term in translations
    )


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


def _query_has_any(query: str, terms: frozenset[str]) -> bool:
    return any(_norm(term) in query for term in terms)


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
    values: set[str] = set(re.findall(r"[a-z0-9_]+", normalized))
    for run in re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002FA1F]+", normalized):
        values.add(run)
        values.update(run[index : index + 1] for index in range(len(run)))
        for size in (2, 3, 4):
            values.update(run[index : index + size] for index in range(max(0, len(run) - size + 1)))
    return tuple(value for value in values if value)


def _index_row_values(row: Mapping[str, Any]) -> tuple[Any, ...]:
    values: list[Any] = []
    for key, value in row.items():
        if key in {"source_refs", "payload", "requirements", "prerequisites", "source_tags"}:
            continue
        if isinstance(value, (str, int, float)):
            values.append(value)
    return tuple(values)


class StructuredRetriever:
    """Read facts, acquisition rows and safe numeric contexts from SQLite.

    The channel never infers a relationship from text co-occurrence.  It only
    emits rows owned by the structured ``facts``, ``acquisitions`` and ``stats``
    tables and keeps each source row ID in ``evidence_ids``.
    """

    channel = "structured"

    def __init__(
        self,
        repository: ReadOnlyRepository,
        *,
        ranking_config: RankingConfig | None = None,
        ranking_config_path: Path | str | None = None,
        evidence_limit: int = 12,
        use_prepared: bool = True,
    ) -> None:
        if evidence_limit < 1 or evidence_limit > 10000:
            raise ValueError("evidence_limit must be between 1 and 10000")
        self.repository = repository
        self.ranking = ranking_config or load_ranking_config(
            ranking_config_path or _ROOT / "config" / "rag" / "ranking.toml"
        )
        self.evidence_limit = evidence_limit
        self.prepared = False
        if use_prepared and self._open_prepared():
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
        # The bounded cache is local: it does not remain resident for queries.
        index_tokens = lru_cache(maxsize=8192, typed=True)(_index_tokens)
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

    def _projection_binding(self) -> dict[str, Any]:
        rules = ''.join(path.read_text(encoding='utf-8') for path in (Path(__file__), Path(__file__).with_name('base.py')))
        return {'version': 1, 'build_id': self.repository.build_id,
                'database_sha256': getattr(self.repository, 'manifest', {}).get('database_sha256'),
                'public_only': bool(getattr(self.repository, 'public_only', False)),
                'rules': hashlib.sha256(rules.encode('utf-8')).hexdigest()}

    def _open_prepared(self) -> bool:
        path = self._projection_path()
        if path is None or not path.is_file():
            return False
        try:
            payload = json.loads(path.read_text(encoding='utf-8'))
            if payload.get('binding') != self._projection_binding():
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
            self.prepared = True
            return True
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            logging.getLogger(__name__).warning('Prepared structured search is invalid; rebuilding from the selected repository')
            return False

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

    def matching_configurations(
        self, request: SearchRequest, branches: tuple[tuple[NumericPredicate, ...], ...],
    ) -> dict[str, tuple[dict[str, Any], ...]]:
        """Every conjunction is evaluated on one source row, never joined across forms."""
        contexts = allowed_stat_contexts(request.stat_context)
        matches: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in self._stats:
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
        return frozenset(eid for eid in self._entities if self._eligible(request, eid) is not None)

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
        for index in sorted(indices):
            row = self._acquisitions[index]
            eid = str(row["entity_id"])
            if _norm(row.get("region")) not in region_names or self._eligible(request, eid) is None:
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
        aggregates: dict[str, dict[str, Any]] = {}
        facts, acquisitions, stats = self._candidate_rows(
            request,
            association_only=association_only,
        )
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
        by_token: dict[str, set[int]] = defaultdict(set)
        by_entity: dict[str, set[int]] = defaultdict(set)
        for index, row in enumerate(rows):
            entity_id = str(row.get("entity_id") or "")
            if entity_id:
                by_entity[entity_id].add(index)
            for value in _index_row_values(row):
                for token in tokenize(value):
                    by_token[token].add(index)
        return MappingProxyType(
            {
                "by_token": MappingProxyType(
                    {key: tuple(sorted(values)) for key, values in by_token.items()}
                ),
                "by_entity": MappingProxyType(
                    {key: tuple(sorted(values)) for key, values in by_entity.items()}
                ),
            }
        )

    def _build_field_index(
        self,
        rows: tuple[Mapping[str, Any], ...],
        field: str,
        *, tokenize: Callable[[Any], tuple[str, ...]] = _index_tokens,
    ) -> Mapping[str, tuple[int, ...]]:
        by_token: dict[str, set[int]] = defaultdict(set)
        for index, row in enumerate(rows):
            for token in tokenize(row.get(field)):
                by_token[token].add(index)
        return MappingProxyType(
            {key: tuple(sorted(values)) for key, values in by_token.items()}
        )

    def _build_entity_anchor_index(self) -> Mapping[str, tuple[str, ...]]:
        by_token: dict[str, set[str]] = defaultdict(set)
        for entity_id, tokens in self._entity_index_tokens.items():
            for token in tokens:
                by_token[token].add(str(entity_id))
        return MappingProxyType(
            {key: tuple(sorted(values)) for key, values in by_token.items()}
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
        selected: set[int] = set()
        narrowed = False
        for field, terms in field_terms.items():
            if not terms:
                continue
            narrowed = True
            index = self._acquisition_field_indexes[field]
            for term in terms:
                for token in _index_tokens(term):
                    selected.update(index.get(token, ()))

        # Preserve entity-owned acquisition rows when a query names the item
        # in addition to a region/location.  This matters for multilingual
        # aliases whose acquisition row stores only English metadata.
        query_tokens = {
            token
            for value in _query_expansions(request)
            for token in _index_tokens(value)
            if self._is_entity_anchor_token(token)
        }
        anchor_ids = {
            entity_id
            for token in query_tokens
            for entity_id in self._entity_anchor_index.get(token, ())
        }
        if anchor_ids:
            narrowed = True
            selected.update(
                row_index
                for entity_id in anchor_ids
                for row_index in self._row_indexes["acquisitions"]["by_entity"].get(entity_id, ())
            )

        if not narrowed:
            return (), False
        rows = self._acquisitions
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
        if association_only:
            acquisition_rows, narrowed = self._candidate_acquisition_rows(request)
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
            "acquisitions": self._acquisitions,
            "stats": self._stats,
        }
        for name, rows in rows_by_name.items():
            index = self._row_indexes[name]
            selected: set[int] = set()
            by_token = index["by_token"]
            for token in query_tokens:
                selected.update(by_token.get(token, ()))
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
                    for index in self._row_indexes[name]["by_entity"].get(entity_id, ())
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

    def _consider_fact(self, request: SearchRequest, row: dict[str, Any], aggregates: dict[str, dict[str, Any]]) -> None:
        if request.stat_context == "pvp":
            # An explicit PvP request must not silently fall back to
            # context-free theme/acquisition rows.
            return
        if row.get("fact_type") != "theme_tag" or not row.get("include_in_build"):
            return
        entity = self._eligible(request, str(row["entity_id"]))
        if entity is None:
            return
        query = request.normalized_query
        filters = request.filters
        theme = str(row.get("theme") or "")
        subtype = str(row.get("subtype") or "")
        relation = str(row.get("relation") or "")
        explicit = filters.theme or filters.subtype or filters.relation
        if filters.theme and not _field_matches(
            _norm(filters.theme), theme, _THEME_TERMS.get(theme, frozenset())
        ):
            return
        if filters.subtype and not _field_matches(
            _norm(filters.subtype), subtype, _THEME_TERMS.get(subtype, frozenset())
        ):
            return
        if filters.relation and not _field_matches(
            _norm(filters.relation), relation, _RELATION_TERMS.get(relation, frozenset())
        ):
            return
        hits: list[str] = []
        if filters.theme:
            # The row/filter match was established above.  Coverage passes
            # may intentionally remove the cue from request.query, so an
            # explicit structured filter must not require the text to repeat
            # its canonical value a second time.
            if _field_matches(_norm(filters.theme), theme, _THEME_TERMS.get(theme, frozenset())):
                hits.append("theme")
        elif not filters.theme and (_field_matches(query, theme, _THEME_TERMS.get(theme, frozenset())) or _query_has_any(query, _THEME_TERMS.get(theme, frozenset()))):
            hits.append("theme")
        if filters.subtype:
            if _field_matches(_norm(filters.subtype), subtype, _THEME_TERMS.get(subtype, frozenset())):
                hits.append("theme.subtype")
        elif not filters.subtype and (_field_matches(query, subtype, _THEME_TERMS.get(subtype, frozenset())) or _query_has_any(query, _THEME_TERMS.get(subtype, frozenset()))):
            hits.append("theme.subtype")
        if filters.relation:
            if _field_matches(_norm(filters.relation), relation, _RELATION_TERMS.get(relation, frozenset())):
                hits.append("theme.relation")
        elif not filters.relation and (_field_matches(query, relation, _RELATION_TERMS.get(relation, frozenset())) or _query_has_any(query, _RELATION_TERMS.get(relation, frozenset()))):
            hits.append("theme.relation")
        evidence = _norm(row.get("evidence"))
        if not hits and evidence and _row_text_matches(query, (evidence,)):
            hits.append("theme.evidence")
        if not hits or (explicit and not hits):
            return
        score = max(
            self.ranking.weight(
                {"theme": "structured_theme", "theme.subtype": "structured_theme_subtype", "theme.relation": "structured_theme_relation", "theme.evidence": "structured_theme"}[hit]
            )
            for hit in hits
        )
        anchor = self._entity_anchor(str(row["entity_id"]), query)
        if anchor:
            score += self._anchor_bonus(anchor)
        self._add(
            aggregates,
            entity_id=str(row["entity_id"]),
            score=score,
            fields=tuple(hits),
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
        row_location = _norm(row.get("location"))
        query_location_aliases = _query_aliases(query, _LOCATION_TERMS)
        query_region_aliases = _query_aliases(query, _REGION_TERMS)
        region_filter_aliases = frozenset(_REGION_TERMS.get(_norm(filters.region), ()))
        location_filter_aliases = frozenset(_LOCATION_TERMS.get(_norm(filters.location), ()))
        hits: list[str] = []
        if filters.location and not _field_matches(
            _norm(filters.location),
            row.get("location"),
            location_filter_aliases,
        ):
            return
        if filters.region and not _field_matches(
            _norm(filters.region),
            row.get("region"),
            region_filter_aliases,
        ):
            return
        if filters.acquisition_type and not _field_matches(
            _norm(filters.acquisition_type), row.get("acquisition_type")
        ):
            return
        if filters.location and _field_matches(_norm(filters.location), row.get("location")):
            hits.append("acquisition.location")
        elif not filters.location and row.get("location") and (
            _field_matches(query, row["location"])
            or any(_norm(alias) in row_location for alias in query_location_aliases)
        ):
            hits.append("acquisition.location")
        if filters.region and _field_matches(
            _norm(filters.region),
            row.get("region"),
            region_filter_aliases,
        ):
            hits.append("acquisition.region")
        elif not filters.region and row.get("region") and (
            _field_matches(query, row["region"])
            or any(_norm(alias) in _norm(row.get("region")) for alias in query_region_aliases)
        ):
            hits.append("acquisition.region")
        if filters.acquisition_type and _field_matches(_norm(filters.acquisition_type), row.get("acquisition_type")):
            hits.append("acquisition.type")
        elif not filters.acquisition_type and row.get("acquisition_type") and _field_matches(query, row["acquisition_type"]):
            hits.append("acquisition.type")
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


__all__ = ["StructuredRetriever"]

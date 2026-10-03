"""Read-only, bounded service for reviewed character relationship graphs."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import re
from typing import Any
import unicodedata

from elden_rag.domain.character_directory import (
    CharacterDirectory,
    CharacterDirectoryCoverage,
    CharacterDirectoryNode,
    CharacterDirectoryRequest,
)
from elden_rag.domain.entry_detail import DetailSourceRef
from elden_rag.domain.relation_graph import (
    RELATION_GRAPH_SCHEMA_VERSION,
    RELATION_GRAPH_SCOPE,
    RelationGraph,
    RelationGraphCoverage,
    RelationGraphEdge,
    RelationGraphEvidence,
    RelationGraphNode,
    RelationGraphRequest,
)
from elden_rag.retrieval.pagination import filter_hash, paginate


class RelationGraphNotFound(LookupError):
    """Raised when the graph center entity is not present in the active build."""


class RelationGraphDataError(RuntimeError):
    """Raised when a stored reviewed relation cannot be safely projected."""


class RelationGraphService:
    """Build a one- or two-hop graph from the repository's reviewed edges.

    The service treats all stored rows as incident adjacency for discovery so
    an incoming directed relationship is still visible from its target.  It
    never synthesizes a reverse row: edge endpoints and directionality always
    remain exactly as stored in the reviewed data.
    """

    DEFAULT_DEPTH = 1
    MAX_DEPTH = 2
    DEFAULT_LIMIT = 50
    MAX_LIMIT = 200
    _WINDOWS_PATH = re.compile(r"(?i)(?<![\w])(?:[a-z]:[\\/]|\\\\)[^\s\"']+")
    FROZEN_CANDIDATE_COUNT = 484
    RELATION_TYPES = frozenset({
        "same_identity", "child_of", "sibling_of", "spouse_of", "serves",
        "mentor_of", "hostile_to", "quest_associated_with",
        "key_event_co_participant", "allied_with", "family_of", "associated_with",
        "consort_of", "friend_of", "companion_of",
    })

    def __init__(self, search_service_or_repository: Any) -> None:
        if search_service_or_repository is None:
            raise TypeError("RelationGraphService requires a search service or repository")
        repository = getattr(search_service_or_repository, "repository", None)
        self.search_service = (
            search_service_or_repository if repository is not None else None
        )
        self.repository = repository or search_service_or_repository

    @property
    def build_id(self) -> str:
        value = getattr(self.repository, "build_id", None)
        text = self._safe_text(value)
        return text or "unbound-build"

    @property
    def profile(self) -> str:
        value = getattr(self.search_service, "profile", None)
        value = getattr(value, "value", value)
        if value is None:
            try:
                value = getattr(self.repository, "manifest", {}).get("profile")
            except Exception:
                value = None
        text = self._safe_text(value)
        if text:
            return text
        return "public-demo" if bool(getattr(self.repository, "public_only", False)) else "local-full"

    @property
    def is_public_profile(self) -> bool:
        return self.profile == "public-demo" or bool(
            getattr(self.repository, "public_only", False)
        )

    def get_graph(
        self,
        request: RelationGraphRequest | Mapping[str, Any] | str,
    ) -> RelationGraph:
        """Return one bounded page of the reviewed relationship subgraph."""

        normalized = self._coerce_request(request)
        center_entity = self.repository.get_entity(normalized.entity_id)
        if center_entity is None:
            raise RelationGraphNotFound(normalized.entity_id)

        center_id = normalized.entity_id
        relation_paths, node_distances, node_paths = self._discover(
            center_id,
            depth=normalized.depth,
        )
        endpoint_ids = {
            endpoint
            for row, _depth, _path in relation_paths.values()
            for endpoint in (
                self._safe_text(row.get("source_entity_id")),
                self._safe_text(row.get("target_entity_id")),
            )
            if endpoint
        }
        entity_rows = self._load_entities(
            (center_id, *sorted(endpoint_ids)),
            center_entity=center_entity,
        )

        edges: list[RelationGraphEdge] = []
        for relationship_id in sorted(relation_paths):
            row, edge_depth, path = relation_paths[relationship_id]
            source_id = self._safe_text(row.get("source_entity_id"))
            target_id = self._safe_text(row.get("target_entity_id"))
            if not source_id or not target_id:
                continue
            if source_id not in entity_rows or target_id not in entity_rows:
                continue
            if any(node_id not in entity_rows for node_id in path):
                continue
            try:
                edges.append(self._edge(row, depth=edge_depth, path=path))
            except (TypeError, ValueError) as exc:
                raise RelationGraphDataError(
                    f"reviewed relationship cannot be projected: {relationship_id}"
                ) from exc

        edges.sort(key=self.edge_sort_key)
        binding = filter_hash(
            {
                "schema_version": RELATION_GRAPH_SCHEMA_VERSION,
                "scope": RELATION_GRAPH_SCOPE,
                "entity_id": center_id,
                "depth": normalized.depth,
            }
        )
        page = paginate(
            edges,
            limit=normalized.limit,
            cursor=normalized.cursor,
            build_id=self.build_id,
            filter_hash_value=binding,
            group="relation_graph",
            key=self.edge_sort_key,
        )

        page_node_ids = {center_id}
        for edge in page.items:
            page_node_ids.update(edge.path)
        nodes = tuple(
            sorted(
                (
                    self._node(
                        entity_rows[node_id],
                        distance=node_distances.get(node_id, 0 if node_id == center_id else 1),
                        is_center=node_id == center_id,
                    )
                    for node_id in page_node_ids
                    if node_id in entity_rows
                ),
                key=lambda node: (node.distance, node.entity_id),
            )
        )
        center_node = next(node for node in nodes if node.entity_id == center_id)
        total_reviewed = self._reviewed_relation_count(default=len(edges))
        coverage = RelationGraphCoverage(
            reviewed_relation_count=total_reviewed,
            reachable_relation_count=page.total,
            returned_relation_count=len(page.items),
            requested_depth=normalized.depth,
            is_complete=page.next_cursor is None,
            is_truncated=page.next_cursor is not None,
            note=self._coverage_note(
                center_id,
                reachable_count=page.total,
                has_more=page.next_cursor is not None,
            ),
        )
        return RelationGraph(
            build_id=self.build_id,
            profile=self.profile,
            status="ok" if page.total else "empty",
            center_entity_id=center_id,
            center=center_node,
            nodes=nodes,
            edges=tuple(page.items),
            depth=normalized.depth,
            limit=normalized.limit,
            total_edges=page.total,
            next_cursor=page.next_cursor,
            coverage=coverage,
        )

    def get_character_directory(
        self,
        request: CharacterDirectoryRequest | Mapping[str, Any] | None = None,
    ) -> CharacterDirectory:
        """Page the current build's candidates without inventing review results."""

        if request is None:
            normalized = CharacterDirectoryRequest()
        elif isinstance(request, CharacterDirectoryRequest):
            normalized = request
        else:
            normalized = CharacterDirectoryRequest.model_validate(request)
        if normalized.relation_type is not None and normalized.relation_type not in self.RELATION_TYPES:
            raise ValueError("unknown relation type")

        candidate_query = getattr(self.repository, "character_directory_candidates", None)
        if callable(candidate_query):
            rows = tuple(candidate_query())
        else:
            rows = tuple(
                row for row in self.repository.iter_entities()
                if row.get("entity_type") in {"character", "boss", "creature"}
            )
        candidates = {
            str(row["entity_id"]): row
            for row in rows
            if row.get("entity_id") and (row.get("name_zh") or row.get("name_en"))
        }
        review_query = getattr(self.repository, "character_directory_reviews", None)
        reviews = review_query() if callable(review_query) else {}
        if not isinstance(reviews, Mapping):
            reviews = {}
        adjacency = self._adjacency(tuple(sorted(candidates))) if candidates else {}
        relations: dict[str, dict[str, Any]] = {}
        incident: dict[str, set[str]] = {entity_id: set() for entity_id in candidates}
        for entity_id, relation_rows in adjacency.items():
            if entity_id not in candidates:
                continue
            for row in relation_rows:
                relation_id = self._safe_text(row.get("relationship_id"))
                source = self._safe_text(row.get("source_entity_id"))
                target = self._safe_text(row.get("target_entity_id"))
                if not relation_id or source not in candidates or target not in candidates:
                    continue
                relations[relation_id] = row
                incident[source].add(relation_id)
                incident[target].add(relation_id)

        name_filter = self._normalise_name(normalized.name)
        selected: list[CharacterDirectoryNode] = []
        for entity_id, row in candidates.items():
            entity_type = str(row["entity_type"])
            is_dlc = bool(row.get("is_dlc"))
            if normalized.scope == "base" and is_dlc:
                continue
            if normalized.scope == "dlc" and not is_dlc:
                continue
            if normalized.entity_type != "all" and entity_type != normalized.entity_type:
                continue
            names = f"{row.get('name_zh') or ''} {row.get('name_en') or ''}"
            if name_filter and name_filter not in self._normalise_name(names):
                continue
            relation_ids = incident[entity_id]
            if normalized.relation_type and not any(
                relations[relation_id].get("relationship_type") == normalized.relation_type
                for relation_id in relation_ids
            ):
                continue
            selected.append(CharacterDirectoryNode(
                entity_id=entity_id,
                entity_type=entity_type,
                name_zh=self._safe_text(row.get("name_zh")),
                name_en=self._safe_text(row.get("name_en")),
                is_dlc=is_dlc,
                classification=(reviews.get(entity_id) or {}).get("classification"),
                classification_review="reviewed" if (reviews.get(entity_id) or {}).get("classification") else "pending",
                relation_review=(reviews.get(entity_id) or {}).get("relation_review", "pending"),
                relation_review_result=(reviews.get(entity_id) or {}).get("relation_review_result"),
                relation_review_note=self._safe_text((reviews.get(entity_id) or {}).get("relation_review_note")),
                reviewed_edge_count=len(relation_ids),
            ))

        binding = filter_hash({
            "schema_version": "character-directory-v1",
            "scope": normalized.scope,
            "entity_type": normalized.entity_type,
            "name": name_filter,
            "relation_type": normalized.relation_type,
            "profile": self.profile,
        })
        page = paginate(
            selected,
            limit=normalized.limit,
            cursor=normalized.cursor,
            build_id=self.build_id,
            filter_hash_value=binding,
            group="character_directory",
            key=lambda node: (node.entity_id,),
        )
        page_ids = {node.entity_id for node in page.items}
        edges: list[RelationGraphEdge] = []
        for relation_id, row in sorted(relations.items()):
            source = str(row["source_entity_id"])
            target = str(row["target_entity_id"])
            if (
                source in page_ids
                and target in page_ids
                and (
                    normalized.relation_type is None
                    or row.get("relationship_type") == normalized.relation_type
                )
            ):
                try:
                    edges.append(self._edge(row, depth=1, path=(source, target)))
                except (TypeError, ValueError) as exc:
                    raise RelationGraphDataError(
                        f"reviewed relationship cannot be projected: {relation_id}"
                    ) from exc

        coverage = CharacterDirectoryCoverage(
            frozen_candidate_count=self.FROZEN_CANDIDATE_COUNT,
            available_candidate_count=len(candidates),
            classification_reviewed_count=sum(
                bool((reviews.get(entity_id) or {}).get("classification")) for entity_id in candidates
            ),
            relation_reviewed_count=sum(
                (reviews.get(entity_id) or {}).get("relation_review") == "reviewed"
                for entity_id in candidates
            ),
            reviewed_relation_count=self._reviewed_relation_count(default=len(relations)),
            note=(
                "冻结清单有484个候选；分类和逐项审阅结论分别计数。"
                "当前仅显示已有证据的审核关系，无边或未知不代表没有剧情关联。"
                "审阅结论有记录不代表全部剧情关系已穷尽。"
            ),
        )
        return CharacterDirectory(
            build_id=self.build_id,
            profile=self.profile,
            nodes=tuple(page.items),
            edges=tuple(edges),
            total_nodes=page.total,
            limit=normalized.limit,
            next_cursor=page.next_cursor,
            truncated=page.next_cursor is not None,
            coverage=coverage,
        )

    @staticmethod
    def _normalise_name(value: str | None) -> str:
        return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())

    get_entry_graph = get_graph
    get_relation_graph = get_graph
    graph = get_graph

    @staticmethod
    def edge_sort_key(edge: RelationGraphEdge) -> tuple[Any, ...]:
        """Stable order used both for SQL results and cursor validation."""

        return (
            edge.depth,
            edge.relationship_id,
            edge.source_entity_id,
            edge.target_entity_id,
        )

    def _discover(
        self,
        center_id: str,
        *,
        depth: int,
    ) -> tuple[
        dict[str, tuple[dict[str, Any], int, tuple[str, ...]]],
        dict[str, int],
        dict[str, tuple[str, ...]],
    ]:
        relation_paths: dict[str, tuple[dict[str, Any], int, tuple[str, ...]]] = {}
        node_distances: dict[str, int] = {center_id: 0}
        node_paths: dict[str, tuple[str, ...]] = {center_id: (center_id,)}
        frontier = (center_id,)

        for hop in range(1, depth + 1):
            if not frontier:
                break
            adjacency = self._adjacency(frontier)
            next_frontier: set[str] = set()
            for current_id in frontier:
                current_path = node_paths[current_id]
                rows = sorted(
                    adjacency.get(current_id, ()),
                    key=self._relation_row_sort_key,
                )
                for raw_row in rows:
                    row = dict(raw_row)
                    relationship_id = self._safe_text(row.get("relationship_id"))
                    source_id = self._safe_text(row.get("source_entity_id"))
                    target_id = self._safe_text(row.get("target_entity_id"))
                    if not relationship_id or not source_id or not target_id:
                        continue
                    if source_id == target_id or current_id not in {source_id, target_id}:
                        continue
                    other_id = target_id if source_id == current_id else source_id
                    path = (*current_path, other_id)
                    existing = relation_paths.get(relationship_id)
                    candidate = (row, hop, path)
                    if existing is None or (hop, path) < (existing[1], existing[2]):
                        relation_paths[relationship_id] = candidate
                    previous_distance = node_distances.get(other_id)
                    if previous_distance is None:
                        node_distances[other_id] = hop
                        node_paths[other_id] = path
                        next_frontier.add(other_id)
                    elif previous_distance == hop and path < node_paths[other_id]:
                        node_paths[other_id] = path
            frontier = tuple(sorted(next_frontier))
        return relation_paths, node_distances, node_paths

    def _adjacency(self, entity_ids: tuple[str, ...]) -> dict[str, tuple[dict[str, Any], ...]]:
        for name in ("relation_adjacency", "relations_for_entities"):
            method = getattr(self.repository, name, None)
            if not callable(method):
                continue
            try:
                result = method(entity_ids, limit=10000)
            except TypeError:
                result = method(entity_ids)
            if isinstance(result, Mapping):
                return {
                    str(entity_id): tuple(
                        dict(row) for row in rows if isinstance(row, Mapping)
                    )
                    for entity_id, rows in result.items()
                }
        method = getattr(self.repository, "relations_for_entity", None)
        if not callable(method):
            raise RelationGraphDataError("repository has no reviewed relation adjacency query")
        return {
            entity_id: tuple(
                dict(row)
                for row in method(entity_id, limit=10000)
                if isinstance(row, Mapping)
            )
            for entity_id in entity_ids
        }

    def _load_entities(
        self,
        entity_ids: Iterable[str],
        *,
        center_entity: Mapping[str, Any],
    ) -> dict[str, dict[str, Any]]:
        ids = tuple(dict.fromkeys(str(value) for value in entity_ids if str(value)))
        loaded: dict[str, dict[str, Any]] = {}
        method = getattr(self.repository, "get_entities_many", None)
        if callable(method):
            result = method(ids)
            if isinstance(result, Mapping):
                loaded.update(
                    {
                        str(entity_id): dict(row)
                        for entity_id, row in result.items()
                        if isinstance(row, Mapping)
                    }
                )
        get_entity = getattr(self.repository, "get_entity", None)
        if callable(get_entity):
            for entity_id in ids:
                if entity_id not in loaded:
                    value = get_entity(entity_id)
                    if isinstance(value, Mapping):
                        loaded[entity_id] = dict(value)
        loaded[ids[0]] = dict(center_entity)
        return loaded

    def _node(
        self,
        row: Mapping[str, Any],
        *,
        distance: int,
        is_center: bool,
    ) -> RelationGraphNode:
        entity_id = self._safe_text(row.get("entity_id"))
        if not entity_id:
            raise RelationGraphDataError("relation endpoint has no entity ID")
        entity_type = self._safe_text(row.get("entity_type")) or "unknown"
        subcategory = self._safe_text(row.get("subcategory")) or "unknown"
        return RelationGraphNode(
            entity_id=entity_id,
            game_id=self._safe_text(row.get("game_id")),
            entity_type=entity_type,
            subcategory=subcategory,
            name_zh=self._safe_text(row.get("name_zh")),
            name_en=self._safe_text(row.get("name_en")),
            distance=distance,
            is_center=is_center,
        )

    def _edge(
        self,
        row: Mapping[str, Any],
        *,
        depth: int,
        path: tuple[str, ...],
    ) -> RelationGraphEdge:
        source_id = self._safe_text(row.get("source_entity_id"))
        target_id = self._safe_text(row.get("target_entity_id"))
        relationship_id = self._safe_text(row.get("relationship_id"))
        if not source_id or not target_id or not relationship_id:
            raise ValueError("relationship row is missing identity or endpoints")
        source_refs = self._source_refs(row)
        raw_evidence = row.get("evidence") or ()
        if isinstance(raw_evidence, Mapping):
            raw_evidence = (raw_evidence,)
        evidence = tuple(
            self._evidence(value, fallback_source=source_refs[0] if source_refs else None)
            for value in raw_evidence
            if isinstance(value, Mapping) and self._safe_text(value.get("document_id"))
        )
        if not evidence:
            raise ValueError("relationship row has no safe evidence")
        return RelationGraphEdge(
            relationship_id=relationship_id,
            source_entity_id=source_id,
            target_entity_id=target_id,
            relationship_type=self._safe_text(row.get("relationship_type")) or "unknown",
            relationship_category=self._safe_text(row.get("relationship_category")) or "unknown",
            directionality=self._safe_text(row.get("directionality")) or "directed",
            confidence=float(row.get("confidence", 0.0)),
            certainty=self._safe_text(row.get("certainty")) or "high",
            assertion_type=self._safe_text(row.get("assertion_type")) or "plot_inference",
            inference_note=self._safe_text(row.get("inference_note")),
            event_name=self._safe_text(row.get("event_name")),
            evidence=evidence,
            source_refs=source_refs,
            depth=depth,
            path=path,
        )

    def _evidence(
        self,
        value: Mapping[str, Any],
        *,
        fallback_source: DetailSourceRef | None,
    ) -> RelationGraphEvidence:
        source_ref = fallback_source
        if not self.is_public_profile:
            source_ref = self._source_ref(value.get("source_ref")) or source_ref
        return RelationGraphEvidence(
            document_id=self._safe_text(value.get("document_id")) or "unknown-document",
            quote=(None if self.is_public_profile else self._safe_text(value.get("quote"))),
            source_url=self._safe_text(value.get("source_url")),
            source_table=(
                None
                if self.is_public_profile
                else self._safe_text(value.get("source_table"))
            ),
            source_ref=source_ref,
        )

    def _source_refs(self, row: Mapping[str, Any]) -> tuple[DetailSourceRef, ...]:
        if self.is_public_profile:
            return (self._public_release_source(),)
        raw = row.get("source_refs") or row.get("source_ref") or ()
        if isinstance(raw, Mapping):
            raw = (raw,)
        sources: list[DetailSourceRef] = []
        for value in raw if isinstance(raw, (list, tuple, set, frozenset)) else ():
            source = self._source_ref(value)
            if source is not None and source not in sources:
                sources.append(source)
        return tuple(sources) or (self._build_source(),)

    def _source_ref(self, value: Any) -> DetailSourceRef | None:
        if not isinstance(value, Mapping):
            return None
        source_id = self._safe_text(value.get("source_id"))
        if not source_id:
            return None
        kind = self._safe_text(value.get("kind"))
        if kind not in {"fact", "opinion"}:
            kind = None
        payload = {
            "source_id": source_id,
            "kind": kind,
            "revision": self._safe_text(value.get("revision")),
            "captured_at": value.get("captured_at"),
            "game_version": self._safe_text(value.get("game_version")),
            "license": self._safe_text(value.get("license")),
            "usage_restrictions": self._safe_text(value.get("usage_restrictions")),
            "url": self._safe_text(value.get("url"))
            or self._safe_text(value.get("repository_url")),
        }
        try:
            return DetailSourceRef.model_validate(payload)
        except (TypeError, ValueError):
            return DetailSourceRef(source_id=source_id, revision=payload["revision"])

    def _public_release_source(self) -> DetailSourceRef:
        try:
            manifest = getattr(self.repository, "manifest", {})
        except Exception:
            manifest = {}
        release_id = self._safe_text(manifest.get("release_id")) or self.build_id
        return DetailSourceRef(source_id=f"release:{release_id}", revision=release_id)

    def _build_source(self) -> DetailSourceRef:
        return DetailSourceRef(source_id=f"build:{self.build_id}", revision=self.build_id)

    def _reviewed_relation_count(self, *, default: int) -> int:
        method = getattr(self.repository, "relation_count", None)
        if callable(method):
            try:
                value = method()
                if type(value) is int and value >= 0:
                    return value
            except Exception:
                pass
        try:
            counts = self.repository.counts()
            value = counts.get("relations") if isinstance(counts, Mapping) else None
            if isinstance(value, int) and value >= 0:
                return value
        except Exception:
            pass
        return default

    @staticmethod
    def _coverage_note(
        entity_id: str,
        *,
        reachable_count: int,
        has_more: bool,
    ) -> str:
        if reachable_count == 0:
            detail = f"实体 {entity_id} 当前没有可达的审核关系"
        else:
            detail = f"实体 {entity_id} 当前可达 {reachable_count} 条审核关系"
        suffix = "；当前页已分页，继续使用 next_cursor 查看剩余边" if has_more else ""
        return (
            "当前审核关系覆盖有限：结果仅来自当前构建已审关系，不代表完整剧情关系网；"
            f"{detail}{suffix}，未使用文本共现或相似度生成关系。"
        )

    @staticmethod
    def _relation_row_sort_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
        return (
            str(row.get("relationship_id") or ""),
            str(row.get("source_entity_id") or ""),
            str(row.get("target_entity_id") or ""),
        )

    @classmethod
    def _safe_text(cls, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        if cls._WINDOWS_PATH.search(text):
            return "[redacted]"
        return text

    @staticmethod
    def _coerce_request(
        request: RelationGraphRequest | Mapping[str, Any] | str,
    ) -> RelationGraphRequest:
        if isinstance(request, RelationGraphRequest):
            return request
        if isinstance(request, str):
            return RelationGraphRequest(entity_id=request)
        if isinstance(request, Mapping):
            return RelationGraphRequest.model_validate(request)
        model_dump = getattr(request, "model_dump", None)
        if callable(model_dump):
            return RelationGraphRequest.model_validate(model_dump(mode="python"))
        raise TypeError("relation graph request must contain an entity_id")


RelationshipGraphService = RelationGraphService
GraphService = RelationGraphService


__all__ = [
    "GraphService",
    "RelationGraphDataError",
    "RelationGraphNotFound",
    "RelationGraphService",
    "RelationshipGraphService",
]

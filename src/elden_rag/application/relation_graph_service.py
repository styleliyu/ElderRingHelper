"""Read-only, bounded service for reviewed character relationship graphs."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import re
from typing import Any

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


def _reviewed_actor(
    entity: Mapping[str, Any], reviews: Mapping[str, Mapping[str, Any]], build: str,
) -> bool:
    eid = entity.get("entity_id")
    if not isinstance(eid, str) or not re.fullmatch(r"er:(?:npc|identity):[A-Za-z0-9_.-]{1,125}", eid):
        return False
    if entity.get("entity_type") == "boss":
        if entity.get("subcategory") != "boss" or not eid.startswith("er:npc:"):
            return False
    elif entity.get("entity_type") != "character" or entity.get("subcategory") not in ("character", "lore_identity"):
        return False
    review = reviews.get(eid) or {}
    return bool(
        entity.get("build_id") == build and review.get("build_id") == build
        and review.get("entity_id") == eid and review.get("classification") == "story_actor"
        and review.get("relation_review") == "reviewed" and review.get("relation_review_result") == "evidenced_subset"
        and any(isinstance(ref, str) and ref.strip() for ref in review.get("evidence_ids") or ())
        and any(str(entity.get(key) or "").strip() for key in ("name_zh", "name_en"))
    )


def boss_character_relations(
    entity: Mapping[str, Any],
    records: Iterable[dict[str, Any]],
    endpoints: Mapping[str, Mapping[str, Any]],
    reviews: Mapping[str, Mapping[str, Any]],
) -> tuple[dict[str, Any], ...]:
    """A boss chapter needs a direct fact between two reviewed story actors in this build."""
    build = entity.get("build_id")
    if not build or entity.get("entity_type") != "boss" or not _reviewed_actor(entity, reviews, build):
        return ()
    center = entity["entity_id"]
    selected: dict[str, dict[str, Any]] = {}
    for row in records:
        source, target = row.get("source_entity_id"), row.get("target_entity_id")
        if center not in (source, target) or source == target:
            continue
        other = target if source == center else source
        person = endpoints.get(other) or {}
        if person.get("entity_id") != other or not _reviewed_actor(person, reviews, build):
            continue
        if (row.get("build_id") != build or not str(row.get("relationship_id") or "").strip()
                or row.get("visibility") not in (None, "local_only", "public", "public_only")
                or row.get("relationship_type") not in RelationGraphService.RELATION_TYPES
                or row.get("directionality") not in ("directed", "symmetric")
                or row.get("assertion_type") != "direct_fact" or row.get("certainty") != "confirmed"
                or row.get("inference_note") is not None):
            continue
        if not any(isinstance(ref, Mapping) and str(ref.get("document_id") or "").strip()
                   for ref in row.get("evidence") or ()):
            continue
        if not any(isinstance(ref, Mapping) and str(ref.get("source_id") or "").strip() and ref.get("kind") == "fact"
                   for ref in row.get("source_refs") or ()):
            continue
        selected[row["relationship_id"]] = row
    return tuple(selected.values())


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
        return "local-full"

    @property
    def is_public_profile(self) -> bool:
        return bool(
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
    "boss_character_relations",
    "GraphService",
    "RelationGraphDataError",
    "RelationGraphNotFound",
    "RelationGraphService",
    "RelationshipGraphService",
]

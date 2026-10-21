"""Strict, transport-neutral contracts for reviewed relationship subgraphs.

The relationship graph is deliberately a small projection of reviewed
character relationships.  It is not a general knowledge graph: every edge keeps
the assertion boundary and provenance of its source relationship, while the
graph request limits traversal to one or two hops.
"""

from __future__ import annotations

from typing import Any, Literal, TypeAlias

from pydantic import Field, StrictInt, StrictStr, field_validator, model_validator

from elden_rag.domain.entry_detail import DetailModel, DetailSourceRef


RELATION_GRAPH_SCHEMA_VERSION = "relation-graph-v1"
# Keep the existing wire tag; optional reviewed character tables extend its rows.
RELATION_GRAPH_SCOPE = "reviewed_p0_relationships"
RELATION_GRAPH_DEFAULT_DEPTH = 1
RELATION_GRAPH_MAX_DEPTH = 2
RELATION_GRAPH_DEFAULT_LIMIT = 50
RELATION_GRAPH_MAX_LIMIT = 200

RelationGraphDirectionality: TypeAlias = Literal["directed", "symmetric"]
RelationGraphAssertionType: TypeAlias = Literal["direct_fact", "plot_inference"]
RelationGraphCertainty: TypeAlias = Literal["confirmed", "high"]
RelationGraphStatus: TypeAlias = Literal["ok", "empty"]


class RelationGraphRequest(DetailModel):
    """Bounded options for one reviewed relationship graph lookup."""

    entity_id: StrictStr = Field(min_length=1)
    depth: StrictInt = Field(
        default=RELATION_GRAPH_DEFAULT_DEPTH,
        ge=1,
        le=RELATION_GRAPH_MAX_DEPTH,
    )
    limit: StrictInt = Field(
        default=RELATION_GRAPH_DEFAULT_LIMIT,
        ge=1,
        le=RELATION_GRAPH_MAX_LIMIT,
    )
    cursor: StrictStr | None = Field(default=None, min_length=1)

    @field_validator("entity_id")
    @classmethod
    def require_entity_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("entity_id must not be empty")
        return value

    @field_validator("cursor")
    @classmethod
    def normalise_cursor(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("cursor must not be empty")
        return value


class RelationGraphEvidence(DetailModel):
    """Safe evidence attached to one graph edge.

    Local parameter paths and raw record identifiers are intentionally absent.
    ``quote`` is retained for the local-full profile and removed by the
    application projection for public-only repository responses.
    """

    document_id: StrictStr = Field(min_length=1)
    quote: str | None = Field(default=None, min_length=1)
    source_url: str | None = Field(default=None, min_length=1)
    source_table: str | None = Field(default=None, min_length=1)
    source_ref: DetailSourceRef | None = None


class RelationGraphNode(DetailModel):
    """One de-duplicated entity in the returned subgraph."""

    entity_id: StrictStr = Field(pattern=r"^er:[^:]+:.+$|^demo:[^:]+:.+$")
    game_id: str | None = None
    entity_type: StrictStr = Field(min_length=1)
    subcategory: StrictStr = Field(min_length=1)
    name_zh: str | None = None
    name_en: str | None = None
    distance: StrictInt = Field(ge=0, le=RELATION_GRAPH_MAX_DEPTH)
    is_center: bool = False

    @model_validator(mode="after")
    def require_a_name(self) -> "RelationGraphNode":
        if not self.name_zh and not self.name_en:
            raise ValueError("relation graph node must have at least one name")
        if self.is_center and self.distance != 0:
            raise ValueError("center node must have distance zero")
        if not self.is_center and self.distance == 0:
            raise ValueError("non-center graph node must have positive distance")
        return self

    @property
    def display_name(self) -> str:
        return self.name_zh or self.name_en or self.entity_id

    @property
    def depth(self) -> int:
        """Compatibility spelling for clients that call node distance depth."""

        return self.distance


class RelationGraphEdge(DetailModel):
    """One reviewed relationship, retaining its stored direction."""

    relationship_id: StrictStr = Field(min_length=1)
    source_entity_id: StrictStr = Field(pattern=r"^er:[^:]+:.+$")
    target_entity_id: StrictStr = Field(pattern=r"^er:[^:]+:.+$")
    relationship_type: StrictStr = Field(min_length=1)
    relationship_category: StrictStr = Field(min_length=1)
    directionality: RelationGraphDirectionality
    confidence: float = Field(ge=0, le=1)
    certainty: RelationGraphCertainty
    assertion_type: RelationGraphAssertionType
    inference_note: str | None = Field(default=None, min_length=1)
    event_name: str | None = Field(default=None, min_length=1)
    evidence: tuple[RelationGraphEvidence, ...] = Field(min_length=1)
    source_refs: tuple[DetailSourceRef, ...] = Field(min_length=1)
    depth: StrictInt = Field(ge=1, le=RELATION_GRAPH_MAX_DEPTH)
    path: tuple[StrictStr, ...] = Field(min_length=2, max_length=3)

    @model_validator(mode="after")
    def preserve_relation_boundary(self) -> "RelationGraphEdge":
        if self.assertion_type == "direct_fact":
            if self.certainty != "confirmed" or self.inference_note is not None:
                raise ValueError("direct graph facts must be confirmed and have no inference note")
        elif self.certainty != "high" or not self.inference_note:
            raise ValueError("plot graph inferences must be high certainty and explain the inference")
        if len(self.path) != self.depth + 1:
            raise ValueError("graph path length must match edge depth")
        if self.source_entity_id not in self.path or self.target_entity_id not in self.path:
            raise ValueError("graph path must contain both relationship endpoints")
        return self

    @property
    def relation_id(self) -> str:
        return self.relationship_id

    @property
    def hop(self) -> int:
        return self.depth

    @property
    def is_inference(self) -> bool:
        return self.assertion_type == "plot_inference"


class RelationGraphCoverage(DetailModel):
    """Explain the bounded and intentionally incomplete relationship scope."""

    scope: str = Field(default=RELATION_GRAPH_SCOPE, min_length=1)
    reviewed_relation_count: StrictInt = Field(ge=0)
    reachable_relation_count: StrictInt = Field(ge=0)
    returned_relation_count: StrictInt = Field(ge=0)
    requested_depth: StrictInt = Field(ge=1, le=RELATION_GRAPH_MAX_DEPTH)
    is_complete: bool
    is_truncated: bool
    note: StrictStr = Field(min_length=1)

    @property
    def relation_count(self) -> int:
        return self.returned_relation_count

    @property
    def coverage_note(self) -> str:
        return self.note


class RelationGraph(DetailModel):
    """The page returned by the application relationship graph service."""

    schema_version: Literal[RELATION_GRAPH_SCHEMA_VERSION] = RELATION_GRAPH_SCHEMA_VERSION
    build_id: StrictStr = Field(min_length=1)
    profile: StrictStr = Field(min_length=1)
    status: RelationGraphStatus = "ok"
    center_entity_id: StrictStr = Field(pattern=r"^er:[^:]+:.+$|^demo:[^:]+:.+$")
    center: RelationGraphNode
    nodes: tuple[RelationGraphNode, ...] = ()
    edges: tuple[RelationGraphEdge, ...] = ()
    depth: StrictInt = Field(ge=1, le=RELATION_GRAPH_MAX_DEPTH)
    limit: StrictInt = Field(ge=1, le=RELATION_GRAPH_MAX_LIMIT)
    total_edges: StrictInt = Field(ge=0)
    next_cursor: str | None = None
    coverage: RelationGraphCoverage

    @model_validator(mode="after")
    def validate_graph_membership(self) -> "RelationGraph":
        if self.center.entity_id != self.center_entity_id or not self.center.is_center:
            raise ValueError("graph center must match center_entity_id and be marked as center")
        node_ids = {node.entity_id for node in self.nodes}
        if len(node_ids) != len(self.nodes):
            raise ValueError("relation graph nodes must be unique")
        if self.center_entity_id not in node_ids:
            raise ValueError("relation graph must include its center node")
        relation_ids = {edge.relationship_id for edge in self.edges}
        if len(relation_ids) != len(self.edges):
            raise ValueError("relation graph edges must be unique")
        for edge in self.edges:
            if not {edge.source_entity_id, edge.target_entity_id} <= node_ids:
                raise ValueError("graph edge endpoints must be present in nodes")
            if not set(edge.path) <= node_ids:
                raise ValueError("graph edge path nodes must be present in nodes")
        if self.total_edges < len(self.edges):
            raise ValueError("total_edges cannot be less than the returned edge count")
        if self.coverage.returned_relation_count != len(self.edges):
            raise ValueError("coverage returned count must match the graph page")
        if self.coverage.reachable_relation_count != self.total_edges:
            raise ValueError("coverage reachable count must match total_edges")
        if self.coverage.requested_depth != self.depth:
            raise ValueError("coverage depth must match the graph request")
        return self

    @property
    def edge_count(self) -> int:
        return len(self.edges)

    @property
    def node_count(self) -> int:
        return len(self.nodes)

    @property
    def has_more(self) -> bool:
        return self.next_cursor is not None

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


# Naming aliases keep the contract discoverable to callers that use the
# shorter graph vocabulary while retaining one wire model.
GraphRequest = RelationGraphRequest
EntryGraphRequest = RelationGraphRequest
GraphEvidence = RelationGraphEvidence
GraphNode = RelationGraphNode
RelationshipGraphNode = RelationGraphNode
GraphEdge = RelationGraphEdge
RelationshipGraphEdge = RelationGraphEdge
GraphCoverage = RelationGraphCoverage
RelationshipGraphCoverage = RelationGraphCoverage
RelationGraphResponse = RelationGraph
GraphResponse = RelationGraph
EntryGraphResponse = RelationGraph
RelationshipGraphResponse = RelationGraph
RelationshipGraph = RelationGraph
EntryGraph = RelationGraph


__all__ = [
    "EntryGraph",
    "EntryGraphRequest",
    "GraphCoverage",
    "GraphEdge",
    "GraphEvidence",
    "GraphNode",
    "GraphRequest",
    "GraphResponse",
    "RELATION_GRAPH_DEFAULT_DEPTH",
    "RELATION_GRAPH_DEFAULT_LIMIT",
    "RELATION_GRAPH_MAX_DEPTH",
    "RELATION_GRAPH_MAX_LIMIT",
    "RELATION_GRAPH_SCHEMA_VERSION",
    "RELATION_GRAPH_SCOPE",
    "RelationGraph",
    "RelationGraphAssertionType",
    "RelationGraphCertainty",
    "RelationGraphDirectionality",
    "RelationGraphEdge",
    "RelationGraphEvidence",
    "RelationGraphCoverage",
    "RelationGraphNode",
    "RelationGraphRequest",
    "RelationGraphResponse",
    "RelationGraphStatus",
    "EntryGraphResponse",
    "RelationshipGraph",
    "RelationshipGraphCoverage",
    "RelationshipGraphEdge",
    "RelationshipGraphNode",
    "RelationshipGraphResponse",
]

"""Bounded, build-scoped catalogue of character relationship candidates."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, StrictInt, StrictStr, model_validator

from elden_rag.domain.entry_detail import DetailModel
from elden_rag.domain.relation_graph import RelationGraphEdge


class CharacterDirectoryRequest(DetailModel):
    scope: Literal["all", "base", "dlc"] = "all"
    entity_type: Literal["all", "character", "boss", "creature"] = "all"
    name: StrictStr | None = Field(default=None, max_length=100)
    relation_type: StrictStr | None = Field(default=None, max_length=80)
    limit: StrictInt = Field(default=100, ge=1, le=200)
    cursor: StrictStr | None = Field(default=None, min_length=1)


class CharacterDirectoryNode(DetailModel):
    entity_id: StrictStr = Field(min_length=1)
    entity_type: Literal["character", "boss", "creature"]
    name_zh: str | None = None
    name_en: str | None = None
    is_dlc: bool
    classification: Literal[
        "story_actor", "anonymous_or_type_actor", "world_object", "unresolved_placeholder"
    ] | None = None
    classification_review: Literal["pending", "reviewed"] = "pending"
    relation_review: Literal["pending", "reviewed"] = "pending"
    relation_review_result: Literal[
        "evidenced_subset", "unknown", "identity_variant", "ambiguous_identity",
        "not_individual", "not_character", "placeholder",
    ] | None = None
    relation_review_note: str | None = None
    reviewed_edge_count: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def require_name(self) -> "CharacterDirectoryNode":
        if not self.name_zh and not self.name_en:
            raise ValueError("directory node needs a display name")
        return self


class CharacterDirectoryCoverage(DetailModel):
    frozen_candidate_count: StrictInt = Field(ge=0)
    available_candidate_count: StrictInt = Field(ge=0)
    classification_reviewed_count: StrictInt = Field(ge=0)
    relation_reviewed_count: StrictInt = Field(ge=0)
    reviewed_relation_count: StrictInt = Field(ge=0)
    status: Literal["incomplete", "complete"] = "incomplete"
    note: StrictStr = Field(min_length=1)


class CharacterDirectory(DetailModel):
    schema_version: Literal["character-directory-v1"] = "character-directory-v1"
    build_id: StrictStr = Field(min_length=1)
    profile: StrictStr = Field(min_length=1)
    nodes: tuple[CharacterDirectoryNode, ...]
    edges: tuple[RelationGraphEdge, ...]
    total_nodes: StrictInt = Field(ge=0)
    limit: StrictInt = Field(ge=1, le=200)
    next_cursor: str | None = None
    truncated: bool
    coverage: CharacterDirectoryCoverage

    @model_validator(mode="after")
    def validate_page(self) -> "CharacterDirectory":
        node_ids = {node.entity_id for node in self.nodes}
        if len(node_ids) != len(self.nodes) or self.total_nodes < len(self.nodes):
            raise ValueError("directory nodes must be unique and within total")
        if any({edge.source_entity_id, edge.target_entity_id} - node_ids for edge in self.edges):
            raise ValueError("directory page contains a dangling relation edge")
        if self.truncated != (self.next_cursor is not None):
            raise ValueError("directory truncation must match cursor")
        return self

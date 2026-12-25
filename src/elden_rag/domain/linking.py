"""Validated evidence links, build diagnostics and unconfirmed relation candidates."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from elden_rag.domain.p0 import StrictModel


LinkMethod = Literal["stable_game_id", "reviewed_document_anchor", "exact_name", "exact_alias"]


class EntityLink(StrictModel):
    entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    method: LinkMethod
    matched_value: str = Field(min_length=1)
    confidence: Literal[1.0, 0.95]


class LinkConflict(StrictModel):
    matched_value: str = Field(min_length=1)
    candidate_entity_ids: tuple[str, ...] = Field(min_length=1)
    reason: Literal["ambiguous_exact_term", "content_scope_mismatch"]


class LinkDiagnostic(StrictModel):
    schema_version: Literal[1] = 1
    chunk_id: str = Field(pattern=r"^chunk:[0-9a-f]{32}$")
    evidence_id: str = Field(pattern=r"^evidence:[0-9a-f]{32}$")
    status: Literal["linked", "unlinked", "conflict"]
    links: tuple[EntityLink, ...] = ()
    conflicts: tuple[LinkConflict, ...] = ()

    @model_validator(mode="after")
    def status_matches_details(self) -> LinkDiagnostic:
        expected = "linked" if self.links else ("conflict" if self.conflicts else "unlinked")
        if self.status != expected:
            raise ValueError("diagnostic status does not match links/conflicts")
        return self


class LinkQualityReport(StrictModel):
    schema_version: Literal[1] = 1
    build_id: str = Field(pattern=r"^p1-[0-9a-f]{16}$")
    chunks: int = Field(ge=0)
    linked_chunks: int = Field(ge=0)
    unlinked_chunks: int = Field(ge=0)
    conflict_chunks: int = Field(ge=0)
    links: int = Field(ge=0)
    links_by_method: dict[str, int]
    conflicts: int = Field(ge=0)
    candidate_relations: int = Field(ge=0)
    confirmed_relationships: int = Field(ge=0)
    linked_chunks_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    diagnostics_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    relation_candidates_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class RelationCandidate(StrictModel):
    schema_version: Literal[1] = 1
    candidate_id: str = Field(pattern=r"^relation-candidate:[0-9a-f]{32}$")
    source_entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    target_entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    evidence_id: str = Field(pattern=r"^evidence:[0-9a-f]{32}$")
    chunk_id: str = Field(pattern=r"^chunk:[0-9a-f]{32}$")
    method: Literal["chunk_entity_cooccurrence"] = "chunk_entity_cooccurrence"
    evidence_strength: Literal["cooccurrence"] = "cooccurrence"
    status: Literal["unconfirmed"] = "unconfirmed"
    proposed_relationship_type: None = None
    matching_confirmed_relationship_ids: tuple[str, ...] = ()

    @model_validator(mode="after")
    def endpoints_are_canonical(self) -> RelationCandidate:
        if self.source_entity_id >= self.target_entity_id:
            raise ValueError("candidate endpoints must be distinct and sorted")
        return self

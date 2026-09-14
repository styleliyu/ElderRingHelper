"""Isolated text-cooccurrence candidates; never a formal relationship source."""

from __future__ import annotations

import hashlib
import os
from datetime import datetime
from itertools import combinations
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from elden_rag.domain.evidence import EvidenceChunk
from elden_rag.domain.p0 import CharacterRelationship, Entity, StrictModel
from elden_rag.ingest.entity_linking import LinkQualityReport, _jsonl_bytes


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


class RelationCandidateReview(StrictModel):
    """Human review intake only; approval does not mutate the P0 fact layer."""

    schema_version: Literal[1] = 1
    candidate_id: str = Field(pattern=r"^relation-candidate:[0-9a-f]{32}$")
    decision: Literal["approved_for_p0_review", "rejected"]
    reviewer: str = Field(min_length=1)
    reviewed_at: datetime
    note: str = Field(min_length=1)
    proposed_relationship: CharacterRelationship | None = None

    @model_validator(mode="after")
    def approved_review_requires_formal_proposal(self) -> RelationCandidateReview:
        if (self.decision == "approved_for_p0_review") != (self.proposed_relationship is not None):
            raise ValueError("only approved reviews require a separately validated proposal")
        return self


class RelationCandidateBuild(StrictModel):
    candidates: tuple[RelationCandidate, ...]
    report: LinkQualityReport


def build_relation_candidates(
    chunks: tuple[EvidenceChunk, ...] | list[EvidenceChunk],
    entities: tuple[Entity, ...] | list[Entity],
    confirmed_relationships: tuple[CharacterRelationship, ...] | list[CharacterRelationship],
    report: LinkQualityReport,
) -> RelationCandidateBuild:
    entity_types = {entity.entity_id: entity.entity_type for entity in entities}
    confirmed_by_pair: dict[tuple[str, str], list[str]] = {}
    for relationship in confirmed_relationships:
        pair = tuple(sorted((relationship.source_entity_id, relationship.target_entity_id)))
        confirmed_by_pair.setdefault(pair, []).append(relationship.relationship_id)
    candidates: list[RelationCandidate] = []
    for chunk in chunks:
        people = sorted(
            {
                entity_id
                for entity_id in chunk.entity_ids
                if entity_types.get(entity_id) in {"character", "boss"}
            }
        )
        for source_id, target_id in combinations(people, 2):
            identity = "\0".join((chunk.evidence_id, source_id, target_id, "chunk_entity_cooccurrence"))
            candidates.append(
                RelationCandidate(
                    candidate_id="relation-candidate:"
                    + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32],
                    source_entity_id=source_id,
                    target_entity_id=target_id,
                    evidence_id=chunk.evidence_id,
                    chunk_id=chunk.chunk_id,
                    matching_confirmed_relationship_ids=tuple(
                        sorted(confirmed_by_pair.get((source_id, target_id), ()))
                    ),
                )
            )
    candidates.sort(key=lambda item: item.candidate_id)
    payload = _jsonl_bytes(candidates)
    updated_report = LinkQualityReport.model_validate(
        {
            **report.model_dump(mode="json"),
            "candidate_relations": len(candidates),
            "confirmed_relationships": len(confirmed_relationships),
            "relation_candidates_sha256": hashlib.sha256(payload).hexdigest(),
        }
    )
    return RelationCandidateBuild(candidates=tuple(candidates), report=updated_report)


def write_relation_candidates(build: RelationCandidateBuild, output_dir: Path) -> None:
    """Write candidates separately and refresh the shared quality report."""
    reports_dir = output_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        output_dir / "relation-candidates.jsonl": _jsonl_bytes(build.candidates),
        reports_dir / "entity-linking-quality.json": (
            build.report.model_dump_json(indent=2) + "\n"
        ).encode("utf-8"),
    }
    for path, payload in paths.items():
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_bytes(payload)
        os.replace(temporary, path)

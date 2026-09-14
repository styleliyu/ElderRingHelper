"""Stable evidence and chunk contracts shared by later retrieval stages."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from elden_rag.domain.p0 import DocumentSource, StrictModel


ContentType = Literal[
    "item_description",
    "dialogue",
    "world_text",
    "cutscene",
    "tutorial",
    "loading_text",
    "location",
    "character_profile",
    "other",
]


class DocumentSpan(StrictModel):
    document_id: str = Field(min_length=1)
    document_sequence: int = Field(ge=0)
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def end_follows_start(self) -> DocumentSpan:
        if self.end <= self.start:
            raise ValueError("span end must be greater than start")
        return self


class EvidenceChunk(StrictModel):
    schema_version: Literal[1] = 1
    evidence_id: str = Field(pattern=r"^evidence:[0-9a-f]{32}$")
    chunk_id: str = Field(pattern=r"^chunk:[0-9a-f]{32}$")
    content_type: ContentType
    category: str = Field(min_length=1)
    subcategory: str = Field(min_length=1)
    title: str = Field(min_length=1)
    text: str = Field(min_length=1)
    language: str = Field(min_length=1)
    document_ids: tuple[str, ...] = Field(min_length=1)
    document_spans: tuple[DocumentSpan, ...] = Field(min_length=1)
    overlap_document_ids: tuple[str, ...] = ()
    sequence_index: int = Field(ge=0)
    sequence_count: int = Field(ge=1)
    scene_id: str | None
    speaker: str | None
    entity_ids: tuple[str, ...] = ()
    evidence_kind: Literal["original_text"] = "original_text"
    evidence_strength: Literal["direct"] = "direct"
    sources: tuple[DocumentSource, ...] = Field(min_length=1)
    game_version: str | None
    data_version: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    rule_version: str = Field(min_length=1)
    content_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    is_dlc: bool | None
    publicly_releasable: bool

    @model_validator(mode="after")
    def preserve_chunk_boundaries(self) -> EvidenceChunk:
        if self.sequence_index >= self.sequence_count:
            raise ValueError("sequence_index must be less than sequence_count")
        if set(self.overlap_document_ids) - set(self.document_ids):
            raise ValueError("overlap documents must also be source documents")
        if {span.document_id for span in self.document_spans} - set(self.document_ids):
            raise ValueError("every span must belong to a source document")
        return self

"""Deterministic entity linking without fuzzy identity merges."""

from __future__ import annotations

import hashlib
import os
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from elden_rag.domain.evidence import EvidenceChunk
from elden_rag.domain.p0 import Entity, StrictModel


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


class EntityLinkBuild(StrictModel):
    chunks: tuple[EvidenceChunk, ...]
    diagnostics: tuple[LinkDiagnostic, ...]
    report: LinkQualityReport


class _TermEntry(StrictModel):
    value: str
    normalized: str
    entity_ids: tuple[str, ...]
    methods: tuple[LinkMethod, ...]


_TABLE_GAME_PREFIXES = (
    ("WeaponName.fmg", "Weapon"),
    ("GoodsName.fmg", "Goods"),
    ("ProtectorName.fmg", "Protector"),
    ("AccessoryName.fmg", "Accessory"),
    ("GemName.fmg", "Gem"),
    ("NpcName.fmg", "Npc"),
    ("PlaceName.fmg", "Place"),
)


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _is_latin_word(value: str) -> bool:
    return bool(value) and all(char.isascii() and (char.isalnum() or char in " '-,") for char in value)


def _valid_term(value: str) -> bool:
    compact = "".join(char for char in value if char.isalnum())
    return len(compact) >= (3 if _is_latin_word(value) else 2)


class EntityLinker:
    """Link by stable IDs and reviewed exact terms; ambiguity is diagnostic only."""

    def __init__(self, entities: tuple[Entity, ...] | list[Entity]) -> None:
        self._entities = tuple(entities)
        self._by_id = {entity.entity_id: entity for entity in self._entities}
        self._by_game_id = {
            entity.game_id: entity.entity_id for entity in self._entities if entity.game_id
        }
        anchors: dict[str, list[str]] = defaultdict(list)
        for entity in self._entities:
            for document_id in entity.evidence_document_ids:
                anchors[document_id].append(entity.entity_id)
        self._anchors = {key: tuple(sorted(set(value))) for key, value in anchors.items()}
        self._terms = self._build_terms()
        self._term_by_normalized = {term.normalized: term for term in self._terms}
        self._trie: dict[str, dict] = {}
        for term in self._terms:
            node = self._trie
            for char in term.normalized:
                node = node.setdefault(char, {})
            node[""] = term.normalized

    def _build_terms(self) -> tuple[_TermEntry, ...]:
        values: dict[str, dict[str, object]] = {}
        for entity in self._entities:
            pairs = [(entity.name_zh, "exact_name"), (entity.name_en, "exact_name")]
            pairs.extend((alias, "exact_alias") for alias in entity.evidence_aliases)
            for value, method in pairs:
                if not value:
                    continue
                normalized = _normalize(value)
                if not _valid_term(normalized):
                    continue
                item = values.setdefault(normalized, {"value": value, "entities": {}, "methods": {}})
                entity_map = item["entities"]
                method_map = item["methods"]
                assert isinstance(entity_map, dict) and isinstance(method_map, dict)
                entity_map[entity.entity_id] = True
                previous = method_map.get(entity.entity_id)
                if previous != "exact_name":
                    method_map[entity.entity_id] = method
        entries = []
        for normalized, item in values.items():
            entity_ids = tuple(sorted(item["entities"]))
            methods = tuple(item["methods"][entity_id] for entity_id in entity_ids)
            entries.append(
                _TermEntry(
                    value=str(item["value"]),
                    normalized=normalized,
                    entity_ids=entity_ids,
                    methods=methods,
                )
            )
        return tuple(sorted(entries, key=lambda item: (-len(item.normalized), item.normalized)))

    def build(
        self,
        chunks: tuple[EvidenceChunk, ...] | list[EvidenceChunk],
        *,
        build_id: str | None = None,
    ) -> EntityLinkBuild:
        linked_chunks: list[EvidenceChunk] = []
        diagnostics: list[LinkDiagnostic] = []
        for chunk in chunks:
            linked, diagnostic = self.link_chunk(chunk)
            linked_chunks.append(linked)
            diagnostics.append(diagnostic)
        chunk_payload = _jsonl_bytes(linked_chunks)
        diagnostic_payload = _jsonl_bytes(diagnostics)
        method_counts: dict[str, int] = defaultdict(int)
        for diagnostic in diagnostics:
            for link in diagnostic.links:
                method_counts[link.method] += 1
        linked_count = sum(bool(item.links) for item in diagnostics)
        conflict_count = sum(bool(item.conflicts) for item in diagnostics)
        build_id = build_id or "p1-" + hashlib.sha256(chunk_payload).hexdigest()[:16]
        report = LinkQualityReport(
            build_id=build_id,
            chunks=len(linked_chunks),
            linked_chunks=linked_count,
            unlinked_chunks=len(linked_chunks) - linked_count,
            conflict_chunks=conflict_count,
            links=sum(len(item.links) for item in diagnostics),
            links_by_method=dict(sorted(method_counts.items())),
            conflicts=sum(len(item.conflicts) for item in diagnostics),
            candidate_relations=0,
            confirmed_relationships=0,
            linked_chunks_sha256=hashlib.sha256(chunk_payload).hexdigest(),
            diagnostics_sha256=hashlib.sha256(diagnostic_payload).hexdigest(),
        )
        return EntityLinkBuild(
            chunks=tuple(linked_chunks), diagnostics=tuple(diagnostics), report=report
        )

    def link_chunk(self, chunk: EvidenceChunk) -> tuple[EvidenceChunk, LinkDiagnostic]:
        links: dict[str, EntityLink] = {}
        conflicts: list[LinkConflict] = []
        for document_id in chunk.document_ids:
            for entity_id in self._anchors.get(document_id, ()):
                links[entity_id] = EntityLink(
                    entity_id=entity_id,
                    method="reviewed_document_anchor",
                    matched_value=document_id,
                    confidence=1.0,
                )
        for source in chunk.sources:
            game_prefix = next(
                (prefix for table, prefix in _TABLE_GAME_PREFIXES if (source.table or "").startswith(table)),
                None,
            )
            if game_prefix:
                for record_id in source.record_ids:
                    entity_id = self._by_game_id.get(f"{game_prefix}:{record_id}")
                    if entity_id:
                        links[entity_id] = EntityLink(
                            entity_id=entity_id,
                            method="stable_game_id",
                            matched_value=f"{game_prefix}:{record_id}",
                            confidence=1.0,
                        )

        text = _normalize(f"{chunk.title}\n{chunk.text}")
        for term in self._matching_terms(text):
            scoped_ids = tuple(
                entity_id
                for entity_id in term.entity_ids
                if chunk.is_dlc is None or self._by_id[entity_id].is_dlc == chunk.is_dlc
            )
            if not scoped_ids:
                conflicts.append(
                    LinkConflict(
                        matched_value=term.value,
                        candidate_entity_ids=term.entity_ids,
                        reason="content_scope_mismatch",
                    )
                )
            elif len(scoped_ids) > 1:
                conflicts.append(
                    LinkConflict(
                        matched_value=term.value,
                        candidate_entity_ids=scoped_ids,
                        reason="ambiguous_exact_term",
                    )
                )
            else:
                entity_id = scoped_ids[0]
                method = term.methods[term.entity_ids.index(entity_id)]
                links.setdefault(
                    entity_id,
                    EntityLink(
                        entity_id=entity_id,
                        method=method,
                        matched_value=term.value,
                        confidence=0.95,
                    ),
                )

        ordered_links = tuple(sorted(links.values(), key=lambda item: item.entity_id))
        ordered_conflicts = tuple(
            sorted(
                set(conflicts),
                key=lambda item: (item.matched_value, item.reason, item.candidate_entity_ids),
            )
        )
        status: Literal["linked", "unlinked", "conflict"] = (
            "linked" if ordered_links else ("conflict" if ordered_conflicts else "unlinked")
        )
        diagnostic = LinkDiagnostic(
            chunk_id=chunk.chunk_id,
            evidence_id=chunk.evidence_id,
            status=status,
            links=ordered_links,
            conflicts=ordered_conflicts,
        )
        payload = chunk.model_dump(mode="json")
        payload["entity_ids"] = [link.entity_id for link in ordered_links]
        return EvidenceChunk.model_validate(payload), diagnostic

    def _matching_terms(self, text: str) -> tuple[_TermEntry, ...]:
        found: list[tuple[int, int, str]] = []
        for start in range(len(text)):
            node = self._trie
            cursor = start
            while cursor < len(text) and text[cursor] in node:
                node = node[text[cursor]]
                cursor += 1
                normalized = node.get("")
                if normalized:
                    term = self._term_by_normalized[normalized]
                    before_ok = start == 0 or not text[start - 1].isalnum()
                    after_ok = cursor == len(text) or not text[cursor].isalnum()
                    if not _is_latin_word(normalized) or (before_ok and after_ok):
                        found.append((start, cursor, normalized))
        occupied: list[tuple[int, int]] = []
        selected: list[_TermEntry] = []
        seen: set[str] = set()
        for start, end, normalized in sorted(found, key=lambda item: (-(item[1] - item[0]), item[0])):
            if any(start < prior_end and prior_start < end for prior_start, prior_end in occupied):
                continue
            occupied.append((start, end))
            if normalized not in seen:
                selected.append(self._term_by_normalized[normalized])
                seen.add(normalized)
        return tuple(selected)


def _jsonl_bytes(records: list[StrictModel] | tuple[StrictModel, ...]) -> bytes:
    return "".join(record.model_dump_json() + "\n" for record in records).encode("utf-8")


def write_link_build(build: EntityLinkBuild, output_dir: Path) -> None:
    """Atomically write derived linked chunks, diagnostics, and the quality report."""
    reports_dir = output_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        output_dir / "linked-chunks.jsonl": _jsonl_bytes(build.chunks),
        output_dir / "link-diagnostics.jsonl": _jsonl_bytes(build.diagnostics),
        reports_dir / "entity-linking-quality.json": (
            build.report.model_dump_json(indent=2) + "\n"
        ).encode("utf-8"),
    }
    for path, payload in paths.items():
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_bytes(payload)
        os.replace(temporary, path)

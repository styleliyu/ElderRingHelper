"""Type-aware, deterministic evidence chunk construction."""

from __future__ import annotations

import hashlib
import json
import os
import tomllib
from collections import Counter, OrderedDict
from collections.abc import Iterable, Sequence
from pathlib import Path
from statistics import median
from typing import Any, Literal

from pydantic import Field, model_validator

from elden_rag.domain.evidence import ContentType, DocumentSpan, EvidenceChunk
from elden_rag.domain.p0 import DocumentSource, StrictModel, TextDocument


class AtomicRules(StrictModel):
    max_chars: int = Field(ge=200)
    overlap_chars: int = Field(ge=0)

    @model_validator(mode="after")
    def overlap_is_bounded(self) -> AtomicRules:
        if self.overlap_chars >= self.max_chars:
            raise ValueError("atomic overlap must be smaller than max_chars")
        return self


class DialogueRules(StrictModel):
    scene_suffix_digits: int = Field(ge=1, le=6)
    max_messages: int = Field(ge=2)
    max_chars: int = Field(ge=80)
    overlap_messages: int = Field(ge=0)

    @model_validator(mode="after")
    def overlap_is_bounded(self) -> DialogueRules:
        if self.overlap_messages >= self.max_messages:
            raise ValueError("dialogue overlap must be smaller than max_messages")
        return self


class ChunkingConfig(StrictModel):
    schema_version: Literal[1]
    rule_version: str = Field(min_length=1)
    publicly_releasable: bool
    atomic: AtomicRules
    dialogue: DialogueRules

    @classmethod
    def from_toml(cls, path: Path) -> ChunkingConfig:
        with path.open("rb") as handle:
            return cls.model_validate(tomllib.load(handle))


class LengthDistribution(StrictModel):
    minimum: int = Field(ge=0)
    median: float = Field(ge=0)
    p95: int = Field(ge=0)
    maximum: int = Field(ge=0)


class ChunkQualityReport(StrictModel):
    schema_version: Literal[1] = 1
    build_id: str = Field(pattern=r"^p1-[0-9a-f]{16}$")
    rule_version: str
    data_version: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    source_documents: int = Field(ge=0)
    chunks: int = Field(ge=0)
    counts_by_type: dict[str, int]
    lengths_by_type: dict[str, LengthDistribution]
    deduplication_strategy: Literal["exact_chunk_identity"] = "exact_chunk_identity"
    deduplicated_chunks: int = Field(ge=0)
    duplicate_content_groups: int = Field(ge=0)
    duplicate_chunks: int = Field(ge=0)
    overlap_chunks: int = Field(ge=0)
    overlap_document_reuses: int = Field(ge=0)
    anomalies: tuple[str, ...]
    chunks_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ChunkBuild(StrictModel):
    chunks: tuple[EvidenceChunk, ...]
    report: ChunkQualityReport


class ChunkBuilder:
    def __init__(self, *, config: ChunkingConfig, data_version: str) -> None:
        if not data_version.startswith("sha256:") or len(data_version) != 71:
            raise ValueError("data_version must be a sha256 fingerprint")
        self.config = config
        self.data_version = data_version

    def build(self, documents: Sequence[TextDocument]) -> ChunkBuild:
        units: list[tuple[str, Any]] = []
        dialogue_scenes: OrderedDict[tuple[str, str, str, bool | None], list[TextDocument]] = OrderedDict()
        for document in documents:
            if self._content_type(document) == "dialogue":
                scene_key = self._dialogue_scene_key(document)
                if scene_key not in dialogue_scenes:
                    dialogue_scenes[scene_key] = []
                    units.append(("dialogue", scene_key))
                dialogue_scenes[scene_key].append(document)
            else:
                units.append(("atomic", document))

        chunks: list[EvidenceChunk] = []
        for kind, value in units:
            if kind == "dialogue":
                chunks.extend(self._build_dialogue_scene(value, dialogue_scenes[value]))
            else:
                chunks.extend(self._build_atomic(value))
        unique_chunks = list({chunk.chunk_id: chunk for chunk in chunks}.values())
        deduplicated_chunks = len(chunks) - len(unique_chunks)
        self._ensure_unique_ids(unique_chunks)
        return ChunkBuild(
            chunks=tuple(unique_chunks),
            report=self._quality_report(documents, unique_chunks, deduplicated_chunks),
        )

    def _build_atomic(self, document: TextDocument) -> list[EvidenceChunk]:
        pieces = self._split_long_text(document.text)
        result: list[EvidenceChunk] = []
        for index, (start, end) in enumerate(pieces):
            text = document.text[start:end]
            result.append(
                self._make_chunk(
                    documents=[document],
                    text=text,
                    content_type=self._content_type(document),
                    spans=[DocumentSpan(document_id=document.id, document_sequence=0, start=start, end=end)],
                    overlap_document_ids=(document.id,) if index > 0 and start < pieces[index - 1][1] else (),
                    sequence_index=index,
                    sequence_count=len(pieces),
                    scene_id=None,
                )
            )
        return result

    def _build_dialogue_scene(
        self,
        scene_key: tuple[str, str, str, bool | None],
        documents: list[TextDocument],
    ) -> list[EvidenceChunk]:
        windows: list[list[TextDocument]] = []
        start = 0
        while start < len(documents):
            window: list[TextDocument] = []
            length = 0
            cursor = start
            while cursor < len(documents) and len(window) < self.config.dialogue.max_messages:
                addition = len(documents[cursor].text) + (1 if window else 0)
                if window and length + addition > self.config.dialogue.max_chars:
                    break
                window.append(documents[cursor])
                length += addition
                cursor += 1
            windows.append(window)
            if cursor == len(documents):
                break
            start = max(start + 1, cursor - self.config.dialogue.overlap_messages)

        result: list[EvidenceChunk] = []
        scene_positions = {document.id: position for position, document in enumerate(documents)}
        previous_ids: set[str] = set()
        for index, window in enumerate(windows):
            document_ids = {document.id for document in window}
            text = "\n".join(document.text for document in window)
            spans = [
                DocumentSpan(
                    document_id=document.id,
                    document_sequence=scene_positions[document.id],
                    start=0,
                    end=len(document.text),
                )
                for document in window
            ]
            result.append(
                self._make_chunk(
                    documents=window,
                    text=text,
                    content_type="dialogue",
                    spans=spans,
                    overlap_document_ids=tuple(document.id for document in window if document.id in previous_ids),
                    sequence_index=index,
                    sequence_count=len(windows),
                    scene_id="/".join(str(part) for part in scene_key),
                )
            )
            previous_ids = document_ids
        return result

    def _make_chunk(
        self,
        *,
        documents: list[TextDocument],
        text: str,
        content_type: ContentType,
        spans: list[DocumentSpan],
        overlap_document_ids: tuple[str, ...],
        sequence_index: int,
        sequence_count: int,
        scene_id: str | None,
    ) -> EvidenceChunk:
        document_ids = tuple(document.id for document in documents)
        identity = self._digest(
            {
                "rule_version": self.config.rule_version,
                "content_type": content_type,
                "document_ids": document_ids,
                "spans": [span.model_dump(mode="json") for span in spans],
                "text": text,
            }
        )
        sources = tuple(
            DocumentSource.model_validate(value)
            for value in {
                json.dumps(document.source.model_dump(mode="json"), ensure_ascii=False, sort_keys=True): document.source
                for document in documents
            }.values()
        )
        dlc_values = {document.metadata.get("is_dlc") for document in documents if isinstance(document.metadata.get("is_dlc"), bool)}
        is_dlc = next(iter(dlc_values)) if len(dlc_values) == 1 else None
        title = documents[0].title if len(documents) == 1 else f"{documents[0].subcategory} · {scene_id}"
        return EvidenceChunk(
            evidence_id=f"evidence:{identity[:32]}",
            chunk_id=f"chunk:{identity[:32]}",
            content_type=content_type,
            category=documents[0].category,
            subcategory=documents[0].subcategory,
            title=title,
            text=text,
            language=documents[0].language,
            document_ids=document_ids,
            document_spans=tuple(spans),
            overlap_document_ids=overlap_document_ids,
            sequence_index=sequence_index,
            sequence_count=sequence_count,
            scene_id=scene_id,
            speaker=None,
            sources=sources,
            game_version=None,
            data_version=self.data_version,
            rule_version=self.config.rule_version,
            content_hash=f"sha256:{hashlib.sha256(text.encode('utf-8')).hexdigest()}",
            is_dlc=is_dlc,
            publicly_releasable=self.config.publicly_releasable,
        )

    def _split_long_text(self, text: str) -> list[tuple[int, int]]:
        maximum = self.config.atomic.max_chars
        if len(text) <= maximum:
            return [(0, len(text))]
        overlap = self.config.atomic.overlap_chars
        pieces: list[tuple[int, int]] = []
        start = 0
        break_chars = "\n。！？.!?；;"
        while start < len(text):
            hard_end = min(len(text), start + maximum)
            end = hard_end
            if hard_end < len(text):
                floor = start + maximum // 2
                candidates = [text.rfind(char, floor, hard_end) for char in break_chars]
                boundary = max(candidates)
                if boundary >= floor:
                    end = boundary + 1
            pieces.append((start, end))
            if end == len(text):
                break
            start = max(start + 1, end - overlap)
        return pieces

    def _dialogue_scene_key(self, document: TextDocument) -> tuple[str, str, str, bool | None]:
        record_id = str(document.metadata.get("game_text_id", document.source.record_ids[0]))
        suffix = self.config.dialogue.scene_suffix_digits
        scene = record_id[:-suffix] if len(record_id) > suffix else record_id
        is_dlc = document.metadata.get("is_dlc")
        return (document.source.file, document.language, scene, is_dlc if isinstance(is_dlc, bool) else None)

    @staticmethod
    def _content_type(document: TextDocument) -> ContentType:
        table = document.source.table or ""
        if table == "TalkMsg.fmg":
            return "dialogue"
        if table == "MovieSubtitle.fmg":
            return "cutscene"
        if table in {"EventTextForTalk.fmg", "EventTextForMap.fmg"}:
            return "world_text"
        if table.startswith("Tutorial"):
            return "tutorial"
        if table.startswith("Loading"):
            return "loading_text"
        if table in {"locations", "PlaceName.fmg", "PlaceName"}:
            return "location"
        if table in {"npcs", "bosses", "creatures", "NpcName.fmg", "NpcName"}:
            return "character_profile"
        if document.metadata.get("dataset_id") == "convergence":
            if document.category == "法魂人物参数" and table in {"NpcParam", "EMEVD"}:
                return "character_profile"
            if document.category == "法魂地点参数" and table in {"WorldMapPointParam", "BonfireWarpParam"}:
                return "location"
        if any(token in table for token in ("Goods", "Weapon", "Protector", "Accessory", "Gem", "Arts")) or table in {
            "items", "weapons", "shields", "armors", "talismans", "sorceries", "incantations", "ashes", "spirits", "ammos"
        }:
            return "item_description"
        return "other"

    def _quality_report(
        self,
        documents: Sequence[TextDocument],
        chunks: list[EvidenceChunk],
        deduplicated_chunks: int,
    ) -> ChunkQualityReport:
        serialized = [chunk.model_dump_json() for chunk in chunks]
        stream = "\n".join(serialized) + ("\n" if serialized else "")
        chunks_sha256 = hashlib.sha256(stream.encode("utf-8")).hexdigest()
        by_type: dict[str, list[int]] = {}
        for chunk in chunks:
            by_type.setdefault(chunk.content_type, []).append(len(chunk.text))
        content_counts = Counter(chunk.content_hash for chunk in chunks)
        duplicate_groups = [count for count in content_counts.values() if count > 1]
        overlaps = [chunk for chunk in chunks if chunk.overlap_document_ids]
        build_hash = self._digest(
            {
                "rule_version": self.config.rule_version,
                "data_version": self.data_version,
                "chunks_sha256": chunks_sha256,
            }
        )
        return ChunkQualityReport(
            build_id=f"p1-{build_hash[:16]}",
            rule_version=self.config.rule_version,
            data_version=self.data_version,
            source_documents=len(documents),
            chunks=len(chunks),
            counts_by_type={key: len(values) for key, values in sorted(by_type.items())},
            lengths_by_type={key: self._distribution(values) for key, values in sorted(by_type.items())},
            deduplicated_chunks=deduplicated_chunks,
            duplicate_content_groups=len(duplicate_groups),
            duplicate_chunks=sum(count - 1 for count in duplicate_groups),
            overlap_chunks=len(overlaps),
            overlap_document_reuses=sum(len(chunk.overlap_document_ids) for chunk in overlaps),
            anomalies=tuple(self._anomalies(documents, chunks)),
            chunks_sha256=chunks_sha256,
        )

    @staticmethod
    def _distribution(values: list[int]) -> LengthDistribution:
        ordered = sorted(values)
        p95_index = min(len(ordered) - 1, int(len(ordered) * 0.95))
        return LengthDistribution(
            minimum=ordered[0],
            median=median(ordered),
            p95=ordered[p95_index],
            maximum=ordered[-1],
        )

    @staticmethod
    def _anomalies(
        documents: Sequence[TextDocument], chunks: list[EvidenceChunk]
    ) -> Iterable[str]:
        represented = {document_id for chunk in chunks for document_id in chunk.document_ids}
        missing = [document.id for document in documents if document.id not in represented]
        if missing:
            yield f"{len(missing)} source documents are not represented"
        if any(not chunk.text.strip() for chunk in chunks):
            yield "one or more chunks have blank text"

    @staticmethod
    def _ensure_unique_ids(chunks: list[EvidenceChunk]) -> None:
        ids = [chunk.chunk_id for chunk in chunks]
        if len(ids) != len(set(ids)):
            raise ValueError("chunk ID collision detected")

    @staticmethod
    def _digest(value: Any) -> str:
        payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def write_build(build: ChunkBuild, output_root: Path) -> Path:
    """Atomically write deterministic, derived chunk artifacts."""
    build_dir = output_root / build.report.build_id
    reports_dir = build_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    chunks_path = build_dir / "chunks.jsonl"
    report_path = reports_dir / "chunk-quality.json"
    chunks_temp = chunks_path.with_suffix(".jsonl.tmp")
    report_temp = report_path.with_suffix(".json.tmp")
    with chunks_temp.open("w", encoding="utf-8", newline="\n") as handle:
        for chunk in build.chunks:
            handle.write(chunk.model_dump_json() + "\n")
    report_temp.write_text(build.report.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(chunks_temp, chunks_path)
    os.replace(report_temp, report_path)
    return build_dir

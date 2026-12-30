"""Deterministic, offline construction and atomic publication of the SQLite projection.

The JSONL/P0 assets remain authoritative.  This module validates those inputs,
builds a new database in a temporary directory, runs SQLite and reference
checks, and only then switches ``current-manifest.json``.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal, Protocol, TypeVar

from pydantic import Field

from elden_rag.domain.build_inputs import BuildInputError, DetailProjection, P0Snapshot
from elden_rag.domain.evidence import EvidenceChunk
from elden_rag.domain.linking import LinkDiagnostic, LinkQualityReport, RelationCandidate
from elden_rag.domain.p0 import (
    Acquisition,
    CharacterRelationship,
    CreatureDropRelation,
    DocumentSource,
    Entity,
    NumericStat,
    SkillReferenceValue,
    SourceRef,
    StrictModel,
    TextDocument,
    ThemeTag,
    WeaponSkillBinding,
)
from elden_rag.domain.tokenization import lexicon_from_aliases
from elden_rag.storage.fts_builder import build_fts_index, load_lexical_config


_ROOT = Path(__file__).resolve().parents[3]
_T = TypeVar("_T", bound=StrictModel)


class SnapshotReader(Protocol):
    def load(self) -> P0Snapshot: ...


class DetailReader(Protocol):
    def load(self, snapshot: P0Snapshot) -> tuple[DetailProjection, tuple[Path, ...]]: ...

    def local_source_ref(self) -> SourceRef: ...


@dataclass(frozen=True, slots=True)
class ProjectionInputs:
    """Reader factories for offline builds. Explicit inputs bypass default ingestion."""

    snapshot_reader: Callable[..., SnapshotReader]
    detail_reader: Callable[..., DetailReader]

    @classmethod
    def defaults(cls) -> ProjectionInputs:
        from elden_rag.ingest import DetailInputs, P0Adapter

        return cls(snapshot_reader=P0Adapter, detail_reader=DetailInputs)


class BuildIntegrityError(RuntimeError):
    """Raised when the temporary SQLite build fails an integrity/reference check."""


class SQLiteBuildManifest(StrictModel):
    """Published build metadata; hashes describe logical input and output state."""

    schema_version: Literal[1] = 1
    build_id: str = Field(pattern=r"^p1-[0-9a-f]{16}$")
    database_path: str = Field(min_length=1)
    database_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_sql_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    options: dict[str, Any]
    input_manifest: dict[str, Any]
    source_artifacts: tuple[dict[str, Any], ...]
    counts: dict[str, int]


@dataclass(frozen=True, slots=True)
class SQLiteBuildResult:
    """Paths and metadata returned after a successful atomic publication."""

    build_id: str
    database_path: Path
    build_manifest_path: Path
    current_manifest_path: Path
    manifest: SQLiteBuildManifest


@dataclass(frozen=True, slots=True)
class _LoadedAssets:
    snapshot: P0Snapshot
    build_id: str
    chunks: tuple[EvidenceChunk, ...]
    diagnostics: tuple[LinkDiagnostic, ...]
    candidates: tuple[RelationCandidate, ...]
    link_report: LinkQualityReport
    source_paths: tuple[Path, ...]


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _content_input_manifest(manifest: Any) -> dict[str, Any]:
    """Return the content-addressed portion of an ingest input manifest."""

    payload = manifest.model_dump(mode="json") if hasattr(manifest, "model_dump") else manifest
    return {
        "schema_version": payload["schema_version"],
        "files": [
            {
                key: item[key]
                for key in ("role", "path", "sha256", "size_bytes")
                if key in item
            }
            for item in payload["files"]
        ],
    }


def _jsonable(value: Any) -> Any:
    if isinstance(value, StrictModel):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _json(value: Any) -> str:
    return _canonical(_jsonable(value))


def _json_or_none(value: Any) -> str | None:
    return None if value is None else _json(value)


def _normalise(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _int_bool(value: bool | None) -> int | None:
    if value is None:
        return None
    return int(value)


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _publish_immutable_build(root: Path, staging: Path, build_id: str, *, version: int) -> Path:
    """Install a complete directory once. A racing identical build may already own it."""
    if staging.resolve().parent != root.resolve():
        raise BuildIntegrityError(f"schema-v{version} temporary build is outside output root")
    target = root / build_id
    files = ("knowledge.sqlite3", "build-manifest.json")
    if version == 2:
        files += ("reports/data-quality.json",)
    if not target.exists():
        try:
            os.replace(staging, target)
            return target
        except OSError as exc:
            if not target.is_dir():
                raise BuildIntegrityError(f"cannot atomically publish schema-v{version} build: {exc}") from exc
    if target.resolve() != root.resolve() / build_id or not all(
        (target / name).is_file()
        and (target / name).resolve().is_relative_to(target.resolve())
        and _file_hash(target / name) == _file_hash(staging / name)
        for name in files
    ):
        raise BuildIntegrityError(f"immutable schema-v{version} build already exists with different content: {build_id}")
    shutil.rmtree(staging)
    return target


def _select_build(root: Path, payload: dict[str, Any]) -> Path:
    """Publish only a complete pointer, with a separate staging file per writer."""
    current = root / "current-manifest.json"
    fd, temporary = tempfile.mkstemp(dir=root, prefix=".current-manifest-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(_canonical(payload) + "\n")
        os.replace(temporary, current)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return current


def _jsonl_bytes(records: Sequence[StrictModel]) -> bytes:
    return "".join(record.model_dump_json() + "\n" for record in records).encode("utf-8")


def _read_jsonl(path: Path, model: type[_T]) -> tuple[_T, ...]:
    if not path.is_file():
        raise BuildInputError(f"missing build input: {path}")
    records: list[_T] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    records.append(model.model_validate_json(line))
                except Exception as exc:  # Pydantic gives the useful line context below.
                    raise BuildInputError(f"{path}:{line_number}: invalid record: {exc}") from exc
    except UnicodeError as exc:
        raise BuildInputError(f"{path}: invalid UTF-8: {exc}") from exc
    return tuple(records)


def _artifact_record(path: Path, *, root: Path, records: int | None = None) -> dict[str, Any]:
    try:
        display = path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        display = path.resolve().as_posix()
    result: dict[str, Any] = {
        "path": display,
        "sha256": _file_hash(path),
        "size_bytes": path.stat().st_size,
    }
    if records is not None:
        result["records"] = records
    return result


class _SourceCatalog:
    """Stable source rows shared by structured and evidence records."""

    def __init__(self, build_id: str) -> None:
        self.build_id = build_id
        self.rows: dict[str, tuple[Any, ...]] = {}

    def add_ref(self, source: SourceRef) -> str:
        payload = source.model_dump(mode="json")
        key = hashlib.sha256(_canonical({"kind": "source_ref", **payload}).encode("utf-8")).hexdigest()
        self.rows.setdefault(
            key,
            (
                key,
                self.build_id,
                source.source_id,
                source.kind,
                source.path,
                None,
                None,
                source.license,
                None,
                source.revision,
                source.captured_at.isoformat(),
                source.game_version,
                source.usage_restrictions,
                "[]",
                None,
                "",
            ),
        )
        return key

    def add_document(self, source: DocumentSource) -> str:
        payload = source.model_dump(mode="json")
        key = hashlib.sha256(_canonical({"kind": "document_source", **payload}).encode("utf-8")).hexdigest()
        self.rows.setdefault(
            key,
            (
                key,
                self.build_id,
                source.dataset,
                "fact",
                source.file,
                source.dataset,
                source.file,
                source.license,
                source.repository_url,
                source.revision,
                None,
                None,
                "",
                _json(source.record_ids),
                source.table,
                source.url,
            ),
        )
        return key

    def add_refs(self, sources: Iterable[SourceRef]) -> tuple[str, ...]:
        return tuple(self.add_ref(source) for source in sources)

    def add_documents(self, sources: Iterable[DocumentSource]) -> tuple[str, ...]:
        return tuple(self.add_document(source) for source in sources)


class SQLiteBuilder:
    """Build one complete SQLite projection from P0 and P1-T5 artifacts."""

    def __init__(
        self,
        p0_root: Path | str = _ROOT / "data" / "p0",
        documents_path: Path | str = _ROOT / "data" / "normalized" / "documents.jsonl",
        schema_path: Path | str = _ROOT / "schemas" / "p0.schema.json",
        rag_build_dir: Path | str = _ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b",
        output_root: Path | str | None = None,
        *,
        include_pvp: bool = False,
        schema_sql_path: Path | str | None = None,
        lexical_config_path: Path | str | None = None,
        inputs: ProjectionInputs | None = None,
    ) -> None:
        self.inputs = inputs if inputs is not None else ProjectionInputs.defaults()
        self.p0_root = Path(p0_root).resolve()
        self.documents_path = Path(documents_path).resolve()
        self.schema_path = Path(schema_path).resolve()
        self.rag_build_dir = Path(rag_build_dir).resolve()
        self.output_root = (Path(output_root).resolve() if output_root else self.rag_build_dir.parent.resolve())
        self.include_pvp = include_pvp
        self.schema_sql_path = (
            Path(schema_sql_path).resolve()
            if schema_sql_path
            else Path(__file__).with_name("schema.sql").resolve()
        )
        self.lexical_config_path = (
            Path(lexical_config_path).resolve()
            if lexical_config_path
            else _ROOT / "config" / "rag" / "lexical.toml"
        )
        self.lexical_config = load_lexical_config(self.lexical_config_path)

    def _lexical_options(self) -> dict[str, Any]:
        return {
            "path": self._repo_relative(self.lexical_config_path),
            "sha256": self.lexical_config.sha256,
            "config_version": self.lexical_config.config_version,
            "selected_candidate": self.lexical_config.selected_candidate.candidate_id,
            "tokenizer": self.lexical_config.tokenizer,
            "index_title": self.lexical_config.index_title,
        }

    def build(self) -> SQLiteBuildResult:
        assets = self._load_assets()
        schema_bytes = self.schema_sql_path.read_bytes()
        inputs = {
            "schema_version": 1,
            "schema_sql_sha256": hashlib.sha256(schema_bytes).hexdigest(),
            "options": {
                "base_build_id": assets.build_id,
                "include_pvp": self.include_pvp,
                "lexical_config": self._lexical_options(),
            },
            "input_manifest": _content_input_manifest(assets.snapshot.report.input_manifest),
            "source_artifacts": [
                _artifact_record(path, root=self.rag_build_dir.parent.parent,
                                 records=self._artifact_records(path, assets))
                for path in assets.source_paths
            ],
        }
        build_id = "p1-" + hashlib.sha256(_canonical(inputs).encode("utf-8")).hexdigest()[:16]
        assets = replace(assets, build_id=build_id)
        self.output_root.mkdir(parents=True, exist_ok=True)
        source_catalog = _SourceCatalog(assets.build_id)
        rows = self._prepare_rows(assets, source_catalog)
        counts = {name: len(value) for name, value in rows.items()}
        counts["candidate_relations"] = len(assets.candidates)
        counts["p0_documents"] = len(assets.snapshot.documents)

        semantic_payload = {
            **inputs,
            "build_id": assets.build_id,
            "database_path": f"{assets.build_id}/knowledge.sqlite3",
            "counts": counts,
        }
        manifest_sha256 = hashlib.sha256(_canonical(semantic_payload).encode("utf-8")).hexdigest()

        temp_root: Path | None = Path(tempfile.mkdtemp(prefix=f".{assets.build_id}-", dir=self.output_root))
        temporary_db = temp_root / "knowledge.sqlite3"
        try:
            self._build_database(
                temporary_db,
                assets.build_id,
                manifest_sha256,
                semantic_payload,
                rows,
                schema_bytes,
            )
            database_sha256 = _file_hash(temporary_db)
            manifest = SQLiteBuildManifest(
                **semantic_payload,
                database_sha256=database_sha256,
                manifest_sha256=manifest_sha256,
            )
            temporary_manifest = temp_root / "build-manifest.json"
            temporary_manifest.write_text(
                manifest.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n"
            )

            build_dir = _publish_immutable_build(self.output_root, temp_root, assets.build_id, version=1)
            temp_root = None
            current_payload = {
                "schema_version": 1,
                "active_build_id": assets.build_id,
                "database_path": f"{assets.build_id}/knowledge.sqlite3",
                "build_manifest_path": f"{assets.build_id}/build-manifest.json",
                "database_sha256": database_sha256,
                "manifest_sha256": manifest_sha256,
            }
            current_path = _select_build(self.output_root, current_payload)
            return SQLiteBuildResult(
                build_id=assets.build_id,
                database_path=build_dir / "knowledge.sqlite3",
                build_manifest_path=build_dir / "build-manifest.json",
                current_manifest_path=current_path,
                manifest=manifest,
            )
        finally:
            if temp_root is not None:
                shutil.rmtree(temp_root, ignore_errors=True)

    @staticmethod
    def _repo_relative(path: Path) -> str:
        try:
            return path.resolve().relative_to(_ROOT.resolve()).as_posix()
        except ValueError:
            return path.resolve().as_posix()

    def _load_assets(self) -> _LoadedAssets:
        snapshot = self.inputs.snapshot_reader(
            p0_root=self.p0_root,
            documents_path=self.documents_path,
            schema_path=self.schema_path,
            include_pvp=self.include_pvp,
        ).load()
        required = {
            "chunks": self.rag_build_dir / "chunks.jsonl",
            "linked_chunks": self.rag_build_dir / "linked-chunks.jsonl",
            "diagnostics": self.rag_build_dir / "link-diagnostics.jsonl",
            "candidates": self.rag_build_dir / "relation-candidates.jsonl",
            "chunk_report": self.rag_build_dir / "reports" / "chunk-quality.json",
            "link_report": self.rag_build_dir / "reports" / "entity-linking-quality.json",
        }
        missing = [f"{key}={path}" for key, path in required.items() if not path.is_file()]
        if missing:
            raise BuildInputError("missing P1-T5 assets: " + ", ".join(missing))
        try:
            chunk_report = json.loads(required["chunk_report"].read_text(encoding="utf-8"))
            link_report = LinkQualityReport.model_validate_json(
                required["link_report"].read_text(encoding="utf-8")
            )
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            raise BuildInputError(f"invalid P1-T5 report: {exc}") from exc
        build_id = str(chunk_report.get("build_id", ""))
        if build_id != link_report.build_id:
            raise BuildInputError("chunk and entity-link reports use different build IDs")
        chunks = _read_jsonl(required["chunks"], EvidenceChunk)
        linked = _read_jsonl(required["linked_chunks"], EvidenceChunk)
        diagnostics = _read_jsonl(required["diagnostics"], LinkDiagnostic)
        candidates = _read_jsonl(required["candidates"], RelationCandidate)
        self._verify_artifacts(
            required,
            chunk_report,
            link_report,
            chunks,
            linked,
            diagnostics,
            candidates,
            build_id,
        )
        return _LoadedAssets(
            snapshot=snapshot,
            build_id=build_id,
            chunks=linked,
            diagnostics=diagnostics,
            candidates=candidates,
            link_report=link_report,
            source_paths=tuple(required.values()),
        )

    @staticmethod
    def _artifact_records(path: Path, assets: _LoadedAssets) -> int | None:
        name = path.name
        if name == "chunks.jsonl" or name == "linked-chunks.jsonl":
            return len(assets.chunks)
        if name == "link-diagnostics.jsonl":
            return len(assets.diagnostics)
        if name == "relation-candidates.jsonl":
            return len(assets.candidates)
        if name == "chunk-quality.json":
            return 1
        if name == "entity-linking-quality.json":
            return 1
        return None

    @staticmethod
    def _verify_artifacts(
        paths: dict[str, Path],
        chunk_report: dict[str, Any],
        link_report: LinkQualityReport,
        chunks: tuple[EvidenceChunk, ...],
        linked: tuple[EvidenceChunk, ...],
        diagnostics: tuple[LinkDiagnostic, ...],
        candidates: tuple[RelationCandidate, ...],
        build_id: str,
    ) -> None:
        if chunk_report.get("schema_version") != 1 or chunk_report.get("chunks") != len(chunks):
            raise BuildInputError("chunk report count/schema does not match chunks.jsonl")
        if _file_hash(paths["chunks"]) != chunk_report.get("chunks_sha256"):
            raise BuildInputError("chunks.jsonl hash does not match chunk-quality.json")
        if link_report.chunks != len(linked) or link_report.chunks != len(diagnostics):
            raise BuildInputError("entity-linking report counts do not match P1-T5 JSONL")
        if _file_hash(paths["linked_chunks"]) != link_report.linked_chunks_sha256:
            raise BuildInputError("linked-chunks.jsonl hash does not match entity-linking-quality.json")
        if _file_hash(paths["diagnostics"]) != link_report.diagnostics_sha256:
            raise BuildInputError("link-diagnostics.jsonl hash does not match entity-linking-quality.json")
        if link_report.relation_candidates_sha256:
            if _file_hash(paths["candidates"]) != link_report.relation_candidates_sha256:
                raise BuildInputError("relation-candidates.jsonl hash does not match entity-linking-quality.json")
        if len(candidates) != link_report.candidate_relations:
            raise BuildInputError("candidate count does not match entity-linking-quality.json")
        base_by_id = {chunk.chunk_id: chunk for chunk in chunks}
        linked_by_id = {chunk.chunk_id: chunk for chunk in linked}
        if len(base_by_id) != len(chunks) or len(linked_by_id) != len(linked):
            raise BuildInputError("duplicate chunk IDs in P1-T5 assets")
        if set(base_by_id) != set(linked_by_id):
            raise BuildInputError("linked chunks do not cover the source chunk set")
        diagnostic_by_id = {item.chunk_id: item for item in diagnostics}
        if len(diagnostic_by_id) != len(diagnostics) or set(diagnostic_by_id) != set(linked_by_id):
            raise BuildInputError("link diagnostics do not cover the source chunk set")
        for chunk in linked:
            diagnostic = diagnostic_by_id[chunk.chunk_id]
            if diagnostic.evidence_id != chunk.evidence_id:
                raise BuildInputError(f"evidence ID mismatch for {chunk.chunk_id}")
            source_payload = base_by_id[chunk.chunk_id].model_dump(mode="json")
            linked_payload = chunk.model_dump(mode="json")
            source_payload.pop("entity_ids", None)
            linked_payload.pop("entity_ids", None)
            if source_payload != linked_payload:
                raise BuildInputError(f"linked chunk changed non-link fields for {chunk.chunk_id}")
            diagnostic_ids = tuple(sorted(link.entity_id for link in diagnostic.links))
            if diagnostic_ids != tuple(sorted(chunk.entity_ids)):
                raise BuildInputError(f"chunk/entity diagnostic mismatch for {chunk.chunk_id}")
        candidate_ids = {candidate.candidate_id for candidate in candidates}
        if len(candidate_ids) != len(candidates):
            raise BuildInputError("duplicate relation candidate IDs")
        if any(candidate.status != "unconfirmed" or candidate.proposed_relationship_type is not None for candidate in candidates):
            raise BuildInputError("unconfirmed relation candidate boundary was violated")
        if not build_id.startswith("p1-"):
            raise BuildInputError(f"unsupported P1 build ID: {build_id}")

    def _prepare_rows(self, assets: _LoadedAssets, sources: _SourceCatalog) -> dict[str, list[tuple[Any, ...]]]:
        snapshot = assets.snapshot
        rows: dict[str, list[tuple[Any, ...]]] = {
            "sources": [],
            "entities": [],
            "aliases": [],
            "facts": [],
            "stats": [],
            "acquisitions": [],
            "relations": [],
            "chunks": [],
            "chunk_entities": [],
            "weapon_skill_relations": [],
            "skill_reference_values": [],
            "creature_drop_relations": [],
        }
        for document in snapshot.documents:
            sources.add_document(document.source)
        for entity in snapshot.entities:
            sources.add_refs(entity.source_refs)
            rows["entities"].append(self._entity_row(assets.build_id, entity))
            rows["aliases"].extend(self._alias_rows(assets.build_id, entity))
        for stat in snapshot.numeric_stats:
            sources.add_refs(stat.source_refs)
            rows["stats"].append(self._stat_row(assets.build_id, stat))
        for acquisition in snapshot.acquisitions:
            sources.add_refs(acquisition.source_refs)
            rows["acquisitions"].append(self._acquisition_row(assets.build_id, acquisition))
        for tag in snapshot.theme_tags:
            sources.add_refs(tag.source_refs)
            rows["facts"].append(self._fact_row(assets.build_id, tag))
        for relationship in snapshot.relationships:
            sources.add_refs(relationship.source_refs)
            for evidence in relationship.evidence:
                sources.add_ref(evidence.source_ref)
            rows["relations"].append(self._relation_row(assets.build_id, relationship))
        for binding in snapshot.weapon_skill_bindings:
            sources.add_refs(binding.source_refs)
            rows["weapon_skill_relations"].append(
                self._weapon_skill_row(assets.build_id, binding)
            )
        for reference in snapshot.skill_reference_values:
            sources.add_refs(reference.source_refs)
            rows["skill_reference_values"].append(
                self._skill_reference_row(assets.build_id, reference)
            )
        for relation in snapshot.creature_drop_relations:
            sources.add_refs(relation.source_refs)
            rows["creature_drop_relations"].append(
                self._creature_drop_row(assets.build_id, relation)
            )
        diagnostics = {item.chunk_id: item for item in assets.diagnostics}
        for chunk in assets.chunks:
            sources.add_documents(chunk.sources)
            rows["chunks"].append(self._chunk_row(assets.build_id, chunk))
            rows["chunk_entities"].extend(
                self._chunk_entity_rows(assets.build_id, chunk, diagnostics[chunk.chunk_id])
            )
        rows["sources"] = list(sources.rows.values())
        for key in rows:
            rows[key].sort(key=lambda row: tuple("" if value is None else str(value) for value in row))
        return rows

    @staticmethod
    def _entity_row(build_id: str, entity: Entity) -> tuple[Any, ...]:
        return (
            entity.entity_id,
            build_id,
            entity.game_id,
            entity.entity_type,
            entity.subcategory,
            entity.name_zh,
            entity.name_en,
            _normalise(entity.name_zh) if entity.name_zh else None,
            _normalise(entity.name_en) if entity.name_en else None,
            entity.identity_id,
            entity.form_id,
            int(entity.identity_primary),
            _int_bool(entity.is_dlc),
            entity.description,
            entity.verification_status,
            _json(entity.source_refs),
        )

    @staticmethod
    def _alias_rows(build_id: str, entity: Entity) -> list[tuple[Any, ...]]:
        values: list[tuple[str, str | None]] = []
        if entity.name_zh:
            values.append(("name_zh", entity.name_zh))
        if entity.name_en:
            values.append(("name_en", entity.name_en))
        values.extend(("alias", value) for value in entity.aliases)
        values.extend(("shared_alias", value) for value in entity.shared_aliases)
        values.extend(("form_alias", value) for value in entity.form_aliases)
        values.extend(("evidence_alias", value) for value in entity.evidence_aliases)
        result: list[tuple[Any, ...]] = []
        seen: set[tuple[str, str]] = set()
        for alias_type, alias in values:
            if not alias:
                continue
            normalized = _normalise(alias)
            key = alias_type, normalized
            if not normalized or key in seen:
                continue
            seen.add(key)
            alias_id = "alias:" + hashlib.sha256(
                f"{entity.entity_id}\0{alias_type}\0{normalized}".encode("utf-8")
            ).hexdigest()[:32]
            result.append((alias_id, build_id, entity.entity_id, alias, normalized, alias_type))
        return result

    @staticmethod
    def _stat_row(build_id: str, stat: NumericStat) -> tuple[Any, ...]:
        stat_id = "stat:" + hashlib.sha256(_json(stat).encode("utf-8")).hexdigest()[:32]
        return (
            stat_id,
            build_id,
            stat.entity_id,
            stat.game_version,
            stat.context,
            _json_or_none(stat.damage_types),
            _json_or_none(stat.requirements),
            _json_or_none(stat.scaling),
            stat.weight,
            stat.fp_cost,
            stat.stamina_cost,
            _json_or_none(stat.status_buildup),
            stat.upgrade_level,
            stat.affinity,
            _json(stat.source_refs),
        )

    @staticmethod
    def _acquisition_row(build_id: str, record: Acquisition) -> tuple[Any, ...]:
        return (
            record.acquisition_id,
            build_id,
            record.entity_id,
            record.region,
            record.location,
            record.acquisition_type,
            record.source_entity,
            _json_or_none(record.requirements),
            _json_or_none(record.prerequisites),
            record.earliest_stage,
            _int_bool(record.is_repeatable),
            record.local_param_row_id,
            record.source_flag_id,
            record.source_record_id,
            _json(record.source_tags),
            record.verification_status,
            _json(record.source_refs),
        )

    @staticmethod
    def _fact_row(build_id: str, tag: ThemeTag) -> tuple[Any, ...]:
        return (
            tag.tag_id,
            build_id,
            tag.entity_id,
            "theme_tag",
            tag.theme,
            tag.subtype,
            tag.relation,
            tag.basis,
            tag.evidence,
            int(tag.include_in_build),
            _json(tag),
            _json(tag.source_refs),
        )

    @staticmethod
    def _relation_row(build_id: str, relationship: CharacterRelationship) -> tuple[Any, ...]:
        return (
            relationship.relationship_id,
            build_id,
            relationship.source_entity_id,
            relationship.target_entity_id,
            relationship.relationship_type,
            relationship.relationship_category,
            relationship.directionality,
            relationship.confidence,
            relationship.certainty,
            relationship.assertion_type,
            relationship.inference_note,
            relationship.event_name,
            _json(relationship.evidence),
            _json(relationship.source_refs),
        )

    @staticmethod
    def _weapon_skill_row(build_id: str, binding: WeaponSkillBinding) -> tuple[Any, ...]:
        return (
            binding.relation_id,
            build_id,
            binding.weapon_entity_id,
            binding.skill_entity_id,
            binding.binding_kind,
            int(binding.is_primary),
            binding.slot_role,
            int(binding.is_default),
            int(binding.is_replaceable),
            binding.compatibility_category,
            binding.resolution_status,
            _json(binding.gem_entity_ids),
            _json(binding.source_refs),
        )

    @staticmethod
    def _skill_reference_row(build_id: str, reference: SkillReferenceValue) -> tuple[Any, ...]:
        return (
            reference.reference_id,
            build_id,
            reference.skill_entity_id,
            reference.weapon_entity_id,
            reference.action_label,
            reference.fp_cost_display,
            reference.poise_display,
            reference.attack_display,
            reference.special_modifier_display,
            reference.stance_damage_display,
            reference.damage_type_display,
            reference.notes,
            reference.game_version,
            reference.source_kind,
            reference.source_credit,
            reference.verification_status,
            _json(reference.source_refs),
        )

    @staticmethod
    def _creature_drop_row(
        build_id: str, relation: CreatureDropRelation
    ) -> tuple[Any, ...]:
        return (
            relation.relation_id,
            build_id,
            relation.creature_entity_id,
            relation.item_entity_id,
            relation.relation,
            _json(relation.npc_param_ids),
            _json(relation.item_lot_ids),
            _json(relation.source_refs),
        )

    @staticmethod
    def _chunk_row(build_id: str, chunk: EvidenceChunk) -> tuple[Any, ...]:
        return (
            chunk.chunk_id,
            build_id,
            chunk.evidence_id,
            chunk.content_type,
            chunk.category,
            chunk.subcategory,
            chunk.title,
            chunk.text,
            chunk.language,
            _json(chunk.document_ids),
            _json(chunk.document_spans),
            _json(chunk.overlap_document_ids),
            chunk.sequence_index,
            chunk.sequence_count,
            chunk.scene_id,
            chunk.speaker,
            _json(chunk.entity_ids),
            chunk.evidence_kind,
            chunk.evidence_strength,
            _json(chunk.sources),
            chunk.game_version,
            chunk.data_version,
            chunk.rule_version,
            chunk.content_hash,
            _int_bool(chunk.is_dlc),
            int(chunk.publicly_releasable),
        )

    @staticmethod
    def _chunk_entity_rows(build_id: str, chunk: EvidenceChunk, diagnostic: LinkDiagnostic) -> list[tuple[Any, ...]]:
        links = {link.entity_id: link for link in diagnostic.links}
        return [
            (
                build_id,
                chunk.chunk_id,
                entity_id,
                links[entity_id].method,
                links[entity_id].matched_value,
                links[entity_id].confidence,
            )
            for entity_id in sorted(chunk.entity_ids)
        ]

    def _build_database(
        self,
        database_path: Path,
        build_id: str,
        manifest_sha256: str,
        semantic_payload: dict[str, Any],
        rows: dict[str, list[tuple[Any, ...]]],
        schema_bytes: bytes,
    ) -> None:
        connection: sqlite3.Connection | None = None
        try:
            connection = sqlite3.connect(database_path)
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = DELETE")
            connection.execute("PRAGMA synchronous = FULL")
            connection.executescript(schema_bytes.decode("utf-8"))
            connection.execute(
                "INSERT INTO build_manifest(build_id, schema_version, manifest_sha256, manifest_json) VALUES (?, ?, ?, ?)",
                (build_id, 1, manifest_sha256, _canonical(semantic_payload)),
            )
            self._insert_rows(connection, rows)
            lexicon = lexicon_from_aliases(row[3] for row in rows["aliases"])
            fts_stats = build_fts_index(
                connection,
                self.lexical_config.selected_candidate,
                lexicon=lexicon,
                index_title=self.lexical_config.index_title,
            )
            if fts_stats.rows != len(rows["chunks"]):
                raise BuildIntegrityError(
                    f"FTS row count mismatch: {fts_stats.rows} != {len(rows['chunks'])}"
                )
            connection.commit()
            integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise BuildIntegrityError(f"SQLite integrity_check failed: {integrity}")
            foreign = connection.execute("PRAGMA foreign_key_check").fetchall()
            if foreign:
                raise BuildIntegrityError(f"SQLite foreign_key_check failed: {foreign[:3]}")
            self._verify_counts(connection, rows)
        except sqlite3.Error as exc:
            raise BuildIntegrityError(f"SQLite build failed: {exc}") from exc
        finally:
            if connection is not None:
                connection.close()

    @staticmethod
    def _insert_rows(connection: sqlite3.Connection, rows: dict[str, list[tuple[Any, ...]]]) -> None:
        statements = {
            "sources": "INSERT INTO sources VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            "entities": "INSERT INTO entities VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            "aliases": "INSERT INTO aliases VALUES (?, ?, ?, ?, ?, ?)",
            "facts": "INSERT INTO facts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            "stats": "INSERT INTO stats VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            "acquisitions": "INSERT INTO acquisitions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            "relations": "INSERT INTO relations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            "chunks": "INSERT INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            "chunk_entities": "INSERT INTO chunk_entities VALUES (?, ?, ?, ?, ?, ?)",
            "weapon_skill_relations": "INSERT INTO weapon_skill_relations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            "skill_reference_values": "INSERT INTO skill_reference_values VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            "creature_drop_relations": "INSERT INTO creature_drop_relations VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        }
        # Foreign keys require the parent order below; rows themselves were
        # sorted before insertion to keep rebuilds byte-stable.
        for table in (
            "sources", "entities", "aliases", "facts", "stats", "acquisitions", "relations",
            "chunks", "chunk_entities", "weapon_skill_relations", "skill_reference_values",
            "creature_drop_relations",
        ):
            if rows[table]:
                connection.executemany(statements[table], rows[table])

    @staticmethod
    def _verify_counts(connection: sqlite3.Connection, rows: dict[str, list[tuple[Any, ...]]]) -> None:
        for table, expected_rows in rows.items():
            actual = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            if actual != len(expected_rows):
                raise BuildIntegrityError(f"row count mismatch for {table}: {actual} != {len(expected_rows)}")


def build_sqlite(
    p0_root: Path | str = _ROOT / "data" / "p0",
    documents_path: Path | str = _ROOT / "data" / "normalized" / "documents.jsonl",
    schema_path: Path | str = _ROOT / "schemas" / "p0.schema.json",
    rag_build_dir: Path | str = _ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b",
    output_root: Path | str | None = None,
    *,
    include_pvp: bool = False,
    schema_sql_path: Path | str | None = None,
    lexical_config_path: Path | str | None = None,
    inputs: ProjectionInputs | None = None,
) -> SQLiteBuildResult:
    """Convenience wrapper for a complete offline build and atomic publish."""

    return SQLiteBuilder(
        p0_root,
        documents_path,
        schema_path,
        rag_build_dir,
        output_root,
        include_pvp=include_pvp,
        schema_sql_path=schema_sql_path,
        lexical_config_path=lexical_config_path,
        inputs=inputs,
    ).build()

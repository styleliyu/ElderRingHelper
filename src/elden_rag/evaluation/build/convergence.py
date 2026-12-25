"""Bind normalized Convergence records to a separately verified search build."""
from __future__ import annotations

from dataclasses import replace
import json
import math
from pathlib import Path
from typing import Any

from elden_rag.domain.p0 import SourceRef
from elden_rag.ingest.convergence import (
    ConvergenceParamImporter,
    ConvergenceStructuredImporter,
    sha256,
    validate_manifest,
)
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.detail_builder import DetailDataQualityReport, DetailSQLiteBuilder
from elden_rag.storage.sqlite_builder import BuildIntegrityError


class ConvergenceDetailBuilder(DetailSQLiteBuilder):
    def __init__(self, *, rag_manifest_path: Path, **kwargs: Any) -> None:
        self.rag_manifest_path = rag_manifest_path.resolve()
        super().__init__(**kwargs)
        self.detail_importer = ConvergenceParamImporter(Path(kwargs["param_root"]), Path(kwargs["source_manifest_path"]))
        self.structured_importer = ConvergenceStructuredImporter(Path(kwargs["param_root"]), Path(kwargs["source_manifest_path"]))

    def _load_assets(self):
        assets = super()._load_assets()
        with ReadOnlyRepository.open_manifest(self.rag_manifest_path) as repository:
            return replace(assets, build_id=repository.build_id)

    def _rag_baseline(self, assets):
        manifest = json.loads(self.rag_manifest_path.read_text(encoding="utf-8"))
        documents_hash, chunks_hash = sha256(self.documents_path), sha256(self.rag_build_dir / "chunks.jsonl")
        expected_documents = next(row["sha256"] for row in manifest["input_manifest"]["files"] if row["role"] == "documents")
        expected_chunks = next(row["sha256"] for row in manifest["source_artifacts"] if row["path"].endswith("/chunks.jsonl"))
        if (manifest["build_id"] != assets.build_id or expected_documents != documents_hash or expected_chunks != chunks_hash
                or manifest["counts"]["chunks"] != len(assets.chunks)
                or manifest["counts"]["p0_documents"] != len(assets.snapshot.documents)):
            raise BuildIntegrityError("Convergence detail inputs differ from their RAG baseline")
        return {"build_id": assets.build_id, "build_manifest_sha256": sha256(self.rag_manifest_path),
                "manifest_sha256": manifest["manifest_sha256"], "database_sha256": manifest["database_sha256"],
                "documents_sha256": documents_hash, "chunks_sha256": chunks_hash,
                "document_count": len(assets.snapshot.documents), "chunk_count": len(assets.chunks)}

    def _quality_report(self, **values: Any) -> DetailDataQualityReport:
        imported, assets = values["detail_import"], values["assets"]
        entity_map = {row.entity_id: row for row in assets.snapshot.entities}
        owners = set(entity_map)
        if not owners or not imported.records or imported.rejected:
            raise BuildIntegrityError("Convergence canonical/mechanical input is incomplete")
        checked = 0
        for row in imported.records:
            if row.entity_id not in owners or row.game_version != self.detail_importer.game_version:
                raise BuildIntegrityError("foreign Convergence mechanical record")
            for source in row.source_refs:
                if source.revision != "sha256:" + imported.manifest.table_hashes[source.table]:
                    raise BuildIntegrityError("mechanical provenance differs from selected parameters")
            # Locate the actual source by entity game_id: source_refs are sorted.
            entity = entity_map[row.entity_id]
            prefix, record_id = entity.game_id.split(":", 1)
            table = {"Weapon": "EquipParamWeapon", "Protector": "EquipParamProtector", "Accessory": "EquipParamAccessory", "Goods": "Magic"}[prefix]
            expected = self.detail_importer._tables[table].rows[record_id].values.get("weight")
            actual = row.base.get("weight")
            if expected is not None and actual is not None and not math.isclose(float(expected), float(actual), abs_tol=1e-6):
                raise BuildIntegrityError("Convergence weight projection differs from source")
            checked += 1
        return DetailDataQualityReport(build_id=values["build_id"], game_version=imported.manifest.game_version,
            counts=values["counts"], table_hashes=values["table_hashes"],
            checks=("convergence_source_binding_verified", "canonical_ownership_verified", "numeric_source_values_verified", "raw_sources_retained"),
            mechanics_goldens={"source_records_checked": checked, "unresolved_dependencies": len(self.detail_importer.gaps)},
            crafting={"enabled": False}, relations={"total": len(assets.snapshot.relationships)},
            structured_data=values["structured_import"].counts, quest={"enabled": False},
            rag_baseline=values["rag_baseline"], public_boundary={"local_only_detail_records": len(imported.records)})

    def _local_source_ref(self) -> SourceRef:
        raw = validate_manifest(self.detail_importer.source_manifest_path)
        return SourceRef(source_id="convergence_regulation", kind="fact", path="local://convergence/regulation.bin",
            revision="sha256:" + raw["canonical_source"]["sha256"], captured_at="2026-10-25",
            game_version=self.detail_importer.game_version, license="专有游戏与 Mod 资料", usage_restrictions="local-full")

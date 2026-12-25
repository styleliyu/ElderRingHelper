"""Project isolated Vanilla (eldenring) and Convergence candidates for Player Repair v2.

Never mutates or overwrites existing v029/pair or review-ov2e builds.
Performs:
  1. Upgrades detail entry_enrichments CHECK constraint to include 'mechanic'.
  2. Sanitizes upstream audit boilerplate out of acquisitions.prerequisites_json and
     location tails, moving audit notes into internal source_tags_json.
  3. Injects dataset-scoped, evidence-verified mechanic declarations (entities, aliases,
     searchable chunks, mechanic enrichments, and verified Mod dataset_diff enrichments).
  4. Optionally replaces verified original-game title placeholders using the paired local messages.
  5. Rebuilds FTS5, serving reads, fuzzy and catalog projections, reusing vectors for unchanged text.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import build_content_candidate as content_builder
import player_repair_hashes
from elden_rag.application.acquisition_presentation import (
    is_technical_placeholder,
    sanitize_public_location,
    sanitize_public_text,
)
from elden_rag.application.serving_projection import prepare_catalog, prepare_search
from elden_rag.ingest import original_skill_names, original_title_repair
from elden_rag.ingest.content_projection import digest
from elden_rag.ingest.mechanics import (
    MechanicDeclaration,
    build_mechanic_search_text,
    declaration_to_dataset_diff_section,
    declaration_to_entity_and_enrichment,
    load_published_mechanics_for_dataset,
)
from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol, OnnxEmbeddingAdapter
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.detail_builder import DetailSQLiteBuildManifest, activate_detail_build
from elden_rag.storage.fts_builder import aliases_lexicon, build_fts_index, load_lexical_config
from elden_rag.storage.sqlite_builder import SQLiteBuildManifest
from elden_rag.storage.vector_store import NumpyVectorStore, P22NumpyVectorIndexBuilder

ENRICHMENT_DDL = """
CREATE TABLE entry_enrichments (
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    build_id TEXT NOT NULL REFERENCES build_manifest(build_id),
    kind TEXT NOT NULL CHECK (kind IN ('geography', 'biography', 'reviewed_dialogue', 'dialogue_archive', 'dataset_diff', 'starting_class', 'mechanic')),
    section_json TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility = 'local_only'),
    PRIMARY KEY (build_id, entity_id, kind)
);
"""


def _normalize_text(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = " ".join(value.split()).casefold()
    return cleaned or None


def _title_seed(repairs: list[original_title_repair.TitleRepair]) -> dict[str, Any]:
    return {
        "rule": original_title_repair.RULE,
        "rules_sha256": digest([content_builder.file_hash(Path(path)) for path in (
            __file__, content_builder.__file__, original_skill_names.__file__, original_title_repair.__file__,
            player_repair_hashes.__file__,
        )]),
        "inputs_sha256": digest([r.source_digest for r in repairs]),
        "count": len(repairs),
    }


def _apply_title_repair(db: sqlite3.Connection, build_id: str, repair: original_title_repair.TitleRepair) -> None:
    """Only called on an unpublished copy. Match the complete legacy evidence before replacing it."""
    eid, prior, title = repair.entity_id, repair.previous, repair.title
    old_name = _normalize_text(prior.title)
    new_name = _normalize_text(title.title)
    owner = db.execute(
        "SELECT game_id,entity_type,verification_status,name_zh,name_en,name_en_normalized,source_refs_json "
        "FROM entities WHERE build_id=? AND entity_id=?", (build_id, eid),
    ).fetchone()
    expected = (f"SwordArts:{eid.removeprefix('er:skill:')}", "skill", "verified_by_game_id",
                repair.name_zh, prior.title, old_name)
    if not owner or tuple(owner[:-1]) != expected or json.loads(owner[-1]) != repair.original_refs:
        raise ValueError("skill title source or identity mismatch")
    aliases = db.execute(
        "SELECT alias,normalized_alias FROM aliases WHERE build_id=? AND entity_id=? AND alias_type='name_en'",
        (build_id, eid),
    ).fetchall()
    if len(aliases) != 2 or set(map(tuple, aliases)) != {(prior.title, old_name), (title.title, new_name)}:
        raise ValueError("missing or conflicting approved English skill alias")
    old = db.execute("SELECT * FROM chunks WHERE chunk_id=?", (prior.chunk_id,)).fetchone()
    links = db.execute("SELECT * FROM chunk_entities WHERE chunk_id=?", (prior.chunk_id,)).fetchall()
    if (not old or list(old) != content_builder.chunk_row(prior, build_id)
            or list(map(tuple, links)) != [(build_id, prior.chunk_id, eid, "explicit_entry_owner", eid, 1.0)]):
        raise ValueError("skill title evidence has changed or is shared")
    values = content_builder.chunk_row(title, build_id)
    db.execute("INSERT INTO chunks VALUES(" + ",".join("?" for _ in values) + ")", values)
    db.execute("UPDATE chunk_entities SET chunk_id=? WHERE chunk_id=?", (title.chunk_id, prior.chunk_id))
    db.execute("DELETE FROM chunks WHERE chunk_id=?", (prior.chunk_id,))
    db.execute("DELETE FROM aliases WHERE build_id=? AND entity_id=? AND alias_type='name_en' AND alias=?",
               (build_id, eid, prior.title))
    db.execute("UPDATE entities SET name_en=?,name_en_normalized=?,source_refs_json=? WHERE build_id=? AND entity_id=?",
               (title.title, new_name, json.dumps(repair.revised_refs, ensure_ascii=False), build_id, eid))


def _upgrade_enrichments_table(db: sqlite3.Connection) -> None:
    existing = db.execute(
        "SELECT entity_id, build_id, kind, section_json, visibility FROM entry_enrichments"
    ).fetchall()
    db.execute("DROP TABLE entry_enrichments")
    db.executescript(ENRICHMENT_DDL)
    if existing:
        db.executemany("INSERT INTO entry_enrichments VALUES (?, ?, ?, ?, ?)", existing)


def _sanitize_acquisitions_table(db: sqlite3.Connection) -> dict[str, int]:
    """Strip internal audit boilerplate from acquisitions.prerequisites_json and location."""
    rows = db.execute(
        "SELECT acquisition_id, location, prerequisites_json, source_tags_json FROM acquisitions"
    ).fetchall()
    cleaned_prereqs = 0
    cleaned_locations = 0
    for acq_id, location, prereqs_json, tags_json in rows:
        changed = False
        new_loc = location
        if isinstance(location, str) and location:
            sanitized_loc = sanitize_public_location(location)
            if sanitized_loc != location:
                new_loc = sanitized_loc
                cleaned_locations += 1
                changed = True

        new_prereqs_json = prereqs_json
        new_tags_json = tags_json
        if prereqs_json:
            try:
                prereqs = json.loads(prereqs_json)
            except ValueError:
                prereqs = None
            if isinstance(prereqs, list) and prereqs:
                kept = []
                audit_removed = False
                for item in prereqs:
                    if isinstance(item, dict):
                        summary = item.get("summary_zh") or item.get("summary")
                        if item.get("mapping_status") == "unmapped" and not item.get("entity_id"):
                            if isinstance(summary, str) and is_technical_placeholder(summary):
                                audit_removed = True
                                continue
                        if isinstance(summary, str):
                            cleaned = sanitize_public_text(summary)
                            if cleaned is None:
                                audit_removed = True
                                continue
                            if cleaned != summary:
                                item = dict(item, summary_zh=cleaned)
                                audit_removed = True
                        kept.append(item)
                    elif isinstance(item, str):
                        cleaned = sanitize_public_text(item)
                        if cleaned is None:
                            audit_removed = True
                            continue
                        if cleaned != item:
                            audit_removed = True
                        kept.append(cleaned)
                if audit_removed:
                    cleaned_prereqs += 1
                    changed = True
                    new_prereqs_json = json.dumps(kept, ensure_ascii=False) if kept else None
                    try:
                        tags = json.loads(tags_json) if tags_json else []
                    except ValueError:
                        tags = []
                    if not isinstance(tags, list):
                        tags = []
                    if "audit:prerequisites_sanitized" not in tags:
                        tags.append("audit:prerequisites_sanitized")
                    new_tags_json = json.dumps(tags, ensure_ascii=False)
        if changed:
            db.execute(
                "UPDATE acquisitions SET location=?, prerequisites_json=?, source_tags_json=? WHERE acquisition_id=?",
                (new_loc, new_prereqs_json, new_tags_json, acq_id),
            )
    return {"cleaned_prerequisites_rows": cleaned_prereqs, "cleaned_location_rows": cleaned_locations}


def _insert_mechanics(
    db: sqlite3.Connection,
    *,
    build_id: str,
    dataset_id: str,
    release_version: str,
    data_version: str,
    declarations: list[MechanicDeclaration],
    is_detail: bool,
) -> int:
    inserted = 0
    for decl in declarations:
        eid = decl.mechanic_id
        ent_row, mech_section = declaration_to_entity_and_enrichment(decl)
        sources_payload = [
            {
                "dataset": dataset_id,
                "source_id": ref.source_id,
                "kind": ref.kind,
                "path": ref.locator,
                "file": ref.locator,
                "table": decl.evidence_level,
                "record_ids": [ref.page_or_table] if ref.page_or_table else [],
                "revision": ref.revision,
                "captured_at": str(ref.captured_at or "2026-12-23"),
                "game_version": ref.game_version or release_version,
                "license": ref.license,
                "usage_restrictions": ref.usage_restrictions,
                "repository_url": None,
                "url": ref.url or ref.locator,
            }
            for ref in decl.source_refs
        ]
        sources_json = json.dumps(sources_payload, ensure_ascii=False)
        is_dlc_int = (1 if decl.is_dlc else 0) if decl.is_dlc is not None else None

        db.execute(
            "INSERT OR REPLACE INTO entities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                eid,
                build_id,
                None,
                "mechanic",
                decl.subcategory,
                decl.name_zh,
                decl.name_en,
                _normalize_text(decl.name_zh),
                _normalize_text(decl.name_en),
                None,
                None,
                1,
                is_dlc_int,
                decl.summary_zh,
                ent_row["verification_status"],
                sources_json,
            ),
        )

        # Insert display name & aliases
        seen_alias: set[tuple[str, str]] = set()
        alias_entries: list[tuple[str, str]] = [("name_zh", decl.name_zh)]
        if decl.name_en:
            alias_entries.append(("name_en", decl.name_en))
        for a in decl.aliases:
            alias_entries.append(("alias", a))
        for atype, aval in alias_entries:
            norm = _normalize_text(aval)
            if not norm or (atype, norm) in seen_alias:
                continue
            seen_alias.add((atype, norm))
            aid = f"alias:{hashlib.sha256(f'{eid}|{atype}|{norm}'.encode()).hexdigest()[:16]}"
            db.execute(
                "INSERT OR IGNORE INTO aliases VALUES (?,?,?,?,?,?)",
                (aid, build_id, eid, aval, norm, atype),
            )

        # Insert searchable mechanic chunk
        search_text = build_mechanic_search_text(decl)
        chunk_hash = hashlib.sha256(f"{eid}|{search_text}".encode("utf-8")).hexdigest()
        chunk_id = f"chk:{dataset_id}:mech:{chunk_hash[:16]}"
        ev_id = f"ev:{dataset_id}:mech:{chunk_hash[:16]}"
        doc_id = f"doc:{dataset_id}:mech:{eid}"
        db.execute(
            "INSERT OR REPLACE INTO chunks VALUES(" + ",".join("?" for _ in range(26)) + ")",
            (
                chunk_id,
                build_id,
                ev_id,
                "mechanic",
                "mechanic",
                decl.subcategory,
                decl.name_zh,
                search_text,
                "zh-CN",
                json.dumps([doc_id]),
                json.dumps([{"document_id": doc_id, "document_sequence": 0, "start": 0, "end": len(search_text)}]),
                "[]",
                0,
                1,
                None,
                None,
                json.dumps([eid]),
                "original_text",
                "direct",
                sources_json,
                release_version,
                data_version,
                "mechanic-chunk-v1",
                f"sha256:{chunk_hash}",
                is_dlc_int,
                0,
            ),
        )
        db.execute(
            "INSERT OR IGNORE INTO chunk_entities VALUES (?,?,?,?,?,?)",
            (build_id, chunk_id, eid, "explicit_entry_owner", decl.name_zh, 1.0),
        )

        if is_detail:
            db.execute(
                "INSERT OR REPLACE INTO entry_enrichments VALUES (?,?,?,?,?)",
                (eid, build_id, "mechanic", mech_section.model_dump_json(), "local_only"),
            )
            diff_sec = declaration_to_dataset_diff_section(decl)
            if diff_sec is not None:
                db.execute(
                    "INSERT OR REPLACE INTO entry_enrichments VALUES (?,?,?,?,?)",
                    (eid, build_id, "dataset_diff", json.dumps(diff_sec, ensure_ascii=False), "local_only"),
                )
        inserted += 1
    return inserted


def _reuse_vectors(
    old_repo: ReadOnlyRepository,
    repo: ReadOnlyRepository,
    source: NumpyVectorStore,
    protocol: EmbeddingProtocol,
) -> tuple[list[dict[str, Any]], Any, list[tuple[int, str]]]:
    import numpy as np

    positions = {cid: index for index, cid in enumerate(source.chunk_ids)}
    reusable: dict[str, int] = {}
    for chunk in old_repo.iter_chunks():
        position = positions.get(chunk["chunk_id"])
        if position is not None:
            text = protocol.document_text(chunk)
            # Duplicate projections historically use the last vector in sidecar order.
            reusable[text] = max(position, reusable.get(text, -1))
    del positions

    records: list[tuple[dict[str, Any], int | str]] = []
    for chunk in repo.iter_chunks():
        text = protocol.document_text(chunk)
        payload = {key: chunk.get(key) for key in (
            "chunk_id", "evidence_id", "entity_ids", "publicly_releasable",
        )}
        records.append((payload, reusable.get(text, text)))
    del reusable
    records.sort(key=lambda record: record[0]["chunk_id"])
    matrix = np.empty((len(records), source.vectors.shape[1]), dtype=source.vectors.dtype)
    missing = []
    for index, (_, value) in enumerate(records):
        if isinstance(value, str):
            missing.append((index, value))
        else:
            matrix[index] = source.vectors[value]
    return [payload for payload, _ in records], matrix, missing


def _encode_missing(
    matrix: Any,
    missing: list[tuple[int, str]],
    candidate: EmbeddingCandidate,
    protocol: EmbeddingProtocol,
    runtime_manifest: Path,
) -> None:
    if not missing:
        return
    adapter = OnnxEmbeddingAdapter(candidate, protocol, runtime_manifest_path=runtime_manifest)
    texts = [text for _, text in missing]
    encoded = adapter.encode(texts, batch_size=16)
    if encoded.shape != (len(texts), matrix.shape[1]):
        raise ValueError("encoded vectors do not match the selected projection")
    by_text = {text: index for index, text in enumerate(texts)}
    for index, text in missing:
        matrix[index] = encoded[by_text[text]]


def _build_incremental_vectors(
    rag_root: Path,
    *,
    source_rag_root: Path,
    runtime_manifest: Path,
    plan_id: str,
) -> dict[str, Any]:
    with ReadOnlyRepository.open_current(rag_root) as repo:
        target = repo.database_path.parent / "hybrid/vector-manifest.json"
        database_sha256 = content_builder.file_hash(repo.database_path)
        with ReadOnlyRepository.open_current(source_rag_root) as old_repo:
            old_vec_manifest = old_repo.database_path.parent / "hybrid/vector-manifest.json"
            with NumpyVectorStore.open(old_vec_manifest) as source:
                manifest = source.manifest
                candidate = EmbeddingCandidate.from_mapping(manifest["candidate"])
                protocol = EmbeddingProtocol.from_mapping(manifest["protocol"])
                chunks, matrix, missing = _reuse_vectors(old_repo, repo, source, protocol)
        del source, old_repo
        _encode_missing(matrix, missing, candidate, protocol, runtime_manifest)
        encoded = len(missing)
        del missing
        result = P22NumpyVectorIndexBuilder(
            vectors_path=target.parent / "vectors.npy",
            sidecar_path=target.parent / "sidecar.json",
            manifest_path=target,
            plan_id=plan_id,
            build_id=repo.build_id,
            chunk_schema_sha256=manifest["chunk_schema_sha256"],
            candidate=candidate,
            protocol=protocol,
            query_instruction_mode=manifest["query_instruction_mode"],
            vector_top_k=200,
            database_sha256=database_sha256,
            selection={
                "source": "identical_document_text_reuse",
                "reused": len(chunks) - encoded,
                "encoded": encoded,
                "runtime_manifest_path": str(runtime_manifest.resolve()),
            },
        ).build(chunks, matrix, entities={
            entity["entity_id"]: {"entity_type": entity["entity_type"], "is_dlc": entity.get("is_dlc")}
            for entity in repo.iter_entities()
        })
        return {
            "build_id": repo.build_id,
            "chunks": len(chunks),
            "reused": len(chunks) - encoded,
            "encoded": encoded,
            "manifest": str(result.manifest_path),
        }


def _prepare_fuzzy(rag_root: Path) -> None:
    from prepare_fuzzy_index import prepare as prepare_fuzzy  # type: ignore[import-not-found]

    cfg = ROOT / "config/rag/fuzzy.toml"
    if cfg.is_file():
        prepare_fuzzy(rag_root, cfg)


def project_dataset(
    *,
    dataset_id: str,
    baseline_dir: Path,
    mechanics_path: Path,
    output_dir: Path,
    runtime_manifest: Path,
    tag: str,
    reviewed_skill_sources: Path | None = None,
) -> dict[str, Any]:
    if reviewed_skill_sources is not None and output_dir.exists():
        raise FileExistsError("choose a new candidate directory for reviewed skill titles")
    mech_digest = content_builder.file_hash(mechanics_path)

    with (
        ReadOnlyRepository.open_current(baseline_dir / "rag") as rag,
        DetailReadOnlyRepository.open_current(baseline_dir / "detail") as detail,
    ):
        release_version = detail.manifest.get("options", {}).get("detail_game_version")
        if not isinstance(release_version, str) or not release_version.strip():
            raise ValueError(f"missing detail version for {dataset_id}")
        release = release_version.split("/", 1)[0]
        declarations = load_published_mechanics_for_dataset(
            mechanics_path, dataset_id=dataset_id, release=release, mode="standard",
        )
        if not declarations:
            raise ValueError(f"no published standard mechanics for {dataset_id} {release}")
        seed = {
            "tag": tag,
            "dataset_id": dataset_id,
            "rag": rag.manifest["database_sha256"],
            "detail": detail.manifest["database_sha256"],
            "mechanics_sha256": mech_digest,
            "sanitize_acquisitions": True,
        }
        repairs = []
        if reviewed_skill_sources is not None:
            paired = detail.manifest["rag_baseline"]
            if (paired["database_sha256"] != rag.manifest["database_sha256"] or paired["build_id"] != rag.build_id
                    or paired["manifest_sha256"] != rag.manifest["manifest_sha256"]
                    or paired["build_manifest_sha256"] != content_builder.file_hash(
                        rag.database_path.parent / "build-manifest.json")):
                raise ValueError("reviewed titles require the same retrieval and detail pair")
            repairs = original_title_repair.review_original_titles(
                reviewed_skill_sources, dataset=dataset_id, release=release_version, lookup=detail.get_entity,
            )
            seed["reviewed_skill_titles"] = _title_seed(repairs)
        rag_id = "p1-" + digest(seed)[:16]
        detail_id = "p5-" + digest({**seed, "kind": "detail"})[:16]
        manifests: list[dict[str, Any]] = []
        sanitize_stats: dict[str, Any] = {}
        mech_count = 0

        for kind, repo, build_id, manifest_type in (
            ("rag", rag, rag_id, SQLiteBuildManifest),
            ("detail", detail, detail_id, DetailSQLiteBuildManifest),
        ):
            directory = output_dir / kind / build_id
            directory.mkdir(parents=True, exist_ok=reviewed_skill_sources is None)
            database = directory / "knowledge.sqlite3"
            if database.exists():
                database.unlink()

            with (
                closing(sqlite3.connect(repo.database_path.resolve().as_uri() + "?mode=ro", uri=True)) as orig,
                closing(sqlite3.connect(database)) as db,
            ):
                orig.backup(db)
                db.execute("PRAGMA foreign_keys=OFF")
                if kind == "detail":
                    _upgrade_enrichments_table(db)
                for table in content_builder.tables(db):
                    if "build_id" in content_builder.columns(db, table):
                        db.execute(f'UPDATE "{table}" SET build_id=?', (build_id,))
                for repair in repairs:
                    _apply_title_repair(db, build_id, repair)
                sanitize_stats[kind] = _sanitize_acquisitions_table(db)
                mech_count = _insert_mechanics(
                    db,
                    build_id=build_id,
                    dataset_id=dataset_id,
                    release_version=release_version,
                    data_version=f"sha256:{mech_digest}",
                    declarations=declarations,
                    is_detail=(kind == "detail"),
                )
                lexical = load_lexical_config(ROOT / "config/rag/lexical.toml")
                build_fts_index(
                    db,
                    lexical.selected_candidate,
                    lexicon=aliases_lexicon(db, build_id=build_id),
                    index_title=lexical.index_title,
                )
                db.commit()
                counts = {
                    table: db.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
                    for table in content_builder.tables(db)
                }

            previous = content_builder.load(repo.database_path.parent / "build-manifest.json")
            manifest = {k: v for k, v in previous.items() if k not in ("manifest_sha256", "database_sha256")}
            manifest.update(
                build_id=build_id,
                database_path=f"{build_id}/knowledge.sqlite3",
                counts={**manifest["counts"], **counts},
                options={**manifest["options"], "player_repair_v2": seed},
            )
            if kind == "detail":
                retrieval = manifests[0]
                manifest["rag_baseline"] = {
                    **manifest["rag_baseline"],
                    "build_id": rag_id,
                    "database_sha256": retrieval["database_sha256"],
                    "manifest_sha256": retrieval["manifest_sha256"],
                    "build_manifest_sha256": content_builder.file_hash(
                        output_dir / "rag" / rag_id / "build-manifest.json"
                    ),
                }
                with closing(sqlite3.connect(database)) as db:
                    hashes = {
                        table: player_repair_hashes.table_digest(db, table, scratch=directory)
                        for table in content_builder.tables(db)
                    }
                quality = content_builder.load(repo.database_path.parent / "reports/data-quality.json")
                quality.update(
                    build_id=build_id,
                    counts=manifest["counts"],
                    table_hashes=hashes,
                    rag_baseline=manifest["rag_baseline"],
                )
                qpath = directory / "reports/data-quality.json"
                content_builder.dump(qpath, quality)
                manifest.update(
                    table_hashes=hashes,
                    quality_report_path=f"{build_id}/reports/data-quality.json",
                    quality_report_sha256=content_builder.file_hash(qpath),
                )
            manifest = content_builder.finalize(database, manifest, 1 if kind == "rag" else 2)
            with closing(sqlite3.connect(database)) as db:
                fk_err = db.execute("PRAGMA foreign_key_check").fetchall()
                if fk_err:
                    raise ValueError(f"{dataset_id} {kind} foreign key check failed: {fk_err[:5]}")
            content_builder.dump(
                directory / "build-manifest.json",
                manifest_type.model_validate(manifest).model_dump(mode="json", exclude_none=(kind == "detail")),
            )
            manifests.append(manifest)

    content_builder.dump(
        output_dir / "rag/current-manifest.json",
        {
            "schema_version": 1,
            "active_build_id": rag_id,
            "build_manifest_path": f"{rag_id}/build-manifest.json",
            **{k: manifests[0][k] for k in ("database_path", "database_sha256", "manifest_sha256")},
        },
    )
    activate_detail_build(output_dir / "detail", detail_id)
    prepare_catalog(output_dir / "detail", detail=True)
    prepare_search(output_dir / "rag")
    _prepare_fuzzy(output_dir / "rag")
    vec_info = _build_incremental_vectors(
        output_dir / "rag",
        source_rag_root=baseline_dir / "rag",
        runtime_manifest=runtime_manifest,
        plan_id=f"{dataset_id}-{tag}",
    )
    return {
        "dataset_id": dataset_id,
        "rag_build_id": rag_id,
        "detail_build_id": detail_id,
        "mechanics_inserted": mech_count,
        "sanitize_stats": sanitize_stats,
        "vectors": vec_info,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-pair", type=Path, default=ROOT / "artifacts/rag/v029/pair")
    parser.add_argument("--output-pair", type=Path, required=True)
    parser.add_argument("--vanilla-mechanics", type=Path, default=ROOT / "data/sources/mechanics/eldenring-1.17.1.jsonl")
    parser.add_argument("--convergence-mechanics", type=Path, default=ROOT / "data/sources/mechanics/convergence-3.0.2.0.jsonl")
    parser.add_argument("--runtime-manifest", type=Path, required=True)
    parser.add_argument("--reviewed-skill-sources", type=Path,
                        help="Opt into verified original skill title corrections using a local data/sources directory")
    parser.add_argument("--tag", type=str, default="player-repair-v2")
    args = parser.parse_args()

    out = args.output_pair.resolve()
    out.mkdir(parents=True, exist_ok=args.reviewed_skill_sources is None)
    results = {}
    for ds, mech_path in (
        ("eldenring", args.vanilla_mechanics),
        ("convergence", args.convergence_mechanics),
    ):
        print(f"[project] building {ds} -> {out / ds} ...", flush=True)
        results[ds] = project_dataset(
            dataset_id=ds,
            baseline_dir=(args.baseline_pair / ds).resolve(),
            mechanics_path=mech_path.resolve(),
            output_dir=out / ds,
            runtime_manifest=args.runtime_manifest.resolve(),
            tag=args.tag,
            reviewed_skill_sources=args.reviewed_skill_sources if ds == "eldenring" else None,
        )
        print(json.dumps(results[ds], ensure_ascii=False), flush=True)
    (out / "projection-summary.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

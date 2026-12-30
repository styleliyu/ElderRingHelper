"""Materialize a fully normalized dataset into independent, content-bound RAG and detail stores."""
from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from typing import Any

from elden_rag.config.lexical import LexicalConfig, load_lexical_config
from elden_rag.storage.fts_builder import aliases_lexicon, build_fts_index
from elden_rag.storage.overlay import canonical_json as _canonical_json, sha256_file, sha256_text as _sha256_text


def _normalize_text(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = " ".join(value.split()).casefold()
    return cleaned or None


def _optional_json(value: Any) -> str | None:
    return None if value is None else _canonical_json(value)


def _populate_database(
    db: sqlite3.Connection,
    *,
    build_id: str,
    schema_version: int,
    release_version: str,
    data_version: str,
    snapshot: dict[str, Any],
    dataset_id: str,
    chunk_version: str,
    category_label: str,
    lexical: LexicalConfig,
) -> None:
    db.execute("PRAGMA cache_size=-65536")
    db.execute("PRAGMA temp_store=MEMORY")

    entities = snapshot["entities"]
    aliases_by_entity = snapshot["aliases_by_entity"]
    default_skill_name_by_weapon = snapshot["default_skill_name_by_weapon"]

    # 1. Sources (deduplicated across entities, strict dataset ownership)
    inserted_source_keys: set[tuple[str, str, str, str | None, str, str]] = set()

    def _register_source(ref: dict[str, Any]) -> None:
        rec_json = _canonical_json(ref["record_ids"])
        ukey = (ref["source_id"], ref["path"], ref["revision"], ref["table"], ref["url"], rec_json)
        if ukey in inserted_source_keys:
            return
        inserted_source_keys.add(ukey)
        skey = _sha256_text(f"{build_id}|{_canonical_json(ukey)}")
        db.execute(
            "INSERT INTO sources VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                skey, build_id, ref["source_id"], "fact", ref["path"], dataset_id, ref["file"],
                ref["license"], None, ref["revision"], ref["captured_at"], release_version,
                ref["usage_restrictions"], rec_json, ref["table"], ref["url"],
            ),
        )

    for group in ("entities", "stats_rows", "detail_records", "wsr_rows", "acquisitions",
                  "recipes", "recipe_ingredients", "drops"):
        for row in snapshot[group]:
            sources = row["source_refs"]
            if not sources or any(ref.get("dataset") != dataset_id for ref in sources):
                raise ValueError(f"invalid source ownership in {group}")
            for ref in sources:
                _register_source(ref)

    for ent in entities:
        db.execute(
            "INSERT INTO entities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                ent["entity_id"], build_id, ent["game_id"], ent["entity_type"], ent["subcategory"],
                ent["name_zh"], ent["name_en"], ent["name_zh_normalized"], ent["name_en_normalized"],
                ent["identity_id"], ent["form_id"], ent["identity_primary"], ent["is_dlc"],
                ent["description"], ent["verification_status"], _canonical_json(ent["source_refs"]),
            ),
        )
        seen_alias: set[tuple[str, str]] = set()

        def _add_alias(atype: str, text_val: str | None) -> None:
            norm = _normalize_text(text_val)
            if not text_val or not norm:
                return
            ak = (atype, norm)
            if ak in seen_alias:
                return
            seen_alias.add(ak)
            aid = "alias:" + _sha256_text(f"{ent['entity_id']}|{atype}|{norm}")[:24]
            db.execute(
                "INSERT INTO aliases VALUES (?,?,?,?,?,?)",
                (aid, build_id, ent["entity_id"], text_val, norm, atype),
            )

        _add_alias("name_zh", ent["name_zh"])
        _add_alias("name_en", ent["name_en"])
        for _role, alias_val in aliases_by_entity.get(ent["entity_id"], ()):
            _add_alias("alias", alias_val)

    # 3. Stats
    for st in snapshot["stats_rows"]:
        db.execute(
            "INSERT INTO stats VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                st["stat_id"], build_id, st["entity_id"], st["game_version"], st["context"],
                _optional_json(st["damage_types"]),
                _optional_json(st["requirements"]),
                _optional_json(st["scaling"]),
                st["weight"], st["fp_cost"], st["stamina_cost"],
                _optional_json(st["status_buildup"]),
                st["upgrade_level"], st["affinity"], _canonical_json(st["source_refs"]),
            ),
        )

    for acq in snapshot["acquisitions"]:
        db.execute(
            "INSERT INTO acquisitions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                acq["acquisition_id"], build_id, acq["entity_id"], acq["region"], acq["location"],
                acq["acquisition_type"], acq["source_entity_id"],
                _optional_json(acq["requirements"]),
                _optional_json(acq["prerequisites"]),
                acq["earliest_stage"], acq["is_repeatable"], acq["local_param_row_id"],
                acq["source_flag_id"], acq["source_record_id"],
                _canonical_json(acq["source_tags"]), acq["verification_status"],
                _canonical_json(acq["source_refs"]),
            ),
        )

    def _insert_chunk(eid: str, ent: dict[str, Any], sources: list[dict], title: str, text: str,
                      language: str, *, guide: bool = False) -> None:
        doc_id = f"{dataset_id}:entry:{eid}"
        if guide:
            doc_id += f":{language}"
        chunk_hash = _sha256_text(f"{doc_id if guide else eid}|{text}")
        chunk_id = f"chunk:{chunk_hash[:32]}"
        evidence_id = f"evidence:{chunk_hash[:32]}"
        if guide:
            fields = ("dataset", "file", "license", "record_ids", "repository_url", "revision", "table", "url")
            sources = [{field: ref[field] for field in fields} for ref in sources]
        sources_json = _canonical_json(sources)
        db.execute(
            "INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                chunk_id, build_id, evidence_id, "item_description", category_label, ent["entity_type"],
                title, text, language, _canonical_json([doc_id]),
                _canonical_json([{"document_id": doc_id, "document_sequence": 0, "start": 0, "end": len(text)}]),
                "[]", 0, 1, None, None, _canonical_json([eid]),
                "original_text", "direct", sources_json, None if guide else release_version,
                data_version, chunk_version, f"sha256:{chunk_hash}", ent["is_dlc"], 0,
            ),
        )
        db.execute(
            "INSERT INTO chunk_entities VALUES (?,?,?,?,?,?)",
            (build_id, chunk_id, eid, "direct", title, 1.0),
        )

    stats_by_ent = {st["entity_id"]: st for st in snapshot["stats_rows"] if st["context"] == "shared"}
    for ent in entities:
        if ent["identity_primary"] != 1:
            continue
        eid = ent["entity_id"]
        zh = ent["name_zh"] or ""
        en = ent["name_en"] or ""
        guide_texts = snapshot.get("guide_texts", {}).get(eid)
        if guide_texts:
            for language, heading in (("zh-CN", zh), ("en", en)):
                body = guide_texts[language]
                _insert_chunk(eid, ent, ent["source_refs"], heading, f"{heading}\n\n{body}", language, guide=True)
            continue
        title = zh or en or eid
        alias_vals = [val for _r, val in aliases_by_entity.get(eid, ()) if val and val != zh and val != en]
        lines: list[str] = [title]
        if en and en != title:
            lines.append(en)
        if alias_vals:
            lines.append("别名：" + "、".join(alias_vals[:6]))
        if ent["description"]:
            lines.append(str(ent["description"]))
        def_skill = default_skill_name_by_weapon.get(eid)
        if def_skill:
            lines.append(f"默认战技：{def_skill}")
        st = stats_by_ent.get(eid)
        sources = list(ent["source_refs"])
        if st:
            parts: list[str] = []
            if st["weight"] is not None:
                parts.append(f"重量 {st['weight']}")
            if st["fp_cost"] is not None:
                parts.append(f"专注值消耗 {int(st['fp_cost']) if float(st['fp_cost']).is_integer() else st['fp_cost']}")
            if parts:
                lines.append("；".join(parts))
                sources.extend(r for r in st["source_refs"] if r not in sources)

        text = (snapshot.get("mechanic_search_texts") or {}).get(eid) or "\n".join(line for line in lines if line.strip())
        _insert_chunk(eid, ent, sources, title, text, "zh-CN" if zh else "en")

    # 6. Schema v2 detail-only tables
    if schema_version == 2:
        for dr in snapshot["detail_records"]:
            base_j = _canonical_json(dr["base"])
            mult_j = _canonical_json(dr["multipliers"])
            scal_j = _canonical_json(dr["scaling"])
            comp_j = _optional_json(dr["computed"])
            eff_j = _canonical_json(dr["effects"])
            refs_j = _canonical_json(dr["source_refs"])
            r_hash = _sha256_text(f"{dr['entity_id']}|{dr['detail_kind']}|{base_j}|{comp_j or ''}")
            r_key = f"{dr['entity_id']}:{dr['detail_kind']}:{dr['context']}:{dr['affinity'] or ''}:{dr['upgrade_level'] if dr['upgrade_level'] is not None else -1}:{dr['detail_record_id']}"
            db.execute(
                "INSERT INTO detail_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    dr["detail_record_id"], build_id, dr["entity_id"], dr["detail_kind"], dr["game_version"],
                    dr["context"], dr["upgrade_level"], dr["affinity"], base_j, mult_j, scal_j, comp_j,
                    eff_j, refs_j, "local_only", r_hash, r_key,
                ),
            )

        for wsr in snapshot["wsr_rows"]:
            db.execute(
                "INSERT INTO weapon_skill_relations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    wsr["relation_id"], build_id, wsr["weapon_entity_id"], wsr["skill_entity_id"],
                    wsr["binding_kind"], wsr["is_primary"], wsr["slot_role"], wsr["is_default"],
                    wsr["is_replaceable"], wsr["compatibility_category"], wsr["resolution_status"],
                    _canonical_json(wsr["gem_entity_ids"]), _canonical_json(wsr["source_refs"]),
                ),
            )

        for rec in snapshot["recipes"]:
            refs_j = _canonical_json(rec["source_refs"])
            rec_hash = _sha256_text(f"{rec['recipe_id']}|{rec['output_entity_id']}|{rec['output_quantity']}|{rec['unlock_status']}")
            db.execute(
                "INSERT INTO recipes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    rec["recipe_id"], build_id, rec["output_entity_id"], rec["output_game_id"],
                    rec["output_name_zh"], rec["output_name_en"], rec["output_quantity"], rec["game_version"],
                    rec["unlock_event_flag"], rec["unlock_status"], rec["unlock_entity_id"],
                    refs_j, "local_only", rec_hash,
                ),
            )

        for ing in snapshot["recipe_ingredients"]:
            refs_j = _canonical_json(ing["source_refs"])
            edge_hash = _sha256_text(f"{ing['recipe_id']}|{ing['source_entity_id']}|{ing['quantity']}")
            db.execute(
                "INSERT INTO recipe_ingredients VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    ing["relation_id"], build_id, ing["recipe_id"], ing["source_entity_id"], ing["target_entity_id"],
                    "crafts_into", ing["quantity"], ing["output_quantity"], ing["game_version"],
                    ing["unlock_event_flag"], refs_j, "local_only", edge_hash,
                ),
            )

        for drop in snapshot["drops"]:
            db.execute(
                "INSERT INTO creature_drop_relations VALUES (?,?,?,?,?,?,?,?)",
                (
                    drop["relation_id"], build_id, drop["creature_entity_id"], drop["item_entity_id"],
                    "may_drop", _canonical_json(drop["npc_param_ids"]), _canonical_json(drop["item_lot_ids"]),
                    _canonical_json(drop["source_refs"]),
                ),
            )

        for enr in snapshot["enrichments"]:
            db.execute(
                "INSERT INTO entry_enrichments VALUES (?,?,?,?,?)",
                (enr["entity_id"], build_id, enr["kind"], enr["section_json"], "local_only"),
            )

    # SQLite's external-content rebuild bypasses the CJK tokens used at query time.
    candidate = lexical.selected_candidate
    lexicon = () if candidate.strategy == "bigram" else aliases_lexicon(db, build_id=build_id)
    build_fts_index(db, candidate, lexicon=lexicon, index_title=lexical.index_title)
    fk_errors = db.execute("PRAGMA foreign_key_check").fetchall()
    if fk_errors:
        raise ValueError(f"projected schema_v{schema_version} foreign key errors: {fk_errors[:5]}")
    integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        raise ValueError(f"projected schema_v{schema_version} integrity check failed: {integrity}")


def _content_hash(snapshot: dict[str, Any]) -> str:
    encoder = json.JSONEncoder(ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    content = sha256()
    for part in encoder.iterencode({key: value for key, value in snapshot.items() if key != "entity_map"}):
        content.update(part.encode("utf8"))
    return content.hexdigest()


def write_snapshot_pair(output: Path, *, snapshot: dict[str, Any], dataset_id: str,
                        release_version: str, data_version: str | None, category_label: str,
                        chunk_version: str, bindings: dict[str, Any],
                        prepare_staged: Callable[[Path], None] | None = None) -> tuple[dict, dict]:
    """Finish both stores and any requested derived files before exposing either pointer."""
    output.mkdir(parents=True, exist_ok=True)
    if any((output / name).exists() for name in ("rag", "detail")):
        raise FileExistsError("snapshot output must have fresh rag and detail roots")
    content = _content_hash(snapshot)
    data_version = data_version or f"sha256:{content}"
    common = dict(dataset_id=dataset_id, release_version=release_version, data_version=data_version,
                  chunk_version=chunk_version, category_label=category_label)
    lexical = load_lexical_config(Path(__file__).resolve().parents[3] / "config/rag/lexical.toml")
    payload = dict(
        **common, bindings=bindings, snapshot_sha256=content, projector_sha256=sha256_file(Path(__file__)),
        fts_candidate=lexical.selected_candidate.candidate_id, lexical_sha256=lexical.sha256,
    )
    pointers = []
    with TemporaryDirectory(dir=output) as staging:
        for name, version, prefix, filename in (("rag", 1, "p1", "schema.sql"), ("detail", 2, "p5", "schema_v2.sql")):
            schema = Path(__file__).with_name(filename).read_bytes()
            payload["schema_sha256"] = sha256(schema).hexdigest()
            if pointers:
                payload["rag_baseline"] = dict(build_id=pointers[0]["active_build_id"],
                                               database_sha256=pointers[0]["database_sha256"])
            serialized = _canonical_json(payload)
            digest = _sha256_text(serialized)
            build = f"{prefix}-{digest[:16]}"
            folder = Path(staging) / name
            database = folder / build / "knowledge.sqlite3"
            database.parent.mkdir(parents=True)
            with closing(sqlite3.connect(database)) as db, db:
                db.executescript("PRAGMA foreign_keys=ON; BEGIN;\n" + schema.decode("utf8"))
                db.execute("INSERT INTO build_manifest VALUES (?,?,?,?)", (build, version, digest, serialized))
                _populate_database(db, build_id=build, schema_version=version, snapshot=snapshot, lexical=lexical, **common)
            pointer = dict(active_build_id=build, schema_version=version, database_sha256=sha256_file(database),
                           database_path=database.relative_to(folder).as_posix(), manifest_sha256=digest)
            if version == 2:
                pointer.update(rag_baseline=payload["rag_baseline"], options={"detail_game_version": release_version})
            (folder / "current-manifest.json").write_text(_canonical_json(pointer) + "\n", encoding="utf8")
            pointers.append(pointer)
        staged = Path(staging)
        if prepare_staged is not None:
            prepare_staged(staged)
        # A signal may arrive after either move but before rename returns.
        # Identify our directories before moving them, including the second.
        roots = [(staged / name, output / name, (staged / name).lstat()) for name in ("rag", "detail")]
        try:
            for source, target, _ in roots:
                source.rename(target)
        except BaseException as error:
            for source, target, original in reversed(roots):
                try:
                    if not source.exists() and os.path.samestat(original, target.lstat()):
                        target.rename(source)
                except FileNotFoundError:
                    pass
                except OSError as rollback:
                    error.add_note(f"Failed to undo snapshot move: {rollback}")
            raise
    return pointers[0], pointers[1]

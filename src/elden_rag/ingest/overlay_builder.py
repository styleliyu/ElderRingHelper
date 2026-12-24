"""Sparse Overlay Release Builder for The Hollow Throne (重回巅峰) — Plan B.

Constructs a self-contained, zero-copy overlay release bound strictly to the
shared Vanilla 1.17.1 baseline extension:
- Builds an isolated staging standard store solely during build time to run
  Stage-3 reviewed diff & inheritance + icon audit (never referenced at runtime).
- Diffs every entity field, alias, stat, detail_record, weapon_skill_relation,
  acquisition route, recipe, drop, chunk, and vector against the exact shared
  Vanilla 1.17.1 baseline.
- Emits:
  - standard.sqlite3 (sparse overlay standard store, NO base_writer.import_entities copy!)
  - rag/<build_id>/knowledge.sqlite3 (sparse overlay + delta FTS5)
  - rag/<build_id>/serving-reads.sqlite3 (sparse overlay serving reads)
  - rag/<build_id>/fuzzy-overlay.json + fuzzy-delta.bin (shared base mmap + delta)
  - rag/<build_id>/structured-overlay.json (shared base + delta)
  - rag/<build_id>/hybrid/ (delta-vectors.npy + sidecar.json + vector-manifest.json;
    ONLY encodes non-reused chunks, reuses verified base vectors by text_sha256!)
  - detail/<build_id>/knowledge.sqlite3 (sparse overlay detail store)
  - detail/<build_id>/serving-reads.sqlite3 (sparse overlay equipment table)
  - detail/<build_id>/catalog.sqlite3 (lightweight catalog index)
  - images/ (14 mod-native WebP icons / 94 entities)
  - overlay-manifest.json + publication.json + review-manifest.json + build-summary.json
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Mapping
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from time import perf_counter
from typing import Any
from urllib.parse import quote

from elden_rag.application.catalog import CatalogService
from elden_rag.domain.dataset import Publication, Release, ReleaseSpec
from elden_rag.evaluation.baseline.inputs import current, digest, read as read_json, root, vector_path
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.ingest.knowledge import Writer, create_store, release_id
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, import_tht_standard
from elden_rag.ingest.tht_audit import DATASET_ID, file_sha256
from elden_rag.ingest.tht_diff import DIFF_RULES_VERSION, compare_tht_against_vanilla
from elden_rag.ingest.tht_icons import audit_tht_icons, bind_tht_icons
from elden_rag.ingest.route_identity import attach_enemy_providers, attach_reviewed_places, same_route_origin
from elden_rag.ingest.tht_projection import (
    _encode_vector_batch,
    _init_vector_worker,
    _inject_mechanics_into_snapshot,
    _load_standard_snapshot,
    _normalize_text,
)
from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol, OnnxEmbeddingAdapter
from elden_rag.retrieval.fuzzy import FuzzySearchConfig, prepare_overlay_fuzzy_index
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.overlay import (
    ENTITY_OVERLAY_FIELDS,
    FIELD_OP_CLEAR,
    FIELD_OP_SET,
    FIELD_OP_UNCOLLECTED,
    OVERLAY_FORMAT_VERSION,
    OVERLAY_FORMAT_VERSION_V2,
    OverlayBaselineError,
    build_overlay_runtime_db,
    build_overlay_standard_db,
    canonical_json,
    encode_verbatim_description_recipe,
    sha256_file,
    sha256_text,
)
from elden_rag.storage.serving_reads import prepare_overlay as prepare_overlay_reads
from elden_rag.storage.vector_store import P22NumpyVectorIndexBuilder, build_overlay_numpy_vector_index

PROJECT_ROOT = Path(__file__).resolve().parents[3]
OVERLAY_BUILDER_RULES_VERSION = f"overlay-plan-b-v4-reviewed-routes|{DIFF_RULES_VERSION}"

_ASCII_LOWER_TRANS = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def _sqlite_ascii_lower_trim(value: str | None) -> str | None:
    """Exact Python mirror of SQLite `lower(trim(x))` (ASCII-only lower + strip)."""
    if value is None:
        return None
    return value.strip().translate(_ASCII_LOWER_TRANS)


def _load_base_vector_text_hashes(
    *,
    base_rag_db_path: Path,
    base_build_id: str,
    base_vec_manifest_path: Path,
    expected_candidate: EmbeddingCandidate,
    expected_protocol: EmbeddingProtocol,
    expected_query_instruction_mode: str = "plain",
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Extract verified exact text_sha256 -> base vector index directly from deployed vanilla.

    Strictly verifies model, revision, protocol, dimension, normalization, and query mode.
    Zero files are copied or duplicated.
    """
    manifest = json.loads(base_vec_manifest_path.read_text(encoding="utf-8"))
    cand_ok = manifest.get("candidate") == expected_candidate.as_dict()
    proto_ok = manifest.get("protocol") == expected_protocol.as_dict()
    dim_ok = int(manifest.get("dimension") or 0) == expected_candidate.embedding_dimension
    norm_ok = bool(manifest.get("vectors_normalized", False))
    mode_ok = str(manifest.get("query_instruction_mode") or "") == expected_query_instruction_mode
    verified = cand_ok and proto_ok and dim_ok and norm_ok and mode_ok

    diag: dict[str, Any] = {
        "base_vector_manifest_path": base_vec_manifest_path.as_posix(),
        "base_build_id": base_build_id,
        "verified_model_protocol_match": verified,
        "candidate_match": cand_ok,
        "protocol_match": proto_ok,
        "dimension_match": dim_ok,
        "vectors_normalized": norm_ok,
        "query_instruction_mode_match": mode_ok,
        "base_vector_rows": 0,
        "unique_exact_text_sha256": 0,
        "ws_norm_text_sha256_set": set(),
    }
    if not verified:
        return {}, diag

    sidecar_rel = str((manifest.get("paths") or {}).get("sidecar") or "sidecar.json")
    sidecar_path = (base_vec_manifest_path.parent / sidecar_rel).resolve()
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    chunk_ids: list[str] = list(sidecar.get("chunk_ids") or ())
    diag["base_vector_rows"] = len(chunk_ids)

    uri = f"file:{quote(base_rag_db_path.resolve().as_posix(), safe='/:%')}?mode=ro"
    chunk_texts: dict[str, tuple[str, str]] = {}
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        for row in db.execute(
            "SELECT chunk_id, title, text FROM chunks WHERE build_id = ?",
            (base_build_id,),
        ):
            chunk_texts[str(row["chunk_id"])] = (str(row["title"] or ""), str(row["text"] or ""))

    by_sha: dict[str, dict[str, Any]] = {}
    ws_norm_set: set[str] = set()
    for idx, cid in enumerate(chunk_ids):
        pair = chunk_texts.get(cid)
        if pair is None:
            continue
        doc_text = expected_protocol.document_text({"title": pair[0], "text": pair[1]})
        tsha = sha256_text(doc_text)
        by_sha.setdefault(
            tsha,
            {
                "base_index": idx,
                "base_chunk_id": cid,
                "text_sha256": tsha,
            },
        )
        ws_norm_set.add(sha256_text(" ".join(doc_text.split())))

    diag["unique_exact_text_sha256"] = len(by_sha)
    diag["ws_norm_text_sha256_set"] = ws_norm_set
    return by_sha, diag


def _route_key_for_acquisition(acq: Mapping[str, Any]) -> str:
    """Build deterministic build-time route key: (source_table, record_or_group, slot, product, provider_ctx)."""
    srec = str(acq.get("source_record_id") or "")
    lpr = str(acq.get("local_param_row_id") or "")
    eid = str(acq.get("entity_id") or "")
    atype = str(acq.get("acquisition_type") or "")
    provider = str(acq.get("source_entity_id") or acq.get("source_flag_id") or "-")
    if ":" in srec:
        parts = srec.split(":")
        table = parts[0]
        slot = parts[2] if len(parts) >= 3 else "0"
    else:
        table = atype
        slot = "0"
    return f"{table}:{lpr}:slot{slot}:{eid}:{provider}"


def _plan_acquisition_v2(
    macq: dict[str, Any],
    base_acqs_for_ent: list[dict[str, Any]],
    *,
    mod_entity_ids: Collection[str],
    entity_relation: str,
) -> tuple[dict[str, Any] | None, dict[str, Any], str]:
    """Plan v2 field-masked route inheritance or partial override with strict dependency rules."""
    eid = str(macq["entity_id"])
    aid = str(macq["acquisition_id"])
    atype = str(macq["acquisition_type"])
    lpr = str(macq.get("local_param_row_id") or "")
    rkey = _route_key_for_acquisition(macq)

    if entity_relation != "same_entity":
        dec = {
            "route_key": rkey,
            "entity_id": eid,
            "decision": "local_only",
            "base_acquisition_id": None,
            "mod_acquisition_id": aid,
            "reason": f"entity_{entity_relation}_blocks_inheritance",
            "evidence_json": canonical_json({"entity_relation": entity_relation}),
        }
        return None, dec, f"v2_blocked_by_{entity_relation}"

    if not lpr:
        dec = {
            "route_key": rkey,
            "entity_id": eid,
            "decision": "local_only",
            "base_acquisition_id": None,
            "mod_acquisition_id": aid,
            "reason": "no_local_param_row_id",
            "evidence_json": "{}",
        }
        return None, dec, "v2_local_no_param_row"

    fam = [base for base in base_acqs_for_ent if same_route_origin(macq, base)]
    if not fam:
        dec = {
            "route_key": rkey,
            "entity_id": eid,
            "decision": "local_only",
            "base_acquisition_id": None,
            "mod_acquisition_id": aid,
            "reason": f"no_matching_base_row:{atype}",
            "evidence_json": "{}",
        }
        return None, dec, f"v2_local_no_base:{atype}"

    if len(fam) > 1:
        dec = {
            "route_key": rkey,
            "entity_id": eid,
            "decision": "unresolved",
            "base_acquisition_id": None,
            "mod_acquisition_id": aid,
            "reason": "ambiguous_multi_base_candidates",
            "evidence_json": canonical_json({"candidate_ids": [c["acquisition_id"] for c in fam]}),
        }
        return None, dec, "v2_unresolved_ambiguous"
    target = fam[0]

    base_acq_id = str(target["acquisition_id"])
    b_src_ent = target.get("source_entity_id")
    m_src_ent = macq.get("source_entity_id")
    if m_src_ent and m_src_ent in mod_entity_ids:
        src_mode, src_val = "set", str(m_src_ent)
    elif b_src_ent and b_src_ent in mod_entity_ids:
        src_mode, src_val = "inherit", None
    elif b_src_ent:
        src_mode, src_val = "clear", None
    else:
        src_mode, src_val = "inherit", None

    b_flag = target.get("source_flag_id")
    m_flag = macq.get("source_flag_id")
    flag_changed = (m_flag is not None and b_flag is not None and str(m_flag) != str(b_flag)) or (
        m_flag is not None and b_flag is None
    )

    m_reqs = macq.get("requirements")
    b_reqs = target.get("requirements")
    req_changed = bool(m_reqs) and canonical_json(m_reqs) != canonical_json(b_reqs)
    output_quantity = next((row["output_quantity"] for row in m_reqs or () if "output_quantity" in row), 1)

    changed_any = flag_changed or req_changed or (src_mode != "inherit")
    stage_mode = "clear" if flag_changed else "inherit"
    pre_mode = "set" if flag_changed else "inherit"
    pre_val = canonical_json(macq["prerequisites"]) if (flag_changed and macq.get("prerequisites") is not None) else None
    req_mode = "set" if req_changed else "inherit"
    req_val = canonical_json(m_reqs) if req_changed else None

    link_kind = "route_partial_v2" if changed_any else "route_inherit_v2"
    decision_kind = "partial_override" if changed_any else "inherit"
    reason = "v2_partial_override" if changed_any else "v2_exact_inherit"
    link_rec = {
        "acquisition_id": aid,
        "base_acquisition_id": base_acq_id,
        "entity_id": eid,
        "link_kind": link_kind,
        "slot_or_cost_type": str(macq.get("source_record_id") or "0").rsplit(":", 1)[-1],
        "output_quantity": output_quantity,
        "is_repeatable": macq.get("is_repeatable"),
        "region_mode": "inherit",
        "region_val": None,
        "location_mode": "inherit",
        "location_val": None,
        "acquisition_type_override": None if target.get("acquisition_type") == atype else atype,
        "source_entity_mode": src_mode,
        "source_entity_val": src_val,
        "earliest_stage_mode": stage_mode,
        "earliest_stage_val": None,
        "requirements_mode": req_mode,
        "requirements_override_json": req_val,
        "prerequisites_mode": pre_mode,
        "prerequisites_override_json": pre_val,
        "source_flag_override": str(m_flag) if flag_changed and m_flag is not None else None,
        "source_record_id": str(macq.get("source_record_id") or ""),
        "source_tags_json": canonical_json(macq.get("source_tags") or []),
        "verification_status": str(macq.get("verification_status") or "verified_param_row"),
        "source_refs": macq.get("source_refs") or [],
        "dual_evidence_json": canonical_json(
            {"base_acq": base_acq_id, "mod_record": macq.get("source_record_id"), "flag_changed": flag_changed, "req_changed": req_changed}
        ),
        "match_basis": reason,
    }
    dec = {
        "route_key": rkey,
        "entity_id": eid,
        "decision": decision_kind,
        "base_acquisition_id": base_acq_id,
        "mod_acquisition_id": aid,
        "reason": reason,
        "evidence_json": link_rec["dual_evidence_json"],
    }
    return link_rec, dec, reason


def _plan_acquisition_link(
    macq: dict[str, Any],
    base_acqs_for_ent: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, str]:
    """Attempt verified business-key linking of one Mod acquisition to a deployed Vanilla row.

    Separates business keys (entity_id, param table family, local_param_row_id, currency,
    price, unlock flag) from source locators. Enforces 100% verbatim field roundtrip;
    falls back to local storage whenever ambiguity, business change, or missing evidence exists.
    """
    eid = str(macq["entity_id"])
    aid = str(macq["acquisition_id"])
    atype = str(macq["acquisition_type"])
    lpr = str(macq.get("local_param_row_id") or "")
    if not lpr:
        return None, "local_no_param_row_id"

    cands = [b for b in base_acqs_for_ent if str(b.get("local_param_row_id") or "") == lpr]
    if not cands:
        return None, f"local_no_base_param_row:{atype}"

    if atype == "map_lot":
        fam = [c for c in cands if c.get("acquisition_type") != "merchant"]
        if not fam:
            return None, "local_param_row_family_mismatch:map_lot"
        if len(fam) > 1:
            return None, "local_ambiguous_multi_base:map_lot"
        b = fam[0]
        if b.get("source_flag_id") != macq.get("source_flag_id"):
            return None, "local_map_lot_flag_changed"
        parts = aid.split(":")
        if not (len(parts) == 4 and parts[0] == "tht" and parts[1] == "map_lot" and parts[2] == lpr):
            return None, "local_map_lot_template_mismatch"
        slot = parts[3]
        reqs = macq.get("requirements") or []
        if not (isinstance(reqs, list) and len(reqs) == 1 and isinstance(reqs[0], dict)):
            return None, "local_map_lot_template_mismatch"
        oqty = reqs[0].get("output_quantity")
        if not isinstance(oqty, int):
            return None, "local_map_lot_template_mismatch"
        expected_req = [{
            "evidence_id": f"ItemLotParam_map:{lpr}:slot{slot}",
            "output_quantity": oqty,
            "summary_zh": f"地图掉落表 ItemLotParam_map#{lpr} 槽位 {slot}（数量 {oqty}）",
        }]
        if (
            macq.get("region") is not None
            or macq.get("location") is not None
            or macq.get("source_entity_id") is not None
            or macq.get("prerequisites") is not None
            or macq.get("earliest_stage") is not None
            or macq.get("is_repeatable") not in (0, 1)
            or macq.get("source_record_id") != f"ItemLotParam_map:{lpr}:{slot}"
            or list(macq.get("source_tags") or ()) != ["map_lot"]
            or macq.get("verification_status") != "verified_param_row"
            or reqs != expected_req
        ):
            return None, "local_map_lot_template_mismatch"
        return {
            "acquisition_id": aid,
            "base_acquisition_id": str(b["acquisition_id"]),
            "entity_id": eid,
            "link_kind": "map_lot_ref",
            "slot_or_cost_type": slot,
            "output_quantity": oqty,
            "is_repeatable": int(macq["is_repeatable"]),
            "source_flag_override": None,
            "prerequisites_override_json": None,
            "source_refs": macq.get("source_refs") or [],
            "match_basis": "1to1_param_row_and_flag",
        }, "linked_map_lot_1to1_flag_exact"

    if atype == "merchant":
        fam = [c for c in cands if c.get("acquisition_type") == "merchant"]
        if not fam:
            return None, "local_param_row_family_mismatch:merchant"
        reqs = macq.get("requirements") or []
        if not (isinstance(reqs, list) and len(reqs) == 1 and isinstance(reqs[0], dict)):
            return None, "local_merchant_template_mismatch"
        cur = reqs[0].get("currency")
        qty = reqs[0].get("quantity")
        oqty = reqs[0].get("output_quantity")
        if cur is None or qty is None or not isinstance(oqty, int):
            return None, "local_merchant_template_mismatch"

        # Verify ALL vanilla merchant candidates for this ShopLineupParam row agree on (currency, quantity)!
        for c in fam:
            breqs = c.get("requirements") or []
            if not (isinstance(breqs, list) and breqs and isinstance(breqs[0], dict)):
                return None, "local_merchant_base_price_unverified"
            if breqs[0].get("currency") != cur or breqs[0].get("quantity") != qty:
                return None, "local_merchant_price_or_currency_changed"

        if len(fam) == 1:
            target = fam[0]
            basis_prefix = "1to1_shop_row"
        else:
            p10 = [c for c in fam if str(c["acquisition_id"]).startswith("p10-shop:")]
            if len(p10) != 1:
                return None, "local_ambiguous_multi_base:merchant"
            target = p10[0]
            basis_prefix = "resolved_p10_shop_canonical_price_verified"

        tags = list(macq.get("source_tags") or ())
        if not (len(tags) == 2 and tags[0] == "standard_shop" and str(tags[1]).startswith("cost_type:")):
            return None, "local_merchant_template_mismatch"
        cost_type = str(tags[1]).removeprefix("cost_type:")
        expected_req = [{
            "currency": cur,
            "evidence_id": f"ShopLineupParam:{lpr}:value",
            "output_quantity": oqty,
            "quantity": qty,
            "summary_zh": f"标价 {qty} ({cur})",
        }]
        if (
            aid != f"tht:shop:{lpr}"
            or macq.get("region") is not None
            or macq.get("location") is not None
            or macq.get("source_entity_id") is not None
            or macq.get("earliest_stage") is not None
            or macq.get("is_repeatable") not in (0, 1)
            or macq.get("source_record_id") != f"ShopLineupParam:{lpr}"
            or macq.get("verification_status") != "verified_param_row"
            or reqs != expected_req
        ):
            return None, "local_merchant_template_mismatch"

        m_flag = macq.get("source_flag_id")
        m_pre = macq.get("prerequisites")
        b_flag = target.get("source_flag_id")
        b_pre = target.get("prerequisites")
        if m_pre is None and m_flag == b_flag and b_pre is None:
            return {
                "acquisition_id": aid,
                "base_acquisition_id": str(target["acquisition_id"]),
                "entity_id": eid,
                "link_kind": "merchant_ref",
                "slot_or_cost_type": cost_type,
                "output_quantity": oqty,
                "is_repeatable": int(macq["is_repeatable"]),
                "source_flag_override": None,
                "prerequisites_override_json": None,
                "source_refs": macq.get("source_refs") or [],
                "match_basis": f"{basis_prefix}:biz_exact",
            }, f"linked_merchant_exact:{basis_prefix}"

        std_pre = (
            [{"evidence_id": f"ShopLineupParam:{lpr}:eventFlag_forRelease", "summary_zh": f"解锁事件旗标 {m_flag}"}]
            if m_flag is not None
            else None
        )
        if m_pre == std_pre:
            pre_override_json = None
        else:
            pre_override_json = canonical_json(m_pre) if m_pre is not None else None
        return {
            "acquisition_id": aid,
            "base_acquisition_id": str(target["acquisition_id"]),
            "entity_id": eid,
            "link_kind": "merchant_unlock_patch",
            "slot_or_cost_type": cost_type,
            "output_quantity": oqty,
            "is_repeatable": int(macq["is_repeatable"]),
            "source_flag_override": m_flag,
            "prerequisites_override_json": pre_override_json,
            "source_refs": macq.get("source_refs") or [],
            "match_basis": f"{basis_prefix}:price_same_unlock_patch",
        }, f"linked_merchant_unlock_patch:{basis_prefix}"

    return None, f"local_unsupported_type:{atype}"


def _build_equipment_row_patch(
    mod_computed: dict[str, Any] | None,
    base_computed: dict[str, Any] | None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[list[Any]], int, int, int] | None:
    """Compute row-level sparse equipment patch between mod and base computed_json.

    Returns (computed_meta, row_overrides, row_removed, inherited_cnt, overridden_cnt, removed_cnt),
    or None if neither side has equipment.rows suitable for row-level patching.
    """
    if not isinstance(mod_computed, dict) or not isinstance(base_computed, dict):
        return None
    mod_eq = mod_computed.get("equipment")
    base_eq = base_computed.get("equipment")
    if not isinstance(mod_eq, dict) or not isinstance(base_eq, dict):
        return None
    mod_rows = mod_eq.get("rows")
    base_rows = base_eq.get("rows")
    if not isinstance(mod_rows, list) or not isinstance(base_rows, list) or not base_rows:
        return None

    def _strip(r: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in r.items() if k != "source_refs"}

    base_map: dict[tuple[Any, Any], dict[str, Any]] = {}
    for br in base_rows:
        if isinstance(br, dict):
            base_map[(br.get("affinity"), br.get("upgrade_level"))] = _strip(br)

    mod_keys: set[tuple[Any, Any]] = set()
    row_overrides: list[dict[str, Any]] = []
    inherited_cnt = 0
    overridden_cnt = 0
    for mr in mod_rows:
        if not isinstance(mr, dict):
            continue
        rk = (mr.get("affinity"), mr.get("upgrade_level"))
        mod_keys.add(rk)
        stripped_m = _strip(mr)
        stripped_b = base_map.get(rk)
        if stripped_b is not None and stripped_m == stripped_b:
            inherited_cnt += 1
        else:
            row_overrides.append(stripped_m)
            overridden_cnt += 1

    row_removed: list[list[Any]] = [
        [rk[0], rk[1]] for rk in base_map if rk not in mod_keys
    ]
    if inherited_cnt == 0 and not row_removed:
        return None

    clean_cvs = [
        {k: v for k, v in cv.items() if k != "source_refs"}
        for cv in (mod_eq.get("custom_variants") or ())
        if isinstance(cv, dict)
    ]
    computed_meta: dict[str, Any] = {
        "custom_variants": clean_cvs,
    }
    if "schema_version" in mod_eq:
        computed_meta["equipment_schema_version"] = mod_eq["schema_version"]
    if "formula_version" in mod_computed:
        computed_meta["formula_version"] = mod_computed["formula_version"]
    if "inputs" in mod_computed:
        computed_meta["inputs"] = mod_computed["inputs"]
    for k, v in mod_computed.items():
        if k not in ("equipment", "formula_version", "inputs"):
            computed_meta[k] = v
    return (
        computed_meta,
        row_overrides,
        row_removed,
        inherited_cnt,
        overridden_cnt,
        len(row_removed),
    )


def _strip_source_refs_from_computed(computed: Any) -> Any:
    """Recursively strip dataset-specific source_refs/formula_version before comparing mechanical values."""
    if isinstance(computed, dict):
        return {
            k: _strip_source_refs_from_computed(v)
            for k, v in computed.items()
            if k not in ("source_refs", "formula_version")
        }
    if isinstance(computed, list):
        return [_strip_source_refs_from_computed(item) for item in computed]
    return computed


def _detail_record_value_sig(dr: dict[str, Any]) -> str:
    return canonical_json({
        "detail_kind": dr["detail_kind"],
        "context": dr["context"],
        "upgrade_level": dr["upgrade_level"],
        "affinity": dr["affinity"],
        "base": dr["base"],
        "multipliers": dr["multipliers"],
        "scaling": dr["scaling"],
        "computed": _strip_source_refs_from_computed(dr["computed"]),
        "effects": dr["effects"],
    })


def _stat_value_sig(st: dict[str, Any]) -> str:
    return canonical_json({
        "context": st["context"],
        "damage_types": st["damage_types"],
        "requirements": st["requirements"],
        "scaling": st["scaling"],
        "weight": st["weight"],
        "fp_cost": st["fp_cost"],
        "stamina_cost": st["stamina_cost"],
        "status_buildup": st["status_buildup"],
        "upgrade_level": st["upgrade_level"],
        "affinity": st["affinity"],
    })


def _acq_value_sig(acq: dict[str, Any]) -> str:
    return canonical_json({
        "entity_id": acq["entity_id"],
        "region": acq["region"],
        "location": acq["location"],
        "acquisition_type": acq["acquisition_type"],
        "source_entity_id": acq["source_entity_id"],
        "requirements": acq["requirements"],
        "prerequisites": acq["prerequisites"],
        "earliest_stage": acq["earliest_stage"],
        "is_repeatable": acq["is_repeatable"],
        "local_param_row_id": acq["local_param_row_id"],
        "source_flag_id": acq["source_flag_id"],
        "source_record_id": acq["source_record_id"],
        "source_tags": acq["source_tags"],
        "verification_status": acq["verification_status"],
    })


def _wsr_value_sig(wsr: dict[str, Any]) -> str:
    return canonical_json({
        "weapon_entity_id": wsr["weapon_entity_id"],
        "skill_entity_id": wsr["skill_entity_id"],
        "binding_kind": wsr["binding_kind"],
        "is_primary": int(wsr["is_primary"]),
        "slot_role": wsr["slot_role"],
        "is_default": int(wsr["is_default"]),
        "is_replaceable": int(wsr["is_replaceable"]),
        "compatibility_category": wsr["compatibility_category"],
        "resolution_status": wsr["resolution_status"],
        "gem_entity_ids": list(wsr["gem_entity_ids"]),
    })


def _recipe_value_sig(rec: dict[str, Any]) -> str:
    return canonical_json({
        "recipe_id": rec["recipe_id"],
        "output_entity_id": rec["output_entity_id"],
        "output_game_id": rec["output_game_id"],
        "output_name_zh": rec["output_name_zh"],
        "output_name_en": rec["output_name_en"],
        "output_quantity": int(rec["output_quantity"]),
        "unlock_event_flag": rec["unlock_event_flag"],
        "unlock_status": rec["unlock_status"],
        "unlock_entity_id": rec["unlock_entity_id"],
    })


def _ingredient_value_sig(ing: dict[str, Any]) -> str:
    return canonical_json({
        "recipe_id": ing["recipe_id"],
        "source_entity_id": ing["source_entity_id"],
        "target_entity_id": ing["target_entity_id"],
        "quantity": int(ing["quantity"]),
        "output_quantity": int(ing["output_quantity"]),
        "unlock_event_flag": ing["unlock_event_flag"],
    })


def _drop_value_sig(drop: dict[str, Any]) -> str:
    return canonical_json({
        "creature_entity_id": drop["creature_entity_id"],
        "item_entity_id": drop["item_entity_id"],
        "npc_param_ids": list(drop["npc_param_ids"]),
        "item_lot_ids": list(drop["item_lot_ids"]),
    })


def _build_chunk_text(
    ent: dict[str, Any],
    aliases_by_entity: dict[str, list[tuple[str, str]]],
    default_skill_name_by_weapon: dict[str, str],
    stats_by_ent: dict[str, dict[str, Any]],
    mechanic_search_texts: dict[str, str] | None = None,
) -> tuple[str, str]:
    eid = ent["entity_id"]
    zh = ent["name_zh"] or ""
    en = ent["name_en"] or ""
    title = zh or en or eid
    if mechanic_search_texts and eid in mechanic_search_texts:
        return title, mechanic_search_texts[eid]
    # Traditional Chinese script variants stay indexed in `aliases` (serving Exact,
    # Fuzzy, Structured & Catalog lookups) without perturbing canonical chunk text
    # so identical simplified+English entries share base chunks & embeddings losslessly.
    alias_vals = [
        val for role, val in aliases_by_entity.get(eid, ())
        if role != "variant_zh_hant" and val and val != zh and val != en
    ]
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
    if st:
        parts: list[str] = []
        if st["weight"] is not None:
            parts.append(f"重量 {st['weight']}")
        if st["fp_cost"] is not None:
            parts.append(f"专注值消耗 {int(st['fp_cost']) if float(st['fp_cost']).is_integer() else st['fp_cost']}")
        if parts:
            lines.append("；".join(parts))
    return title, "\n".join(line for line in lines if line.strip())


def _load_base_runtime_maps(base_det_db: Path, base_det_bid: str) -> dict[str, Any]:
    uri = f"file:{quote(base_det_db.resolve().as_posix(), safe='/:%')}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        entities = {str(r["entity_id"]): dict(r) for r in db.execute("SELECT * FROM entities WHERE build_id=?", (base_det_bid,))}
        aliases_by_ent: dict[str, set[tuple[str, str]]] = defaultdict(set)
        for r in db.execute("SELECT entity_id, alias_type, normalized_alias FROM aliases WHERE build_id=?", (base_det_bid,)):
            aliases_by_ent[str(r["entity_id"])].add((str(r["alias_type"]), str(r["normalized_alias"])))

        stats_by_key: dict[tuple[str, str], dict[str, Any]] = {}
        for r in db.execute("SELECT * FROM stats WHERE build_id=?", (base_det_bid,)):
            d = dict(r)
            stats_by_key[(str(d["entity_id"]), str(d["context"]))] = {
                "stat_id": str(d["stat_id"]),
                "entity_id": str(d["entity_id"]),
                "context": str(d["context"]),
                "damage_types": json.loads(d["damage_types_json"]) if d["damage_types_json"] else None,
                "requirements": json.loads(d["requirements_json"]) if d["requirements_json"] else None,
                "scaling": json.loads(d["scaling_json"]) if d["scaling_json"] else None,
                "weight": d["weight"],
                "fp_cost": d["fp_cost"],
                "stamina_cost": d["stamina_cost"],
                "status_buildup": json.loads(d["status_buildup_json"]) if d["status_buildup_json"] else None,
                "upgrade_level": d["upgrade_level"],
                "affinity": d["affinity"],
            }

        dr_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
        for r in db.execute("SELECT * FROM detail_records WHERE build_id=?", (base_det_bid,)):
            d = dict(r)
            dr_by_key[(str(d["entity_id"]), str(d["context"]), str(d["detail_kind"]))] = {
                "detail_record_id": str(d["detail_record_id"]),
                "entity_id": str(d["entity_id"]),
                "detail_kind": str(d["detail_kind"]),
                "context": str(d["context"]),
                "upgrade_level": d["upgrade_level"],
                "affinity": d["affinity"],
                "base": json.loads(d["base_json"]),
                "multipliers": json.loads(d["multipliers_json"]),
                "scaling": json.loads(d["scaling_json"]),
                "computed": json.loads(d["computed_json"]) if d["computed_json"] else None,
                "effects": json.loads(d["effects_json"]),
            }

        acq_by_biz_key: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        acq_by_ent: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in db.execute("SELECT * FROM acquisitions WHERE build_id=?", (base_det_bid,)):
            d = dict(r)
            item = {
                "acquisition_id": str(d["acquisition_id"]),
                "entity_id": str(d["entity_id"]),
                "region": d["region"],
                "location": d["location"],
                "acquisition_type": str(d["acquisition_type"]),
                "source_entity_id": d["source_entity_id"],
                "requirements": json.loads(d["requirements_json"]) if d["requirements_json"] else None,
                "prerequisites": json.loads(d["prerequisites_json"]) if d["prerequisites_json"] else None,
                "earliest_stage": d["earliest_stage"],
                "is_repeatable": d["is_repeatable"],
                "local_param_row_id": str(d["local_param_row_id"]),
                "source_flag_id": d["source_flag_id"],
                "source_record_id": str(d["source_record_id"]),
                "source_tags": json.loads(d["source_tags_json"]),
                "verification_status": str(d["verification_status"]),
            }
            biz = (item["entity_id"], item["acquisition_type"], item["local_param_row_id"], item["source_record_id"])
            acq_by_biz_key[biz] = item
            acq_by_ent[item["entity_id"]].append(item)

        wsr_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
        for r in db.execute("SELECT * FROM weapon_skill_relations WHERE build_id=?", (base_det_bid,)):
            d = dict(r)
            item = {
                "relation_id": str(d["relation_id"]),
                "weapon_entity_id": str(d["weapon_entity_id"]),
                "skill_entity_id": str(d["skill_entity_id"]),
                "binding_kind": str(d["binding_kind"]),
                "is_primary": int(d["is_primary"]),
                "slot_role": str(d["slot_role"]),
                "is_default": int(d["is_default"]),
                "is_replaceable": int(d["is_replaceable"]),
                "compatibility_category": d["compatibility_category"],
                "resolution_status": str(d["resolution_status"]),
                "gem_entity_ids": json.loads(d["gem_entity_ids_json"]),
            }
            wsr_by_key[(item["weapon_entity_id"], item["skill_entity_id"], item["binding_kind"])] = item

        recipes_by_id: dict[str, dict[str, Any]] = {}
        for r in db.execute("SELECT * FROM recipes WHERE build_id=?", (base_det_bid,)):
            d = dict(r)
            recipes_by_id[str(d["recipe_id"])] = {
                "recipe_id": str(d["recipe_id"]),
                "output_entity_id": str(d["output_entity_id"]),
                "output_game_id": str(d["output_game_id"]),
                "output_name_zh": d["output_name_zh"],
                "output_name_en": d["output_name_en"],
                "output_quantity": int(d["output_quantity"]),
                "unlock_event_flag": d["unlock_event_flag"],
                "unlock_status": str(d["unlock_status"]),
                "unlock_entity_id": d["unlock_entity_id"],
            }

        ings_by_key: dict[tuple[str, str], dict[str, Any]] = {}
        for r in db.execute("SELECT * FROM recipe_ingredients WHERE build_id=?", (base_det_bid,)):
            d = dict(r)
            ings_by_key[(str(d["recipe_id"]), str(d["source_entity_id"]))] = {
                "relation_id": str(d["relation_id"]),
                "recipe_id": str(d["recipe_id"]),
                "source_entity_id": str(d["source_entity_id"]),
                "target_entity_id": str(d["target_entity_id"]),
                "quantity": int(d["quantity"]),
                "output_quantity": int(d["output_quantity"]),
                "unlock_event_flag": d["unlock_event_flag"],
            }

        drops_by_key: dict[tuple[str, str], dict[str, Any]] = {}
        for r in db.execute("SELECT * FROM creature_drop_relations WHERE build_id=?", (base_det_bid,)):
            d = dict(r)
            drops_by_key[(str(d["creature_entity_id"]), str(d["item_entity_id"]))] = {
                "relation_id": str(d["relation_id"]),
                "creature_entity_id": str(d["creature_entity_id"]),
                "item_entity_id": str(d["item_entity_id"]),
                "npc_param_ids": json.loads(d["npc_param_ids_json"]),
                "item_lot_ids": json.loads(d["item_lot_ids_json"]),
            }

        chunks_by_ent: dict[str, dict[str, Any]] = {}
        for r in db.execute(
            "SELECT ce.entity_id, c.chunk_id, c.evidence_id, c.title, c.text, c.is_dlc "
            "FROM chunk_entities ce JOIN chunks c ON c.build_id=ce.build_id AND c.chunk_id=ce.chunk_id "
            "WHERE ce.build_id=?",
            (base_det_bid,),
        ):
            chunks_by_ent[str(r["entity_id"])] = dict(r)

    return {
        "entities": entities,
        "aliases_by_ent": aliases_by_ent,
        "stats_by_key": stats_by_key,
        "dr_by_key": dr_by_key,
        "acq_by_biz_key": acq_by_biz_key,
        "acq_by_ent": acq_by_ent,
        "wsr_by_key": wsr_by_key,
        "recipes_by_id": recipes_by_id,
        "ings_by_key": ings_by_key,
        "drops_by_key": drops_by_key,
        "chunks_by_ent": chunks_by_ent,
    }


def _compute_standard_deltas(
    *,
    staging_db: sqlite3.Connection,
    base_std_path: Path,
    mod_rel_key: str,
    base_rel_key: str,
    member_plans: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute exact row-level deltas for the sparse offline standard.sqlite3."""
    base_uri = f"file:{quote(base_std_path.resolve().as_posix(), safe='/:%')}?mode=ro"
    staging_db.row_factory = sqlite3.Row
    with closing(sqlite3.connect(base_uri, uri=True)) as bdb:
        bdb.row_factory = sqlite3.Row

        inheritable_modes = {"inherited_full", "field_override"}
        inheritable_eids = {eid for eid, p in member_plans.items() if p["storage_mode"] in inheritable_modes}

        # Names delta
        base_names: dict[str, set[tuple[str, str, str, str]]] = defaultdict(set)
        for r in bdb.execute("SELECT entity, role, language, value, normalized FROM names WHERE release=?", (base_rel_key,)):
            base_names[str(r["entity"])].add((str(r["role"]), str(r["language"]), str(r["value"]), str(r["normalized"])))
        mod_names: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in staging_db.execute("SELECT entity, role, language, value, normalized FROM names WHERE release=?", (mod_rel_key,)):
            mod_names[str(r["entity"])].append(dict(r))

        names_removed: list[tuple[str, str, str, str]] = []
        names_local: list[dict[str, Any]] = []
        for eid, plan in sorted(member_plans.items()):
            if plan["storage_mode"] == "tombstone":
                continue
            m_list = mod_names.get(eid, [])
            if eid not in inheritable_eids:
                names_local.extend(m_list)
                continue
            beid = str(plan["base_entity_id"])
            b_set = base_names.get(beid, set())
            m_set = {(r["role"], r["language"], r["value"], r["normalized"]) for r in m_list}
            for role, lang, val, norm in sorted(b_set - m_set):
                names_removed.append((eid, role, lang, norm))
            for r in m_list:
                if (r["role"], r["language"], r["value"], r["normalized"]) not in b_set:
                    names_local.append(r)

        # Configurations + measurements delta (precise per-configuration_id deduplication!)
        base_meas_by_cfg: dict[str, list[tuple[str, str, float, str]]] = defaultdict(list)
        for r in bdb.execute("SELECT configuration, category, attribute, magnitude, unit FROM measurements WHERE release=? ORDER BY configuration, category, attribute", (base_rel_key,)):
            base_meas_by_cfg[str(r["configuration"])].append((str(r["category"]), str(r["attribute"]), float(r["magnitude"]), str(r["unit"])))
        base_cfgs_by_ent: dict[str, dict[tuple, tuple[str, tuple]]] = defaultdict(dict)
        for r in bdb.execute("SELECT entity, context, form, affinity, level, id, weight, fp_cost, stamina_cost FROM configurations WHERE release=? ORDER BY entity, context, COALESCE(affinity,''), COALESCE(level,-1), id", (base_rel_key,)):
            ckey = (str(r["context"]), r["form"], r["affinity"], r["level"])
            csig = (r["weight"], r["fp_cost"], r["stamina_cost"], tuple(base_meas_by_cfg.get(str(r["id"]), ())))
            base_cfgs_by_ent[str(r["entity"])][ckey] = (str(r["id"]), csig)

        mod_meas_by_cfg: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in staging_db.execute("SELECT configuration, category, attribute, magnitude, unit FROM measurements WHERE release=? ORDER BY configuration, category, attribute", (mod_rel_key,)):
            mod_meas_by_cfg[str(r["configuration"])].append(dict(r))
        mod_cfgs_by_ent: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in staging_db.execute("SELECT * FROM configurations WHERE release=? ORDER BY entity, context, COALESCE(affinity,''), COALESCE(level,-1), id", (mod_rel_key,)):
            mod_cfgs_by_ent[str(r["entity"])].append(dict(r))

        configurations_excluded: list[str] = []
        configurations_excluded_ids: list[str] = []
        configurations_local: list[dict[str, Any]] = []
        measurements_local: list[dict[str, Any]] = []
        for eid, plan in sorted(member_plans.items()):
            if plan["storage_mode"] == "tombstone":
                continue
            m_cfgs = mod_cfgs_by_ent.get(eid, [])
            if eid not in inheritable_eids:
                configurations_local.extend(m_cfgs)
                for c in m_cfgs:
                    measurements_local.extend(mod_meas_by_cfg.get(str(c["id"]), ()))
                continue
            beid = str(plan["base_entity_id"])
            b_map = base_cfgs_by_ent.get(beid, {})
            matched_base_keys: set[tuple] = set()
            for r in m_cfgs:
                ckey = (str(r["context"]), r["form"], r["affinity"], r["level"])
                m_meas = mod_meas_by_cfg.get(str(r["id"]), ())
                msig = (
                    r["weight"], r["fp_cost"], r["stamina_cost"],
                    tuple((m["category"], m["attribute"], float(m["magnitude"]), m["unit"]) for m in m_meas),
                )
                b_hit = b_map.get(ckey)
                if b_hit is not None and b_hit[1] == msig:
                    matched_base_keys.add(ckey)
                else:
                    if b_hit is not None:
                        configurations_excluded_ids.append(b_hit[0])
                        matched_base_keys.add(ckey)
                    configurations_local.append(r)
                    measurements_local.extend(m_meas)
            for ckey, (bid_cfg, _) in b_map.items():
                if ckey not in matched_base_keys:
                    configurations_excluded_ids.append(bid_cfg)

        # Mechanics delta (row-level sparse equipment patching against standard-base.sqlite3!)
        def _mech_sig(row: dict[str, Any]) -> str:
            comp = json.loads(row["computed"]) if row["computed"] else None
            return canonical_json({
                "context": row["context"],
                "level": row["level"],
                "affinity": row["affinity"],
                "kind": row["kind"],
                "base": json.loads(row["base"]),
                "multipliers": json.loads(row["multipliers"]),
                "scaling": json.loads(row["scaling"]),
                "computed": _strip_source_refs_from_computed(comp),
                "effects": json.loads(row["effects"]),
            })

        base_mech_by_ent: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in bdb.execute("SELECT * FROM mechanics WHERE release=? ORDER BY entity, id", (base_rel_key,)):
            base_mech_by_ent[str(r["entity"])].append(dict(r))
        mod_mech_by_ent: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in staging_db.execute("SELECT * FROM mechanics WHERE release=? ORDER BY entity, id", (mod_rel_key,)):
            mod_mech_by_ent[str(r["entity"])].append(dict(r))

        mechanics_excluded: list[str] = []
        mechanics_patches: list[dict[str, Any]] = []
        mechanics_local: list[dict[str, Any]] = []
        for eid, plan in sorted(member_plans.items()):
            if plan["storage_mode"] == "tombstone":
                continue
            m_mechs = mod_mech_by_ent.get(eid, [])
            if eid not in inheritable_eids:
                mechanics_local.extend(m_mechs)
                continue
            beid = str(plan["base_entity_id"])
            b_mechs = base_mech_by_ent.get(beid, [])
            if [_mech_sig(r) for r in m_mechs] != [_mech_sig(r) for r in b_mechs]:
                mechanics_excluded.append(eid)
                b_by_ck = {(r["context"], r["kind"]): r for r in b_mechs}
                for mr in m_mechs:
                    br = b_by_ck.get((mr["context"], mr["kind"]))
                    m_comp = json.loads(mr["computed"]) if mr["computed"] else None
                    b_comp = json.loads(br["computed"]) if (br and br["computed"]) else None
                    patch_res = _build_equipment_row_patch(m_comp, b_comp)
                    if br is not None and patch_res is not None:
                        cmeta, rov, rrm, inh_c, ov_c, rm_c = patch_res
                        mechanics_patches.append({
                            "entity": mr["entity"],
                            "base_entity": beid,
                            "version": mr["version"],
                            "context": mr["context"],
                            "level": mr["level"],
                            "affinity": mr["affinity"],
                            "kind": mr["kind"],
                            "id": mr["id"],
                            "base": mr["base"],
                            "multipliers": mr["multipliers"],
                            "scaling": mr["scaling"],
                            "computed_meta": canonical_json(cmeta),
                            "row_overrides": canonical_json(rov),
                            "row_removed": canonical_json(rrm),
                            "inherited_row_count": inh_c,
                            "overridden_row_count": ov_c,
                            "removed_row_count": rm_c,
                            "effects": mr["effects"],
                            "proof": mr["proof"],
                        })
                    else:
                        mechanics_local.append(mr)

        # Defaults / Ashes / Compatible Ashes deltas
        base_def = {str(r["weapon"]): (str(r["skill"]), int(r["replaceable"])) for r in bdb.execute("SELECT weapon, skill, replaceable FROM defaults WHERE release=?", (base_rel_key,))}
        mod_def = {str(r["weapon"]): dict(r) for r in staging_db.execute("SELECT * FROM defaults WHERE release=?", (mod_rel_key,))}
        defaults_removed = sorted(w for w in base_def if w in inheritable_eids and (w not in mod_def or (mod_def[w]["skill"], mod_def[w]["replaceable"]) != base_def[w]))
        defaults_local = [r for w, r in sorted(mod_def.items()) if not (w in inheritable_eids and base_def.get(w) == (r["skill"], r["replaceable"]))]

        base_ash = {str(r["ash"]): str(r["skill"]) for r in bdb.execute("SELECT ash, skill FROM ashes WHERE release=?", (base_rel_key,))}
        mod_ash = {str(r["ash"]): dict(r) for r in staging_db.execute("SELECT * FROM ashes WHERE release=?", (mod_rel_key,))}
        ashes_removed = sorted(a for a in base_ash if a in inheritable_eids and mod_ash.get(a, {}).get("skill") != base_ash[a])
        ashes_local = [r for a, r in sorted(mod_ash.items()) if not (a in inheritable_eids and base_ash.get(a) == r["skill"])]

        base_ca = {(str(r["weapon"]), str(r["ash"])): str(r["category"]) for r in bdb.execute("SELECT weapon, ash, category FROM compatible_ashes WHERE release=?", (base_rel_key,))}
        mod_ca = {(str(r["weapon"]), str(r["ash"])): dict(r) for r in staging_db.execute("SELECT * FROM compatible_ashes WHERE release=?", (mod_rel_key,))}
        ca_removed = sorted(k for k in base_ca if k[0] in inheritable_eids and k[1] in inheritable_eids and mod_ca.get(k, {}).get("category") != base_ca[k])
        ca_local = [r for k, r in sorted(mod_ca.items()) if not (k[0] in inheritable_eids and k[1] in inheritable_eids and base_ca.get(k) == r["category"])]

        # Routes & conditions deltas (matched by stable business key (entity, method, param_row, record))
        base_conds: dict[str, list[tuple]] = defaultdict(list)
        for r in bdb.execute("SELECT * FROM conditions WHERE release=? ORDER BY route, kind, position", (base_rel_key,)):
            base_conds[str(r["route"])].append((
                r["kind"], r["position"], r["entity"], r["quantity"], r["currency"], r["output_quantity"],
                r["mapping_status"], r["summary_zh"], r["evidence_id"], r["recipe_id"], r["document_id"],
            ))
        base_routes_by_biz: dict[tuple[str, str, str, str], tuple[str, tuple]] = {}
        for r in bdb.execute("SELECT * FROM routes WHERE release=?", (base_rel_key,)):
            biz = (str(r["entity"]), str(r["method"]), str(r["param_row"]), str(r["record"]))
            sig = (r["provider"], r["region"], r["location"], r["earliest"], r["repeatable"], r["flag"], r["tags"], r["verification"], tuple(base_conds.get(str(r["id"]), ())))
            base_routes_by_biz[biz] = (str(r["id"]), sig)

        mod_conds: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in staging_db.execute("SELECT * FROM conditions WHERE release=? ORDER BY route, kind, position", (mod_rel_key,)):
            mod_conds[str(r["route"])].append(dict(r))

        matched_base_route_ids: set[str] = set()
        routes_local: list[dict[str, Any]] = []
        conditions_local: list[dict[str, Any]] = []
        for r in staging_db.execute("SELECT * FROM routes WHERE release=? ORDER BY id", (mod_rel_key,)):
            rd = dict(r)
            eid = str(rd["entity"])
            biz = (eid, str(rd["method"]), str(rd["param_row"]), str(rd["record"]))
            m_cond_sig = tuple(
                (c["kind"], c["position"], c["entity"], c["quantity"], c["currency"], c["output_quantity"],
                 c["mapping_status"], c["summary_zh"], c["evidence_id"], c["recipe_id"], c["document_id"])
                for c in mod_conds.get(str(rd["id"]), ())
            )
            m_sig = (rd["provider"], rd["region"], rd["location"], rd["earliest"], rd["repeatable"], rd["flag"], rd["tags"], rd["verification"], m_cond_sig)
            if eid in inheritable_eids and biz in base_routes_by_biz and base_routes_by_biz[biz][1] == m_sig:
                matched_base_route_ids.add(base_routes_by_biz[biz][0])
            else:
                routes_local.append(rd)
                conditions_local.extend(mod_conds.get(str(rd["id"]), ()))

        routes_removed = sorted(
            b_rid for (b_eid, _, _, _), (b_rid, _) in base_routes_by_biz.items()
            if b_eid in inheritable_eids and b_rid not in matched_base_route_ids
        )

        # Crafts & ingredients (matching knowledge.sql exact columns)
        base_crafts = {str(r["id"]): (str(r["product"]), int(r["amount"]), r["unlock_flag"], str(r["unlock_status"]), r["unlock_item"])
                       for r in bdb.execute("SELECT * FROM crafts WHERE release=?", (base_rel_key,))}
        mod_crafts = {str(r["id"]): dict(r) for r in staging_db.execute("SELECT * FROM crafts WHERE release=?", (mod_rel_key,))}
        crafts_removed = sorted(
            cid for cid, bsig in base_crafts.items()
            if bsig[0] in inheritable_eids and (
                cid not in mod_crafts
                or (mod_crafts[cid]["product"], int(mod_crafts[cid]["amount"]), mod_crafts[cid]["unlock_flag"], mod_crafts[cid]["unlock_status"], mod_crafts[cid]["unlock_item"]) != bsig
            )
        )
        crafts_local = [
            r for cid, r in sorted(mod_crafts.items())
            if not (r["product"] in inheritable_eids and base_crafts.get(cid) == (r["product"], int(r["amount"]), r["unlock_flag"], r["unlock_status"], r["unlock_item"]))
        ]
        local_craft_ids = {r["id"] for r in crafts_local}
        ingredients_local = [
            dict(r) for r in staging_db.execute("SELECT * FROM ingredients WHERE release=? ORDER BY recipe, material", (mod_rel_key,))
            if str(r["recipe"]) in local_craft_ids
        ]

        # Classes (only 12 rows total; compare strictly)
        base_cls = {str(r["entity"]): (r["level"], str(r["stats"]), str(r["extras"])) for r in bdb.execute("SELECT * FROM classes WHERE release=?", (base_rel_key,))}
        base_si: dict[str, list[tuple]] = defaultdict(list)
        for r in bdb.execute("SELECT * FROM starting_items WHERE release=? ORDER BY class, category, position", (base_rel_key,)):
            base_si[str(r["class"])].append((r["category"], r["position"], r["slot"], r["slot_label"], r["name"], r["item"], r["quantity"]))
        mod_si: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in staging_db.execute("SELECT * FROM starting_items WHERE release=? ORDER BY class, category, position", (mod_rel_key,)):
            mod_si[str(r["class"])].append(dict(r))

        classes_excluded: list[str] = []
        classes_local: list[dict[str, Any]] = []
        starting_items_local: list[dict[str, Any]] = []
        for r in staging_db.execute("SELECT * FROM classes WHERE release=? ORDER BY entity", (mod_rel_key,)):
            rd = dict(r)
            cid = str(rd["entity"])
            m_si_sig = [(x["category"], x["position"], x["slot"], x["slot_label"], x["name"], x["item"], x["quantity"]) for x in mod_si.get(cid, ())]
            if cid in inheritable_eids and base_cls.get(cid) == (rd["level"], str(rd["stats"]), str(rd["extras"])) and base_si.get(cid, []) == m_si_sig:
                continue
            classes_excluded.append(cid)
            classes_local.append(rd)
            starting_items_local.extend(mod_si.get(cid, ()))

        # Drops
        base_drops = {(str(r["creature"]), str(r["item"])): (str(r["npc_rows"]), str(r["lots"]))
                      for r in bdb.execute("SELECT * FROM drops WHERE release=?", (base_rel_key,))}
        mod_drops = {(str(r["creature"]), str(r["item"])): dict(r) for r in staging_db.execute("SELECT * FROM drops WHERE release=?", (mod_rel_key,))}
        drops_removed = sorted(
            k for k, bsig in base_drops.items()
            if k[1] in inheritable_eids and (k not in mod_drops or (mod_drops[k]["npc_rows"], mod_drops[k]["lots"]) != bsig)
        )
        drops_local = [
            r for k, r in sorted(mod_drops.items())
            if not (k[1] in inheritable_eids and base_drops.get(k) == (r["npc_rows"], r["lots"]))
        ]

    return {
        "names_removed": names_removed,
        "names_local": names_local,
        "configurations_excluded": configurations_excluded,
        "configurations_excluded_ids": configurations_excluded_ids,
        "configurations_local": configurations_local,
        "measurements_local": measurements_local,
        "mechanics_excluded": mechanics_excluded,
        "mechanics_patches": mechanics_patches,
        "mechanics_local": mechanics_local,
        "defaults_removed": defaults_removed,
        "defaults_local": defaults_local,
        "ashes_removed": ashes_removed,
        "ashes_local": ashes_local,
        "compatible_ashes_removed": ca_removed,
        "compatible_ashes_local": ca_local,
        "routes_removed": routes_removed,
        "routes_local": routes_local,
        "conditions_local": conditions_local,
        "crafts_removed": crafts_removed,
        "crafts_local": crafts_local,
        "ingredients_local": ingredients_local,
        "classes_excluded": classes_excluded,
        "classes_local": classes_local,
        "starting_items_local": starting_items_local,
        "drops_removed": drops_removed,
        "drops_local": drops_local,
    }


def _encode_delta_vectors(delta_chunks: list[dict[str, Any]], settings: dict[str, Any]) -> Any:
    from concurrent.futures import ProcessPoolExecutor
    import numpy as np

    candidate = EmbeddingCandidate.from_mapping(settings["candidate"])
    protocol = EmbeddingProtocol.from_mapping(settings["protocol"])
    runtime = Path(settings["selection"]["runtime_manifest_path"])
    if not runtime.is_absolute():
        runtime = (PROJECT_ROOT / runtime).resolve()

    if not delta_chunks:
        return np.empty((0, candidate.embedding_dimension), dtype=np.float32)

    texts = [protocol.document_text(c) for c in delta_chunks]
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    batch_size = 32
    batches = [
        (order[i : i + batch_size], [texts[j] for j in order[i : i + batch_size]])
        for i in range(0, len(order), batch_size)
    ][::-1]
    matrix = np.empty((len(texts), candidate.embedding_dimension), dtype=np.float32)
    workers = min(8, max(1, (os.cpu_count() or 2) // 2), len(batches))
    if workers <= 1 or len(texts) < 64:
        encoder = OnnxEmbeddingAdapter(candidate, protocol, runtime_manifest_path=runtime)
        for idxs, btexts in batches:
            matrix[idxs] = encoder.encode(btexts, batch_size=len(btexts))
    else:
        with ProcessPoolExecutor(
            max_workers=workers,
            initializer=_init_vector_worker,
            initargs=(settings["candidate"], settings["protocol"], str(runtime)),
        ) as pool:
            for idxs, vecs in pool.map(_encode_vector_batch, batches):
                matrix[idxs] = vecs
    return matrix


def _stage_manual_records(writer: Writer, snapshot: dict[str, Any]) -> None:
    """Keep the offline standard store and runtime projections on the same evidence."""
    for eid in snapshot["mechanic_search_texts"]:
        entity = snapshot["entity_map"][eid]
        writer.entity({**entity, "source_refs_json": canonical_json(entity["source_refs"])})
        for role, alias in snapshot["aliases_by_entity"][eid]:
            writer.db.execute(
                "INSERT OR IGNORE INTO names VALUES(?,?,?,?,?,?)",
                (writer.key, eid, role, "und", alias, _normalize_text(alias)),
            )
    for entity in snapshot["entities"]:
        if any(ref["source_id"] == "tht:author_manual" for ref in entity["source_refs"]):
            writer.db.execute(
                "UPDATE entities SET description=?, proof=? WHERE release=? AND id=?",
                (entity["description"], writer.evidence(entity["source_refs"]), writer.key, entity["entity_id"]),
            )
    for route in snapshot["acquisitions"]:
        if route["acquisition_type"] != "author_guide":
            continue
        rid = route["acquisition_id"]
        writer.db.execute(
            "INSERT INTO routes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (writer.key, rid, route["entity_id"], "author_guide", None, None, None, None,
             None, "", None, rid, canonical_json(route["source_tags"]), route["verification_status"],
             writer.evidence(route["source_refs"])),
        )
        writer.db.execute(
            "INSERT INTO conditions(release,route,kind,position,summary_zh,evidence_id) VALUES(?,?,?,?,?,?)",
            (writer.key, rid, "requirements", 0, route["requirements"][0]["summary_zh"], rid),
        )


def build_tht_overlay_release(
    *,
    audit_dir: Path,
    baseline_dir: Path,
    output_dir: Path,
    release_version: str = THT_RELEASE_VERSION,
    build_vectors: bool = True,
    build_images: bool = True,
    extra_build_salt: str = "",
    overlay_format_version: int = OVERLAY_FORMAT_VERSION_V2,
    mechanics_declarations_path: Path | None = None,
    reviewed_routes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a Plan B sparse overlay release for The Hollow Throne standard mode."""
    require_ignored(output_dir / "publication.json", PROJECT_ROOT)
    if output_dir.exists():
        raise FileExistsError(f"output directory already exists: {output_dir}")

    t0 = perf_counter()
    audit_dir = audit_dir.resolve()
    baseline_dir = baseline_dir.resolve()
    output_dir = output_dir.resolve()

    # 1. Verify Stage-1 standard-mode audit & reject randomizer contamination
    audit_manifest = json.loads((audit_dir / "audit-manifest.json").read_text(encoding="utf-8"))
    if audit_manifest.get("status") != "passed":
        raise ValueError("stage-1 audit must pass before building overlay release")
    expected_reg_sha = str(audit_manifest["standard_mode"]["active_regulation_sha256"])
    decoded_std = audit_dir / "decoded/standard"
    actual_reg_sha = file_sha256(decoded_std / "regulation.bin")
    if actual_reg_sha != expected_reg_sha:
        raise ValueError("decoded standard regulation.bin SHA-256 mismatch")
    rand_sha = (audit_manifest.get("standard_mode") or {}).get("backup_randomizer_regulation_sha256")
    if rand_sha and actual_reg_sha == rand_sha:
        raise ValueError("randomizer regulation.bin detected; standard mode builder refuses randomizer input")

    # 2. Load & cryptographically verify shared Vanilla 1.17.1 baseline manifest
    bm_path = baseline_dir / "baseline-manifest.json"
    if not bm_path.is_file():
        raise OverlayBaselineError(f"shared baseline-manifest.json missing: {bm_path}")
    bm = json.loads(bm_path.read_text(encoding="utf-8"))
    bm_sha = sha256_file(bm_path)

    def _resolve_bm_path(raw: str | None) -> Path | None:
        if not raw:
            return None
        p = Path(raw)
        return p.resolve() if p.is_absolute() else (baseline_dir / p).resolve()

    base_std_path = _resolve_bm_path(bm["files"]["standard_base"]["path"])
    base_rag_path = _resolve_bm_path(bm["files"]["rag_base"]["path"])
    base_det_path = _resolve_bm_path(bm["files"]["detail_base"]["path"])
    base_srv_rag = _resolve_bm_path(bm["files"]["serving_rag_base"]["path"])
    base_srv_det = _resolve_bm_path(bm["files"]["serving_detail_base"]["path"])
    base_fuzzy_bin = _resolve_bm_path(bm["files"]["fuzzy_base"]["path"])
    base_structured = _resolve_bm_path(bm["files"]["structured_base"]["path"])
    base_vec_manifest = _resolve_bm_path(bm["files"]["hybrid_base"].get("manifest_path"))
    base_text_hashes_path = _resolve_bm_path(bm["files"]["hybrid_base"].get("text_hashes_path"))
    base_rag_root = _resolve_bm_path(bm["files"]["rag_base"].get("rag_root")) or (baseline_dir / "rag")
    assert base_std_path and base_rag_path and base_det_path and base_srv_rag and base_srv_det and base_fuzzy_bin and base_structured

    for label, p, exp in (
        ("standard_base", base_std_path, bm["files"]["standard_base"]["sha256"]),
        ("rag_base", base_rag_path, bm["files"]["rag_base"]["sha256"]),
        ("detail_base", base_det_path, bm["files"]["detail_base"]["sha256"]),
        ("serving_rag_base", base_srv_rag, bm["files"]["serving_rag_base"]["sha256"]),
        ("serving_detail_base", base_srv_det, bm["files"]["serving_detail_base"]["sha256"]),
        ("fuzzy_base", base_fuzzy_bin, bm["files"]["fuzzy_base"]["sha256"]),
        ("structured_base", base_structured, bm["files"]["structured_base"]["sha256"]),
    ):
        if sha256_file(p) != exp:
            raise OverlayBaselineError(f"shared baseline {label} SHA-256 mismatch")

    vanilla_param_dir = audit_dir / "decoded/vanilla-baseline/regulation-bin"
    vanilla_zh_dir = PROJECT_ROOT / "data/sources/eldenring-local-game/zhocn"
    vanilla_en_dir = PROJECT_ROOT / "data/sources/eldenring-local-game-en/engus"
    solo_dds_dir = audit_dir / "decoded/icons/solo"

    van_detail = current("eldenring", "detail")
    van_detail_db = root("eldenring", "detail") / van_detail["database_path"]
    van_rag = current("eldenring", "rag")
    if (
        van_rag["database_sha256"] != bm["locked_vanilla_binding"]["rag_database_sha256"]
        or digest(van_detail_db) != bm["locked_vanilla_binding"]["detail_database_sha256"]
    ):
        raise OverlayBaselineError("shared baseline does not match locked vanilla 1.17.1 release")

    base_rel = Release(game="eldenring", dataset="eldenring", release=str(bm["release"]))
    mod_rel = Release(game="eldenring", dataset=DATASET_ID, release=release_version)
    base_rel_key = release_id(base_rel)
    mod_rel_key = release_id(mod_rel)

    output_dir.mkdir(parents=True, exist_ok=False)
    review_path = output_dir / "review-manifest.json"

    # 3. Build isolated staging store in a temp directory (destroyed on exit; NEVER a runtime dependency!)
    with tempfile.TemporaryDirectory(prefix="tht-ov-stage-") as stage_tmp:
        staging_std_path = Path(stage_tmp) / "staging.sqlite3"
        with (
            closing(sqlite3.connect(van_detail_db.resolve().as_uri() + "?mode=ro", uri=True)) as van_src,
            create_store(staging_std_path) as sdb,
        ):
            sdb.execute("PRAGMA cache_size=-65536")
            sdb.execute("PRAGMA temp_store=MEMORY")
            van_src.row_factory = sqlite3.Row

            base_writer = Writer(
                sdb,
                Publication(
                    identity=base_rel,
                    scope="excerpt",
                    languages=("zh-CN", "en"),
                    label_en="Base Game",
                    rag_sha256=van_rag["database_sha256"],
                    detail_sha256=digest(van_detail_db),
                ),
            )
            base_writer.import_entities(van_src)

            mod_writer = Writer(
                sdb,
                ReleaseSpec(
                    identity=mod_rel,
                    baseline=base_rel,
                    scope="overlay",
                    languages=("zh-CN", "zh-Hant"),
                    label_en="The Hollow Throne Mod",
                ),
            )
            import_report = import_tht_standard(
                mod_writer,
                decoded_std,
                expected_regulation_sha256=expected_reg_sha,
            )
            review = compare_tht_against_vanilla(
                base_writer=base_writer,
                mod_writer=mod_writer,
                vanilla_param_dir=vanilla_param_dir,
                vanilla_zh_dir=vanilla_zh_dir,
                vanilla_en_dir=vanilla_en_dir,
                mod_decoded_root=decoded_std,
            )
            icon_audit = audit_tht_icons(
                sdb,
                mod_writer.key,
                decoded_std / "regulation-bin",
                solo_dds_dir,
                vanilla_param_dir=vanilla_param_dir,
            )
            icon_bind = bind_tht_icons(
                mod_writer,
                icon_audit,
                solo_dds_dir,
                allow_local_display=True,
                revision=release_version,
            )
            review["stage2_totals"] = import_report["totals"]
            review["icon_audit_summary"] = icon_audit["summary"]
            if "placeholder_dispositions" in import_report:
                (output_dir / "placeholder-dispositions.json").write_text(
                    json.dumps(import_report["placeholder_dispositions"], ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                review["placeholder_dispositions_summary"] = {
                    k: v for k, v in import_report["placeholder_dispositions"].items() if k != "records"
                }
            review_path.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            mod_snapshot = _load_standard_snapshot(None, review, release_version, standard_db=sdb)
            default_mech_path = PROJECT_ROOT / "data/sources/tht-manual/declarations.jsonl"
            resolved_mech_path = mechanics_declarations_path if mechanics_declarations_path is not None else (
                default_mech_path if default_mech_path.is_file() else None
            )
            _mech_sha, _mech_count = _inject_mechanics_into_snapshot(
                mod_snapshot, resolved_mech_path, release_version
            )
            _stage_manual_records(mod_writer, mod_snapshot)
            print(f"[overlay-build] isolated staging & v2 diff finished in {perf_counter()-t0:.1f}s (mechanics={_mech_count})", flush=True)

            # 4. Compute exact field-level & row-level overlay plan against deployed Vanilla 1.17.1 baseline
            base_maps = _load_base_runtime_maps(base_det_path, bm["files"]["detail_base"]["build_id"])
            settings = read_json(vector_path("eldenring"))
            candidate_cfg = EmbeddingCandidate.from_mapping(settings["candidate"])
            protocol = EmbeddingProtocol.from_mapping(settings["protocol"])

            base_text_hashes = (
                json.loads(base_text_hashes_path.read_text(encoding="utf-8"))
                if (base_text_hashes_path is not None and base_text_hashes_path.is_file())
                else {}
            )
            # Load standard-base entity table for offline standard.sqlite3 sparse planning
            std_base_uri = f"file:{quote(base_std_path.resolve().as_posix(), safe='/:%')}?mode=ro"
            with closing(sqlite3.connect(std_base_uri, uri=True)) as sb_conn:
                sb_conn.row_factory = sqlite3.Row
                std_base_entities = {
                    str(r["id"]): dict(r)
                    for r in sb_conn.execute("SELECT * FROM entities WHERE release=?", (base_rel_key,))
                }
            # Build content-addressed text_sha256 -> base vector entry lookup directly from deployed vanilla
            # (exact model + protocol + document_text SHA-256 verification; zero duplicate vector files!)
            base_vec_by_text_sha: dict[str, dict[str, Any]] = {}
            base_ws_norm_shas: set[str] = set()
            base_vec_diag: dict[str, Any] = {}
            if base_text_hashes:
                for _beid, bentry in sorted(base_text_hashes.items()):
                    base_vec_by_text_sha.setdefault(str(bentry["text_sha256"]), bentry)
            elif base_vec_manifest is not None and base_vec_manifest.is_file():
                base_vec_by_text_sha, base_vec_diag = _load_base_vector_text_hashes(
                    base_rag_db_path=base_rag_path,
                    base_build_id=bm["files"]["rag_base"]["build_id"],
                    base_vec_manifest_path=base_vec_manifest,
                    expected_candidate=candidate_cfg,
                    expected_protocol=protocol,
                )
                base_ws_norm_shas = set(base_vec_diag.pop("ws_norm_text_sha256_set", set()))

            delta_vector_chunk_ids: set[str] = set()
            vector_reuse_by_mode: Counter[str] = Counter()
            vector_input_intersection: Counter[str] = Counter()

            # Dataset-level shared field rules (pure native SQLite + zero per-row boilerplate duplication)
            field_defaults: dict[str, dict[str, Any]] = {
                "is_dlc": {"rule_kind": "clear", "value": None},
                "identity_primary": {"rule_kind": "const", "value": 1},
                "name_zh_normalized": {"rule_kind": "derive_zh_norm", "value": None},
            }

            review_entities: dict[str, dict[str, Any]] = review["entities"]
            attach_enemy_providers(mod_snapshot["acquisitions"], base_maps["acq_by_ent"], review_entities)
            if reviewed_routes:
                attach_reviewed_places(mod_snapshot["acquisitions"], reviewed_routes, review_entities)
            mod_ents_by_id = {e["entity_id"]: e for e in mod_snapshot["entities"]}
            aliases_by_entity = mod_snapshot["aliases_by_entity"]
            stats_by_ent = {st["entity_id"]: st for st in mod_snapshot["stats_rows"]}
            default_skill_map = mod_snapshot["default_skill_name_by_weapon"]

            # Index mod sub-tables by entity for exact per-entity comparison
            mod_stats_by_key = {(st["entity_id"], st["context"]): st for st in mod_snapshot["stats_rows"]}
            mod_dr_by_key = {(dr["entity_id"], dr["context"], dr["detail_kind"]): dr for dr in mod_snapshot["detail_records"]}
            mod_acqs_by_ent: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for acq in mod_snapshot["acquisitions"]:
                mod_acqs_by_ent[acq["entity_id"]].append(acq)

            members_list: list[dict[str, Any]] = []
            member_plans_std: dict[str, dict[str, Any]] = {}
            entity_field_overrides: dict[str, dict[str, tuple[str, Any]]] = {}
            entity_field_overrides_std: dict[str, dict[str, tuple[str, Any]]] = {}
            local_entities: list[dict[str, Any]] = []
            alias_removed: list[dict[str, Any]] = []
            alias_added: list[dict[str, Any]] = []
            stats_excluded: list[dict[str, Any]] = []
            stats_local: list[dict[str, Any]] = []
            dr_excluded: list[dict[str, Any]] = []
            dr_patches: list[dict[str, Any]] = []
            dr_overrides: dict[str, list[dict[str, Any]]] = defaultdict(list)
            dr_patch_row_stats: Counter[str] = Counter()
            acq_removed_ids: list[str] = []
            acq_linked: list[dict[str, Any]] = []
            acq_added: list[dict[str, Any]] = []
            acq_decisions: list[dict[str, Any]] = []
            acq_link_stats: Counter[str] = Counter()
            inherited_chunks: list[dict[str, Any]] = []
            local_chunks: list[dict[str, Any]] = []
            reused_vector_entries: list[dict[str, Any]] = []

            mode_counts: Counter[str] = Counter()
            physical_tier_counts: Counter[str] = Counter()
            field_override_counts: Counter[str] = Counter()
            desc_recipe_stats: Counter[str] = Counter()
            chunk_reuse_stats: Counter[str] = Counter()

            # 4a. Tombstones (explicitly removed original vanilla entities)
            for tomb in review.get("removed_tombstones") or ():
                orig_eid = str(tomb["original_entity_id"])
                tomb_id = str(tomb["tombstone_id"])
                # Record tombstone on tombstone_id (standard store) and block fallback if orig_eid not reused locally
                t_plan = {
                    "entity_id": tomb_id,
                    "base_entity_id": orig_eid,
                    "storage_mode": "tombstone",
                    "diff_status": "removed",
                    "mapping_status": "removed",
                    "reuse_reason": str(tomb.get("reason") or "reviewed_removed_tombstone"),
                    "source_refs": [],
                }
                members_list.append(t_plan)
                member_plans_std[tomb_id] = t_plan
                mode_counts["tombstone"] += 1

            # 4b. Evaluate every live Mod entity
            for ent in mod_snapshot["entities"]:
                eid = ent["entity_id"]
                rmeta = review_entities.get(eid) or {}
                m_status = str(rmeta.get("mapping_status") or "unknown")
                d_status = str(rmeta.get("diff_status") or "unknown")
                orig_eid = rmeta.get("original_entity_id")
                base_ent = base_maps["entities"].get(orig_eid) if orig_eid else None

                # Decide storage_mode strictly per DATASET-CONTRACT & Plan B rules
                if m_status in ("new", "replaced") or d_status in ("added", "replaced"):
                    smode = "local_full"
                    reason = "mod_added_or_reused_id_replacement"
                elif d_status in ("partial", "unknown") or m_status != "matched":
                    smode = "standalone_unverified"
                    if d_status == "partial":
                        reason = f"partial_comparison_unverified:{ent['entity_type']}"
                    else:
                        reason = f"unverified_or_unmapped_in_legacy_vanilla:{ent['entity_type']}"
                elif base_ent is None:
                    smode = "local_full"
                    reason = "deployed_vanilla_missing_entity"
                else:
                    # Matched and verified ('unchanged' or 'modified') with exact base_ent!
                    # Compute sparse field-level overrides relative to (base_ent + dataset field_defaults)
                    overrides: dict[str, tuple[str, Any]] = {}
                    eff_name_zh = ent["name_zh"]
                    for col in ENTITY_OVERLAY_FIELDS:
                        mv = ent[col]
                        if col == "is_dlc":
                            default_v = None
                        elif col == "identity_primary":
                            default_v = 1
                        elif col == "name_zh_normalized":
                            default_v = _sqlite_ascii_lower_trim(eff_name_zh)
                        else:
                            default_v = base_ent[col]

                        if mv == default_v:
                            continue
                        if mv is None and default_v is not None:
                            if col in ("name_en", "name_en_normalized"):
                                overrides[col] = (FIELD_OP_UNCOLLECTED, None)
                            else:
                                overrides[col] = (FIELD_OP_CLEAR, None)
                        elif col == "description" and isinstance(mv, str) and isinstance(base_ent.get("description"), str):
                            recipe = encode_verbatim_description_recipe(base_ent["description"], mv)
                            if recipe is not None:
                                overrides[col] = (FIELD_OP_SET, recipe)
                                rk_tag = f"{recipe['_ref']}:{'pure' if recipe.get('pure') == 1 else 'partial'}"
                                desc_recipe_stats[f"{d_status}:{rk_tag}"] += 1
                            else:
                                overrides[col] = (FIELD_OP_SET, mv)
                                desc_recipe_stats[f"{d_status}:literal"] += 1
                        else:
                            overrides[col] = (FIELD_OP_SET, mv)
                            if col == "description":
                                desc_recipe_stats[f"{d_status}:literal_no_base"] += 1

                    # Compare sub-records for transparent physical reporting (never hide local rows!)
                    mod_alias_set = set()
                    def _collect_alias(atype: str, text_val: str | None) -> None:
                        norm = _normalize_text(text_val)
                        if not text_val or not norm or (atype, norm) in mod_alias_set:
                            return
                        mod_alias_set.add((atype, norm))
                    _collect_alias("name_zh", ent["name_zh"])
                    _collect_alias("name_en", ent["name_en"])
                    for _r, aval in aliases_by_entity.get(eid, ()):
                        _collect_alias("alias", aval)
                    base_alias_set = base_maps["aliases_by_ent"].get(orig_eid, set())
                    has_alias_diff = mod_alias_set != base_alias_set

                    has_stat_diff = False
                    for ctx in ("shared", "pve", "pvp"):
                        mst = mod_stats_by_key.get((eid, ctx))
                        bst = base_maps["stats_by_key"].get((orig_eid, ctx))
                        if (mst is None) != (bst is None) or (mst is not None and _stat_value_sig(mst) != _stat_value_sig(bst)):
                            has_stat_diff = True
                            break

                    has_dr_diff = False
                    mod_dr_keys = [k for k in mod_dr_by_key if k[0] == eid]
                    base_dr_keys = [k for k in base_maps["dr_by_key"] if k[0] == orig_eid]
                    if len(mod_dr_keys) != len(base_dr_keys):
                        has_dr_diff = True
                    else:
                        for _, ctx, dk in mod_dr_keys:
                            bdr = base_maps["dr_by_key"].get((orig_eid, ctx, dk))
                            if bdr is None or _detail_record_value_sig(mod_dr_by_key[(eid, ctx, dk)]) != _detail_record_value_sig(bdr):
                                has_dr_diff = True
                                break

                    has_field_diff = bool(overrides)
                    is_pure_desc_ref_only = (
                        set(overrides.keys()) == {"description"}
                        and isinstance(overrides["description"][1], dict)
                        and int(overrides["description"][1].get("pure", 0)) == 1
                    )

                    if d_status == "unchanged" and not has_field_diff:
                        # TRUE physical zero-entity-patch inheritance (0 rows in ov_entity_patches!)
                        smode = "inherited_full"
                        if not (has_alias_diff or has_stat_diff or has_dr_diff):
                            reason = "verified_full_match_zero_entity_patch"
                        else:
                            reason = "verified_zero_entity_patch_with_subtable_deltas"
                        physical_tier_counts[f"{d_status}:inherited_full_zero_entity_patch"] += 1
                    else:
                        smode = "field_override"
                        if is_pure_desc_ref_only:
                            reason = (
                                "verbatim_base_text_ref_only"
                                if d_status == "unchanged"
                                else "modified_subrecords_verbatim_base_text_ref"
                            )
                            physical_tier_counts[f"{d_status}:verbatim_base_text_ref_only"] += 1
                        else:
                            reasons_parts = []
                            if has_field_diff:
                                reasons_parts.append(f"fields({','.join(sorted(overrides))})")
                            if has_alias_diff:
                                reasons_parts.append("aliases")
                            if has_stat_diff:
                                reasons_parts.append("stats")
                            if has_dr_diff:
                                reasons_parts.append("detail_records")
                            if d_status == "modified" and not reasons_parts:
                                reasons_parts.append("indirect_or_relation_modified")
                            reason = "sparse_override:" + "+".join(reasons_parts or ["metadata"])
                            physical_tier_counts[f"{d_status}:sparse_literal_field_override"] += 1
                        if overrides:
                            entity_field_overrides[eid] = overrides
                            for fname, (op, val) in overrides.items():
                                if op == FIELD_OP_SET and isinstance(val, dict) and "_ref" in val:
                                    tag = f"{val['_ref']}:{'pure' if int(val.get('pure', 0)) == 1 else 'partial'}"
                                    field_override_counts[f"{fname}:{op}:{tag}"] += 1
                                else:
                                    field_override_counts[f"{fname}:{op}"] += 1

                if smode in ("local_full", "standalone_unverified"):
                    physical_tier_counts[f"{d_status}:{smode}"] += 1

                plan = {
                    "entity_id": eid,
                    "base_entity_id": orig_eid if smode in ("inherited_full", "field_override") else None,
                    "storage_mode": smode,
                    "diff_status": d_status,
                    "mapping_status": m_status,
                    "reuse_reason": reason,
                    "source_refs": ent["source_refs"],
                }
                members_list.append(plan)
                mode_counts[smode] += 1

                # Offline standard store plan (bound to standard-base.sqlite3 which has all 8,155 vanilla rows)
                std_base_ent = std_base_entities.get(orig_eid) if orig_eid else None
                if m_status == "new" or d_status == "added":
                    std_smode = "local_full"
                    std_reason = reason
                elif d_status in ("partial", "unknown") or m_status != "matched" or std_base_ent is None:
                    std_smode = "standalone_unverified"
                    std_reason = reason
                else:
                    std_col_map = (
                        ("game_id", "game_id"), ("entity_type", "kind"), ("subcategory", "subtype"),
                        ("identity_id", "identity_id"), ("form_id", "form"), ("identity_primary", "primary_flag"),
                        ("is_dlc", "dlc"), ("description", "description"), ("verification_status", "verification"),
                    )
                    std_ov: dict[str, tuple[str, Any]] = {}
                    for ov_k, std_c in std_col_map:
                        mv, bv = ent[ov_k], std_base_ent[std_c]
                        if mv == bv:
                            continue
                        std_ov[ov_k] = (FIELD_OP_CLEAR, None) if (mv is None and bv is not None) else (FIELD_OP_SET, mv)
                    if std_ov:
                        entity_field_overrides_std[eid] = std_ov
                    std_smode = "inherited_full" if (d_status == "unchanged" and not std_ov and not aliases_by_entity.get(eid)) else "field_override"
                    std_reason = "standard_sparse_override" if std_smode == "field_override" else "verified_full_match_with_vanilla_1.17.1"
                member_plans_std[eid] = {
                    "entity_id": eid,
                    "base_entity_id": orig_eid if std_smode in ("inherited_full", "field_override") else None,
                    "storage_mode": std_smode,
                    "diff_status": d_status,
                    "mapping_status": m_status,
                    "reuse_reason": std_reason,
                }

                # Populate local entity / alias / stat / detail_record / acquisition deltas per storage_mode
                if smode in ("local_full", "standalone_unverified"):
                    local_entities.append(ent)
                    # Local aliases
                    seen_a: set[tuple[str, str]] = set()
                    def _push_local_alias(atype: str, tval: str | None) -> None:
                        norm = _normalize_text(tval)
                        if not tval or not norm or (atype, norm) in seen_a:
                            return
                        seen_a.add((atype, norm))
                        aid = "alias:" + sha256_text(f"{eid}|{atype}|{norm}")[:24]
                        alias_added.append({"alias_id": aid, "entity_id": eid, "alias": tval, "normalized_alias": norm, "alias_type": atype})
                    _push_local_alias("name_zh", ent["name_zh"])
                    _push_local_alias("name_en", ent["name_en"])
                    for _r, aval in aliases_by_entity.get(eid, ()):
                        _push_local_alias("alias", aval)
                    # Local stats
                    for ctx in ("shared", "pve", "pvp"):
                        if (eid, ctx) in mod_stats_by_key:
                            stats_local.append(mod_stats_by_key[(eid, ctx)])
                    # Local detail_records
                    for (me, ctx, dk), dr in mod_dr_by_key.items():
                        if me == eid:
                            dr_overrides[eid].append(dr)
                    # Local acquisitions (unverified/added/replaced entities stay strictly local, never inherit)
                    emitted_local_acq_ids: set[str] = set()
                    local_decision = "local_only" if smode == "local_full" else "unresolved"
                    for macq in mod_acqs_by_ent.get(eid, ()):
                        maid = str(macq["acquisition_id"])
                        if maid in emitted_local_acq_ids:
                            continue
                        emitted_local_acq_ids.add(maid)
                        acq_added.append(macq)
                        acq_link_stats[f"local_entity_{smode}:{macq['acquisition_type']}"] += 1
                        if overlay_format_version >= OVERLAY_FORMAT_VERSION_V2:
                            acq_decisions.append({
                                "route_key": _route_key_for_acquisition(macq),
                                "entity_id": eid,
                                "decision": local_decision,
                                "base_acquisition_id": None,
                                "mod_acquisition_id": maid,
                                "reason": f"local_entity_{smode}",
                                "evidence_json": json.dumps({"mapping_status": m_status, "diff_status": d_status}, ensure_ascii=False),
                            })
                else:
                    # inherited_full or field_override: store ONLY genuine deltas!
                    assert orig_eid is not None
                    # Alias deltas
                    base_a_set = base_maps["aliases_by_ent"].get(orig_eid, set())
                    mod_a_seen: set[tuple[str, str]] = set()
                    def _diff_alias(atype: str, tval: str | None) -> None:
                        norm = _normalize_text(tval)
                        if not tval or not norm or (atype, norm) in mod_a_seen:
                            return
                        mod_a_seen.add((atype, norm))
                        if (atype, norm) not in base_a_set:
                            aid = "alias:" + sha256_text(f"{eid}|{atype}|{norm}")[:24]
                            alias_added.append({"alias_id": aid, "entity_id": eid, "alias": tval, "normalized_alias": norm, "alias_type": atype})
                    _diff_alias("name_zh", ent["name_zh"])
                    _diff_alias("name_en", ent["name_en"])
                    for _r, aval in aliases_by_entity.get(eid, ()):
                        _diff_alias("alias", aval)
                    for atype, norm in sorted(base_a_set - mod_a_seen):
                        alias_removed.append({"entity_id": eid, "alias_type": atype, "normalized_alias": norm})

                    # Stats deltas
                    for ctx in ("shared", "pve", "pvp"):
                        mst = mod_stats_by_key.get((eid, ctx))
                        bst = base_maps["stats_by_key"].get((orig_eid, ctx))
                        if mst is None and bst is not None:
                            stats_excluded.append({"entity_id": eid, "context": ctx})
                        elif mst is not None and (bst is None or _stat_value_sig(mst) != _stat_value_sig(bst)):
                            if bst is not None:
                                stats_excluded.append({"entity_id": eid, "context": ctx})
                            stats_local.append(mst)

                    # Detail records deltas (row-level sparse equipment patching against deployed vanilla!)
                    mod_ent_drs = {(ctx, dk): mod_dr_by_key[(eid, ctx, dk)] for (me, ctx, dk) in mod_dr_by_key if me == eid}
                    base_ent_drs = {(ctx, dk): base_maps["dr_by_key"][(orig_eid, ctx, dk)] for (be, ctx, dk) in base_maps["dr_by_key"] if be == orig_eid}
                    for (ctx, dk), bdr in sorted(base_ent_drs.items()):
                        mdr = mod_ent_drs.get((ctx, dk))
                        if mdr is None:
                            dr_excluded.append({"entity_id": eid, "context": ctx, "detail_kind": dk})
                        elif _detail_record_value_sig(mdr) != _detail_record_value_sig(bdr):
                            patch_res = _build_equipment_row_patch(mdr.get("computed"), bdr.get("computed"))
                            if patch_res is not None:
                                cmeta, rov, rrm, inh_c, ov_c, rm_c = patch_res
                                dr_patches.append({
                                    "detail_record_id": mdr["detail_record_id"],
                                    "entity_id": eid,
                                    "detail_kind": mdr["detail_kind"],
                                    "game_version": mdr["game_version"],
                                    "context": mdr["context"],
                                    "upgrade_level": mdr.get("upgrade_level"),
                                    "affinity": mdr.get("affinity"),
                                    "base_entity_id": orig_eid,
                                    "base": mdr["base"],
                                    "multipliers": mdr["multipliers"],
                                    "scaling": mdr["scaling"],
                                    "computed_meta": cmeta,
                                    "row_overrides": rov,
                                    "row_removed": rrm,
                                    "inherited_row_count": inh_c,
                                    "overridden_row_count": ov_c,
                                    "removed_row_count": rm_c,
                                    "effects": mdr["effects"],
                                    "source_refs": mdr["source_refs"],
                                })
                                dr_patch_row_stats["patched_records"] += 1
                                dr_patch_row_stats["inherited_rows"] += inh_c
                                dr_patch_row_stats["overridden_rows"] += ov_c
                                dr_patch_row_stats["removed_rows"] += rm_c
                            else:
                                dr_overrides[eid].append(mdr)
                    for (ctx, dk), mdr in sorted(mod_ent_drs.items()):
                        if (ctx, dk) not in base_ent_drs:
                            dr_overrides[eid].append(mdr)

                    # Acquisitions deltas: separate business keys from source locators!
                    base_ent_acqs = list(base_maps["acq_by_ent"].get(orig_eid, ()))
                    b_by_biz = {
                        (b["acquisition_type"], b["local_param_row_id"], b["source_record_id"]): b
                        for b in base_ent_acqs
                    }
                    matched_b_acq_ids: set[str] = set()
                    emitted_mod_acq_ids: set[str] = set()
                    mod_ent_id_set = mod_ents_by_id.keys()
                    for macq in mod_acqs_by_ent.get(eid, ()):
                        maid = str(macq["acquisition_id"])
                        if maid in emitted_mod_acq_ids:
                            continue
                        emitted_mod_acq_ids.add(maid)
                        bk = (macq["acquisition_type"], macq["local_param_row_id"], macq["source_record_id"])
                        bacq = b_by_biz.get(bk)
                        if bacq is not None and _acq_value_sig(macq) == _acq_value_sig({**bacq, "entity_id": eid}):
                            matched_b_acq_ids.add(bacq["acquisition_id"])
                            acq_link_stats["inherited_verbatim"] += 1
                            if overlay_format_version >= OVERLAY_FORMAT_VERSION_V2:
                                acq_decisions.append({
                                    "route_key": _route_key_for_acquisition(macq),
                                    "entity_id": eid,
                                    "decision": "inherit",
                                    "base_acquisition_id": bacq["acquisition_id"],
                                    "mod_acquisition_id": maid,
                                    "reason": "inherited_verbatim",
                                    "evidence_json": "{}",
                                })
                            continue
                        if overlay_format_version >= OVERLAY_FORMAT_VERSION_V2:
                            link_rec, dec, link_reason = _plan_acquisition_v2(
                                macq,
                                base_ent_acqs,
                                mod_entity_ids=mod_ent_id_set,
                                entity_relation="same_entity",
                            )
                            acq_decisions.append(dec)
                        else:
                            link_rec, link_reason = _plan_acquisition_link(macq, base_ent_acqs)
                        acq_link_stats[link_reason] += 1
                        if link_rec is not None:
                            acq_linked.append(link_rec)
                        else:
                            acq_added.append(macq)
                    for bacq in base_ent_acqs:
                        if bacq["acquisition_id"] not in matched_b_acq_ids:
                            acq_removed_ids.append(bacq["acquisition_id"])

                # 4c. Chunks & Vectors (primary entities only!)
                if ent["identity_primary"] == 1:
                    title, text = _build_chunk_text(
                        ent,
                        aliases_by_entity,
                        default_skill_map,
                        stats_by_ent,
                        mod_snapshot.get("mechanic_search_texts"),
                    )
                    doc_text = protocol.document_text({"title": title, "text": text})
                    doc_text_sha = sha256_text(doc_text)
                    doc_ws_norm_sha = sha256_text(" ".join(doc_text.split()))
                    b_hash_entry = base_text_hashes.get(orig_eid) if (smode in ("inherited_full", "field_override") and orig_eid) else None
                    b_chunk_row = base_maps["chunks_by_ent"].get(orig_eid) if (smode in ("inherited_full", "field_override") and orig_eid) else None

                    is_dlc_val = ent["is_dlc"]
                    scopes = ["dlc"] if is_dlc_val is True or is_dlc_val == 1 else (["base"] if is_dlc_val is False or is_dlc_val == 0 else ["unknown"])
                    rec_payload: dict[str, Any] = {
                        "entity_id": eid,
                        "entity_type": ent["entity_type"],
                        "content_scopes": scopes,
                        "stat_contexts": ["shared"],
                    }
                    if is_dlc_val is not None:
                        rec_payload["is_dlc"] = bool(is_dlc_val)

                    if (
                        b_hash_entry is not None
                        and b_chunk_row is not None
                        and b_hash_entry["text_sha256"] == doc_text_sha
                        and str(b_chunk_row["title"]) == title
                        and str(b_chunk_row["text"]) == text
                    ):
                        # VERIFIED IDENTICAL CHUNK TEXT -> zero text duplication & zero vector re-encoding!
                        doc_id = f"{DATASET_ID}:entry:{eid}"
                        ch_id = str(b_chunk_row["chunk_id"])
                        ev_id = str(b_chunk_row["evidence_id"])
                        inherited_chunks.append({
                            "base_chunk_id": ch_id,
                            "chunk_id": ch_id,
                            "evidence_id": ev_id,
                            "entity_id": eid,
                            "category_override": "重回巅峰词条",
                            "document_ids": [doc_id],
                            "document_spans": [{"document_id": doc_id, "document_sequence": 0, "start": 0, "end": len(text)}],
                            "entity_ids": [eid],
                            "game_version_override": release_version,
                            "data_version_override": f"overlay:{bm_sha[:16]}",
                            "is_dlc_override": ent["is_dlc"],
                            "source_refs": ent["source_refs"],
                        })
                        reused_vector_entries.append({
                            "base_index": int(b_hash_entry["base_index"]),
                            "base_chunk_id": str(b_hash_entry["base_chunk_id"]),
                            "chunk_id": ch_id,
                            "evidence_id": ev_id,
                            "entity_id": eid,
                            "text_sha256": doc_text_sha,
                            "payload": {
                                "chunk_id": ch_id,
                                "evidence_id": ev_id,
                                "publicly_releasable": False,
                                "entity_records": [rec_payload],
                            },
                        })
                        chunk_reuse_stats[f"reused_chunk_and_vector:{smode}"] += 1
                        vector_reuse_by_mode[f"reused:{smode}"] += 1
                    else:
                        ch_hash = sha256_text(f"{eid}|{text}")
                        ch_id = f"chunk:{ch_hash[:32]}"
                        ev_id = f"evidence:{ch_hash[:32]}"
                        local_chunks.append({
                            "chunk_id": ch_id,
                            "evidence_id": ev_id,
                            "entity_id": eid,
                            "entity_type": ent["entity_type"],
                            "title": title,
                            "text": text,
                            "is_dlc": ent["is_dlc"],
                            "source_refs": ent["source_refs"],
                        })
                        chunk_reuse_stats[f"local_chunk:{smode}"] += 1
                        # Even when chunk text stays local (e.g. standalone_unverified partial/unknown),
                        # if the exact model+protocol input text SHA-256 already exists in shared base
                        # vectors, reuse that verified embedding without redundant re-encoding!
                        exact_vec_base = base_text_hashes.get(orig_eid or eid)
                        if exact_vec_base is None or exact_vec_base["text_sha256"] != doc_text_sha:
                            exact_vec_base = base_vec_by_text_sha.get(doc_text_sha)
                        if exact_vec_base is not None and exact_vec_base["text_sha256"] == doc_text_sha:
                            reused_vector_entries.append({
                                "base_index": int(exact_vec_base["base_index"]),
                                "base_chunk_id": str(exact_vec_base["base_chunk_id"]),
                                "chunk_id": ch_id,
                                "evidence_id": ev_id,
                                "entity_id": eid,
                                "text_sha256": doc_text_sha,
                                "payload": {
                                    "chunk_id": ch_id,
                                    "evidence_id": ev_id,
                                    "publicly_releasable": False,
                                    "entity_records": [rec_payload],
                                },
                            })
                            vector_reuse_by_mode[f"reused_by_text_sha:{smode}"] += 1
                            vector_input_intersection[f"{d_status}:exact_sha256_reused"] += 1
                        else:
                            delta_vector_chunk_ids.add(ch_id)
                            vector_reuse_by_mode[f"delta_encoded:{smode}"] += 1
                            if doc_ws_norm_sha in base_ws_norm_shas:
                                vector_input_intersection[f"{d_status}:ws_norm_only_kept_local"] += 1
                            elif orig_eid and orig_eid in base_maps["chunks_by_ent"]:
                                has_stat_lines = ("\n重量 " in text or "\n专注值消耗 " in text or "\n默认战技：" in text)
                                has_en_line = bool(ent.get("name_en")) and ent.get("name_en") != title
                                if has_en_line and has_stat_lines:
                                    vector_input_intersection[f"{d_status}:schema_diff_bilingual_stats_and_desc_order"] += 1
                                elif has_en_line:
                                    vector_input_intersection[f"{d_status}:schema_diff_bilingual_and_desc_order"] += 1
                                elif has_stat_lines:
                                    vector_input_intersection[f"{d_status}:schema_diff_stats_and_desc_order"] += 1
                                else:
                                    vector_input_intersection[f"{d_status}:desc_or_alias_diff_only"] += 1
                            else:
                                vector_input_intersection[f"{d_status}:no_base_chunk_for_entity"] += 1

            # 4d. WSR, Recipes, Recipe Ingredients & Drops deltas
            inh_eids = {m["entity_id"] for m in members_list if m["storage_mode"] in ("inherited_full", "field_override")}
            inh_or_part_eids = {m["entity_id"] for m in members_list if m["storage_mode"] in ("inherited_full", "field_override", "standalone_unverified")}

            mod_wsr_by_key = {(w["weapon_entity_id"], w["skill_entity_id"], w["binding_kind"]): w for w in mod_snapshot["wsr_rows"]}
            wsr_removed = []
            for k, bw in sorted(base_maps["wsr_by_key"].items()):
                if k[0] in inh_eids and k[1] in inh_or_part_eids:
                    mw = mod_wsr_by_key.get(k)
                    if mw is None or _wsr_value_sig(mw) != _wsr_value_sig(bw):
                        wsr_removed.append({"weapon_entity_id": k[0], "skill_entity_id": k[1], "binding_kind": k[2]})
            wsr_added = [
                mw for k, mw in sorted(mod_wsr_by_key.items())
                if not (k[0] in inh_eids and k[1] in inh_or_part_eids and k in base_maps["wsr_by_key"] and _wsr_value_sig(mw) == _wsr_value_sig(base_maps["wsr_by_key"][k]))
            ]

            mod_rec_by_id = {r["recipe_id"]: r for r in mod_snapshot["recipes"]}
            rec_removed_ids = [
                rid for rid, br in sorted(base_maps["recipes_by_id"].items())
                if br["output_entity_id"] in inh_eids and (rid not in mod_rec_by_id or _recipe_value_sig(mod_rec_by_id[rid]) != _recipe_value_sig(br))
            ]
            rec_added = [
                mr for rid, mr in sorted(mod_rec_by_id.items())
                if not (mr["output_entity_id"] in inh_eids and rid in base_maps["recipes_by_id"] and _recipe_value_sig(mr) == _recipe_value_sig(base_maps["recipes_by_id"][rid]))
            ]

            mod_ing_by_key = {(i["recipe_id"], i["source_entity_id"]): i for i in mod_snapshot["recipe_ingredients"]}
            ing_removed_ids = [
                bi["relation_id"] for k, bi in sorted(base_maps["ings_by_key"].items())
                if bi["source_entity_id"] in inh_eids and bi["target_entity_id"] in inh_eids
                and (k not in mod_ing_by_key or _ingredient_value_sig(mod_ing_by_key[k]) != _ingredient_value_sig(bi))
            ]
            ing_added = [
                mi for k, mi in sorted(mod_ing_by_key.items())
                if not (mi["source_entity_id"] in inh_eids and mi["target_entity_id"] in inh_eids and k in base_maps["ings_by_key"] and _ingredient_value_sig(mi) == _ingredient_value_sig(base_maps["ings_by_key"][k]))
            ]

            mod_drop_by_key = {(d["creature_entity_id"], d["item_entity_id"]): d for d in mod_snapshot["drops"]}
            drop_removed = [
                {"creature_entity_id": k[0], "item_entity_id": k[1]}
                for k, bd in sorted(base_maps["drops_by_key"].items())
                if k[0] in inh_or_part_eids and k[1] in inh_eids
                and (k not in mod_drop_by_key or _drop_value_sig(mod_drop_by_key[k]) != _drop_value_sig(bd))
            ]
            drop_added = [
                md for k, md in sorted(mod_drop_by_key.items())
                if not (k[0] in inh_or_part_eids and k[1] in inh_eids and k in base_maps["drops_by_key"] and _drop_value_sig(md) == _drop_value_sig(base_maps["drops_by_key"][k]))
            ]

            overlay_spec = {
                "dataset_id": DATASET_ID,
                "release_version": release_version,
                "mode": "standard",
                "overlay_format_version": overlay_format_version,
                "rules_version": OVERLAY_BUILDER_RULES_VERSION,
                "base_release": base_rel.model_dump(),
                "field_defaults": field_defaults,
                "members": members_list,
                "entity_field_overrides": entity_field_overrides,
                "local_entities": local_entities,
                "alias_deltas": {"removed": alias_removed, "added": alias_added},
                "stats_deltas": {"excluded": stats_excluded, "local": stats_local},
                "acquisition_deltas": {
                    "removed_ids": acq_removed_ids,
                    "linked": acq_linked,
                    "added": acq_added,
                    "decisions": acq_decisions,
                },
                "wsr_deltas": {"removed": wsr_removed, "added": wsr_added},
                "drop_deltas": {"removed": drop_removed, "added": drop_added},
                "detail_record_excluded": dr_excluded,
                "detail_record_patches": dr_patches,
                "detail_record_overrides": dict(dr_overrides),
                "recipe_deltas": {
                    "removed_recipe_ids": rec_removed_ids,
                    "added_recipes": rec_added,
                    "removed_ingredient_ids": ing_removed_ids,
                    "added_ingredients": ing_added,
                },
                "inherited_chunks": inherited_chunks,
                "local_chunks": local_chunks,
                "enrichments": mod_snapshot["enrichments"],
            }

            # Changes in verified routes can leave the manual and source release unchanged.
            build_salt = sha256_text(canonical_json({
                "caller": extra_build_salt,
                "manual": _mech_sha,
                "routes": overlay_spec["acquisition_deltas"],
            }))
            rag_pointer = build_overlay_runtime_db(
                output_root=output_dir / "rag",
                base_db_path=base_rag_path,
                base_build_id=bm["files"]["rag_base"]["build_id"],
                base_db_sha256=bm["files"]["rag_base"]["sha256"],
                schema_version=1,
                spec=overlay_spec,
                baseline_manifest_path=bm_path,
                baseline_manifest_sha256=bm_sha,
                extra_build_salt=build_salt,
            )
            detail_pointer = build_overlay_runtime_db(
                output_root=output_dir / "detail",
                base_db_path=base_det_path,
                base_build_id=bm["files"]["detail_base"]["build_id"],
                base_db_sha256=bm["files"]["detail_base"]["sha256"],
                schema_version=2,
                spec=overlay_spec,
                baseline_manifest_path=bm_path,
                baseline_manifest_sha256=bm_sha,
                rag_manifest_path=output_dir / "rag/current-manifest.json",
                extra_build_salt=build_salt,
            )
            print(f"[overlay-build] sparse RAG & Detail DBs built in {perf_counter()-t0:.1f}s", flush=True)

            # 6. Build sparse standard.sqlite3 (NO vanilla copy!) bound to exact rag & detail SHA-256
            std_deltas = _compute_standard_deltas(
                staging_db=sdb,
                base_std_path=base_std_path,
                mod_rel_key=mod_rel_key,
                base_rel_key=base_rel_key,
                member_plans=member_plans_std,
            )
            std_info = build_overlay_standard_db(
                output_path=output_dir / "standard.sqlite3",
                base_standard_path=base_std_path,
                base_release_id=base_rel_key,
                base_release=base_rel.model_dump(),
                mod_release_id=mod_rel_key,
                mod_release=mod_rel.model_dump(),
                rag_hash=rag_pointer["database_sha256"],
                detail_hash=detail_pointer["database_sha256"],
                mode="standard",
                rules_version=OVERLAY_BUILDER_RULES_VERSION,
                baseline_manifest_sha256=bm_sha,
                staging_db=sdb,
                member_plans=member_plans_std,
                entity_field_overrides=entity_field_overrides_std,
                delta_tables=std_deltas,
            )
            pub = mod_writer.bind(rag_pointer["database_sha256"], detail_pointer["database_sha256"])
            print(f"[overlay-build] sparse standard.sqlite3 built in {perf_counter()-t0:.1f}s", flush=True)

    # Staging temp directory is now GONE! Everything below proves zero dependency on staging!
    (output_dir / "publication.json").write_text(
        json.dumps(pub.model_dump(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # 7. Prepare sparse overlay serving projections, fuzzy overlay, structured overlay & catalog!
    fuzzy_cfg = FuzzySearchConfig.from_toml(PROJECT_ROOT / "config/rag/fuzzy.toml")
    with (
        ReadOnlyRepository.open_current(base_rag_root) as base_rag_repo,
        ReadOnlyRepository.open_current(output_dir / "rag") as mod_rag_repo,
        DetailReadOnlyRepository.open_current(output_dir / "detail") as mod_det_repo,
    ):
        prepare_overlay_reads(mod_rag_repo, base_serving_path=base_srv_rag, detail=False)
        prepare_overlay_fuzzy_index(mod_rag_repo, fuzzy_cfg, base_repository=base_rag_repo, base_bin_path=base_fuzzy_bin)
        StructuredRetriever(mod_rag_repo, use_prepared=False).write_overlay_projection(base_projection_path=base_structured)

        prepare_overlay_reads(mod_det_repo, base_serving_path=base_srv_det, detail=True)
        cat_svc = CatalogService(mod_det_repo, use_prepared=False)
        try:
            cat_svc.write_projection()
        finally:
            cat_svc.close()
    print(f"[overlay-build] sparse serving/fuzzy/structured/catalog projections built in {perf_counter()-t0:.1f}s", flush=True)

    # 8. Build vector index: reuse verified base vectors when exact text hashes exist;
    #    otherwise build compact standalone Mod vectors directly (ZERO duplicate baseline vector copy!).
    vector_info: dict[str, Any] | None = None
    if build_vectors:
        settings = read_json(vector_path("eldenring"))
        candidate = EmbeddingCandidate.from_mapping(settings["candidate"])
        protocol = EmbeddingProtocol.from_mapping(settings["protocol"])
        runtime = Path(settings["selection"]["runtime_manifest_path"])
        if not runtime.is_absolute():
            runtime = (PROJECT_ROOT / runtime).resolve()

        with ReadOnlyRepository.open_current(output_dir / "rag") as mod_rag_repo:
            vec_dir = mod_rag_repo.database_path.parent / "hybrid"
            if reused_vector_entries and base_vec_manifest is not None and base_vec_manifest.is_file():
                all_chunks = [c for c in mod_rag_repo.iter_chunks() if c["chunk_id"] in delta_vector_chunk_ids]
                all_chunks.sort(key=lambda c: c["chunk_id"])
                delta_matrix = _encode_delta_vectors(all_chunks, settings)
                delta_eids = {eid for c in all_chunks for eid in (c.get("entity_ids") or ())}
                delta_entities = mod_rag_repo.get_entities_many(delta_eids)
                vec_manifest = build_overlay_numpy_vector_index(
                    base_manifest_path=base_vec_manifest,
                    output_dir=vec_dir,
                    plan_id=release_version,
                    build_id=mod_rag_repo.build_id,
                    database_sha256=mod_rag_repo.manifest["database_sha256"],
                    chunk_schema_sha256=settings["chunk_schema_sha256"],
                    candidate=candidate,
                    protocol=protocol,
                    query_instruction_mode="plain",
                    vector_top_k=200,
                    reused_entries=reused_vector_entries,
                    delta_chunks=all_chunks,
                    delta_vectors=delta_matrix,
                    delta_entities=delta_entities,
                    delta_stats_by_entity={eid: ["shared"] for eid in delta_entities},
                    selection={"dataset_id": DATASET_ID, "runtime_manifest_path": str(runtime)},
                )
                vector_info = {
                    "backend": vec_manifest["backend"],
                    "reused_count": vec_manifest["reused_count"],
                    "delta_count": vec_manifest["delta_count"],
                    "point_count": vec_manifest["point_count"],
                    "vector_manifest_path": (vec_dir / "vector-manifest.json").as_posix(),
                }
            else:
                all_chunks = sorted(mod_rag_repo.iter_chunks(), key=lambda c: c["chunk_id"])
                full_matrix = _encode_delta_vectors(all_chunks, settings)
                all_entities = {e["entity_id"]: e for e in mod_rag_repo.iter_entities()}
                vec_manifest = P22NumpyVectorIndexBuilder(
                    vectors_path=vec_dir / "vectors.npy",
                    sidecar_path=vec_dir / "sidecar.json",
                    manifest_path=vec_dir / "vector-manifest.json",
                    plan_id=release_version,
                    build_id=mod_rag_repo.build_id,
                    chunk_schema_sha256=settings["chunk_schema_sha256"],
                    candidate=candidate,
                    protocol=protocol,
                    query_instruction_mode="plain",
                    vector_top_k=200,
                    database_sha256=mod_rag_repo.manifest["database_sha256"],
                    selection={"dataset_id": DATASET_ID, "runtime_manifest_path": str(runtime)},
                ).build(
                    all_chunks,
                    full_matrix,
                    entities=all_entities,
                    stats_by_entity={eid: ["shared"] for eid in all_entities},
                )
                vector_info = {
                    "backend": "numpy_mmap_sidecar",
                    "reused_count": 0,
                    "delta_count": len(all_chunks),
                    "point_count": len(all_chunks),
                    "note": "Deployed vanilla uses split 20,075-chunk schema; THT single-entity chunks are encoded once directly without duplicating a baseline vector file.",
                    "vector_manifest_path": (vec_dir / "vector-manifest.json").as_posix(),
                }
        print(
            f"[overlay-build] vectors built in {perf_counter()-t0:.1f}s "
            f"(backend={vector_info['backend']}, reused={vector_info['reused_count']}, encoded={vector_info['delta_count']})",
            flush=True,
        )

    # 9. Build 14 mod-native WebP icons (bound to exact overlay rag_build_id, zero vanilla atlas borrowing)
    image_report = None
    if build_images:
        img_cmd = [
            "uv", "run", "--with", "pillow", "python",
            str(PROJECT_ROOT / "scripts/prepare_tht_images.py"),
            "--standard-store", str(output_dir / "standard.sqlite3"),
            "--rag-manifest", str(output_dir / "rag/current-manifest.json"),
            "--detail-manifest", str(output_dir / "detail/current-manifest.json"),
            "--standard-params", str(decoded_std / "regulation-bin"),
            "--vanilla-params", str(vanilla_param_dir),
            "--solo-dds", str(solo_dds_dir),
            "--output", str(output_dir / "images"),
            "--release-version", release_version,
        ]
        proc = subprocess.run(img_cmd, check=True, capture_output=True, text=True)
        image_report = json.loads(proc.stdout.strip().splitlines()[-1])
        print(f"[overlay-build] image pack generated in {perf_counter()-t0:.1f}s", flush=True)

    # 10. Write verifiable overlay-manifest.json & build-summary.json
    overlay_manifest = {
        "schema_version": 1,
        "overlay_format_version": overlay_format_version,
        "rules_version": OVERLAY_BUILDER_RULES_VERSION,
        "diff_rules_version": DIFF_RULES_VERSION,
        "game": "eldenring",
        "dataset": DATASET_ID,
        "mode": "standard",
        "release": release_version,
        "baseline": {
            "release": base_rel.model_dump(),
            "baseline_manifest_path": bm_path.as_posix(),
            "baseline_manifest_sha256": bm_sha,
            "standard_base_sha256": bm["files"]["standard_base"]["sha256"],
            "rag_base_build_id": bm["files"]["rag_base"]["build_id"],
            "rag_base_sha256": bm["files"]["rag_base"]["sha256"],
            "detail_base_build_id": bm["files"]["detail_base"]["build_id"],
            "detail_base_sha256": bm["files"]["detail_base"]["sha256"],
        },
        "artifacts": {
            "standard_sqlite_sha256": std_info["standard_sha256"],
            "rag_build_id": rag_pointer["active_build_id"],
            "rag_database_sha256": rag_pointer["database_sha256"],
            "detail_build_id": detail_pointer["active_build_id"],
            "detail_database_sha256": detail_pointer["database_sha256"],
            "review_manifest_sha256": sha256_file(review_path),
            "vector_manifest_sha256": sha256_file(Path(vector_info["vector_manifest_path"])) if vector_info else None,
        },
        "storage_mode_counts": dict(sorted(mode_counts.items())),
        "physical_tier_counts": dict(sorted(physical_tier_counts.items())),
        "field_defaults": field_defaults,
        "field_override_counts": dict(sorted(field_override_counts.items())),
        "description_recipe_stats": dict(sorted(desc_recipe_stats.items())),
        "acquisition_link_stats": dict(sorted(acq_link_stats.items())),
        "chunk_reuse_stats": dict(sorted(chunk_reuse_stats.items())),
        "vector_reuse_by_mode": dict(sorted(vector_reuse_by_mode.items())),
        "vector_input_intersection": dict(sorted(vector_input_intersection.items())),
        "base_vector_verification": base_vec_diag,
        "delta_counts": {
            "local_entities": len(local_entities),
            "patched_entities": len(entity_field_overrides),
            "alias_added": len(alias_added),
            "alias_removed": len(alias_removed),
            "stats_local": len(stats_local),
            "stats_excluded": len(stats_excluded),
            "detail_records_patched": len(dr_patches),
            "detail_records_patch_rows": dict(dr_patch_row_stats),
            "detail_records_local": sum(len(v) for v in dr_overrides.values()),
            "detail_records_excluded": len(dr_excluded),
            "acquisitions_linked": len(acq_linked),
            "acquisitions_added": len(acq_added),
            "acquisitions_removed": len(acq_removed_ids),
            "wsr_added": len(wsr_added),
            "wsr_removed": len(wsr_removed),
            "recipes_added": len(rec_added),
            "recipes_removed": len(rec_removed_ids),
            "drops_added": len(drop_added),
            "drops_removed": len(drop_removed),
        },
    }
    (output_dir / "overlay-manifest.json").write_text(
        json.dumps(overlay_manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    summary = {
        "status": "ok",
        "dataset_id": DATASET_ID,
        "release_version": release_version,
        "output_dir": output_dir.as_posix(),
        "publication": pub.model_dump(),
        "overlay_manifest": overlay_manifest,
        "rag": rag_pointer,
        "detail": detail_pointer,
        "vectors": vector_info,
        "images": image_report,
        "elapsed_seconds": round(perf_counter() - t0, 2),
    }
    (output_dir / "build-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary

"""Shared-baseline + sparse field-level overlay storage engine (Plan B).

Supports read-only SQLite ATTACH + TEMP VIEW composition for:
- Runtime RAG databases (schema_version=1)
- Runtime Detail databases (schema_version=2)
- Canonical offline standard knowledge stores (overlay format)

Design invariants:
- Never copies baseline full payloads into a Mod database.
- Distinguishes 6 explicit field states: inherit (omitted), set (including 0 / "" / []),
  clear (explicit NULL blocking baseline resurrection), uncollected, absent, removed/tombstone.
- Enforces exact binding on game, mode, release, build_id, baseline manifest SHA-256,
  and base database SHA-256. Never falls back to an approximate baseline version.
"""
from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import sqlite3
import tempfile
import threading
from typing import Any

from elden_rag.storage.repository import RepositoryVersionError


class OverlayBaselineError(RepositoryVersionError):
    """Raised when an overlay's exact baseline binding is missing or mismatched."""


OVERLAY_FORMAT_VERSION = 1
OVERLAY_FORMAT_VERSION_V2 = 2
SUPPORTED_OVERLAY_FORMAT_VERSIONS = frozenset({OVERLAY_FORMAT_VERSION, OVERLAY_FORMAT_VERSION_V2})

FIELD_OP_SET = "set"
FIELD_OP_CLEAR = "clear"
FIELD_OP_UNCOLLECTED = "uncollected"
FIELD_OP_ABSENT = "absent"
FIELD_OP_REMOVED = "removed"

VALID_FIELD_OPS = frozenset({
    FIELD_OP_SET,
    FIELD_OP_CLEAR,
    FIELD_OP_UNCOLLECTED,
    FIELD_OP_ABSENT,
    FIELD_OP_REMOVED,
})
CLEARING_FIELD_OPS = frozenset({
    FIELD_OP_CLEAR,
    FIELD_OP_UNCOLLECTED,
    FIELD_OP_ABSENT,
    FIELD_OP_REMOVED,
})

VALID_STORAGE_MODES = frozenset({
    "inherited_full",
    "field_override",
    "local_full",
    "standalone_unverified",
    "tombstone",
})

ENTITY_OVERLAY_FIELDS: tuple[str, ...] = (
    "game_id",
    "entity_type",
    "subcategory",
    "name_zh",
    "name_en",
    "name_zh_normalized",
    "name_en_normalized",
    "identity_id",
    "form_id",
    "identity_primary",
    "is_dlc",
    "description",
    "verification_status",
)

_SAFE_BUILD_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def file_identity(path: Path) -> tuple[int, int, int, int]:
    """Return physical file identity (dev, ino, size, mtime_ns) for strict cache binding."""
    st = os.stat(path)
    return (int(st.st_dev), int(st.st_ino), int(st.st_size), int(st.st_mtime_ns))


class OverlayMountContext:
    """Mount-scoped, thread-safe read-only resource & verification coordinator.

    Strictly scoped to a single service mount (`with OverlayMountContext() as ctx:`).
    NEVER persists across restarts, reloads, or separate `create_app` calls.
    Every cached file digest is bound to `(resolved_path, st_dev, st_ino, st_size, st_mtime_ns)`
    so any same-path replacement or in-place tampering forces immediate re-verification.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._closed = False
        # (resolved_path_str, dev, ino, size, mtime_ns) -> sha256 hex
        self._verified_digests: dict[tuple[str, int, int, int, int], str] = {}
        # list of (store, manifest_path_str, manifest_sha256, vectors_path_str, vectors_identity)
        self._vector_stores: list[tuple[Any, str, str, str, tuple[int, int, int, int]]] = []
        # list of (retriever, prepared_path_str, prepared_sha256, prepared_identity)
        self._structured_retrievers: list[tuple[Any, str, str, tuple[int, int, int, int]]] = []

    def __enter__(self) -> "OverlayMountContext":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def close(self) -> None:
        """Drop all references immediately when mount finishes (or fails)."""
        with self._lock:
            self._closed = True
            self._verified_digests.clear()
            self._vector_stores.clear()
            self._structured_retrievers.clear()

    def register_verified_file(
        self, path: Path, digest_sha256: str, verified_identity: tuple[int, int, int, int] | None
    ) -> None:
        if verified_identity is None:
            return
        resolved = path.resolve()
        if not resolved.is_file() or file_identity(resolved) != verified_identity:
            return
        with self._lock:
            if not self._closed:
                self._verified_digests[(resolved.as_posix(), *verified_identity)] = str(digest_sha256)

    def verified_file_sha256(self, path: Path) -> str:
        """Compute or reuse this mount's SHA-256 bound strictly to physical file identity."""
        resolved = path.resolve()
        ident = file_identity(resolved)
        key = (resolved.as_posix(), *ident)
        with self._lock:
            if not self._closed:
                hit = self._verified_digests.get(key)
                if hit is not None:
                    return hit
        digest = sha256_file(resolved)
        # Re-check stat after hashing to detect concurrent replacement during read
        ident_after = file_identity(resolved)
        if ident_after != ident:
            raise OverlayBaselineError(f"file modified during verification: {resolved}")
        with self._lock:
            if not self._closed:
                self._verified_digests[key] = digest
        return digest

    def register_vector_store(self, store: Any) -> None:
        """Register an already-verified read-only NumpyVectorStore for this mount only."""
        manifest_path = getattr(store, "manifest_path", None)
        vectors_path = getattr(store, "vectors_path", None)
        if manifest_path is None or vectors_path is None:
            return
        m_resolved = Path(manifest_path).resolve()
        v_resolved = Path(vectors_path).resolve()
        if not m_resolved.is_file() or not v_resolved.is_file():
            return
        verified = getattr(store, "verified_file_identities", None)
        if verified is None:
            return
        m_ident, v_ident = verified
        if file_identity(m_resolved) != m_ident or file_identity(v_resolved) != v_ident:
            return
        m_sha = self.verified_file_sha256(m_resolved)
        if file_identity(m_resolved) != m_ident:
            return
        with self._lock:
            if not self._closed:
                self._vector_stores.append(
                    (store, m_resolved.as_posix(), m_sha, v_resolved.as_posix(), v_ident)
                )

    def find_shared_vector_store(
        self,
        *,
        base_manifest_path: Path,
        base_manifest_sha256: str,
        base_vectors_path: Path,
        expected_build_id: str,
        expected_vectors_sha256: str,
        expected_candidate: Mapping[str, Any],
        expected_protocol: Mapping[str, Any],
    ) -> tuple[Any, bool] | None:
        """Find a verified read-only NumpyVectorStore registered in THIS mount.

        Returns `(store, same_physical_vectors_file)` or `None`.
        `same_physical_vectors_file=True` ONLY when `base_vectors_path` has identical
        `(st_dev, st_ino, st_size, st_mtime_ns)` to the already-verified store's vectors file.
        """
        v_resolved = base_vectors_path.resolve()
        if not v_resolved.is_file():
            return None
        target_v_ident = file_identity(v_resolved)
        with self._lock:
            if self._closed:
                return None
            candidates = list(self._vector_stores)

        fallback_match: Any | None = None
        for store, _m_path, m_sha, _v_path, v_ident in candidates:
            if getattr(store, "vectors", None) is None:
                continue
            if str(getattr(store, "build_id", "")) != expected_build_id:
                continue
            s_manifest = getattr(store, "manifest", {}) or {}
            if str(s_manifest.get("vectors_sha256") or "") != expected_vectors_sha256:
                continue
            if s_manifest.get("candidate") != dict(expected_candidate):
                continue
            if s_manifest.get("protocol") != dict(expected_protocol):
                continue
            if m_sha != base_manifest_sha256:
                continue
            if v_ident == target_v_ident:
                return (store, True)
            if fallback_match is None:
                fallback_match = store
        if fallback_match is not None:
            return (fallback_match, False)
        return None

    def register_structured_retriever(self, retriever: Any) -> None:
        """Register an already-loaded immutable StructuredRetriever for this mount only."""
        p_path = getattr(retriever, "_prepared_path", None)
        p_sha = getattr(retriever, "_prepared_file_sha256", None)
        if not p_path or not p_sha:
            return
        resolved = Path(p_path).resolve()
        if not resolved.is_file():
            return
        ident = file_identity(resolved)
        with self._lock:
            if not self._closed:
                self._structured_retrievers.append((retriever, resolved.as_posix(), str(p_sha), ident))

    def find_shared_structured_retriever(self, *, base_path: Path, expected_sha256: str) -> Any | None:
        """Find a mounted immutable StructuredRetriever whose prepared projection matches expected_sha256."""
        actual_sha = self.verified_file_sha256(base_path)
        if actual_sha != expected_sha256:
            return None
        with self._lock:
            if self._closed:
                return None
            for retriever, _p_str, p_sha, _ident in self._structured_retrievers:
                if p_sha == expected_sha256:
                    return retriever
        return None


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def encode_verbatim_description_recipe(
    base_text: str | None,
    mod_text: str | None,
    *,
    min_span: int = 4,
) -> dict[str, Any] | None:
    """Losslessly encode mod_text as ordered verbatim slices of base_text + literal separators.

    Guarantees:
    - NEVER sorts or reorders tokens by multiset; strictly preserves exact order & whitespace.
    - Only references contiguous slices of base_text of length >= min_span (genuine verbatim prose).
    - Asserts byte-for-byte exact roundtrip reconstruction against mod_text.
    - Returns None unless the recipe strictly saves UTF-8 bytes and either has zero non-whitespace
      literals (pure=1) or covers >= 70% of mod_text from verbatim base spans.
    """
    if not base_text or not mod_text or base_text == mod_text:
        return None
    raw_bytes = len(canonical_json(mod_text).encode("utf-8"))

    # Fast-path shared formatting rule: leading caption paragraph moved to end separated by "\n\n"
    if "\n\n" in base_text:
        head, rest = base_text.split("\n\n", 1)
        if f"{rest}\n\n{head}" == mod_text:
            recipe: dict[str, Any] = {"_ref": "base_swap_lead_para", "pure": 1}
            if len(canonical_json(recipe).encode("utf-8")) < raw_bytes:
                assert decode_verbatim_description_recipe(base_text, recipe) == mod_text
                return recipe

    n = len(mod_text)
    if len(base_text) < min_span or n < min_span:
        return None

    gram_pos: dict[str, list[int]] = {}
    for i in range(len(base_text) - min_span + 1):
        gram_pos.setdefault(base_text[i : i + min_span], []).append(i)

    spans: list[list[int] | str] = []
    lit_buf: list[str] = []
    pos = 0
    b_len = len(base_text)

    def _flush() -> None:
        if lit_buf:
            spans.append("".join(lit_buf))
            lit_buf.clear()

    while pos < n:
        if pos + min_span <= n:
            starts = gram_pos.get(mod_text[pos : pos + min_span])
            if starts:
                best_len = 0
                best_start = -1
                for s in starts:
                    span_len = min_span
                    while (
                        pos + span_len < n
                        and s + span_len < b_len
                        and mod_text[pos + span_len] == base_text[s + span_len]
                    ):
                        span_len += 1
                    if span_len > best_len:
                        best_len = span_len
                        best_start = s
                if best_len >= min_span:
                    _flush()
                    spans.append([best_start, best_start + best_len])
                    pos += best_len
                    continue
        lit_buf.append(mod_text[pos])
        pos += 1
    _flush()

    span_chars = sum(seg[1] - seg[0] for seg in spans if isinstance(seg, list))
    if span_chars == 0:
        return None
    non_ws_lit = any(isinstance(seg, str) and seg.strip() for seg in spans)
    pure = 0 if non_ws_lit else 1
    coverage = span_chars / max(n, 1)
    if pure == 0 and coverage < 0.70:
        return None

    recipe = {"_ref": "base_spans", "s": spans, "pure": pure}
    if len(canonical_json(recipe).encode("utf-8")) >= raw_bytes:
        return None
    rebuilt = decode_verbatim_description_recipe(base_text, recipe)
    if rebuilt != mod_text:
        raise ValueError("verbatim description recipe failed exact roundtrip check")
    return recipe


def decode_verbatim_description_recipe(
    base_text: str | None,
    recipe: Mapping[str, Any],
) -> str:
    """Reconstruct exact mod description verbatim from base_text and an ordered recipe."""
    if base_text is None:
        raise ValueError("cannot decode verbatim description recipe without base_text")
    ref_kind = recipe.get("_ref")
    if ref_kind == "base_swap_lead_para":
        head, rest = base_text.split("\n\n", 1)
        return f"{rest}\n\n{head}"
    if ref_kind == "base_spans":
        out: list[str] = []
        for seg in recipe.get("s") or ():
            if isinstance(seg, list):
                out.append(base_text[int(seg[0]) : int(seg[1])])
            else:
                out.append(str(seg))
        return "".join(out)
    raise ValueError(f"unsupported verbatim description recipe: {ref_kind!r}")


def decode_overlay_description(raw_value: Any) -> Any:
    """Transparently decode pure-SQLite `_ov_desc` wrapper returned by overlay `entities` view."""
    if isinstance(raw_value, str) and raw_value.startswith('{"_ov_desc":1,'):
        payload = json.loads(raw_value)
        if isinstance(payload, dict) and payload.get("_ov_desc") == 1:
            return decode_verbatim_description_recipe(payload.get("b"), payload["r"])
    return raw_value


def load_overlay_field_defaults(connection: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Load optional dataset-level field defaults (backward compatible with v1 overlay DBs)."""
    has_table = (
        connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ov_field_defaults'"
        ).fetchone()
        is not None
    )
    if not has_table:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in connection.execute("SELECT field_name, rule_kind, value_json FROM ov_field_defaults"):
        val = json.loads(row[2]) if row[2] is not None else None
        out[str(row[0])] = {"rule_kind": str(row[1]), "value": val}
    return out


def overlay_linked_acquisitions_select_sql(
    build_id_expr: str, base_build_id_expr: str, *, by_entity: bool = False,
) -> str:
    """Single source of truth for reconstructing `ov_acquisitions_linked` in pure native SQLite."""
    # In a bounded IN query, start with the requested overlay links. Without
    # the join order constraint SQLite may first walk every base acquisition.
    join = "CROSS JOIN" if by_entity else "JOIN"
    return f"""
    SELECT
        ln.acquisition_id AS acquisition_id,
        {build_id_expr} AS build_id,
        ln.entity_id AS entity_id,
        NULL AS region,
        NULL AS location,
        CASE WHEN ln.link_kind = 'map_lot_ref' THEN 'map_lot' ELSE ba.acquisition_type END AS acquisition_type,
        NULL AS source_entity_id,
        CASE
            WHEN ln.link_kind = 'map_lot_ref' THEN
                '[{{"evidence_id":"ItemLotParam_map:' || ba.local_param_row_id || ':slot' || ln.slot_or_cost_type
                || '","output_quantity":' || ln.output_quantity
                || ',"summary_zh":"地图掉落表 ItemLotParam_map#' || ba.local_param_row_id
                || ' 槽位 ' || ln.slot_or_cost_type || '（数量 ' || ln.output_quantity || '）"}}]'
            ELSE
                '[{{"currency":"' || json_extract(ba.requirements_json, '$[0].currency')
                || '","evidence_id":"ShopLineupParam:' || ba.local_param_row_id
                || ':value","output_quantity":' || ln.output_quantity
                || ',"quantity":' || json_extract(ba.requirements_json, '$[0].quantity')
                || ',"summary_zh":"标价 ' || json_extract(ba.requirements_json, '$[0].quantity')
                || ' (' || json_extract(ba.requirements_json, '$[0].currency') || ')"}}]'
        END AS requirements_json,
        CASE
            WHEN ln.link_kind = 'merchant_unlock_patch' AND ln.prerequisites_override_json IS NOT NULL THEN
                ln.prerequisites_override_json
            WHEN ln.link_kind = 'merchant_unlock_patch' AND ln.source_flag_override IS NOT NULL THEN
                '[{{"evidence_id":"ShopLineupParam:' || ba.local_param_row_id
                || ':eventFlag_forRelease","summary_zh":"解锁事件旗标 ' || ln.source_flag_override || '"}}]'
            ELSE NULL
        END AS prerequisites_json,
        NULL AS earliest_stage,
        ln.is_repeatable AS is_repeatable,
        ba.local_param_row_id AS local_param_row_id,
        CASE
            WHEN ln.link_kind = 'merchant_unlock_patch' THEN ln.source_flag_override
            ELSE ba.source_flag_id
        END AS source_flag_id,
        CASE
            WHEN ln.link_kind = 'map_lot_ref' THEN 'ItemLotParam_map:' || ba.local_param_row_id || ':' || ln.slot_or_cost_type
            ELSE 'ShopLineupParam:' || ba.local_param_row_id
        END AS source_record_id,
        CASE
            WHEN ln.link_kind = 'map_lot_ref' THEN '["map_lot"]'
            ELSE '["standard_shop","cost_type:' || ln.slot_or_cost_type || '"]'
        END AS source_tags_json,
        'verified_param_row' AS verification_status,
        COALESCE(sp.payload_json, '[]') AS source_refs_json
    FROM main.ov_acquisitions_linked AS ln
    {join} base.acquisitions AS ba
      ON ba.build_id = {base_build_id_expr} AND ba.acquisition_id = ln.base_acquisition_id
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = ln.source_ref_id
    """


def overlay_linked_acquisitions_v2_select_sql(
    build_id_expr: str, base_build_id_expr: str, *, by_entity: bool = False,
) -> str:
    """Native SQLite v2 route inheritance with explicit per-field inherit/set/clear/uncovered masks."""
    join = "CROSS JOIN" if by_entity else "JOIN"
    return f"""
    SELECT
        ln.acquisition_id AS acquisition_id,
        {build_id_expr} AS build_id,
        ln.entity_id AS entity_id,
        CASE ln.region_mode
            WHEN 'set' THEN ln.region_val
            WHEN 'clear' THEN NULL
            WHEN 'uncovered' THEN NULL
            ELSE ba.region
        END AS region,
        CASE ln.location_mode
            WHEN 'set' THEN ln.location_val
            WHEN 'clear' THEN NULL
            WHEN 'uncovered' THEN NULL
            ELSE ba.location
        END AS location,
        COALESCE(ln.acquisition_type_override, ba.acquisition_type) AS acquisition_type,
        CASE ln.source_entity_mode
            WHEN 'set' THEN ln.source_entity_val
            WHEN 'clear' THEN NULL
            WHEN 'uncovered' THEN NULL
            ELSE ba.source_entity_id
        END AS source_entity_id,
        CASE ln.requirements_mode
            WHEN 'set' THEN ln.requirements_override_json
            WHEN 'clear' THEN NULL
            WHEN 'uncovered' THEN NULL
            ELSE ba.requirements_json
        END AS requirements_json,
        CASE ln.prerequisites_mode
            WHEN 'set' THEN ln.prerequisites_override_json
            WHEN 'clear' THEN NULL
            WHEN 'uncovered' THEN NULL
            ELSE ba.prerequisites_json
        END AS prerequisites_json,
        CASE ln.earliest_stage_mode
            WHEN 'set' THEN ln.earliest_stage_val
            WHEN 'clear' THEN NULL
            WHEN 'uncovered' THEN NULL
            ELSE ba.earliest_stage
        END AS earliest_stage,
        COALESCE(ln.is_repeatable, ba.is_repeatable) AS is_repeatable,
        ba.local_param_row_id AS local_param_row_id,
        COALESCE(ln.source_flag_override, ba.source_flag_id) AS source_flag_id,
        COALESCE(ln.source_record_id, ba.source_record_id) AS source_record_id,
        COALESCE(ln.source_tags_json, ba.source_tags_json) AS source_tags_json,
        COALESCE(ln.verification_status, ba.verification_status) AS verification_status,
        COALESCE(sp.payload_json, ba.source_refs_json, '[]') AS source_refs_json
    FROM main.ov_acquisitions_linked_v2 AS ln
    {join} base.acquisitions AS ba
      ON ba.build_id = {base_build_id_expr} AND ba.acquisition_id = ln.base_acquisition_id
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = ln.source_ref_id
    """


_COMPACT_SOURCE_DEFAULT_KEYS = (
    "dataset",
    "kind",
    "license",
    "usage_restrictions",
    "captured_at",
    "game_version",
    "revision",
    "repository_url",
)


def compact_source_refs(
    refs: Sequence[Mapping[str, Any]],
    defaults: Mapping[str, Any] | None,
) -> list[dict[str, Any]]:
    """Strip repeated dataset-wide boilerplate from source_refs losslessly."""
    if not defaults:
        return [dict(r) for r in refs]
    ds = defaults.get("dataset")
    out: list[dict[str, Any]] = []
    for raw in refs:
        if not isinstance(raw, Mapping):
            continue
        item: dict[str, Any] = {}
        # Use short keys for common per-ref fields when standard schema matches
        is_std = all(k in raw for k in ("source_id", "path", "url", "record_ids"))
        if is_std:
            item["i"] = raw["source_id"]
            fval = raw.get("file")
            if fval is not None:
                item["f"] = fval
            tval = raw.get("table")
            if tval is not None:
                item["t"] = tval
            item["r"] = list(raw.get("record_ids") or ())
            expected_path = f"local://{ds}/{fval}" if (ds and fval is not None) else None
            if raw.get("path") != expected_path:
                item["p"] = raw.get("path")
            if raw.get("url") != raw.get("path"):
                item["u"] = raw.get("url")
            for k in _COMPACT_SOURCE_DEFAULT_KEYS:
                if raw.get(k) != defaults.get(k):
                    item[k] = raw.get(k)
            for k, v in raw.items():
                if k not in ("source_id", "file", "table", "record_ids", "path", "url", *_COMPACT_SOURCE_DEFAULT_KEYS):
                    item[k] = v
        else:
            item = dict(raw)
        out.append(item)
    return out


def expand_source_refs_list(
    items: Sequence[Any],
    defaults: Mapping[str, Any] | None,
) -> list[dict[str, Any]]:
    """Pure-Python lossless expansion of compact source_refs list (zero SQLite UDF / zero GIL-mutex risk)."""
    if not items:
        return []
    first = items[0]
    if not isinstance(first, dict) or "i" not in first:
        return [dict(x) if isinstance(x, Mapping) else x for x in items]
    defs = defaults or {}
    ds = defs.get("dataset")
    expanded: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict) or "i" not in item:
            expanded.append(item)
            continue
        fval = item.get("f")
        dataset_val = item.get("dataset", ds)
        path_val = item.get("p") if "p" in item else (f"local://{dataset_val}/{fval}" if (dataset_val and fval is not None) else "")
        url_val = item.get("u") if "u" in item else path_val
        rec: dict[str, Any] = {
            "dataset": dataset_val,
            "source_id": item["i"],
            "kind": item.get("kind", defs.get("kind", "fact")),
            "path": path_val,
            "file": fval,
            "table": item.get("t"),
            "record_ids": item.get("r", []),
            "revision": item.get("revision", defs.get("revision")),
            "captured_at": item.get("captured_at", defs.get("captured_at")),
            "game_version": item.get("game_version", defs.get("game_version")),
            "license": item.get("license", defs.get("license")),
            "usage_restrictions": item.get("usage_restrictions", defs.get("usage_restrictions")),
            "repository_url": item.get("repository_url", defs.get("repository_url")),
            "url": url_val,
        }
        for k, v in item.items():
            if k not in ("i", "f", "t", "r", "p", "u", *_COMPACT_SOURCE_DEFAULT_KEYS):
                rec[k] = v
        expanded.append(rec)
    return expanded


def expand_source_refs_json(raw_json: str | None, defaults: Mapping[str, Any] | None) -> str:
    """Losslessly expand compact source_refs JSON back into standard runtime source_refs JSON."""
    if not raw_json or raw_json == "[]":
        return "[]"
    try:
        items = json.loads(raw_json)
    except Exception:
        return raw_json
    if not isinstance(items, list) or not items:
        return raw_json
    first = items[0]
    if not isinstance(first, dict) or "i" not in first:
        return raw_json
    return canonical_json(expand_source_refs_list(items, defaults))


def _strip_row_source_refs(row: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k != "source_refs"}


def merge_equipment_computed_dict(
    base_computed_json: str | None,
    computed_meta_json: str | None,
    row_overrides_json: str | None,
    row_removed_json: str | None,
    mod_refs: Sequence[Any] | None,
) -> dict[str, Any] | None:
    """Pure-Python deterministic merge of base equipment.rows + sparse Mod row overrides/removals."""
    if not computed_meta_json:
        return json.loads(base_computed_json) if base_computed_json else None
    meta = json.loads(computed_meta_json)
    if not isinstance(meta, dict):
        return json.loads(base_computed_json) if base_computed_json else None

    refs_list = list(mod_refs) if mod_refs else []
    base_obj = json.loads(base_computed_json) if base_computed_json else {}
    base_rows = list(((base_obj.get("equipment") or {}).get("rows") or [])) if isinstance(base_obj, dict) else []

    removed_pairs: set[tuple[Any, Any]] = set()
    if row_removed_json and row_removed_json != "[]":
        for pair in json.loads(row_removed_json):
            removed_pairs.add((pair[0], pair[1]))

    override_map: dict[tuple[Any, Any], dict[str, Any]] = {}
    override_order: list[tuple[Any, Any]] = []
    if row_overrides_json and row_overrides_json != "[]":
        for row in json.loads(row_overrides_json):
            rk = (row.get("affinity"), row.get("upgrade_level"))
            override_map[rk] = row
            override_order.append(rk)

    merged_rows: list[dict[str, Any]] = []
    seen_keys: set[tuple[Any, Any]] = set()
    for brow in base_rows:
        rk = (brow.get("affinity"), brow.get("upgrade_level"))
        if rk in removed_pairs:
            continue
        seen_keys.add(rk)
        if rk in override_map:
            row_out = dict(override_map[rk])
        else:
            row_out = _strip_row_source_refs(brow)
        if refs_list and "source_refs" not in row_out:
            row_out["source_refs"] = refs_list
        merged_rows.append(row_out)

    for rk in override_order:
        if rk not in seen_keys:
            row_out = dict(override_map[rk])
            if refs_list and "source_refs" not in row_out:
                row_out["source_refs"] = refs_list
            merged_rows.append(row_out)

    custom_variants = []
    for cv in meta.get("custom_variants") or ():
        cv_copy = dict(cv)
        if refs_list:
            cv_copy["source_refs"] = refs_list
        custom_variants.append(cv_copy)

    base_eq = (base_obj.get("equipment") or {}) if isinstance(base_obj, dict) else {}
    eq_out: dict[str, Any] = {
        k: v for k, v in base_eq.items() if k not in ("rows", "custom_variants")
    }
    if "equipment_schema_version" in meta:
        eq_out["schema_version"] = meta["equipment_schema_version"]
    eq_out["rows"] = merged_rows
    eq_out["custom_variants"] = custom_variants

    out: dict[str, Any] = {
        "equipment": eq_out,
    }
    if "formula_version" in meta:
        out["formula_version"] = meta["formula_version"]
    if "inputs" in meta:
        out["inputs"] = meta["inputs"]
    for k, v in meta.items():
        if k not in ("custom_variants", "formula_version", "inputs", "equipment", "equipment_schema_version"):
            out[k] = v
    return out


def merge_equipment_computed_json(
    base_computed_json: str | None,
    computed_meta_json: str | None,
    row_overrides_json: str | None,
    row_removed_json: str | None,
    expanded_source_refs_json: str | None,
) -> str | None:
    mod_refs = json.loads(expanded_source_refs_json) if expanded_source_refs_json else []
    merged = merge_equipment_computed_dict(
        base_computed_json, computed_meta_json, row_overrides_json, row_removed_json, mod_refs
    )
    return canonical_json(merged) if merged is not None else None


def _load_overlay_source_defaults(connection: sqlite3.Connection) -> dict[str, Any] | None:
    has_defs = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ov_source_defaults'"
    ).fetchone()
    if has_defs is not None:
        row = connection.execute("SELECT defaults_json FROM ov_source_defaults LIMIT 1").fetchone()
        if row is not None and row[0]:
            return json.loads(str(row[0]))
    return None


def _sql_literal(value: str) -> str:
    if not _SAFE_BUILD_ID_RE.fullmatch(value):
        raise OverlayBaselineError(f"unsafe build_id for overlay view: {value!r}")
    return "'" + value.replace("'", "''") + "'"


def relative_base_path(target_path: Path, anchor_dir: Path) -> str:
    """Serialize a sibling/parent base path as POSIX relative path when on the same drive."""
    resolved_target = target_path.resolve()
    resolved_anchor = anchor_dir.resolve()
    try:
        return Path(os.path.relpath(resolved_target, resolved_anchor)).as_posix()
    except ValueError:
        return str(resolved_target)


def resolve_base_path(raw_path: str, manifest_root: Path) -> Path:
    """Map an explicitly selected Windows artifact tree for offline container checks."""
    source = os.environ.get("ELDEN_RAG_BENCHMARK_WINDOWS_ARTIFACTS")
    if source and PureWindowsPath(raw_path).is_absolute():
        relative = PureWindowsPath(raw_path).relative_to(PureWindowsPath(source))
        root = Path("artifacts/rag").resolve()
        mapped = root.joinpath(*relative.parts).resolve()
        if not mapped.is_relative_to(root):
            raise OverlayBaselineError("overlay binding escapes benchmark artifacts")
        return mapped
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate.resolve()
    return (manifest_root / candidate).resolve()


def _verify_file_digest(
    path: Path,
    expected_sha256: str,
    label: str,
    *,
    mount_context: OverlayMountContext | None = None,
) -> tuple[int, int, int, int]:
    if not path.is_file():
        raise OverlayBaselineError(f"missing {label}: {path}")
    identity = file_identity(path)
    actual = (
        mount_context.verified_file_sha256(path)
        if mount_context is not None
        else sha256_file(path)
    )
    if actual != expected_sha256:
        raise OverlayBaselineError(
            f"{label} SHA-256 mismatch: expected {expected_sha256[:16]}, got {actual[:16]}"
        )
    if identity != file_identity(path):
        raise OverlayBaselineError(f"{label} changed while verifying its digest")
    return identity


def resolve_and_verify_overlay_base(
    overlay_base: Mapping[str, Any],
    *,
    manifest_root: Path,
    expected_schema_version: int | None = None,
    mount_context: OverlayMountContext | None = None,
) -> dict[str, Any]:
    """Validate overlay_base binding strictly; never auto-select a similar version."""
    if not isinstance(overlay_base, Mapping):
        raise OverlayBaselineError("overlay_base metadata must be an object")
    raw_db = overlay_base.get("database_path")
    expected_sha = overlay_base.get("database_sha256")
    expected_build = overlay_base.get("build_id")
    base_release = overlay_base.get("release")
    if not isinstance(raw_db, str) or not raw_db:
        raise OverlayBaselineError("overlay_base missing database_path")
    if not isinstance(expected_sha, str) or len(expected_sha) != 64:
        raise OverlayBaselineError("overlay_base missing valid database_sha256")
    if not isinstance(expected_build, str) or not expected_build:
        raise OverlayBaselineError("overlay_base missing build_id")
    if not isinstance(base_release, Mapping) or not all(
        isinstance(base_release.get(k), str) and base_release.get(k)
        for k in ("game", "dataset", "release")
    ):
        raise OverlayBaselineError("overlay_base missing exact release identity")

    base_db_path = resolve_base_path(raw_db, manifest_root)
    identity = _verify_file_digest(
        base_db_path, expected_sha, "overlay base database", mount_context=mount_context,
    )

    raw_bm = overlay_base.get("baseline_manifest_path")
    expected_bm_sha = overlay_base.get("baseline_manifest_sha256")
    baseline_manifest_path: Path | None = None
    if raw_bm is not None or expected_bm_sha is not None:
        if not isinstance(raw_bm, str) or not isinstance(expected_bm_sha, str) or len(expected_bm_sha) != 64:
            raise OverlayBaselineError("overlay_base has incomplete baseline_manifest binding")
        baseline_manifest_path = resolve_base_path(raw_bm, manifest_root)
        _verify_file_digest(
            baseline_manifest_path,
            expected_bm_sha,
            "overlay baseline manifest",
            mount_context=mount_context,
        )

    if expected_schema_version is not None:
        uri = base_db_path.as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as check_db:
            check_db.row_factory = sqlite3.Row
            row = check_db.execute(
                "SELECT build_id, schema_version FROM build_manifest"
            ).fetchone()
            if row is None:
                raise OverlayBaselineError("overlay base database has no build_manifest")
            if str(row["build_id"]) != expected_build:
                raise OverlayBaselineError(
                    f"overlay base build_id mismatch: expected {expected_build}, got {row['build_id']}"
                )
            if int(row["schema_version"]) != expected_schema_version:
                raise OverlayBaselineError(
                    f"overlay base schema_version mismatch: expected {expected_schema_version}, got {row['schema_version']}"
                )

    return {
        "database_path": base_db_path,
        "database_identity": identity,
        "database_sha256": expected_sha,
        "build_id": expected_build,
        "release": dict(base_release),
        "baseline_manifest_path": baseline_manifest_path,
        "baseline_manifest_sha256": expected_bm_sha,
    }


def is_overlay_database(connection: sqlite3.Connection) -> bool:
    return (
        connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ov_binding'"
        ).fetchone()
        is not None
    )


def _default_expr_for_inherited(col: str, field_defaults: Mapping[str, Mapping[str, Any]]) -> str:
    rule = field_defaults.get(col)
    if not rule:
        return f"b.{col}"
    rk = rule.get("rule_kind")
    if rk == "clear":
        return "NULL"
    if rk == "const":
        val = rule.get("value")
        if val is None:
            return "NULL"
        if isinstance(val, bool):
            return "1" if val else "0"
        if isinstance(val, (int, float)):
            return str(val)
        return _sql_literal(str(val))
    if rk == "derive_zh_norm" and col == "name_zh_normalized":
        return "CASE WHEN b.name_zh IS NULL THEN NULL ELSE lower(trim(b.name_zh)) END"
    return f"b.{col}"


def _field_patch_expr(col: str, field_defaults: Mapping[str, Mapping[str, Any]] | None = None) -> str:
    defaults = field_defaults or {}
    rule = defaults.get(col)
    if col == "description":
        fallback = _default_expr_for_inherited(col, defaults)
        return (
            "CASE "
            "WHEN json_type(p.cleared_fields_json, '$.description') IS NOT NULL THEN NULL "
            "WHEN json_type(p.patch_json, '$.description._ref') IS NOT NULL THEN "
            "json_object('_ov_desc', 1, 'b', b.description, 'r', json_extract(p.patch_json, '$.description')) "
            "WHEN json_type(p.patch_json, '$.description') IS NOT NULL THEN json_extract(p.patch_json, '$.description') "
            f"ELSE {fallback} END AS description"
        )
    if col == "name_zh_normalized" and rule and rule.get("rule_kind") == "derive_zh_norm":
        eff_name_zh = (
            "CASE "
            "WHEN json_type(p.cleared_fields_json, '$.name_zh') IS NOT NULL THEN NULL "
            "WHEN json_type(p.patch_json, '$.name_zh') IS NOT NULL THEN json_extract(p.patch_json, '$.name_zh') "
            "ELSE b.name_zh END"
        )
        return (
            "CASE "
            "WHEN json_type(p.cleared_fields_json, '$.name_zh_normalized') IS NOT NULL THEN NULL "
            "WHEN json_type(p.patch_json, '$.name_zh_normalized') IS NOT NULL THEN json_extract(p.patch_json, '$.name_zh_normalized') "
            f"WHEN ({eff_name_zh}) IS NULL THEN NULL "
            f"ELSE lower(trim({eff_name_zh})) END AS name_zh_normalized"
        )
    fallback = _default_expr_for_inherited(col, defaults)
    return (
        f"CASE "
        f"WHEN json_type(p.cleared_fields_json, '$.{col}') IS NOT NULL THEN NULL "
        f"WHEN json_type(p.patch_json, '$.{col}') IS NOT NULL THEN json_extract(p.patch_json, '$.{col}') "
        f"ELSE {fallback} END AS {col}"
    )


def attach_overlay_runtime_db(
    connection: sqlite3.Connection,
    *,
    manifest: Mapping[str, Any],
    manifest_root: Path,
    build_id: str,
    schema_version: int,
    mount_context: OverlayMountContext | None = None,
) -> dict[str, Any]:
    """Verify overlay binding, ATTACH baseline read-only as `base`, and install TEMP VIEWs."""
    binding_row = connection.execute("SELECT * FROM ov_binding LIMIT 1").fetchone()
    if binding_row is None:
        raise OverlayBaselineError("overlay database is missing ov_binding row")
    binding = dict(binding_row)

    overlay_base = manifest.get("overlay_base")
    if not isinstance(overlay_base, Mapping):
        raise OverlayBaselineError("overlay manifest is missing overlay_base binding")

    # Cross-check manifest overlay_base against internal ov_binding
    if str(binding["base_build_id"]) != str(overlay_base.get("build_id") or ""):
        raise OverlayBaselineError("overlay manifest base_build_id disagrees with ov_binding")
    if str(binding["base_database_sha256"]) != str(overlay_base.get("database_sha256") or ""):
        raise OverlayBaselineError("overlay manifest base_database_sha256 disagrees with ov_binding")
    if int(binding["schema_version"]) != schema_version:
        raise OverlayBaselineError("overlay ov_binding schema_version mismatch")
    if json.loads(str(binding["base_release_json"])) != dict(overlay_base.get("release") or {}):
        raise OverlayBaselineError("overlay manifest base release disagrees with ov_binding")
    if binding.get("baseline_manifest_sha256") and (
        str(binding["baseline_manifest_sha256"]) != str(overlay_base.get("baseline_manifest_sha256") or "")
    ):
        raise OverlayBaselineError("overlay manifest baseline_manifest_sha256 disagrees with ov_binding")

    resolved = resolve_and_verify_overlay_base(
        overlay_base,
        manifest_root=manifest_root,
        expected_schema_version=schema_version,
        mount_context=mount_context,
    )
    base_uri = resolved['database_path'].as_uri() + "?mode=ro"
    resolved["base_uri"] = base_uri
    connection.execute("ATTACH DATABASE ? AS base", (base_uri,))
    if file_identity(resolved["database_path"]) != resolved["database_identity"]:
        raise OverlayBaselineError("overlay base database changed during attachment")

    # Double-check attached base build_manifest
    b_row = connection.execute("SELECT build_id, schema_version FROM base.build_manifest").fetchone()
    if b_row is None or str(b_row["build_id"]) != resolved["build_id"] or int(b_row["schema_version"]) != schema_version:
        raise OverlayBaselineError("attached base build_manifest verification failed")

    # Never register Python SQLite UDFs on a shared check_same_thread=False connection:
    # C-level sqlite3_mutex + Python GIL callback causes classic AB-BA deadlocks under concurrency.
    # Instead, keep all TEMP VIEWs 100% pure native SQLite and decode compact sources / row patches /
    # verbatim description recipes in Python inside ReadOnlyRepository._decode_row!
    resolved["source_defaults"] = _load_overlay_source_defaults(connection)
    field_defaults = load_overlay_field_defaults(connection)
    resolved["field_defaults"] = field_defaults
    has_acq_linked = (
        connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ov_acquisitions_linked'"
        ).fetchone()
        is not None
    )
    has_acq_linked_v2 = (
        connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ov_acquisitions_linked_v2'"
        ).fetchone()
        is not None
    )
    resolved["has_acq_linked"] = has_acq_linked
    resolved["has_acq_linked_v2"] = has_acq_linked_v2
    resolved["format_version"] = int(binding.get("format_version") or OVERLAY_FORMAT_VERSION)

    bid = _sql_literal(build_id)
    base_bid = _sql_literal(resolved["build_id"])
    inherited_cols = ",\n        ".join(
        f"{_default_expr_for_inherited(col, field_defaults)} AS {col}" for col in ENTITY_OVERLAY_FIELDS
    )
    patch_cols = ",\n        ".join(_field_patch_expr(col, field_defaults) for col in ENTITY_OVERLAY_FIELDS)
    acq_linked_parts: list[str] = []
    if has_acq_linked:
        acq_linked_parts.append(f"\n    UNION ALL\n    {overlay_linked_acquisitions_select_sql(bid, base_bid)}")
    if has_acq_linked_v2:
        acq_linked_parts.append(f"\n    UNION ALL\n    {overlay_linked_acquisitions_v2_select_sql(bid, base_bid)}")
    acq_linked_union = "".join(acq_linked_parts)

    views_sql = f"""
    CREATE TEMP VIEW entities AS
    SELECT
        m.entity_id AS entity_id,
        {bid} AS build_id,
        {inherited_cols},
        COALESCE(sp.payload_json, b.source_refs_json) AS source_refs_json
    FROM main.ov_members AS m
    JOIN base.entities AS b ON b.build_id = {base_bid} AND b.entity_id = m.base_entity_id
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = m.source_ref_id
    WHERE m.storage_mode = 'inherited_full'

    UNION ALL

    SELECT
        m.entity_id AS entity_id,
        {bid} AS build_id,
        {patch_cols},
        COALESCE(sp.payload_json, b.source_refs_json) AS source_refs_json
    FROM main.ov_members AS m
    JOIN base.entities AS b ON b.build_id = {base_bid} AND b.entity_id = m.base_entity_id
    LEFT JOIN main.ov_entity_patches AS p ON p.entity_id = m.entity_id
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = m.source_ref_id
    WHERE m.storage_mode = 'field_override'

    UNION ALL

    SELECT
        l.entity_id,
        {bid} AS build_id,
        l.game_id,
        l.entity_type,
        l.subcategory,
        l.name_zh,
        l.name_en,
        l.name_zh_normalized,
        l.name_en_normalized,
        l.identity_id,
        l.form_id,
        l.identity_primary,
        l.is_dlc,
        l.description,
        l.verification_status,
        COALESCE(sp.payload_json, l.source_refs_json) AS source_refs_json
    FROM main.ov_entity_local AS l
    JOIN main.ov_members AS m ON m.entity_id = l.entity_id
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = m.source_ref_id
    WHERE m.storage_mode IN ('local_full', 'standalone_unverified');

    CREATE TEMP VIEW aliases AS
    SELECT
        a.alias_id,
        {bid} AS build_id,
        m.entity_id AS entity_id,
        a.alias,
        a.normalized_alias,
        a.alias_type
    FROM main.ov_members AS m
    JOIN base.aliases AS a ON a.build_id = {base_bid} AND a.entity_id = m.base_entity_id
    WHERE m.storage_mode IN ('inherited_full', 'field_override')
      AND NOT EXISTS (
          SELECT 1 FROM main.ov_alias_removed AS r
          WHERE r.entity_id = m.entity_id
            AND r.alias_type = a.alias_type
            AND r.normalized_alias = a.normalized_alias
      )
    UNION ALL
    SELECT
        l.alias_id,
        {bid} AS build_id,
        l.entity_id,
        l.alias,
        l.normalized_alias,
        l.alias_type
    FROM main.ov_alias_local AS l;

    CREATE TEMP VIEW stats AS
    SELECT
        s.stat_id,
        {bid} AS build_id,
        m.entity_id AS entity_id,
        s.game_version,
        s.context,
        s.damage_types_json,
        s.requirements_json,
        s.scaling_json,
        s.weight,
        s.fp_cost,
        s.stamina_cost,
        s.status_buildup_json,
        s.upgrade_level,
        s.affinity,
        COALESCE(sp.payload_json, s.source_refs_json) AS source_refs_json
    FROM main.ov_members AS m
    JOIN base.stats AS s ON s.build_id = {base_bid} AND s.entity_id = m.base_entity_id
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = m.source_ref_id
    WHERE m.storage_mode IN ('inherited_full', 'field_override')
      AND NOT EXISTS (
          SELECT 1 FROM main.ov_stats_excluded AS ex
          WHERE ex.entity_id = m.entity_id AND ex.context = s.context
      )
    UNION ALL
    SELECT
        l.stat_id,
        {bid} AS build_id,
        l.entity_id,
        l.game_version,
        l.context,
        l.damage_types_json,
        l.requirements_json,
        l.scaling_json,
        l.weight,
        l.fp_cost,
        l.stamina_cost,
        l.status_buildup_json,
        l.upgrade_level,
        l.affinity,
        COALESCE(sp.payload_json, l.source_refs_json) AS source_refs_json
    FROM main.ov_stats_local AS l
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = l.source_ref_id;

    CREATE TEMP VIEW acquisitions AS
    SELECT
        a.acquisition_id,
        {bid} AS build_id,
        m.entity_id AS entity_id,
        a.region,
        a.location,
        a.acquisition_type,
        a.source_entity_id,
        a.requirements_json,
        a.prerequisites_json,
        a.earliest_stage,
        a.is_repeatable,
        a.local_param_row_id,
        a.source_flag_id,
        a.source_record_id,
        a.source_tags_json,
        a.verification_status,
        COALESCE(sp.payload_json, a.source_refs_json) AS source_refs_json
    FROM main.ov_members AS m
    JOIN base.acquisitions AS a ON a.build_id = {base_bid} AND a.entity_id = m.base_entity_id
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = m.source_ref_id
    WHERE m.storage_mode IN ('inherited_full', 'field_override')
      AND NOT EXISTS (
          SELECT 1 FROM main.ov_acquisitions_removed AS r
          WHERE r.acquisition_id = a.acquisition_id
      )
    UNION ALL
    SELECT
        l.acquisition_id,
        {bid} AS build_id,
        l.entity_id,
        l.region,
        l.location,
        l.acquisition_type,
        l.source_entity_id,
        l.requirements_json,
        l.prerequisites_json,
        l.earliest_stage,
        l.is_repeatable,
        l.local_param_row_id,
        l.source_flag_id,
        l.source_record_id,
        l.source_tags_json,
        l.verification_status,
        COALESCE(sp.payload_json, l.source_refs_json) AS source_refs_json
    FROM main.ov_acquisitions_local AS l
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = l.source_ref_id{acq_linked_union};

    CREATE TEMP VIEW chunks AS
    SELECT
        ic.chunk_id AS chunk_id,
        {bid} AS build_id,
        ic.evidence_id AS evidence_id,
        c.content_type,
        COALESCE(ic.category_override, c.category) AS category,
        c.subcategory,
        c.title,
        c.text,
        c.language,
        COALESCE(ic.document_ids_json, c.document_ids_json) AS document_ids_json,
        COALESCE(ic.document_spans_json, c.document_spans_json) AS document_spans_json,
        c.overlap_document_ids_json,
        c.sequence_index,
        c.sequence_count,
        c.scene_id,
        c.speaker,
        COALESCE(ic.entity_ids_json, c.entity_ids_json) AS entity_ids_json,
        c.evidence_kind,
        c.evidence_strength,
        COALESCE(sp.payload_json, ic.sources_json) AS sources_json,
        COALESCE(ic.game_version_override, c.game_version) AS game_version,
        COALESCE(ic.data_version_override, c.data_version) AS data_version,
        c.rule_version,
        c.content_hash,
        CASE WHEN ic.has_is_dlc_override = 1 THEN ic.is_dlc_override ELSE c.is_dlc END AS is_dlc,
        c.publicly_releasable
    FROM main.ov_chunks_inherited AS ic
    JOIN base.chunks AS c ON c.build_id = {base_bid} AND c.chunk_id = ic.base_chunk_id
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = ic.source_ref_id
    UNION ALL
    SELECT
        l.chunk_id,
        {bid} AS build_id,
        l.evidence_id,
        l.content_type,
        l.category,
        l.subcategory,
        l.title,
        l.text,
        l.language,
        l.document_ids_json,
        l.document_spans_json,
        l.overlap_document_ids_json,
        l.sequence_index,
        l.sequence_count,
        l.scene_id,
        l.speaker,
        l.entity_ids_json,
        l.evidence_kind,
        l.evidence_strength,
        COALESCE(sp.payload_json, l.sources_json) AS sources_json,
        l.game_version,
        l.data_version,
        l.rule_version,
        l.content_hash,
        l.is_dlc,
        l.publicly_releasable
    FROM main.ov_chunks_local AS l
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = l.source_ref_id;

    CREATE TEMP VIEW chunk_entities AS
    SELECT
        {bid} AS build_id,
        ic.chunk_id AS chunk_id,
        ic.entity_id AS entity_id,
        ce.method,
        ce.matched_value,
        ce.confidence
    FROM main.ov_chunks_inherited AS ic
    JOIN base.chunk_entities AS ce ON ce.build_id = {base_bid} AND ce.chunk_id = ic.base_chunk_id
    UNION ALL
    SELECT
        {bid} AS build_id,
        l.chunk_id,
        l.entity_id,
        l.method,
        l.matched_value,
        l.confidence
    FROM main.ov_chunk_entities_local AS l;

    CREATE TEMP VIEW sources AS
    SELECT
        s.source_key,
        {bid} AS build_id,
        s.source_id,
        s.kind,
        s.path,
        s.dataset,
        s.file,
        s.license,
        s.repository_url,
        s.revision,
        s.captured_at,
        s.game_version,
        s.usage_restrictions,
        s.record_ids_json,
        s.table_name,
        s.url
    FROM main.ov_sources_local AS s;

    CREATE TEMP VIEW facts AS
    SELECT
        f.fact_id, {bid} AS build_id, f.entity_id, f.fact_type, f.theme, f.subtype,
        f.relation, f.basis, f.evidence, f.include_in_build, f.payload_json, f.source_refs_json
    FROM main.ov_facts_local AS f;

    CREATE TEMP VIEW relations AS
    SELECT
        r.relationship_id, {bid} AS build_id, r.source_entity_id, r.target_entity_id,
        r.relationship_type, r.relationship_category, r.directionality, r.confidence,
        r.certainty, r.assertion_type, r.inference_note, r.event_name, r.evidence_json, r.source_refs_json
    FROM main.ov_relations_local AS r;

    CREATE TEMP VIEW skill_reference_values AS
    SELECT
        r.reference_id, {bid} AS build_id, r.skill_entity_id, r.weapon_entity_id,
        r.action_label, r.fp_cost_display, r.poise_display, r.attack_display,
        r.special_modifier_display, r.stance_damage_display, r.damage_type_display,
        r.notes, r.game_version, r.source_kind, r.source_credit, r.verification_status, r.source_refs_json
    FROM main.ov_skill_reference_values_local AS r;

    CREATE TEMP VIEW weapon_skill_relations AS
    SELECT
        w.relation_id,
        {bid} AS build_id,
        w.weapon_entity_id,
        w.skill_entity_id,
        w.binding_kind,
        w.is_primary,
        w.slot_role,
        w.is_default,
        w.is_replaceable,
        w.compatibility_category,
        w.resolution_status,
        w.gem_entity_ids_json,
        COALESCE(sp.payload_json, w.source_refs_json) AS source_refs_json
    FROM base.weapon_skill_relations AS w
    JOIN main.ov_members AS wm ON wm.entity_id = w.weapon_entity_id
                               AND wm.base_entity_id = w.weapon_entity_id
                               AND wm.storage_mode IN ('inherited_full', 'field_override')
    JOIN main.ov_members AS sm ON sm.entity_id = w.skill_entity_id
                               AND sm.storage_mode IN ('inherited_full', 'field_override', 'standalone_unverified')
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = wm.source_ref_id
    WHERE w.build_id = {base_bid}
      AND NOT EXISTS (
          SELECT 1 FROM main.ov_wsr_removed AS rm
          WHERE rm.weapon_entity_id = w.weapon_entity_id
            AND rm.skill_entity_id = w.skill_entity_id
            AND rm.binding_kind = w.binding_kind
      )
    UNION ALL
    SELECT
        l.relation_id,
        {bid} AS build_id,
        l.weapon_entity_id,
        l.skill_entity_id,
        l.binding_kind,
        l.is_primary,
        l.slot_role,
        l.is_default,
        l.is_replaceable,
        l.compatibility_category,
        l.resolution_status,
        l.gem_entity_ids_json,
        COALESCE(sp.payload_json, l.source_refs_json) AS source_refs_json
    FROM main.ov_wsr_local AS l
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = l.source_ref_id;

    CREATE TEMP VIEW creature_drop_relations AS
    SELECT
        d.relation_id,
        {bid} AS build_id,
        d.creature_entity_id,
        d.item_entity_id,
        d.relation,
        d.npc_param_ids_json,
        d.item_lot_ids_json,
        COALESCE(sp.payload_json, d.source_refs_json) AS source_refs_json
    FROM base.creature_drop_relations AS d
    JOIN main.ov_members AS cm ON cm.entity_id = d.creature_entity_id
                               AND cm.storage_mode IN ('inherited_full', 'field_override', 'standalone_unverified')
    JOIN main.ov_members AS im ON im.entity_id = d.item_entity_id
                               AND im.base_entity_id = d.item_entity_id
                               AND im.storage_mode IN ('inherited_full', 'field_override')
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = cm.source_ref_id
    WHERE d.build_id = {base_bid}
      AND NOT EXISTS (
          SELECT 1 FROM main.ov_drops_removed AS rm
          WHERE rm.creature_entity_id = d.creature_entity_id
            AND rm.item_entity_id = d.item_entity_id
      )
    UNION ALL
    SELECT
        l.relation_id,
        {bid} AS build_id,
        l.creature_entity_id,
        l.item_entity_id,
        l.relation,
        l.npc_param_ids_json,
        l.item_lot_ids_json,
        COALESCE(sp.payload_json, l.source_refs_json) AS source_refs_json
    FROM main.ov_drops_local AS l
    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = l.source_ref_id;
    """
    connection.executescript(views_sql)

    if schema_version == 2:
        has_dr_patches = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ov_detail_record_patches'"
        ).fetchone() is not None
        dr_patch_union = (
            f"""
        UNION ALL
        SELECT
            p.detail_record_id,
            {bid} AS build_id,
            p.entity_id,
            p.detail_kind,
            p.game_version,
            p.context,
            p.upgrade_level,
            p.affinity,
            p.base_json,
            p.multipliers_json,
            p.scaling_json,
            json_object(
                '_ov_patch', 1,
                'base', bd.computed_json,
                'meta', p.computed_meta_json,
                'ov', p.row_overrides_json,
                'rm', p.row_removed_json
            ) AS computed_json,
            p.effects_json,
            COALESCE(sp.payload_json, '[]') AS source_refs_json,
            p.visibility,
            p.record_hash,
            p.record_key
        FROM main.ov_detail_record_patches AS p
        JOIN base.detail_records AS bd ON bd.build_id = {base_bid}
                                      AND bd.entity_id = p.base_entity_id
                                      AND bd.context = p.context
                                      AND bd.detail_kind = p.detail_kind
        LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = p.source_ref_id
            """
            if has_dr_patches
            else ""
        )
        v2_sql = f"""
        CREATE TEMP VIEW detail_records AS
        SELECT
            d.detail_record_id,
            {bid} AS build_id,
            m.entity_id AS entity_id,
            d.detail_kind,
            d.game_version,
            d.context,
            d.upgrade_level,
            d.affinity,
            d.base_json,
            d.multipliers_json,
            d.scaling_json,
            d.computed_json,
            d.effects_json,
            COALESCE(sp.payload_json, d.source_refs_json) AS source_refs_json,
            d.visibility,
            d.record_hash,
            d.record_key
        FROM main.ov_members AS m
        JOIN base.detail_records AS d ON d.build_id = {base_bid} AND d.entity_id = m.base_entity_id
        LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = m.source_ref_id
        WHERE m.storage_mode IN ('inherited_full', 'field_override')
          AND NOT EXISTS (
              SELECT 1 FROM main.ov_detail_records_excluded AS ex
              WHERE ex.entity_id = m.entity_id AND ex.context = d.context AND ex.detail_kind = d.detail_kind
          )
        {dr_patch_union}
        UNION ALL
        SELECT
            l.detail_record_id,
            {bid} AS build_id,
            l.entity_id,
            l.detail_kind,
            l.game_version,
            l.context,
            l.upgrade_level,
            l.affinity,
            l.base_json,
            l.multipliers_json,
            l.scaling_json,
            l.computed_json,
            l.effects_json,
            COALESCE(sp.payload_json, l.source_refs_json) AS source_refs_json,
            l.visibility,
            l.record_hash,
            l.record_key
        FROM main.ov_detail_records_local AS l
        LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = l.source_ref_id;

        CREATE TEMP VIEW recipes AS
        SELECT
            r.recipe_id,
            {bid} AS build_id,
            r.output_entity_id,
            r.output_game_id,
            r.output_name_zh,
            r.output_name_en,
            r.output_quantity,
            r.game_version,
            r.unlock_event_flag,
            r.unlock_status,
            r.unlock_entity_id,
            COALESCE(sp.payload_json, r.source_refs_json) AS source_refs_json,
            r.visibility,
            r.recipe_hash
        FROM base.recipes AS r
        JOIN main.ov_members AS m ON m.base_entity_id = r.output_entity_id
                                  AND m.storage_mode IN ('inherited_full', 'field_override')
        LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = m.source_ref_id
        WHERE r.build_id = {base_bid}
          AND NOT EXISTS (
              SELECT 1 FROM main.ov_recipes_removed AS rm WHERE rm.recipe_id = r.recipe_id
          )
        UNION ALL
        SELECT
            l.recipe_id,
            {bid} AS build_id,
            l.output_entity_id,
            l.output_game_id,
            l.output_name_zh,
            l.output_name_en,
            l.output_quantity,
            l.game_version,
            l.unlock_event_flag,
            l.unlock_status,
            l.unlock_entity_id,
            COALESCE(sp.payload_json, l.source_refs_json) AS source_refs_json,
            l.visibility,
            l.recipe_hash
        FROM main.ov_recipes_local AS l
        LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = l.source_ref_id;

        CREATE TEMP VIEW recipe_ingredients AS
        SELECT
            ri.relation_id,
            {bid} AS build_id,
            ri.recipe_id,
            ri.source_entity_id,
            ri.target_entity_id,
            ri.relation_type,
            ri.quantity,
            ri.output_quantity,
            ri.game_version,
            ri.unlock_event_flag,
            COALESCE(sp.payload_json, ri.source_refs_json) AS source_refs_json,
            ri.visibility,
            ri.edge_hash
        FROM base.recipe_ingredients AS ri
        JOIN main.ov_members AS sm ON sm.base_entity_id = ri.source_entity_id
                                   AND sm.storage_mode IN ('inherited_full', 'field_override')
        JOIN main.ov_members AS tm ON tm.base_entity_id = ri.target_entity_id
                                   AND tm.storage_mode IN ('inherited_full', 'field_override')
        LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = tm.source_ref_id
        WHERE ri.build_id = {base_bid}
          AND NOT EXISTS (
              SELECT 1 FROM main.ov_recipe_ingredients_removed AS rm WHERE rm.relation_id = ri.relation_id
          )
        UNION ALL
        SELECT
            l.relation_id,
            {bid} AS build_id,
            l.recipe_id,
            l.source_entity_id,
            l.target_entity_id,
            l.relation_type,
            l.quantity,
            l.output_quantity,
            l.game_version,
            l.unlock_event_flag,
            COALESCE(sp.payload_json, l.source_refs_json) AS source_refs_json,
            l.visibility,
            l.edge_hash
        FROM main.ov_recipe_ingredients_local AS l
        LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = l.source_ref_id;
        """
        connection.executescript(v2_sql)
        resolved["views_sql"] = views_sql + "\n" + v2_sql
    else:
        resolved["views_sql"] = views_sql

    return resolved


_OVERLAY_RUNTIME_DDL_COMMON = """
PRAGMA foreign_keys = ON;

CREATE TABLE build_manifest (
    build_id TEXT PRIMARY KEY,
    schema_version INTEGER NOT NULL,
    manifest_sha256 TEXT NOT NULL UNIQUE,
    manifest_json TEXT NOT NULL
);

CREATE TABLE ov_binding (
    format_version INTEGER NOT NULL,
    dataset_id TEXT NOT NULL,
    release_version TEXT NOT NULL,
    mode TEXT NOT NULL,
    rules_version TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    base_release_json TEXT NOT NULL,
    base_build_id TEXT NOT NULL,
    base_database_sha256 TEXT NOT NULL,
    baseline_manifest_sha256 TEXT
);

CREATE TABLE ov_source_defaults (
    defaults_json TEXT NOT NULL
);

CREATE TABLE ov_field_defaults (
    field_name TEXT PRIMARY KEY,
    rule_kind TEXT NOT NULL CHECK (rule_kind IN ('const', 'clear', 'derive_zh_norm')),
    value_json TEXT
);

CREATE TABLE ov_source_pool (
    ref_id INTEGER PRIMARY KEY AUTOINCREMENT,
    digest TEXT NOT NULL UNIQUE,
    payload_json TEXT NOT NULL
);

CREATE TABLE ov_members (
    entity_id TEXT PRIMARY KEY,
    base_entity_id TEXT,
    storage_mode TEXT NOT NULL CHECK (storage_mode IN ('inherited_full', 'field_override', 'local_full', 'standalone_unverified', 'tombstone')),
    diff_status TEXT NOT NULL,
    mapping_status TEXT NOT NULL,
    reuse_reason TEXT NOT NULL,
    source_ref_id INTEGER REFERENCES ov_source_pool(ref_id)
);
CREATE INDEX idx_ov_members_mode ON ov_members(storage_mode, base_entity_id);
CREATE INDEX idx_ov_members_base ON ov_members(base_entity_id);

CREATE TABLE ov_entity_patches (
    entity_id TEXT PRIMARY KEY REFERENCES ov_members(entity_id),
    patch_json TEXT NOT NULL,
    cleared_fields_json TEXT NOT NULL
);

CREATE TABLE ov_entity_field_overrides (
    entity_id TEXT NOT NULL REFERENCES ov_members(entity_id),
    field_name TEXT NOT NULL,
    op TEXT NOT NULL CHECK (op IN ('set', 'clear', 'uncollected', 'absent', 'removed')),
    value_kind TEXT NOT NULL DEFAULT 'literal',
    value_sha256 TEXT,
    PRIMARY KEY (entity_id, field_name)
);

CREATE TABLE ov_entity_local (
    entity_id TEXT PRIMARY KEY REFERENCES ov_members(entity_id),
    game_id TEXT,
    entity_type TEXT NOT NULL,
    subcategory TEXT NOT NULL,
    name_zh TEXT,
    name_en TEXT,
    name_zh_normalized TEXT,
    name_en_normalized TEXT,
    identity_id TEXT,
    form_id TEXT,
    identity_primary INTEGER NOT NULL CHECK (identity_primary IN (0, 1)),
    is_dlc INTEGER CHECK (is_dlc IN (0, 1)),
    description TEXT,
    verification_status TEXT NOT NULL,
    source_refs_json TEXT NOT NULL
);
CREATE INDEX idx_ov_entity_local_type ON ov_entity_local(entity_type);
CREATE INDEX idx_ov_entity_local_identity ON ov_entity_local(identity_id);
CREATE INDEX idx_ov_entity_local_name_zh ON ov_entity_local(name_zh_normalized);
CREATE INDEX idx_ov_entity_local_name_en ON ov_entity_local(name_en_normalized);

CREATE TABLE ov_alias_removed (
    entity_id TEXT NOT NULL,
    alias_type TEXT NOT NULL,
    normalized_alias TEXT NOT NULL,
    PRIMARY KEY (entity_id, alias_type, normalized_alias)
);

CREATE TABLE ov_alias_local (
    alias_id TEXT PRIMARY KEY,
    entity_id TEXT NOT NULL,
    alias TEXT NOT NULL,
    normalized_alias TEXT NOT NULL,
    alias_type TEXT NOT NULL
);
CREATE INDEX idx_ov_alias_local_entity ON ov_alias_local(entity_id);
CREATE INDEX idx_ov_alias_local_norm ON ov_alias_local(normalized_alias);

CREATE TABLE ov_stats_excluded (
    entity_id TEXT NOT NULL,
    context TEXT NOT NULL,
    PRIMARY KEY (entity_id, context)
);

CREATE TABLE ov_stats_local (
    stat_id TEXT PRIMARY KEY,
    entity_id TEXT NOT NULL,
    game_version TEXT NOT NULL,
    context TEXT NOT NULL,
    damage_types_json TEXT,
    requirements_json TEXT,
    scaling_json TEXT,
    weight REAL,
    fp_cost REAL,
    stamina_cost REAL,
    status_buildup_json TEXT,
    upgrade_level INTEGER,
    affinity TEXT,
    source_ref_id INTEGER REFERENCES ov_source_pool(ref_id),
    source_refs_json TEXT NOT NULL
);
CREATE INDEX idx_ov_stats_local_ent ON ov_stats_local(entity_id, context);

CREATE TABLE ov_acquisitions_removed (
    acquisition_id TEXT PRIMARY KEY
);

CREATE TABLE ov_acquisitions_local (
    acquisition_id TEXT PRIMARY KEY,
    entity_id TEXT NOT NULL,
    region TEXT,
    location TEXT,
    acquisition_type TEXT NOT NULL,
    source_entity_id TEXT,
    requirements_json TEXT,
    prerequisites_json TEXT,
    earliest_stage TEXT,
    is_repeatable INTEGER,
    local_param_row_id TEXT NOT NULL,
    source_flag_id TEXT,
    source_record_id TEXT NOT NULL,
    source_tags_json TEXT NOT NULL,
    verification_status TEXT NOT NULL,
    source_ref_id INTEGER REFERENCES ov_source_pool(ref_id),
    source_refs_json TEXT NOT NULL
);
CREATE INDEX idx_ov_acq_local_ent ON ov_acquisitions_local(entity_id);

CREATE TABLE ov_acquisitions_linked (
    acquisition_id TEXT PRIMARY KEY,
    base_acquisition_id TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    link_kind TEXT NOT NULL CHECK (link_kind IN ('map_lot_ref', 'merchant_ref', 'merchant_unlock_patch')),
    slot_or_cost_type TEXT NOT NULL,
    output_quantity INTEGER NOT NULL DEFAULT 1,
    is_repeatable INTEGER NOT NULL DEFAULT 0,
    source_flag_override TEXT,
    prerequisites_override_json TEXT,
    source_ref_id INTEGER REFERENCES ov_source_pool(ref_id),
    match_basis TEXT NOT NULL
);
CREATE INDEX idx_ov_acq_linked_ent ON ov_acquisitions_linked(entity_id);
CREATE INDEX idx_ov_acq_linked_base ON ov_acquisitions_linked(base_acquisition_id);

CREATE TABLE ov_acquisitions_linked_v2 (
    acquisition_id TEXT PRIMARY KEY,
    base_acquisition_id TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    link_kind TEXT NOT NULL CHECK (link_kind IN ('route_inherit_v2', 'route_partial_v2')),
    slot_or_cost_type TEXT NOT NULL,
    output_quantity INTEGER NOT NULL DEFAULT 1,
    is_repeatable INTEGER,
    region_mode TEXT NOT NULL DEFAULT 'inherit' CHECK (region_mode IN ('inherit', 'set', 'clear', 'uncovered')),
    region_val TEXT,
    location_mode TEXT NOT NULL DEFAULT 'inherit' CHECK (location_mode IN ('inherit', 'set', 'clear', 'uncovered')),
    location_val TEXT,
    acquisition_type_override TEXT,
    source_entity_mode TEXT NOT NULL DEFAULT 'inherit' CHECK (source_entity_mode IN ('inherit', 'set', 'clear', 'uncovered')),
    source_entity_val TEXT,
    earliest_stage_mode TEXT NOT NULL DEFAULT 'inherit' CHECK (earliest_stage_mode IN ('inherit', 'set', 'clear', 'uncovered')),
    earliest_stage_val TEXT,
    requirements_mode TEXT NOT NULL DEFAULT 'inherit' CHECK (requirements_mode IN ('inherit', 'set', 'clear', 'uncovered')),
    requirements_override_json TEXT,
    prerequisites_mode TEXT NOT NULL DEFAULT 'inherit' CHECK (prerequisites_mode IN ('inherit', 'set', 'clear', 'uncovered')),
    prerequisites_override_json TEXT,
    source_flag_override TEXT,
    source_record_id TEXT,
    source_tags_json TEXT,
    verification_status TEXT,
    source_ref_id INTEGER REFERENCES ov_source_pool(ref_id),
    dual_evidence_json TEXT NOT NULL DEFAULT '{}',
    match_basis TEXT NOT NULL
);
CREATE INDEX idx_ov_acq_linked_v2_ent ON ov_acquisitions_linked_v2(entity_id);
CREATE INDEX idx_ov_acq_linked_v2_base ON ov_acquisitions_linked_v2(base_acquisition_id);

CREATE TABLE ov_acquisition_decisions (
    route_key TEXT PRIMARY KEY,
    entity_id TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('inherit', 'partial_override', 'local_only', 'removed', 'unresolved')),
    base_acquisition_id TEXT,
    mod_acquisition_id TEXT,
    reason TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX idx_ov_acq_decisions_ent ON ov_acquisition_decisions(entity_id);

CREATE TABLE ov_chunks_inherited (
    base_chunk_id TEXT PRIMARY KEY,
    chunk_id TEXT NOT NULL UNIQUE,
    evidence_id TEXT NOT NULL UNIQUE,
    entity_id TEXT NOT NULL,
    category_override TEXT,
    document_ids_json TEXT,
    document_spans_json TEXT,
    entity_ids_json TEXT,
    game_version_override TEXT,
    data_version_override TEXT,
    has_is_dlc_override INTEGER NOT NULL DEFAULT 0,
    is_dlc_override INTEGER,
    source_ref_id INTEGER REFERENCES ov_source_pool(ref_id),
    sources_json TEXT NOT NULL
);
CREATE INDEX idx_ov_chunks_inh_ent ON ov_chunks_inherited(entity_id);

CREATE TABLE ov_chunks_local (
    chunk_id TEXT PRIMARY KEY,
    evidence_id TEXT NOT NULL UNIQUE,
    content_type TEXT NOT NULL,
    category TEXT NOT NULL,
    subcategory TEXT NOT NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    language TEXT NOT NULL,
    document_ids_json TEXT NOT NULL,
    document_spans_json TEXT NOT NULL,
    overlap_document_ids_json TEXT NOT NULL,
    sequence_index INTEGER NOT NULL,
    sequence_count INTEGER NOT NULL,
    scene_id TEXT,
    speaker TEXT,
    entity_ids_json TEXT NOT NULL,
    evidence_kind TEXT NOT NULL,
    evidence_strength TEXT NOT NULL,
    source_ref_id INTEGER REFERENCES ov_source_pool(ref_id),
    sources_json TEXT NOT NULL,
    game_version TEXT,
    data_version TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    is_dlc INTEGER,
    publicly_releasable INTEGER NOT NULL
);

CREATE TABLE ov_chunk_entities_local (
    chunk_id TEXT NOT NULL REFERENCES ov_chunks_local(chunk_id),
    entity_id TEXT NOT NULL,
    method TEXT NOT NULL,
    matched_value TEXT NOT NULL,
    confidence REAL NOT NULL,
    PRIMARY KEY (chunk_id, entity_id)
);
CREATE INDEX idx_ov_ce_local_ent ON ov_chunk_entities_local(entity_id);

CREATE VIRTUAL TABLE ov_chunks_fts USING fts5(
    chunk_id UNINDEXED,
    text,
    content='ov_chunks_local',
    content_rowid='rowid'
);

CREATE TABLE ov_sources_local (
    source_key TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    path TEXT NOT NULL,
    dataset TEXT,
    file TEXT,
    license TEXT NOT NULL,
    repository_url TEXT,
    revision TEXT NOT NULL,
    captured_at TEXT,
    game_version TEXT,
    usage_restrictions TEXT NOT NULL,
    record_ids_json TEXT NOT NULL,
    table_name TEXT,
    url TEXT NOT NULL
);

CREATE TABLE ov_facts_local (
    fact_id TEXT PRIMARY KEY,
    entity_id TEXT NOT NULL,
    fact_type TEXT NOT NULL,
    theme TEXT,
    subtype TEXT,
    relation TEXT,
    basis TEXT,
    evidence TEXT,
    include_in_build INTEGER,
    payload_json TEXT NOT NULL,
    source_refs_json TEXT NOT NULL
);

CREATE TABLE ov_relations_local (
    relationship_id TEXT PRIMARY KEY,
    source_entity_id TEXT NOT NULL,
    target_entity_id TEXT NOT NULL,
    relationship_type TEXT NOT NULL,
    relationship_category TEXT NOT NULL,
    directionality TEXT NOT NULL,
    confidence REAL NOT NULL,
    certainty TEXT NOT NULL,
    assertion_type TEXT NOT NULL,
    inference_note TEXT,
    event_name TEXT,
    evidence_json TEXT NOT NULL,
    source_refs_json TEXT NOT NULL
);

CREATE TABLE ov_skill_reference_values_local (
    reference_id TEXT PRIMARY KEY,
    skill_entity_id TEXT NOT NULL,
    weapon_entity_id TEXT,
    action_label TEXT NOT NULL,
    fp_cost_display TEXT,
    poise_display TEXT,
    attack_display TEXT,
    special_modifier_display TEXT,
    stance_damage_display TEXT,
    damage_type_display TEXT,
    notes TEXT,
    game_version TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    source_credit TEXT NOT NULL,
    verification_status TEXT NOT NULL,
    source_refs_json TEXT NOT NULL
);

CREATE TABLE ov_wsr_removed (
    weapon_entity_id TEXT NOT NULL,
    skill_entity_id TEXT NOT NULL,
    binding_kind TEXT NOT NULL,
    PRIMARY KEY (weapon_entity_id, skill_entity_id, binding_kind)
);

CREATE TABLE ov_wsr_local (
    relation_id TEXT PRIMARY KEY,
    weapon_entity_id TEXT NOT NULL,
    skill_entity_id TEXT NOT NULL,
    binding_kind TEXT NOT NULL,
    is_primary INTEGER NOT NULL,
    slot_role TEXT NOT NULL,
    is_default INTEGER NOT NULL,
    is_replaceable INTEGER NOT NULL,
    compatibility_category TEXT,
    resolution_status TEXT NOT NULL,
    gem_entity_ids_json TEXT NOT NULL,
    source_ref_id INTEGER REFERENCES ov_source_pool(ref_id),
    source_refs_json TEXT NOT NULL
);
CREATE INDEX idx_ov_wsr_local_w ON ov_wsr_local(weapon_entity_id);
CREATE INDEX idx_ov_wsr_local_s ON ov_wsr_local(skill_entity_id);

CREATE TABLE ov_drops_removed (
    creature_entity_id TEXT NOT NULL,
    item_entity_id TEXT NOT NULL,
    PRIMARY KEY (creature_entity_id, item_entity_id)
);

CREATE TABLE ov_drops_local (
    relation_id TEXT PRIMARY KEY,
    creature_entity_id TEXT NOT NULL,
    item_entity_id TEXT NOT NULL,
    relation TEXT NOT NULL,
    npc_param_ids_json TEXT NOT NULL,
    item_lot_ids_json TEXT NOT NULL,
    source_ref_id INTEGER REFERENCES ov_source_pool(ref_id),
    source_refs_json TEXT NOT NULL
);
"""

_OVERLAY_RUNTIME_DDL_V2 = """
CREATE TABLE ov_detail_records_excluded (
    entity_id TEXT NOT NULL,
    context TEXT NOT NULL,
    detail_kind TEXT NOT NULL,
    PRIMARY KEY (entity_id, context, detail_kind)
);

CREATE TABLE ov_detail_record_patches (
    detail_record_id TEXT PRIMARY KEY,
    entity_id TEXT NOT NULL,
    detail_kind TEXT NOT NULL,
    game_version TEXT NOT NULL,
    context TEXT NOT NULL,
    upgrade_level INTEGER,
    affinity TEXT,
    base_entity_id TEXT NOT NULL,
    base_json TEXT NOT NULL,
    multipliers_json TEXT NOT NULL,
    scaling_json TEXT NOT NULL,
    computed_meta_json TEXT NOT NULL,
    row_overrides_json TEXT NOT NULL,
    row_removed_json TEXT NOT NULL,
    inherited_row_count INTEGER NOT NULL DEFAULT 0,
    overridden_row_count INTEGER NOT NULL DEFAULT 0,
    removed_row_count INTEGER NOT NULL DEFAULT 0,
    effects_json TEXT NOT NULL,
    source_ref_id INTEGER REFERENCES ov_source_pool(ref_id),
    visibility TEXT NOT NULL,
    record_hash TEXT NOT NULL,
    record_key TEXT NOT NULL UNIQUE
);
CREATE INDEX idx_ov_drp_ent ON ov_detail_record_patches(entity_id, context);

CREATE TABLE ov_detail_records_local (
    detail_record_id TEXT PRIMARY KEY,
    entity_id TEXT NOT NULL,
    detail_kind TEXT NOT NULL,
    game_version TEXT NOT NULL,
    context TEXT NOT NULL,
    upgrade_level INTEGER,
    affinity TEXT,
    base_json TEXT NOT NULL,
    multipliers_json TEXT NOT NULL,
    scaling_json TEXT NOT NULL,
    computed_json TEXT,
    effects_json TEXT NOT NULL,
    source_ref_id INTEGER REFERENCES ov_source_pool(ref_id),
    source_refs_json TEXT NOT NULL,
    visibility TEXT NOT NULL,
    record_hash TEXT NOT NULL,
    record_key TEXT NOT NULL UNIQUE
);
CREATE INDEX idx_ov_dr_local_ent ON ov_detail_records_local(entity_id, context);

CREATE TABLE ov_recipes_removed (
    recipe_id TEXT PRIMARY KEY
);

CREATE TABLE ov_recipes_local (
    recipe_id TEXT PRIMARY KEY,
    output_entity_id TEXT NOT NULL,
    output_game_id TEXT NOT NULL,
    output_name_zh TEXT,
    output_name_en TEXT,
    output_quantity INTEGER NOT NULL,
    game_version TEXT NOT NULL,
    unlock_event_flag INTEGER,
    unlock_status TEXT NOT NULL,
    unlock_entity_id TEXT,
    source_ref_id INTEGER REFERENCES ov_source_pool(ref_id),
    source_refs_json TEXT NOT NULL,
    visibility TEXT NOT NULL,
    recipe_hash TEXT NOT NULL
);

CREATE TABLE ov_recipe_ingredients_removed (
    relation_id TEXT PRIMARY KEY
);

CREATE TABLE ov_recipe_ingredients_local (
    relation_id TEXT PRIMARY KEY,
    recipe_id TEXT NOT NULL,
    source_entity_id TEXT NOT NULL,
    target_entity_id TEXT NOT NULL,
    relation_type TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    output_quantity INTEGER NOT NULL,
    game_version TEXT NOT NULL,
    unlock_event_flag INTEGER,
    source_ref_id INTEGER REFERENCES ov_source_pool(ref_id),
    source_refs_json TEXT NOT NULL,
    visibility TEXT NOT NULL,
    edge_hash TEXT NOT NULL
);

CREATE TABLE entry_enrichments (
    entity_id TEXT NOT NULL,
    build_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('geography', 'biography', 'reviewed_dialogue', 'dialogue_archive', 'dataset_diff', 'starting_class', 'mechanic')),
    section_json TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility = 'local_only'),
    PRIMARY KEY (build_id, entity_id, kind)
);
"""


def _intern_source_refs(
    db: sqlite3.Connection,
    cache: dict[str, int],
    refs: Sequence[Mapping[str, Any]] | None,
    defaults: Mapping[str, Any] | None = None,
) -> tuple[int | None, str]:
    if refs is None:
        return None, "[]"
    compacted = compact_source_refs(refs, defaults)
    payload = canonical_json(compacted)
    digest = sha256_text(payload)
    ref_id = cache.get(digest)
    if ref_id is None:
        cur = db.execute(
            "INSERT INTO ov_source_pool(digest, payload_json) VALUES(?, ?)",
            (digest, payload),
        )
        ref_id = int(cur.lastrowid)
        cache[digest] = ref_id
    return ref_id, payload


def build_overlay_runtime_db(
    *,
    output_root: Path,
    base_db_path: Path,
    base_build_id: str,
    base_db_sha256: str,
    schema_version: int,
    spec: Mapping[str, Any],
    baseline_manifest_path: Path | None = None,
    baseline_manifest_sha256: str | None = None,
    rag_manifest_path: Path | None = None,
    extra_build_salt: str = "",
) -> dict[str, Any]:
    """Build a sparse overlay runtime database (RAG v1 or Detail v2) + current-manifest.json."""
    if schema_version not in (1, 2):
        raise ValueError("schema_version must be 1 or 2")

    dataset_id = str(spec["dataset_id"])
    release_version = str(spec["release_version"])
    mode = str(spec.get("mode") or "standard")
    rules_version = str(spec["rules_version"])
    base_release = dict(spec["base_release"])

    output_root = output_root.resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    base_db_resolved = base_db_path.resolve()
    if sha256_file(base_db_resolved) != base_db_sha256:
        raise OverlayBaselineError("base_db_sha256 mismatch while building overlay")

    rag_baseline: dict[str, str] | None = None
    if schema_version == 2 and rag_manifest_path is not None:
        rm = json.loads(rag_manifest_path.read_text(encoding="utf-8"))
        rag_baseline = {
            "build_id": str(rm["active_build_id"]),
            "database_sha256": str(rm["database_sha256"]),
        }

    # Compute deterministic build_id from semantic payload
    rel_base_db = relative_base_path(base_db_resolved, output_root)

    fmt_version = int(spec.get("overlay_format_version") or OVERLAY_FORMAT_VERSION)
    if fmt_version not in SUPPORTED_OVERLAY_FORMAT_VERSIONS:
        raise ValueError(f"unsupported overlay format version: {fmt_version}")

    overlay_base_meta: dict[str, Any] = {
        "format_version": fmt_version,
        "release": base_release,
        "build_id": base_build_id,
        "database_path": rel_base_db,
        "database_sha256": base_db_sha256,
        "rules_version": rules_version,
        "mode": mode,
    }
    if baseline_manifest_path is not None and baseline_manifest_sha256 is not None:
        rel_bm = relative_base_path(baseline_manifest_path, output_root)
        overlay_base_meta["baseline_manifest_path"] = rel_bm
        overlay_base_meta["baseline_manifest_sha256"] = baseline_manifest_sha256

    manifest_payload: dict[str, Any] = {
        "dataset_id": dataset_id,
        "release_version": release_version,
        "mode": mode,
        "overlay_mode": True,
        "overlay_format_version": fmt_version,
        "rules_version": rules_version,
        "schema_version": schema_version,
        "overlay_base": overlay_base_meta,
        "salt": extra_build_salt,
    }
    if rag_baseline is not None:
        manifest_payload["rag_baseline"] = rag_baseline

    serialized = canonical_json(manifest_payload)
    manifest_sha = sha256_text(serialized)
    prefix = "p1" if schema_version == 1 else "p5"
    build_id = f"{prefix}-{manifest_sha[:16]}"

    db_path = output_root / build_id / "knowledge.sqlite3"
    db_path.parent.mkdir(parents=True, exist_ok=False)

    # Read base chunk IDs/entity map so inherited chunks bind strictly to base.chunks
    base_uri = base_db_resolved.as_uri() + "?mode=ro"
    base_chunks_by_entity: dict[str, list[dict[str, Any]]] = {}
    base_entities_set: set[str] = set()
    with closing(sqlite3.connect(base_uri, uri=True)) as bdb:
        bdb.row_factory = sqlite3.Row
        for r in bdb.execute("SELECT entity_id FROM entities WHERE build_id=?", (base_build_id,)):
            base_entities_set.add(str(r["entity_id"]))
        for r in bdb.execute(
            "SELECT ce.entity_id, c.chunk_id, c.evidence_id, c.title, c.text, c.is_dlc "
            "FROM chunk_entities ce JOIN chunks c ON c.build_id=ce.build_id AND c.chunk_id=ce.chunk_id "
            "WHERE ce.build_id=? ORDER BY ce.entity_id, c.chunk_id",
            (base_build_id,),
        ):
            base_chunks_by_entity.setdefault(str(r["entity_id"]), []).append(dict(r))

    src_cache: dict[str, int] = {}
    src_defaults = dict(spec.get("source_defaults") or {
        "dataset": dataset_id,
        "kind": "fact",
        "license": "专有游戏与 Mod 内容",
        "usage_restrictions": "local-full",
        "captured_at": "2026-12-20",
        "game_version": release_version,
        "revision": release_version,
        "repository_url": None,
    })

    with closing(sqlite3.connect(db_path)) as db, db:
        db.executescript(_OVERLAY_RUNTIME_DDL_COMMON)
        if schema_version == 2:
            db.executescript(_OVERLAY_RUNTIME_DDL_V2)

        db.execute("INSERT INTO ov_source_defaults VALUES(?)", (canonical_json(src_defaults),))
        for fname, rule in sorted((spec.get("field_defaults") or {}).items()):
            if fname not in ENTITY_OVERLAY_FIELDS:
                raise ValueError(f"unknown field_defaults field: {fname}")
            rk = str(rule["rule_kind"])
            vjson = canonical_json(rule.get("value")) if rule.get("value") is not None else None
            db.execute("INSERT INTO ov_field_defaults VALUES(?,?,?)", (fname, rk, vjson))
        db.execute(
            "INSERT INTO build_manifest VALUES(?,?,?,?)",
            (build_id, schema_version, manifest_sha, serialized),
        )
        db.execute(
            "INSERT INTO ov_binding VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                fmt_version,
                dataset_id,
                release_version,
                mode,
                rules_version,
                schema_version,
                canonical_json(base_release),
                base_build_id,
                base_db_sha256,
                baseline_manifest_sha256,
            ),
        )

        # 1. Members
        members_by_id: dict[str, dict[str, Any]] = {}
        for m in spec.get("members") or ():
            smode = str(m["storage_mode"])
            if smode not in VALID_STORAGE_MODES:
                raise ValueError(f"invalid storage_mode: {smode}")
            eid = str(m["entity_id"])
            beid = m.get("base_entity_id")
            if smode in ("inherited_full", "field_override") and (not beid or beid not in base_entities_set):
                raise OverlayBaselineError(f"inherited/override member {eid} missing base_entity_id {beid} in base DB")
            ref_id, _ = _intern_source_refs(db, src_cache, m.get("source_refs"), src_defaults)
            db.execute(
                "INSERT INTO ov_members VALUES(?,?,?,?,?,?,?)",
                (
                    eid,
                    beid,
                    smode,
                    str(m["diff_status"]),
                    str(m["mapping_status"]),
                    str(m.get("reuse_reason") or ""),
                    ref_id,
                ),
            )
            members_by_id[eid] = dict(m)

        # 2. Field overrides (strictly sparse; audit table stores metadata/digest only, NEVER duplicating value_json!)
        for eid, overrides in sorted((spec.get("entity_field_overrides") or {}).items()):
            patch_map: dict[str, Any] = {}
            clear_map: dict[str, str] = {}
            for fname, op_val in sorted(overrides.items()):
                if fname not in ENTITY_OVERLAY_FIELDS:
                    raise ValueError(f"unknown entity overlay field: {fname}")
                op, val = op_val
                if op not in VALID_FIELD_OPS:
                    raise ValueError(f"invalid field op: {op}")
                if op == FIELD_OP_SET:
                    patch_map[fname] = val
                    if isinstance(val, dict) and "_ref" in val:
                        ref_t = str(val.get("_ref"))
                        vkind = (
                            f"{ref_t}:pure" if int(val.get("pure", 0)) == 1 else f"{ref_t}:partial"
                        )
                    else:
                        vkind = "literal"
                    vsha = sha256_text(canonical_json(val))
                else:
                    clear_map[fname] = op
                    vkind = op
                    vsha = None
                db.execute(
                    "INSERT INTO ov_entity_field_overrides VALUES(?,?,?,?,?)",
                    (eid, fname, op, vkind, vsha),
                )
            db.execute(
                "INSERT INTO ov_entity_patches VALUES(?,?,?)",
                (eid, canonical_json(patch_map), canonical_json(clear_map)),
            )

        # 3. Local entities (local_full & standalone_unverified)
        # Source refs are resolved via ov_members.source_ref_id -> ov_source_pool (zero duplicate JSON here!)
        for ent in spec.get("local_entities") or ():
            eid = str(ent["entity_id"])
            db.execute(
                "INSERT INTO ov_entity_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    eid,
                    ent.get("game_id"),
                    str(ent["entity_type"]),
                    str(ent["subcategory"]),
                    ent.get("name_zh"),
                    ent.get("name_en"),
                    ent.get("name_zh_normalized"),
                    ent.get("name_en_normalized"),
                    ent.get("identity_id"),
                    ent.get("form_id"),
                    int(ent.get("identity_primary", 1)),
                    ent.get("is_dlc"),
                    ent.get("description"),
                    str(ent.get("verification_status") or "verified"),
                    "[]",
                ),
            )

        # 4. Alias deltas
        alias_deltas = spec.get("alias_deltas") or {}
        for rem in alias_deltas.get("removed") or ():
            db.execute(
                "INSERT OR IGNORE INTO ov_alias_removed VALUES(?,?,?)",
                (str(rem["entity_id"]), str(rem["alias_type"]), str(rem["normalized_alias"])),
            )
        for add in alias_deltas.get("added") or ():
            db.execute(
                "INSERT OR IGNORE INTO ov_alias_local VALUES(?,?,?,?,?)",
                (
                    str(add["alias_id"]),
                    str(add["entity_id"]),
                    str(add["alias"]),
                    str(add["normalized_alias"]),
                    str(add["alias_type"]),
                ),
            )

        # 5. Stats deltas
        stats_deltas = spec.get("stats_deltas") or {}
        for ex in stats_deltas.get("excluded") or ():
            db.execute(
                "INSERT OR IGNORE INTO ov_stats_excluded VALUES(?,?)",
                (str(ex["entity_id"]), str(ex["context"])),
            )
        for st in stats_deltas.get("local") or ():
            ref_id, _ = _intern_source_refs(db, src_cache, st.get("source_refs"), src_defaults)
            db.execute(
                "INSERT INTO ov_stats_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    str(st["stat_id"]),
                    str(st["entity_id"]),
                    str(st["game_version"]),
                    str(st["context"]),
                    canonical_json(st["damage_types"]) if st.get("damage_types") is not None else None,
                    canonical_json(st["requirements"]) if st.get("requirements") is not None else None,
                    canonical_json(st["scaling"]) if st.get("scaling") is not None else None,
                    st.get("weight"),
                    st.get("fp_cost"),
                    st.get("stamina_cost"),
                    canonical_json(st["status_buildup"]) if st.get("status_buildup") is not None else None,
                    st.get("upgrade_level"),
                    st.get("affinity"),
                    ref_id,
                    "[]",
                ),
            )

        # 6. Acquisitions deltas (removed + verified business-key links + local unlinked/changed/ambiguous)
        acq_deltas = spec.get("acquisition_deltas") or {}
        for rem_id in acq_deltas.get("removed_ids") or ():
            db.execute("INSERT OR IGNORE INTO ov_acquisitions_removed VALUES(?)", (str(rem_id),))
        for ln in acq_deltas.get("linked") or ():
            ref_id, _ = _intern_source_refs(db, src_cache, ln.get("source_refs"), src_defaults)
            lk = str(ln["link_kind"])
            if lk in ("route_inherit_v2", "route_partial_v2"):
                db.execute(
                    "INSERT INTO ov_acquisitions_linked_v2 VALUES(" + ",".join("?" for _ in range(27)) + ")",
                    (
                        str(ln["acquisition_id"]),
                        str(ln["base_acquisition_id"]),
                        str(ln["entity_id"]),
                        lk,
                        str(ln.get("slot_or_cost_type") or "0"),
                        int(ln.get("output_quantity", 1)),
                        ln.get("is_repeatable"),
                        str(ln.get("region_mode") or "inherit"),
                        ln.get("region_val"),
                        str(ln.get("location_mode") or "inherit"),
                        ln.get("location_val"),
                        ln.get("acquisition_type_override"),
                        str(ln.get("source_entity_mode") or "inherit"),
                        ln.get("source_entity_val"),
                        str(ln.get("earliest_stage_mode") or "inherit"),
                        ln.get("earliest_stage_val"),
                        str(ln.get("requirements_mode") or "inherit"),
                        ln.get("requirements_override_json"),
                        str(ln.get("prerequisites_mode") or "inherit"),
                        ln.get("prerequisites_override_json"),
                        ln.get("source_flag_override"),
                        ln.get("source_record_id"),
                        ln.get("source_tags_json"),
                        ln.get("verification_status"),
                        ref_id,
                        str(ln.get("dual_evidence_json") or "{}"),
                        str(ln["match_basis"]),
                    ),
                )
            else:
                db.execute(
                    "INSERT INTO ov_acquisitions_linked VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        str(ln["acquisition_id"]),
                        str(ln["base_acquisition_id"]),
                        str(ln["entity_id"]),
                        lk,
                        str(ln["slot_or_cost_type"]),
                        int(ln.get("output_quantity", 1)),
                        int(ln.get("is_repeatable", 0)),
                        ln.get("source_flag_override"),
                        ln.get("prerequisites_override_json"),
                        ref_id,
                        str(ln["match_basis"]),
                    ),
                )
        for dec in acq_deltas.get("decisions") or ():
            db.execute(
                "INSERT OR REPLACE INTO ov_acquisition_decisions VALUES(?,?,?,?,?,?,?)",
                (
                    str(dec["route_key"]),
                    str(dec["entity_id"]),
                    str(dec["decision"]),
                    dec.get("base_acquisition_id"),
                    dec.get("mod_acquisition_id"),
                    str(dec["reason"]),
                    str(dec.get("evidence_json") or "{}"),
                ),
            )
        for acq in acq_deltas.get("added") or ():
            ref_id, _ = _intern_source_refs(db, src_cache, acq.get("source_refs"), src_defaults)
            db.execute(
                "INSERT INTO ov_acquisitions_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    str(acq["acquisition_id"]),
                    str(acq["entity_id"]),
                    acq.get("region"),
                    acq.get("location"),
                    str(acq["acquisition_type"]),
                    acq.get("source_entity_id"),
                    canonical_json(acq["requirements"]) if acq.get("requirements") is not None else None,
                    canonical_json(acq["prerequisites"]) if acq.get("prerequisites") is not None else None,
                    acq.get("earliest_stage"),
                    acq.get("is_repeatable"),
                    str(acq["local_param_row_id"]),
                    acq.get("source_flag_id"),
                    str(acq["source_record_id"]),
                    canonical_json(acq.get("source_tags") or []),
                    str(acq.get("verification_status") or "verified"),
                    ref_id,
                    "[]",
                ),
            )

        # 7. Chunks: inherited vs local
        local_chunk_entities: set[str] = set()
        for ch in spec.get("local_chunks") or ():
            eid = str(ch["entity_id"])
            local_chunk_entities.add(eid)
            title = str(ch["title"])
            text = str(ch["text"])
            ch_hash = sha256_text(f"{eid}|{text}")
            chunk_id = str(ch.get("chunk_id") or f"chunk:{ch_hash[:32]}")
            evidence_id = str(ch.get("evidence_id") or f"evidence:{ch_hash[:32]}")
            doc_id = f"{dataset_id}:entry:{eid}"
            ref_id, _ = _intern_source_refs(db, src_cache, ch.get("source_refs"), src_defaults)
            db.execute(
                "INSERT INTO ov_chunks_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    chunk_id,
                    evidence_id,
                    str(ch.get("content_type") or "item_description"),
                    str(ch.get("category") or "重回巅峰词条"),
                    str(ch["entity_type"]),
                    title,
                    text,
                    str(ch.get("language") or "zh-CN"),
                    canonical_json([doc_id]),
                    canonical_json([{"document_id": doc_id, "document_sequence": 0, "start": 0, "end": len(text)}]),
                    "[]",
                    0,
                    1,
                    None,
                    None,
                    canonical_json([eid]),
                    "original_text",
                    "direct",
                    ref_id,
                    "[]",
                    release_version,
                    f"overlay:{manifest_sha[:16]}",
                    "overlay-chunk-v1",
                    f"sha256:{ch_hash}",
                    ch.get("is_dlc"),
                    int(ch.get("publicly_releasable", 0)),
                ),
            )
            db.execute(
                "INSERT INTO ov_chunk_entities_local VALUES(?,?,?,?,?)",
                (chunk_id, eid, "direct", title, 1.0),
            )

        # Explicit inherited chunks list (or auto-bind for inherited_full entities without local chunks)
        inherited_chunks_spec = spec.get("inherited_chunks")
        if inherited_chunks_spec is not None:
            for ic in inherited_chunks_spec:
                ref_id, _ = _intern_source_refs(db, src_cache, ic.get("source_refs"), src_defaults)
                db.execute(
                    "INSERT INTO ov_chunks_inherited VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        str(ic["base_chunk_id"]),
                        str(ic.get("chunk_id") or ic["base_chunk_id"]),
                        str(ic.get("evidence_id") or ic.get("base_evidence_id") or ic["base_chunk_id"]),
                        str(ic["entity_id"]),
                        ic.get("category_override"),
                        canonical_json(ic["document_ids"]) if ic.get("document_ids") is not None else None,
                        canonical_json(ic["document_spans"]) if ic.get("document_spans") is not None else None,
                        canonical_json(ic["entity_ids"]) if ic.get("entity_ids") is not None else None,
                        ic.get("game_version_override"),
                        ic.get("data_version_override"),
                        1 if "is_dlc_override" in ic else 0,
                        ic.get("is_dlc_override"),
                        ref_id,
                        "[]",
                    ),
                )
        else:
            for eid, m in sorted(members_by_id.items()):
                if m["storage_mode"] != "inherited_full" or eid in local_chunk_entities:
                    continue
                beid = str(m["base_entity_id"])
                for bch in base_chunks_by_entity.get(beid, ()):
                    ref_id, _ = _intern_source_refs(db, src_cache, m.get("source_refs"), src_defaults)
                    doc_id = f"{dataset_id}:entry:{eid}"
                    db.execute(
                        "INSERT INTO ov_chunks_inherited VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            str(bch["chunk_id"]),
                            str(bch["chunk_id"]),
                            str(bch["evidence_id"]),
                            eid,
                            None,
                            canonical_json([doc_id]),
                            canonical_json([{"document_id": doc_id, "document_sequence": 0, "start": 0, "end": len(str(bch["text"]))}]),
                            canonical_json([eid]),
                            release_version,
                            f"overlay:{manifest_sha[:16]}",
                            0,
                            None,
                            ref_id,
                            "[]",
                        ),
                    )

        # 8. WSR & Drops deltas
        wsr_deltas = spec.get("wsr_deltas") or {}
        for rem in wsr_deltas.get("removed") or ():
            db.execute(
                "INSERT OR IGNORE INTO ov_wsr_removed VALUES(?,?,?)",
                (str(rem["weapon_entity_id"]), str(rem["skill_entity_id"]), str(rem["binding_kind"])),
            )
        for wsr in wsr_deltas.get("added") or ():
            ref_id, _ = _intern_source_refs(db, src_cache, wsr.get("source_refs"), src_defaults)
            db.execute(
                "INSERT INTO ov_wsr_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    str(wsr["relation_id"]),
                    str(wsr["weapon_entity_id"]),
                    str(wsr["skill_entity_id"]),
                    str(wsr["binding_kind"]),
                    int(wsr["is_primary"]),
                    str(wsr["slot_role"]),
                    int(wsr["is_default"]),
                    int(wsr["is_replaceable"]),
                    wsr.get("compatibility_category"),
                    str(wsr.get("resolution_status") or "resolved"),
                    canonical_json(wsr.get("gem_entity_ids") or []),
                    ref_id,
                    "[]",
                ),
            )

        drop_deltas = spec.get("drop_deltas") or {}
        for rem in drop_deltas.get("removed") or ():
            db.execute(
                "INSERT OR IGNORE INTO ov_drops_removed VALUES(?,?)",
                (str(rem["creature_entity_id"]), str(rem["item_entity_id"])),
            )
        for drp in drop_deltas.get("added") or ():
            ref_id, _ = _intern_source_refs(db, src_cache, drp.get("source_refs"), src_defaults)
            db.execute(
                "INSERT INTO ov_drops_local VALUES(?,?,?,?,?,?,?,?)",
                (
                    str(drp["relation_id"]),
                    str(drp["creature_entity_id"]),
                    str(drp["item_entity_id"]),
                    str(drp.get("relation") or "may_drop"),
                    canonical_json(drp.get("npc_param_ids") or []),
                    canonical_json(drp.get("item_lot_ids") or []),
                    ref_id,
                    "[]",
                ),
            )

        # 9. Schema v2 tables (detail_records, row-level patches, recipes, enrichments)
        if schema_version == 2:
            dr_overrides = spec.get("detail_record_overrides") or {}
            dr_patches = spec.get("detail_record_patches") or []
            dr_excluded = spec.get("detail_record_excluded") or []
            for ex in dr_excluded:
                db.execute(
                    "INSERT OR IGNORE INTO ov_detail_records_excluded VALUES(?,?,?)",
                    (str(ex["entity_id"]), str(ex["context"]), str(ex["detail_kind"])),
                )
            for p in dr_patches:
                eid = str(p["entity_id"])
                db.execute(
                    "INSERT OR IGNORE INTO ov_detail_records_excluded VALUES(?,?,?)",
                    (eid, str(p["context"]), str(p["detail_kind"])),
                )
                base_j = canonical_json(p["base"])
                mult_j = canonical_json(p["multipliers"])
                scal_j = canonical_json(p["scaling"])
                meta_j = canonical_json(p["computed_meta"])
                row_ov_j = canonical_json(p["row_overrides"])
                row_rm_j = canonical_json(p["row_removed"])
                eff_j = canonical_json(p["effects"])
                ref_id, _ = _intern_source_refs(db, src_cache, p.get("source_refs"), src_defaults)
                r_hash = sha256_text(f"{eid}|{p['detail_kind']}|{base_j}|{meta_j}|{row_ov_j}|{row_rm_j}")
                r_key = (
                    f"{eid}:{p['detail_kind']}:{p['context']}:{p.get('affinity') or ''}:"
                    f"{p.get('upgrade_level') if p.get('upgrade_level') is not None else -1}:{p['detail_record_id']}"
                )
                db.execute(
                    "INSERT INTO ov_detail_record_patches VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        str(p["detail_record_id"]),
                        eid,
                        str(p["detail_kind"]),
                        str(p["game_version"]),
                        str(p["context"]),
                        p.get("upgrade_level"),
                        p.get("affinity"),
                        str(p["base_entity_id"]),
                        base_j,
                        mult_j,
                        scal_j,
                        meta_j,
                        row_ov_j,
                        row_rm_j,
                        int(p.get("inherited_row_count", 0)),
                        int(p.get("overridden_row_count", 0)),
                        int(p.get("removed_row_count", 0)),
                        eff_j,
                        ref_id,
                        str(p.get("visibility") or "local_only"),
                        r_hash,
                        r_key,
                    ),
                )
            for eid, rows in sorted(dr_overrides.items()):
                for dr in rows:
                    db.execute(
                        "INSERT OR IGNORE INTO ov_detail_records_excluded VALUES(?,?,?)",
                        (str(eid), str(dr["context"]), str(dr["detail_kind"])),
                    )
                    base_j = canonical_json(dr["base"])
                    mult_j = canonical_json(dr["multipliers"])
                    scal_j = canonical_json(dr["scaling"])
                    comp_j = canonical_json(dr["computed"]) if dr.get("computed") is not None else None
                    eff_j = canonical_json(dr["effects"])
                    ref_id, _ = _intern_source_refs(db, src_cache, dr.get("source_refs"), src_defaults)
                    r_hash = sha256_text(f"{eid}|{dr['detail_kind']}|{base_j}|{comp_j or ''}")
                    r_key = (
                        f"{eid}:{dr['detail_kind']}:{dr['context']}:{dr.get('affinity') or ''}:"
                        f"{dr.get('upgrade_level') if dr.get('upgrade_level') is not None else -1}:{dr['detail_record_id']}"
                    )
                    db.execute(
                        "INSERT INTO ov_detail_records_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            str(dr["detail_record_id"]),
                            str(eid),
                            str(dr["detail_kind"]),
                            str(dr["game_version"]),
                            str(dr["context"]),
                            dr.get("upgrade_level"),
                            dr.get("affinity"),
                            base_j,
                            mult_j,
                            scal_j,
                            comp_j,
                            eff_j,
                            ref_id,
                            "[]",
                            str(dr.get("visibility") or "local_only"),
                            r_hash,
                            r_key,
                        ),
                    )

            rec_deltas = spec.get("recipe_deltas") or {}
            for rem_id in rec_deltas.get("removed_recipe_ids") or ():
                db.execute("INSERT OR IGNORE INTO ov_recipes_removed VALUES(?)", (str(rem_id),))
            for rec in rec_deltas.get("added_recipes") or ():
                ref_id, _ = _intern_source_refs(db, src_cache, rec.get("source_refs"), src_defaults)
                r_hash = sha256_text(f"{rec['recipe_id']}|{rec['output_entity_id']}|{rec['output_quantity']}|{rec['unlock_status']}")
                db.execute(
                    "INSERT INTO ov_recipes_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        str(rec["recipe_id"]), str(rec["output_entity_id"]), str(rec["output_game_id"]),
                        rec.get("output_name_zh"), rec.get("output_name_en"), int(rec["output_quantity"]),
                        str(rec["game_version"]), rec.get("unlock_event_flag"), str(rec["unlock_status"]),
                        rec.get("unlock_entity_id"), ref_id, "[]", str(rec.get("visibility") or "local_only"), r_hash,
                    ),
                )
            for rem_id in rec_deltas.get("removed_ingredient_ids") or ():
                db.execute("INSERT OR IGNORE INTO ov_recipe_ingredients_removed VALUES(?)", (str(rem_id),))
            for ing in rec_deltas.get("added_ingredients") or ():
                ref_id, _ = _intern_source_refs(db, src_cache, ing.get("source_refs"), src_defaults)
                e_hash = sha256_text(f"{ing['recipe_id']}|{ing['source_entity_id']}|{ing['quantity']}")
                db.execute(
                    "INSERT INTO ov_recipe_ingredients_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        str(ing["relation_id"]), str(ing["recipe_id"]), str(ing["source_entity_id"]),
                        str(ing["target_entity_id"]), "crafts_into", int(ing["quantity"]),
                        int(ing["output_quantity"]), str(ing["game_version"]), ing.get("unlock_event_flag"),
                        ref_id, "[]", str(ing.get("visibility") or "local_only"), e_hash,
                    ),
                )

            for enr in spec.get("enrichments") or ():
                db.execute(
                    "INSERT INTO entry_enrichments VALUES(?,?,?,?,?)",
                    (str(enr["entity_id"]), build_id, str(enr["kind"]), str(enr["section_json"]), "local_only"),
                )

        # 10. Rebuild delta FTS5 & verify integrity
        db.execute("INSERT INTO ov_chunks_fts(ov_chunks_fts) VALUES('rebuild')")
        fk = db.execute("PRAGMA foreign_key_check").fetchall()
        if fk:
            raise ValueError(f"overlay schema v{schema_version} foreign key error: {fk[:5]}")
        ic = db.execute("PRAGMA integrity_check").fetchone()[0]
        if ic != "ok":
            raise ValueError(f"overlay schema v{schema_version} integrity check failed: {ic}")

    db_sha = sha256_file(db_path)
    pointer: dict[str, Any] = {
        "active_build_id": build_id,
        "schema_version": schema_version,
        "database_sha256": db_sha,
        "database_path": db_path.relative_to(output_root).as_posix(),
        "manifest_sha256": manifest_sha,
        "overlay_base": overlay_base_meta,
    }
    if schema_version == 2:
        if rag_baseline is not None:
            pointer["rag_baseline"] = rag_baseline
        pointer["options"] = {"detail_game_version": release_version}

    (output_root / "current-manifest.json").write_text(
        json.dumps(pointer, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return pointer


# ---------------------------------------------------------------------------
# Sparse Standard Knowledge Store (offline canonical layer)
# ---------------------------------------------------------------------------

_OVERLAY_STANDARD_DDL = """
PRAGMA foreign_keys = ON;
PRAGMA user_version = 2;

CREATE TABLE ov_std_binding (
    format_version INTEGER NOT NULL,
    dataset_id TEXT NOT NULL,
    release_id TEXT NOT NULL,
    release_version TEXT NOT NULL,
    mode TEXT NOT NULL,
    rules_version TEXT NOT NULL,
    base_release_id TEXT NOT NULL,
    base_release_json TEXT NOT NULL,
    base_standard_path TEXT NOT NULL,
    base_standard_sha256 TEXT NOT NULL,
    baseline_manifest_sha256 TEXT
) STRICT;

CREATE TABLE releases (
    id TEXT PRIMARY KEY NOT NULL,
    game TEXT NOT NULL,
    dataset TEXT NOT NULL,
    version TEXT NOT NULL,
    scope TEXT NOT NULL CHECK(scope IN ('snapshot','overlay','excerpt')),
    baseline TEXT,
    rag_hash TEXT CHECK(length(rag_hash)=64),
    detail_hash TEXT CHECK(length(detail_hash)=64),
    CHECK((rag_hash IS NULL)=(detail_hash IS NULL))
) STRICT;

CREATE TABLE sources (
    release TEXT NOT NULL REFERENCES releases(id),
    digest TEXT NOT NULL,
    metadata TEXT NOT NULL CHECK(json_valid(metadata)),
    PRIMARY KEY(release,digest)
) STRICT;

CREATE TABLE evidence (
    release TEXT NOT NULL REFERENCES releases(id),
    id TEXT NOT NULL,
    PRIMARY KEY(release,id)
) STRICT;

CREATE TABLE evidence_sources (
    release TEXT NOT NULL,
    bundle TEXT NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY(release,bundle,source),
    FOREIGN KEY(release,bundle) REFERENCES evidence,
    FOREIGN KEY(release,source) REFERENCES sources
) STRICT;

CREATE TABLE ov_members (
    release TEXT NOT NULL REFERENCES releases(id),
    entity_id TEXT NOT NULL,
    base_entity_id TEXT,
    storage_mode TEXT NOT NULL CHECK(storage_mode IN ('inherited_full','field_override','local_full','standalone_unverified','tombstone')),
    diff_status TEXT NOT NULL,
    mapping_status TEXT NOT NULL,
    reuse_reason TEXT NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release, entity_id),
    FOREIGN KEY(release, proof) REFERENCES evidence
) STRICT;
CREATE INDEX idx_std_ov_members_mode ON ov_members(release, storage_mode);

CREATE TABLE ov_entity_patches (
    release TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    patch_json TEXT NOT NULL CHECK(json_valid(patch_json)),
    cleared_fields_json TEXT NOT NULL CHECK(json_valid(cleared_fields_json)),
    PRIMARY KEY(release, entity_id),
    FOREIGN KEY(release, entity_id) REFERENCES ov_members
) STRICT;

CREATE TABLE ov_entity_field_overrides (
    release TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    field_name TEXT NOT NULL,
    op TEXT NOT NULL CHECK(op IN ('set','clear','uncollected','absent','removed')),
    value_kind TEXT NOT NULL DEFAULT 'literal',
    value_sha256 TEXT,
    PRIMARY KEY(release, entity_id, field_name),
    FOREIGN KEY(release, entity_id) REFERENCES ov_members
) STRICT;

CREATE TABLE ov_entities_local (
    release TEXT NOT NULL,
    id TEXT NOT NULL,
    kind TEXT NOT NULL,
    subtype TEXT NOT NULL,
    game_id TEXT,
    identity_id TEXT,
    form TEXT,
    primary_flag INTEGER NOT NULL CHECK(primary_flag IN (0,1)),
    dlc INTEGER CHECK(dlc IN (0,1)),
    description TEXT,
    verification TEXT NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release, id),
    FOREIGN KEY(release, id) REFERENCES ov_members,
    FOREIGN KEY(release, proof) REFERENCES evidence
) STRICT;

CREATE TABLE ov_names_removed (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    role TEXT NOT NULL,
    language TEXT NOT NULL,
    normalized TEXT NOT NULL,
    PRIMARY KEY(release, entity, role, language, normalized)
) STRICT;

CREATE TABLE ov_names_local (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    role TEXT NOT NULL,
    language TEXT NOT NULL,
    value TEXT NOT NULL,
    normalized TEXT NOT NULL,
    PRIMARY KEY(release, entity, role, language, normalized)
) STRICT;

CREATE TABLE correspondences (
    target_release TEXT NOT NULL,
    target TEXT NOT NULL,
    base_release TEXT NOT NULL,
    original TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('candidate','matched','removed')),
    proof TEXT NOT NULL,
    PRIMARY KEY(target_release,target,base_release,original),
    FOREIGN KEY(target_release,proof) REFERENCES evidence
) STRICT;

CREATE TABLE standalone_decisions (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('new','unknown')),
    proof TEXT,
    PRIMARY KEY(release,entity)
) STRICT;

CREATE TABLE resolved_fields (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    slot TEXT NOT NULL CHECK(json_valid(slot)),
    state TEXT NOT NULL CHECK(state IN ('known','unknown','uncollected','na','absent')),
    value TEXT CHECK(value IS NULL OR json_valid(value)),
    source_release TEXT NOT NULL,
    source_entity TEXT NOT NULL,
    proof TEXT NOT NULL,
    inheritance_proof TEXT,
    PRIMARY KEY(release,entity,slot)
) STRICT;

CREATE TABLE ov_configurations_excluded (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    PRIMARY KEY(release, entity)
) STRICT;

CREATE TABLE ov_configurations_excluded_ids (
    release TEXT NOT NULL,
    id TEXT NOT NULL,
    PRIMARY KEY(release, id)
) STRICT;

CREATE TABLE ov_configurations_local (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    version TEXT NOT NULL,
    context TEXT NOT NULL,
    form TEXT,
    affinity TEXT,
    level INTEGER,
    id TEXT NOT NULL,
    weight REAL,
    fp_cost REAL,
    stamina_cost REAL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release, id)
) STRICT;

CREATE TABLE ov_measurements_local (
    release TEXT NOT NULL,
    configuration TEXT NOT NULL,
    category TEXT NOT NULL,
    attribute TEXT NOT NULL,
    magnitude REAL NOT NULL,
    unit TEXT NOT NULL,
    PRIMARY KEY(release, configuration, category, attribute)
) STRICT;

CREATE TABLE ov_mechanics_excluded (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    PRIMARY KEY(release, entity)
) STRICT;

CREATE TABLE ov_mechanics_patches (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    base_entity TEXT NOT NULL,
    version TEXT NOT NULL,
    context TEXT NOT NULL,
    level INTEGER,
    affinity TEXT,
    kind TEXT NOT NULL,
    id TEXT NOT NULL,
    base TEXT NOT NULL,
    multipliers TEXT NOT NULL,
    scaling TEXT NOT NULL,
    computed_meta TEXT NOT NULL,
    row_overrides TEXT NOT NULL,
    row_removed TEXT NOT NULL,
    inherited_row_count INTEGER NOT NULL DEFAULT 0,
    overridden_row_count INTEGER NOT NULL DEFAULT 0,
    removed_row_count INTEGER NOT NULL DEFAULT 0,
    effects TEXT NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release, id)
) STRICT;

CREATE TABLE ov_mechanics_local (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    version TEXT NOT NULL,
    context TEXT NOT NULL,
    level INTEGER,
    affinity TEXT,
    kind TEXT NOT NULL,
    id TEXT NOT NULL,
    base TEXT NOT NULL,
    multipliers TEXT NOT NULL,
    scaling TEXT NOT NULL,
    computed TEXT,
    effects TEXT NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release, id)
) STRICT;

CREATE TABLE ov_defaults_removed (
    release TEXT NOT NULL,
    weapon TEXT NOT NULL,
    PRIMARY KEY(release, weapon)
) STRICT;

CREATE TABLE ov_defaults_local (
    release TEXT NOT NULL,
    weapon TEXT NOT NULL,
    skill TEXT NOT NULL,
    replaceable INTEGER NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release, weapon)
) STRICT;

CREATE TABLE ov_ashes_removed (
    release TEXT NOT NULL,
    ash TEXT NOT NULL,
    PRIMARY KEY(release, ash)
) STRICT;

CREATE TABLE ov_ashes_local (
    release TEXT NOT NULL,
    ash TEXT NOT NULL,
    skill TEXT NOT NULL,
    PRIMARY KEY(release, ash)
) STRICT;

CREATE TABLE ov_compatible_ashes_removed (
    release TEXT NOT NULL,
    weapon TEXT NOT NULL,
    ash TEXT NOT NULL,
    PRIMARY KEY(release, weapon, ash)
) STRICT;

CREATE TABLE ov_compatible_ashes_local (
    release TEXT NOT NULL,
    weapon TEXT NOT NULL,
    ash TEXT NOT NULL,
    category TEXT NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release, weapon, ash)
) STRICT;

CREATE TABLE ov_routes_removed (
    release TEXT NOT NULL,
    id TEXT NOT NULL,
    PRIMARY KEY(release, id)
) STRICT;

CREATE TABLE ov_routes_local (
    release TEXT NOT NULL,
    id TEXT NOT NULL,
    entity TEXT NOT NULL,
    method TEXT NOT NULL,
    provider TEXT,
    region TEXT,
    location TEXT,
    earliest TEXT,
    repeatable INTEGER,
    param_row TEXT NOT NULL,
    flag TEXT,
    record TEXT NOT NULL,
    tags TEXT NOT NULL,
    verification TEXT NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release, id)
) STRICT;

CREATE TABLE ov_conditions_local (
    release TEXT NOT NULL,
    route TEXT NOT NULL,
    kind TEXT NOT NULL,
    position INTEGER NOT NULL,
    entity TEXT,
    quantity INTEGER,
    currency TEXT,
    output_quantity INTEGER,
    mapping_status TEXT,
    summary_zh TEXT,
    evidence_id TEXT,
    recipe_id TEXT,
    document_id TEXT,
    PRIMARY KEY(release, route, kind, position)
) STRICT;

CREATE TABLE ov_crafts_removed (
    release TEXT NOT NULL,
    id TEXT NOT NULL,
    PRIMARY KEY(release, id)
) STRICT;

CREATE TABLE ov_crafts_local (
    release TEXT NOT NULL,
    id TEXT NOT NULL,
    product TEXT NOT NULL,
    amount INTEGER NOT NULL,
    version TEXT NOT NULL,
    unlock_flag INTEGER,
    unlock_status TEXT NOT NULL,
    unlock_item TEXT,
    proof TEXT NOT NULL,
    PRIMARY KEY(release, id)
) STRICT;

CREATE TABLE ov_ingredients_local (
    release TEXT NOT NULL,
    recipe TEXT NOT NULL,
    material TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release, recipe, material)
) STRICT;

CREATE TABLE ov_classes_excluded (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    PRIMARY KEY(release, entity)
) STRICT;

CREATE TABLE ov_classes_local (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    level INTEGER,
    stats TEXT NOT NULL,
    extras TEXT NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release, entity)
) STRICT;

CREATE TABLE ov_starting_items_local (
    release TEXT NOT NULL,
    class TEXT NOT NULL,
    category TEXT NOT NULL,
    position INTEGER NOT NULL,
    slot TEXT,
    slot_label TEXT,
    name TEXT NOT NULL,
    item TEXT,
    quantity INTEGER,
    PRIMARY KEY(release, class, category, position)
) STRICT;

CREATE TABLE ov_drops_removed (
    release TEXT NOT NULL,
    creature TEXT NOT NULL,
    item TEXT NOT NULL,
    PRIMARY KEY(release, creature, item)
) STRICT;

CREATE TABLE ov_drops_local (
    release TEXT NOT NULL,
    creature TEXT NOT NULL,
    item TEXT NOT NULL,
    npc_rows TEXT NOT NULL,
    lots TEXT NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release, creature, item)
) STRICT;

CREATE TABLE asset_files (
    release TEXT NOT NULL,
    asset TEXT NOT NULL,
    rendition TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    alpha INTEGER NOT NULL,
    proof TEXT NOT NULL,
    PRIMARY KEY(release, asset, rendition)
) STRICT;

CREATE TABLE icon_links (
    release TEXT NOT NULL,
    entity TEXT NOT NULL,
    asset TEXT NOT NULL,
    rendition TEXT NOT NULL,
    PRIMARY KEY(release, entity, asset, rendition)
) STRICT;

CREATE TABLE import_issues (
    release TEXT NOT NULL,
    id TEXT NOT NULL,
    kind TEXT NOT NULL,
    source_table TEXT NOT NULL,
    record TEXT NOT NULL,
    field TEXT NOT NULL,
    value TEXT,
    detail TEXT NOT NULL,
    PRIMARY KEY(release, id)
) STRICT;

-- Expose local routes under `routes` for direct standalone merchant checks too;
-- open_overlay_standard_store overrides with TEMP VIEW routes combining base + delta.
CREATE VIEW routes AS SELECT * FROM ov_routes_local;
"""


@contextmanager
def _standard_output(
    target: Path, stage: sqlite3.Connection, release: str,
) -> Iterator[sqlite3.Connection]:
    from .overlay_standard_validation import verify_standard_rows

    # Keep relative base paths valid while opening the candidate through the
    # actual read-only views. A failed build must leave the target reusable.
    fd, name = tempfile.mkstemp(dir=target.parent, prefix=".standard-", suffix=".sqlite3")
    os.close(fd)
    candidate = Path(name)
    previous_factory = stage.row_factory
    try:
        stage.row_factory = sqlite3.Row
        with closing(sqlite3.connect(candidate)) as db, db:
            yield db
        with closing(open_overlay_standard_store(candidate)) as effective:
            verify_standard_rows(stage, effective, release)
        # Preserve the create-only contract even if two builders race.
        if os.name == "nt":
            candidate.rename(target)
        else:
            target.hardlink_to(candidate)
    finally:
        stage.row_factory = previous_factory
        candidate.unlink(missing_ok=True)


def build_overlay_standard_db(
    *,
    output_path: Path,
    base_standard_path: Path,
    base_release_id: str,
    base_release: Mapping[str, Any],
    mod_release_id: str,
    mod_release: Mapping[str, Any],
    rag_hash: str,
    detail_hash: str,
    mode: str,
    rules_version: str,
    baseline_manifest_sha256: str | None,
    staging_db: sqlite3.Connection,
    member_plans: Mapping[str, Mapping[str, Any]],
    entity_field_overrides: Mapping[str, Mapping[str, tuple[str, Any]]],
    delta_tables: Mapping[str, Any],
) -> dict[str, Any]:
    """Write a sparse overlay standard.sqlite3 from a verified staging DB + base standard store."""
    output_path = output_path.resolve()
    if output_path.exists():
        raise FileExistsError(f"overlay standard store already exists: {output_path}")
    for eid, plan in member_plans.items():
        if plan["storage_mode"] in ("inherited_full", "field_override") and plan.get("base_entity_id") != eid:
            raise ValueError("standard overlay cannot inherit child rows from a different entity")
    base_resolved = base_standard_path.resolve()
    base_sha = sha256_file(base_resolved)
    rel_base = relative_base_path(base_resolved, output_path.parent)

    with _standard_output(output_path, staging_db, mod_release_id) as db:
        db.executescript(_OVERLAY_STANDARD_DDL)
        db.execute(
            "INSERT INTO ov_std_binding VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                OVERLAY_FORMAT_VERSION,
                str(mod_release["dataset"]),
                mod_release_id,
                str(mod_release["release"]),
                mode,
                rules_version,
                base_release_id,
                canonical_json(dict(base_release)),
                rel_base,
                base_sha,
                baseline_manifest_sha256,
            ),
        )
        db.execute(
            "INSERT INTO releases VALUES(?,?,?,?,?,?,?,?)",
            (
                mod_release_id,
                str(mod_release["game"]),
                str(mod_release["dataset"]),
                str(mod_release["release"]),
                "overlay",
                base_release_id,
                rag_hash,
                detail_hash,
            ),
        )

        # Collect only referenced evidence bundles from kept mod records
        needed_bundles: set[str] = set()

        def _stage_bundle(bundle: str | None) -> None:
            if bundle:
                needed_bundles.add(bundle)

        # Copy all mod correspondences, standalone_decisions, resolved_fields, assets, icons, issues
        corr_rows = staging_db.execute(
            "SELECT * FROM correspondences WHERE target_release=?", (mod_release_id,)
        ).fetchall()
        for r in corr_rows:
            _stage_bundle(r["proof"])

        sd_rows = staging_db.execute(
            "SELECT * FROM standalone_decisions WHERE release=?", (mod_release_id,)
        ).fetchall()
        for r in sd_rows:
            _stage_bundle(r["proof"])

        rf_rows = staging_db.execute(
            "SELECT * FROM resolved_fields WHERE release=?", (mod_release_id,)
        ).fetchall()
        for r in rf_rows:
            if r["source_release"] == mod_release_id:
                _stage_bundle(r["proof"])
            _stage_bundle(r["inheritance_proof"])

        af_rows = staging_db.execute("SELECT * FROM asset_files WHERE release=?", (mod_release_id,)).fetchall()
        for r in af_rows:
            _stage_bundle(r["proof"])
        il_rows = staging_db.execute("SELECT * FROM icon_links WHERE release=?", (mod_release_id,)).fetchall()
        ii_rows = staging_db.execute("SELECT * FROM import_issues WHERE release=?", (mod_release_id,)).fetchall()

        # Members & entity proofs
        stage_ents = {
            str(r["id"]): dict(r)
            for r in staging_db.execute("SELECT * FROM entities WHERE release=?", (mod_release_id,))
        }
        for eid, plan in member_plans.items():
            _stage_bundle(plan.get("proof") or (stage_ents[eid]["proof"] if eid in stage_ents else None))

        # Local delta table proofs
        for key in ("configurations_local", "mechanics_local", "mechanics_patches", "defaults_local", "compatible_ashes_local",
                    "routes_local", "crafts_local", "ingredients_local", "classes_local", "drops_local"):
            for r in delta_tables.get(key) or ():
                _stage_bundle(r["proof"])

        # Copy only needed evidence & sources (massive deduplication!)
        if needed_bundles:
            placeholders = ",".join("?" for _ in needed_bundles)
            bundle_list = sorted(needed_bundles)
            # Batch to avoid SQLite 999 variable limit
            needed_sources: set[str] = set()
            for off in range(0, len(bundle_list), 500):
                batch = bundle_list[off : off + 500]
                ph = ",".join("?" for _ in batch)
                for r in staging_db.execute(
                    f"SELECT release, id FROM evidence WHERE release=? AND id IN ({ph})",
                    (mod_release_id, *batch),
                ):
                    db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?)", (r["release"], r["id"]))
                for r in staging_db.execute(
                    f"SELECT release, bundle, source FROM evidence_sources WHERE release=? AND bundle IN ({ph})",
                    (mod_release_id, *batch),
                ):
                    needed_sources.add(str(r["source"]))
            src_list = sorted(needed_sources)
            for off in range(0, len(src_list), 500):
                batch = src_list[off : off + 500]
                ph = ",".join("?" for _ in batch)
                for r in staging_db.execute(
                    f"SELECT release, digest, metadata FROM sources WHERE release=? AND digest IN ({ph})",
                    (mod_release_id, *batch),
                ):
                    db.execute("INSERT OR IGNORE INTO sources VALUES(?,?,?)", (r["release"], r["digest"], r["metadata"]))
            for off in range(0, len(bundle_list), 500):
                batch = bundle_list[off : off + 500]
                ph = ",".join("?" for _ in batch)
                for r in staging_db.execute(
                    f"SELECT release, bundle, source FROM evidence_sources WHERE release=? AND bundle IN ({ph})",
                    (mod_release_id, *batch),
                ):
                    db.execute(
                        "INSERT OR IGNORE INTO evidence_sources VALUES(?,?,?)",
                        (r["release"], r["bundle"], r["source"]),
                    )

        # Insert members, patches, local entities
        for eid, plan in sorted(member_plans.items()):
            proof = plan.get("proof") or stage_ents[eid]["proof"]
            db.execute(
                "INSERT INTO ov_members VALUES(?,?,?,?,?,?,?,?)",
                (
                    mod_release_id,
                    eid,
                    plan.get("base_entity_id"),
                    str(plan["storage_mode"]),
                    str(plan["diff_status"]),
                    str(plan["mapping_status"]),
                    str(plan.get("reuse_reason") or ""),
                    proof,
                ),
            )
            if plan["storage_mode"] in ("local_full", "standalone_unverified", "tombstone") and eid in stage_ents:
                e = stage_ents[eid]
                db.execute(
                    "INSERT INTO ov_entities_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        mod_release_id, e["id"], e["kind"], e["subtype"], e["game_id"],
                        e["identity_id"], e["form"], e["primary_flag"], e["dlc"],
                        e["description"], e["verification"], e["proof"],
                    ),
                )

        # Standard entity patch mapping (standard column names; no duplicate value_json in audit table)
        for eid, overrides in sorted(entity_field_overrides.items()):
            patch_map: dict[str, Any] = {}
            clear_map: dict[str, str] = {}
            for fname, (op, val) in sorted(overrides.items()):
                if op == FIELD_OP_SET:
                    patch_map[fname] = val
                    if isinstance(val, dict) and "_ref" in val:
                        ref_t = str(val.get("_ref"))
                        vkind = f"{ref_t}:pure" if int(val.get("pure", 0)) == 1 else f"{ref_t}:partial"
                    else:
                        vkind = "literal"
                    vsha = sha256_text(canonical_json(val))
                else:
                    clear_map[fname] = op
                    vkind = op
                    vsha = None
                db.execute(
                    "INSERT INTO ov_entity_field_overrides VALUES(?,?,?,?,?,?)",
                    (mod_release_id, eid, fname, op, vkind, vsha),
                )
            db.execute(
                "INSERT INTO ov_entity_patches VALUES(?,?,?,?)",
                (mod_release_id, eid, canonical_json(patch_map), canonical_json(clear_map)),
            )

        # Insert metadata & provenance tables
        db.executemany(
            "INSERT INTO correspondences VALUES(?,?,?,?,?,?)",
            [(r["target_release"], r["target"], r["base_release"], r["original"], r["status"], r["proof"]) for r in corr_rows],
        )
        db.executemany(
            "INSERT INTO standalone_decisions VALUES(?,?,?,?)",
            [(r["release"], r["entity"], r["status"], r["proof"]) for r in sd_rows],
        )
        db.executemany(
            "INSERT INTO resolved_fields VALUES(?,?,?,?,?,?,?,?,?)",
            [(r["release"], r["entity"], r["slot"], r["state"], r["value"],
              r["source_release"], r["source_entity"], r["proof"], r["inheritance_proof"]) for r in rf_rows],
        )
        db.executemany(
            "INSERT INTO asset_files VALUES(?,?,?,?,?,?,?,?)",
            [(r["release"], r["asset"], r["rendition"], r["sha256"], r["width"], r["height"], r["alpha"], r["proof"]) for r in af_rows],
        )
        db.executemany(
            "INSERT INTO icon_links VALUES(?,?,?,?)",
            [(r["release"], r["entity"], r["asset"], r["rendition"]) for r in il_rows],
        )
        db.executemany(
            "INSERT INTO import_issues VALUES(?,?,?,?,?,?,?,?)",
            [(r["release"], r["id"], r["kind"], r["source_table"], r["record"], r["field"], r["value"], r["detail"]) for r in ii_rows],
        )

        # Insert sparse business delta tables
        db.executemany("INSERT OR IGNORE INTO ov_names_removed VALUES(?,?,?,?,?)",
                       [(mod_release_id, r[0], r[1], r[2], r[3]) for r in delta_tables.get("names_removed") or ()])
        db.executemany("INSERT OR IGNORE INTO ov_names_local VALUES(?,?,?,?,?,?)",
                       [(mod_release_id, r["entity"], r["role"], r["language"], r["value"], r["normalized"]) for r in delta_tables.get("names_local") or ()])

        db.executemany("INSERT OR IGNORE INTO ov_configurations_excluded VALUES(?,?)",
                       [(mod_release_id, eid) for eid in delta_tables.get("configurations_excluded") or ()])
        db.executemany("INSERT OR IGNORE INTO ov_configurations_excluded_ids VALUES(?,?)",
                       [(mod_release_id, cid) for cid in delta_tables.get("configurations_excluded_ids") or ()])
        db.executemany("INSERT INTO ov_configurations_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       [(mod_release_id, r["entity"], r["version"], r["context"], r["form"], r["affinity"],
                         r["level"], r["id"], r["weight"], r["fp_cost"], r["stamina_cost"], r["proof"])
                        for r in delta_tables.get("configurations_local") or ()])
        db.executemany("INSERT INTO ov_measurements_local VALUES(?,?,?,?,?,?)",
                       [(mod_release_id, r["configuration"], r["category"], r["attribute"], r["magnitude"], r["unit"])
                        for r in delta_tables.get("measurements_local") or ()])

        db.executemany("INSERT OR IGNORE INTO ov_mechanics_excluded VALUES(?,?)",
                       [(mod_release_id, eid) for eid in delta_tables.get("mechanics_excluded") or ()])
        db.executemany("INSERT INTO ov_mechanics_patches VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       [(mod_release_id, r["entity"], r["base_entity"], r["version"], r["context"], r["level"],
                         r["affinity"], r["kind"], r["id"], r["base"], r["multipliers"], r["scaling"],
                         r["computed_meta"], r["row_overrides"], r["row_removed"],
                         int(r.get("inherited_row_count", 0)), int(r.get("overridden_row_count", 0)),
                         int(r.get("removed_row_count", 0)), r["effects"], r["proof"])
                        for r in delta_tables.get("mechanics_patches") or ()])
        db.executemany("INSERT INTO ov_mechanics_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       [(mod_release_id, r["entity"], r["version"], r["context"], r["level"], r["affinity"],
                         r["kind"], r["id"], r["base"], r["multipliers"], r["scaling"], r["computed"],
                         r["effects"], r["proof"]) for r in delta_tables.get("mechanics_local") or ()])

        db.executemany("INSERT OR IGNORE INTO ov_defaults_removed VALUES(?,?)",
                       [(mod_release_id, w) for w in delta_tables.get("defaults_removed") or ()])
        db.executemany("INSERT INTO ov_defaults_local VALUES(?,?,?,?,?)",
                       [(mod_release_id, r["weapon"], r["skill"], r["replaceable"], r["proof"])
                        for r in delta_tables.get("defaults_local") or ()])

        db.executemany("INSERT OR IGNORE INTO ov_ashes_removed VALUES(?,?)",
                       [(mod_release_id, a) for a in delta_tables.get("ashes_removed") or ()])
        db.executemany("INSERT INTO ov_ashes_local VALUES(?,?,?)",
                       [(mod_release_id, r["ash"], r["skill"]) for r in delta_tables.get("ashes_local") or ()])

        db.executemany("INSERT OR IGNORE INTO ov_compatible_ashes_removed VALUES(?,?,?)",
                       [(mod_release_id, w, a) for w, a in delta_tables.get("compatible_ashes_removed") or ()])
        db.executemany("INSERT INTO ov_compatible_ashes_local VALUES(?,?,?,?,?)",
                       [(mod_release_id, r["weapon"], r["ash"], r["category"], r["proof"])
                        for r in delta_tables.get("compatible_ashes_local") or ()])

        db.executemany("INSERT OR IGNORE INTO ov_routes_removed VALUES(?,?)",
                       [(mod_release_id, rid) for rid in delta_tables.get("routes_removed") or ()])
        db.executemany("INSERT INTO ov_routes_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       [(mod_release_id, r["id"], r["entity"], r["method"], r["provider"], r["region"],
                         r["location"], r["earliest"], r["repeatable"], r["param_row"], r["flag"],
                         r["record"], r["tags"], r["verification"], r["proof"])
                        for r in delta_tables.get("routes_local") or ()])
        db.executemany("INSERT INTO ov_conditions_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       [(mod_release_id, r["route"], r["kind"], r["position"], r["entity"], r["quantity"],
                         r["currency"], r["output_quantity"], r["mapping_status"], r["summary_zh"],
                         r["evidence_id"], r["recipe_id"], r["document_id"])
                        for r in delta_tables.get("conditions_local") or ()])

        db.executemany("INSERT OR IGNORE INTO ov_crafts_removed VALUES(?,?)",
                       [(mod_release_id, cid) for cid in delta_tables.get("crafts_removed") or ()])
        db.executemany("INSERT INTO ov_crafts_local VALUES(?,?,?,?,?,?,?,?,?)",
                       [(mod_release_id, r["id"], r["product"], r["amount"], r["version"], r["unlock_flag"],
                         r["unlock_status"], r["unlock_item"], r["proof"])
                        for r in delta_tables.get("crafts_local") or ()])
        db.executemany("INSERT INTO ov_ingredients_local VALUES(?,?,?,?,?)",
                       [(mod_release_id, r["recipe"], r["material"], r["quantity"], r["proof"])
                        for r in delta_tables.get("ingredients_local") or ()])

        db.executemany("INSERT OR IGNORE INTO ov_classes_excluded VALUES(?,?)",
                       [(mod_release_id, cid) for cid in delta_tables.get("classes_excluded") or ()])
        db.executemany("INSERT INTO ov_classes_local VALUES(?,?,?,?,?,?)",
                       [(mod_release_id, r["entity"], r["level"], r["stats"], r["extras"], r["proof"])
                        for r in delta_tables.get("classes_local") or ()])
        db.executemany("INSERT INTO ov_starting_items_local VALUES(?,?,?,?,?,?,?,?,?)",
                       [(mod_release_id, r["class"], r["category"], r["position"], r["slot"],
                         r["slot_label"], r["name"], r["item"], r["quantity"])
                        for r in delta_tables.get("starting_items_local") or ()])

        db.executemany("INSERT OR IGNORE INTO ov_drops_removed VALUES(?,?,?)",
                       [(mod_release_id, c, i) for c, i in delta_tables.get("drops_removed") or ()])
        db.executemany("INSERT INTO ov_drops_local VALUES(?,?,?,?,?,?)",
                       [(mod_release_id, r["creature"], r["item"], r["npc_rows"], r["lots"], r["proof"])
                        for r in delta_tables.get("drops_local") or ()])

        fk = db.execute("PRAGMA foreign_key_check").fetchall()
        if fk:
            raise ValueError(f"overlay standard store foreign key error: {fk[:5]}")
        ic = db.execute("PRAGMA integrity_check").fetchone()[0]
        if ic != "ok":
            raise ValueError(f"overlay standard store integrity check failed: {ic}")

    return {
        "standard_path": output_path.as_posix(),
        "standard_sha256": sha256_file(output_path),
        "base_standard_sha256": base_sha,
    }


def open_overlay_standard_store(
    mod_standard_path: Path,
    *,
    base_standard_path: Path | None = None,
) -> sqlite3.Connection:
    """Open an overlay standard.sqlite3 read-only with ATTACH base + effective TEMP VIEWs."""
    mod_path = mod_standard_path.resolve()
    if not mod_path.is_file():
        raise OverlayBaselineError(f"overlay standard store missing: {mod_path}")
    uri = mod_path.as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True, check_same_thread=False)
    try:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM ov_std_binding LIMIT 1").fetchone()
        if row is None:
            raise OverlayBaselineError("not an overlay standard store (missing ov_std_binding)")
        binding = dict(row)
        resolved_base = (
            base_standard_path.resolve()
            if base_standard_path is not None
            else resolve_base_path(str(binding["base_standard_path"]), mod_path.parent)
        )
        base_identity = _verify_file_digest(resolved_base, str(binding["base_standard_sha256"]), "base standard store")
        base_uri = resolved_base.as_uri() + "?mode=ro"
        db.execute("ATTACH DATABASE ? AS base", (base_uri,))
        if file_identity(resolved_base) != base_identity:
            raise OverlayBaselineError("base standard store changed during attachment")

        mod_rel_lit = "'" + str(binding["release_id"]).replace("'", "''") + "'"
        base_rel_lit = "'" + str(binding["base_release_id"]).replace("'", "''") + "'"

        def _std_patch(std_col: str, ov_key: str) -> str:
            return (
                f"CASE "
                f"WHEN json_type(p.cleared_fields_json, '$.{ov_key}') IS NOT NULL THEN NULL "
                f"WHEN json_type(p.patch_json, '$.{ov_key}') IS NOT NULL THEN json_extract(p.patch_json, '$.{ov_key}') "
                f"ELSE b.{std_col} END AS {std_col}"
            )

        mod_ver_lit = "'" + str(binding["release_version"]).replace("'", "''") + "'"
        db.create_function("ov_merge_equipment_computed", 5, merge_equipment_computed_json, deterministic=True)
        has_cfg_ex_ids = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ov_configurations_excluded_ids'"
        ).fetchone() is not None
        has_mech_patches = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ov_mechanics_patches'"
        ).fetchone() is not None
        cfg_ex_id_clause = (
            f"AND NOT EXISTS (SELECT 1 FROM main.ov_configurations_excluded_ids exi WHERE exi.release = {mod_rel_lit} AND exi.id = c.id)"
            if has_cfg_ex_ids
            else ""
        )
        mech_patch_union = (
            f"""
        UNION ALL
        SELECT p.release, p.entity, p.version, p.context, p.level, p.affinity, p.kind, p.id,
               p.base, p.multipliers, p.scaling,
               ov_merge_equipment_computed(bm.computed, p.computed_meta, p.row_overrides, p.row_removed, NULL) AS computed,
               p.effects, p.proof
        FROM main.ov_mechanics_patches p
        JOIN base.mechanics bm ON bm.release = {base_rel_lit} AND bm.entity = p.base_entity AND bm.context = p.context AND bm.kind = p.kind
            """
            if has_mech_patches
            else ""
        )
        db.executescript(f"""
        CREATE TEMP VIEW entities AS
        SELECT
            {mod_rel_lit} AS release, m.entity_id AS id,
            b.kind, b.subtype, b.game_id, b.identity_id, b.form, b.primary_flag,
            b.dlc, b.description, b.verification, m.proof
        FROM main.ov_members m
        JOIN base.entities b ON b.release = {base_rel_lit} AND b.id = m.base_entity_id
        WHERE m.storage_mode = 'inherited_full'
        UNION ALL
        SELECT
            {mod_rel_lit} AS release, m.entity_id AS id,
            {_std_patch('kind', 'entity_type')},
            {_std_patch('subtype', 'subcategory')},
            {_std_patch('game_id', 'game_id')},
            {_std_patch('identity_id', 'identity_id')},
            {_std_patch('form', 'form_id')},
            {_std_patch('primary_flag', 'identity_primary')},
            {_std_patch('dlc', 'is_dlc')},
            {_std_patch('description', 'description')},
            {_std_patch('verification', 'verification_status')},
            m.proof
        FROM main.ov_members m
        JOIN base.entities b ON b.release = {base_rel_lit} AND b.id = m.base_entity_id
        LEFT JOIN main.ov_entity_patches p ON p.release = m.release AND p.entity_id = m.entity_id
        WHERE m.storage_mode = 'field_override'
        UNION ALL
        SELECT
            l.release, l.id, l.kind, l.subtype, l.game_id, l.identity_id, l.form,
            l.primary_flag, l.dlc, l.description, l.verification, l.proof
        FROM main.ov_entities_local l
        JOIN main.ov_members m ON m.release = l.release AND m.entity_id = l.id
        WHERE m.storage_mode IN ('local_full', 'standalone_unverified');

        CREATE TEMP VIEW effective_entities AS SELECT * FROM temp.entities;

        CREATE TEMP VIEW names AS
        SELECT {mod_rel_lit} AS release, m.entity_id AS entity, n.role, n.language, n.value, n.normalized
        FROM base.names n
        JOIN main.ov_members m ON m.release = {mod_rel_lit} AND m.entity_id = n.entity
                               AND m.base_entity_id = n.entity
                               AND m.storage_mode IN ('inherited_full', 'field_override')
        WHERE n.release = {base_rel_lit}
          AND NOT EXISTS (
              SELECT 1 FROM main.ov_names_removed r
              WHERE r.release = {mod_rel_lit} AND r.entity = m.entity_id
                AND r.role = n.role AND r.language = n.language AND r.normalized = n.normalized
          )
        UNION ALL
        SELECT release, entity, role, language, value, normalized FROM main.ov_names_local;

        CREATE TEMP VIEW configurations AS
        SELECT {mod_rel_lit} AS release, m.entity_id AS entity, {mod_ver_lit} AS version,
               c.context, c.form, c.affinity, c.level, c.id, c.weight, c.fp_cost, c.stamina_cost, m.proof
        FROM base.configurations c
        JOIN main.ov_members m ON m.release = {mod_rel_lit} AND m.entity_id = c.entity
                               AND m.base_entity_id = c.entity
                               AND m.storage_mode IN ('inherited_full', 'field_override')
        WHERE c.release = {base_rel_lit}
          AND NOT EXISTS (
              SELECT 1 FROM main.ov_configurations_excluded ex
              WHERE ex.release = {mod_rel_lit} AND ex.entity = m.entity_id
          )
          {cfg_ex_id_clause}
        UNION ALL
        SELECT release, entity, {mod_ver_lit} AS version, context, form, affinity, level, id, weight, fp_cost, stamina_cost, proof
        FROM main.ov_configurations_local;

        CREATE TEMP VIEW measurements AS
        SELECT {mod_rel_lit} AS release, ms.configuration, ms.category, ms.attribute, ms.magnitude, ms.unit
        FROM base.measurements ms
        JOIN base.configurations c ON c.release = ms.release AND c.id = ms.configuration
        JOIN main.ov_members m ON m.release = {mod_rel_lit} AND m.entity_id = c.entity
                               AND m.base_entity_id = c.entity
                               AND m.storage_mode IN ('inherited_full', 'field_override')
        WHERE ms.release = {base_rel_lit}
          AND NOT EXISTS (
              SELECT 1 FROM main.ov_configurations_excluded ex
              WHERE ex.release = {mod_rel_lit} AND ex.entity = m.entity_id
          )
          {cfg_ex_id_clause}
        UNION ALL
        SELECT * FROM main.ov_measurements_local;

        CREATE TEMP VIEW mechanics AS
        SELECT {mod_rel_lit} AS release, m.entity_id AS entity, {mod_ver_lit} AS version,
               mech.context, mech.level, mech.affinity, mech.kind, mech.id,
               mech.base, mech.multipliers, mech.scaling, mech.computed, mech.effects, m.proof
        FROM base.mechanics mech
        JOIN main.ov_members m ON m.release = {mod_rel_lit} AND m.entity_id = mech.entity
                               AND m.base_entity_id = mech.entity
                               AND m.storage_mode IN ('inherited_full', 'field_override')
        WHERE mech.release = {base_rel_lit}
          AND NOT EXISTS (
              SELECT 1 FROM main.ov_mechanics_excluded ex
              WHERE ex.release = {mod_rel_lit} AND ex.entity = m.entity_id
          )
        {mech_patch_union}
        UNION ALL
        SELECT * FROM main.ov_mechanics_local;
        CREATE TEMP VIEW effective_mechanics AS SELECT * FROM temp.mechanics;

        CREATE TEMP VIEW defaults AS
        SELECT {mod_rel_lit} AS release, d.weapon, d.skill, d.replaceable, m.proof
        FROM base.defaults d
        JOIN main.ov_members m ON m.release = {mod_rel_lit} AND m.entity_id = d.weapon
                               AND m.base_entity_id = d.weapon
                               AND m.storage_mode IN ('inherited_full', 'field_override')
        WHERE d.release = {base_rel_lit}
          AND NOT EXISTS (SELECT 1 FROM main.ov_defaults_removed r WHERE r.release = {mod_rel_lit} AND r.weapon = d.weapon)
        UNION ALL
        SELECT * FROM main.ov_defaults_local;

        CREATE TEMP VIEW ashes AS
        SELECT {mod_rel_lit} AS release, a.ash, a.skill
        FROM base.ashes a
        JOIN main.ov_members m ON m.release = {mod_rel_lit} AND m.entity_id = a.ash
                               AND m.base_entity_id = a.ash
                               AND m.storage_mode IN ('inherited_full', 'field_override')
        WHERE a.release = {base_rel_lit}
          AND NOT EXISTS (SELECT 1 FROM main.ov_ashes_removed r WHERE r.release = {mod_rel_lit} AND r.ash = a.ash)
        UNION ALL
        SELECT * FROM main.ov_ashes_local;

        CREATE TEMP VIEW compatible_ashes AS
        SELECT {mod_rel_lit} AS release, ca.weapon, ca.ash, ca.category, wm.proof
        FROM base.compatible_ashes ca
        JOIN main.ov_members wm ON wm.release = {mod_rel_lit} AND wm.entity_id = ca.weapon
                                AND wm.base_entity_id = ca.weapon
                                AND wm.storage_mode IN ('inherited_full', 'field_override')
        JOIN main.ov_members am ON am.release = {mod_rel_lit} AND am.entity_id = ca.ash
                                AND am.base_entity_id = ca.ash
                                AND am.storage_mode IN ('inherited_full', 'field_override')
        WHERE ca.release = {base_rel_lit}
          AND NOT EXISTS (
              SELECT 1 FROM main.ov_compatible_ashes_removed r
              WHERE r.release = {mod_rel_lit} AND r.weapon = ca.weapon AND r.ash = ca.ash
          )
        UNION ALL
        SELECT * FROM main.ov_compatible_ashes_local;

        CREATE TEMP VIEW effective_routes AS
        SELECT
            {mod_rel_lit} AS release, r.id, m.entity_id AS entity, r.method, r.provider, r.region,
            r.location, r.earliest, r.repeatable, r.param_row, r.flag, r.record, r.tags, r.verification, m.proof
        FROM base.routes r
        JOIN main.ov_members m ON m.release = {mod_rel_lit} AND m.entity_id = r.entity
                               AND m.base_entity_id = r.entity
                               AND m.storage_mode IN ('inherited_full', 'field_override')
        WHERE r.release = {base_rel_lit}
          AND NOT EXISTS (
              SELECT 1 FROM main.ov_routes_removed rm WHERE rm.release = {mod_rel_lit} AND rm.id = r.id
          )
        UNION ALL
        SELECT * FROM main.ov_routes_local;
        CREATE TEMP VIEW routes AS SELECT * FROM temp.effective_routes;

        CREATE TEMP VIEW conditions AS
        SELECT {mod_rel_lit} AS release, c.route, c.kind, c.position, c.entity, c.quantity,
               c.currency, c.output_quantity, c.mapping_status, c.summary_zh,
               c.evidence_id, c.recipe_id, c.document_id
        FROM base.conditions c
        JOIN base.routes r ON r.release = c.release AND r.id = c.route
        JOIN main.ov_members m ON m.release = {mod_rel_lit} AND m.entity_id = r.entity
                               AND m.base_entity_id = r.entity
                               AND m.storage_mode IN ('inherited_full', 'field_override')
        WHERE c.release = {base_rel_lit}
          AND NOT EXISTS (
              SELECT 1 FROM main.ov_routes_removed rm WHERE rm.release = {mod_rel_lit} AND rm.id = r.id
          )
        UNION ALL
        SELECT * FROM main.ov_conditions_local;

        CREATE TEMP VIEW crafts AS
        SELECT {mod_rel_lit} AS release, c.id, c.product, c.amount, {mod_ver_lit} AS version,
               c.unlock_flag, c.unlock_status, c.unlock_item, m.proof
        FROM base.crafts c
        JOIN main.ov_members m ON m.release = {mod_rel_lit} AND m.entity_id = c.product
                               AND m.base_entity_id = c.product
                               AND m.storage_mode IN ('inherited_full', 'field_override')
        WHERE c.release = {base_rel_lit}
          AND NOT EXISTS (SELECT 1 FROM main.ov_crafts_removed rm WHERE rm.release = {mod_rel_lit} AND rm.id = c.id)
        UNION ALL
        SELECT * FROM main.ov_crafts_local;
        CREATE TEMP VIEW effective_crafts AS SELECT * FROM temp.crafts;

        CREATE TEMP VIEW ingredients AS
        SELECT {mod_rel_lit} AS release, i.recipe, i.material, i.quantity, m.proof
        FROM base.ingredients i
        JOIN base.crafts c ON c.release = i.release AND c.id = i.recipe
        JOIN main.ov_members m ON m.release = {mod_rel_lit} AND m.entity_id = c.product
                               AND m.base_entity_id = c.product
                               AND m.storage_mode IN ('inherited_full', 'field_override')
        WHERE i.release = {base_rel_lit}
          AND NOT EXISTS (SELECT 1 FROM main.ov_crafts_removed rm WHERE rm.release = {mod_rel_lit} AND rm.id = c.id)
        UNION ALL
        SELECT * FROM main.ov_ingredients_local;

        CREATE TEMP VIEW classes AS
        SELECT {mod_rel_lit} AS release, cl.entity, cl.level, cl.stats, cl.extras, m.proof
        FROM base.classes cl
        JOIN main.ov_members m ON m.release = {mod_rel_lit} AND m.entity_id = cl.entity
                               AND m.base_entity_id = cl.entity
                               AND m.storage_mode IN ('inherited_full', 'field_override')
        WHERE cl.release = {base_rel_lit}
          AND NOT EXISTS (SELECT 1 FROM main.ov_classes_excluded ex WHERE ex.release = {mod_rel_lit} AND ex.entity = cl.entity)
        UNION ALL
        SELECT * FROM main.ov_classes_local;

        CREATE TEMP VIEW starting_items AS
        SELECT {mod_rel_lit} AS release, si.class, si.category, si.position, si.slot, si.slot_label, si.name, si.item, si.quantity
        FROM base.starting_items si
        JOIN main.ov_members m ON m.release = {mod_rel_lit} AND m.entity_id = si.class
                               AND m.base_entity_id = si.class
                               AND m.storage_mode IN ('inherited_full', 'field_override')
        WHERE si.release = {base_rel_lit}
          AND NOT EXISTS (SELECT 1 FROM main.ov_classes_excluded ex WHERE ex.release = {mod_rel_lit} AND ex.entity = si.class)
        UNION ALL
        SELECT * FROM main.ov_starting_items_local;

        CREATE TEMP VIEW drops AS
        SELECT {mod_rel_lit} AS release, d.creature, d.item, d.npc_rows, d.lots, m.proof
        FROM base.drops d
        JOIN main.ov_members m ON m.release = {mod_rel_lit} AND m.entity_id = d.item
                               AND m.base_entity_id = d.item
                               AND m.storage_mode IN ('inherited_full', 'field_override')
        WHERE d.release = {base_rel_lit}
          AND NOT EXISTS (
              SELECT 1 FROM main.ov_drops_removed rm
              WHERE rm.release = {mod_rel_lit} AND rm.creature = d.creature AND rm.item = d.item
          )
        UNION ALL
        SELECT * FROM main.ov_drops_local;
        """)
        db.execute("PRAGMA query_only = ON")
        return db
    except BaseException:
        db.close()
        raise


def open_standard_store_ro(path: Path) -> sqlite3.Connection:
    """Open either a legacy standalone standard.sqlite3 or an overlay standard.sqlite3 read-only."""
    resolved = path.resolve()
    uri = resolved.as_uri() + "?mode=ro"
    probe = sqlite3.connect(uri, uri=True, check_same_thread=False)
    try:
        is_ov = probe.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ov_std_binding'"
        ).fetchone() is not None
    finally:
        probe.close()
    if is_ov:
        return open_overlay_standard_store(resolved)
    db = sqlite3.connect(uri, uri=True, check_same_thread=False)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only = ON")
        return db
    except BaseException:
        db.close()
        raise


def create_overlay_runtime_db(
    db_path: Path,
    *,
    build_id: str,
    schema_version: int,
    dataset_id: str,
    release_version: str,
    game_id: str,
    mode: str,
    base_release_id: str,
    base_build_id: str,
    base_db_path: Path,
    base_db_sha256: str,
    baseline_manifest_path: Path | None,
    baseline_manifest_sha256: str,
    format_version: int = OVERLAY_FORMAT_VERSION_V2,
    rules_version: str = "overlay-v2",
    members: Sequence[Mapping[str, Any]] = (),
    local_entities: Sequence[Mapping[str, Any]] = (),
    acquisitions_removed: Sequence[str] = (),
    acquisitions_linked: Sequence[Mapping[str, Any]] = (),
    acquisitions_local: Sequence[Mapping[str, Any]] = (),
    acquisition_decisions: Sequence[Mapping[str, Any]] = (),
) -> Path:
    """Create a standalone runtime overlay SQLite DB (v1 or v2) with embedded manifest sidecar."""
    if format_version not in SUPPORTED_OVERLAY_FORMAT_VERSIONS:
        raise ValueError(f"unsupported overlay format version: {format_version}")
    base_resolved = base_db_path.resolve()
    base_release = {"game": game_id, "dataset": "eldenring", "release": base_release_id}
    manifest_payload: dict[str, Any] = {
        "dataset_id": dataset_id,
        "release_version": release_version,
        "mode": mode,
        "overlay_mode": True,
        "overlay_format_version": format_version,
        "rules_version": rules_version,
        "schema_version": schema_version,
        "overlay_base": {
            "format_version": format_version,
            "release": base_release,
            "build_id": base_build_id,
            "database_path": str(base_resolved),
            "database_sha256": base_db_sha256,
            "rules_version": rules_version,
            "mode": mode,
            **(
                {
                    "baseline_manifest_path": str(baseline_manifest_path.resolve()),
                    "baseline_manifest_sha256": baseline_manifest_sha256,
                }
                if baseline_manifest_path is not None
                else {}
            ),
        },
    }
    serialized = canonical_json(manifest_payload)
    manifest_sha = sha256_text(serialized)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    src_cache: dict[str, int] = {}
    src_defaults: dict[str, Any] = {"dataset": dataset_id}

    with closing(sqlite3.connect(db_path)) as db, db:
        db.executescript(_OVERLAY_RUNTIME_DDL_COMMON)
        if schema_version == 2:
            db.executescript(_OVERLAY_RUNTIME_DDL_V2)
        db.execute("INSERT INTO ov_source_defaults VALUES(?)", (canonical_json(src_defaults),))
        db.execute(
            "INSERT INTO build_manifest VALUES(?,?,?,?)",
            (build_id, schema_version, manifest_sha, serialized),
        )
        db.execute(
            "INSERT INTO ov_binding VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                format_version,
                dataset_id,
                release_version,
                mode,
                rules_version,
                schema_version,
                canonical_json(base_release),
                base_build_id,
                base_db_sha256,
                baseline_manifest_sha256 if baseline_manifest_path is not None else None,
            ),
        )
        for m in members:
            ref_id, _ = _intern_source_refs(db, src_cache, m.get("source_refs"), src_defaults)
            db.execute(
                "INSERT INTO ov_members VALUES(?,?,?,?,?,?,?)",
                (
                    str(m["entity_id"]),
                    m.get("base_entity_id"),
                    str(m["storage_mode"]),
                    str(m.get("diff_status") or "unknown"),
                    str(m.get("mapping_status") or "unknown"),
                    str(m.get("reuse_reason") or "test"),
                    ref_id,
                ),
            )
            if str(m["storage_mode"]) == "field_override":
                db.execute(
                    "INSERT OR IGNORE INTO ov_entity_patches VALUES(?,?,?)",
                    (str(m["entity_id"]), "{}", "{}"),
                )
        for ent in local_entities:
            db.execute(
                "INSERT INTO ov_entity_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    str(ent["entity_id"]),
                    ent.get("game_id"),
                    str(ent["entity_type"]),
                    str(ent.get("subcategory") or ""),
                    ent.get("name_zh"),
                    ent.get("name_en"),
                    ent.get("name_zh_normalized"),
                    ent.get("name_en_normalized"),
                    ent.get("identity_id"),
                    ent.get("form_id"),
                    int(ent.get("identity_primary", 1)),
                    ent.get("is_dlc"),
                    ent.get("description"),
                    str(ent.get("verification_status") or "verified"),
                    "[]",
                ),
            )
        for rem_id in acquisitions_removed:
            db.execute("INSERT OR IGNORE INTO ov_acquisitions_removed VALUES(?)", (str(rem_id),))
        for ln in acquisitions_linked:
            ref_id, _ = _intern_source_refs(db, src_cache, ln.get("source_refs"), src_defaults)
            lk = str(ln["link_kind"])
            if lk in ("route_inherit_v2", "route_partial_v2"):
                db.execute(
                    "INSERT INTO ov_acquisitions_linked_v2 VALUES(" + ",".join("?" for _ in range(27)) + ")",
                    (
                        str(ln["acquisition_id"]),
                        str(ln["base_acquisition_id"]),
                        str(ln["entity_id"]),
                        lk,
                        str(ln.get("slot_or_cost_type") or "0"),
                        int(ln.get("output_quantity", 1)),
                        ln.get("is_repeatable"),
                        str(ln.get("region_mode") or "inherit"),
                        ln.get("region_val"),
                        str(ln.get("location_mode") or "inherit"),
                        ln.get("location_val"),
                        ln.get("acquisition_type_override"),
                        str(ln.get("source_entity_mode") or "inherit"),
                        ln.get("source_entity_val"),
                        str(ln.get("earliest_stage_mode") or "inherit"),
                        ln.get("earliest_stage_val"),
                        str(ln.get("requirements_mode") or "inherit"),
                        ln.get("requirements_override_json"),
                        str(ln.get("prerequisites_mode") or "inherit"),
                        ln.get("prerequisites_override_json"),
                        ln.get("source_flag_override"),
                        ln.get("source_record_id"),
                        ln.get("source_tags_json"),
                        ln.get("verification_status"),
                        ref_id,
                        str(ln.get("dual_evidence_json") or "{}"),
                        str(ln["match_basis"]),
                    ),
                )
            else:
                db.execute(
                    "INSERT INTO ov_acquisitions_linked VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        str(ln["acquisition_id"]),
                        str(ln["base_acquisition_id"]),
                        str(ln["entity_id"]),
                        lk,
                        str(ln["slot_or_cost_type"]),
                        int(ln.get("output_quantity", 1)),
                        int(ln.get("is_repeatable", 0)),
                        ln.get("source_flag_override"),
                        ln.get("prerequisites_override_json"),
                        ref_id,
                        str(ln["match_basis"]),
                    ),
                )
        for acq in acquisitions_local:
            ref_id, _ = _intern_source_refs(db, src_cache, acq.get("source_refs"), src_defaults)
            db.execute(
                "INSERT INTO ov_acquisitions_local VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    str(acq["acquisition_id"]),
                    str(acq["entity_id"]),
                    acq.get("region"),
                    acq.get("location"),
                    str(acq["acquisition_type"]),
                    acq.get("source_entity_id"),
                    canonical_json(acq["requirements"]) if acq.get("requirements") is not None else None,
                    canonical_json(acq["prerequisites"]) if acq.get("prerequisites") is not None else None,
                    acq.get("earliest_stage"),
                    acq.get("is_repeatable"),
                    str(acq.get("local_param_row_id") or ""),
                    acq.get("source_flag_id"),
                    str(acq.get("source_record_id") or ""),
                    canonical_json(acq.get("source_tags") or []),
                    str(acq.get("verification_status") or "verified"),
                    ref_id,
                    "[]",
                ),
            )
        for dec in acquisition_decisions:
            db.execute(
                "INSERT OR REPLACE INTO ov_acquisition_decisions VALUES(?,?,?,?,?,?,?)",
                (
                    str(dec["route_key"]),
                    str(dec["entity_id"]),
                    str(dec["decision"]),
                    dec.get("base_acquisition_id"),
                    dec.get("mod_acquisition_id"),
                    str(dec["reason"]),
                    str(dec.get("evidence_json") or "{}"),
                ),
            )
    return db_path


def open_overlay_runtime_connection(
    db_path: Path,
    *,
    mount_context: OverlayMountContext | None = None,
) -> tuple[sqlite3.Connection, dict[str, Any]]:
    """Open an overlay runtime SQLite DB read-only, verify its binding, and install TEMP VIEWs."""
    resolved = db_path.resolve()
    uri = resolved.as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, check_same_thread=False)
    try:
        con.row_factory = sqlite3.Row
        bm = con.execute("SELECT build_id, schema_version, manifest_json FROM build_manifest LIMIT 1").fetchone()
        if bm is None:
            raise OverlayBaselineError("overlay database is missing build_manifest")
        manifest = json.loads(str(bm["manifest_json"]))
        meta = attach_overlay_runtime_db(
            con,
            manifest=manifest,
            manifest_root=resolved.parent,
            build_id=str(bm["build_id"]),
            schema_version=int(bm["schema_version"]),
            mount_context=mount_context,
        )
        con.execute("PRAGMA query_only = ON")
        return con, meta
    except BaseException:
        con.close()
        raise

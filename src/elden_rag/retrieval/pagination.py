"""Stable, build-bound cursor pagination for ranked and grouped results."""

from __future__ import annotations

import base64
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
from typing import Any

from elden_rag.retrieval.fusion import FusedCandidate, candidate_sort_key


PAGINATION_SCHEMA = "p1-pagination-v1"


class CursorError(ValueError):
    """Raised when an opaque cursor is malformed, stale or mis-bound."""


class CursorMismatch(CursorError):
    """Raised when a cursor belongs to another build, filter or group."""


def _canonical(value: Any) -> Any:
    # StructuredFilters.values() yields pairs. Mapping.values() can also
    # unpack as pairs by accident, dropping keys for e.g. two-letter names.
    if isinstance(value, Mapping):
        return {str(key): _canonical(item) for key, item in value.items()}
    if hasattr(value, "values") and callable(value.values):
        try:
            return {str(key): _canonical(item) for key, item in value.values()}
        except (TypeError, ValueError):
            pass
    if hasattr(value, "as_dict") and callable(value.as_dict):
        return _canonical(value.as_dict())
    if hasattr(value, "model_dump") and callable(value.model_dump):
        return _canonical(value.model_dump())
    if isinstance(value, (set, frozenset)):
        return sorted((_canonical(item) for item in value), key=lambda item: json.dumps(item, sort_keys=True))
    if isinstance(value, (tuple, list)):
        return [_canonical(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def filter_hash(value: Any) -> str:
    """Return a stable SHA-256 binding for query and filter inputs.

    A SearchRequest's cursor is intentionally ignored so requesting page two
    computes the same binding as page one.
    """

    if hasattr(value, "query"):
        payload: dict[str, Any] = {}
        for name in (
            "query",
            "entity_types",
            "content_scope",
            "stat_context",
            "require_all_terms",
            "filters",
            "limit_per_group",
            "limit",
            "numeric_conditions",
            "condition_branches",
            "automatic_conditions",
            "ignored_conditions",
            "scope_binding",
            "retain_results",
            "manual_weapon_types",
        ):
            if hasattr(value, name):
                payload[name] = getattr(value, name)
        for name in ("catalog_regions", "catalog_acquisition_types", "manual_armor_slots"):
            if selected := getattr(value, name, ()):
                payload[name] = sorted(selected)
        if semantic_queries := getattr(value, "semantic_queries", ()):
            payload["semantic_queries"] = semantic_queries
        if getattr(getattr(value, "filters", None), "_named_shared_weight", False):
            payload["named_shared_weight"] = True
        if getattr(value, "supports_content_scope", True) is False:
            payload["supports_content_scope"] = False
        if place := getattr(value, "verified_place", None):
            payload["verified_place"] = place
        if getattr(value, "allow_local_descriptions", True) is False:
            payload["allow_local_descriptions"] = False
        if getattr(value, "allow_original_topics", False) is True:
            payload["allow_original_topics"] = True
        allowed = getattr(value, "allowed_entity_ids", None)
        if allowed is not None:
            payload["allowed_entity_ids"] = sorted(allowed)
        value = payload
    elif isinstance(value, Mapping):
        value = {key: item for key, item in value.items() if key not in {"cursor", "next_cursor"}}
    canonical = json.dumps(_canonical(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


filter_fingerprint = filter_hash
_compute_filter_hash = filter_hash


def _safe_key(value: Any) -> Any:
    if isinstance(value, tuple):
        return [_safe_key(item) for item in value]
    if isinstance(value, list):
        return [_safe_key(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _item_key(item: Any) -> tuple[Any, ...]:
    if isinstance(item, FusedCandidate):
        return candidate_sort_key(item)
    if hasattr(item, "representative") and isinstance(item.representative, FusedCandidate):
        return (*candidate_sort_key(item.representative), str(getattr(item, "group_id", "")))
    if isinstance(item, Mapping):
        if "sort_key" in item:
            raw = item["sort_key"]
            return tuple(raw) if isinstance(raw, (tuple, list)) else (raw,)
        return (
            str(item.get("entity_id") or item.get("group_id") or item.get("id") or ""),
        )
    if hasattr(item, "entity_id"):
        return (str(item.entity_id),)
    return (str(item),)


@dataclass(frozen=True, slots=True)
class PageCursor:
    build_id: str
    filter_hash: str
    group: str
    position: int = 0
    last_key: tuple[Any, ...] = ()
    schema: str = PAGINATION_SCHEMA
    positions: tuple[tuple[str, int], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.build_id, str) or not self.build_id:
            raise CursorError("cursor build_id must be non-empty")
        if not isinstance(self.filter_hash, str) or not self.filter_hash:
            raise CursorError("cursor filter_hash must be non-empty")
        if not isinstance(self.group, str) or not self.group:
            raise CursorError("cursor group must be non-empty")
        if self.schema != PAGINATION_SCHEMA:
            raise CursorError("unsupported cursor schema")
        if type(self.position) is not int or self.position < 0:
            raise CursorError("cursor position must be a non-negative integer")
        if any(not isinstance(key, str) or not key or type(n) is not int or n < 0 for key, n in self.positions):
            raise CursorError("cursor group offsets must be non-negative integers")
        if len(dict(self.positions)) != len(self.positions):
            raise CursorError("duplicate cursor group")

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "build_id": self.build_id,
            "filter_hash": self.filter_hash,
            "group": self.group,
            "position": self.position,
            "last_key": _safe_key(self.last_key),
            "positions": {key: value for key, value in self.positions},
        }


Cursor = PageCursor


class CursorCodec:
    """Small adapter useful for API layers that keep cursor policy state."""

    schema = PAGINATION_SCHEMA

    @staticmethod
    def encode(cursor: PageCursor) -> str:
        return encode_cursor(cursor)

    @staticmethod
    def decode(
        token: str,
        *,
        expected_build_id: str | None = None,
        expected_filter_hash: str | None = None,
        expected_group: str | None = None,
    ) -> PageCursor:
        return decode_cursor(
            token,
            expected_build_id=expected_build_id,
            expected_filter_hash=expected_filter_hash,
            expected_group=expected_group,
        )


def encode_cursor(
    cursor: PageCursor | None = None,
    *,
    build_id: str | None = None,
    filter_hash_value: str | None = None,
    filter_hash: str | None = None,
    group: str = "all",
    position: int = 0,
    last_key: Sequence[Any] = (),
    positions: Mapping[str, int] | None = None,
) -> str:
    """Encode a cursor as URL-safe canonical JSON.

    The keyword form is convenient for service adapters; callers can also
    construct a :class:`PageCursor` directly.
    """

    if cursor is None:
        if filter_hash is not None:
            if filter_hash_value is not None and filter_hash_value != filter_hash:
                raise CursorError("filter_hash and filter_hash_value disagree")
            filter_hash_value = filter_hash
        if build_id is None or filter_hash_value is None:
            raise CursorError("build_id and filter_hash are required")
        cursor = PageCursor(
            build_id=build_id,
            filter_hash=filter_hash_value,
            group=group,
            position=position,
            last_key=tuple(last_key),
            positions=tuple(sorted((positions or {}).items())),
        )
    payload = json.dumps(cursor.as_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_cursor(
    token: str,
    *,
    expected_build_id: str | None = None,
    expected_filter_hash: str | None = None,
    expected_group: str | None = None,
) -> PageCursor:
    if not isinstance(token, str) or not token:
        raise CursorError("cursor must be a non-empty string")
    try:
        padded = token + "=" * (-len(token) % 4)
        raw = base64.b64decode(padded.encode("ascii"), altchars=b"-_", validate=True)
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError, RecursionError, base64.binascii.Error) as exc:
        raise CursorError("cursor is not valid base64 JSON") from exc
    if not isinstance(payload, Mapping):
        raise CursorError("cursor payload must be an object")
    try:
        positions = payload.get("positions", {})
        if not isinstance(positions, Mapping):
            raise CursorError("cursor positions must be an object")
        last_key = payload.get("last_key", [])
        if not isinstance(last_key, list):
            raise CursorError("cursor ordering key must be an array")
        cursor = PageCursor(
            schema=payload.get("schema"),
            build_id=payload["build_id"],
            filter_hash=payload["filter_hash"],
            group=payload.get("group", "all"),
            position=payload.get("position", 0),
            last_key=tuple(last_key),
            positions=tuple(sorted(positions.items())),
        )
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, CursorError):
            raise
        raise CursorError("cursor fields are invalid") from exc
    if expected_build_id is not None and cursor.build_id != expected_build_id:
        raise CursorMismatch("cursor build ID does not match the active build")
    if expected_filter_hash is not None and cursor.filter_hash != expected_filter_hash:
        raise CursorMismatch("cursor filter hash does not match the request")
    if expected_group is not None and cursor.group != expected_group:
        raise CursorMismatch("cursor group does not match the requested group")
    return cursor


@dataclass(frozen=True, slots=True)
class Page:
    items: tuple[Any, ...]
    total: int
    next_cursor: str | None
    limit: int
    group: str
    build_id: str
    filter_hash: str
    position: int

    @property
    def has_more(self) -> bool:
        return self.next_cursor is not None

    def as_dict(self) -> dict[str, Any]:
        return {
            "items": [item.as_dict() if hasattr(item, "as_dict") else item for item in self.items],
            "total": self.total,
            "next_cursor": self.next_cursor,
            "limit": self.limit,
            "group": self.group,
            "build_id": self.build_id,
            "filter_hash": self.filter_hash,
            "position": self.position,
        }


def paginate(
    items: Iterable[Any],
    *,
    limit: int = 10,
    cursor: str | None = None,
    build_id: str | None = None,
    filter_hash_value: str | None = None,
    filter_hash: str | None = None,
    group: str = "all",
    key: Callable[[Any], Sequence[Any]] | None = None,
) -> Page:
    """Paginate an already ranked sequence with a build-bound cursor."""

    if type(limit) is not int or not 1 <= limit <= 10000:
        raise ValueError("limit must be an integer between 1 and 10000")
    values = tuple(items)
    if build_id is None:
        builds = {str(item.build_id) for item in values if hasattr(item, "build_id")}
        if len(builds) > 1:
            raise CursorError("items belong to different builds")
        build_id = next(iter(builds), "unknown-build")
    if filter_hash is not None:
        if filter_hash_value is not None and filter_hash_value != filter_hash:
            raise CursorError("filter_hash and filter_hash_value disagree")
        filter_hash_value = filter_hash
    if filter_hash_value is None:
        filter_hash_value = _compute_filter_hash({"group": group})
    item_key = key or _item_key
    # Stable sorting is part of the contract.  Callers may pass a pre-ranked
    # sequence, but sorting here makes pagination safe for dict-based adapters.
    values = tuple(sorted(values, key=lambda item: tuple(item_key(item))))
    start = 0
    if cursor is not None:
        decoded = decode_cursor(
            cursor,
            expected_build_id=build_id,
            expected_filter_hash=filter_hash_value,
            expected_group=group,
        )
        start = decoded.position
        if start > len(values):
            raise CursorMismatch("cursor position is beyond this result set")
        if start and decoded.last_key and tuple(_safe_key(item_key(values[start - 1]))) != tuple(decoded.last_key):
            raise CursorMismatch("cursor ordering key no longer matches the result set")
    return _page_slice(values, start, limit, build_id, filter_hash_value, group, item_key)


def _page_slice(
    values: tuple[Any, ...], start: int, limit: int, build_id: str, filter_hash_value: str,
    group: str, item_key: Callable[[Any], Sequence[Any]],
) -> Page:
    end = min(start + limit, len(values))
    page_items = values[start:end]
    next_token = None
    if end < len(values):
        next_token = encode_cursor(
            build_id=build_id,
            filter_hash_value=filter_hash_value,
            group=group,
            position=end,
            last_key=_safe_key(item_key(values[end - 1])) if end else (),
        )
    return Page(
        items=page_items,
        total=len(values),
        next_cursor=next_token,
        limit=limit,
        group=group,
        build_id=build_id,
        filter_hash=filter_hash_value,
        position=start,
    )


@dataclass(frozen=True, slots=True)
class GroupedPage:
    groups: Mapping[str, Page]
    total: int
    next_cursor: str | None
    build_id: str
    filter_hash: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "groups": {key: page.as_dict() for key, page in self.groups.items()},
            "total": self.total,
            "next_cursor": self.next_cursor,
            "build_id": self.build_id,
            "filter_hash": self.filter_hash,
        }


def validate_group_offsets(positions: Mapping[str, int], lengths: Mapping[str, int], limit: int) -> None:
    """A composite page advances every non-exhausted group in the same step."""
    depth = max(positions.values(), default=0)
    if (
        limit <= 0 or not depth or depth % limit or depth >= max(lengths.values(), default=0)
        or positions != {name: min(depth, size) for name, size in lengths.items()}
    ):
        raise CursorMismatch("cursor positions do not match the active result groups")


def _group_order(
    groups: Mapping[str, tuple[Any, ...]], item_key: Callable[[Any], Sequence[Any]], limit: int,
) -> tuple[str]:
    # Bind both the rank and the members hidden behind each folded card.
    # Only the digest goes into the cursor, never the potentially long ID list.
    def identity(item: Any) -> tuple[Any, ...]:
        if isinstance(item, Mapping):
            return item_key(item), item.get("entity_id") or item.get("id"), item.get("variant_entity_ids")
        return item_key(item), getattr(item, "entity_id", None), getattr(item, "variant_entity_ids", None)

    order = [(name, [identity(item) for item in values]) for name, values in groups.items()]
    encoded = json.dumps((limit, order), ensure_ascii=False, separators=(",", ":"), default=str)
    return (hashlib.sha256(encoded.encode("utf-8")).hexdigest(),)


def paginate_groups(
    groups: Mapping[str, Iterable[Any]],
    *,
    limit_per_group: int = 10,
    cursor: str | None = None,
    build_id: str | None = None,
    filter_hash_value: str | None = None,
    filter_hash: str | None = None,
    key: Callable[[Any], Sequence[Any]] | None = None,
) -> GroupedPage:
    """Paginate every category with one composite cursor."""

    if type(limit_per_group) is not int or not 1 <= limit_per_group <= 10000:
        raise ValueError("limit_per_group must be an integer between 1 and 10000")
    materialized = {str(group): tuple(items) for group, items in sorted(groups.items(), key=lambda item: str(item[0]))}
    all_items = tuple(item for values in materialized.values() for item in values)
    if build_id is None:
        builds = {str(item.build_id) for item in all_items if hasattr(item, "build_id")}
        if len(builds) > 1:
            raise CursorError("groups belong to different builds")
        build_id = next(iter(builds), "unknown-build")
    if filter_hash is not None:
        if filter_hash_value is not None and filter_hash_value != filter_hash:
            raise CursorError("filter_hash and filter_hash_value disagree")
        filter_hash_value = filter_hash
    if filter_hash_value is None:
        filter_hash_value = _compute_filter_hash(tuple(materialized))
    positions: dict[str, int] = {}
    item_key = key or _item_key
    order: tuple[str, ...] = ()
    if cursor is not None:
        decoded = decode_cursor(cursor, expected_build_id=build_id, expected_filter_hash=filter_hash_value, expected_group="groups")
        positions = dict(decoded.positions)
        validate_group_offsets(positions, {name: len(values) for name, values in materialized.items()}, limit_per_group)
    ordered = {name: tuple(sorted(values, key=item_key)) for name, values in materialized.items()}
    if cursor is not None:
        order = _group_order(ordered, item_key, limit_per_group)
        if decoded.position or decoded.last_key != order:
            raise CursorMismatch("cursor ordering or group members have changed")
    pages: dict[str, Page] = {}
    next_positions: dict[str, int] = {}
    for group, values in ordered.items():
        position = positions.get(group, 0)
        page = _page_slice(values, position, limit_per_group, build_id, filter_hash_value, group, item_key)
        pages[group] = page
        next_positions[group] = position + len(page.items)
    has_more = any(next_positions[group] < pages[group].total for group in materialized)
    next_token = None
    if has_more:
        next_token = encode_cursor(
            build_id=build_id,
            filter_hash_value=filter_hash_value,
            group="groups",
            positions=next_positions,
            last_key=order or _group_order(ordered, item_key, limit_per_group),
        )
    return GroupedPage(pages, sum(page.total for page in pages.values()), next_token, build_id, filter_hash_value)


paginate_grouped = paginate_groups
paginate_results = paginate


__all__ = [
    "Cursor",
    "CursorCodec",
    "CursorError",
    "CursorMismatch",
    "GroupedPage",
    "PAGINATION_SCHEMA",
    "Page",
    "PageCursor",
    "decode_cursor",
    "encode_cursor",
    "filter_fingerprint",
    "filter_hash",
    "paginate",
    "paginate_grouped",
    "paginate_groups",
    "paginate_results",
]

"""Bounded, ephemeral ranked references. Body text is loaded only for each page."""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, fields, is_dataclass, replace
import json
from threading import RLock
import time
from typing import Any
from uuid import uuid4
from weakref import WeakValueDictionary

from elden_rag.retrieval.pagination import (
    CursorMismatch, PageCursor, decode_cursor, encode_cursor, filter_hash, validate_group_offsets,
)
from elden_rag.retrieval.folding import DisplayGroup


def player_sort_key(item: DisplayGroup) -> tuple[Any, ...]:
    weight_key = min((v.candidate.diagnostics.get('player_weight_missing', False),
                      v.candidate.diagnostics.get('player_weight', 0)) for v in item.variants)
    return (-max(v.candidate.diagnostics.get('player_name_tier', 1) for v in item.variants),
            -max(v.candidate.diagnostics.get('player_description_numeric_matches', 0) for v in item.variants),
            *weight_key,
            -max(v.candidate.diagnostics.get('player_description_score', 0) for v in item.variants),
            *item.representative.sort_key, item.group_id)


def _reference(group: DisplayGroup) -> DisplayGroup:
    def trimmed(candidate: Any) -> Any:
        channels = candidate.diagnostics.get('channel_diagnostics', {})
        diagnostics = {'channel_diagnostics': {
            channel: [{key: deepcopy(value) for key, value in record.items()
                       if key in {'hit_channel','quest_projection','quest_source_refs'}}
                      for record in (records if isinstance(records, list) else [records])]
            for channel, records in channels.items()
        }}
        return replace(candidate, diagnostics=diagnostics)
    representative = trimmed(group.representative)
    variants = tuple(
        replace(v, candidate=representative if v.candidate is group.representative else trimmed(v.candidate))
        for v in group.variants
    )
    return replace(group, representative=representative, variants=variants,
                   diagnostics={'same_name_difference': bool(group.diagnostics.get('same_name_difference'))})


def _reference_json(value: Any) -> Any:
    """Project one dataclass at a time, leaving nested fields to the JSON encoder."""
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: getattr(value, field.name) for field in fields(value)}
    return str(value)


def _json_size(values: Sequence[Any], *, default: Any = str) -> int:
    return len(json.dumps(values, ensure_ascii=False, default=default).encode("utf-8"))


def annotate_same_names(
    groups: Sequence[DisplayGroup], entities: Mapping[str, Mapping[str, Any] | None],
) -> tuple[DisplayGroup, ...]:
    by_name = {}
    for group in groups:
        by_name.setdefault(group.display_name.casefold(), []).append(group)
    distinguishable = set()
    for matches in by_name.values():
        intros = {(str((entities.get(group.entity_id) or {}).get('description') or '').strip().split('\n') or [''])[0]
                  for group in matches}
        if len(matches) > 1 and len(intros - {''}) > 1:
            distinguishable.update(group.group_id for group in matches)
    return tuple(replace(group, diagnostics={**group.diagnostics, 'same_name_difference': group.group_id in distinguishable})
                 for group in groups)


@dataclass(frozen=True)
class RankedReferences:
    main: tuple[DisplayGroup, ...]
    weak: tuple[DisplayGroup, ...]
    configurations: dict[str, Any]
    template: Any
    version: str
    fingerprint: str
    expires: float
    size: int


class SearchResults:
    def __init__(self, *, capacity: int = 32, max_bytes: int = 8 * 1024 * 1024, ttl: float = 300) -> None:
        self.capacity, self.max_bytes, self.ttl = capacity, max_bytes, ttl
        self.entries: OrderedDict[str, RankedReferences] = OrderedDict()
        self.lock = RLock()
        self._readers: WeakValueDictionary[str, Any] = WeakValueDictionary()

    def reader_version(self, reader: Any) -> str:
        """Do not expose a process address in the cursor or extend a borrowed reader's life."""
        with self.lock:
            for key, current in self._readers.items():
                if reader is current:
                    return key
            key = uuid4().hex
            try:
                self._readers[key] = reader
            except TypeError:
                # In-process adapters without weak-reference support have no database lifetime.
                return filter_hash({"adapter": id(reader)})
            return key

    def clear(self) -> None:
        with self.lock:
            self.entries.clear()

    def _purge(self) -> None:
        now = time.monotonic()
        for key in tuple(self.entries):
            if self.entries[key].expires <= now:
                del self.entries[key]

    def retain(
        self, *, main: Sequence[DisplayGroup], weak: Sequence[DisplayGroup],
        configurations: Mapping[str, Any], template: Any, version: str, fingerprint: str, limit: int,
    ) -> str | None:
        if len(main) <= limit and len(weak) <= limit:
            return None
        if configurations:
            ids = {v.entity_id for source in (main, weak) for group in source for v in group.variants}
            configurations = {eid: rows for eid, rows in configurations.items() if eid in ids}
        else:
            configurations = {}
        template = template.model_copy(update={
            'groups': [], 'weak_results': [], 'next_cursor': None, 'ordered_result_ids': [],
        })
        size = _json_size([configurations, template.model_dump()])
        if size > self.max_bytes:
            return None
        # With the default JSON separators, the two brackets around each extra
        # nonempty batch cost exactly as many UTF-8 bytes as the joining ", ".
        kept_main: list[DisplayGroup] = []
        kept_weak: list[DisplayGroup] = []
        for source, kept in ((main, kept_main), (weak, kept_weak)):
            for offset in range(0, len(source), 32):
                batch = [_reference(group) for group in source[offset:offset + 32]]
                size += _json_size(batch, default=_reference_json)
                if size > self.max_bytes:
                    return None
                kept.extend(batch)
        main, weak = tuple(kept_main), tuple(kept_weak)
        configurations = deepcopy(configurations)
        template = template.model_copy(deep=True)
        key = uuid4().hex
        entry = RankedReferences(main, weak, configurations, template, version, fingerprint, time.monotonic()+self.ttl, size)
        with self.lock:
            self._purge()
            self.entries[key] = entry
            while len(self.entries) > self.capacity or sum(e.size for e in self.entries.values()) > self.max_bytes:
                self.entries.popitem(last=False)
        return self._cursor(key, entry, min(limit, len(main)), min(limit, len(weak)))

    @staticmethod
    def _cursor(key: str, entry: RankedReferences, main: int, weak: int) -> str | None:
        if main >= len(entry.main) and weak >= len(entry.weak):
            return None
        return encode_cursor(PageCursor(entry.version, entry.fingerprint, key,
                                        positions=(('main', main), ('weak', weak))))

    def page(
        self, token: str, *, version: str, fingerprint: str, limit: int,
    ) -> tuple[RankedReferences, tuple[DisplayGroup, ...], tuple[DisplayGroup, ...], str | None]:
        cursor = decode_cursor(token, expected_build_id=version, expected_filter_hash=fingerprint)
        with self.lock:
            self._purge()
            entry = self.entries.get(cursor.group)
            if entry is None:
                raise CursorMismatch('排序结果已过期或服务已更新，请重新搜索。')
            if entry.version != version or entry.fingerprint != fingerprint:
                raise CursorMismatch('资料或查询范围已变化，请重新搜索。')
            positions = dict(cursor.positions)
            if cursor.position or cursor.last_key:
                raise CursorMismatch('结果位置无效，请重新搜索。')
            validate_group_offsets(positions, {"main": len(entry.main), "weak": len(entry.weak)}, limit)
            start, weak_start = positions['main'], positions['weak']
            main, weak = entry.main[start:start+limit], entry.weak[weak_start:weak_start+limit]
            return entry, main, weak, self._cursor(cursor.group, entry, start+len(main), weak_start+len(weak))

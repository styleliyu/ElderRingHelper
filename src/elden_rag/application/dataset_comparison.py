"""Project verified comparisons without exposing private evidence records."""
from __future__ import annotations

from collections.abc import Callable, Set
from dataclasses import dataclass
from functools import cache
from typing import Literal

from elden_rag.domain.dataset import Address, Release, Slot
from elden_rag.storage.dataset_comparison import ComparedField, Comparison, ComparisonReader


@dataclass(frozen=True)
class DisplayField:
    slot: Slot
    comparison: str
    original_state: str | None
    target_state: str | None
    original_value: float | str | bool | None
    target_value: float | str | bool | None


@dataclass(frozen=True)
class EntryComparison:
    original: Address
    target: Address
    status: Literal["matched", "removed"]
    target_link: Address | None
    fields: tuple[DisplayField, ...]


class ComparisonService:
    def __init__(
        self, reader: ComparisonReader, detail_exists: Callable[[Address], bool], allowed_slots: Set[Slot],
    ) -> None:
        self._reader = reader
        self._detail_exists = detail_exists
        self._slots = frozenset(allowed_slots)

    @staticmethod
    def _proofs(link: Comparison, field: ComparedField) -> tuple[tuple[Release, str | None], ...]:
        original, target = link.original.owner, link.target.owner
        required = []
        if field.original_state is not None:
            required.append((original, field.original_proof))
        if field.inheritance_proof is not None:
            required.extend(((target, field.inheritance_proof), (original, field.target_proof)))
        elif field.target_state is not None:
            required.append((target, field.target_proof))
        return tuple(required)

    def compare(self, address: Address) -> tuple[EntryComparison, ...]:
        links = self._reader.lookup(address)
        requested = [(link.target.owner, link.proof) for link in links]
        requested.extend(
            ref for link in links for field in link.fields if field.slot in self._slots
            for ref in self._proofs(link, field)
        )
        visible = self._reader.displayable_bundles(requested)
        exists = cache(self._detail_exists)
        results = []
        for link in links:
            if (link.target.owner, link.proof) not in visible or not exists(link.original):
                continue
            target = link.target if link.status == "matched" else None
            if exists(link.target) != (target is not None):
                continue
            fields = tuple(
                DisplayField(f.slot, f.comparison, f.original_state, f.target_state, f.original_value, f.target_value)
                for f in link.fields if f.slot in self._slots
                and all(ref in visible for ref in self._proofs(link, f))
            )
            results.append(EntryComparison(link.original, link.target, link.status, target, fields))
        return tuple(results)

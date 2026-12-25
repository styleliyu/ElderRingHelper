"""Project verified comparisons without exposing private evidence records."""
from __future__ import annotations

from collections.abc import Callable, Set
from dataclasses import dataclass
from typing import Literal

from elden_rag.domain.dataset import Address, Slot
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

    def _visible(self, link: Comparison, field: ComparedField) -> bool:
        if field.slot not in self._slots:
            return False
        permitted = self._reader.displayable
        original, target = link.original.owner, link.target.owner
        if field.original_state is not None and not permitted(original, field.original_proof):
            return False
        if field.inheritance_proof is not None:
            return permitted(target, field.inheritance_proof) and permitted(original, field.target_proof)
        return field.target_state is None or permitted(target, field.target_proof)

    def compare(self, address: Address) -> tuple[EntryComparison, ...]:
        results = []
        for link in self._reader.lookup(address):
            if not self._reader.displayable(link.target.owner, link.proof):
                continue
            if not self._detail_exists(link.original):
                continue
            target = link.target if link.status == "matched" else None
            if target is not None and not self._detail_exists(target):
                continue
            fields = tuple(
                DisplayField(f.slot, f.comparison, f.original_state, f.target_state, f.original_value, f.target_value)
                for f in link.fields if self._visible(link, f)
            )
            results.append(EntryComparison(link.original, link.target, link.status, target, fields))
        return tuple(results)

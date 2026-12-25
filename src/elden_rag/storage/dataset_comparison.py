"""Read reviewed correspondences in a published, offline standard store."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from hashlib import sha256
import json
import sqlite3
from typing import Literal

from elden_rag.domain.dataset import Address, Evidence, Publication, Release, Slot


@dataclass(frozen=True)
class ComparedField:
    slot: Slot
    comparison: Literal["modified", "inherited", "equal", "uncompared"]
    original_state: str | None
    target_state: str | None
    original_value: float | str | bool | None
    target_value: float | str | bool | None
    original_proof: str | None
    target_proof: str | None
    inheritance_proof: str | None


@dataclass(frozen=True)
class Comparison:
    original: Address
    target: Address
    status: Literal["matched", "removed"]
    proof: str
    fields: tuple[ComparedField, ...]


@dataclass(frozen=True, slots=True)
class _StoredField:
    state: str
    value: str | None
    proof: str
    source_release: str
    source_entity: str
    inherited: str | None


def _compare_field(
    slot: str, before: _StoredField | None, after: _StoredField | None,
    original: tuple[str, str], target: tuple[str, str],
) -> ComparedField | None:
    if before and (before.inherited or (before.source_release, before.source_entity) != original):
        return None
    if after:
        source = after.source_release, after.source_entity
        if after.inherited is not None:
            if (source != original or before is None or after.proof != before.proof
                    or after.value != before.value or after.state != before.state):
                return None
        elif source != target:
            return None
    known = {"known", "absent"}
    if not before or not after or before.state not in known or after.state not in known:
        comparison = "uncompared"
    elif before.state != after.state or before.value != after.value:
        comparison = "modified"
    elif after.inherited is not None:
        comparison = "inherited"
    else:
        comparison = "equal"
    return ComparedField(
        slot=Slot.model_validate_json(slot), comparison=comparison,
        original_state=before.state if before else None,
        target_state=after.state if after else None,
        original_value=json.loads(before.value) if before and before.value is not None else None,
        target_value=json.loads(after.value) if after and after.value is not None else None,
        original_proof=before.proof if before else None,
        target_proof=after.proof if after else None,
        inheritance_proof=after.inherited if after else None,
    )


def _verified(owner: Release, bundle: str, rows: list[tuple[str, str]]) -> bool:
    payload = []
    for digest, raw in rows:
        if sha256(raw.encode()).hexdigest() != digest:
            return False
        try:
            Evidence.model_validate_json(raw).require(owner, "display")
        except ValueError:
            return False
        payload.append(raw)
    encoded = json.dumps(sorted(payload), ensure_ascii=False, separators=(",", ":")).encode()
    return bool(payload) and sha256(encoded).hexdigest() == bundle


class ComparisonReader:
    """Keep the original → mod orientation even when queried from a mod."""

    def __init__(
        self, db: sqlite3.Connection, base: Publication, mods: tuple[Publication, ...]
    ) -> None:
        if base.identity.dataset != "eldenring":
            raise ValueError("expected a base game publication")
        self._db = db
        self._base = base.identity
        self._base_key = self._key(base, None)
        self._mods = {}
        for mod in mods:
            if mod.baseline != self._base or mod.identity.dataset in self._mods:
                raise ValueError("wrong baseline or duplicate active dataset")
            self._mods[mod.identity.dataset] = (mod.identity, self._key(mod, self._base_key))

    def _key(self, publication: Publication, baseline: str | None) -> str:
        owner = publication.identity
        row = self._db.execute(
            """SELECT id FROM releases WHERE game=? AND dataset=? AND version=?
               AND scope=? AND baseline IS ? AND rag_hash=? AND detail_hash=?""",
            (owner.game, owner.dataset, owner.release, publication.scope, baseline,
             publication.rag_sha256, publication.detail_sha256),
        ).fetchone()
        if row is None:
            raise ValueError("publication is missing or mismatched")
        return row[0]

    def lookup(self, address: Address) -> tuple[Comparison, ...]:
        reverse = address.owner == self._base
        active = {
            key: owner for owner, key in self._mods.values()
            if reverse or address.owner == owner
        }
        if not reverse and not active:
            raise ValueError("inactive release")
        if not active:
            return ()
        predicate = "original=?" if reverse else "target=?"
        rows = self._db.execute(
            f"""SELECT target_release, original, target, status, proof FROM correspondences
                WHERE base_release=? AND {predicate}
                AND target_release IN (SELECT value FROM json_each(?))
                AND status IN ('matched', 'removed')""",
            (self._base_key, address.entity, json.dumps(list(active))),
        ).fetchall()
        wanted = {
            item for key, original, target, status, _ in rows if status == "matched"
            for item in ((self._base_key, original), (key, target))
        }
        facts = self._fields(wanted)
        results = []
        for key, original, target, status, proof in sorted(
            rows, key=lambda row: (active[row[0]].dataset, row[1], row[2]),
        ):
            left, right = (self._base_key, original), (key, target)
            before, after = facts.get(left, {}), facts.get(right, {})
            fields = tuple(
                item for slot in sorted(before.keys() | after.keys())
                if (item := _compare_field(slot, before.get(slot), after.get(slot), left, right))
            ) if status == "matched" else ()
            results.append(Comparison(
                original=Address(owner=self._base, entity=original),
                target=Address(owner=active[key], entity=target),
                status=status, proof=proof, fields=fields,
            ))
        return tuple(results)

    def _fields(
        self, wanted: set[tuple[str, str]],
    ) -> dict[tuple[str, str], dict[str, _StoredField]]:
        facts: dict[tuple[str, str], dict[str, _StoredField]] = defaultdict(dict)
        if not wanted:
            return facts
        rows = self._db.execute(
            """SELECT f.release, f.entity, f.slot, f.state, f.value, f.proof,
                      f.source_release, f.source_entity, f.inheritance_proof
               FROM json_each(?) r CROSS JOIN resolved_fields f
               WHERE f.release=json_extract(r.value,'$[0]') AND f.entity=json_extract(r.value,'$[1]')""",
            (json.dumps(sorted(wanted)),),
        )
        for release, entity, slot, *data in rows:
            facts[release, entity][slot] = _StoredField(*data)
        return facts

    def displayable(self, owner: Release, bundle: str | None) -> bool:
        return bool(bundle and (owner, bundle) in self.displayable_bundles([(owner, bundle)]))

    def displayable_bundles(
        self, requested: Iterable[tuple[Release, str | None]],
    ) -> frozenset[tuple[Release, str]]:
        """Validate each unique release and complete evidence bundle once per request."""
        keys = {owner: key for owner, key in self._mods.values()}
        keys[self._base] = self._base_key
        wanted = {(keys[owner], bundle): owner for owner, bundle in requested if owner in keys and bundle}
        if not wanted:
            return frozenset()
        rows = self._db.execute(
            """SELECT es.release, es.bundle, s.digest, s.metadata
               FROM json_each(?) r CROSS JOIN evidence_sources es
               JOIN sources s ON es.release=s.release AND es.source=s.digest
               WHERE es.release=json_extract(r.value,'$[0]') AND es.bundle=json_extract(r.value,'$[1]')""",
            (json.dumps(list(wanted)),),
        )
        sources: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
        for key, bundle, digest, raw in rows:
            sources[key, bundle].append((digest, raw))
        return frozenset(
            (owner, bundle) for (key, bundle), owner in wanted.items()
            if _verified(owner, bundle, sources[key, bundle])
        )

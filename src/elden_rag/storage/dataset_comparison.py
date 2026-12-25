"""Read reviewed correspondences in a published, offline standard store."""
from __future__ import annotations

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
        if not reverse and not any(address.owner == owner for owner, _ in self._mods.values()):
            raise ValueError("inactive release")
        predicate = "original=?" if reverse else "target=?"
        results = []
        for dataset in sorted(self._mods):
            owner, key = self._mods[dataset]
            if not reverse and address.owner != owner:
                continue
            rows = self._db.execute(
                f"""SELECT original, target, status, proof FROM correspondences
                    WHERE base_release=? AND target_release=? AND {predicate}
                    AND status IN ('matched', 'removed') ORDER BY original, target""",
                (self._base_key, key, address.entity),
            )
            for original, target, status, proof in rows:
                results.append(Comparison(
                    original=Address(owner=self._base, entity=original),
                    target=Address(owner=owner, entity=target),
                    status=status,
                    proof=proof,
                    fields=self._fields(key, original, target) if status == "matched" else (),
                ))
        return tuple(results)

    def displayable(self, owner: Release, bundle: str | None) -> bool:
        """Only accept a complete, reviewed evidence bundle from the bound release."""
        if not bundle:
            return False
        if owner == self._base:
            key = self._base_key
        else:
            active = self._mods.get(owner.dataset)
            if not active or active[0] != owner:
                return False
            key = active[1]
        rows = self._db.execute(
            """SELECT s.digest, s.metadata FROM evidence_sources es
               JOIN sources s ON es.release=s.release AND es.source=s.digest
               WHERE es.release=? AND es.bundle=? ORDER BY s.metadata""",
            (key, bundle),
        )
        payload = []
        for digest, raw in rows:
            if sha256(raw.encode()).hexdigest() != digest:
                return False
            try:
                Evidence.model_validate_json(raw).require(owner, "display")
            except ValueError:
                return False
            payload.append(raw)
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        return bool(payload) and sha256(encoded).hexdigest() == bundle

    def _fields(self, key: str, original: str, target: str) -> tuple[ComparedField, ...]:
        rows = self._db.execute(
            """SELECT slot, comparison, original_state, target_state, original_value,
                      target_value, original_proof, target_proof, inheritance_proof
               FROM field_comparisons WHERE base_release=? AND original=?
               AND target_release=? AND target=? ORDER BY slot""",
            (self._base_key, original, key, target),
        )
        return tuple(
            ComparedField(
                slot=Slot.model_validate_json(slot),
                comparison=comparison,
                original_state=before,
                target_state=after,
                original_value=json.loads(old) if old is not None else None,
                target_value=json.loads(new) if new is not None else None,
                original_proof=old_proof,
                target_proof=new_proof,
                inheritance_proof=inheritance,
            )
            for slot, comparison, before, after, old, new, old_proof, new_proof, inheritance in rows
        )

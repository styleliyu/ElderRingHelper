"""Explicit, source-bound review decisions. Legacy hints cannot serve as a review."""
from __future__ import annotations

import math

from pydantic import Field, model_validator

from elden_rag.domain.comparison import ComparisonScope
from elden_rag.domain.dataset import Evidence, Fact, Mapping
from elden_rag.ingest.review_input import placeholder


def _check_proof(proof: Evidence | None) -> None:
    if (proof is None or len(set(proof.uses)) != len(proof.uses)
            or any(placeholder(key) for key in (proof.license, proof.revision, proof.locator, proof.source))):
        raise ValueError("expected a reviewed source, location, revision and grant")


class ComparisonReview(ComparisonScope):
    mappings: tuple[Mapping, ...] = Field(min_length=1)
    facts: tuple[Fact, ...] = ()

    @model_validator(mode="after")
    def check_decisions(self) -> ComparisonReview:
        mods = {m.identity: m for m in self.mods}
        statuses = {}
        pairs = set()
        originals = set()
        for link in self.mappings:
            mod = mods.get(link.target.owner)
            if mod is None or link.original is None or link.status not in ("matched", "removed"):
                raise ValueError("explicit release-bound pairs required")
            link.validate_for(mod)
            _check_proof(link.proof)
            if (link.original, link.target) in pairs:
                raise ValueError("duplicate correspondence")
            pairs.add((link.original, link.target))
            originals.add(link.original)
            if statuses.setdefault(link.target, link.status) != link.status:
                raise ValueError("conflicting tombstone")
        if {a.owner for a in statuses} != mods.keys():
            raise ValueError("missing mod decisions")
        active = originals | {a for a, status in statuses.items() if status == "matched"}
        seen = set()
        for fact in self.facts:
            _check_proof(fact.evidence)
            key = (fact.address, fact.slot)
            if fact.address not in active or fact.slot not in self.slots or key in seen:
                raise ValueError("duplicate, unmapped or unapproved fact")
            seen.add(key)
            if fact.state == "known":
                value = fact.value
                if type(value) is not float or not math.isfinite(value) or value < 0:
                    raise ValueError("expected a nonnegative numeric fact")
                if fact.slot.unit == "attribute_points" and not value.is_integer():
                    raise ValueError("attribute points must be integers")
        return self

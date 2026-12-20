"""Release-scoped inputs for new dataset adapters. Never resolve across live repositories."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from .p0 import StrictModel

Key = Annotated[str, Field(pattern=r"^\S(?:.*\S)?$")]
Digest = Annotated[str, Field(pattern="^[0-9a-f]{64}$")]


class Release(StrictModel):
    game: Literal["eldenring"]
    dataset: str = Field(pattern="^[a-z][a-z0-9-]{0,47}$")
    release: Key


class ReleaseSpec(StrictModel):
    identity: Release
    baseline: Release | None = None
    scope: Literal["snapshot", "overlay", "excerpt"]
    languages: tuple[Key, ...] = Field(min_length=1)
    label_en: Key

    @model_validator(mode="after")
    def check_baseline(self) -> ReleaseSpec:
        if self.scope == "overlay" and not self.baseline:
            raise ValueError("overlay requires an exact baseline")
        if self.baseline and (self.baseline.dataset != "eldenring" or self.identity.dataset == "eldenring"):
            raise ValueError("only a mod can reference the base game")
        return self


class Publication(ReleaseSpec):
    rag_sha256: Digest
    detail_sha256: Digest


class Evidence(StrictModel):
    owner: Release
    source: Key
    revision: Key
    locator: Key
    license: Key
    uses: tuple[Literal["local", "display", "redistribute"], ...]
    reviewed: bool

    def require(self, owner: Release, use: str = "local") -> None:
        if self.owner != owner or not self.reviewed or use not in self.uses:
            raise ValueError("foreign, unreviewed or unlicensed evidence")


class Icon(StrictModel):
    asset: Key
    kind: Literal["original", "thumbnail", "detail"]
    sha256: Digest
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    alpha: bool
    evidence: Evidence

    def bind(self, owner: Release, entities: set[str], links: set[str]) -> None:
        self.evidence.require(owner, "display")
        if not links or not links <= entities:
            raise ValueError("missing icon target")


class Address(StrictModel):
    owner: Release
    entity: Key


class Mapping(StrictModel):
    target: Address
    original: Address | None = None
    status: Literal["matched", "new", "unknown", "removed"]
    proof: Evidence | None = None

    def validate_for(self, publication: ReleaseSpec) -> None:
        if self.target.owner != publication.identity:
            raise ValueError("foreign target")
        if self.status != "unknown":
            if not self.proof:
                raise ValueError("explicit decision requires evidence")
            self.proof.require(publication.identity)
        if self.status in ("matched", "removed"):
            if not self.original or self.original.owner != publication.baseline:
                raise ValueError("wrong baseline")
        elif self.original:
            raise ValueError("unconfirmed identity link")


class Slot(StrictModel):
    field: Key
    form: Key
    affinity: Key
    level: int = Field(ge=0)
    context: Literal["shared", "pve", "pvp"]
    unit: Key
    route: Key | None = None


class Fact(StrictModel):
    address: Address
    slot: Slot
    state: Literal["known", "unknown", "uncollected", "na", "absent"]
    value: float | str | bool | None = None
    evidence: Evidence

    @model_validator(mode="after")
    def check_value(self) -> Fact:
        if (self.value is not None) != (self.state == "known"):
            raise ValueError("only known facts have values")
        self.evidence.require(self.address.owner)
        return self


class Inherit(StrictModel):
    slot: Slot
    proof: Evidence


def effective(publication: ReleaseSpec, mapping: Mapping, local: list[Fact],
              base: list[Fact], rules: list[Inherit]) -> dict[Slot, Fact]:
    """Return source facts for one target. Preserve both owners in the audit trail."""
    mapping.validate_for(publication)
    if mapping.status == "removed" and (local or rules):
        raise ValueError("removed entity cannot supply facts")
    result = {}
    for fact in local:
        if fact.address != mapping.target or fact.slot in result:
            raise ValueError("foreign or duplicate local field")
        result[fact.slot] = fact
    if rules and (publication.scope != "overlay" or mapping.status != "matched"):
        raise ValueError("inheritance requires a confirmed overlay mapping")
    for rule in rules:
        rule.proof.require(publication.identity)
        matches = [f for f in base if f.address == mapping.original and f.slot == rule.slot]
        if rule.slot in result or len(matches) != 1:
            raise ValueError("conflicting or missing inheritance source")
        result[rule.slot] = matches[0]
    return result

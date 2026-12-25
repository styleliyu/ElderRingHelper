"""Validate the reviewed Reforged transfer format, without reading game archives."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import json
import math
from pathlib import Path
from typing import Annotated, Literal, TypeVar

from pydantic import Field, ValidationError, model_validator

from elden_rag.domain.dataset import Digest, Evidence, Key, Publication, Release, ReleaseSpec, Slot
from elden_rag.domain.p0 import EntityType, StrictModel


DATASET_ID = "reforged"
SourceKey = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$")]
EntityId = Annotated[str, Field(pattern=r"^er:[a-z_]+:[a-zA-Z0-9._:-]{1,128}$")]
Language = Literal["zh-CN", "en"]
Use = Literal["local", "display", "redistribute"]
Category = Literal["coverage", "metadata", "text", "translation", "parameter", "mapping", "route", "icon"]
_PLACEHOLDERS = {"unknown", "pending", "none", "n/a", "todo", "未知", "待定", "未核验"}


class Source(StrictModel):
    owner: Release
    category: Category
    revision: Key
    sha256: Digest
    license: Key
    grant: Key
    reviewed: bool
    uses: tuple[Use, ...]
    captured_at: date

    @model_validator(mode="after")
    def require_review(self) -> Source:
        if (not self.reviewed or "local" not in self.uses or len(set(self.uses)) != len(self.uses)
                or any(v.casefold() in _PLACEHOLDERS for v in (self.license, self.grant, self.revision))):
            raise ValueError("source requires a verified revision and permission")
        return self


class Manifest(StrictModel):
    format: Literal["reforged-transfer-v1"]
    purpose: Literal["evaluation", "release"]
    baseline: Publication
    release: ReleaseSpec
    coverage: SourceKey
    sources: dict[SourceKey, Source]
    records_sha256: Digest

    def proof(self, key: str, owner: Release, locator: str, *categories: Category,
              display: bool = False) -> Evidence:
        source = self.sources.get(key)
        if source is None or source.owner != owner or source.category not in categories:
            raise ValueError("foreign or incompatible source")
        proof = Evidence(owner=owner, source=f"{key}@{source.sha256}", revision=source.revision,
                         license=f"{source.license}#{source.grant}", locator=locator,
                         uses=source.uses, reviewed=source.reviewed)
        proof.require(owner, "display" if display else "local")
        return proof

    def bind(self, base: Publication) -> None:
        if (self.baseline != base or base.identity.dataset != "eldenring"
                or self.release.identity.dataset != DATASET_ID or self.release.baseline != base.identity):
            raise ValueError("transfer requires exact base and target releases")
        languages = self.release.languages
        if len(set(languages)) != len(languages) or set(languages) - {"en", "zh-CN"}:
            raise ValueError("unsupported or repeated release language")
        if any(s.owner not in (base.identity, self.release.identity) for s in self.sources.values()):
            raise ValueError("unbound source owner")
        self.proof(self.coverage, self.release.identity, self.release.scope, "coverage")


class Label(StrictModel):
    text: Key
    source: SourceKey


class Decision(StrictModel):
    status: Literal["matched", "removed", "new", "unknown"] = "unknown"
    original: EntityId | None = None
    source: SourceKey | None = None


class FieldRef(StrictModel):
    slot: Slot
    source: SourceKey


class Attribute(FieldRef):
    state: Literal["known", "unknown", "uncollected", "na", "absent"]
    value: float | str | bool | None = None

    @model_validator(mode="after")
    def check_numeric_value(self) -> Attribute:
        if isinstance(self.value, float) and not math.isfinite(self.value):
            raise ValueError("nonfinite value")
        if self.slot.field in ("weight", "fp_cost", "stamina_cost") and self.state == "known":
            if type(self.value) is not float or self.value < 0:
                raise ValueError("invalid equipment cost")
        return self


class Condition(StrictModel):
    entity: EntityId | None = None
    quantity: int | None = Field(default=None, ge=0)
    currency: Key | None = None
    summary_zh: Key | None = None

    @model_validator(mode="after")
    def require_subject(self) -> Condition:
        if not (self.entity or self.currency or self.summary_zh):
            raise ValueError("missing condition")
        return self


class Route(StrictModel):
    id: Key
    method: Literal["pickup", "chest", "merchant", "enemy_drop", "boss_reward", "remembrance_exchange",
                    "quest_reward", "crafting", "starting_equipment", "unknown"]
    source: SourceKey
    provider: EntityId | None = None
    region: Key | None = None
    location: Key | None = None
    earliest: Key | None = None
    repeatable: bool | None = None
    requirements: tuple[Condition, ...] = ()
    prerequisites: tuple[Condition, ...] = ()


class Record(StrictModel):
    side: Literal["base", "target"]
    entity_id: EntityId
    kind: EntityType
    subtype: Key
    game_id: Key
    form: Key
    dlc: bool | None
    source: SourceKey
    names: dict[Language, Label] = Field(min_length=1)
    aliases: tuple[Label, ...] = ()
    description: Label | None = None
    decision: Decision = Decision()
    facts: tuple[Attribute, ...] = ()
    inherit: tuple[FieldRef, ...] = ()
    routes: tuple[Route, ...] = ()

    @model_validator(mode="after")
    def check_fields(self) -> Record:
        if self.side == "base" and (self.inherit or self.decision != Decision() or self.routes):
            raise ValueError("baseline slice only accepts direct facts")
        if self.decision.status == "removed" and (self.routes or self.facts or self.inherit):
            raise ValueError("removed targets cannot supply data")
        slots = [ref.slot for ref in (*self.facts, *self.inherit)]
        if len(set(slots)) != len(slots):
            raise ValueError("conflicting field or inheritance")
        return self


@dataclass(frozen=True, slots=True)
class Transfer:
    manifest: Manifest
    rows: tuple[Record, ...]
    digest: str


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON key")
    return fields


T = TypeVar("T", bound=StrictModel)


def _parse(raw: bytes, model: type[T], location: str) -> T:
    try:
        json.loads(raw, object_pairs_hook=_unique)
        return model.model_validate_json(raw, strict=True)
    except ValidationError as exc:
        problems = ", ".join(f"{'.'.join(map(str, item['loc']))} ({item['type']})"
                             for item in exc.errors(include_input=False, include_context=False)[:10])
        raise ValueError(f"{location}: {problems}") from None
    except (UnicodeError, json.JSONDecodeError):
        raise ValueError(f"{location}: invalid JSON") from None


def load_transfer(folder: Path, *, base: Publication) -> Transfer:
    raw = (folder / "manifest.json").read_bytes()
    manifest = _parse(raw, Manifest, "manifest")
    manifest.bind(base)
    contents = (folder / "records.jsonl").read_bytes()
    if sha256(contents).hexdigest() != manifest.records_sha256:
        raise ValueError("transfer records digest mismatch")
    rows = []
    seen = set()
    for line, data in enumerate(contents.splitlines(), 1):
        row = _parse(data, Record, f"records:{line}")
        key = row.side, row.entity_id
        if key in seen:
            raise ValueError(f"records:{line}: duplicate entity")
        seen.add(key)
        publication = base if row.side == "base" else manifest.release
        if set(row.names) - set(publication.languages):
            raise ValueError(f"records:{line}: undeclared language")
        rows.append(row)
    if not any(r.side == "target" and r.decision.status != "removed" for r in rows):
        raise ValueError("empty target release")
    return Transfer(manifest=manifest, rows=tuple(rows), digest=sha256(raw).hexdigest())

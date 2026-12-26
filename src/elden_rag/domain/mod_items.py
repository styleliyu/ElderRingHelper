"""Bilingual, sourced display data. A wiki value is not a game parameter."""
from __future__ import annotations

from typing import Annotated, Literal
from unicodedata import normalize
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator

from .dataset import Digest
from .guide import public_guide_url
from .p0 import StrictModel


_Text = Annotated[str, Field(min_length=1, max_length=1500, pattern=r"^[^\s\x00-\x1f\x7f](?:[^\x00-\x1f\x7f]*[^\s\x00-\x1f\x7f])?$")]
_Label = Annotated[_Text, Field(max_length=64)]
_Value = Annotated[_Text, Field(max_length=800)]
AcquisitionType = Literal[
    "pickup", "map_lot", "chest", "merchant", "enemy_drop", "boss_reward",
    "remembrance_exchange", "dragon_communion_exchange", "ash_duplication",
    "quest_reward", "crafting", "starting_equipment",
]
_VIDEO_HOSTS = ("youtube.com", "youtu.be", "ytimg.com", "bilibili.com", "hdslb.com", "vimeo.com", "vimeocdn.com")


def _source_url(value: str) -> str:
    if not public_guide_url(value):
        raise ValueError("expected a public source URL")
    return value


class ModItemSource(StrictModel):
    url: str
    revision: Annotated[_Text, Field(max_length=200)]
    locator: Annotated[_Text, Field(max_length=512)]

    _check_url = field_validator("url")(_source_url)


class ModItemFact(StrictModel):
    label_zh: _Label
    label_en: _Label
    value_zh: _Value
    value_en: _Value


class ModAcquisition(StrictModel):
    method: AcquisitionType
    evidence_zh: _Text
    evidence_en: _Text


class ModRoute(StrictModel):
    region: _Label
    method: AcquisitionType


class OutfitMember(StrictModel):
    entity_id: Annotated[str, Field(pattern=r"^er:armor:[a-z0-9]+(?:-[a-z0-9]+)*$")]
    slot: Literal["chest", "arms", "legs"]
    name_zh: _Text
    name_en: _Text
    unit_runes: int = Field(strict=True, ge=1, le=999_999_999)


class GuideOutfit(StrictModel):
    members: tuple[OutfitMember, OutfitMember, OutfitMember]
    starting_class_zh: _Label | None = None
    starting_class_en: _Label | None = None

    @model_validator(mode="after")
    def check_outfit(self) -> GuideOutfit:
        if tuple(part.slot for part in self.members) != ("chest", "arms", "legs"):
            raise ValueError("expected one chest, arm and leg piece in slot order")
        if len({part.entity_id for part in self.members}) != len(self.members):
            raise ValueError("an outfit cannot reuse a piece")
        if (self.starting_class_zh is None) != (self.starting_class_en is None):
            raise ValueError("expected both names of the starting class")
        return self


class SmithingTier(StrictModel):
    track: Literal["regular", "somber"]
    entity_id: Annotated[str, Field(pattern=r"^er:material:[a-z0-9-]+$")]
    first_level: int = Field(strict=True, ge=1, le=100)
    last_level: int = Field(strict=True, ge=1, le=100)
    per_level: int = Field(strict=True, ge=1, le=100)
    unit_runes: int = Field(strict=True, ge=1, le=100_000_000)
    requires_elden_beast: bool = Field(strict=True)


class GuideSmithing(StrictModel):
    revision: Annotated[_Text, Field(max_length=200)]
    source_url: str
    guide_id: Annotated[str, Field(pattern=r"^er:mechanic:[a-z0-9-]+$")]
    tiers: tuple[SmithingTier, ...] = Field(min_length=1, max_length=100)

    _check_url = field_validator("source_url")(_source_url)

    @model_validator(mode="after")
    def check_levels(self) -> GuideSmithing:
        next_level = {"regular": 1, "somber": 1}
        if len({row.entity_id for row in self.tiers}) != len(self.tiers):
            raise ValueError("repeated smithing material")
        for row in self.tiers:
            if row.first_level != next_level[row.track] or row.last_level < row.first_level:
                raise ValueError("missing or overlapping reinforcement levels")
            next_level[row.track] = row.last_level + 1
        return self


class ModReplacement(StrictModel):
    """Explicit equipment replacement in a particular Mod release."""

    dataset: str
    entity_id: str
    name: _Text
    name_en: _Text
    direction: Literal["replaces", "replaced_by"]
    version: str


class _ItemText(StrictModel):
    summary_zh: _Text
    summary_en: _Text
    facts: tuple[ModItemFact, ...] = Field(max_length=48)


class ModItemPreview(_ItemText):
    matched_fact: ModItemFact | None = Field(default=None, exclude_if=lambda value: value is None)
    source_version: ModItemFact | None = Field(default=None, exclude_if=lambda value: value is None)


def _query_key(text: str) -> str:
    return " ".join(normalize("NFKC", text).casefold().replace("’", "'").split())


def _matching_fact(facts: tuple[ModItemFact, ...], query: str) -> ModItemFact | None:
    """Prefer an exact value, e.g. a replaced weapon, over a mention in longer notes."""
    needle = _query_key(query)
    if not needle or not any(char.isalpha() for char in needle):
        return None
    best = None
    length = 801
    for fact in facts:
        for value in (fact.value_zh, fact.value_en):
            key = _query_key(value)
            if needle == key:
                return fact
            if len(needle) > 1 and needle in key and len(key) < length:
                best, length = fact, len(key)
    return best


class ModItem(_ItemText):
    sources: tuple[ModItemSource, ...] = Field(min_length=1, max_length=64)
    image_url: str | None = None
    acquisition_types: tuple[AcquisitionType, ...] = ()
    acquisition_evidence: tuple[ModAcquisition, ...] = Field(default=(), max_length=12)

    @model_validator(mode="after")
    def paired_acquisitions(self) -> ModItem:
        if not self.acquisition_evidence:
            return self
        if tuple(route.method for route in self.acquisition_evidence) != self.acquisition_types:
            raise ValueError("acquisition evidence must describe exactly the reviewed methods")
        pairs = [(self.summary_zh, self.summary_en), *((fact.value_zh, fact.value_en) for fact in self.facts)]
        for route in self.acquisition_evidence:
            if not any(route.evidence_zh in zh and route.evidence_en in en for zh, en in pairs):
                raise ValueError("acquisition evidence is not paired on this item")
        return self

    @field_validator("acquisition_types", "sources")
    @classmethod
    def distinct_values(cls, values: tuple) -> tuple:
        if len(values) != len(set(values)):
            raise ValueError("duplicate item metadata")
        return values

    @field_validator("image_url")
    @classmethod
    def public_image_source(cls, value: str | None) -> str | None:
        if value is None:
            return None
        host = urlsplit(_source_url(value)).hostname
        if host and any(host == site or host.endswith("." + site) for site in _VIDEO_HOSTS):
            raise ValueError("video links are evidence only, not item icons")
        return value

    def preview(
        self, query: str = "", *, source_version: ModItemFact | None = None, reviewed: ModItemFact | None = None,
    ) -> ModItemPreview:
        matched = reviewed if reviewed is not None and reviewed in self.facts else None
        if not matched and query:
            matched = _matching_fact(self.facts, query)
        facts = self.facts[:3] if matched is None else tuple(f for f in self.facts if f != matched)[:2]
        return ModItemPreview(summary_zh=self.summary_zh, summary_en=self.summary_en,
                              facts=facts, matched_fact=matched, source_version=source_version)


class ModItemManifest(StrictModel):
    format: Literal["mod-items-v1"]
    dataset: _Label
    edition: Annotated[_Text, Field(max_length=200)]
    rag_build_id: _Label
    detail_build_id: _Label
    images_sha256: Digest | None
    items: dict[str, ModItem] = Field(min_length=1)

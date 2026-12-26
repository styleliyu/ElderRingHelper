"""Read an independently written, reviewed reference collection without inferring game data."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, model_validator

from elden_rag.domain.dataset import Digest, Release, ReleaseSpec
from elden_rag.domain.guide import (
    GUIDE_LINK_TEXT_LIMIT, GuideIngredient, GuideLinkKind, guide_id, guide_link_evidence,
    guide_link_types, guide_recipe, public_guide_host, public_guide_url,
)
from elden_rag.domain.p0 import EntityType, StrictModel
from elden_rag.ingest.review_input import parse_review, placeholder


Text = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[^\x00-\x1f\x7f]+$")]
GUIDE_BODY_LIMIT = 4096
Summary = Annotated[str, Field(min_length=1, max_length=GUIDE_BODY_LIMIT, pattern=r"^[^\x00-\x1f\x7f]+$")]
LinkText = Annotated[str, Field(min_length=1, max_length=GUIDE_LINK_TEXT_LIMIT, pattern=r"^[^\x00-\x1f\x7f]+$")]
Slug = Annotated[str, Field(max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]


def _require_text(*fields: str) -> None:
    if any(s.strip() != s or placeholder(s) for s in fields):
        raise ValueError("missing or unreviewed text")


def normalized(value: str) -> str:
    return " ".join(value.split()).casefold()


class GuideManifest(StrictModel):
    format: Literal["mod-guide-v1"]
    purpose: Literal["evaluation", "release"]
    dataset: Text
    edition: Text
    captured_at: date
    label: Text
    label_en: Text
    source_hosts: tuple[Text, ...] = Field(min_length=1)
    license: Text
    uses: tuple[Literal["local", "display"], ...]
    reviewed: bool
    entries_sha256: Digest
    links_sha256: Digest | None = None

    @model_validator(mode="after")
    def check_review(self) -> GuideManifest:
        guide_id(self.dataset)
        _require_text(self.edition, self.label, self.label_en, self.license)
        if not self.reviewed or set(self.uses) != {"local", "display"} or len(self.uses) != 2:
            raise ValueError("guide requires local and display review")
        if any(not public_guide_host(host) for host in self.source_hosts):
            raise ValueError("expected explicit public source hostnames")
        return self

    @property
    def release(self) -> ReleaseSpec:
        return ReleaseSpec(identity=Release(game="eldenring", dataset=self.dataset, release=self.edition),
                           scope="excerpt", languages=("zh-CN", "en"), label_en=self.label_en)


class GuideSource(StrictModel):
    url: str = Field(min_length=1, max_length=1024)
    locator: str = Field(min_length=1, max_length=512, pattern=r"^[^\x00-\x1f\x7f]+$")
    revision: Text

    @model_validator(mode="after")
    def check_source(self) -> GuideSource:
        _require_text(self.locator, self.revision)
        if not public_guide_url(self.url):
            raise ValueError("unsupported public source link")
        return self


class GuideEntry(StrictModel):
    slug: Slug
    kind: EntityType
    zh: Text
    en: Text
    aliases: tuple[Text, ...] = Field(max_length=64)
    summary_zh: Summary
    summary_en: Summary
    sources: tuple[GuideSource, ...] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def check_content(self) -> GuideEntry:
        _require_text(self.zh, self.en, self.summary_zh, self.summary_en, *self.aliases)
        if len(set(self.sources)) != len(self.sources):
            raise ValueError("duplicate guide source")
        names = {normalized(self.zh), normalized(self.en)}
        if len(names.union(map(normalized, self.aliases))) != len(names) + len(self.aliases):
            raise ValueError("duplicate alias or name")
        return self


class GuideLink(StrictModel):
    from_slug: Slug
    to_slug: Slug
    kind: GuideLinkKind
    reviewed: bool = Field(strict=True)
    evidence_slug: Slug
    evidence_zh: LinkText
    evidence_en: LinkText
    qualifier_zh: LinkText | None = None
    qualifier_en: LinkText | None = None

    @model_validator(mode="after")
    def check_link(self) -> GuideLink:
        if not self.reviewed or self.from_slug == self.to_slug:
            raise ValueError("expected a reviewed directed link between different entries")
        if self.evidence_slug not in (self.from_slug, self.to_slug):
            raise ValueError("link evidence must belong to an endpoint")
        if self.kind == "crafting_ingredient" and self.evidence_slug != self.from_slug:
            raise ValueError("a crafting formula must be quoted from its product")
        _require_text(self.evidence_zh, self.evidence_en)
        if (self.qualifier_zh is None) != (self.qualifier_en is None):
            raise ValueError("qualifications must be bilingual")
        if self.qualifier_zh is not None and self.qualifier_en is not None:
            _require_text(self.qualifier_zh, self.qualifier_en)
        return self

    def check_entries(self, entries: dict[str, GuideEntry], line: int) -> None:
        if self.from_slug not in entries or self.to_slug not in entries:
            raise ValueError(f"links:{line}: unknown guide endpoint")
        if not guide_link_types(self.kind, entries[self.from_slug].kind, entries[self.to_slug].kind):
            raise ValueError(f"links:{line}: invalid endpoint type")
        witness = entries[self.evidence_slug]
        if not guide_link_evidence(self.evidence_zh, self.evidence_en, witness.summary_zh, witness.summary_en,
                                   recipe=self.kind == "crafting_ingredient"):
            raise ValueError(f"links:{line}: evidence must quote the same entry in both languages")


@dataclass(frozen=True)
class Guide:
    manifest: GuideManifest
    rows: tuple[GuideEntry, ...]
    digest: str
    links: tuple[GuideLink, ...] = ()

    def __post_init__(self) -> None:
        if bool(self.links) != bool(self.manifest.links_sha256):
            raise ValueError("guide links require a corresponding reviewed digest")
        entries = {row.slug: row for row in self.rows}
        recipes: dict[str, list[GuideIngredient]] = defaultdict(list)
        for line, link in enumerate(self.links, 1):
            link.check_entries(entries, line)
            if link.kind == "crafting_ingredient":
                target = entries[link.to_slug]
                recipes[link.from_slug].append(GuideIngredient(
                    target.slug, target.zh, target.en, link.evidence_zh, link.evidence_en,
                    link.qualifier_zh, link.qualifier_en,
                ))
        for slug, ingredients in recipes.items():
            guide_recipe(entries[slug].zh, entries[slug].en, ingredients)

    @property
    def link_summary(self) -> dict:
        if not self.links:
            return {}
        return dict(links=len(self.links), links_sha256=self.manifest.links_sha256,
                    link_kinds=dict(Counter(link.kind for link in self.links)))


def _read_file(folder: Path, filename: str) -> bytes:
    path = folder / filename
    if path.is_symlink() or path.resolve().parent != folder.resolve():
        raise ValueError("guide content must be within its review folder")
    return path.read_bytes()


def _load_links(folder: Path, digest: str | None) -> tuple[GuideLink, ...]:
    path = folder / "links.jsonl"
    if digest is None:
        if path.exists() or path.is_symlink():
            raise ValueError("guide links file has no reviewed digest")
        return ()
    if not path.is_file():
        raise ValueError("missing guide links file")
    contents = _read_file(folder, "links.jsonl")
    if sha256(contents).hexdigest() != digest:
        raise ValueError("guide links digest mismatch")
    links: dict[tuple[str, str, str], GuideLink] = {}
    for line, raw in enumerate(contents.splitlines(), 1):
        link = parse_review(raw, GuideLink, f"links:{line}")
        key = (link.from_slug, link.to_slug, link.kind)
        if key in links:
            raise ValueError(f"links:{line}: duplicate guide link")
        links[key] = link
    if not links:
        raise ValueError("empty guide links file")
    return tuple(links.values())


def load_guide(folder: Path) -> Guide:
    raw = _read_file(folder, "manifest.json")
    manifest = parse_review(raw, GuideManifest, "manifest")
    contents = _read_file(folder, "entries.jsonl")
    if sha256(contents).hexdigest() != manifest.entries_sha256:
        raise ValueError("guide records digest mismatch")
    rows: list[GuideEntry] = []
    seen: set[str] = set()
    for line, data in enumerate(contents.splitlines(), 1):
        entry = parse_review(data, GuideEntry, f"entries:{line}")
        if entry.slug in seen:
            raise ValueError(f"entries:{line}: duplicate slug")
        if any(urlsplit(s.url).hostname not in manifest.source_hosts for s in entry.sources):
            raise ValueError(f"entries:{line}: unreviewed source host")
        seen.add(entry.slug)
        rows.append(entry)
    if not rows:
        raise ValueError("guide has no entries")
    return Guide(manifest=manifest, rows=tuple(rows), digest=sha256(raw).hexdigest(),
                 links=_load_links(folder, manifest.links_sha256))

"""Read an independently written, reviewed reference collection without inferring game data."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, model_validator

from elden_rag.domain.dataset import Digest, Release, ReleaseSpec
from elden_rag.domain.guide import guide_id, public_guide_host, public_guide_url
from elden_rag.domain.p0 import EntityType, StrictModel
from elden_rag.ingest.review_input import parse_review, placeholder


Text = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[^\x00-\x1f\x7f]+$")]
Summary = Annotated[str, Field(min_length=1, max_length=1500, pattern=r"^[^\x00-\x1f\x7f]+$")]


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
    slug: str = Field(max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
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


@dataclass(frozen=True)
class Guide:
    manifest: GuideManifest
    rows: tuple[GuideEntry, ...]
    digest: str


def _read_file(folder: Path, filename: str) -> bytes:
    path = folder / filename
    if path.is_symlink() or path.resolve().parent != folder.resolve():
        raise ValueError("guide content must be within its review folder")
    return path.read_bytes()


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
    return Guide(manifest=manifest, rows=tuple(rows), digest=sha256(raw).hexdigest())

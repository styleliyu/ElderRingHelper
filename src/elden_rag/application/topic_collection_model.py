"""Editorial reading order. Entry names and artwork always come from the active edition."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Chapter:
    label: str
    label_en: str
    blurb: str
    blurb_en: str
    entries: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Collection:
    slug: str
    title: str
    title_en: str
    lead: str
    lead_en: str
    chapters: tuple[Chapter, ...]
    target: int = 0

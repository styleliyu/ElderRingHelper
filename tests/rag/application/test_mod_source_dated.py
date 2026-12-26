"""A dated author reply identifies its evidence, not the active release."""
from __future__ import annotations

import pytest

from elden_rag.application.mod_source_version import mod_source_version
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


pytestmark = pytest.mark.synthetic_contract
_NEXUS = "https://www.nexusmods.com/eldenring/mods/"
_POSTS = _NEXUS + "2747?tab=posts"
_NIGHT = _NEXUS + "11844"
_DATE = "2026-12-20"


def _reply(stamp: str = "20 Dec 2026", time: str = "12:47AM", topic: str = "Exit") -> ModItemSource:
    return ModItemSource(
        url=_POSTS,
        revision=f"BelgerMod · {stamp} · no patch number in reply",
        locator=f"Posts / BelgerMod / {stamp} {time} / Keep / {topic}",
    )


def _card(*sources: ModItemSource, day: str = _DATE, english: str | None = None) -> ModItem:
    return ModItem(
        summary_zh="先确认出口位置。", summary_en="Check the exit first.", sources=sources,
        facts=(ModItemFact(
            label_zh="版本", label_en="Version", value_zh=f"{day} 作者回复 · 未标版号",
            value_en=english or f"Author reply {day} · patch unspecified",
        ),),
    )


def test_two_author_replies_on_same_day_preserve_original_date_and_content() -> None:
    item = _card(_reply(), _reply(time="2:54PM", topic="Route"))
    original = item.model_dump()
    note = mod_source_version("erte-guide", item)
    assert note is not None
    assert note.value_zh == "2026-12-20 作者回复 · 未标版号"
    assert note.value_en == "Author reply 2026-12-20 · no patch stated"
    assert len(note.value_zh) <= 22 and len(note.value_en) <= 42
    assert "36.4" not in note.model_dump_json()
    assert item.preview(source_version=note).source_version == note
    assert item.model_dump() == original
    assert mod_source_version("age-of-night-guide", item) is None


def test_distinct_locators_at_the_same_minute_are_allowed() -> None:
    card = _card(_reply(topic="Chamber"), _reply(topic="Courtyard"))
    assert mod_source_version("erte-guide", card) is not None


@pytest.mark.parametrize("update", [
    {"url": _NEXUS + "11844?tab=posts"},
    {"url": _NEXUS + "2747?tab=description"},
    {"url": _POSTS + "&page=2"},
    {"url": "https://example.org/eldenring/mods/2747?tab=posts"},
    {"revision": "Someone · 20 Dec 2026 · no patch number in reply"},
    {"revision": "BelgerMod · 19 Dec 2026 · no patch number in reply"},
    {"revision": "BelgerMod · 20 Dec 2026 · patch 36.4"},
    {"locator": "Posts / Someone / 20 Dec 2026 1:00PM / Exit"},
    {"locator": "Posts / BelgerMod / 19 Dec 2026 2:54PM / Exit"},
    {"locator": "Posts / BelgerMod / 20 Dec 2026 / Exit"},
    {"locator": "Posts / BelgerMod / 20 Dec 2026 0:12AM / Exit"},
    {"locator": "Posts / BelgerMod / 20 Dec 2026 12:60PM / Exit"},
    {"locator": "Posts / BelgerMod / 20 Dec 2026 13:03PM / Exit"},
    {"locator": "Posts / BelgerMod / 20 Dec 2026 2:54PM / Patch 36.4"},
    {"locator": "Posts / BelgerMod / 20 Dec 2026 2:54PM / Upcoming update"},
])
def test_every_author_citation_must_match_even_if_revisions_are_identical(update: dict[str, str]) -> None:
    second = _reply(topic="Second").model_copy(update=update)
    assert mod_source_version("erte-guide", _card(_reply(), second)) is None


@pytest.mark.parametrize("item", [
    _card(_reply(), _reply("21 Dec 2026")),
    _card(_reply(), ModItemSource(url=_NEXUS + "2747?tab=description", locator="Main features",
                                  revision="BelgerMod · project overview indexed 2026-12-26 · feature version unspecified")),
    _card(_reply(), english="Author reply 2026-12-21 · patch unspecified"),
    _card(_reply(), english="Author reply 2026-12-20 · patch 36.4"),
    _card(_reply("29 Feb 2026"), day="2026-02-29"),
    _card(_reply()).model_copy(update={"summary_zh": "预计后续版本调整。"}),
    _card(_reply()).model_copy(update={"summary_en": "The next patch may change this."}),
    _card(_reply()).model_copy(update={"summary_zh": "36.4 实装。"}),
])
def test_mixed_dates_versions_and_inferences_have_no_dated_badge(item: ModItem) -> None:
    assert mod_source_version("erte-guide", item) is None


def test_patch_assignment_in_another_fact_prevents_dated_badge() -> None:
    item = _card(_reply())
    fact = ModItemFact(label_zh="效果", label_en="Effect", value_zh="36.4 后可用。", value_en="Available from 36.4.")
    item = item.model_copy(update={"facts": (*item.facts, fact)})
    assert mod_source_version("erte-guide", item) is None


def _night(versions: tuple[str, ...] = ("1.0.4.5", "1.1.0", "1.2.0", "1.3.2")) -> ModItem:
    raw = " / ".join(versions)
    return ModItem(
        summary_zh="收集卷轴。", summary_en="Collect the scrolls.",
        facts=(ModItemFact(label_zh="资料版本", label_en="Source version",
                           value_zh=f"黑夜时代 {raw}", value_en=f"The Age of Night {raw}"),),
        sources=tuple(ModItemSource(
            url=_NIGHT + "?tab=logs", revision=f"The Age of Night · {v} · 2026-12-26",
            locator=f"lhydrosa · {v} · Scroll collection",
        ) for v in versions),
    )


@pytest.mark.parametrize("versions", [
    ("1.0.4.5", "1.1.0", "1.2.0", "1.3.2"),
    ("1.3.0", "1.4.0", "1.4.2", "1.4.3", "1.5.0"),
])
def test_complete_night_evidence_counts_distinct_versions_without_inventing_a_range(versions: tuple[str, ...]) -> None:
    item = _night(versions)
    overview = item.sources[0].model_copy(update={"url": _NIGHT, "locator": "lhydrosa · Bosses · Example"})
    attachment = ModItemSource(url=_NIGHT + "?tab=files", locator="Attachment",
                               revision="The Age of Night · 1.5.0 · Same-release equipment parameters")
    item = item.model_copy(update={"sources": (*item.sources, overview, attachment)})
    note = mod_source_version("age-of-night-guide", item)
    assert note and note.value_zh == f"资料涵盖 {len(versions)} 个版本"
    assert note.value_en == f"{len(versions)} cited versions"
    assert item.facts[0].value_en == "The Age of Night " + " / ".join(versions)


@pytest.mark.parametrize("update", [
    {"url": _POSTS},
    {"locator": "Someone · 1.0.4.5 · Scrolls"},
    {"locator": "lhydrosa · Notes · Scrolls"},
    {"locator": "lhydrosa · 1.1.0 · Scrolls"},
    {"revision": "The Age of Night · 1.0.4.5 · 2026-12-25"},
])
def test_count_requires_each_original_locator_and_version(update: dict[str, str]) -> None:
    item = _night()
    sources = (item.sources[0].model_copy(update=update), *item.sources[1:])
    assert mod_source_version("age-of-night-guide", item.model_copy(update={"sources": sources})) is None


def test_count_rejects_invalid_calendar_date_and_unapproved_attachment() -> None:
    item = _night()
    sources = tuple(s.model_copy(update={"revision": s.revision.replace("2026-12-26", "2026-02-30")})
                    for s in item.sources)
    assert mod_source_version("age-of-night-guide", item.model_copy(update={"sources": sources})) is None
    fake = ModItemSource(url=_NEXUS + "2747?tab=files", locator="Attachment",
                         revision="The Age of Night · 1.5.0 · Same-release equipment parameters")
    assert mod_source_version("age-of-night-guide", item.model_copy(update={"sources": (*item.sources, fake)})) is None

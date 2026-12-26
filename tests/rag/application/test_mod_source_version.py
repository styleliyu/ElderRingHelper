"""Guide version notes are evidence labels, never inferred compatibility."""
from __future__ import annotations

import pytest

from elden_rag.application.mod_source_version import mod_source_version
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


pytestmark = pytest.mark.synthetic_contract
_GRACE = "Someone · Graceborne · 2026-12-26"
_PACK = "Clever’s Moveset Modpack 26.2 · 2026-08-29"
_TABLE = "社区 Wiki · 未标版次 · 公开索引 2026-12-26"


def test_source_note_preserves_exact_matches_and_the_original_item():
    name = _fact("风灯", "Wind Torch", ("掉落", "Drop"))
    item = _card(name, _fact("Alpha 0.2", "Alpha 0.2"))
    original = item.model_dump(mode="json")
    note = mod_source_version("graceborne-guide", item)
    assert note is not None
    preview = item.preview("wind torch", source_version=note)
    assert preview.matched_fact == name and preview.source_version == note
    assert item.model_dump(mode="json") == original
    assert "source_version" not in item.preview().model_dump(mode="json")


def _fact(zh: str, en: str, labels: tuple[str, str] = ("版本", "Version")) -> ModItemFact:
    return ModItemFact(label_zh=labels[0], label_en=labels[1], value_zh=zh, value_en=en)


def _card(*facts: ModItemFact, sources: tuple[str, ...] = (_GRACE,)) -> ModItem:
    return ModItem(
        summary_zh="测试用武器。", summary_en="A sample weapon.", facts=facts,
        sources=tuple(
            ModItemSource(url="https://example.org/guide", revision=rev, locator=f"section {n}")
            for n, rev in enumerate(sources)
        ),
    )


def _note(dataset: str, card: ModItem) -> tuple[str, str]:
    before = card.model_dump()
    note = mod_source_version(dataset, card)
    assert card.model_dump() == before
    assert note and (note.label_zh, note.label_en) == ("资料依据", "Source")
    assert len(note.value_zh) <= 22 and len(note.value_en) <= 42
    return note.value_zh, note.value_en


@pytest.mark.parametrize("version", ["Alpha 0.1", "Alpha 0.2", "Alpha 0.1 / 0.2", "Alpha 0.2 / 0.2.5 / 0.2.7"])
def test_alpha_versions_survive_even_after_the_preview_fact_limit(version):
    unrelated = _fact("32", "32", ("重量", "Weight"))
    card = _card(unrelated, unrelated, unrelated, _fact(version, version))
    assert all(f.label_en != "Version" for f in card.preview().facts)
    assert _note("graceborne-guide", card) == (version.replace(" / ", "/"),) * 2


@pytest.mark.parametrize("card", [
    _card(),
    _card(_fact("Alpha 0.1", "Alpha 0.2")),
    _card(_fact("Alpha 0.1", "Alpha 0.1"), _fact("Alpha 0.2", "Alpha 0.2")),
    _card(_fact("Alpha 0.2", "Alpha 0.2"), _fact("1", "1", ("来源", "Version"))),
    _card(_fact("Alpha 0.2", "Alpha 0.2", ("版本", "Table version"))),
    _card(_fact("Alpha 0.2 / 0.1", "Alpha 0.2 / 0.1")),
    _card(_fact("Alpha 0.2 / 0.2", "Alpha 0.2 / 0.2")),
    _card(_fact("Alpha 2026.12.26", "Alpha 2026.12.26")),
    _card(_fact("Alpha 0.2.3", "Alpha 0.2.3"), sources=(_GRACE, "Alpha Build 0.2.7.5 · 2026-12-09")),
])
def test_missing_conflicting_or_unsupported_alpha_metadata_is_silent(card):
    assert mod_source_version("graceborne-guide", card) is None


def test_erte_notes_keep_historical_transitions_and_qualification():
    history = "32.0 → 33.2 → 35.1"
    fact = _fact(history + " · 日志记录，后续未核", history + " · patch notes, later changes unverified")
    sources = tuple(f"ERTE {v} · BelgerMod" for v in history.split(" → "))
    zh, en = _note("erte-guide", _card(fact, sources=sources))
    assert zh == "日志 32.0→33.2→35.1，后续未核"
    assert en == "32.0→33.2→35.1 notes · later unverified"
    assert mod_source_version("erte-guide", _card(fact, sources=sources[:-1])) is None


def test_erte_log_mixed_with_an_unversioned_reply_is_not_a_single_release():
    fact = _fact("35.94 · 日志记录，后续未核", "35.94 · patch notes, later changes unverified")
    log = "ERTE 35.94 · BelgerMod"
    reply = "BelgerMod · 13 Dec 2026 · no patch number in reply"
    assert _note("erte-guide", _card(fact, sources=(log,)))[0] == "日志 35.94，后续未核"
    assert mod_source_version("erte-guide", _card(fact, sources=(log, reply))) is None
    author = _fact("2026-12-13 作者回复 · 未标版号", "Author reply 2026-12-13 · patch unspecified")
    assert mod_source_version("erte-guide", _card(author, sources=(reply,))) is None


def test_erte_unversioned_guide_has_no_read_date_in_the_note():
    fact = _fact("指南未标版号 · 现版待核", "Unversioned guide · current behavior unverified")
    card = _card(fact, sources=("Unversioned ERTE guide · public index read 2026-12-26",))
    assert _note("erte-guide", card) == ("指南未标版号 · 现版待核", "Unversioned guide · current patch unknown")


def test_night_source_versions_must_match_both_languages_and_the_patch_set():
    versions = "1.3.0 / 1.5.0"
    fact = _fact(f"黑夜时代 {versions} · 中文名暂译", f"The Age of Night {versions} · Unofficial Chinese name",
                 ("资料版本", "Source version"))
    revisions = tuple(f"The Age of Night · {v} · 2026-12-26" for v in versions.split(" / "))
    assert _note("age-of-night-guide", _card(fact, sources=revisions)) == (
        "黑夜时代 1.3.0/1.5.0", "The Age of Night 1.3.0/1.5.0",
    )
    assert mod_source_version("age-of-night-guide", _card(fact, sources=revisions[:1])) is None
    conflicting = fact.model_copy(update={"value_en": "The Age of Night 1.5.0"})
    assert mod_source_version("age-of-night-guide", _card(conflicting, sources=revisions)) is None


def test_long_patch_lists_are_omitted_whole_instead_of_dropping_old_releases():
    versions = "1.3.0 / 1.4.0 / 1.4.2 / 1.5.0"
    fact = _fact("黑夜时代 " + versions, "The Age of Night " + versions, ("资料版本", "Source version"))
    revisions = tuple(f"The Age of Night · {v} · 2026-12-26" for v in versions.split(" / "))
    assert mod_source_version("age-of-night-guide", _card(fact, sources=revisions)) is None


def test_clever_roster_keeps_the_standalone_release_verbatim():
    fact = _fact("整包 26.2 收录，动作参考作者独立版 v1.001",
                 "Pack 26.2 roster, moves from the author’s standalone v1.001", ("适用版本", "Version"))
    revisions = (_PACK, "Clever · standalone v1.001")
    assert _note("clever-guide", _card(fact, sources=revisions)) == (
        "整包 26.2 · 动作据单体 v1.001", "Pack 26.2 · moves from standalone v1.001",
    )
    for sources in (revisions[:1], revisions[1:], (*revisions, "Clever · standalone v1.01")):
        assert mod_source_version("clever-guide", _card(fact, sources=sources)) is None
    mismatch = fact.model_copy(update={"value_en": fact.value_en.replace("1.001", "1.01")})
    assert mod_source_version("clever-guide", _card(mismatch, sources=revisions)) is None
    pack_only = _fact("整包 26.2", "Pack 26.2", ("适用版本", "Version"))
    assert mod_source_version("clever-guide", _card(pack_only, sources=revisions)) is None


def test_undated_table_requires_bilingual_scope_and_no_other_patch_material():
    scope = _fact("此处为未编号资料表。", "From an undated table.", ("资料范围", "Scope"))
    assert _note("golden-age-guide", _card(scope, sources=(_TABLE,))) == (
        "社区资料未标版次", "Unversioned community reference",
    )
    assert mod_source_version("golden-age-guide", _card(sources=(_TABLE,))) is None
    log = "社区 Wiki · 编号日志 · 公开索引 2026-12-26"
    assert mod_source_version("golden-age-guide", _card(scope, sources=(_TABLE, log))) is None
    route = _fact("1.28 及以后改为跳跃试炼。", "From 1.28 on, clear the jumping trial.", ("获取", "Acquisition"))
    assert mod_source_version("golden-age-guide", _card(scope, route, sources=(_TABLE,))) is None


def test_other_datasets_do_not_promote_a_table_review_or_collection_version():
    table = _fact("质变表标注为 2.3.4.1。", "The affinity table is marked 2.3.4.1.", ("资料版本", "Table version"))
    same = _fact("鬼武者 10 · Wiki 资料", "Onimusha 10 · Wiki reference", ("适用版本", "Version"))
    assert mod_source_version("reforged-guide", _card(table)) is None
    assert mod_source_version("onimusha-guide", _card(same)) is None
    assert mod_source_version("unknown-guide", _card(_fact("Alpha 0.1", "Alpha 0.1"))) is None

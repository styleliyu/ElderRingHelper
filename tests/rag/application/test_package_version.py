"""Only explicit package text can supplement a bilingual source-version note."""
from __future__ import annotations

import pytest

from elden_rag.application.mod_source_version import mod_source_version
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


pytestmark = pytest.mark.synthetic_contract
_NIGHT = "age-of-night-guide"
_CLEVER = "clever-guide"
_NEXUS = "https://www.nexusmods.com/eldenring/mods/"
_NIGHT_PAGE = _NEXUS + "11844"
_NIGHT_FILES = _NIGHT_PAGE + "?tab=files"
_NIGHT_REV = "The Age of Night · 1.5.0 · 2026-12-26"
_NIGHT_PREFIX = "lhydrosa · 1.5.0 · engus · "
_CLEVER_FILES = _NEXUS + "1928?tab=files"
_CLEVER_REV = "Clever's Moveset Modpack 26.2 · 2026-08-29 · engus"


def _source(url: str, rev: str, loc: str) -> ModItemSource:
    return ModItemSource(url=url, revision=rev, locator=loc)


def _fact(cn: str, label: str, zh: str, en: str) -> ModItemFact:
    return ModItemFact(label_zh=cn, label_en=label, value_zh=zh, value_en=en)


def _card(*sources: ModItemSource, facts: tuple[ModItemFact, ...]) -> ModItem:
    return ModItem(summary_zh="晨光斩的说明。", summary_en="Dawn Cut.", facts=facts, sources=sources)


def _note(dataset: str, item: ModItem) -> tuple[str, str]:
    original = item.model_dump()
    note = mod_source_version(dataset, item)
    assert note and (note.label_zh, note.label_en) == ("资料依据", "Source")
    assert len(note.value_zh) <= 22 and len(note.value_en) <= 42
    assert item.model_dump() == original
    return note.value_zh, note.value_en


def _night(*sources: ModItemSource, versions: str = "1.5.0") -> ModItem:
    fact = _fact("资料版本", "Source version", f"黑夜时代 {versions} · 中文名暂译",
                 f"The Age of Night {versions} · Unofficial Chinese name")
    return _card(*sources, facts=(fact,))


def _logs(version: str) -> ModItemSource:
    return _source(_NIGHT_PAGE + "?tab=logs", f"The Age of Night · {version} · 2026-12-26",
                   f"lhydrosa · {version} · Example notes")


_GAME_TEXT = _source(_NIGHT_FILES, _NIGHT_REV, _NIGHT_PREFIX + "GoodsName.fmg #123, GoodsInfo.fmg #123")
_ICON = _source(_NIGHT_FILES, "The Age of Night · 1.5.0 · local item identity and icon only",
                "GoodsName.fmg #123 · icon only")
_PARAM = _source(_NIGHT_FILES, "The Age of Night · 1.5.0 · Same-release equipment parameters",
                 "EquipParamWeapon · row 123 · iconId 3 · WeaponName · engus · row 123")


@pytest.mark.parametrize("fields", [
    "GoodsName.fmg #123, GoodsInfo.fmg #123, GoodsCaption.fmg #123",
    "AccessoryName_dlc01.fmg #3, AccessoryInfo_dlc01.fmg #3",
    "ProtectorName.fmg #7, ProtectorCaption.fmg #7",
    "ArtsName.fmg #31, ArtsCaption.fmg #31, ArtsInfo.fmg #31",
    "WeaponName.fmg #5, WeaponCaption.fmg #5, GoodsName.fmg #123, GoodsInfo.fmg #123",
    "GoodsName.fmg #4, GoodsInfo.fmg #4, GoodsName.fmg #6, GoodsCaption.fmg #6",
])
def test_exclusive_night_package_note_survives_equipment_and_icon_sources(fields: str) -> None:
    evidence = _source(_NIGHT_FILES, _NIGHT_REV, _NIGHT_PREFIX + fields)
    expected = ("黑夜时代 1.5.0 · 包内英文", "The Age of Night 1.5.0 · English pack text")
    assert _note(_NIGHT, _night(evidence)) == expected
    assert _note(_NIGHT, _night(_ICON, evidence, _PARAM)) == expected
    assert mod_source_version(_NIGHT, _night(_ICON, _PARAM)) is None


def test_author_changelog_on_file_page_is_distinct_from_english_item_text() -> None:
    changes = _source(_NIGHT_FILES, _NIGHT_REV, "lhydrosa · 1.5.0 · CHANGELOG-1.5.0.txt · ENGLISH · New boss")
    assert _note(_NIGHT, _night(changes)) == ("黑夜时代 1.5.0", "The Age of Night 1.5.0")
    assert _note(_NIGHT, _night(changes, _GAME_TEXT)) == (
        "黑夜时代 1.5.0 · 资料与包内英文", "Night 1.5.0 · notes and English pack text",
    )


def test_earlier_night_patch_notes_and_release_text_keep_separate_scopes() -> None:
    pair = _night(_logs("1.3.0"), _GAME_TEXT, versions="1.3.0 / 1.5.0")
    assert _note(_NIGHT, pair) == ("旧版 1.3.0 · 1.5.0 包内英文", "1.3.0 notes · 1.5.0 pack text")
    item = _night(_logs("1.3.0"), _GAME_TEXT, _logs("1.4.0"), _PARAM, versions="1.3.0 / 1.4.0 / 1.5.0")
    assert _note(_NIGHT, item) == ("旧1.3.0/1.4.0·1.5.0包内英文", "1.3.0/1.4.0 notes · 1.5.0 pack text")
    more = _night(_logs("1.3.0"), _logs("1.3.2"), _logs("1.4.0"), _GAME_TEXT,
                  versions="1.3.0 / 1.3.2 / 1.4.0 / 1.5.0")
    assert _note(_NIGHT, more) == ("旧版资料 3 版·1.5.0包内英文", "3 older versions · 1.5.0 pack text")
    partial = more.sources[0].model_copy(update={"locator": "lhydrosa · Features · Topic"})
    broken = more.model_copy(update={"sources": (partial, *more.sources[1:])})
    assert mod_source_version(_NIGHT, broken) is None


@pytest.mark.parametrize("fields", [
    "GoodsName.fmg #123",
    "GoodsCaption.fmg #123",
    "GoodsName.fmg #123, GoodsInfo.fmg #124",
    "GoodsName_dlc01.fmg #123, GoodsInfo.fmg #123",
    "ArtsName.fmg #123, WeaponInfo.fmg #123",
    "GoodsName.fmg #123, GoodsInfo.fmg #123, GoodsInfo.fmg #123",
    "GoodsName.fmg #12, GoodsName.fmg #13, GoodsInfo.fmg #13",
    "GoodsName.fmg #12, GoodsCaption.fmg #12, GoodsName.fmg #12, GoodsInfo.fmg #12",
    "ArtsName.fmg #1, ArtsCaption.fmg #1, GoodsName.fmg #3, GoodsInfo.fmg #3",
    "GoodsName.fmg #0, GoodsInfo.fmg #0",
    "Name and caption",
])
def test_night_package_requires_a_matching_name_and_text_from_each_table(fields: str) -> None:
    evidence = _source(_NIGHT_FILES, _NIGHT_REV, _NIGHT_PREFIX + fields)
    assert mod_source_version(_NIGHT, _night(evidence)) is None


@pytest.mark.parametrize("changes", [
    {"url": _CLEVER_FILES},
    {"url": _NIGHT_PAGE + "?tab=posts"},
    {"revision": _NIGHT_REV.replace("12-26", "02-30")},
    {"revision": _NIGHT_REV.replace("1.5.0", "1.5.1")},
    {"locator": _GAME_TEXT.locator.replace("lhydrosa", "Commenter")},
    {"locator": _GAME_TEXT.locator.replace("1.5.0", "1.3.2")},
    {"locator": _GAME_TEXT.locator.replace("engus", "frafr")},
    {"locator": "lhydrosa · 1.5.0 · Unidentified file"},
])
def test_night_text_rejects_unverified_packages(changes: dict[str, str]) -> None:
    assert mod_source_version(_NIGHT, _night(_GAME_TEXT.model_copy(update=changes))) is None


@pytest.mark.parametrize("other", [
    _source(_NIGHT_FILES, _NIGHT_REV, _NIGHT_PREFIX + "ArtsName.fmg #5, ArtsCaption.fmg #5"),
    _source(_NIGHT_PAGE, _NIGHT_REV, "lhydrosa · 1.3.2 · Older topic"),
    _source(_NIGHT_PAGE, _NIGHT_REV.replace("12-26", "12-20"), "lhydrosa · 1.5.0 · Different date"),
    _source(_CLEVER_FILES, _NIGHT_REV, "lhydrosa · 1.5.0 · Other project"),
    _logs("1.3.2"),
])
def test_night_same_page_or_duplicate_revision_cannot_hide_a_conflict(other: ModItemSource) -> None:
    assert mod_source_version(_NIGHT, _night(_GAME_TEXT, other)) is None


_SKILL = _source(_CLEVER_FILES, _CLEVER_REV,
                 "EquipParamWeapon · 101 · swordArtsParamId 403 · WeaponName 101 · ArtsName and ArtsCaption 403")
_ASH = _source(_CLEVER_FILES, _CLEVER_REV, "GemName and GemCaption · 321 · separate Golden Cut ash")
_WEIGHT = _source(_CLEVER_FILES, "Clever’s Moveset Modpack · 26.2 · Same-release equipment parameters",
                  "EquipParamWeapon · row 101 · iconId 3 · WeaponName · engus · row 101")
_NAME = _source(_CLEVER_FILES, _CLEVER_REV, "ArtsName · 403 · English menu name")
_WEAPON = _fact("对应武器", "Weapon", "测试刀", "Test sword")
_EFFECT = _fact("效果", "Effect", "测试说明。", "Illustrative effect.")
_COMPARE = _fact("与金斩的区别", "Compared with Golden Cut", "另一种战灰。", "A separate ash.")
_EDITION = _fact("适用版本", "Version", "整包 26.2 的英文名称与效果说明。晨光斩为本图鉴译名。",
                 "English name and effect from pack 26.2. The Chinese skill name is a guide translation.")
_SKILL_FACTS = (_WEAPON, _EFFECT, _EDITION)
_ROSTER = _source(_NEXUS + "1928", "Clever’s Moveset Modpack 26.2 · 2026-08-29", "Author roster")
_MOVES = _source(_NEXUS + "1234", "Clever · standalone v1.001", "Standalone notes")
_LEGACY = _fact("适用版本", "Version", "整包 26.2 收录，动作参考作者独立版 v1.001",
                "Pack 26.2 roster, moves from the author’s standalone v1.001")


def test_exclusive_skill_uses_bilingual_package_scope_and_matched_row() -> None:
    expected = ("整包 26.2 · 英文名称与效果", "Pack 26.2 · English name and effect")
    assert _note(_CLEVER, _card(_SKILL, facts=_SKILL_FACTS)) == expected
    assert _note(_CLEVER, _card(_ASH, _WEIGHT, _SKILL, facts=(*_SKILL_FACTS, _COMPARE))) == expected
    other = _ASH.model_copy(update={"locator": _ASH.locator.replace("321", "322")})
    assert mod_source_version(_CLEVER, _card(_SKILL, facts=(*_SKILL_FACTS, _COMPARE))) is None
    assert mod_source_version(_CLEVER, _card(_SKILL, _ASH, other, facts=(*_SKILL_FACTS, _COMPARE))) is None


@pytest.mark.parametrize("facts", [
    (_EDITION, _EFFECT),
    (_WEAPON, _EDITION),
    (_WEAPON, _EFFECT, _EDITION, _EDITION),
    (_WEAPON, _EFFECT, _EFFECT, _EDITION),
    (_WEAPON, _EFFECT, _EDITION.model_copy(update={"value_en": "Pack 26.2"})),
    (_WEAPON, _EFFECT, _EDITION.model_copy(update={"value_zh": _EDITION.value_zh.replace("晨光斩", "其他战技")})),
    (_WEAPON, _EFFECT, _fact("适用版本", "Version", "整包 26.2", "Pack 26.2")),
])
def test_pure_skill_rejects_ambiguous_or_contradictory_bilingual_facts(facts: tuple[ModItemFact, ...]) -> None:
    assert mod_source_version(_CLEVER, _card(_SKILL, facts=facts)) is None


@pytest.mark.parametrize("sources", [
    (_NAME,), (_WEIGHT,), (_ASH,), (_SKILL, _ASH), (_SKILL, _MOVES), (_SKILL, _ROSTER),
    (_SKILL.model_copy(update={"url": _NIGHT_FILES}),),
    (_SKILL.model_copy(update={"revision": _CLEVER_REV.replace("26.2", "26.1")}),),
    (_SKILL.model_copy(update={"locator": _SKILL.locator.replace("WeaponName 101", "WeaponName 102")}),),
    (_SKILL.model_copy(update={"locator": _SKILL.locator.replace("ArtsCaption 403", "ArtsCaption 404")}),),
    (_SKILL, _SKILL.model_copy(update={"locator": _SKILL.locator.replace("403", "404")})),
])
def test_clever_requires_one_skill_mapping_and_explained_ash_references(sources: tuple[ModItemSource, ...]) -> None:
    assert mod_source_version(_CLEVER, _card(*sources, facts=_SKILL_FACTS)) is None


@pytest.mark.parametrize("locator", [
    _NAME.locator,
    "WeaponName 101 · EquipParamWeapon 101 · swordArtsParamId 403 · ArtsName 403 · WeaponCaption 101",
    "WeaponName_dlc01 101 · EquipParamWeapon 101 · swordArtsParamId 403 · ArtsName_dlc01 403",
    "GemName and GemCaption · 101",
    "AccessoryName, AccessoryInfo and AccessoryCaption · 101",
])
def test_engus_name_and_weight_keep_exact_standalone_version(locator: str) -> None:
    old = _card(_ROSTER, _MOVES, facts=(_LEGACY,))
    enriched = _card(_ROSTER, _NAME.model_copy(update={"locator": locator}), _MOVES, _WEIGHT, facts=(_LEGACY,))
    expected = ("整包 26.2 · 动作据单体 v1.001", "Pack 26.2 · moves from standalone v1.001")
    assert _note(_CLEVER, old) == _note(_CLEVER, enriched) == expected


@pytest.mark.parametrize("sources", [
    (_NAME, _MOVES), (_NAME, _ROSTER), (_NAME, _WEIGHT),
    (_NAME, _MOVES, _ROSTER, _MOVES.model_copy(update={"revision": "Clever · standalone v1.002"})),
    (_NAME, _MOVES, _ROSTER, _WEIGHT.model_copy(update={"url": _NIGHT_FILES})),
    (_MOVES, _ROSTER, _NAME.model_copy(update={"revision": _CLEVER_REV.replace("engus", "frafr")})),
    (_MOVES, _ROSTER, _NAME.model_copy(update={"url": _NIGHT_FILES})),
    (_MOVES, _ROSTER, _NAME.model_copy(update={"revision": _CLEVER_REV.replace("26.2", "26.1")})),
])
def test_local_records_cannot_stand_in_for_author_or_hide_mixed_releases(sources: tuple[ModItemSource, ...]) -> None:
    assert mod_source_version(_CLEVER, _card(*sources, facts=(_LEGACY,))) is None


@pytest.mark.parametrize("locator", [
    "Unrelated menu",
    "WeaponName 101 · EquipParamWeapon 102 · swordArtsParamId 403 · ArtsName 403",
    "WeaponName 101 · EquipParamWeapon 101 · swordArtsParamId 402 · ArtsName 403",
    "WeaponName_dlc01 101 · EquipParamWeapon 101 · swordArtsParamId 403 · ArtsName 403",
    "WeaponName 101 · EquipParamWeapon 101 · swordArtsParamId 403 · ArtsName 403 · WeaponCaption 102",
])
def test_invalid_package_mapping_cannot_be_ignored_as_a_valid_name(locator: str) -> None:
    item = _card(_ROSTER, _MOVES, _NAME.model_copy(update={"locator": locator}), facts=(_LEGACY,))
    assert mod_source_version(_CLEVER, item) is None

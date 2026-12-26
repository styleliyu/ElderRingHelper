"""Package evidence must not change the release cited by a guide's text."""

import pytest

from elden_rag.application.mod_source_version import mod_source_version
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


pytestmark = pytest.mark.synthetic_contract
_NIGHT = "age-of-night-guide"
_OLD = "The Age of Night · 1.3.2 · 2026-12-26"
_FILES = "https://www.nexusmods.com/eldenring/mods/11844?tab=files"
_ICON = "The Age of Night · 1.5.0 · local item identity and icon only"
_PARAM = "The Age of Night · 1.5.0 · Same-release equipment parameters"
_ICON_ROW = "Native menu icon · EquipParamWeapon.csv / 123 → MENU_Knowledge_45"
_PARAM_ROW = "EquipParamWeapon · row 123 · iconId 45 · WeaponName_dlc01 · engus · row 123"


def _card(*extra: ModItemSource, version: str = "1.3.2") -> ModItem:
    return ModItem(
        summary_zh="旧版武器记录。", summary_en="Earlier weapon notes.",
        facts=(
            ModItemFact(label_zh="资料版本", label_en="Source version", value_zh=f"黑夜时代 {version}",
                        value_en=f"The Age of Night {version}"),
            ModItemFact(label_zh="同版参数表", label_en="Same-release parameters",
                        value_zh="1.5.0 · 仅限重量", value_en="1.5.0 · Weight only"),
        ),
        sources=(ModItemSource(url=_FILES.split("?")[0], revision=_OLD, locator="Weapon changes"), *extra),
    )


_IDENTITY = ModItemSource(url=_FILES, revision=_ICON, locator="WeaponName_dlc01.csv → " + _ICON_ROW)
_WEIGHT = ModItemSource(url=_FILES, revision=_PARAM, locator=_PARAM_ROW)


@pytest.mark.parametrize("extra", [(_IDENTITY,), (_WEIGHT,), (_IDENTITY, _WEIGHT)])
def test_night_package_evidence_preserves_an_older_text_release(extra):
    card = _card(*extra)
    original = card.model_dump()
    note = mod_source_version(_NIGHT, card)
    assert note and (note.value_zh, note.value_en) == ("黑夜时代 1.3.2", "The Age of Night 1.3.2")
    assert card.model_dump() == original
    assert mod_source_version(_NIGHT, _card(*extra, version="1.3.2 / 1.5.0")) is None
    assert mod_source_version(_NIGHT, card.model_copy(update={"sources": extra})) is None


@pytest.mark.parametrize(("url", "revision"), [
    (_FILES.replace("11844", "5207"), _ICON),
    (_FILES.replace("files", "posts"), _PARAM),
    (_FILES, _ICON.replace("1.5.0", "1.4.0")),
    (_FILES, _PARAM.replace("1.5.0", "1.5.1")),
    (_FILES, _PARAM + " and acquisition notes"),
    (_FILES, "The Age of Night · 1.5.0 · 2026-12-26"),
    (_FILES, "The Age of Night · 1.3.2 · 2026-12-25"),
    (_FILES, "clever-guide 26.2 · local package"),
])
def test_night_keeps_every_unrecognized_or_conflicting_revision(url, revision):
    extra = ModItemSource(url=url, revision=revision, locator="Other record")
    assert mod_source_version(_NIGHT, _card(_IDENTITY, _WEIGHT, extra)) is None


@pytest.mark.parametrize(("dataset", "project", "name", "version", "fact", "sources", "conflict"), [
    ("graceborne-guide", 5207, "Graceborne", "0.2.7.5",
     ("版本", "Alpha 0.2", "Alpha 0.2"), ("Graceborne Alpha 0.2",), "Alpha 0.2.7"),
    ("clever-guide", 1928, "Clever’s Moveset Modpack", "26.2",
     ("适用版本", "整包 26.2 收录，动作参考作者独立版 v1.001",
      "Pack 26.2 roster, moves from the author’s standalone v1.001"),
     ("Clever’s Moveset Modpack 26.2", "Clever · standalone v1.001"), "Clever · standalone v1.2"),
])
def test_equipment_sources_do_not_replace_older_guide_or_standalone_notes(
    dataset, project, name, version, fact, sources, conflict,
):
    url = f"https://www.nexusmods.com/eldenring/mods/{project}?tab=files"
    package = (
        ModItemSource(url=url, revision=f"{dataset} {version} · local package", locator=_ICON_ROW),
        ModItemSource(url=url, revision=f"{name} · {version} · Same-release equipment parameters", locator=_PARAM_ROW),
    )
    card = ModItem(
        summary_zh="旧版记录。", summary_en="Earlier notes.",
        facts=(ModItemFact(label_zh=fact[0], label_en="Version", value_zh=fact[1], value_en=fact[2]),),
        sources=tuple(ModItemSource(url=url, revision=rev, locator="Author notes") for rev in sources),
    )
    note = mod_source_version(dataset, card)
    assert note is not None
    enriched = card.model_copy(update={"sources": (*card.sources, *package)})
    assert mod_source_version(dataset, enriched) == note
    assert mod_source_version(dataset, card.model_copy(update={"sources": package})) is None
    other = ModItemSource(url=url, revision=conflict, locator="Later notes")
    assert mod_source_version(dataset, card.model_copy(update={"sources": (*enriched.sources, other)})) is None

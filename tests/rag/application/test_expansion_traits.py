"""Synthetic cards for the reviewed expansion filters. No archive or database required."""
import pytest

from elden_rag.application.mod_item_traits import ModItemTraits, mod_item_traits
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


GOLDEN = "er:weapon:golden-age-guide-practice"
NIGHT = "er:weapon:age-of-night-guide-practice"
KIND = ("武器类型", "Weapon type", "曲剑", "Curved Sword")
WEIGHT = ("重量", "Weight", "4.50", "4.5")
REQUIREMENTS = ("能力需求", "Requirements", "力气 7 · 灵巧 9", "Strength 7 · Dexterity 9")
NIGHT_REFS = ("The Age of Night · 0.1 · sample", "The Age of Night · 0.2.3 · sample")
NIGHT_LABEL = ("资料版本", "Source version", "黑夜时代 0.1 / 0.2.3 · 中文名暂译",
               "The Age of Night 0.1 / 0.2.3 · Unofficial Chinese name")


def _traits(entity: str, *rows: tuple[str, str, str, str],
            revisions: tuple[str, ...] = ("sample",)) -> ModItemTraits:
    item = ModItem(
        summary_zh="示例中的大剑重量 80。",
        summary_en="The sample greatsword weighs 80.",
        facts=tuple(ModItemFact(label_zh=z, label_en=e, value_zh=a, value_en=b) for z, e, a, b in rows),
        sources=tuple(ModItemSource(url=f"https://example.org/{i}", revision=r, locator="Test")
                      for i, r in enumerate(revisions)),
    )
    return mod_item_traits(entity, item)


def test_same_snapshot_projects_only_explicit_weapon_fields():
    result = _traits(GOLDEN, REQUIREMENTS, KIND, WEIGHT, WEIGHT,
                     ("武器补正", "Scaling", "信仰 41", "Faith 41"),
                     ("战技消耗 FP", "Skill FP cost", "48", "48"),
                     revisions=("sample", "sample"))
    assert result == ModItemTraits(weapon_type="9", numbers={
        "weight": 4.5, "requirements.strength": 7.0, "requirements.dexterity": 9.0,
    })
    assert _traits(GOLDEN) == ModItemTraits()
    assert _traits(GOLDEN, KIND, WEIGHT, revisions=("sample", "other")) == ModItemTraits()
    assert _traits(GOLDEN, KIND, WEIGHT, NIGHT_LABEL) == ModItemTraits()


@pytest.mark.parametrize(("zh", "en"), [
    ("力气 7 · 灵巧 9", "Strength 7 · Dexterity 10"),
    ("力气 7 · 灵巧 9", "Strength 7"),
    ("力气 7", "Strength 7 · Faith 9"),
    ("力气 7 · 灵巧 9", "Strength 7 · Faith 9"),
    ("力气 7 · 灵巧 9", "Dexterity 9 · Strength 7"),
    ("力气 7 · 力气 9", "Strength 7 · Strength 9"),
    ("力气 7 · 旧版 9", "Strength 7 · Old 9"),
    ("总计 16", "Total 16"),
    ("智力 8.5", "Intelligence 8.5"),
])
def test_broken_requirement_pair_does_not_leak_partial_stats(zh, en):
    assert _traits(GOLDEN, WEIGHT, ("能力需求", "Requirements", zh, en)) == ModItemTraits(
        numbers={"weight": 4.5})


@pytest.mark.parametrize("conflict", [
    ("重量", "Weight", "3.0", "3.0"),
    ("重量", "Weight", "4.5", "3.0"),
    ("重量", "Maximum cost", "4.5", "4.5"),
    ("单件重量", "Weight", "4.5", "4.5"),
])
def test_conflicting_weight_does_not_invalidate_an_independent_type(conflict):
    assert _traits(GOLDEN, KIND, WEIGHT, conflict) == ModItemTraits(weapon_type="9")


def test_duplicate_requirement_rows_cannot_be_joined_or_override_each_other():
    extra = ("能力需求", "Requirements", "智力 12", "Intelligence 12")
    assert _traits(GOLDEN, REQUIREMENTS, extra) == ModItemTraits()
    assert _traits(GOLDEN, (*WEIGHT[:2], "2", "3")) == ModItemTraits()
    assert _traits(GOLDEN, KIND, (*KIND[:2], "刀", "Katana")) == ModItemTraits()


def test_night_types_require_matching_source_revisions_and_never_inherit_numbers():
    assert _traits(NIGHT, KIND, WEIGHT, REQUIREMENTS, NIGHT_LABEL, revisions=NIGHT_REFS) == ModItemTraits(
        weapon_type="9")
    marker = ("资料版本", "Source version", "黑夜时代 0.1", "The Age of Night 0.1")
    assert _traits(NIGHT, KIND, marker, revisions=NIGHT_REFS[:1]) == ModItemTraits(weapon_type="9")
    for revisions in (NIGHT_REFS[:1], NIGHT_REFS + ("Other project · 3 · sample",),
                      (NIGHT_REFS[0], "The Age of Night · 0.2.3 · other")):
        assert _traits(NIGHT, KIND, NIGHT_LABEL, revisions=revisions) == ModItemTraits()


@pytest.mark.parametrize("facts", [
    (KIND,),
    (KIND, (*NIGHT_LABEL[:3], "The Age of Night 0.1")),
    (KIND, NIGHT_LABEL, ("武器类型", "Weapon type", "曲剑", "Greatsword")),
    (("武器类型", "Weapon type", "刀", "Dagger"), NIGHT_LABEL),
    (("武器类型", "Weapon type", "小盾", "Small Shield"), NIGHT_LABEL),
    (("武器类型", "Only a name", "刀", "Katana"), NIGHT_LABEL),
])
def test_missing_or_conflicting_night_evidence_is_text_only(facts):
    assert _traits(NIGHT, *facts, revisions=NIGHT_REFS) == ModItemTraits()


@pytest.mark.parametrize("entity", [
    "er:weapon:erte-guide-practice", "er:mechanic:golden-age-guide-practice",
    "er:boss:golden-age-guide-practice", "er:item:golden-age-guide-practice",
    "er:armor:age-of-night-guide-practice", "er:skill:age-of-night-guide-practice",
    "er:class:age-of-night-guide-practice", "er:weapon:golden-age-guide-bad:owner",
    "er:weapon:golden-age-guide--bad", "er:weapon:other-guide-practice",
])
def test_no_inference_across_articles_or_collections(entity):
    assert _traits(entity, KIND, WEIGHT, REQUIREMENTS) == ModItemTraits()
    assert _traits(entity, KIND, NIGHT_LABEL, revisions=NIGHT_REFS) == ModItemTraits()

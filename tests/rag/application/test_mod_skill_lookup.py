"""Only a reviewed, uniquely supported operation may redirect an equipment search."""
from __future__ import annotations

from dataclasses import replace

import pytest

from elden_rag.application.mod_skill_lookup import SkillLookup
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource
from elden_rag.storage.guide_links import GuideLink

pytestmark = pytest.mark.synthetic_contract

WEAPON = "er:weapon:garden-guide-bloom"
SHIELD = "er:shield:garden-guide-leaf"
SKILL = "er:skill:garden-guide-cloud"
OTHER = "er:skill:garden-guide-frost"
ZH = {WEAPON: "银华剑", SHIELD: "金叶盾", SKILL: "迁云", OTHER: "霜华"}
EN = {WEAPON: "Silver Bloom", SHIELD: "Leaf's Guard", SKILL: "Cloud Step", OTHER: "Frostfall"}


def fact(zh: str, en: str, value_zh: str, value_en: str) -> ModItemFact:
    return ModItemFact(label_zh=zh, label_en=en, value_zh=value_zh, value_en=value_en)


SETUP = fact("操作", "Input", "按住 L2 收刀", "Hold LT to sheath")
LIGHT = fact("R1", "R1", "向前投掷", "Throw forward")
HEAVY = fact("R2", "R2", "向前瞬移并下砸", "Teleport and slam")
RELEASE = fact("松开 L2", "Release L2", "弹反", "Parry")
FIRST = fact("首次发动", "First use", "强化剑身", "Channel power")
SECOND = fact("再次发动", "Second use", "射出能量弹", "Fire a projectile")
FOLLOW = fact("追击", "Follow-up", "轻击交叉斩，重击连斩", "Light crosscut or heavy flurry")
FINISHER = fact("收尾", "Finisher", "连斩后再按重击", "Finish the flurry with a further R2")
WEAPON_FACT = fact("对应武器", "Associated weapon", ZH[WEAPON], EN[WEAPON])


def card(*facts: ModItemFact) -> ModItem:
    return ModItem(summary_zh="用剑引云", summary_en="Draw down a cloud",
                   facts=facts, sources=(ModItemSource(url="https://guide.example/cloud",
                                                      revision="v2", locator="skills"),))


def edge(owner=WEAPON, skill=SKILL, kind="fixed_skill") -> GuideLink:
    return GuideLink(source_id=owner, target_id=skill, kind=kind, evidence_id=owner,
                     evidence_zh="原配战技", evidence_en="Original skill",
                     qualifier_zh=None, qualifier_en=None, source_type=owner.split(":")[1],
                     source_name_zh=ZH[owner], source_name_en=EN[owner], target_type="skill",
                     target_name_zh=ZH[skill], target_name_en=EN[skill])


def lookup(*facts, links=None, aliases=None, names_zh=None, names_en=None, extra=None):
    return SkillLookup(
        dataset="garden-guide", items={SKILL: card(*facts), **(extra or {})},
        names_zh=names_zh or ZH, names_en=names_en or EN,
        links=(edge(),) if links is None else links, aliases=aliases,
    )


@pytest.mark.parametrize(("query", "answer"), [
    ("银华剑怎么收刀？", SETUP),
    ("How do I hold L2 to sheath Silver Bloom?", SETUP),
    ("ＳＩＬＶＥＲ　ＢＬＯＯＭ 按住 Ｌ２", SETUP),
    ("银华剑松开 L2 会怎样", RELEASE),
    ("Silver Bloom parry input", RELEASE),
    ("银华剑按轻击还是重击才能瞬移下砸？", HEAVY),
    ("Light or heavy after sheathing Silver Bloom to teleport?", HEAVY),
    ("Silver Bloom R1 throw", LIGHT),
    ("银华剑二次发动的弹射操作", SECOND),
    ("What fires a projectile on the second use of Silver Bloom?", SECOND),
    ("Silver Bloom 2nd activation", SECOND),
    ("银华剑轻重追击", FOLLOW),
    ("Silver Bloom crossing slash from sheath", FOLLOW),
    ("银华剑重击连斩", FOLLOW),
])
def test_selects_the_most_relevant_positive_bilingual_fact(query, answer):
    index = lookup(SETUP, LIGHT, HEAVY, RELEASE, FIRST, SECOND, FOLLOW, FINISHER)
    assert index.match(query) == (SKILL, answer)


@pytest.mark.parametrize("query", [
    "银华剑", "Silver Bloom", "Silver Bloom skill", "Silver Bloomers L2", "DarkSilver Bloom L2",
    "Silver Bloom and Leaf’s Guard L2", "金叶盾和银华剑哪个可以收刀", "银华剑按住",
    "银华剑战灰兼容性 L2", "银华剑收刀耗多少专注值", "银华剑攻击力+5 L2", "Silver Bloom L2 FP cost",
    "How heavy is Silver Bloom?", "Silver Bloom R1 base damage ≥100", "银华剑哪里获得收刀战灰",
    "Silver Bloom no longer fires a projectile", "银华剑不能收刀", "银华剑不会弹射", "银华剑第三次发动",
    "Silver Bloom R1 teleport", "银华剑第一次使用为什么弹射", "Silver Bloom tap L2",
    "银华剑按住 R1", "Silver Bloom L2 release", "金叶盾 L2", "守卫的 L2",
])
def test_direct_names_filters_ambiguity_and_unsupported_operations_keep_the_normal_path(query):
    assert lookup(SETUP, HEAVY, LIGHT, FIRST, SECOND).match(query) is None


def test_fixed_and_default_links_are_directed_and_apply_to_shields():
    index = lookup(SETUP, links=(edge(SHIELD, kind="default_skill"),))
    assert index.match("Leaf’s Guard L2") == (SKILL, SETUP)
    assert index.match("银华剑 L2") is None


@pytest.mark.parametrize("link", [
    edge(kind="compatible_ash"), edge(kind="related"), edge(kind="recipe_unlock"),
    replace(edge(), source_type="item"), replace(edge(), target_type="ash_of_war"),
    replace(edge(), source_name_zh="别的剑"), replace(edge(), target_name_en="Other skill"),
    replace(edge(), evidence_id=OTHER), replace(edge(), source_id=SKILL, target_id=WEAPON),
    replace(edge(), source_id="er:weapon:other-guide-bloom"),
])
def test_compatible_unreviewed_or_wrong_owner_links_do_not_bind_skills(link):
    assert lookup(SETUP, links=(link,)).match("银华剑 L2") is None


def test_fact_requires_bilingual_ownership_and_only_attests_the_exact_alias_pair():
    aliases = {WEAPON: ["银华", "Bloom Saber", "长剑", "Unknown Blade"]}
    approved = fact("对应武器", "Weapon", "银华", "Bloom Saber")
    index = lookup(SETUP, approved, links=(), aliases=aliases)
    for name in ("银华", "Bloom Saber", "银华剑", "Silver Bloom"):
        assert index.match(name + " L2") == (SKILL, SETUP)
    for name in ("长剑", "Unknown Blade", "Bloom"):
        assert index.match(name + " L2") is None
    assert lookup(SETUP, approved, links=()).match("银华 L2") is None
    assert lookup(SETUP, WEAPON_FACT, links=(), aliases=aliases).match("长剑 L2") is None


@pytest.mark.parametrize("label", [
    fact("对应武器", "Associated weapon", "银华剑", "Leaf's Guard"),
    fact("对应武器", "Associated weapon", "银华剑", "Silver Bloom and others"),
    fact("可装备武器", "Associated weapon", "银华剑", "Silver Bloom"),
    fact("对应武器", "Compatible weapon", "银华剑", "Silver Bloom"),
    fact("武器", "Weapon", "银华剑", "Silver Bloom"),
    fact("对应武器", "Weapon", "Silver Bloom", "Silver Bloom"),
])
def test_a_partial_or_generic_weapon_reference_is_not_an_association(label):
    assert lookup(SETUP, label, links=()).match("银华剑 L2") is None


@pytest.mark.parametrize("evidence", [
    fact("操作", "Input", "不能按住 L2", "Hold L2"),
    fact("操作", "Input", "按住 L2", "Do not hold L2"),
    fact("操作", "Input", "按住 L2", "Press the attack button"),
    fact("旧版", "Older guides", "按住 L2", "Hold L2"),
    fact("注意", "Caution", "按住 L2", "Hold L2"),
])
def test_no_promotion_from_old_negative_or_one_sided_evidence(evidence):
    assert lookup(evidence).match("银华剑 L2") is None


def test_multiple_owner_skills_require_one_supported_operation():
    skills = {OTHER: card(WEAPON_FACT, SECOND)}
    index = lookup(WEAPON_FACT, SETUP, extra=skills)
    assert index.match("银华剑 L2") == (SKILL, SETUP)
    assert index.match("银华剑二次发动") == (OTHER, SECOND)
    assert index.match("银华剑 L2 二次发动") is None
    assert lookup(SECOND, extra=skills).match("银华剑二次发动") is None


def test_no_substring_redirect_for_longer_or_ambiguous_equipment_and_exact_skill_alias():
    longer = "er:weapon:garden-guide-long"
    index = lookup(SETUP, names_zh={**ZH, longer: "大银华剑"}, names_en={**EN, longer: "Silver Bloom Axe"})
    assert index.match("大银华剑如何收刀") is None
    assert index.match("Silver Bloom Axe L2") is None
    assert lookup(SETUP, names_zh={**ZH, longer: "银华剑"}).match("银华剑 L2") is None
    assert lookup(SETUP, aliases={SKILL: ["银华剑收刀"]}).match("银华剑收刀？") is None


def test_other_dataset_names_neither_override_nor_supply_actions():
    foreign = "er:skill:else-guide-wind"
    index = lookup(SETUP, extra={foreign: card(WEAPON_FACT, SECOND)}, names_zh={**ZH, foreign: "银华剑"},
                   names_en={**EN, foreign: "Silver Bloom"})
    assert index.match("银华剑 L2") == (SKILL, SETUP)
    assert index.match("银华剑弹射") is None

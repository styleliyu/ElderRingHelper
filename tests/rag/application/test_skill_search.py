"""Skill lookups must retain their direction, dataset and explicit constraints."""
from types import SimpleNamespace

import pytest

from elden_rag.application.condition_candidates import condition_candidates
from elden_rag.application.search_planning import prepare_query
from elden_rag.application.search_timing import SearchTiming
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.planner import QueryPlanner
from elden_rag.storage.skill_owners import SkillOwnerHit


BLADE, OTHER, SHIELD = "er:weapon:1", "er:weapon:2", "er:weapon:3"
SKILL, ASH, SHORT, LETTER = "er:skill:7", "er:gem:2", "er:skill:9", "er:skill:x"
ITEMS = {
    BLADE: ("weapon", "苍岩大剑", "Azure Claymore"),
    OTHER: ("weapon", "双头剑", "Twinblade"),
    SHIELD: ("shield", "铜色大盾", "Copper Greatshield"),
    SKILL: ("skill", "飞鸟斩", "Bird's Leap"),
    ASH: ("ash_of_war", "战灰：飞鸟斩", "Ash of War: Bird's Leap"),
    SHORT: ("skill", "飞旋", "Swirl"),
    LETTER: ("skill", "岚", "Squall"),
}
ENTITIES = {eid: dict(entity_id=eid, entity_type=kind, name_zh=zh, name_en=en)
            for eid, (kind, zh, en) in ITEMS.items()}


class Index:
    def eligible_entity_ids(self, request):
        return frozenset(
            eid for eid, entity in ENTITIES.items() if entity["entity_type"] in request.entity_types
            and (request.allowed_entity_ids is None or eid in request.allowed_entity_ids)
            and (request.content_scope != "dlc" or eid == OTHER)
        )

    def matching_configurations(self, request, branches):
        assert branches and branches[0][0].field in {"weight", "status_buildup.bleed"}
        return {eid: (dict(stat_id="sample", branches=[0]),) for eid in self.eligible_entity_ids(request)
                if eid == BLADE}

    def entity_metadata(self, eid):
        return ENTITIES[eid]


class Detail:
    def eligible_weapon_types(self, codes):
        return frozenset({5: BLADE, 14: OTHER, 69: SHIELD}[code] for code in codes)

    def eligible_skill_owners(self, ids, *, mode):
        assert ids in [(SKILL,), (SHORT,), (ASH,)]
        default = SkillOwnerHit("default", SKILL)
        compatible = SkillOwnerHit("compatible", SKILL, ASH)
        data = {BLADE: (default, compatible), OTHER: (compatible,), SHIELD: (default,)}
        return {k: tuple(h for h in values if h.mode == mode or mode == "any") for k, values in data.items()}

    def equipment_with_skill_bindings(self, *, mode, exclude):
        return {BLADE, OTHER} if mode == "compatible" else {BLADE, SHIELD}

    def eligible_weapon_ashes(self, eid):
        return frozenset({ASH}) if eid == BLADE else frozenset()


def _prepare(query, *, detail=None, guide=False, **kwargs):
    resolver = MentionResolver(entities=ENTITIES)
    request = SearchRequest(query, automatic_conditions=not guide, **kwargs)
    return prepare_query(
        request, planner=QueryPlanner(mention_resolver=resolver, guide_text=guide), detail=detail or Detail(),
        retrievers={"structured": Index()}, player_results_enabled=True, timing=SearchTiming(False),
    )


@pytest.mark.parametrize(("query", "mode", "owners"), [
    ("哪些武器自带飞鸟斩", "default", {BLADE}),
    ("战技是飞旋的武器", "default", {BLADE}),
    ("苍岩大剑的战技是飞鸟斩吗", "default", {BLADE}),
    ("飞鸟斩是哪些武器的默认战技", "default", {BLADE}),
    ("Which weapons have Bird's Leap by default?", "default", {BLADE}),
    ("哪些武器可以装战灰：飞鸟斩", "compatible", {BLADE, OTHER}),
    ("Which weapons can equip Ash of War: Bird's Leap?", "compatible", {BLADE, OTHER}),
    ("What greatswords accept Bird’s Leap?", "compatible", {BLADE}),
    ("双头剑能用飞旋吗", "any", {OTHER}),
    ("哪些双头剑可以装飞旋这枚战灰", "compatible", {OTHER}),
    ("飞旋可以装在哪些武器上", "compatible", {BLADE, OTHER}),
    ("自带飞鸟斩的大盾", "default", {SHIELD}),
    ("Which weapons have Bird's Leap?", "default", {BLADE}),
    ("Can Azure Claymore use Swirl?", "any", {BLADE}),
    ("Which weapon uses Bird’s Leap?", "any", {BLADE, OTHER}),
    ("苍岩大剑能装飞鸟斩吗", "compatible", {BLADE}),
    ("Can I put Bird's Leap on Azure Claymore?", "compatible", {BLADE}),
    ("哪些大剑能用飞鸟斩", "any", {BLADE}),
])
def test_match_exact_bindings_across_language_and_word_order(query, mode, owners):
    prepared = _prepare(query)
    assert prepared.stopped is None
    assert prepared.condition_only
    assert prepared.plan.skill.mode == mode
    assert prepared.plan.request.allowed_entity_ids == owners
    assert prepared.plan.entity_anchor_ids == ()
    assert prepared.conditions["question"]["goals"] == ["filter"]
    assert prepared.plan.channels == ("structured",)
    if query.startswith("哪些双头剑"):
        assert prepared.conditions["weapon_types"] == [14]
        assert not prepared.plan.skill.owner_ids


@pytest.mark.parametrize("query", [
    "哪些战灰能装在苍岩大剑上", "苍岩大剑能用哪些战灰", "What Ashes of War can Azure Claymore use?", "Which Ashes of War can I put on Azure Claymore?",
])
def test_the_same_binding_in_the_other_direction_returns_ashes(query):
    prepared = _prepare(query)
    assert prepared.plan.request.allowed_entity_ids == {ASH}
    assert prepared.conditions["question"]["kind"] == "weapon_ashes"
    assert prepared.plan.request.entity_types == ("ash_of_war",)


@pytest.mark.parametrize("query", [
    "飞鸟斩", "苍岩大剑的战技是什么", "战灰：飞鸟斩怎么拿", "有没有自带出血的武器",
    "Which skill is built into Azure Claymore?", "能用魔法的武器", "哪些武器可以装备在左手", "哪些武器适用于法师",
    "哪些武器可以用战技回血", "Which weapons can I equip in my left hand?",
    "How do I equip an Ash of War on a weapon?",
])
def test_ability_mentions_or_effects_alone_do_not_reverse_search(query):
    assert not _prepare(query).plan.skill


@pytest.mark.parametrize("query", [
    "哪些武器不能装飞鸟斩", "哪些武器自带飞鸟斩或飞旋", "哪些武器能装飞鸟斩和落日一刀",
    "哪些武器能装不存在的战灰名", "Which weapons cannot equip Bird's Leap?",
])
def test_do_not_turn_unknown_or_negative_queries_into_a_positive_lookup(query):
    prepared = _prepare(query)
    assert prepared.stopped == "conditions"
    assert prepared.conditions["question"]["kind"] == "clarify"
    assert not prepared.skills


@pytest.mark.parametrize("query", [
    "What is the default skill of Azure Claymore?", "苍岩大剑的默认战技叫什么", "苍岩大剑的自带战技怎么用",
    "苍岩大剑的自带战技消耗多少专注值", "哪些情况下可以用飞鸟斩", "飞鸟斩适用于哪些敌人",
    "飞鸟斩能用来破盾吗", "What can I use Bird's Leap for?",
])
def test_item_and_skill_information_requests_are_not_equipment_filters(query):
    prepared = _prepare(query)
    assert prepared.plan.skill is None
    assert prepared.stopped is None
    assert prepared.conditions["question"]["kind"] == "subject"
    assert prepared.conditions["question"]["goals"] == ["detail"]
    assert all(chip["id"] != "type" for chip in prepared.conditions["applied"])


@pytest.mark.parametrize(("query", "kind", "expected"), [
    ("哪些武器能装战灰", "swappable", {BLADE, OTHER}),
    ("Which weapons can equip ashes of war?", "swappable", {BLADE, OTHER}),
    ("可换战灰的大剑", "swappable", {BLADE}),
    ("哪些武器能用战技", "innate", {BLADE}),
])
def test_unspecified_ash_or_skill_can_select_only_equipment_with_records(query, kind, expected):
    prepared = _prepare(query)
    assert prepared.conditions["question"]["kind"] == kind
    assert prepared.plan.request.allowed_entity_ids == expected


def test_undo_bypasses_skill_inference_without_discarding_manual_constraints():
    prepared = _prepare("哪些武器能装飞鸟斩", ignored_conditions=("question",), entity_types=("shield",))
    assert prepared.plan.skill is None
    assert not prepared.conditions.get("question")
    assert prepared.plan.request.entity_types == ("shield",)


def test_caller_scope_and_automatic_type_intersect_and_never_reopen():
    prepared = _prepare("哪些武器能装飞鸟斩", content_scope="dlc")
    assert prepared.plan.request.allowed_entity_ids == {OTHER}
    assert _prepare("苍岩大剑能装飞鸟斩吗", allowed_entity_ids={OTHER}).stopped
    assert _prepare("哪些大剑能装飞鸟斩", manual_weapon_types=(14,)).stopped
    assert _prepare("哪些大剑能装飞鸟斩", entity_types=("armor",)).stopped
    assert _prepare("哪些大剑能装飞鸟斩", filters=StructuredFilters(theme="other")).stopped
    assert _prepare("哪些大剑能装飞鸟斩", ignored_conditions=("type",)).plan.request.allowed_entity_ids == {BLADE, OTHER}


def test_only_entries_passed_by_both_numeric_and_binding_filters_can_be_returned():
    prepared = _prepare("哪些武器能用飞鸟斩，重量小于10")
    rows, count = condition_candidates(
        Index(), configurations=prepared.configurations, routes=None, skills=prepared.skills, build_id="b", limit=10,
    )
    assert prepared.configurations.query.automatic[0][0].field == "weight"
    assert count == 1
    assert rows[0].entity_id == BLADE
    assert set(rows[0].matched_fields) == {"numeric_conditions", "compatible_ash", "default_skill"}
    assert rows[0].evidence_ids == ("sample",)


def test_unavailable_and_recorded_empty_have_distinct_explanations():
    unavailable = _prepare("哪些武器能装飞鸟斩", detail=SimpleNamespace())
    assert unavailable.conditions["question"]["kind"] == "unsupported"
    assert unavailable.stopped
    empty = _prepare("哪些武器能装飞鸟斩", allowed_entity_ids=frozenset())
    assert empty.stopped
    assert empty.conditions["question"]["kind"] == "partial"


def test_guide_must_not_use_game_facts_or_adjacent_navigation_links():
    link = SimpleNamespace(kind="related", source_id=BLADE, target_id=LETTER, evidence_id=BLADE)
    detail = SimpleNamespace(guide_links=lambda: [link])
    missing = _prepare("哪些武器自带岚", guide=True, detail=detail)
    assert missing.stopped
    assert missing.conditions["question"]["kind"] == "unsupported"
    link.kind = "fixed_skill"
    present = _prepare("哪些武器自带岚", guide=True, detail=detail)
    assert present.plan.request.allowed_entity_ids == {BLADE}
    assert present.conditions["question"]["kind"] == "partial"
    assert present.skills[BLADE][0].evidence_id == BLADE
    assert _prepare("哪些武器能装岚", guide=True, detail=detail).stopped


@pytest.mark.parametrize("query", [
    "百花斩能装在苍岩大剑上吗", "苍岩大剑能换成百花斩吗", "哪些武器自带百花斩",
    "战灰百花能装到苍岩大剑上吗", "哪些武器自带「暮色」", "苍岩大剑可以安装战灰：暮光吗",
    "苍岩大剑能用战灰：暮光吗", "苍岩大剑自带百花斩吗", "苍岩大剑自带的战技是百花吗",
    "Which weapons have Tornado by default?", "Can I put Ocean Glow on Azure Claymore?",
    "苍岩大剑的战技是百花斩吗", "哪些武器能用鲜血斩击",
    "Can Azure Claymore equip Sunfire?", "Can I apply Ash of War: Glass to Azure Claymore?",
])
@pytest.mark.parametrize("guide", [False, True])
def test_an_unresolved_skill_is_not_a_successful_lookup_of_the_weapon(query, guide):
    prepared = _prepare(query, guide=guide)
    assert prepared.stopped
    assert prepared.conditions["question"]["kind"] == ("unsupported" if guide else "clarify")
    assert prepared.skills is None
    assert not _prepare(query, guide=guide, ignored_conditions=("question",)).plan.skill


@pytest.mark.parametrize("query", [
    "苍岩大剑能装在左手吗", "哪些武器自带魔力伤害", "哪些武器自带出血积累",
    "苍岩大剑能装战灰吗", "苍岩大剑的默认战技是什么", "哪些武器自带火焰特效",
    "Which weapons have bleed by default?", "Which weapons have Fire Damage by default?",
    "How do I put an Ash of War on Azure Claymore?", "Can I equip Azure Claymore in my left hand?",
    "Can I put Azure Claymore on my back?", "Can I put my weapon on my back?",
    "Which weapons have low weight by default?", "Can I put fire on Azure Claymore?",
])
def test_unrelated_body_slots_damage_and_skill_details_are_not_missing_skill_names(query):
    assert _prepare(query).plan.skill is None


@pytest.mark.parametrize("query", [
    "苍岩大剑能换成飞旋吗", "苍岩大剑的战技能换成飞鸟斩吗", "苍岩大剑能安装飞旋吗",
    "飞旋能安装在苍岩大剑上吗", "Can I apply Bird's Leap to Azure Claymore?",
])
def test_replace_or_install_requests_use_the_same_known_slot(query):
    prepared = _prepare(query)
    assert prepared.conditions["question"]["kind"] == "compatible"
    assert set(prepared.skills) == {BLADE}


def test_generic_install_does_not_leave_part_of_the_verb_as_an_unknown_skill():
    assert _prepare("哪些武器可以安装战灰").conditions["question"]["kind"] == "swappable"

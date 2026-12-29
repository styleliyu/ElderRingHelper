from dataclasses import replace
from types import SimpleNamespace

import pytest

from elden_rag.application.search_projection import (
    description_matches, description_has_subject_support, description_coverage_scores, description_relation_matches,
    directional_place_lookup, hydration_failures,
)
from elden_rag.retrieval import FusedCandidate, QueryIntent, QueryPlanner, SearchRequest
from elden_rag.retrieval.folding import fold_candidates
from elden_rag.retrieval.mention import MentionResolver


def planner():
    return QueryPlanner(mention_resolver=MentionResolver(entities={
        "named": {"entity_id": "named", "name_zh": "逐光的纪念", "entity_type": "item"},
    }))


def test_directional_place_lookup_requires_one_linked_location_with_the_right_terrain():
    rows = {
        "shore": {"entity_type": "location", "name_zh": "望月湖（西岸）", "is_dlc": False},
        "valley": {"entity_type": "location", "name_zh": "静语谷（西侧）", "is_dlc": False},
        "distant": {"entity_type": "location", "name_zh": "云影湖（西岸）", "is_dlc": False},
        "east": {"entity_type": "location", "name_zh": "望月湖（东岸）", "is_dlc": False},
    }
    linked = ["shore", "valley", "east"]
    repository = SimpleNamespace(get_entities_many=lambda ids: {eid: rows[eid] for eid in ids},
        find_alias_matches=lambda name, limit: [{"entity_id": "region"}] if name == "白原" else [],
        enrichments_for_entity=lambda eid: [{"kind": "geography", "data": {"links": [
            {"relation": "contains", "entity_id": child} for child in linked
        ]}}] if eid == "region" else [])
    p = QueryPlanner(mention_resolver=MentionResolver(entities={
        "region": {"entity_id": "region", "name_zh": "白原", "entity_type": "location"},
    }))
    assert directional_place_lookup(p.plan("白原湖泊西侧"), repository) == ("shore", "望月湖（西岸）")
    for qualifier in ("毒", "有毒", "猩红腐败", "泥泞", "被腐败侵蚀的", "月"):
        assert directional_place_lookup(p.plan(f"白原{qualifier}湖泊西侧"), repository) is None
    assert directional_place_lookup(p.plan("白原雁鸣湖西侧"), repository) is None
    assert directional_place_lookup(p.plan("白原湖西侧有什么护符"), repository) is None
    linked.append("distant")
    assert directional_place_lookup(p.plan("白原湖泊西侧"), repository) is None


def test_directional_place_without_region_requires_location_evidence_for_the_landmark():
    names = (
        ("marsh", "望月沼泽", "Marsh of Moonrise"),
        ("south", "望月沼泽（南岸）", "Southern Moonrise Marsh Bank"),
        ("north", "望月沼泽（北岸）", "Northern Moonrise Marsh Bank"),
        ("other", "云影沼泽", "Marsh of Cloudshadow"),
        ("other-south", "云影沼泽（南岸）", "Southern Cloudshadow Marsh Bank"),
        ("short", "腐败湖", "Lake of Rot"),
    )
    rows = {
        eid: {"entity_id": eid, "name_zh": zh, "name_en": en, "entity_type": "location", "is_dlc": False}
        for eid, zh, en in names
    }
    chunks = [
        {"title": "Moonrise Marsh", "content_type": "location", "text": "Scarlet rot covers the marsh."},
        {"title": "Cloudshadow Marsh", "content_type": "dialogue", "text": "I once saw scarlet rot."},
        {"title": "Cloudshadow Marsh", "content_type": "location", "text": "A marsh with cypress trees."},
    ]
    for index, (chunk, owner) in enumerate(zip(chunks, ("marsh", "other", "other"))):
        chunk.update(build_id="p5", entity_ids=[owner], evidence_kind="original_text",
                     evidence_strength="direct", evidence_id=f"evidence:{index}")
    repository = SimpleNamespace(
        build_id="p5",
        iter_catalog_entities=lambda: iter(rows.values()),
        enrichments_for_entity=lambda eid: (),
        search_chunks_fts=lambda query, limit: chunks,
    )
    p = QueryPlanner(mention_resolver=MentionResolver(entities=rows))
    assert directional_place_lookup(p.plan("腐败湖沼南方水岸对应的地点记录"), repository) == ("south", "望月沼泽（南岸）")
    assert directional_place_lookup(p.plan("腐败的湖沼 南岸在哪里"), repository) == ("south", "望月沼泽（南岸）")
    assert directional_place_lookup(p.plan("腐败湿地北岸在哪"), repository) == ("north", "望月沼泽（北岸）")
    original = chunks[0].copy()
    for change in (
        {"entity_ids": []}, {"entity_ids": ["other"]}, {"entity_ids": ["marsh", "other"]},
        {"evidence_strength": "indirect"}, {"revoked": True}, {"build_id": "p4"},
        {"text": "A marsh without scarlet rot."},
    ):
        chunks[0] = {**original, **change}
        assert directional_place_lookup(p.plan("腐败湖沼南岸在哪"), repository) is None
    chunks[0] = original
    chunks[-1]["text"] = "Scarlet rot covers the marsh."
    assert directional_place_lookup(p.plan("腐败湖沼南岸在哪"), repository) is None


def test_only_unavailable_references_and_required_evidence_mark_hydration_as_failed():
    hydrated = SimpleNamespace(rejected={
        "irrelevant": "missing_or_invalid_evidence", "no_reference": "missing_or_invalid_evidence",
        "broken": "missing_or_invalid_evidence", "relationship": "missing_required_relation_evidence",
        "outside_scope": "entity_scope_mismatch",
    }, evidence_rows_by_id={})
    repository = SimpleNamespace(get_evidence_many=lambda ids: {"available": {"evidence_type": "chunk"}})
    candidates = tuple(SimpleNamespace(entity_id=key, evidence_ids=refs) for key, refs in (
        ("irrelevant", ("available",)), ("broken", ("missing",)), ("no_reference", ()),
    ))
    assert hydration_failures(repository, hydrated, candidates) == {
        "relationship": "missing_required_relation_evidence", "broken": "missing_referenced_evidence",
    }


def test_colloquial_landing_effects_keep_damage_and_death_distinct():
    p = planner()
    damage = p.plan("有没有从高处跳下来不掉血的护符")
    death = p.plan("有没有从再高的地方跳下来也不会死的护符")
    assert "免除落下伤害" in damage.request.query
    assert "防止落下死亡" in death.request.query
    assert not damage.diagnostics["query_conditions"]["issues"]
    assert not death.diagnostics["query_conditions"]["issues"]
    assert p.plan("要从高处跳下来不会死并且不会损耗装备耐久的护符").diagnostics["query_conditions"]["issues"]


@pytest.mark.parametrize("query, supporting, unrelated", [
    ("高处跳下来不掉血", "从高处落下时，能完全不受到损伤。", "减少坠落伤害。"),
    ("有没有落地后不会扣血的护符", "免疫跌落造成的伤害。", "从高处落下。能免疫火焰伤害。"),
    ("落地之后少掉点血的护符", "减少跌落伤害。", "落地时播放声音，减少火焰伤害。"),
    ("再高跳下来也不会死", "任何高度坠落都不会死亡。", "从普通高度坠落不会死亡。"),
    ("从再高的地方掉下来也不会摔死", "任何高度坠落都不会死亡。", "落地不受坠落伤害。"),
    ("有防摔死的吗", "防止坠落死亡。", "无法防止坠落死亡。"),
    ("有没有清除中毒的道具", "治愈中毒。", "解除猩红腐败，并提升中毒抗性。"),
    ("有没有能减轻受到的伤害的道具", "能提升物理减伤率。", "缓解冻伤量表的累积。"),
    ("提升火属性攻击力的祷告", "能提升物理攻击力与火属性攻击力。", "大幅提升火属性减伤率。"),
    ("有没有治愈猩红腐败的道具", "Removes scarlet rot.", "提升猩红腐败抗性。"),
    ("有没有解除猩红腐败的祷告", "减轻中毒、猩红腐败量表的累积，治愈上述异常状态。", "抵抗猩红腐败。治愈中毒。"),
    ("对手举盾的时候，打上去让他更费精力的护符是哪件", "当敌人防御，攻击时能增加对方消耗的精力。", "血量偏低时，能提升攻击力。"),
    ("有没有吃下去一阵子耐力回得更快的肉", "能暂时提升精力的恢复速度。浸泡过苦味药水的乌龟脖子肉。", "用于制作道具的其中一项材料。长而壮的乌龟脖子肉块。"),
])
def test_colloquial_effects_require_the_matching_outcome_in_owned_prose(query, supporting, unrelated):
    plan = planner().plan(query)
    assert plan.diagnostics["descriptive_context"]
    assert not plan.diagnostics["query_conditions"]["issues"]
    candidate = SimpleNamespace(entity_id="item", evidence_ids=("own",),
                                diagnostics={"channel_diagnostics": {"vector": [{"vector_rank": 1}]}})
    row = {"evidence_type": "chunk", "entity_ids": ["item"], "content_type": "item_description"}
    assert description_has_subject_support(plan, candidate, {"own": {**row, "text": supporting}})
    assert not description_has_subject_support(plan, candidate, {"own": {**row, "text": unrelated}})


def test_fictional_possessive_equipment_name_stays_on_literal_name_route_and_guard_classifier_sets_talisman():
    p = planner()
    fictional = p.plan("雪鸮远征军的战盔")
    assert not fictional.diagnostics["descriptive_context"]
    assert fictional.intent is QueryIntent.EXACT_ENTITY

    guard = p.plan("对手举盾的时候，打上去让他更费精力的护符是哪件")
    assert guard.diagnostics["descriptive_context"]
    assert guard.entity_types == ("talisman",)
    assert "增加防御敌人精力消耗" in guard.request.query

    meat = p.plan("有没有吃下去一阵子耐力回得更快的肉")
    assert meat.diagnostics["descriptive_context"]
    assert "提升精力恢复速度" in meat.request.query


def test_resource_effect_relative_clause_is_a_description_not_a_cost_filter():
    query = "旧城用来调配药剂，使用后能缓慢恢复专注值的发光薄片"
    plan = planner().plan(query)
    assert plan.intent is QueryIntent.ENTITY_DETAIL
    assert plan.diagnostics["descriptive_context"]
    assert plan.filters.values() == ()
    assert "structured" not in plan.channels
    for query in ("专注值消耗低于20的魔法", "重量小于5的武器"):
        parsed = planner().plan(query)
        assert parsed.diagnostics['query_conditions']['branches']
        assert parsed.filters.stat_min is None and parsed.filters.stat_max is None
    assert planner().plan("这个祷告的专注值消耗").intent is QueryIntent.STRUCTURED_FILTER
    explicit = planner().plan(SearchRequest(plan.original_query, filters={"stat_field": "fp_cost"}))
    assert explicit.filters.stat_field == "fp_cost"


def test_detail_cue_preserves_prose_and_known_name_lookup():
    plan = planner().plan("旧城附近叶片带着发光露水的材料叫什么")
    assert plan.intent is QueryIntent.ENTITY_DETAIL
    assert plan.diagnostics["descriptive_context"]
    assert plan.diagnostics["description_match_terms"]
    name = planner().plan("逐光的纪念")
    assert name.intent is QueryIntent.EXACT_ENTITY
    assert "description_match_terms" not in name.diagnostics


def test_numeric_effects_and_explicit_contrast_keep_description_context():
    plan = planner().plan("不是火属性伤害，而是65点圣属性伤害、持续45秒的右手武器附魔祷告")
    assert plan.intent is QueryIntent.ENTITY_DETAIL
    assert plan.filters.values() == ()
    assert "不是" not in plan.request.query and "火属性伤害" not in plan.request.query
    assert "65点圣属性伤害" in plan.request.query
    condition = planner().plan("重量小于5的武器，火属性").diagnostics['query_conditions']['branches'][0][0]
    assert condition['field'] == 'weight' and condition['operator'] == 'lt' and condition['value'] == 5
    assert planner().plan("能附魔一分钟的祷告").request.query == "能附魔60秒的祷告"
    assert planner().plan("能释放2分钟的祷告").request.query == "能释放120秒的祷告"


def test_requested_object_type_is_distinct_from_named_context():
    p = QueryPlanner(mention_resolver=MentionResolver(entities={
        "skill": {"entity_id": "skill", "name_zh": "雷鸣风暴", "entity_type": "skill"},
    }))
    assert p.plan("两手持鹰斧并能施放雷鸣风暴的战士傀儡是哪一种").entity_types == ("spirit_ash",)
    assert p.plan("给小弓用的架式战灰，能连续出箭").entity_types == ("ash_of_war",)


def test_description_ranking_counts_distinct_supported_prose_not_parameters_or_foreign_text():
    plan = SimpleNamespace(diagnostics={"description_match_terms": ("叶片", "露水", "旧城")})
    candidate = SimpleNamespace(entity_id="item", evidence_ids=("own", "duplicate", "other", "stat"))
    rows = {
        "own": {"evidence_type": "chunk", "entity_ids": ["item"], "content_type": "item_description", "text": "叶片沾着露水"},
        "duplicate": {"evidence_type": "chunk", "entity_ids": ["item"], "content_type": "item_description", "text": "叶片沾着露水"},
        "other": {"evidence_type": "chunk", "entity_ids": ["foreign"], "content_type": "item_description", "text": "旧城"},
        "stat": {"evidence_type": "stat", "entity_id": "item", "text": "旧城"},
    }
    assert description_matches(plan, candidate, rows) == 2


def test_semantic_paraphrase_can_use_owned_english_prose_without_chinese_overlap():
    plan = planner().plan('举盾挡攻击时更省精力的护符')
    candidate = SimpleNamespace(entity_id='item', evidence_ids=('own',), diagnostics={
        'channel_diagnostics': {'vector': [{'vector_rank': 1}]}})
    entity = {'name_zh': '守卫徽记', 'name_en': 'Guard Emblem'}
    rows = {'own': {'evidence_type': 'chunk', 'entity_ids': ['item'], 'content_type': 'item_description',
                    'title': 'Guard Emblem', 'text': 'Guard Emblem\n\nBoosts guarding ability.'}}
    assert description_has_subject_support(plan, candidate, rows, entity=entity)
    rows['own']['title'] = 'Unrelated item'
    assert not description_has_subject_support(plan, candidate, rows, entity=entity)


def test_attacking_a_blocking_enemy_is_not_reducing_own_blocking_cost():
    plan = planner().plan('举盾挡攻击时更省精力的护符')
    candidate = SimpleNamespace(entity_id='item', evidence_ids=('own',), diagnostics={
        'channel_diagnostics': {'vector': [{'vector_rank': 1}]}})
    rows = {'own': {'evidence_type': 'chunk', 'entity_ids': ['item'], 'text': '能提升对于防御敌人的精力伤害'}}
    assert not description_has_subject_support(plan, candidate, rows)


def test_distinctive_description_clues_outrank_shared_colour_and_contextual_dialogue():
    plan = planner().plan('用来替王族衣装改尺寸的银色针')
    candidates = tuple(SimpleNamespace(entity_id=eid, evidence_ids=(eid,)) for eid in ('needle', 'spell', 'speaker'))
    rows = {
        'needle': {'evidence_type': 'chunk', 'entity_ids': ['needle'], 'content_type': 'item_description',
                   'text': '以白银制成的缝衣针，能修改王族服装。'},
        'spell': {'evidence_type': 'chunk', 'entity_ids': ['spell'], 'content_type': 'item_description',
                  'text': '王族传承的祷告，施放银色光芒。'},
        'speaker': {'evidence_type': 'chunk', 'entity_ids': ['speaker'], 'content_type': 'dialogue',
                    'text': '您带来替王族衣装改尺寸的银色针了吗？'},
    }
    scores = description_coverage_scores(plan, candidates, rows, entities={})
    assert scores['needle'] > scores['spell']
    # Dialogue remains evidence about its speaker, without becoming the object.
    assert scores['speaker'] > 0
    assert scores['needle'] > scores['speaker']


def test_description_coverage_does_not_pool_separate_passages_or_count_foreign_evidence():
    plan = SimpleNamespace(diagnostics={'description_match_terms': ('蓝光', '红光')})
    candidates = tuple(SimpleNamespace(entity_id=eid, evidence_ids=evidence) for eid,evidence in
                       (('together', ('both',)), ('apart', ('blue', 'red', 'foreign'))))
    rows = {key: {'evidence_type':'chunk', 'entity_ids':[owner], 'text':text} for key,owner,text in
            (('both','together','同时发出蓝光和红光'),('blue','apart','只发出蓝光'),
             ('red','apart','只发出红光'),('foreign','other','同时发出蓝光和红光'))}
    scores = description_coverage_scores(plan, candidates, rows, entities={})
    assert scores['together'] > scores['apart']
    duplicate = SimpleNamespace(entity_id='copy', evidence_ids=('both',))
    rows['both']['entity_ids'].append('copy')
    repeated = description_coverage_scores(plan, (*candidates, duplicate), rows, entities={})
    assert repeated['together'] == scores['together']
    assert repeated['apart'] == scores['apart']


def test_help_request_direction_and_conditional_rewards_are_not_interchangeable():
    candidate = SimpleNamespace(entity_id='tool', evidence_ids=('own',))
    def relation(query, text):
        rows = {'own': {'evidence_type':'chunk','entity_ids':['tool'],'text':text}}
        return description_relation_matches(planner().plan(query),candidate,rows)
    query = '响应其他人的求救，接受召唤的工具'
    assert relation(query, '收到其他世界的召唤请求时，能回应要求，接受召唤。')
    assert not relation(query, '在自己遇袭时发出请求，召唤其他世界的帮手。')
    query = '吃下后暂时让打倒敌人获得的卢恩变多的道具'
    assert relation(query, '一定时间内，增加打倒敌人后获得的卢恩。')
    assert not relation(query, '打倒人物时恢复血量，此物为入侵后获得的大卢恩幻影。')


def test_described_weapon_uses_admitted_primary_but_explicit_form_and_numeric_search_remain_specific():
    base = FusedCandidate(entity_id="base", build_id="test", score=.1, channels=("bm25",),
                          matched_fields=("text",), evidence_ids=("base-caption",))
    heavy = replace(base, entity_id="heavy", score=.2, evidence_ids=("heavy-caption",),
                    features=replace(base.features, normalized_score=.2))
    entities = {
        "base": {"entity_id": "base", "entity_type": "weapon", "identity_id": "weapon-id", "identity_primary": True,
                 "form_id": "affinity:standard", "name_zh": "基底锤"},
        "heavy": {"entity_id": "heavy", "entity_type": "weapon", "identity_id": "weapon-id", "identity_primary": False,
                  "form_id": "affinity:heavy", "name_zh": "厚重基底锤"},
    }
    result = fold_candidates((heavy, base), entities, prefer_primary_affinities=True)
    assert result.groups[0].entity_id == "base"
    assert result.groups[0].representative.evidence_ids == ("base-caption",)
    assert fold_candidates((heavy, base), entities).groups[0].entity_id == "heavy"
    explicit = fold_candidates((heavy, base), entities, prefer_primary_affinities=True, form_anchor_ids=("heavy",))
    assert explicit.groups[0].entity_id == "heavy"
    assert fold_candidates((heavy,), entities, prefer_primary_affinities=True).groups[0].entity_id == "heavy"

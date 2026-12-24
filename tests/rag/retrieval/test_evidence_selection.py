"""Independent fixtures for evidence selection and contextual query planning."""
from dataclasses import replace
from types import SimpleNamespace

from elden_rag.retrieval import EvidenceHydrator, FusedCandidate, QueryIntent, QueryPlanner, SearchRequest
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.application.search_projection import (
    description_has_subject_support, is_credible_name_correction, is_fuzzy_name_match,
)


def _planner():
    return QueryPlanner(mention_resolver=MentionResolver(entities={
        "boss": {"entity_id": "boss", "name_zh": "腐败魔法之塔", "entity_type": "boss"},
        "place": {"entity_id": "place", "name_zh": "腐败魔法之塔", "entity_type": "location"},
        "goods": {"entity_id": "goods", "name_zh": "旅者的铃珠", "entity_type": "goods"},
    }))


def test_known_names_do_not_become_damage_filters_or_location_claims():
    plan = _planner().plan("腐败魔法之塔")
    assert plan.intent is QueryIntent.EXACT_ENTITY
    assert plan.filters.values() == ()
    assert plan.entity_types == ()
    assert plan.keywords == ("腐败魔法之塔",)
    # Both identities remain visible; this is no resolution by guessed type.
    assert plan.mention_matches[0]["kind"] == "ambiguous"
    assert plan.entity_anchor_ids == ()


def test_category_only_evidence_cannot_confirm_a_described_unknown_object():
    plan = _planner().plan("并不存在的糖果咖啡战灰")
    candidate = FusedCandidate(entity_id="goods", build_id="test", score=1, channels=("bm25",),
                               matched_fields=("text",), evidence_ids=("owned",))
    rows = {"owned": {"evidence_type": "chunk", "entity_ids": ["goods"], "text": "能赋予武器战技的战灰"}}
    assert not description_has_subject_support(plan, candidate, rows)
    rows["owned"]["text"] = "糖果咖啡战灰的来源说明"
    assert description_has_subject_support(plan, candidate, rows)
    rows["owned"]["entity_ids"] = ["another"]
    assert not description_has_subject_support(plan, candidate, rows)


def test_subject_support_accepts_effect_text_and_keeps_known_name_contract():
    plan = _planner().plan("消耗专注值释放扇形冲击的碎片是什么")
    candidate = FusedCandidate(entity_id="goods", build_id="test", score=1, channels=("bm25",),
                               matched_fields=("text",), evidence_ids=("owned",))
    rows = {"owned": {"evidence_type": "chunk", "entity_ids": ["goods"], "text": "消耗专注值引发扇形重力冲击波。"}}
    assert description_has_subject_support(plan, candidate, rows)
    assert description_has_subject_support(_planner().plan("旅者的铃珠"), candidate, {})


def test_only_complete_bounded_alias_corrections_are_credible_suggestions():
    config = SimpleNamespace(enabled=True, min_similarity=.66, max_edit_distance=2)
    metadata = {"hit_channel": "fuzzy", "edit_distance": 1, "similarity": .8, "fuzzy_candidate_truncated": False}
    candidate = FusedCandidate(entity_id="goods", build_id="test", score=1, channels=("exact",),
        matched_fields=("name_zh",), evidence_ids=(), diagnostics={"channel_diagnostics": {"exact": metadata}})
    assert is_fuzzy_name_match(candidate) and is_credible_name_correction(candidate, config)
    for invalid in ({"similarity": .2}, {"similarity": float("nan")}, {"edit_distance": 3},
                    {"edit_distance": 0}, {"fuzzy_candidate_truncated": True}, {"similarity": None}):
        changed = replace(candidate, diagnostics={"channel_diagnostics": {"exact": {**metadata, **invalid}}})
        assert not is_credible_name_correction(changed, config)
    literal = replace(candidate, diagnostics={"channel_diagnostics": {"exact": [metadata, {"hit_channel": "exact"}]}})
    assert not is_fuzzy_name_match(literal)
    lexical = replace(candidate, diagnostics={"channel_diagnostics": {"bm25": {"hit_channel": "bm25"}}})
    assert not is_credible_name_correction(lexical, config)
    malformed = replace(candidate, diagnostics={"channel_diagnostics": {"exact": None}})
    assert not is_credible_name_correction(malformed, config)


def test_a_shared_action_or_partial_noun_is_not_enough_for_a_longer_description():
    candidate = FusedCandidate(entity_id="goods", build_id="test", score=1, channels=("bm25",),
                               matched_fields=("text",), evidence_ids=("owned",))
    rows = {"owned": {"evidence_type": "chunk", "entity_ids": ["goods"], "text": "能召唤灵魂的骨灰。"}}
    assert not description_has_subject_support(_planner().plan("能召唤钟表机器的骨灰"), candidate, rows)
    rows["owned"]["text"] = "降低体重的棉花。"
    assert _planner().plan("星辰棉花糖的祷告").intent is QueryIntent.EXACT_ENTITY
    assert not description_has_subject_support(_planner().plan("带着星辰棉花糖的祷告"), candidate, rows)
    rows["owned"]["text"] = "隐身魔法。"
    assert description_has_subject_support(_planner().plan("会隐身的魔法"), candidate, rows)


def test_asking_for_a_type_does_not_filter_the_answer_to_a_type_word():
    for query in ("腐败魔法之塔是人物还是首领，分类依据是什么", "腐败魔法之塔属于哪一类？"):
        plan = _planner().plan(query)
        assert plan.intent is QueryIntent.ENTITY_DETAIL
        assert plan.filters.values() == ()
        assert plan.entity_types == ()
        assert plan.keywords == ("腐败魔法之塔",)
    explicit = _planner().plan(SearchRequest(query, entity_types=("character",), filters={"stat_field": "weight"}))
    assert explicit.entity_types == ("character",)
    assert explicit.filters.stat_field == "weight"
    assert explicit.intent is QueryIntent.STRUCTURED_FILTER


def test_named_acquisition_with_possessive_name_and_trailing_question_is_not_a_description():
    plan = _planner().plan("旅者的铃珠有哪些获取来源，条件确认了吗")
    assert plan.intent is QueryIntent.ACQUISITION
    assert plan.diagnostics["descriptive_context"] is False


def test_known_name_keeps_configured_ambiguity_and_type_lists_keep_filters():
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        "r": {"entity_id": "r", "name_zh": "拉塔恩", "entity_type": "boss"},
        "area": {"entity_id": "area", "name_zh": "试炼营地", "entity_type": "location"},
    }))
    assert planner.plan("拉塔恩").intent is QueryIntent.AMBIGUOUS
    listed = planner.plan("试炼营地有哪些类型的武器")
    assert listed.diagnostics["classification_question"] is False
    assert listed.entity_types == ("weapon",)
    assert listed.filters.subtype == "weapon"


class _Repository:
    public_only = False

    def __init__(self):
        self.rows = {}
        for eid, text, title, owner in (
            ("a-summary", "短提示", "旅者的铃珠", "goods"),
            ("z-caption", "身披青纱的旅者留下的铃珠，记录着远方旧城的商队。", "旅者的铃珠", "goods"),
            ("b-name", "Bell", "Bell", "goods"),
            ("foreign", "身披青纱的旅者", "旅者的铃珠", "foreign"),
            ("unrelated", "旅者偶然提过铃珠", "另一物品", "goods"),
        ):
            self.rows[eid] = {
                "evidence_type": "chunk", "evidence_id": eid, "chunk_id": "chunk:" + eid,
                "title": title, "text": text, "entity_ids": [owner],
                "content_type": "item_description", "sources": [{"source_id": "local"}],
                "publicly_releasable": False,
            }

    def get_entity(self, eid):
        return {"entity_id": eid, "name_zh": "旅者的铃珠", "name_en": "Bell", "is_dlc": False}

    def chunks_for_entity(self, eid, *, limit):
        return tuple(self.rows.values())

    def get_evidence(self, eid):
        return self.rows.get(eid)


def test_hydration_keeps_caption_and_supplier_order_without_foreign_or_incidental_text():
    repository = _Repository()
    candidate = FusedCandidate(entity_id="goods", build_id="test", score=1, channels=("bm25",),
                               matched_fields=("text",), evidence_ids=("foreign", "unrelated", "z-caption"))
    hydrator = EvidenceHydrator(repository)
    result = hydrator.hydrate(_planner().plan("身披青纱的旅者留下的铃珠资料"), (candidate,))
    assert result.candidates[0].evidence_ids == ("z-caption", "a-summary", "b-name")
    # Invalid rows cannot make an otherwise unsupported candidate pass.
    repository.rows = {"foreign": repository.rows["foreign"]}
    fresh = EvidenceHydrator(repository).hydrate(_planner().plan("资料"), (candidate,))
    assert fresh.candidates == ()
    assert fresh.rejected == {"goods": "missing_or_invalid_evidence"}


def test_hydration_does_not_reuse_evidence_selection_for_a_different_candidate():
    repository = _Repository()
    candidate = FusedCandidate(entity_id="goods", build_id="test", score=1, channels=("bm25",),
                               matched_fields=("text",), evidence_ids=("z-caption", "a-summary"))
    hydrator = EvidenceHydrator(repository)
    plan = _planner().plan("资料")
    assert hydrator.hydrate(plan, (candidate,)).candidates[0].evidence_ids[0] == "z-caption"
    other = replace(candidate, evidence_ids=("a-summary", "z-caption"))
    assert hydrator.hydrate(plan, (other,)).candidates[0].evidence_ids[0] == "a-summary"


def test_query_relevant_supplement_beats_name_rows_and_cache_is_query_specific():
    repository = _Repository()
    repository.rows["second-caption"] = {
        **repository.rows["z-caption"], "evidence_id": "second-caption",
        "chunk_id": "chunk:second-caption", "text": "可以交给商队来扩充交易货品。",
    }
    candidate = FusedCandidate(entity_id="goods", build_id="test", score=1, channels=("bm25",),
                               matched_fields=("text",), evidence_ids=("a-summary",))
    hydrator = EvidenceHydrator(repository)
    first = hydrator.hydrate(_planner().plan("青纱旅者与远方旧城的商队资料"), (candidate,))
    assert first.candidates[0].evidence_ids[0] == "z-caption"
    second = hydrator.hydrate(_planner().plan("扩充交易货品的资料"), (candidate,))
    assert second.candidates[0].evidence_ids[0] == "second-caption"


def test_repository_mention_resolution_loads_derived_forms_once_and_preserves_suffixes():
    class Repository:
        calls = 0

        def find_alias_mentions(self, query):
            return ()

        def non_primary_form_entities(self):
            self.calls += 1
            return ({"entity_id": "witch", "name_zh": "魔女赛莉亚", "identity_id": "witch-id",
                     "form_id": "witch-form", "identity_primary": False},)

    repository = Repository()
    resolver = MentionResolver(repository)
    first = resolver.resolve("名字是赛莉亚的形态")
    assert first.form_anchor_ids == ("witch",)
    assert resolver.resolve("无关问题").mentions == ()
    assert resolver.resolve("名字是赛莉亚的形态") == first
    assert repository.calls == 1


def test_description_rewrites_resources_without_changing_names_or_numeric_filter_queries():
    planner = _planner()
    description = planner.plan("让自己睡着但同时慢慢回蓝的道具是什么")
    assert "催眠" in description.request.query and "缓慢恢复专注值" in description.request.query
    assert planner.plan("处决成功后提高攻击力十五个百分点并维持二十秒的护符").intent is QueryIntent.ENTITY_DETAIL
    assert planner.plan("重量小于5的武器").intent is QueryIntent.STRUCTURED_FILTER
    assert planner.plan("旅者的铃珠").request.query == "旅者的铃珠"


def test_summon_description_cannot_borrow_only_a_shared_condition():
    plan = _planner().plan("在血量全满时召唤未知机器的护符是什么")
    candidate = SimpleNamespace(entity_id="talisman", evidence_ids=("caption",))
    evidence = {"caption": {"evidence_type": "chunk", "entity_ids": ["talisman"],
                            "text": "血量全满时提升攻击力。"}}
    assert not description_has_subject_support(plan, candidate, evidence)

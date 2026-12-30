from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.application import SearchService
from elden_rag.application.acquisition_search import (
    DESCRIPTION_ACQUISITION_FIELD,
    DescriptionAcquisition,
    attach_description_acquisition,
)
from elden_rag.domain.search import ResultGroup, ResultView, SearchResponse
from elden_rag.interfaces.player_search import PlayerSearchResponse
from elden_rag.interfaces.public_read import ReleasedSearchResponse
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.base import Candidate
from elden_rag.retrieval.evidence_hydrator import EvidenceContract
from elden_rag.retrieval.hybrid import HybridConfig, HybridEngine
from elden_rag.retrieval.pagination import CursorMismatch
from elden_rag.storage import ReadOnlyRepository


QUERY = "增加精力上限的金色琉璃强化护符在哪里能拿到"
ACQUISITION_QUERY = "大幅提升精力上限的金色琉璃强化饰品应去哪里取得"
FIXTURE = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"


def _sample(number, *, build="rag", suffix="＋１", effect="能大幅提升精力的上限", design="镶有金色琉璃的链坠。"):
    owner = f"er:accessory:{number}"
    name = f"示例链坠{number}{suffix}"
    entity = dict(
        entity_id=owner, game_id=f"Accessory:{number}", build_id=build, entity_type="talisman",
        name_zh=name, name_en=f"Pendant {number}", description=f"{effect}\n\n{design}",
        verification_status="verified_by_game_id", is_dlc=0,
    )
    chunk = dict(
        evidence_id=f"text:{number}", chunk_id=f"chunk:{number}", entity_ids=[owner, "er:npc:1"],
        build_id=build, title=name, text=f"{name}\n\n{entity['description']}", content_type="item_description",
        evidence_type="chunk", evidence_kind="original_text", evidence_strength="direct", publicly_releasable=False,
        sources=[dict(dataset="elden-ring-msg", revision="a" * 40, record_ids=[str(number)],
                      table="AccessoryName.fmg+AccessoryInfo.fmg+AccessoryCaption.fmg")],
    )
    ref = dict(kind="fact", license="test", usage_restrictions="local", game_version="1.17.1")
    path = dict(
        acquisition_id=f"er-ap:123:45:{owner}", entity_id=owner, build_id=build, acquisition_type="pickup",
        source_record_id="123", local_param_row_id="45", verification_status="verified_item_id_with_derived_region",
        region="Coast", location=f"Coast :: Pendant {number} - Hidden test spot",
        source_refs=[dict(ref, source_id="local_regulation", revision="sha256:" + "b" * 64),
                     dict(ref, source_id="er_archipelago_locations", revision="c" * 40)],
    )
    return entity, chunk, path


class Page:
    def __init__(self, *samples, query=QUERY, build="rag", sha="d" * 64):
        self.entities = {e["entity_id"]: e for e, _, _ in samples}
        self.chunks = {c["evidence_id"]: c for _, c, _ in samples}
        self.search_paths = {r["entity_id"]: [r] for _, _, r in samples}
        self.detail_paths = {eid: [dict(deepcopy(paths[0]), build_id="detail")]
                             for eid, paths in self.search_paths.items()}
        self.display = {eid: dict(e, build_id="detail") for eid, e in self.entities.items()}
        self.repository = SimpleNamespace(
            build_id=build, public_only=False, manifest={"database_sha256": sha},
            acquisitions_for_entities=Mock(return_value=self.search_paths),
        )
        self.detail = SimpleNamespace(
            build_id="detail", public_only=False,
            manifest={"rag_baseline": {"build_id": build, "database_sha256": sha},
                      "options": {"detail_game_version": "1.17.1"}},
            get_entities_many=Mock(return_value=self.display), acquisitions_for_entities=Mock(return_value=self.detail_paths),
        )
        self.request = SearchRequest(query)
        service = SearchService(self.repository, defer_retrieval=True)
        self.rows = []
        for entity, chunk, _ in samples:
            eid = entity["entity_id"]
            hit = service._project_evidence(chunk["evidence_id"], row=chunk, entity_id=eid)
            self.rows.append(ResultView(
                entity_id=eid, entity_type="talisman", display_name=entity["name_zh"], group_id=eid, score=1,
                channels=["bm25"], hit_channels=["bm25"], matched_fields=["entity_link", "text"], reasons=[],
                evidence=[hit], source_refs=hit.source_refs.copy(), preview=service._result_preview(entity, [hit], self.chunks),
                variants=[{"entity_id": eid}],
            ))
        self.response = SearchResponse(
            build_id=build, request={"query": self.request.query}, status="ok", total=len(samples), group_totals={},
            groups=[ResultGroup(name="talisman", total=len(samples), results=self.rows)], weak_results=[], weak_total=0,
            query_plan={"intent": "entity_detail"}, query_conditions={"description": self.request.query},
            effective_scope="all", requested_scope="all", scope_capability={},
        )

    def attach(self, *, dataset="eldenring", **options):
        attach_description_acquisition(
            self.response, replace(self.request, **options), self.repository, self.detail,
            self.entities, self.chunks, dataset=dataset,
        )
        return [row.entity_id for row in self.rows if DESCRIPTION_ACQUISITION_FIELD in row.matched_fields]


def test_only_strong_owners_with_both_clues_are_read_in_batches_and_public_projections_stay_identical():
    page = Page(_sample(11, suffix=""), _sample(12), _sample(13, suffix="＋２"),
                _sample(14, effect="能提升攻击力"), _sample(15, design="镶有银色琉璃的链坠。"), _sample(16))
    page.response.weak_results = [page.response.groups[0].results.pop()]
    before = [schema.model_validate(page.response, from_attributes=True).model_dump()
              for schema in (PlayerSearchResponse, ReleasedSearchResponse)]
    owners = ["er:accessory:12", "er:accessory:13"]
    assert page.attach() == owners
    assert page.attach() == owners
    for source in (page.repository, page.detail):
        source.acquisitions_for_entities.assert_called_once_with(owners)
    for row in page.rows:
        if row.entity_id not in owners:
            assert len(row.evidence) == 1
            continue
        chunk, route = row.evidence
        assert chunk.evidence_type == "chunk" and route.evidence_type == "acquisition"
        assert route.entity_id == row.entity_id and route.evidence_id.endswith(":" + row.entity_id)
        assert route.publicly_releasable is False
        assert route.structured_fact["acquisition_id"] == route.evidence_id
        assert route.source_refs and all(ref in row.source_refs for ref in route.source_refs)
    assert before == [schema.model_validate(page.response, from_attributes=True).model_dump()
                      for schema in (PlayerSearchResponse, ReleasedSearchResponse)]


@pytest.mark.parametrize(("query", "effect", "design"), [
    ("请问提升跳跃攻击威力的银叶形护符在哪拿到？", "能强化跳跃攻击", "以银叶与飞鸟的形象制成的护符。"),
    ("能在满血时提升攻击力的星形护符去哪里取得", "血量全满时，能提升攻击力", "参考星的模样制成的护符。"),
    ("想让精力回得更快，风车外形的护符应到什么地点寻找", "能提升精力恢复速度", "参考风车的模样制成的护符。"),
    ("大幅提高生命值上限的金色琉璃升级饰品怎样获得", "能大幅提升血量的上限", "镶有金色琉璃的链坠。"),
])
def test_generic_effect_and_depiction_must_agree_with_one_description(query, effect, design):
    page = Page(_sample(17, effect=effect, design=design), _sample(18, effect=effect, design="旧物。" + design),
                _sample(19, effect="能降低魔力消耗", design=design), query=query)
    page.response.query_plan["intent"] = "acquisition"
    target = DescriptionAcquisition.parse(page.response, SearchRequest(page.response.request["query"]))
    assert isinstance(target, DescriptionAcquisition)
    assert [eid for eid, member in page.display.items()
            if target.matches(member["name_zh"], member["description"])] == ["er:accessory:17"]
    assert page.attach() == ["er:accessory:17"]


def test_description_acquisition_rechecks_original_filters_when_only_the_query_is_reconstructed():
    page = Page(_sample(20))
    page.response.request["filters"] = {"acquisition_type": "merchant"}
    assert DescriptionAcquisition.parse(page.response, SearchRequest(QUERY)) is None


@pytest.mark.parametrize(("motif", "depiction"), [
    ("乌龟", "参考猎人追逐乌龟的模样制成的护符。"),
    ("乌龟", "以战士手持乌龟的形象制成的护符。"),
    ("乌龟", "参考海鸟吞下的乌龟的模样制成的护符。"),
    ("乌龟", "另一个例子，参考乌龟的模样制成的护符。"),
    ("乌龟", "以乌龟与渔夫争斗的故事制成的护符。"),
    ("乌龟", "参考乌龟与猎人的传说制成的护符。"),
    ("水晶", "以水晶制成的护符。"),
    ("飞鸟", "参考飞鸟或花朵的模样制成的护符。"),
    ("星", "参考海星的模样制成的护符。"),
    ("车", "以风车的形象制成的护符。"),
    ("飞鸟", "参考商人饲养飞鸟的形象制成的护符。"),
    ("单头绿乌龟", "参考双头绿乌龟的模样制成的护符。"),
    ("双头绿乌龟", "参考绿乌龟的模样制成的护符。"),
    ("红乌龟", "参考双头绿乌龟的模样制成的护符。"),
    ("绿乌龟", "参考红绿乌龟的模样制成的护符。"),
])
def test_shape_must_be_the_depicted_subject_not_a_suffix_or_an_incidental_object(motif, depiction):
    page = Page(_sample(41, effect="能提升精力的恢复速度", design=depiction),
                query=f"提升精力恢复速度的{motif}形护符在哪拿到")
    assert not page.attach()
    page.repository.acquisitions_for_entities.assert_not_called()
    page.detail.acquisitions_for_entities.assert_not_called()


@pytest.mark.parametrize(("question", "expected"), [
    ("提升观察力的龟形护符怎么获得", []),
    ("提升观察力的金龟形护符怎么获得", []),
    ("提升防御强度的士形护符怎么获得", []),
    ("提升防御强度的盾形护符怎么获得", []),
    ("强化跳跃攻击的手形护符怎么获得", []),
    ("强化跳跃攻击的爪形护符怎么获得", []),
    ("提升观察力的搬运工形护符怎么获得", []),
    ("提升观察力的粪金龟外形护符怎么获得", ["er:accessory:51"]),
    ("提升防御强度的大盾形护符怎么获得", ["er:accessory:52"]),
    ("提升防御强度的骑士形护符怎么获得", ["er:accessory:52"]),
    ("提升防御强度的流浪骑士形护符怎么获得", ["er:accessory:55"]),
    ("强化跳跃攻击的钩爪形护符怎么获得", ["er:accessory:53"]),
    ("强化跳跃攻击的杀手形护符怎么获得", ["er:accessory:53"]),
])
def test_only_complete_nouns_in_the_depiction_can_authorize_location_lookup(question, expected):
    page = Page(
        _sample(51, effect="能提升观察力", design="珍宝、首饰的搬运工──\n以粪金龟的形象制成的护符。"),
        _sample(52, effect="能提升防御强度", design="以大盾与骑士的形象制成的护符。"),
        _sample(53, effect="能强化跳跃攻击", design="以钩爪与杀手的形象制成的护符。"),
        _sample(54, effect="能提升防御强度", design="以粪金龟的形象制成的护符。"),
        _sample(55, effect="能提升防御强度", design="以长矛与流浪骑士的形象制成的护符。"),
        query=question,
    )
    assert page.attach() == expected
    for source in (page.repository, page.detail):
        if expected:
            source.acquisitions_for_entities.assert_called_once_with(expected)
        else:
            source.acquisitions_for_entities.assert_not_called()


@pytest.mark.parametrize(("motif", "design"), [
    ("飞鸟", "参考三翼蓝飞鸟的模样制成的护符。"),
    ("剑", "古老的典礼──\n参考用于典礼中的剑制成的护符。"),
    ("爪子", "以钩爪与猎人的形象制成的护符。"),
])
def test_direct_shape_allows_descriptive_modifiers_and_explicit_designs(motif, design):
    page = Page(_sample(42, effect="能提升精力的恢复速度", design=design),
                query=f"提升精力恢复速度的{motif}形护符在哪拿到")
    assert page.attach() == ["er:accessory:42"]


@pytest.mark.parametrize(("scope", "expected"), [
    ("all", ["er:accessory:44"]), ("dlc", ["er:accessory:44"]), ("base", []),
])
def test_a_more_specific_depiction_only_supports_its_own_verified_location(scope, expected):
    ordinary = _sample(43, suffix="", effect="能提升精力的恢复速度", design="参考绿乌龟的模样制成的护符。")
    ordinary[2]["verification_status"] = "pending_region"
    other = _sample(44, suffix="", effect="能大幅提升精力的恢复速度", design="参考双头绿乌龟的模样制成的护符。")
    other[0]["is_dlc"] = 1
    page = Page(ordinary, other, query="提升精力恢复速度的乌龟外形护符在哪里取得")
    before = page.rows[0].model_dump()
    assert page.attach(content_scope=scope) == expected
    owners = [entity["entity_id"] for entity in (ordinary[0], other[0])
              if scope == "all" or bool(entity["is_dlc"]) == (scope == "dlc")]
    for source in (page.repository, page.detail):
        source.acquisitions_for_entities.assert_called_once_with(owners)
    assert page.rows[0].model_dump() == before
    if expected:
        hit = page.rows[1].evidence[-1]
        assert hit.entity_id == page.rows[1].entity_id and hit.evidence_id == other[2]["acquisition_id"]
        assert hit.structured_fact["location"] == other[2]["location"]


def test_fronted_question_accepts_only_the_matching_item_type_condition():
    page = Page(_sample(19), query="请问在哪拿到提升精力上限的金色琉璃护符？")
    page.response.query_conditions.update(entity_types=["weapon"], applied=[{"id": "type"}])
    assert not page.attach()
    page.response.query_conditions.update(entity_types=["talisman"], applied=[{"id": "type"}, {"id": "route:method"}])
    assert not page.attach()
    page.response.query_conditions.update(applied=[{"id": "type"}])
    assert page.attach() == ["er:accessory:19"]


@pytest.mark.parametrize("ending", [
    "在哪", "在何处", "在哪里拿", "在哪儿拿", "在哪拿", "怎么拿", "如何得到",
    "怎么得到", "获取方法", "的获取位置", "获得地点", "的获得方式",
])
def test_short_acquisition_questions_bind_only_the_described_variant(ending):
    page = Page(_sample(19), _sample(20, suffix=""), query=f"请问提升精力上限的金色琉璃强化护符{ending}？")
    assert page.attach() == ["er:accessory:19"]


@pytest.mark.parametrize(("asked", "actual"), [
    ("大幅提升精力恢复速度", "能提升精力恢复速度"),
    ("暂时提升精力恢复速度", "能提升精力恢复速度"),
    ("提升精力恢复速度", "能暂时提升精力恢复速度"),
    ("提升精力恢复速度", "不能提升精力恢复速度"),
    ("大幅提升精力上限", "能更大幅提升精力的上限"),
    ("提升攻击力", "血量全满时，能提升攻击力"),
    ("在满血时提升攻击力", "血量低于一半时，能提升攻击力"),
])
def test_effect_rewriting_cannot_erase_strength_duration_or_trigger(asked, actual):
    page = Page(_sample(20, effect=actual), query=f"{asked}的金色琉璃护符在哪里取得")
    assert not page.attach()
    page.repository.acquisitions_for_entities.assert_not_called()


@pytest.mark.parametrize("query", [
    "增加精力上限的金色琉璃强化护符是什么", "增加精力上限的护符在哪拿到", "增加精力上限的金色琉璃武器在哪里取得",
    "增加精力上限的金色琉璃护符的强化材料在哪里取得", "增加精力上限的金色琉璃护符在宁姆格福哪里拿到",
    "不增加精力上限的金色琉璃护符在哪里取得", "增加精力上限的金色琉璃护符不打首领如何获得",
    "不问获取地点，只看增加精力上限的金色琉璃护符属性", "增加精力上限的金色琉璃护符在哪里购买",
    "增加精力上限的金色琉璃护符＋２在哪里能拿到", "更大幅增加精力上限的金色琉璃护符在哪里取得",
    "增加精力上限和攻击力的金色琉璃护符在哪里取得", "增加精力上限的金色琉璃护符在哪里取得或怎么配装",
    "在哪拿到增加精力上限的金色琉璃护符的战技", "在哪拿到增加精力上限的金色琉璃护符在哪里取得",
    "增加精力上限的金色琉璃护符和盾牌在哪", "增加精力上限的金色琉璃护符在哪拿或怎么拿",
    "不增加精力上限的金色琉璃护符在哪拿", "增加精力上限的金色琉璃护符在盖利德怎么得到",
])
def test_unproven_intent_or_qualifiers_never_trigger_lookups(query):
    page = Page(_sample(21), query=query)
    assert not page.attach()
    page.repository.acquisitions_for_entities.assert_not_called()
    page.detail.get_entities_many.assert_not_called()


@pytest.mark.parametrize("options", [
    {"filters": {"region": "Caelid"}}, {"catalog_acquisition_types": ("merchant",)},
    {"catalog_regions": ("Limgrave",)}, {"entity_types": ("weapon",)}, {"content_scope": "dlc"},
    {"allowed_entity_ids": frozenset()}, {"ignored_conditions": ("route:method",)}, {"stat_context": "pvp"},
    {"dataset": "mod"}, {"automatic_conditions": False}, {"allow_local_descriptions": False},
])
def test_manual_conditions_and_other_mounts_do_not_fall_back_to_description(options):
    page = Page(_sample(22))
    assert not page.attach(**options)
    page.repository.acquisitions_for_entities.assert_not_called()


@pytest.mark.parametrize("reason", [
    "public", "public_detail", "stale_baseline", "hash", "other_member", "other_chunk", "wrong_title", "borrowed_text",
    "source", "source_owner", "secondary", "configuration", "fuzzy", "anchor", "issue", "route", "missing",
    "unsupported", "unverified", "stale_display", "stale_chunk", "overlay", "detail_version", "dataset",
    "wrong_variant", "revoked_chunk", "withdrawn_display", "unavailable_entity", "foreign_manifest", "public_manifest",
    "changed_description", "manual_filter", "wrong_type", "identity_anchor",
])
def test_no_cross_member_or_untrusted_description_can_authorize_a_route(reason):
    page = Page(_sample(23))
    row = page.rows[0]
    entity = page.entities[row.entity_id]
    hit = row.evidence[0]
    chunk = page.chunks[hit.evidence_id]
    actions = {
        "public": lambda: setattr(page.repository, "public_only", True),
        "public_detail": lambda: setattr(page.detail, "public_only", True),
        "stale_baseline": lambda: page.detail.manifest["rag_baseline"].update(build_id="stale"),
        "hash": lambda: page.detail.manifest["rag_baseline"].update(database_sha256="other"),
        "other_member": lambda: setattr(hit, "entity_id", "er:accessory:24"),
        "other_chunk": lambda: chunk.update(entity_ids=["er:accessory:24"]),
        "wrong_title": lambda: chunk.update(title="另一枚链坠"),
        "borrowed_text": lambda: setattr(hit, "text", "同名条目的说明"),
        "source": lambda: hit.source_refs.clear(),
        "source_owner": lambda: hit.source_refs[0].update(record_ids=["24"]),
        "secondary": lambda: setattr(hit, "strength", "indirect"),
        "configuration": lambda: row.matching_configurations.append({"entity_id": row.entity_id}),
        "fuzzy": lambda: row.hit_channels.append("fuzzy"),
        "anchor": lambda: page.response.query_plan.update(entity_anchor_ids=["er:accessory:24"]),
        "issue": lambda: page.response.query_conditions.update(issues=["ambiguous"]),
        "route": lambda: page.response.query_conditions.update(route={"method": "merchant"}),
        "missing": lambda: row.evidence.clear(),
        "unsupported": lambda: chunk.update(content_type="dialogue"),
        "unverified": lambda: entity.update(verification_status="unverified"),
        "stale_display": lambda: page.display[row.entity_id].update(build_id="old"),
        "stale_chunk": lambda: chunk.update(build_id="old"),
        "overlay": lambda: page.detail.manifest.update(overlay_base={"build_id": "base"}),
        "detail_version": lambda: page.detail.manifest["options"].update(detail_game_version="old"),
        "dataset": lambda: page.response.query_plan.update(diagnostics={"dataset_id": "another"}),
        "wrong_variant": lambda: row.variants[0].update(entity_id="er:accessory:24"),
        "revoked_chunk": lambda: chunk.update(revoked=True),
        "withdrawn_display": lambda: page.display[row.entity_id].update(withdrawn=True),
        "unavailable_entity": lambda: entity.update(availability="unavailable"),
        "foreign_manifest": lambda: page.detail.manifest["rag_baseline"].update(manifest_sha256="other"),
        "public_manifest": lambda: page.repository.manifest.update(public_only=True),
        "changed_description": lambda: page.display[row.entity_id].update(description="其他效果"),
        "manual_filter": lambda: page.response.request.update(filters={"acquisition_type": "merchant"}),
        "wrong_type": lambda: page.response.request.update(entity_types=["weapon"]),
        "identity_anchor": lambda: page.response.query_plan.update(identity_anchor_ids=["er:identity:other"]),
    }
    actions[reason]()
    assert not page.attach()
    page.repository.acquisitions_for_entities.assert_not_called()


@pytest.mark.parametrize("change", [
    {"entity_id": "er:accessory:26"}, {"member_id": "er:accessory:26"}, {"build_id": "old"}, {"acquisition_id": "other"},
    {"acquisition_type": "unknown"}, {"acquisition_type": "merchant"}, {"region": None}, {"location": None},
    {"location": "Coast :: Pendant 26 - Wrong item"}, {"location": "Coast :: Pendant 25 - Different location"},
    {"location": "ItemLotParam_map"}, {"availability": "unavailable"}, {"source_refs": []},
    {"verification_status": "pending_region"}, {"withdrawn": True}, {"revoked": True}, {"reviewed": False},
    {"source_entity_id": "er:npc:1"}, {"prerequisites": ["other quest"]},
])
def test_both_editions_must_attest_the_same_available_route(change):
    page = Page(_sample(25))
    page.detail_paths[page.rows[0].entity_id][0].update(change)
    assert not page.attach()
    assert len(page.rows[0].evidence) == 1


@pytest.mark.parametrize("change", [
    {"source_id": "guide"}, {"kind": "opinion"}, {"revision": ""}, {"revision": "unknown"}, {"reviewed": False},
    {"game_version": "other"}, {"uses": ["public"]}, {"withdrawn": True},
])
def test_matching_but_unreliable_fact_sources_do_not_authorize_a_route(change):
    page = Page(_sample(25))
    for source in (page.search_paths, page.detail_paths):
        source[page.rows[0].entity_id][0]["source_refs"][0].update(change)
    assert not page.attach()


@pytest.mark.parametrize("problem", ["wrong_product", "placeholder", "no_place_source", "duplicate", "stale_revision"])
def test_agreement_on_a_placeholder_or_another_product_is_insufficient(problem):
    page = Page(_sample(26))
    eid = page.rows[0].entity_id
    for paths in (page.search_paths, page.detail_paths):
        record = paths[eid][0]
        if problem == "wrong_product":
            record["location"] = "Coast :: Pendant 27 - Wrong item"
        elif problem == "placeholder":
            record["location"] = "Coast :: Pendant 26 - unknown"
        elif problem == "no_place_source":
            record["source_refs"].pop()
        elif problem == "duplicate":
            paths[eid].append(deepcopy(record))
        elif paths is page.detail_paths:
            record["source_refs"][1]["revision"] = "f" * 40
    assert not page.attach()


def test_an_existing_acquisition_is_neither_duplicated_nor_promoted_to_a_descriptive_match():
    page = Page(_sample(27))
    row = page.rows[0]
    route = page.search_paths[row.entity_id][0]
    service = SearchService(page.repository, defer_retrieval=True)
    row.evidence.append(service._project_evidence(
        route["acquisition_id"], entity_id=row.entity_id, row=dict(route, evidence_type="acquisition"),
    ))
    before = page.response.model_dump()
    assert not page.attach() and before == page.response.model_dump()
    page.repository.acquisitions_for_entities.assert_not_called()


def test_unavailable_detail_batch_keeps_every_original_result_and_its_description():
    page = Page(_sample(28), _sample(29))
    page.detail.acquisitions_for_entities.side_effect = OSError("closed")
    before = page.response.model_dump()
    assert not page.attach()
    assert page.response.model_dump() == before


def test_retained_pages_read_only_visible_owners_and_preserve_order_and_contract(monkeypatch):
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        samples = [_sample(i, build=repo.build_id) for i in (31, 32, 33)]
        page = Page(*samples, build=repo.build_id, sha=repo.manifest["database_sha256"])
        # Use the fixture for the lexical planner only. The two serving editions are independent in-memory records.
        lexical = SearchService(repo)
        page.repository.get_entities_many = lambda ids: {eid: page.entities[eid] for eid in ids}
        page.repository.get_evidence_many = lambda ids: {key: page.chunks[key] for key in ids}
        page.repository.find_alias_matches = lambda *args, **kwargs: ()
        service = SearchService(page.repository, quest_projection_repository=page.detail, defer_retrieval=True)
        service.planner = lexical.planner
        service.retrievers = lexical.retrievers
        candidates = tuple(Candidate(
            e["entity_id"], "bm25", ("entity_link", "text"), 10 - i, (chunk["evidence_id"],), repo.build_id,
        ) for i, (e, chunk, _) in enumerate(samples))
        monkeypatch.setattr(service.retrievers["bm25"], "retrieve", lambda *args, **kwargs: candidates)
        request = SearchRequest(QUERY, limit_per_group=1, retain_results=True, include_configuration_sources=False)
        restricted = service.search(request, evidence_contract=EvidenceContract("entity_detail", ("description",)))
        assert all(len(row.evidence) == 1 for group in restricted.groups for row in group.results)
        page.repository.acquisitions_for_entities.assert_not_called()
        first = service.search(request)
        assert first.next_cursor and first.total == restricted.total == 3
        assert first.ordered_result_ids == restricted.ordered_result_ids
        second = service.search(replace(request, cursor=first.next_cursor))
        assert second.next_cursor
        page.detail_paths["er:accessory:33"].clear()
        third = service.search(replace(request, cursor=second.next_cursor))
        assert not third.next_cursor
        for i, response in enumerate((first, second, third)):
            row = response.groups[0].results[0]
            assert row.entity_id == candidates[i].entity_id
            assert (DESCRIPTION_ACQUISITION_FIELD in row.matched_fields) == (i != 2)
        assert [c.args[0] for c in page.detail.acquisitions_for_entities.call_args_list] == [
            [candidate.entity_id] for candidate in candidates
        ]


@pytest.fixture
def hybrid_page(monkeypatch):
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        samples = [_sample(i, build=repo.build_id) for i in range(61, 67)]
        samples[4] = _sample(65, build=repo.build_id, effect="能大幅提升攻击力")
        page = Page(*samples, build=repo.build_id, sha=repo.manifest["database_sha256"], query=ACQUISITION_QUERY)
        page.request = replace(page.request, limit_per_group=2, retain_results=True, include_configuration_sources=False)
        page.records = {**page.chunks, **{
            path["acquisition_id"]: dict(deepcopy(path), evidence_type="acquisition") for _, _, path in samples
        }}
        page.repository.get_entities_many = lambda ids: {eid: page.entities[eid] for eid in ids}
        page.repository.get_evidence_many = Mock(side_effect=lambda ids: {
            key: page.records[key] for key in ids if key in page.records
        })
        page.repository.find_alias_matches = lambda *args, **kwargs: ()
        page.repository.chunks_for_evidence = Mock(side_effect=lambda ids, **kwargs: {
            entity["entity_id"]: [{k: v for k, v in chunk.items() if k != "evidence_type"}]
            for entity, chunk, _ in samples if entity["entity_id"] in ids
        })
        page.repository.acquisitions_for_entities = Mock(side_effect=lambda ids: {
            eid: page.search_paths[eid] for eid in ids
        })
        config = HybridConfig.from_toml(Path(__file__).resolve().parents[3] / "config/rag/hybrid-serving.toml")
        page.service = SearchService(
            page.repository, quest_projection_repository=page.detail, defer_retrieval=True,
            hybrid_engine=HybridEngine(replace(config, enabled=True, evidence_hydration=True)),
            vector_retriever=SimpleNamespace(retrieve=lambda *args, **kwargs: ()),
        )
        lexical = SearchService(repo)
        page.service.planner = lexical.planner
        page.service.retrievers = lexical.retrievers
        # The last candidate has a valid acquisition and matching entity metadata,
        # but its description was never part of this search.
        candidates = tuple(Candidate(
            entity["entity_id"], "bm25", ("entity_link", "text"), 10 - i,
            (chunk["evidence_id"],) if i != 5 else (), repo.build_id,
        ) for i, (entity, chunk, _) in enumerate(samples))
        monkeypatch.setattr(page.service.retrievers["bm25"], "retrieve", lambda *args, **kwargs: candidates)
        yield page


@pytest.mark.parametrize("reuse", [True, False])
def test_hybrid_only_restores_original_text_for_verified_visible_members_in_batches(hybrid_page, reuse):
    page = hybrid_page
    page.service.reuse_hydrated_evidence = reuse
    explicit = page.service.search(page.request, evidence_contract=EvidenceContract("acquisition", ("acquisition",)))
    assert all(not r.preview and len(r.evidence) == 1 for r in explicit.groups[0].results)
    page.detail.acquisitions_for_entities.assert_not_called()
    page.repository.chunks_for_evidence.assert_not_called()
    first = page.service.search(page.request)
    assert first.next_cursor and first.total == explicit.total == 6
    assert first.ordered_result_ids == explicit.ordered_result_ids
    assert first.query_plan["diagnostics"]["evidence_hydration"]["contract"]["evidence_types"] == ["acquisition"]

    def projection(response, schema):
        scoped = response.model_copy(update={"effective_scope": "all", "requested_scope": "all", "scope_capability": {}})
        return schema.model_validate(scoped, from_attributes=True).model_dump(exclude={"next_cursor"})

    for schema in (PlayerSearchResponse, ReleasedSearchResponse):
        assert projection(first, schema) == projection(explicit, schema)
    assert page.repository.chunks_for_evidence.call_count == (0 if reuse else 1)
    second = page.service.search(replace(page.request, cursor=first.next_cursor))
    assert second.next_cursor
    third = page.service.search(replace(page.request, cursor=second.next_cursor))
    assert not third.next_cursor
    assert first.ordered_result_ids + second.ordered_result_ids + third.ordered_result_ids == list(page.entities)
    for response in (first, second):
        for row in response.groups[0].results:
            route, text = row.evidence
            assert route.evidence_type == "acquisition" and text.evidence_type == "chunk"
            assert text.entity_id == row.entity_id == route.entity_id
            assert route.evidence_id == page.search_paths[row.entity_id][0]["acquisition_id"]
            assert text.publicly_releasable is False and text.strength == "direct"
            assert row.preview.kind == "description" and row.preview.evidence_ids == [text.evidence_id]
            assert row.matched_fields.count(DESCRIPTION_ACQUISITION_FIELD) == 1
            assert row.source_refs == route.source_refs + text.source_refs
            assert row.same_name_hint is None
    for row in third.groups[0].results:
        assert len(row.evidence) == 1 and row.evidence[0].evidence_type == "acquisition"
        assert row.preview is None and DESCRIPTION_ACQUISITION_FIELD not in row.matched_fields
    batches = [first.ordered_result_ids, second.ordered_result_ids]
    assert [c.args[0] for c in page.detail.acquisitions_for_entities.call_args_list] == batches
    assert [c.args[0] for c in page.repository.acquisitions_for_entities.call_args_list if c.args[0]][-2:] == batches
    reads = page.repository.chunks_for_evidence.call_args_list
    assert [c.args[0] for c in reads] == [*batches[int(reuse):], ["er:accessory:66"]]
    assert all(c.kwargs["content_types"] == {"item_description"} for c in reads)


@pytest.mark.parametrize("retained", [False, True])
@pytest.mark.parametrize("reason", [
    "stale_chunk", "wrong_owner", "wrong_record", "wrong_title", "other_body", "secondary", "missing_source",
    "revoked", "unseen_id", "not_original", "wrong_version", "missing_id", "pending_region", "wrong_edition",
    "changed_display", "missing_detail", "missing_search", "other_route", "route_changed", "no_route_sources",
    "conflicting_owner", "conflicting_member", "conflicting_scope", "foreign_source", "invalid_source",
])
def test_hybrid_rechecks_each_independent_source_before_exposing_any_new_text(hybrid_page, retained, reason):
    page = hybrid_page
    request = page.request
    if retained:
        request = replace(request, cursor=page.service.search(request).next_cursor)
    number = 63 if retained else 61
    eid = f"er:accessory:{number}"
    chunk = page.chunks[f"text:{number}"]
    search = page.search_paths[eid][0]
    mounted = page.detail_paths[eid][0]
    projected = page.records[search["acquisition_id"]]

    def replace_route():
        for path in (search, mounted):
            path.update(source_record_id="999", acquisition_id=f"er-ap:999:45:{eid}")

    changes = {
        "stale_chunk": lambda: chunk.update(build_id="old"),
        "wrong_owner": lambda: chunk.update(entity_ids=["er:accessory:67"]),
        "conflicting_owner": lambda: chunk.update(entity_id="er:accessory:67"),
        "conflicting_member": lambda: chunk.update(member_id="er:accessory:67"),
        "conflicting_scope": lambda: chunk.update(is_dlc=1),
        "foreign_source": lambda: chunk["sources"][0].update(game_version="other"),
        "invalid_source": lambda: chunk.update(sources=[None]),
        "wrong_record": lambda: chunk["sources"][0].update(record_ids=["67"]),
        "wrong_title": lambda: chunk.update(title="另一枚护符"),
        "other_body": lambda: chunk.update(text="无关的转述\n" + chunk["text"]),
        "secondary": lambda: chunk.update(evidence_strength="indirect"),
        "missing_source": lambda: chunk.update(sources=[]),
        "revoked": lambda: chunk.update(revoked=True),
        "unseen_id": lambda: chunk.update(evidence_id="new"),
        "not_original": lambda: chunk.update(evidence_kind="inference"),
        "wrong_version": lambda: chunk.update(game_version="other"),
        "missing_id": lambda: chunk.update(chunk_id=None),
        "pending_region": lambda: mounted.update(verification_status="pending_region"),
        "wrong_edition": lambda: projected.update(build_id="old"),
        "changed_display": lambda: page.display[eid].update(description="已变更"),
        "missing_detail": lambda: page.detail_paths[eid].clear(),
        "missing_search": lambda: page.search_paths[eid].clear(),
        "other_route": replace_route,
        "route_changed": lambda: projected.update(location=projected["location"] + " changed"),
        "no_route_sources": lambda: projected["source_refs"].pop(),
    }
    # Change backing records after the hydrator has already admitted the route.
    if not retained:
        page.service.search(request, evidence_contract=EvidenceContract("acquisition", ("acquisition",)))
    changes[reason]()
    response = page.service.search(request)
    row, sibling = response.groups[0].results
    assert row.entity_id == eid and len(row.evidence) == 1
    assert not row.preview and row.evidence[0].evidence_type == "acquisition"
    assert row.source_refs == row.evidence[0].source_refs and DESCRIPTION_ACQUISITION_FIELD not in row.matched_fields
    assert sibling.preview and DESCRIPTION_ACQUISITION_FIELD in sibling.matched_fields


@pytest.mark.parametrize("retained", [False, True])
@pytest.mark.parametrize("reuse", [False, True])
def test_wrong_edition_uses_only_the_current_paired_route_without_text(hybrid_page, retained, reuse):
    page = hybrid_page
    page.service.reuse_hydrated_evidence = reuse
    first = page.service.search(page.request)
    request = replace(page.request, cursor=first.next_cursor) if retained else page.request
    eid = "er:accessory:63" if retained else "er:accessory:61"
    route = page.search_paths[eid][0]
    projected = page.records[route["acquisition_id"]]
    projected.update(build_id="previous", location="Obsolete location", text="Obsolete text")
    before = deepcopy(projected)
    route["location"] += " updated"
    page.detail_paths[eid][0]["location"] = route["location"]
    answer = page.service.search(request)
    row, sibling = answer.groups[0].results
    assert answer.total == first.total and answer.next_cursor and answer.ordered_result_ids[0] == eid
    hit, = row.evidence
    assert hit.evidence_type == "acquisition" and hit.evidence_id == route["acquisition_id"]
    assert hit.structured_fact["location"] == route["location"]
    assert hit.source_refs == row.source_refs == route["source_refs"] and hit.publicly_releasable is False
    assert hit.text is None and row.preview is None and DESCRIPTION_ACQUISITION_FIELD not in row.matched_fields
    assert "Obsolete" not in answer.model_dump_json() and projected == before
    assert sibling.preview and DESCRIPTION_ACQUISITION_FIELD in sibling.matched_fields
    assert page.service.evidence_hydrator.repository is page.repository


def test_wrong_edition_route_admitted_without_text_stays_route_only_on_its_retained_page(hybrid_page):
    page = hybrid_page
    eid = "er:accessory:63"
    projected = page.records[page.search_paths[eid][0]["acquisition_id"]]
    projected["build_id"] = "old"
    first = page.service.search(page.request)
    projected["build_id"] = page.repository.build_id
    second = page.service.search(replace(page.request, cursor=first.next_cursor))
    row, sibling = second.groups[0].results
    assert row.entity_id == eid and row.preview is None and len(row.evidence) == 1
    assert row.evidence[0].evidence_type == "acquisition" and sibling.preview
    assert DESCRIPTION_ACQUISITION_FIELD not in row.matched_fields


@pytest.mark.parametrize("retained", [False, True])
@pytest.mark.parametrize("failure", [
    "projected_revoked", "projected_source", "wrong_member", "rag_missing", "detail_missing", "duplicate",
    "different_route", "different_source", "different_member", "detail_withdrawn", "rag_withdrawn",
    "baseline", "other_build", "denied_during_read", "read_error", "payload", "different_key",
])
def test_wrong_edition_without_independent_current_proof_still_fails_closed(hybrid_page, retained, failure):
    page = hybrid_page
    first = page.service.search(page.request)
    request = replace(page.request, cursor=first.next_cursor) if retained else page.request
    eid = "er:accessory:63" if retained else "er:accessory:61"
    rag, detail = page.search_paths[eid][0], page.detail_paths[eid][0]
    projected = page.records[rag["acquisition_id"]]
    projected.update(build_id="old")

    def deny(ids):
        page.detail.manifest["options"]["revoked"] = True
        return page.detail_paths

    if failure == "projected_revoked":
        projected["revoked"] = True
    elif failure == "projected_source":
        projected["source_refs"][0]["withdrawn"] = True
    elif failure == "wrong_member":
        projected["member_id"] = "er:accessory:66"
    elif failure == "rag_missing":
        page.search_paths[eid].clear()
    elif failure == "detail_missing":
        page.detail_paths[eid].clear()
    elif failure == "duplicate":
        page.detail_paths[eid].append(deepcopy(detail))
    elif failure == "different_route":
        detail["location"] += " changed"
    elif failure == "different_source":
        detail["source_refs"][1]["revision"] = "f" * 40
    elif failure == "different_member":
        page.display[eid]["game_id"] = "Accessory:66"
    elif failure == "detail_withdrawn":
        detail["withdrawn"] = True
    elif failure == "rag_withdrawn":
        rag["source_refs"][0]["revoked"] = True
    elif failure == "baseline":
        page.detail.manifest["rag_baseline"]["database_sha256"] = "f" * 64
    elif failure == "other_build":
        rag["build_id"] = "old"
    elif failure == "payload":
        detail["payload"] = {"withdrawn": True}
    elif failure == "different_key":
        rag["evidence_id"] = "unrelated"
    elif failure == "denied_during_read":
        page.detail.acquisitions_for_entities.side_effect = deny
    else:
        page.detail.acquisitions_for_entities.side_effect = OSError("unavailable")

    if retained:
        with pytest.raises(CursorMismatch):
            page.service.search(request)
    else:
        result = page.service.search(request)
        assert eid not in result.ordered_result_ids and eid not in result._strong_entity_ids


def test_retained_description_read_failure_leaves_original_routes_unmodified(hybrid_page):
    page = hybrid_page
    first = page.service.search(page.request)
    page.repository.chunks_for_evidence.side_effect = OSError("unavailable")
    second = page.service.search(replace(page.request, cursor=first.next_cursor))
    for row in second.groups[0].results:
        assert len(row.evidence) == 1 and row.evidence[0].evidence_type == "acquisition"
        assert row.preview is None and DESCRIPTION_ACQUISITION_FIELD not in row.matched_fields
    page.detail.acquisitions_for_entities.assert_called_once_with(first.ordered_result_ids)

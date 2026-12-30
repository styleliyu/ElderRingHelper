"""A mixed title and effect query must never combine facts from two articles."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from elden_rag.application import SearchService
from elden_rag.retrieval import Candidate, QueryPlanner, SearchRequest
from elden_rag.retrieval.pagination import CursorMismatch


class Channel:
    fuzzy_config = None

    def __init__(self, *candidates):
        self.items = candidates

    def retrieve(self, request, *args, **kwargs):
        return tuple(c for c in self.items if request.allowed_entity_ids is None or c.entity_id in request.allowed_entity_ids)

    def entity_metadata(self, key):
        return None


def _service(kind, clue, effect, mutation=None):
    rows, chunks = {}, {}
    for eid, name, body in (
        ("broad", "风铃", f"曾与{clue}一同失落。能够提升{effect}。"),
        ("own", clue + "碎片", f"能够提升{effect}。"),
        ("peer", clue + "吊坠", "记录先人的记忆。"),
    ):
        rows[eid] = dict(entity_id=eid, name_zh=name, entity_type=kind, is_dlc=0, build_id="fixture",
                         game_id="part:" + eid, verification_status="verified_by_game_id", description=body,
                         source_refs=[{"source_id": "game", "revision": "a"}])
        chunks[eid] = dict(evidence_id=eid, evidence_type="chunk", chunk_id="ch:" + eid, title=name,
                           text=name + "\n" + body, content_type="item_description", entity_ids=[eid],
                           build_id="fixture", sources=[{"source_id": "game", "revision": "a"}])
    if mutation:
        mutation(rows["own"])
    repo = SimpleNamespace(
        build_id="fixture", public_only=False, manifest={"active_build_id": "fixture"},
        get_entities_many=lambda ids: {k: rows[k] for k in ids}, get_entity=rows.get,
        get_evidence_many=lambda ids: {k: chunks[k] for k in ids}, find_alias_matches=lambda *a, **k: (),
    )
    service = SearchService(repo, defer_retrieval=True)
    service.planner = QueryPlanner()
    service.retrievers = {
        "exact": Channel(), "structured": Channel(),
        "bm25": Channel(*(Candidate(
            entity_id=k, build_id="fixture", channel="bm25", raw_score=score, matched_fields=("text",),
            reasons=("词语出现",), evidence_ids=(k,), diagnostics={"entity_type": kind},
        ) for k, score in (("broad", 100.0), ("peer", 40.0), ("own", 1.0)))),
    }
    return service


@pytest.mark.parametrize(("kind", "label", "clue", "effect"), [
    ("talisman", "护符", "月露", "强韧度"), ("sorcery", "魔法", "长夜", "隐匿效果"),
    ("weapon", "武器", "青锋", "攻击速度"), ("shield", "盾牌", "苍云", "防御强度"),
])
@pytest.mark.parametrize("pattern", ["{clue} {effect} {label}", "{label} {effect} {clue}", "{clue} {effect}"])
def test_title_and_effect_on_same_verified_member_beat_an_incidental_mention(kind, label, clue, effect, pattern):
    query = pattern.format(label=label, clue=clue, effect=effect)
    with _service(kind, clue, effect) as service:
        request = SearchRequest(query, limit_per_group=1)
        first = service.search(request)
        assert first.ordered_result_ids == ["own"] and first.total == 3
        assert first.groups[0].results[0].evidence[0].entity_id == "own"
        second = service.search(replace(request, cursor=first.next_cursor))
        assert second.ordered_result_ids == ["broad"]
        service.serving_dataset_id = "another"
        with pytest.raises(CursorMismatch):
            service.search(replace(request, cursor=first.next_cursor))


@pytest.mark.parametrize("change", [
    {"description": "不会提升攻击速度。"}, {"description": "只能提升防御。"},
    {"verification_status": "unverified"}, {"game_id": None}, {"source_refs": []},
    {"name_zh": "青丝"}, {"description": "无法提升攻击速度。"},
])
def test_title_alone_or_disputed_effect_does_not_promote_a_card(change):
    with _service("weapon", "青锋", "攻击速度", lambda row: row.update(change)) as service:
        result = service.search(SearchRequest("青锋 攻击速度 武器"))
        assert result.ordered_result_ids[0] == "broad"

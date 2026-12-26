"""Guard query-local work sharing, passage ownership and effect normalization."""
from concurrent.futures import ThreadPoolExecutor
import json
import re
from threading import Barrier
from types import SimpleNamespace
from unicodedata import normalize

import pytest

from elden_rag.application.search_projection import description_has_subject_support, prepare_guide_query
from elden_rag.application.search_service import SearchService
from elden_rag.retrieval import EvidenceHydrator, FusedCandidate
from elden_rag.retrieval import condition_language as language
from elden_rag.retrieval import evidence_hydrator as hydration
from elden_rag.retrieval.guide_evidence import GuideRequirements
from elden_rag.retrieval.guide_text import english_clues


pytestmark = pytest.mark.synthetic_contract


def test_effect_preselection_preserves_negation_and_original_rule_priority():
    previous = re.compile("|".join(
        f"(?P<{label}>{language._ACTIVE}(?:{'|'.join(patterns)}))"
        for label, patterns in language._EFFECT_RULES.items()
    ), re.I)
    phrases = [
        "摔下去一点都不掉血", "跌落时不掉血", "坠落零损伤", "掉下来少扣一点血", "着地少掉血",
        "跳下去活下来", "落地能保命", "摔不死", "防止摔死", "任何高度落下时不会死",
        "免疫落下伤害", "解除毒素异常", "清除自身的猩红腐败", "消除腐败状态", "解毒",
        "降低受到的损伤", "所受的伤害降低", "加快耐力恢复", "精力回得更快",
        "对防御敌人增加体力消耗", "当敌人防御攻击时增加精力消耗",
        "negates fall damage", "Lessens Fall Damage", "prevents death from falling", "prevent fatal falls",
        "cures poisoning", "Removes Scarlet Rot", "reduces incoming damage", "lessen all damage taken",
        "temporarily raises stamina recovery speed",
        "enhances stamina-reducing attacks against guarding blockers",
        "Enhances jump attacks and charged attacks. 提升魔法威力和祷告威力。",
        "Boosts skill damage and cures poison. 不会解除中毒，但可以消除腐败状态。",
        "免疫摔落伤害和跌落损伤；will not reduce fall damage or cure poison.",
    ]
    seen = set()
    for phrase in phrases:
        for prefix in ("", "不", "不会", "无法", "并非", "不能", "cannot ", "NOT "):
            passage = prefix + phrase
            text = language.normalize_combat_effects(passage)
            text = re.sub(language._ANY_HEIGHT + rf"(?=\s*{language._FALL})", "任何高度", text)
            seen.update(match.lastgroup for match in previous.finditer(text))
            expected = previous.sub(lambda match: match.lastgroup, text)
            assert language.normalize_effect_text(passage) == expected
    assert seen == language._EFFECT_RULES.keys()


def _plan(query: str):
    return SimpleNamespace(
        original_query=query, entity_anchor_ids=(), identity_anchor_ids=(),
        diagnostics={"guide_description": True, "guide_english_clues": english_clues(query),
                     "description_match_terms": ("弯刀", "吸血", "重击")},
    )


def test_one_parse_per_concurrent_query_with_private_qualifiers(monkeypatch):
    parsed = []
    parse = GuideRequirements.parse

    def observed(query):
        parsed.append(query)
        return parse(query)

    monkeypatch.setattr(GuideRequirements, "parse", staticmethod(observed))
    start = Barrier(2)
    passages = {
        "first": "The silver bell costs 12 FP.",
        "second": "The silver bell costs 14 FP.",
        "foreign": "The silver bell costs 12 FP.",
        "other": "使用弯刀的强攻击可以吸取生命。",
    }
    rows = {
        key: dict(evidence_type="chunk", text=value, entity_ids=["wrong" if key == "foreign" else key])
        for key, value in passages.items()
    }

    def accepted(query):
        plan = _plan(query)
        subject = prepare_guide_query(plan)
        start.wait(timeout=10)
        return [key for key in rows if description_has_subject_support(
            plan, SimpleNamespace(entity_id=key, evidence_ids=(key,), diagnostics={}), rows, guide_query=subject,
        )]

    queries = ("Which silver bell costs 12 FP?", "Which silver bell costs 14 FP?",
               "哪些弯刀重击可以吸血？", "Which silver bell costs 20 FP?")
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(accepted, queries)) == [["first"], ["second"], ["other"], []]
    assert sorted(parsed) == sorted(normalize("NFKC", query).casefold() for query in queries)


class Repository:
    public_only = False
    build_id = "local"

    def __init__(self, title):
        self.title = title
        self.requests = []

    def get_entities_many(self, ids):
        self.requests.append(tuple(ids))
        return {eid: {"entity_id": eid, "name_en": self.title, "is_dlc": False} for eid in ids}

    def chunks_for_entity(self, eid, *, limit):
        return (self.get_evidence("chunk:" + eid),)

    def get_evidence(self, key):
        eid = key.removeprefix("chunk:")
        return {
            "evidence_type": "chunk", "evidence_id": key, "chunk_id": key, "title": self.title,
            "text": "Evidence on the record", "entity_ids": ["other" if eid == "foreign" else eid],
            "content_type": "item_description", "sources": [{"source_id": "local"}],
            "publicly_releasable": False,
        }


def _service(title):
    service = object.__new__(SearchService)
    service.repository = Repository(title)
    service.evidence_hydrator = EvidenceHydrator(service.repository)
    return service


def _hydrate(service):
    candidates = tuple(FusedCandidate(
        entity_id=eid, build_id="local", score=1, channels=("bm25",), matched_fields=("text",),
        evidence_ids=("chunk:" + eid,),
    ) for eid in ("a", "b", "foreign"))
    return service.evidence_hydrator.hydrate(
        SimpleNamespace(normalized_query="candidate text", content_scope="all"), candidates,
        contract=hydration.EvidenceContract("entity_detail", ("description",)),
    )


def test_reuse_accepted_entities_only_in_their_originating_repository(monkeypatch):
    calls = []
    tokenizer = hydration._EVIDENCE_TOKENIZER

    def query_terms(query):
        calls.append(query)
        return tokenizer.query_terms(query)

    monkeypatch.setattr(hydration, "_EVIDENCE_TOKENIZER", SimpleNamespace(query_terms=query_terms))
    first, second = _service("first private name"), _service("second private name")
    result = _hydrate(first)
    assert calls == ["candidate text"]
    assert first.repository.requests == [("a", "b", "foreign")]
    assert result.rejected_entity_ids == ("foreign",)
    rows = first._candidate_entities(("b", "a"), result)
    assert tuple(rows) == ("b", "a") and rows["a"]["name_en"] == first.repository.title
    assert first.repository.requests == [("a", "b", "foreign")]
    with pytest.raises(TypeError):
        rows["a"]["name_en"] = "wrong"
    assert first.repository.title not in json.dumps(result.as_dict())
    assert first.repository.title not in repr(result)
    assert "foreign" not in first.evidence_hydrator.entity_rows(result)
    first._candidate_entities(("sibling", "a"), result)
    assert first.repository.requests[-1] == ("sibling",)
    assert second._candidate_entities(("a",), result)["a"]["name_en"] == second.repository.title
    assert second.repository.requests == [("a",)]
    assert first._candidate_entities((), result) == {}


def test_concurrent_calls_use_distinct_immutable_hydration_snapshots():
    service = _service("same library")
    barrier = Barrier(2)

    def lookup(_):
        barrier.wait(timeout=10)
        result = _hydrate(service)
        return service._candidate_entities(("a", "b"), result)

    with ThreadPoolExecutor(max_workers=2) as pool:
        one, two = pool.map(lookup, (0, 1))
    assert one == two and one["a"] is not two["a"]
    assert service.repository.requests == [("a", "b", "foreign")] * 2

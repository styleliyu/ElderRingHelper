from __future__ import annotations

from dataclasses import replace

import pytest

from elden_rag.application.guide_smithing import smithing_guide
from elden_rag.application.mod_fact_lookup import ModFactLookup
from elden_rag.domain.mod_items import GuideSmithing
from elden_rag.retrieval.base import SearchRequest

from .test_guide_smithing import DATASET, MATERIAL, SOMBER, items as items
from .test_replacement_lookup import EFFECT, RING, SUBJECT, card


def _lookup(dataset, items, schedule=None):
    return ModFactLookup(
        dataset=dataset, items=items, names={eid: "条目" for eid in items},
        english={eid: "Card" for eid in items}, links=(), aliases={}, smithing=schedule,
    )


def test_smithing_questions_follow_the_verified_schedule_only(items):
    table = GuideSmithing.model_validate(smithing_guide(DATASET, items))
    lookup = _lookup(DATASET, items, table)
    for query, expected in [
        ("普通武器从 +21 强到 +24 需要多少锻造石？", MATERIAL + "smithing-stone-8"),
        ("失色武器到几级修古才会无限卖九级石？", SOMBER),
    ]:
        request = SearchRequest(query=query)
        answer = lookup.resolve(request)
        assert answer and (answer.kind, answer.entity_id) == ("smithing", expected)
        assert answer.fact in items[expected].facts
        assert _lookup("onimusha-guide", items, table).resolve(request) is None
        assert _lookup(DATASET, items).resolve(request) is None
        assert lookup.resolve(replace(request, automatic_conditions=False)) is None
        assert lookup.resolve(replace(request, entity_types=("npc",))) is None


@pytest.mark.parametrize("query", [
    "云雾护符换成什么戒指，残血加多少攻击？",
    "What replaces Mistral’s Talisman?",
])
def test_replacement_preserves_the_actual_fact_without_displaying_it_twice(query):
    item = card(EFFECT, SUBJECT)
    lookup = _lookup("onimusha-guide", {RING: item})
    answer = lookup.resolve(SearchRequest(query=query))
    assert answer and answer.kind == "replacement" and answer.entity_id == RING
    assert answer.title == ("Card" if query.startswith("What") else "条目")
    preview = item.preview(query, reviewed=answer.fact)
    assert preview.matched_fact == item.facts[1]
    assert preview.facts == (item.facts[0],)
    assert card(EFFECT).preview(query, reviewed=answer.fact).matched_fact is None
    assert _lookup("reforged-guide", {RING: item}).resolve(SearchRequest(query=query)) is None

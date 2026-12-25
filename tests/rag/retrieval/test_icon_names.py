"""Names, appearance and category evidence must refer to the same visible binding."""
from __future__ import annotations

import pytest

from elden_rag.retrieval.visual import IconNames, rank_icons


def _names() -> IconNames:
    return IconNames([
        ("a", "1", "暮鸦骑士腿甲", ("Dusk Raven Greaves",)),
        ("b", "2", "暮鸦骑士剑", ("Dusk Raven Sword",)),
        ("b", "3", "银色环饰", ("Silver Ring",)),
        ("c", "4", "暮鸦骑士头盔", ("Dusk Raven Helm",)),
        ("d", "5", "暮鸦骑士头盔（轻装）", ("Dusk Raven Helm (Altered)",)),
        ("e", "6", "银色花冠", ("Silver Crown",)),
    ])


@pytest.mark.parametrize("query", [
    "我想找暮鸦骑士的那个头盔", "找一下暮鸦骑士头盔", "show me the dusk raven helm",
    "the helm from the dusk raven set", "DUSK RAVEN HELM",
])
def test_colloquial_family_and_gear(query):
    names = _names()
    matches = names.search(query, frozenset("123456"))
    ranked = rank_icons(dict.fromkeys("abcde", 0.01), matches, threshold=0.1, strong_threshold=0.2)
    assert ranked[0][:2] == ("c", "4")


def test_evidence_from_ineligible_shared_binding_cannot_promote_an_icon():
    names = _names()
    hits = names.search("暮鸦骑士剑", frozenset("36"))
    assert not any(hit.exact or hit.family for hit in hits)
    assert not names.search("暮鸦骑士", frozenset())
    assert not any(hit.family for hit in names.search("暮鸦", frozenset("13")))


def test_distinctive_family_cannot_be_inferred_from_hidden_suffixes_or_common_descriptors():
    names = _names()
    for text in ("银色戒指", "silver and gold", "暮鸦星球旅行指南"):
        assert not any(hit.family for hit in names.search(text, frozenset("123456")))


def test_chinese_visual_prompt_keeps_unknown_nouns_and_does_not_expand_proper_names():
    from elden_rag.retrieval.visual_language import appearance_prompt

    assert appearance_prompt("a silver dagger") == "a silver dagger"
    assert appearance_prompt("石像鬼") == "石像鬼"
    assert "剑" in appearance_prompt("石像鬼大剑")
    assert "卫星" in appearance_prompt("红色的卫星")
    assert "blue" in appearance_prompt("蓝色的圆盾")
    assert "shield" in appearance_prompt("蓝色的圆盾")

"""Evidence coverage for English prose is scoped to a single owned passage."""

import pytest

from elden_rag.retrieval.guide_text import (
    chinese_question, english_clues, english_hits, has_other_guide_clues, lexical_query, preferred_kind,
    supports_chinese, supports_english,
)


@pytest.mark.parametrize(("query", "name", "expected"), [
    ("请问潮钟锤的战技效果是什么", "潮钟锤", False),
    ("在哪里能获取潮钟锤的具体资料", "潮钟锤", False),
    ("how do i get the frost bell and what are its stats", "frost bell", False),
    ("what is the upgrade cost of the frost bell", "frost bell", False),
    ("在远航码头遇到的海妖会在涨潮时召唤红色风暴吗", "远航码头", True),
    ("which banner from the ferryman raises the tide and calls a crimson storm", "ferryman", True),
])
def test_named_questions_retain_additional_descriptive_evidence(query, name, expected):
    start = query.index(name)
    assert has_other_guide_clues(query, ((start, start + len(name)),)) is expected


@pytest.mark.parametrize("query", ["Nightfall", "石像鬼 and rain", "???", "Who am I?", "20 30"])
def test_names_and_uninformative_requests_stay_out_of_english_description_matching(query):
    assert not english_clues(query.casefold())


def test_game_terms_are_normalized_once_with_word_boundaries():
    clues = english_clues("what shop sells paired bows with a dex bonus?")
    assert "dexterity" in lexical_query(clues).split()
    assert supports_english(clues, "the merchant offers a bow that deals more damage with dexterity.")
    assert "dex" not in english_hits(clues, "find the index for shortbows")
    assert "bows" not in english_hits(clues, "show me all crossbows")
    assert len(english_clues("bleed bleeding hemorrhage")) == 1
    assert len(english_clues("drag dragging dragged")) == 1


def test_general_action_or_one_isolated_word_cannot_answer_a_long_description():
    query = english_clues("can heavy attacks restore health after dodging violet sparks?")
    assert not supports_english(query, "this move charges heavy attacks.")
    assert not supports_english(query, "stand in a violet circle.")
    assert supports_english(query, "dodging the sparks restores hp.")


@pytest.mark.parametrize(("query", "kind"), [
    ("which class starts with a shield?", "class"),
    ("which weapon can a knight use?", "weapon"),
    ("找哪一种战技才能让武器突进?", "skill"),
    ("哪个职业开局有盾", "class"),
    ("what a legendary weapon", None),
    ("这件武器的技能是什么", None),
])
def test_only_an_explicit_question_suggests_a_category(query, kind):
    assert preferred_kind(query) == kind


def test_chinese_guide_evidence_needs_more_than_a_high_vector_rank():
    assert chinese_question("这个npc的特殊任务在哪开启,如何保留进度?")
    assert not chinese_question("鳞之骑士")
    terms = ("怎么", "风车", "花园", "地下")
    assert not supports_chinese(terms, "怎么找到花圃", semantic=0.81)
    assert not supports_chinese(terms, "在地下花园能找到雏菊", semantic=0.19)
    assert supports_chinese(terms, "风车旁的花园", semantic=0.69)
    assert supports_chinese(terms, "通过风车进入花园", semantic=None)

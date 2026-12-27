"""Synthetic reading examples. Display names are the only candidate vocabulary."""
from __future__ import annotations

import pytest

from elden_rag.application.reading_mentions import MentionMatcher


pytestmark = pytest.mark.synthetic_contract


def test_bilingual_first_spelling_and_offsets_survive_non_bmp_and_case_changes():
    matcher = MentionMatcher({
        "lake": ("月光湖", "Moon Lake"),
        "watch": ("远望守卫", "Distant Watch"),
    })
    text = "🌙先到「mOOn LAKE」再见远望守卫，返回月光湖与 Distant Watch。"
    assert matcher.find("other", text) == (
        ("lake", "mOOn LAKE", text.index("mOOn")),
        ("watch", "远望守卫", text.index("远望")),
    )
    assert matcher.find("lake", text) == (("watch", "远望守卫", text.index("远望")),)


@pytest.mark.parametrize("blocked", ["self", "ambiguous", "repeat"])
def test_long_title_covers_short_name_even_when_the_long_title_is_not_linkable(blocked):
    names = {"long": ("金月光湖", "Golden Moon Lake"), "short": ("月光湖", "Moon Lake")}
    if blocked == "ambiguous":
        names["other"] = ("金月光湖", "GOLDEN MOON LAKE")
    text = "金月光湖与 Golden Moon Lake。🌙月光湖，接着 Moon Lake。"
    source = "long" if blocked == "self" else "source"
    expected = (("long", "金月光湖", 0),) if blocked == "repeat" else ()
    assert MentionMatcher(names).find(source, text) == (
        *expected, ("short", "月光湖", text.index("🌙") + 1),
    )


def test_longer_crossing_name_wins_and_equal_lengths_resolve_left_to_right():
    names = {"a": ("花园门", None), "b": ("园门外道", None), "c": ("外道旁", None)}
    assert MentionMatcher(names).find("source", "花园门外道旁") == (("b", "园门外道", 1),)
    tied = {"right": ("园门外", None), "left": ("花园门", None)}
    assert MentionMatcher(tied).find("source", "花园门外") == (("left", "花园门", 0),)


def test_shared_name_is_suppressed_per_spelling_and_cannot_be_disambiguated_by_self():
    matcher = MentionMatcher({
        "a": ("镜桥镇", "Mirror Town"),
        "b": ("镜桥镇", "Mirror Ruins"),
        "c": ("Mirror Ruins", None),
        "d": ("Stone Garden", "Stone Garden"),
    })
    assert matcher.find("a", "镜桥镇 Mirror Ruins") == ()
    assert matcher.find("other", "镜桥镇 Mirror Town") == (("a", "Mirror Town", 4),)
    assert matcher.find("other", "Stone Garden") == (("d", "Stone Garden", 0),)


@pytest.mark.parametrize("text", [
    "SkyGarden", "Gardeners", "Garden2", "_Garden", "Garden_Field", "Garden's",
    "Garden’s", "Garden-path", "Red‑Garden", "Garden+1", "Garden.txt", "éGarden",
    "Garden\u0301", "garden", "GARDEN", "river", "River",
])
def test_english_single_words_need_exact_capitalization_and_safe_boundaries(text):
    matcher = MentionMatcher({"a": (None, "Garden"), "b": (None, "river")})
    assert matcher.find("source", text) == ()


def test_enclosing_quotes_sentence_punctuation_and_language_change_are_valid_boundaries():
    matcher = MentionMatcher({"a": (None, "Garden"), "b": (None, "White Tower")})
    text = "'Garden'，到white tower去。"
    assert matcher.find("source", text) == (
        ("a", "Garden", 1), ("b", "white tower", text.index("white")),
    )


def test_never_invents_aliases_by_removing_punctuation_titles_or_spaces():
    matcher = MentionMatcher({"a": ("“星月”之杖", "Hero's Star-Rod")})
    assert matcher.find("other", "星月之杖，星月，Hero’s Star-Rod, Hero's Star Rod, Hero's  Star-Rod") == ()
    assert matcher.find("other", "“星月”之杖") == (("a", "“星月”之杖", 0),)
    assert matcher.find("other", "HERO'S Star-Rod!") == (("a", "HERO'S Star-Rod", 0),)


def test_short_or_non_lexical_names_cannot_be_padded_by_numbers_and_punctuation():
    matcher = MentionMatcher({
        "a": ("星月", "Axe"), "b": ("【天】", "A..3"), "c": ("123456", "...."),
        "d": (None, ""), "e": ("泉水＋３", "Ax+21"), "f": (None, None),
    })
    assert matcher.find("source", "星月 Axe 【天】 A..3 123456 .... 泉水＋３ Ax+21") == ()
    assert matcher.find("source", "") == ()
    assert MentionMatcher({}).find("source", "花园门") == ()


def test_many_shared_prefixes_are_not_truncated_to_a_display_limit():
    names = {str(n): (f"星月湖【{n}】", None) for n in range(160)}
    text = "，".join(name for name, _ in reversed(list(names.values())))
    hits = MentionMatcher(names).find("source", text)
    assert [target for target, _, _ in hits] == list(reversed(names))
    assert all(text[start:start + len(literal)] == literal for _, literal, start in hits)

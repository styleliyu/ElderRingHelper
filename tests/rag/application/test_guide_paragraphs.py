from __future__ import annotations

import pytest

from elden_rag.application.guide_paragraphs import split_quotes
from elden_rag.domain.guide import GUIDE_LINK_TEXT_LIMIT


pytestmark = pytest.mark.synthetic_contract


@pytest.mark.parametrize(("note", "quotes", "expected"), [
    ("", (), ()),
    ("一条。", ("一条。",), ("一条。",)),
    ("钟声 远处的灯。", ("远处的灯。", "钟声", "钟声"), ("钟声", "远处的灯。")),
    ("Echo Echo Echo", ("Echo",), ("Echo", "Echo", "Echo")),
    ("A B C", ("A B", "A", "B C"), ("A", "B C")),
    ("A B C", ("A B", "A", "C"), ("A B", "C")),
    ("A B C", ("A B", "B C", "C", "A"), ("A B C",)),
    ("A B C", ("A", "B", "C", "B C"), ("A B C",)),
    ("A B C", ("A", "B", "C", "A B C"), ("A B C",)),
    ("A B C", ("A", "C"), ("A B C",)),
    ("A B C", ("B", "C"), ("A B C",)),
    ("A B C", ("A", "B"), ("A B C",)),
    ("AB C", ("A", "B", "C"), ("AB C",)),
    ("A B", ("a", "B"), ("A B",)),
    ("光。 雾！", ("光", "雾"), ("光。 雾！",)),
    ("一  二", ("一", "二"), ("一  二",)),
    ("一\u00a0二", ("一", "二"), ("一\u00a0二",)),
    (" 一 二", ("一", "二"), (" 一 二",)),
    ("一 二 ", ("一", "二"), ("一 二 ",)),
    ("橙  灯。 距离 1.25 m. 🌕", ("🌕", "距离 1.25 m.", "橙  灯。"), ("橙  灯。", "距离 1.25 m.", "🌕")),
])
def test_exact_coverage_is_unique_and_preserves_original_order(note, quotes, expected):
    parts = split_quotes(note, iter(quotes))
    assert parts == expected
    assert " ".join(parts) == note
    assert split_quotes(note, reversed(quotes)) == parts


def test_long_repetition_has_no_recursion_or_exponential_path_enumeration():
    parts = ("A",) * 2000
    note = " ".join(parts)
    assert split_quotes(note, ["A"]) == parts
    assert split_quotes(note, ["A", "A A", "A A A"]) == (note,)
    broken = note + " B"
    assert split_quotes(broken, ["A", "A A", "A A A"]) == (broken,)


def test_oversized_or_invalid_evidence_cannot_hide_an_alternative():
    def excessive():
        yield "B"
        for _ in range(10_000):
            yield "A"
        pytest.fail("oversized evidence was fully consumed")

    assert split_quotes("A B", excessive()) == ("A B",)
    assert split_quotes("A B", "AB") == ("A B",)
    assert split_quotes("A B", ["A", "B", ""]) == ("A B",)
    first = "A" * GUIDE_LINK_TEXT_LIMIT
    long_quote = first + " B"
    assert split_quotes(long_quote, [first, "B", long_quote]) == (long_quote,)


def test_empty_or_oversized_note_does_not_consume_evidence():
    def unused():
        pytest.fail("unexpected evidence read")
        yield "A"

    assert split_quotes("", unused()) == ()
    note = "A " * 4096 + "A"
    assert split_quotes(note, unused()) == (note,)

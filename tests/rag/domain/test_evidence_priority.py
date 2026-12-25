from elden_rag.domain.evidence_priority import EvidencePriority
from elden_rag.domain import tokenization
from elden_rag.retrieval import tokenization as original


def test_order_is_shared_by_projected_titles_and_hydrated_evidence() -> None:
    priority = EvidencePriority.for_entity({"name_zh": "蓝 杖", "name_en": "Blue Wand"})
    for title, rank in (
        (" 蓝杖 ", 0), ("Ｂｌｕｅ WAND", 1), ("蓝杖说明", 2), ("关于蓝杖", 2),
        ("Description Blue Wand", 3), ("Blue Wand Story", 3),
        ("另一根蓝杖的故事", 4), ("", 4), (None, 4),
    ):
        assert priority.chunk(title) == rank
        assert priority.record({"evidence_type": "chunk", "title": title}) == rank
    assert priority.record({"evidence_type": "fact", "title": "其他"}) == 0
    assert priority.record(None) == 0


def test_unnamed_entries_do_not_take_ownership_of_empty_or_arbitrary_titles() -> None:
    priority = EvidencePriority.for_entity({"name_zh": "", "name_en": None})
    assert priority.chunk("随意") == priority.chunk(None) == 4


def test_tokenization_compatibility_imports_use_the_same_candidates_and_lexicon() -> None:
    for name in original.__all__:
        assert getattr(original, name) is getattr(tokenization, name)

from types import SimpleNamespace

import pytest

from elden_rag.retrieval.admission import annotate_admission
from elden_rag.retrieval.base import Candidate


@pytest.mark.parametrize(("diagnostics", "hard_anchor"), [
    ({"surface_matched_terms": ["a", "b"]}, True),
    ({"matched_terms": ["a", "b"], "surface_matched_terms": ["a"]}, False),
    ({"surface_term_coverage": 0.65, "matched_terms": ["a", "b"]}, False),
    ({"surface_term_coverage": 2 / 3}, True),
    ({"all_terms": True}, True),
    ({"matched_terms": "ab"}, False),
    ({"matched_terms": None}, False),
])
def test_lexical_admission_uses_surface_phrases_and_keeps_input_unmodified(diagnostics, hard_anchor):
    config = SimpleNamespace(config_version="p2_5-dev", admission_mode="hard_anchor_rrf")
    plan = SimpleNamespace(intent="multi_keyword", keywords=("a", "b", "c"))
    candidate = Candidate("e", "bm25", (), 1.25, ("ref",), "build", diagnostics=diagnostics)
    result, = annotate_admission((candidate,), plan, channel="bm25", config=config)
    assert (result.diagnostics["admission_class"] == "hard_anchor") is hard_anchor
    assert (result.raw_score, result.evidence_ids) == (1.25, ("ref",))
    assert candidate.diagnostics == diagnostics

from pathlib import Path

import pytest

from elden_rag.application.search_service import ResultView
from elden_rag.evaluation.acceptance import (
    load_frozen_acceptance,
    ranked_entity_ids,
)


ROOT = Path(__file__).resolve().parents[3]


def test_only_manifest_frozen_acceptance_suite_is_accepted() -> None:
    rows = load_frozen_acceptance(ROOT / "evals" / "p1" / "acceptance.jsonl")

    assert len(rows) == 64
    assert all(row["split"] == "acceptance" for row in rows)
    with pytest.raises(ValueError, match="frozen suite"):
        load_frozen_acceptance(ROOT / "evals" / "p1" / "dev.jsonl")


def test_display_variants_are_unfolded_at_representative_rank() -> None:
    result = ResultView(
        group_id="identity:test",
        entity_id="er:npc:one",
        entity_type="character",
        display_name="Test",
        score=1.0,
        channels=["exact"],
        matched_fields=["alias"],
        reasons=[],
        variants=[{"entity_id": "er:npc:one"}, {"entity_id": "er:npc:two"}],
        evidence=[],
    )

    assert ranked_entity_ids([result]) == ("er:npc:one", "er:npc:two")

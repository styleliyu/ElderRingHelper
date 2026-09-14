from __future__ import annotations

from elden_rag.evaluation.p2_evidence import evaluate_evidence_contract


class _Repository:
    rows = {
        "stat:ok": {
            "evidence_type": "stat",
            "entity_id": "entity:required",
            "context": "shared",
            "source_refs": [{"source_id": "fixture"}],
        },
        "chunk:description": {
            "evidence_type": "chunk",
            "content_type": "item_description",
            "entity_ids": ["entity:required"],
            "sources": [{"dataset": "fixture"}],
        },
        "rel:ok": {
            "evidence_type": "relation",
            "relationship_id": "rel:ok",
            "source_entity_id": "entity:required",
            "target_entity_id": "entity:other",
            "certainty": "confirmed",
            "source_refs": [{"source_id": "fixture"}],
        },
    }

    def get_evidence(self, evidence_id: str):
        return self.rows.get(evidence_id)


def _record(evidence_type: str, *, relationship_id: str | None = None) -> dict:
    return {
        "required_entity_ids": ["entity:required"],
        "evidence_requirements": {
            "minimum_evidence_count": 1,
            "source_required": True,
            "evidence_types": [evidence_type],
            "relationship_mode": "confirmed_only" if relationship_id else "none",
            "required_relationship_ids": [relationship_id] if relationship_id else [],
        },
    }


def test_evidence_contract_requires_declared_type_and_source() -> None:
    passed = evaluate_evidence_contract(
        _Repository(),
        _record("stat"),
        ("entity:required",),
        {"entity:required": ("stat:ok",)},
    )
    wrong_type = evaluate_evidence_contract(
        _Repository(),
        _record("stat"),
        ("entity:required",),
        {"entity:required": ("chunk:description",)},
    )

    assert passed["passed"] is True
    assert wrong_type["passed"] is False
    assert wrong_type["entities"]["entity:required"]["observed_types"] == ["description"]


def test_evidence_contract_requires_named_confirmed_relationship() -> None:
    missing = evaluate_evidence_contract(
        _Repository(),
        _record("relationship", relationship_id="rel:required"),
        ("entity:required",),
        {"entity:required": ("rel:ok",)},
    )

    assert missing["passed"] is False
    assert missing["missing_required_relationship_ids"] == ["rel:required"]


def test_evidence_contract_rejects_evidence_for_another_entity() -> None:
    repository = _Repository()
    repository.rows = {
        **repository.rows,
        "stat:other": {
            "evidence_type": "stat",
            "entity_id": "entity:other",
            "source_refs": [{"source_id": "fixture"}],
        },
    }

    result = evaluate_evidence_contract(
        repository,
        _record("stat"),
        ("entity:required",),
        {"entity:required": ("stat:other",)},
    )

    assert result["passed"] is False
    assert result["entities"]["entity:required"]["unsupported_evidence_ids"] == [
        "stat:other"
    ]

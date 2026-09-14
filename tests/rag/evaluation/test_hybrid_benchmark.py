from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.evaluation import hybrid_benchmark
from elden_rag.retrieval import HybridConfig


ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ok", "results"),
        ("no_results", "empty"),
        ("ambiguous", "ambiguous"),
        ("results", "results"),
        ("empty", "empty"),
    ],
)
def test_canonical_status_normalizes_service_and_evaluation_values(
    raw: str,
    expected: str,
) -> None:
    assert hybrid_benchmark._canonical_status(raw) == expected


def test_canonical_status_rejects_unknown_values() -> None:
    with pytest.raises(hybrid_benchmark.HybridBenchmarkError, match="unsupported search status"):
        hybrid_benchmark._canonical_status("unknown")


def test_acceptance_evaluates_p2_and_p1_as_independent_partitions(monkeypatch: pytest.MonkeyPatch) -> None:
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid.toml")
    config = hybrid_benchmark.replace(config, enabled=True)
    calls: list[tuple[tuple[str, ...], bool]] = []

    def fake_evaluate(inputs: tuple[str, ...], *, repository: object, config: HybridConfig) -> dict[str, object]:
        calls.append((tuple(inputs), config.enabled))
        return {"inputs": tuple(inputs), "enabled": config.enabled}

    monkeypatch.setattr(hybrid_benchmark, "_evaluate_config", fake_evaluate)
    partitions = hybrid_benchmark._evaluate_acceptance_partitions(
        ("p2-a", "p2-b", "p1-a", "p1-b"),  # type: ignore[arg-type]
        p2_count=2,
        repository=object(),  # type: ignore[arg-type]
        config=config,
    )

    assert partitions["p2_result"]["inputs"] == ("p2-a", "p2-b")
    assert partitions["p2_baseline"]["inputs"] == ("p2-a", "p2-b")
    assert partitions["p1_result"]["inputs"] == ("p1-a", "p1-b")
    assert partitions["p1_baseline"]["inputs"] == ("p1-a", "p1-b")
    assert calls == [
        (("p2-a", "p2-b"), True),
        (("p2-a", "p2-b"), False),
        (("p1-a", "p1-b"), True),
        (("p1-a", "p1-b"), False),
    ]


def test_acceptance_partitions_must_both_be_non_empty() -> None:
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid.toml")
    with pytest.raises(hybrid_benchmark.HybridBenchmarkError, match="non-empty P2 and P1"):
        hybrid_benchmark._evaluate_acceptance_partitions(
            ("p2-only",),  # type: ignore[arg-type]
            p2_count=1,
            repository=object(),  # type: ignore[arg-type]
            config=config,
        )


def test_relationship_boundary_requires_recorded_relation_evidence() -> None:
    class Repository:
        @staticmethod
        def get_entity(entity_id: str) -> None:
            return None

        @staticmethod
        def get_evidence(evidence_id: str) -> dict[str, str] | None:
            if evidence_id == "rel:test":
                return {"evidence_type": "relation"}
            return None

        @staticmethod
        def get_relation(relationship_id: str) -> dict[str, str] | None:
            if relationship_id == "rel:test":
                return {"relationship_id": relationship_id}
            return None

    record = {
        "data_scope": {"content_scope": "all", "stat_context": "any"},
        "evidence_requirements": {"required_relationship_ids": ["rel:test"]},
    }
    present = hybrid_benchmark._boundary_counts(
        Repository(),  # type: ignore[arg-type]
        record,
        ("er:npc:a", "er:npc:b"),
        {"er:npc:a": ("rel:test",)},
    )
    missing = hybrid_benchmark._boundary_counts(
        Repository(),  # type: ignore[arg-type]
        record,
        ("er:npc:a", "er:npc:b"),
        {},
    )

    assert present["missing_required_relationships"] == 0
    assert present["invalid_relationship_evidence"] == 0
    assert missing["missing_required_relationships"] == 1


def test_warm_input_channels_exercises_baseline_and_allowed_vector_route() -> None:
    class Searcher:
        def __init__(self, result: object = None) -> None:
            self.calls = 0
            self.result = result

        def search(self, request: object) -> object:
            self.calls += 1
            return self.result

        def plan(self, request: object) -> object:
            self.calls += 1
            return self.result

        def retrieve(self, request: object) -> object:
            self.calls += 1
            return self.result

    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid.toml")
    config = hybrid_benchmark.replace(config, enabled=True)
    service = Searcher()
    planner = Searcher(
        SimpleNamespace(
            intent=SimpleNamespace(value="acquisition"),
            is_empty=False,
            is_ambiguous=False,
        )
    )
    exact = Searcher(())
    bm25 = Searcher(())
    vector = Searcher(())

    hybrid_benchmark._warm_input_channels(
        [{"query": "dev-only query"}],
        service=service,  # type: ignore[arg-type]
        planner=planner,  # type: ignore[arg-type]
        exact=exact,  # type: ignore[arg-type]
        bm25=bm25,  # type: ignore[arg-type]
        vector_retriever=vector,  # type: ignore[arg-type]
        config=config,
        max_fetch_k=20,
    )

    assert service.calls == 1
    assert planner.calls == 1
    assert exact.calls == 1
    assert bm25.calls == 1
    assert vector.calls == 1


def test_selected_descriptor_locks_output_and_guards() -> None:
    base = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid.toml")
    descriptor = {
        "mode": "rrf",
        "rrf_k": 100,
        "fetch_k": 20,
        "vector_search_k": 200,
        "output_k": 20,
        "channel_weights": {"bm25": 1.0, "vector": 1.0},
        "vector_intents": ["location"],
        "skip_empty": False,
        "skip_ambiguous": False,
    }

    locked = hybrid_benchmark._make_config(base, descriptor)

    assert locked.output_k == 20
    assert locked.vector_intents == ("location",)
    assert locked.skip_empty is False
    assert locked.skip_ambiguous is False


def test_acceptance_receipt_prevents_a_second_attempt(tmp_path: Path) -> None:
    report_path = tmp_path / "p2-hybrid.json"
    receipt = hybrid_benchmark._reserve_acceptance_run(report_path, {"locked": True})

    assert receipt.exists()
    with pytest.raises(hybrid_benchmark.HybridBenchmarkError, match="receipt already exists"):
        hybrid_benchmark._reserve_acceptance_run(report_path, {"locked": True})

    report_path.write_text("{}\n", encoding="utf-8")
    with pytest.raises(hybrid_benchmark.HybridBenchmarkError, match="report already exists"):
        hybrid_benchmark._reserve_acceptance_run(report_path, {"locked": True})


def test_acceptance_rejects_an_alternate_output_root(tmp_path: Path) -> None:
    with pytest.raises(hybrid_benchmark.HybridBenchmarkError, match="output root is fixed"):
        hybrid_benchmark.run_hybrid_acceptance(
            output_root=tmp_path,
            selection_report_path=tmp_path / "selection.json",
        )

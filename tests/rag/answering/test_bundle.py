from __future__ import annotations

from typing import Any

import pytest

from elden_rag.answering import (
    EvidenceBundleBuilder,
    EvidenceCandidate,
    EvidenceSelector,
    TokenBudget,
    build_evidence_bundle,
    estimate_evidence_tokens,
)
from elden_rag.answering.evidence_selector import coerce_evidence
from elden_rag.application import SearchResponse
from elden_rag.application.search_service import EvidenceView, ResultGroup, ResultView
from elden_rag.domain.answer import Evidence


def _evidence(
    evidence_id: str,
    *,
    entity_id: str = "er:item:one",
    text: str | None = "A source-backed fragment.",
    structured_fact: dict[str, Any] | None = None,
    evidence_type: str = "description",
    evidence_kind: str = "original_text",
    strength: str = "direct",
    game_version: str | None = "1.00",
    data_version: str | None = "data-v1",
    build_id: str | None = "build-fixture",
    public: bool = True,
) -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        entity_id=entity_id,
        evidence_type=evidence_type,
        evidence_kind=evidence_kind,
        text=text,
        structured_fact=structured_fact,
        source_refs=[{"source_id": f"source:{evidence_id}"}],
        game_version=game_version,
        data_version=data_version,
        build_id=build_id,
        strength=strength,
        publicly_releasable=public,
    )


def test_bundle_is_deterministic_and_never_exceeds_budget() -> None:
    evidence = (
        _evidence("evidence:high", text="important evidence " * 20),
        _evidence("evidence:short", text="short evidence"),
        _evidence("evidence:weak", text="co-occurrence", strength="cooccurrence"),
    )
    builder = EvidenceBundleBuilder(token_budget=90, max_evidence=3)

    first = builder.build(evidence, query="where is it")
    second = builder.build(evidence, query="where is it")

    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    usage = first.diagnostics["token_budget"]
    assert usage["used_tokens"] <= usage["max_tokens"] == 90
    assert first.diagnostics["selected_evidence_ids"] == list(first.evidence_ids)
    assert first.diagnostics["audit"]


def test_long_text_can_be_truncated_without_changing_its_citation_id() -> None:
    evidence = _evidence("evidence:long", text="A long source fragment. " * 50)
    full_tokens = estimate_evidence_tokens(evidence)
    bundle = EvidenceBundleBuilder(token_budget=full_tokens - 1).build(
        (evidence,), query="q"
    )

    assert bundle.status == "ready"
    assert bundle.evidence_ids == ("evidence:long",)
    assert len(bundle.evidence[0].text or "") < len(evidence.text or "")
    assert bundle.diagnostics["token_budget"]["truncated_count"] == 1
    assert bundle.diagnostics["token_budget"]["used_tokens"] <= full_tokens - 1
    audit = bundle.diagnostics["selected_audit"][0]
    assert audit["evidence_id"] == "evidence:long"
    assert audit["truncated"] is True


def test_duplicate_content_is_removed_only_inside_same_identity_and_version() -> None:
    same_identity = _evidence("evidence:duplicate")
    same_content = _evidence("evidence:duplicate-copy")
    other_entity = _evidence("evidence:other-entity", entity_id="er:item:two")
    other_version = _evidence("evidence:other-version", game_version="1.01")

    bundle = EvidenceBundleBuilder(token_budget=500).build(
        (same_identity, same_content, other_entity, other_version), query="q"
    )

    assert bundle.evidence_ids == (
        "evidence:duplicate",
        "evidence:other-entity",
        "evidence:other-version",
    )
    assert {source.source_id for source in bundle.evidence[0].source_refs} == {
        "source:evidence:duplicate",
        "source:evidence:duplicate-copy",
    }
    assert bundle.diagnostics["deduplicated_evidence_count"] == 1
    assert any(
        row["reason"] == "duplicate_content_same_identity_and_version"
        and row["evidence_id"] == "evidence:duplicate-copy"
        for row in bundle.diagnostics["audit"]
    )


def test_deduplication_accounts_for_extra_source_cost_without_exceeding_the_budget() -> None:
    items = [_evidence("a"), _evidence("b")]
    small = estimate_evidence_tokens(items[0])
    for limit in (small, 500):
        bundle = build_evidence_bundle(items, query="q", token_budget=limit)
        assert bundle.evidence_ids == ("a",)
        cost = estimate_evidence_tokens(bundle.evidence[0])
        assert cost == bundle.diagnostics["token_budget"]["used_tokens"] <= limit
        assert cost == bundle.diagnostics["selected_audit"][0]["token_count"]
        assert len(bundle.evidence[0].source_refs) == (1 if limit == small else 2)


def test_truncation_marker_alone_is_not_an_answerable_excerpt() -> None:
    item = _evidence("long", text="这是一段完整的材料" * 12)
    marker = item.model_copy(update={"text": " [...truncated]"})
    bundle = build_evidence_bundle([item], query="q", token_budget=estimate_evidence_tokens(marker))
    assert not bundle.is_generatable
    assert bundle.evidence == ()


@pytest.mark.parametrize("text", ["", "   ", "火焰 +25", "A/B_r42", "ＡＡ📚\n値 ", "ภาษาไทย", "1\r\n2"])
def test_fast_token_estimate_is_equivalent_to_unicode_runs(text: str) -> None:
    import unicodedata

    from elden_rag.answering.token_budget import estimate_text_tokens

    markers = ("CJK", "HIRAGANA", "KATAKANA", "HANGUL", "THAI", "LAO", "KHMER")
    count = 0
    run = 0
    for char in text:
        single = any(marker in unicodedata.name(char, "") for marker in markers)
        if char.isspace() or single:
            count += (run + 3) // 4 + int(single)
            run = 0
        else:
            run += 1
    assert estimate_text_tokens(text) == max(count + (run + 3) // 4, int(bool(text)))


def test_direct_structured_evidence_precedes_weak_and_conflicts_are_retained() -> None:
    first = _evidence(
        "evidence:fact-a",
        text=None,
        structured_fact={"field": "damage", "value": 10},
        evidence_type="stat",
        evidence_kind="structured_fact",
    )
    second = _evidence(
        "evidence:fact-b",
        text=None,
        structured_fact={"field": "damage", "value": 20},
        evidence_type="stat",
        evidence_kind="structured_fact",
    )
    weak = _evidence(
        "evidence:cooccurrence",
        text="weak contextual hint",
        strength="cooccurrence",
    )

    selection = EvidenceSelector(token_budget=500).select(
        (
            EvidenceCandidate.from_evidence(weak, retrieval_rank=0, retrieval_score=100),
            EvidenceCandidate.from_evidence(first, retrieval_rank=1, retrieval_score=1),
            EvidenceCandidate.from_evidence(second, retrieval_rank=2, retrieval_score=1),
        )
    )

    assert selection.status == "ready"
    assert selection.evidence_ids[:2] == ("evidence:fact-a", "evidence:fact-b")
    assert {item.strength for item in selection.evidence} == {"direct", "cooccurrence"}
    assert len(selection.diagnostics["conflicts"]) == 1
    conflict = next(iter(selection.diagnostics["conflicts"].values()))
    assert conflict["selected_evidence_ids"] == ["evidence:fact-a", "evidence:fact-b"]


def test_weak_only_evidence_is_preserved_but_not_generatable() -> None:
    bundle = EvidenceBundleBuilder(token_budget=200).build(
        (_evidence("evidence:weak", strength="inference"),), query="q"
    )

    assert bundle.status == "insufficient_evidence"
    assert bundle.evidence_ids == ("evidence:weak",)
    assert not bundle.is_generatable
    assert bundle.diagnostics["insufficient_reason"] == "minimum_direct_evidence_not_met"


def test_public_and_remote_filters_fail_closed_without_local_fallback() -> None:
    restricted = _evidence("evidence:restricted", public=False, text="private local text")
    public = _evidence("evidence:public", text="public text")

    public_bundle = EvidenceBundleBuilder(token_budget=300).build(
        (restricted, public), query="q", data_scope="local-full", public_only=True
    )
    remote_bundle = EvidenceBundleBuilder(token_budget=300).build(
        (restricted,), query="q", remote=True
    )
    explicitly_allowed = EvidenceBundleBuilder(
        token_budget=300, remote=True, allow_proprietary_text=True
    ).build((restricted,), query="q")

    assert public_bundle.evidence_ids == ("evidence:public",)
    assert remote_bundle.status == "no_evidence"
    assert remote_bundle.evidence == ()
    assert explicitly_allowed.evidence_ids == ("evidence:restricted",)
    assert any(
        row["reason"] == "not_publicly_releasable"
        for row in public_bundle.diagnostics["audit"]
    )
    assert remote_bundle.diagnostics["filters"]["fallback"] == "none"


def test_search_response_is_converted_without_touching_a_repository() -> None:
    response = SearchResponse(
        build_id="build-search",
        status="ok",
        request={"query": "where is it"},
        query_plan={"intent": "entity_detail", "diagnostics": {"retrieval_profile": "p1"}},
        total=1,
        group_totals={"item": 1},
        groups=[
            ResultGroup(
                name="item",
                total=1,
                results=[
                    ResultView(
                        group_id="group:item",
                        entity_id="er:item:one",
                        entity_type="item",
                        display_name="Fixture",
                        score=10,
                        channels=["exact"],
                        matched_fields=["name"],
                        reasons=["exact"],
                        variants=[],
                        evidence=[
                            EvidenceView(
                                evidence_id="evidence:search",
                                chunk_id="chunk:search",
                                entity_id="er:item:one",
                                evidence_type="description",
                                evidence_kind="original_text",
                                text="search result text",
                                source_refs=[{"source_id": "source:search"}],
                                game_version="1.00",
                                strength="direct",
                                publicly_releasable=True,
                            )
                        ],
                    )
                ],
            )
        ],
        weak_total=0,
        weak_results=[],
        retrieval_profile="p1",
        backend="p1",
    )

    bundle = build_evidence_bundle(response, token_budget=200)

    assert bundle.query == "where is it"
    assert bundle.build_id == "build-search"
    assert bundle.retrieval_profile == "p1"
    assert bundle.evidence_ids == ("evidence:search",)
    assert bundle.evidence[0].build_id == "build-search"
    assert bundle.diagnostics["source"]["kind"] == "search_response"


def test_empty_input_is_explicit_no_evidence() -> None:
    bundle = build_evidence_bundle((), query="nothing", build_id="build-empty")

    assert bundle.status == "no_evidence"
    assert bundle.evidence == ()
    assert bundle.diagnostics["selected_count"] == 0
    assert TokenBudget(10).remaining(12) == 0


def test_repository_style_structured_rows_become_structured_evidence() -> None:
    row = {
        "evidence_type": "stat",
        "stat_id": "stat:fixture",
        "entity_id": "er:item:one",
        "game_version": "1.00",
        "context": "pve",
        "weight": 3.0,
        "source_refs": [{"source_id": "source:fixture"}],
        "build_id": "build-fixture",
        "publicly_releasable": True,
    }

    evidence = coerce_evidence(row)

    assert evidence.evidence_id == "stat:fixture"
    assert evidence.evidence_kind == "structured_fact"
    assert evidence.structured_fact == {
        "stat_id": "stat:fixture",
        "game_version": "1.00",
        "context": "pve",
        "weight": 3.0,
    }

"""Independent synthetic probes for direct bundles and repeated retrieval rows."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from elden_rag.answering import AnswerService, EvidenceBundleBuilder, FakeProvider, build_evidence_bundle
from elden_rag.answering.provenance import citation_targets
from elden_rag.domain.answer import Evidence, EvidenceBundle


def _chunk(key: str = "a", **updates) -> Evidence:
    return Evidence.model_validate({
        "evidence_id": key,
        "chunk_id": key,
        "entity_id": "item:fixture",
        "evidence_type": "description",
        "text": "A synthetic description.",
        "source_refs": [{"source_id": "fixture"}],
        "build_id": "synthetic",
        "publicly_releasable": True,
        **updates,
    })


def _bundle(*items: Evidence) -> EvidenceBundle:
    return EvidenceBundle(bundle_id="sample", query="where?", build_id="synthetic", evidence=items)


def _mounted() -> AnswerService:
    row = {
        "chunk_id": "a",
        "entity_ids": ("item:fixture",),
        "content_type": "item_description",
        "text": _chunk().text,
        "sources": [{"source_id": "fixture"}],
        "publicly_releasable": True,
    }
    repository = SimpleNamespace(build_id="synthetic", get_chunk=lambda _: row)
    mount = SimpleNamespace(repository=repository, serving_dataset_id="synthetic-set")
    return AnswerService(FakeProvider(), search_service=mount)


@pytest.mark.parametrize("label", ["acquisition", "stat", "relationship", "npc_dialogue", "location"])
def test_a_matching_chunk_cannot_be_relabelled_to_another_kind_of_fact(label: str) -> None:
    result = _mounted().answer(_bundle(_chunk(evidence_type=label)))
    assert result.status == "retrieval_error"
    assert result.error.category == "retrieval_invalid"
    assert not result.generation_diagnostics["provider_invoked"]


@pytest.mark.parametrize("label", ["chunk", "text", "description"])
def test_actual_chunk_category_and_legacy_generic_labels_still_work(label: str) -> None:
    result = _mounted().answer(_bundle(_chunk(evidence_type=label)))
    assert result.status == "ok"
    assert result.retrieval_diagnostics["citation_targets"]["a"]["chunk_id"] == "a"


@pytest.mark.parametrize("strength", ["cooccurrence", "inference"])
def test_handwritten_ready_bundle_cannot_bypass_direct_evidence_minimum(strength: str) -> None:
    item = _chunk(strength=strength)
    result = AnswerService(FakeProvider()).answer(_bundle(item))
    assert result.status == "insufficient_evidence"
    assert result.retrieval_diagnostics["insufficient_reason"] == "minimum_direct_evidence_not_met"
    assert not result.generation_diagnostics["provider_invoked"]
    assert result.answer is None and result.fallback


def test_direct_bundle_obeys_the_configured_minimum_count() -> None:
    service = AnswerService(FakeProvider(), bundle_builder=EvidenceBundleBuilder(minimum_evidence_count=2))
    response = service.answer(_bundle(_chunk()))
    assert response.status == "insufficient_evidence"
    assert response.retrieval_diagnostics["insufficient_reason"] == "minimum_evidence_count_not_met"
    assert not response.generation_diagnostics["provider_invoked"]


@pytest.mark.parametrize("policy,reason", [
    ({"max_evidence": 1}, "max_evidence"),
    ({"include_weak": False}, "weak_evidence_excluded"),
])
def test_direct_bundle_respects_the_active_selection_policy(policy: dict, reason: str) -> None:
    service = AnswerService(FakeProvider(), bundle_builder=EvidenceBundleBuilder(**policy))
    weak = _chunk("b", text="A clue.", strength="inference")
    response = service.answer(_bundle(_chunk(), weak))
    assert response.status == "ok"
    assert [item.evidence_id for item in response.evidence] == ["a"]
    assert reason in {item["reason"] for item in response.retrieval_diagnostics["audit"]}


def test_direct_bundle_cannot_exceed_an_explicit_token_budget() -> None:
    service = AnswerService(FakeProvider(), bundle_builder=EvidenceBundleBuilder(token_budget=1))
    response = service.answer(_bundle(_chunk()))
    assert response.status == "no_evidence"
    assert not response.evidence
    assert not response.generation_diagnostics["provider_invoked"]


def test_direct_bundle_does_not_upgrade_an_explicit_retrieval_refusal() -> None:
    refused = _bundle(_chunk()).model_copy(update={"status": "no_evidence"})
    response = AnswerService(FakeProvider()).answer(refused)
    assert response.status == "no_evidence"
    assert not response.generation_diagnostics["provider_invoked"]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("kind", ["text", "fact"])
def test_one_identifier_cannot_hide_inconsistent_observations(kind: str, reverse: bool) -> None:
    def observation(value: int) -> Evidence:
        if kind == "text":
            return _chunk(text=f"Cost {value}.")
        return _chunk(evidence_type="stat", text=None, structured_fact={"field": "cost", "value": value})

    rows = [observation(16), observation(19)]
    if reverse:
        rows.reverse()
    with pytest.raises(ValueError, match="inconsistent evidence"):
        build_evidence_bundle(rows, query="cost")


def test_repeated_equal_rows_retain_both_sources_without_a_conflict() -> None:
    items = [_chunk(), _chunk(source_refs=[{"source_id": "second"}])]
    bundle = build_evidence_bundle(items, query="description")
    assert bundle.status == "ready"
    assert bundle.evidence_ids == ("a",)
    assert {ref.source_id for ref in bundle.evidence[0].source_refs} == {"fixture", "second"}


def test_reused_id_in_another_context_cannot_mask_its_inconsistent_copies() -> None:
    rows = [_chunk(entity_id="item:other"), _chunk(text="Cost 1."), _chunk(text="Cost 2.")]
    with pytest.raises(ValueError, match="inconsistent evidence"):
        build_evidence_bundle(rows, query="cost")


def test_ineligible_private_duplicate_cannot_obstruct_the_public_source() -> None:
    items = [_chunk(), _chunk(text="private", publicly_releasable=False)]
    bundle = build_evidence_bundle(items, query="description", public_only=True)
    assert bundle.status == "ready"
    assert bundle.evidence == (_chunk(),)


def test_multiple_owners_without_an_explicit_target_do_not_imply_the_first_owner() -> None:
    row = _chunk(entity_id=None, entity_ids=("item:one", "item:two")).model_dump()
    bundle = build_evidence_bundle([row], query="where?")
    assert bundle.status == "ready"
    assert citation_targets(bundle, "fixture", ("a",)) == {}


def _restricted() -> Evidence:
    return _chunk(
        "restricted-key", text="restricted-text", entity_id="restricted-owner",
        game_version="restricted-version", publicly_releasable=False,
        source_refs=[{"source_id": "restricted-ref", "path": "restricted-path"}],
    )


@pytest.mark.parametrize("remote", [True, False])
@pytest.mark.parametrize("public_match", [True, False])
def test_discarded_private_metadata_stays_out_of_public_or_remote_diagnostics(remote, public_match) -> None:
    captured = []

    class CaptureProvider(FakeProvider):
        def generate(self, bundle, *, timeout_seconds=None):
            captured.append(bundle.model_dump_json())
            return super().generate(bundle, timeout_seconds=timeout_seconds)

    service = AnswerService(
        CaptureProvider(), remote=remote, bundle_builder=EvidenceBundleBuilder(public_only=not remote),
    )
    items = [_restricted(), _chunk()] if public_match else [_restricted()]
    result = service.answer(_bundle(*items))
    assert result.status == ("ok" if public_match else "no_evidence")
    assert len(captured) == int(public_match)
    assert "restricted-" not in result.model_dump_json()
    assert all("restricted-" not in payload for payload in captured)
    diagnostics = result.retrieval_diagnostics
    assert diagnostics["discarded_count"] == 1
    assert isinstance(diagnostics["discarded_evidence_ids"], list)
    discarded = [row for row in diagnostics["audit"] if row["decision"] == "discarded"]
    reason = "remote_proprietary_text_disabled" if remote else "not_publicly_releasable"
    assert len(discarded) == 1 and discarded[0]["reason"] == reason
    assert diagnostics["selected_evidence_ids"] == (["a"] if public_match else [])


def test_local_diagnostics_still_explain_exactly_which_record_was_discarded() -> None:
    bundle = build_evidence_bundle([_chunk(), _restricted()], query="local", max_evidence=1)
    assert bundle.diagnostics["discarded_evidence_ids"] == ["restricted-key"]
    discarded = next(row for row in bundle.diagnostics["audit"] if row["decision"] == "discarded")
    assert discarded["entity_ids"] == ["restricted-owner"]
    assert discarded["game_version"] == "restricted-version"

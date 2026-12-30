"""Verify code provenance without reading any frozen evaluation cases."""
from __future__ import annotations

from pathlib import Path

import pytest

from elden_rag.evaluation import final_audit


@pytest.mark.parametrize("relative", [
    "answering/acquisition_gate.py",
    "application/search_keyword_evidence.py",
    "application/search_public_stats.py",
    "application/search_relationships.py",
    "retrieval/description_target.py",
])
def test_answer_proof_sources_are_fingerprinted_once(relative: str) -> None:
    path = "src/elden_rag/" + relative
    assert final_audit.P3_CODE_PATHS.count(path) == 1
    assert (Path(__file__).resolve().parents[3] / path).is_file()


def test_answer_guard_dependencies_are_included_in_the_code_binding() -> None:
    assert {
        "src/elden_rag/answering/text_support.py",
        "src/elden_rag/answering/condition_gate.py",
        "src/elden_rag/answering/evidence_scope.py",
        "src/elden_rag/answering/provenance.py",
        "src/elden_rag/application/acquisition_presentation.py",
        "src/elden_rag/application/acquisition_search.py",
        "src/elden_rag/storage/detail_repository.py",
        "src/elden_rag/storage/equipment_sources.py",
        "src/elden_rag/storage/equipment_filtering.py",
        "src/elden_rag/domain/detail_mechanics.py",
        "src/elden_rag/application/configuration_evidence.py",
        "src/elden_rag/domain/equipment_evidence.py",
        "src/elden_rag/domain/acquisition.py",
        "src/elden_rag/domain/search.py",
        "src/elden_rag/domain/equipment.py",
        "src/elden_rag/retrieval/route_query.py",
        "src/elden_rag/domain/search_scope.py",
        "src/elden_rag/retrieval/acquisition_language.py",
        "src/elden_rag/retrieval/base.py",
    } <= set(final_audit.P3_CODE_PATHS)


@pytest.mark.parametrize("relative", [
    "application/acquisition_presentation.py",
    "domain/acquisition.py",
    "domain/equipment_evidence.py",
    "storage/equipment_sources.py",
    "domain/search.py",
    "retrieval/route_query.py",
])
def test_a_change_to_shared_contracts_invalidates_the_answer_binding(tmp_path, monkeypatch, relative) -> None:
    source = tmp_path / "src/elden_rag" / relative
    fingerprint = "a" * 64
    monkeypatch.setattr(final_audit, "_sha256", lambda path: fingerprint if path == source else "0" * 64)
    report = {"bindings": {"code": final_audit._code_binding(tmp_path)}}
    assert final_audit._p3_code_matches(tmp_path, report)
    fingerprint = "b" * 64
    assert not final_audit._p3_code_matches(tmp_path, report)


@pytest.mark.parametrize("bindings", [None, {}, {"code": None}, {"code": {"sha256": "historic"}}])
def test_missing_or_legacy_bindings_cannot_certify_the_current_tree(tmp_path, monkeypatch, bindings) -> None:
    monkeypatch.setattr(final_audit, "P3_CODE_PATHS", ())
    assert not final_audit._p3_code_matches(tmp_path, {"status": "passed", "bindings": bindings})


def test_unchanged_code_passes_but_a_changed_or_missing_module_does_not(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(final_audit, "P3_CODE_PATHS", ("guard.py",))
    source = tmp_path / "guard.py"
    source.write_bytes(b"before")
    report = {"bindings": {"code": final_audit._code_binding(tmp_path)}}
    assert final_audit._p3_code_matches(tmp_path, report)
    source.write_bytes(b"after")
    assert not final_audit._p3_code_matches(tmp_path, report)
    source.unlink()
    assert not final_audit._p3_code_matches(tmp_path, report)


def test_input_paths_come_from_the_allowlist_even_when_a_report_contains_a_valid_hash(tmp_path, monkeypatch) -> None:
    def digest(path: Path) -> str:
        assert path == tmp_path / "approved.py"
        return "a" * 64

    monkeypatch.setattr(final_audit, "P3_CODE_PATHS", ("approved.py",))
    monkeypatch.setattr(final_audit, "_sha256", digest)
    code = final_audit._code_binding(tmp_path)
    code["inputs"][0]["path"] = "../outside.py"
    assert not final_audit._p3_code_matches(tmp_path, {"bindings": {"code": code}})

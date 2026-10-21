"""Network-free safety and recovery regressions for P10 live runs."""

from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import subprocess

import pytest

from elden_rag.domain.answer import EvidenceBundle
from elden_rag.evaluation.answer_live import digest, read_json, run_live, save_new
from elden_rag.evaluation.answer_review import export_review_template, review_run
from elden_rag.interfaces.cli import main


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("artifacts/\n", encoding="utf-8")
    subprocess.run(["git", "add", ".gitignore"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "-qm", "fixture"], cwd=tmp_path, check=True)
    (tmp_path / "src/elden_rag").mkdir(parents=True)
    monkeypatch.setenv("P10_TEST_CREDENTIAL", "test-placeholder")
    bundle = EvidenceBundle.model_validate({
        "bundle_id": "bundle:test", "query": "Where is the fixture?", "build_id": "test-build",
        "data_scope": "local-full", "evidence": [{
            "evidence_id": "e:1", "entity_id": "test:1", "evidence_type": "description",
            "text": "The fixture is in the test room.", "publicly_releasable": True,
            "source_refs": [{"source_id": "test", "license": "fixture"}]}]})
    case = {"case_id": "one", "session_id": "test", "problem_group": "test", "split": "dev",
            "origin": "engineering_reproduction", "expected_behavior": "name the test room",
            "expectation_review": "human_confirmed", "bundle": bundle.model_dump(mode="json"),
            "bundle_sha256": digest(bundle.model_dump(mode="json")), "remote_use": "authorized",
            "permission_ref": "fixture-only", "license_review_ref": "fixture-only"}
    plan = {"schema_version": 1, "provider_id": "test", "model_id": "fixture", "model_revision": None,
            "base_url": "https://example.invalid/v1", "credential_env": "P10_TEST_CREDENTIAL",
            "max_requests": 3, "max_retries": 1, "max_input_tokens": 30000, "max_output_tokens": 100,
            "timeout_seconds": 1, "max_cost": "1", "currency": "TEST", "input_price_per_million": "1",
            "output_price_per_million": "1", "price_source": "fixture-only", "price_checked_on": "2026-10-03",
            "token_bound_ref": "fixture-only", "input_overhead_tokens": 200,
            "output_limit_field": "max_tokens", "config_sha256": "0" * 64, "cases": [case]}
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    return tmp_path, path, plan


def run(workspace, **kwargs):
    root, path, _ = workspace
    return run_live(plan_path=path, report_root=root / "artifacts", run_id="test-run", project=root, **kwargs)


def update(workspace, plan):
    workspace[1].write_text(json.dumps(plan), encoding="utf-8")


def transport(calls, *, fail=False, usage=None, content=None):
    def opener(request, timeout):
        calls.append(json.loads(request.data))
        if fail:
            raise TimeoutError("sensitive transport text must not escape")
        output = content or {"schema_version": 1, "status": "ok", "answer": "It is in the test room.",
                             "claims": [{"claim_id": "c:1", "text": "It is in the test room.",
                                         "evidence_ids": ["e:1"], "confidence": "supported"}]}
        return BytesIO(json.dumps({"model": "fixture", "usage": usage or {
            "prompt_tokens": 100, "completion_tokens": 20},
            "choices": [{"message": {"content": json.dumps(output)}}]}).encode())
    return opener


def test_default_is_zero_network_and_no_run_directory(workspace, monkeypatch):
    monkeypatch.delenv("P10_TEST_CREDENTIAL")
    calls = []
    result = run(workspace, opener=transport(calls))
    assert result["mode"] == "dry_run" and result["ready"]
    assert calls == [] and not (workspace[0] / "artifacts").exists()


@pytest.mark.parametrize("field", ["max_requests", "max_retries", "max_input_tokens", "max_output_tokens",
                                  "max_cost", "price_source", "token_bound_ref", "model_id"])
def test_missing_required_limit_never_calls(workspace, field):
    plan = workspace[2]
    del plan[field]
    update(workspace, plan)
    calls = []
    with pytest.raises(ValueError):
        run(workspace, execute=True, opener=transport(calls))
    assert not calls


@pytest.mark.parametrize("change", ["permission", "license", "expectation", "hash", "input", "public"])
def test_permission_hash_and_input_fail_closed(workspace, change):
    plan = workspace[2]
    case = plan["cases"][0]
    if change == "permission":
        case["remote_use"] = "not_authorized"
    elif change == "license":
        case["license_review_ref"] = None
    elif change == "expectation":
        case["expectation_review"] = "pending"
    elif change == "hash":
        case["bundle"]["query"] = "changed"
    elif change == "public":
        # Legacy public product metadata is no longer executable.
        case["bundle"]["data_scope"] = "public-demo"
        case["bundle"]["evidence"][0]["publicly_releasable"] = False
        case["bundle_sha256"] = digest(case["bundle"])
    else:
        plan["max_input_tokens"] = 1
    update(workspace, plan)
    calls = []
    with pytest.raises(ValueError):
        run(workspace, execute=True, opener=transport(calls))
    assert not calls


def test_cap_is_sent_usage_persisted_and_success_never_replayed(workspace):
    calls = []
    report = run(workspace, execute=True, opener=transport(calls))
    assert calls[0]["max_tokens"] == 100
    assert report["requests"] == 1 and report["unreviewed"] == 1
    directory = workspace[0] / "artifacts/test-run"
    assert read_json(directory / "response-000001.json")["usage"]["completion_tokens"] == 20
    with pytest.raises(FileExistsError):
        run(workspace, execute=True, opener=transport(calls))
    run(workspace, execute=True, resume=True, opener=transport(calls))
    assert len(calls) == 1


def test_retries_consume_persistent_request_budget(workspace):
    plan = workspace[2]
    second = deepcopy(plan["cases"][0])
    second["case_id"] = "two"
    plan["cases"].append(second)
    plan["max_requests"] = 2
    update(workspace, plan)
    calls = []
    report = run(workspace, execute=True, opener=transport(calls, fail=True))
    assert len(calls) == report["requests"] == 2
    assert report["statuses"] == {"provider_timeout": 1, "budget_stopped": 1}
    run(workspace, execute=True, resume=True, opener=transport(calls))
    assert len(calls) == 2
    assert "sensitive transport" not in "".join(
        p.read_text() for p in (workspace[0] / "artifacts/test-run").glob("*.json"))


def test_amount_limit_stops_before_network(workspace):
    workspace[2]["max_cost"] = "0.00000001"
    update(workspace, workspace[2])
    calls = []
    report = run(workspace, execute=True, opener=transport(calls))
    assert report["statuses"] == {"budget_stopped": 1} and not calls


def test_usage_violation_stops_next_case(workspace):
    plan = workspace[2]
    second = deepcopy(plan["cases"][0])
    second["case_id"] = "two"
    plan["cases"].append(second)
    update(workspace, plan)
    calls = []
    report = run(workspace, execute=True, opener=transport(calls, usage={
        "prompt_tokens": 100, "completion_tokens": 101}))
    assert len(calls) == 1
    assert report["statuses"] == {"usage_limit_violation": 1, "budget_stopped": 1}


def test_interrupted_attempt_reserved_and_never_resent(workspace):
    def interrupt(request, timeout):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        run(workspace, execute=True, opener=interrupt)
    calls = []
    report = run(workspace, execute=True, resume=True, opener=transport(calls))
    assert report["statuses"] == {"interrupted_unknown": 1}
    assert report["requests"] == 1 and not calls


def test_resume_rejects_changed_code(workspace):
    run(workspace, execute=True, opener=transport([]))
    (workspace[0] / "src/elden_rag/changed.py").write_text("# changed")
    with pytest.raises(ValueError):
        run(workspace, execute=True, resume=True, opener=transport([]))


def make_review(workspace):
    run(workspace, execute=True, opener=transport([]))
    directory = workspace[0] / "artifacts/test-run"
    result = read_json(directory / "result-one.json")
    review = {"schema_version": 1, "review_id": "fixture", "run_id": "test-run",
              "manifest_sha256": digest(read_json(directory / "manifest.json")),
              "reviewer": "test fixture, not a real review", "reviewer_kind": "human", "reviewed_on": "2026-10-03",
              "cases": [{"case_id": "one", "answer_sha256": result["answer_sha256"],
                         "bundle_sha256": result["bundle_sha256"], "full_answer_read": True,
                         "spans": [{"start": 0, "end": len(result["output"]["answer"]),
                                    "judgment": "supported", "evidence_ids": ["e:1"], "note": "fixture"}],
                         "claims": [{"claim_index": 0, "judgment": "supported", "evidence_ids": ["e:1"], "note": "fixture"}],
                         "condition_omission": False, "overcertainty": False, "major_misleading": False,
                         "expected_behavior_met": True, "note": "fixture"}]}
    path = workspace[0] / "review.json"
    return directory, path, review


@pytest.mark.parametrize("change", ["span", "claim", "hash", "evidence", "model", "duplicate"])
def test_incomplete_or_stale_review_rejected(workspace, change):
    directory, path, review = make_review(workspace)
    case = review["cases"][0]
    if change == "span":
        case["spans"][0]["end"] -= 1
    elif change == "claim":
        case["claims"] = []
    elif change == "hash":
        case["answer_sha256"] = "0" * 64
    elif change == "evidence":
        case["spans"][0]["evidence_ids"] = ["forged"]
    elif change == "duplicate":
        review["cases"].append(case)
    else:
        review["reviewer_kind"] = "model"
    save_new(path, review)
    with pytest.raises(ValueError):
        review_run(run_dir=directory, review_path=path, project=workspace[0])


def test_unreviewed_not_passed_and_quality_failure_distinct_from_completion(workspace):
    directory, path, review = make_review(workspace)
    partial = deepcopy(review)
    partial["review_id"] = "partial"
    partial["cases"] = []
    save_new(path, partial)
    report = review_run(run_dir=directory, review_path=path, project=workspace[0])
    assert report["workflow_status"] == "incomplete" and report["unreviewed_successes"] == 1
    assert report["complete_answer_pass_rate"] == 0
    review["cases"][0]["spans"][0]["judgment"] = "unsupported"
    path.write_text(json.dumps(review))
    report = review_run(run_dir=directory, review_path=path, project=workspace[0])
    assert report["workflow_status"] == "complete" and report["quality_status"] == "not_passed"
    assert report["citation_rate"] == 1 and report["supported_span_rate"] == 0
    with pytest.raises(FileExistsError):
        review_run(run_dir=directory, review_path=path, project=workspace[0])


def test_cli_missing_plan_is_redacted_and_help_is_available(workspace, capsys):
    assert main(["benchmark-answer-live", "--plan", str(workspace[0] / "missing"), "--run-id", "x"]) == 2
    assert str(workspace[0]) not in capsys.readouterr().err
    with pytest.raises(SystemExit) as result:
        main(["review-answer-run", "--help"])
    assert result.value.code == 0


@pytest.mark.parametrize("price", ["NaN", "Infinity", "-1", "0", "invalid"])
def test_invalid_price_never_calls(workspace, price):
    workspace[2]["input_price_per_million"] = price
    update(workspace, workspace[2])
    calls = []
    with pytest.raises((ValueError, ArithmeticError)):
        run(workspace, execute=True, opener=transport(calls))
    assert not calls


def test_missing_credentials_and_nonignored_output_never_call(workspace, monkeypatch):
    calls = []
    monkeypatch.delenv("P10_TEST_CREDENTIAL")
    with pytest.raises(ValueError):
        run(workspace, execute=True, opener=transport(calls))
    monkeypatch.setenv("P10_TEST_CREDENTIAL", "test-placeholder")
    root, path, _ = workspace
    with pytest.raises(ValueError):
        run_live(plan_path=path, report_root=root / "public-output", run_id="x",
                 project=root, execute=True, opener=transport(calls))
    assert not calls


def test_lock_and_path_escape_refused(workspace):
    calls = []
    run(workspace, execute=True, opener=transport(calls))
    lock = workspace[0] / "artifacts/test-run/running.lock"
    lock.write_text("other process")
    with pytest.raises(FileExistsError):
        run(workspace, execute=True, resume=True, opener=transport(calls))
    assert lock.read_text() == "other process" and len(calls) == 1
    with pytest.raises(ValueError):
        run_live(plan_path=workspace[1], report_root=workspace[0] / "artifacts", run_id="../escape",
                 project=workspace[0], execute=True, opener=transport(calls))


def test_response_before_interruption_recovered_without_call(workspace, monkeypatch):
    from elden_rag.evaluation import answer_live
    original = answer_live.save_new
    def interrupt_result(path, value):
        if path.name == "result-one.json":
            raise KeyboardInterrupt
        original(path, value)
    monkeypatch.setattr(answer_live, "save_new", interrupt_result)
    calls = []
    with pytest.raises(KeyboardInterrupt):
        run(workspace, execute=True, opener=transport(calls))
    monkeypatch.setattr(answer_live, "save_new", original)
    report = run(workspace, execute=True, resume=True, opener=transport(calls))
    assert report["statuses"] == {"ok": 1} and len(calls) == 1


def test_review_template_cannot_be_imported_as_human_review(workspace):
    directory, _, _ = make_review(workspace)
    path = directory / "template.json"
    report = export_review_template(run_dir=directory, destination=path, project=workspace[0])
    assert report["semantic_quality"] == "unreviewed"
    with pytest.raises(ValueError):
        review_run(run_dir=directory, review_path=path, project=workspace[0])


def test_complete_human_review_and_actual_cost_metrics(workspace):
    directory, path, review = make_review(workspace)
    save_new(path, review)
    report = review_run(run_dir=directory, review_path=path, project=workspace[0])
    assert report["workflow_status"] == "complete" and report["quality_status"] == "passed"
    assert report["complete_answer_denominator"] == 1
    run_report = read_json(next(directory.glob("report-*.json")))
    assert run_report["reported_usage_cost_estimate"] == "0.00012"
    assert run_report["unknown_usage_requests"] == 0


def test_zero_model_requests_cannot_complete_live_review_workflow(workspace):
    case = workspace[2]["cases"][0]
    case["bundle"]["evidence"] = []
    case["bundle"]["status"] = "no_evidence"
    case["bundle_sha256"] = digest(case["bundle"])
    update(workspace, workspace[2])
    calls = []
    report = run(workspace, execute=True, opener=transport(calls))
    assert not calls and report["requests"] == 0
    directory = workspace[0] / "artifacts/test-run"
    review = {"schema_version": 1, "review_id": "empty", "run_id": "test-run",
              "manifest_sha256": digest(read_json(directory / "manifest.json")),
              "reviewer": "test fixture", "reviewer_kind": "human", "reviewed_on": "2026-10-03", "cases": []}
    path = workspace[0] / "empty-review.json"
    save_new(path, review)
    result = review_run(run_dir=directory, review_path=path, project=workspace[0])
    assert result["workflow_status"] == "incomplete"
    assert result["cases_without_model_request"] == 1
    assert result["complete_answer_pass_rate"] == 0

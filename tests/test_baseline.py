from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from elden_rag.evaluation.baseline import performance


def test_legacy_http_command_preserves_flags_and_exit_status(monkeypatch):
    from elden_rag.evaluation.baseline import __main__ as cli

    calls = []
    monkeypatch.setattr(sys, "argv", ["baseline", "http", "test-42", "--expanded", "--browser"])
    monkeypatch.setattr(cli.subprocess, "run", lambda args: calls.append(args) or SimpleNamespace(returncode=7))
    for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        monkeypatch.setenv(key, "1")
    with pytest.raises(SystemExit) as done:
        cli.main()
    assert done.value.code == 7
    assert calls == [[sys.executable, "-m", "elden_rag.interfaces.baseline_http", "test-42", "--browser", "--expanded"]]


def test_http_benchmark_receives_the_production_factory_without_server_io(monkeypatch):
    from elden_rag.evaluation.baseline import http
    from elden_rag.interfaces import api, baseline_http

    calls = []
    monkeypatch.setattr(sys, "argv", ["http", "test-42", "--expanded"])
    monkeypatch.setattr(http, "http", lambda *a, **kw: calls.append((a, kw)))
    for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        monkeypatch.setenv(key, "1")
    baseline_http.main()
    assert calls == [((Path("artifacts/rag/test-42/http"), False, True), {"create_app": api.create_app})]
    monkeypatch.setattr(sys, "argv", ["http", "../existing"])
    with pytest.raises(SystemExit) as rejected:
        baseline_http.main()
    assert rejected.value.code == 2
    assert len(calls) == 1


def test_nearest_rank_and_empty_samples() -> None:
    assert performance.distribution([]) == {"n": 0}
    assert performance.distribution(list(range(20))) == {"n": 20, "p50": 9.5, "p95": 18}


def test_input_drift_fails_before_sampling(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(performance, "bindings", lambda name: {"rag": "wrong"})
    with pytest.raises(ValueError, match="unmatched"):
        performance.verify_inputs()


def test_report_cannot_be_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "result.json"
    performance.write(path, {"first": True})
    with pytest.raises(FileExistsError):
        performance.write(path, {})

def test_required_recall_and_acceptable_rank_are_distinct() -> None:
    from elden_rag.evaluation.baseline.scoring import score

    case = dict(required=["x", "y"], acceptable=["a"], forbidden=["b"], expected="ambiguous")
    row = score(case, ["a", "b", "x", "x", "c", "y"], "ok")
    assert row["recall5"] == .5 and row["recall20"] == 1
    assert row["hit1"] == row["rr20"] == row["complete_choices"] == 1
    assert row["forbidden"] == ["b"] and not row["status_match"]


def test_failures_do_not_count_as_rejections_or_disappear() -> None:
    from elden_rag.evaluation.baseline.scoring import score, summarize

    case = dict(required=[], acceptable=[], forbidden=[], expected="empty")
    summary = summarize([dict(ms=1, **score(case, [], status)) for status in ("error", "no_results")])
    assert summary["failed"] == 1 and summary["rejected"] == .5
    assert summary["false_return"] == 0 and summary["latency_ms"]["n"] == 1

def test_display_order_and_unknown_entities() -> None:
    from types import SimpleNamespace as Record

    from elden_rag.evaluation.baseline.quality import evaluate

    case = dict(query="sample", types=[], scope={}, required=["y"], acceptable=[], forbidden=[], expected="results")
    hits = [Record(entity_id=e, matching_configurations=[], evidence=[]) for e in ("x", "y")]
    response = Record(build_id="local", groups=[Record(results=hits)], ordered_result_ids=["y", "x"],
                      status="ok", query_plan={"diagnostics": {}}, retrieval_profile="p1", degraded_reason=None,
                      query_conditions={}, weak_results=[])
    instance = Record(repository=Record(build_id="local"), search=lambda req: response)
    entities = dict.fromkeys(("x", "y"), ("", "", "item", None, 0, 0))
    assert evaluate(instance, case, "serving", entities, set())["hit1"] == 1
    assert evaluate(instance, case, "serving", {}, set())["failed"]
    response.build_id = "foreign"
    assert evaluate(instance, case, "serving", entities, set())["failed"]

def test_extended_perf_probes_are_paired_and_separate() -> None:
    from elden_rag.evaluation.baseline.probes import probes

    base, mod = (probes(n, True) for n in performance.DATASETS)
    assert base.keys() == mod.keys()
    assert len(set(base.values()) | set(mod.values())) == 32
    assert set(base).isdisjoint(performance.QUERIES)

def test_numeric_audit_rejects_mixed_or_unknown_stats() -> None:
    import sqlite3
    from types import SimpleNamespace as Record

    from elden_rag.evaluation.baseline.audit import numeric_checks

    db = sqlite3.connect(":memory:")
    import json

    db.execute("CREATE TABLE detail_records(entity_id,context,detail_kind,computed_json)")
    values = {"weight": 4, "requirements": {"strength": 10}}
    db.execute("INSERT INTO detail_records VALUES ('item','shared','weapon',?)",
               (json.dumps({"equipment": {"rows": [values]}}),))
    hit = Record(entity_id="item", variants=[], matching_configurations=[
        dict(entity_id="item", context="shared", values=values)])
    instance = Record(search=lambda request: Record(groups=[Record(results=[hit])]))
    assert all(row["ok"] for row in numeric_checks(instance, db))
    for change in ("computed_json='{}'", "entity_id='other'", "context='pvp'"):
        db.execute("SAVEPOINT old")
        db.execute("UPDATE detail_records SET " + change)
        assert not any(row["ok"] for row in numeric_checks(instance, db))
        db.execute("ROLLBACK TO old")
    db.close()

def test_lf_checkout_preserves_pinned_text_hashes(tmp_path: Path) -> None:
    from elden_rag.evaluation.baseline import scoring
    from elden_rag.evaluation.baseline.inputs import CONFIG, LOCK, digest, lf_digest, read

    hashes = read(Path("evals/v0.2.8/suite.json"))
    assert lf_digest(Path(scoring.__file__)) == hashes["scorer_lf"]
    assert lf_digest(CONFIG) == read(LOCK)["config_lf"]
    for source, expected in hashes["sources"].items():
        assert digest(Path("evals") / (source + ".jsonl")) == expected
    path = tmp_path / "sample.txt"
    path.write_bytes(b"first\r\nsecond\n")
    original = lf_digest(path)
    path.write_bytes(b"first\nsecond\n")
    assert original == lf_digest(path)
    path.write_bytes(b"first\nchanged\n")
    assert original != lf_digest(path)

import json
from types import SimpleNamespace

import pytest

from elden_rag.evaluation.player_benchmark import EvalCase, read_cases, replay_cases, summarize
from elden_rag.evaluation.player_coverage import lookup, required_fields, write_new
from elden_rag.interfaces.cli import main


@pytest.fixture
def case():
    return EvalCase(
        schema_version=1, case_id="c1", observation_ids=["FB-009"], session_id="s1",
        problem_group="name", split="dev", origin="engineering_reproduction",
        query="test", ui_steps=[], expected_behavior="name first", expected_entity_ids=["er:item:1"],
        expectation_review="pending", human_task_outcome=None, expected_build_id="b1",
        expected_detail_build_id=None, expected_config_sha256="a" * 64, profile="local-full", evidence_refs=["local evidence"],
        local_use="authorized", remote_use="not_authorized", publication="not_authorized",
    )


class Service:
    build_id = "b1"
    profile = SimpleNamespace(value="local-full")

    def __init__(self):
        self.calls = 0

    def search(self, request):
        self.calls += 1
        # Same name with distinct identities is not duplicate entity evidence.
        items = [SimpleNamespace(entity_id="er:item:1", display_name="name"),
                 SimpleNamespace(entity_id="er:item:2", display_name="name")]
        return SimpleNamespace(groups=[SimpleNamespace(results=items)], next_cursor=None,
                               model_dump=lambda **kw: {"build_id": "b1"})


def test_replay_does_not_invent_human_quality(case):
    service = Service()
    rows = replay_cases(service, [case], None, "a" * 64)
    assert service.calls == 1
    assert rows[0]["duplicate_names"] == 1 and rows[0]["duplicate_ids"] == 0
    assert rows[0]["recall"] is None
    assert summarize([case], rows)["human_task_solved_rate"] is None
    assert summarize([case], rows)["independent_evaluation"] == "incomplete"


def test_versions_rejected_before_search(case):
    service = Service()
    cases = [case.model_copy(update={"expected_build_id": "old"}),
             case.model_copy(update={"expected_detail_build_id": "detail-old"}),
             case.model_copy(update={"profile": "public-demo"}),
             case.model_copy(update={"expected_config_sha256": "b" * 64})]
    assert all(row["status"] == "version_mismatch" for row in replay_cases(service, cases, None, "a" * 64))
    assert service.calls == 0


def test_feature_and_manual_cases_not_failed_trials(case):
    cases = [case.model_copy(update={"origin": "feature_request"}),
             case.model_copy(update={"query": None, "ui_steps": ["open detail"]})]
    service = Service()
    rows = replay_cases(service, cases, None, "a" * 64)
    assert service.calls == 0
    assert summarize(cases, rows)["failed"] == 0


def test_requery_denominator_and_conflicting_judgments(case):
    actual = case.model_copy(update={"origin": "historical_trial", "human_task_outcome": "solved"})
    metrics = summarize([actual, actual], [])
    assert metrics["human_task_denominator"] == 1
    assert metrics["human_task_solved_rate"] == 1
    metrics = summarize([actual, actual.model_copy(update={"human_task_outcome": "not_solved"})], [])
    assert metrics["human_task_denominator"] == 0
    assert metrics["human_task_uncertain_or_conflicting"] == 1


def test_empty_metrics_are_null():
    assert summarize([], [])["mean_recall"] is None
    assert summarize([], [])["human_task_solved_rate"] is None


def test_read_cases_rejects_split_leakage_and_sensitive_content(tmp_path, case):
    path = tmp_path / "cases.json"
    rows = [case.model_dump(), case.model_copy(update={"case_id": "c2", "split": "regression"}).model_dump()]
    path.write_text(json.dumps(rows), encoding="utf-8")
    with pytest.raises(ValueError, match="crosses splits"):
        read_cases(path)
    rows[0]["query"] = "password: private"
    path.write_text(json.dumps(rows[:1]), encoding="utf-8")
    with pytest.raises(ValueError):
        read_cases(path)


def test_report_never_overwrites(tmp_path):
    path = tmp_path / "report.json"
    write_new(path, {"original": True})
    with pytest.raises(FileExistsError):
        write_new(path, {"original": False})
    assert json.loads(path.read_text())["original"]


def test_zero_unknown_and_armor_fields_separate():
    assert lookup({"base": {"weight": 0}}, "base.weight") == 0
    assert lookup({"base": {}}, "base.weight") is None
    assert "requirements.strength" not in required_fields("armor")
    assert "hp" in required_fields("boss")
    assert "stance" in required_fields("creature")


def test_player_cli_help_and_sanitized_rejection(capsys, tmp_path):
    with pytest.raises(SystemExit) as exc:
        main(["benchmark-player", "--help"])
    assert exc.value.code == 0
    assert "--run-id" in capsys.readouterr().out
    assert main(["benchmark-player", "--cases", str(tmp_path / "missing"), "--run-id", "../escape"]) == 2
    assert "../escape" not in capsys.readouterr().err


def test_search_failure_keeps_case_and_does_not_count_success(case):
    class FailedService(Service):
        def search(self, request):
            raise ValueError("private message")

    rows = replay_cases(FailedService(), [case], None, "a" * 64)
    assert rows[0]["status"] == "failed"
    assert "private message" not in json.dumps(rows)
    assert summarize([case], rows)["failed"] == 1

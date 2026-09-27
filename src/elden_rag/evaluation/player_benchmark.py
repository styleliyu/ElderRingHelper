"""Local-only player replay; engineering diagnostics are not human outcomes."""

from __future__ import annotations

from collections import defaultdict
import hashlib
import json
from pathlib import Path
import subprocess
import time
from typing import Literal

from pydantic import Field, model_validator

from elden_rag.application.search_service import SearchService
from elden_rag.config import load_config
from elden_rag.evaluation.player_coverage import require_ignored, sha256, write_new
from elden_rag.evaluation.player_records import DraftModel, local_file
from elden_rag.evaluation.trial_records import Identifier, SHA256, Text, _check_sensitive
from elden_rag.retrieval import SearchRequest, StructuredFilters


class EvalCase(DraftModel):
    schema_version: Literal[1]
    case_id: Identifier
    observation_ids: list[Identifier]
    session_id: Identifier
    problem_group: Identifier
    split: Literal["dev", "regression"]
    origin: Literal["historical_trial", "engineering_reproduction", "feature_request"]
    query: Text | None
    ui_steps: list[Text]
    expected_behavior: Text
    expected_entity_ids: list[Text]
    expectation_review: Literal["pending", "human_confirmed"]
    human_task_outcome: Literal["solved", "partly_solved", "not_solved", "uncertain"] | None
    expected_build_id: Text
    expected_detail_build_id: Text | None
    expected_config_sha256: SHA256
    profile: Literal["local-full", "public-demo"]
    filters: dict[str, str] = Field(default_factory=dict)
    entity_types: list[str] = Field(default_factory=list)
    limit: int = Field(default=20, ge=1, le=100)
    max_pages: int = Field(default=3, ge=1, le=10)
    content_scope: Literal["all", "base", "dlc"] = "all"
    stat_context: Literal["any", "default_pve", "shared", "pve", "pvp"] = "any"
    limit_per_group: int = Field(default=5, ge=1, le=100)
    require_all_terms: bool = False
    evidence_refs: list[Text]
    local_use: Literal["authorized"]
    remote_use: Literal["not_authorized"]
    publication: Literal["not_authorized"]

    @model_validator(mode="after")
    def separate_trial(self) -> EvalCase:
        if self.origin != "historical_trial" and self.human_task_outcome is not None:
            raise ValueError("only actual trials can have task outcomes")
        if not self.query and not self.ui_steps:
            raise ValueError("case needs a query or UI steps")
        if self.expectation_review == "human_confirmed" and not self.evidence_refs:
            raise ValueError("human expectations require evidence")
        if set(self.filters) - {"theme", "subtype", "relation", "region", "location"}:
            raise ValueError("unknown search filter")
        return self


def read_cases(path: Path) -> list[EvalCase]:
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    _check_sensitive(raw)
    cases = [EvalCase.model_validate(row) for row in raw]
    if len({row.case_id for row in cases}) != len(cases):
        raise ValueError("duplicate case ID")
    # Session/problem connected components may not cross splits.
    labels: dict[tuple[str, str], str] = {}
    for case in cases:
        for key in (("session", case.session_id), ("problem", case.problem_group)):
            if key in labels and labels[key] != case.split:
                raise ValueError("session/problem group crosses splits")
            labels[key] = case.split
    return cases


def summarize(cases: list[EvalCase], rows: list[dict]) -> dict:
    tasks = defaultdict(set)
    for case in cases:
        if case.origin == "historical_trial" and case.human_task_outcome is not None:
            tasks[(case.session_id, case.problem_group)].add(case.human_task_outcome)
    # Re-queries do not enlarge the denominator; uncertain or conflicting judgments
    # cannot silently become a success or a failure.
    judged = [next(iter(values)) for values in tasks.values() if len(values) == 1 and "uncertain" not in values]
    hits = [row["recall"] for row in rows if row.get("recall") is not None]
    return {
        "human_task_denominator": len(judged),
        "human_task_solved_rate": judged.count("solved") / len(judged) if judged else None,
        "human_task_uncertain_or_conflicting": len(tasks) - len(judged),
        "reviewed_retrieval_denominator": len(hits),
        "mean_recall": sum(hits) / len(hits) if hits else None,
        "case_count": len(cases), "executed": sum(row["status"] == "replayed" for row in rows),
        "failed": sum(row["status"] == "failed" for row in rows),
        "independent_evaluation": "incomplete",
    }


def runtime_fingerprints(project: Path, config_path: Path) -> dict:
    files = sorted({*project.glob("src/elden_rag/**/*.py"), *project.glob("web/src/**/*"), *project.glob("config/rag/*.toml")})
    hashes = {path.relative_to(project).as_posix(): sha256(path) for path in files if path.is_file()}
    return {
        "code_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=project, text=True).strip(),
        "runtime_files": hashes, "config_sha256": sha256(config_path),
        "runtime_sha256": hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(),
        "prompt_sha256": None, "provider": "not_used",
    }


def replay_cases(service: SearchService, cases: list[EvalCase], detail_build: str | None, config_digest: str) -> list[dict]:
    rows = []
    for case in cases:
        result = {"case_id": case.case_id, "split": case.split, "session_id": case.session_id, "problem_group": case.problem_group, "status": "pending", "recall": None}
        if (case.expected_build_id != service.build_id or case.expected_detail_build_id != detail_build
                or case.profile != service.profile.value or case.expected_config_sha256 != config_digest):
            result.update(status="version_mismatch")
        elif case.origin == "feature_request":
            result.update(status="feature_request_not_trial")
        elif case.query is None:
            result.update(status="manual_journey_pending")
        else:
            pages, ids, names, cursors = [], [], [], set()
            cursor = None
            started = time.perf_counter()
            try:
                for _ in range(case.max_pages):
                    response = service.search(SearchRequest(
                        case.query, entity_types=tuple(case.entity_types), limit=case.limit,
                        cursor=cursor, filters=StructuredFilters(**case.filters),
                        content_scope=case.content_scope, stat_context=case.stat_context,
                        limit_per_group=case.limit_per_group, require_all_terms=case.require_all_terms,
                    ))
                    pages.append(response.model_dump(mode="json"))
                    for group in response.groups:
                        for item in group.results:
                            ids.append(item.entity_id)
                            names.append(item.display_name)
                    cursor = response.next_cursor
                    if cursor is None:
                        break
                    if cursor in cursors:
                        raise ValueError("repeated pagination cursor")
                    cursors.add(cursor)
                expected = set(case.expected_entity_ids)
                result.update(status="replayed", pages=pages, ranked_ids=ids,
                              duplicate_ids=len(ids) - len(set(ids)),
                              duplicate_names=len(names) - len(set(names)),
                              truncated=cursor is not None, elapsed_ms=(time.perf_counter() - started) * 1000,
                              recall=len(expected.intersection(ids)) / len(expected) if expected and case.expectation_review == "human_confirmed" else None,
                              expectation_review=case.expectation_review)
            except (OSError, ValueError, RuntimeError) as exc:
                result.update(status="failed", error_type=type(exc).__name__, pages=pages)
        rows.append(result)
    return rows


def run_player_benchmark(*, cases_path: Path, report_root: Path, run_id: str,
                         config_path: Path, output_root: Path, project_root: Path) -> dict:
    import re
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}", run_id):
        raise ValueError("invalid run ID")
    project_root = project_root.resolve()
    require_ignored(cases_path, project_root)
    require_ignored(report_root / run_id / "report.json", project_root)
    destination = report_root / run_id
    if destination.exists():
        raise ValueError("run already exists; use a new run ID")
    cases = read_cases(cases_path)
    evidence_hashes = {}
    for case in cases:
        for reference in case.evidence_refs:
            asset = local_file(project_root, reference)
            require_ignored(asset, project_root)
            evidence_hashes[reference] = sha256(asset)
    config = load_config(config_path)
    fingerprints = runtime_fingerprints(project_root, config_path)
    with SearchService.open(output_root=output_root, config_path=config_path, project_root=project_root) as service:
        # A missing detail build is explicit; the search service may retain its
        # lexical repository when its optional detail projection is unavailable.
        detail_repo = service.quest_projection_repository
        detail_build = detail_repo.build_id if detail_repo is not service.repository else None
        rows = replay_cases(service, cases, detail_build, fingerprints["config_sha256"])
        version = {"retrieval_build_id": service.build_id, "detail_build_id": detail_build, "profile": config.profile.value}
        fingerprints["retrieval_database_sha256"] = sha256(service.repository.database_path)
        fingerprints["detail_database_sha256"] = sha256(detail_repo.database_path) if detail_build else None
    report = {"schema_version": 1, "run_id": run_id, "version": version,
              "fingerprints": fingerprints, "cases_sha256": sha256(cases_path),
              "evidence_sha256": evidence_hashes,
              "metrics": summarize(cases, rows), "results": rows,
              "requests": sum(len(row.get("pages", [])) for row in rows),
              "remote_requests": 0, "tokens": 0, "estimated_cost": 0,
              "limitations": ["engineering replay is not a human task judgment", "historical screenshots without versions cannot be replayed", "names duplicated does not imply entity identity duplication"]}
    destination.mkdir(parents=True, exist_ok=False)
    write_new(destination / "cases.json", [case.model_dump() for case in cases])
    write_new(destination / "report.json", report)
    return report

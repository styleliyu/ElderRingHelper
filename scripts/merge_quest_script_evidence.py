from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from elden_rag.domain.p0 import (  # noqa: E402
    QuestDialogueLink,
    QuestStage,
    QuestTransition,
    Questline,
    SourceRef,
)
from elden_rag.ingest.quest_evidence_merge import (  # noqa: E402
    QuestEvidenceMergeBuild,
    merge_quest_evidence,
    write_quest_evidence_merge,
)
from elden_rag.ingest.quest_script_evidence import (  # noqa: E402
    ScriptEvidenceBuild,
    ScriptEvidenceIssue,
    ScriptEvidenceRecord,
)


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path, model: type[Any]) -> tuple[Any, ...]:
    if not path.is_file():
        return ()
    values: list[Any] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                values.append(model.model_validate(json.loads(line)))
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                raise ValueError(f"invalid {path.name} at line {line_number}: {exc}") from exc
    return tuple(values)


def _load_script_build(path: Path | None) -> ScriptEvidenceBuild | None:
    if path is None:
        return None
    value = _read_json(path)
    if isinstance(value, list):
        raw_records = value
        raw_issues: list[Mapping[str, Any]] = []
        document_count = 0
    elif isinstance(value, Mapping):
        raw_records = value.get("records", [])
        raw_issues = value.get("issues", [])
        document_count = int(value.get("document_count", 0))
    else:
        raise ValueError("script evidence input must be an object or array")
    if not isinstance(raw_records, list) or not isinstance(raw_issues, list):
        raise ValueError("script evidence records/issues must be arrays")
    records = tuple(
        sorted(
            (ScriptEvidenceRecord(**item) for item in raw_records if isinstance(item, Mapping)),
            key=lambda item: (item.operation_id, item.evidence_id),
        )
    )
    issues = tuple(
        sorted(
            (
                ScriptEvidenceIssue(
                    code=str(item.get("code", "input_issue")),
                    operation_id=str(item.get("operation_id", "")),
                    message=str(item.get("message", "")),
                )
                for item in raw_issues
                if isinstance(item, Mapping)
            ),
            key=lambda item: (item.code, item.operation_id, item.message),
        )
    )
    return ScriptEvidenceBuild(
        records=records,
        issues=issues,
        document_count=document_count,
    )


def _load_stage_map(path: Path | None) -> Mapping[str, str]:
    if path is None:
        return {}
    value = _read_json(path)
    if isinstance(value, Mapping) and "stage_by_evidence_id" in value:
        value = value["stage_by_evidence_id"]
    if not isinstance(value, Mapping):
        raise ValueError("stage map must be an object")
    return {str(key): str(item) for key, item in value.items()}


def _load_source_refs(path: Path | None) -> Mapping[str, SourceRef]:
    if path is None:
        return {}
    value = _read_json(path)
    if not isinstance(value, Mapping):
        raise ValueError("script source refs must be an object keyed by logical script path")
    return {
        str(key): SourceRef.model_validate(item)
        for key, item in value.items()
    }


def _copied_jsonl(input_root: Path) -> dict[str, bytes]:
    result: dict[str, bytes] = {}
    for filename in ("quest_reward_acquisitions.jsonl",):
        path = input_root / filename
        if path.is_file():
            result[filename] = path.read_bytes()
    return result


def _merge_report_with_probe_status(
    build: QuestEvidenceMergeBuild,
    *,
    script_build: ScriptEvidenceBuild | None,
    profile: str,
    upstream_report: Mapping[str, Any],
) -> QuestEvidenceMergeBuild:
    report = dict(build.report)
    input_status = "unavailable" if script_build is None else (
        "available" if script_build.records else "available_empty"
    )
    report["profile"] = profile
    report["coverage"] = dict(report["coverage"])
    report["coverage"]["script_input_status"] = input_status
    report["coverage"]["script_input_reason"] = (
        "public_demo_proprietary_inputs_disabled"
        if profile == "public-demo"
        else "script_operations_unavailable"
    ) if script_build is None else None
    upstream_unmapped = upstream_report.get("unmapped", {})
    upstream_branch_candidates = upstream_report.get("branch_candidates", [])
    report["branches"] = dict(report["branches"])
    report["branches"]["guide_branch_candidates"] = (
        len(upstream_branch_candidates)
        if isinstance(upstream_branch_candidates, list)
        else int(upstream_unmapped.get("branch_candidates", 0))
        if isinstance(upstream_unmapped, Mapping)
        else 0
    )
    report["branches"]["branch_endpoint_gate"] = (
        report["branches"]["endpoint_errors"] == 0
    )
    issue_counts = report.get("issue_counts", {})
    report["conflicts"] = {
        key: int(issue_counts.get(key, 0))
        for key in ("conflicting_state_write", "conflicting_speaker", "dialogue_link_conflict", "script_fact_collision")
        if int(issue_counts.get(key, 0))
    }
    report["isolation"] = {
        "unmapped_script_records": int(report["script_records"].get("unmapped", 0)),
        "invalid_or_conflicting_records": int(report["script_records"].get("isolated", 0)),
        "guide_branch_candidates_remain_unpromoted": report["branches"]["guide_branch_candidates"],
    }
    report["quality_gate"] = {
        "passed": report["status"] == "passed",
        "status": "degraded_script_coverage" if script_build is None else "evaluated",
        "guide_fields_upgraded": False,
        "graph_endpoints_checked": True,
    }
    return replace(build, report=report)


def main() -> int:
    parser = argparse.ArgumentParser(description="合并 P2 支线脚本证据并生成 P3 覆盖审计")
    parser.add_argument(
        "--skeleton-dir",
        type=Path,
        required=True,
        help="P3-T2 全量骨架目录",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="P3-T3 输出目录",
    )
    parser.add_argument(
        "--script-evidence",
        type=Path,
        default=None,
        help="extract_quest_script_evidence 输出的 JSON；省略表示当前无可用脚本输入",
    )
    parser.add_argument(
        "--stage-map",
        type=Path,
        default=None,
        help="证据 ID 到 QuestStage ID 的显式 JSON 映射",
    )
    parser.add_argument(
        "--script-source-refs",
        type=Path,
        default=None,
        help="逻辑脚本路径到完整 SourceRef 的 JSON 映射",
    )
    parser.add_argument(
        "--profile",
        choices=("local-full", "public-demo"),
        default="local-full",
    )
    args = parser.parse_args()

    input_root = args.skeleton_dir.resolve()
    report_path = input_root / "quality_report.json"
    if not report_path.is_file():
        raise SystemExit(f"missing skeleton quality report: {report_path}")
    upstream_report = _read_json(report_path)
    if not isinstance(upstream_report, Mapping):
        raise SystemExit("skeleton quality report must be an object")

    questlines = _read_jsonl(input_root / "questlines.jsonl", Questline)
    stages = _read_jsonl(input_root / "quest_stages.jsonl", QuestStage)
    transitions = _read_jsonl(input_root / "quest_transitions.jsonl", QuestTransition)
    dialogue_links = _read_jsonl(input_root / "quest_dialogue_links.jsonl", QuestDialogueLink)
    script_build = _load_script_build(args.script_evidence)
    build = merge_quest_evidence(
        questlines,
        stages,
        transitions,
        dialogue_links,
        script_build=script_build,
        stage_by_evidence_id=_load_stage_map(args.stage_map),
        script_source_refs=_load_source_refs(args.script_source_refs),
    )
    build = _merge_report_with_probe_status(
        build,
        script_build=script_build,
        profile=args.profile,
        upstream_report=upstream_report,
    )
    output = write_quest_evidence_merge(
        build,
        output_root=args.output.resolve(),
        upstream_report=upstream_report,
        copied_outputs=_copied_jsonl(input_root),
    )
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

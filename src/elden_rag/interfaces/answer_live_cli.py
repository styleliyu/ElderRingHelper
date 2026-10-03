"""Explicit local CLI entrypoints for live evaluation and human review."""

import json
from pathlib import Path
import sys


def add_answer_live_parsers(subparsers) -> None:
    live = subparsers.add_parser("benchmark-answer-live", help="inspect a plan; network requires --execute")
    live.add_argument("--plan", type=Path, required=True)
    live.add_argument("--report-root", type=Path, default=Path("artifacts/rag/p10/answer-live"))
    live.add_argument("--run-id", required=True)
    live.add_argument("--project-root", type=Path, default=Path.cwd())
    live.add_argument("--execute", action="store_true")
    live.add_argument("--resume", action="store_true")
    review = subparsers.add_parser("review-answer-run", help="import hash-bound complete human review")
    review.add_argument("--run-dir", type=Path, required=True)
    source = review.add_mutually_exclusive_group(required=True)
    source.add_argument("--review", type=Path)
    source.add_argument("--template", type=Path, help="write an unreviewed template to a new ignored file")
    review.add_argument("--project-root", type=Path, default=Path.cwd())


def run_answer_live_command(args) -> int:
    from elden_rag.evaluation.answer_live import run_live
    from elden_rag.evaluation.answer_review import export_review_template, review_run
    try:
        if args.command == "benchmark-answer-live":
            if args.resume and not args.execute:
                raise ValueError("resume requires execute")
            report = run_live(plan_path=args.plan, report_root=args.report_root, run_id=args.run_id,
                              project=args.project_root, execute=args.execute, resume=args.resume)
        elif args.template is not None:
            report = export_review_template(run_dir=args.run_dir, destination=args.template, project=args.project_root)
        else:
            report = review_run(run_dir=args.run_dir, review_path=args.review, project=args.project_root)
    except (ValueError, OSError, RuntimeError, ArithmeticError, KeyError, TypeError):
        print("answer evaluation rejected: check local plan, limits, permission, hashes and unused IDs", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    if report.get("mode") == "review_template":
        return 0
    if report.get("mode") == "dry_run":
        return 0 if report["ready"] else 1
    if report.get("mode") == "execute":
        return 0 if set(report["statuses"]) == {"ok"} else 1
    return 0 if report["workflow_status"] == "complete" and report["quality_status"] == "passed" else 1

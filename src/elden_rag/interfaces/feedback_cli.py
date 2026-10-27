"""Explicit local-only inbox administration, never part of HTTP or MCP."""

import argparse
import json
import os
import re
import sqlite3
from pathlib import Path
import sys

from elden_rag.storage.feedback_repository import FeedbackRepository, FeedbackError, create_private_file


def normalize_feedback_argv(argv: list[str]) -> list[str]:
    """Keep valid opaque receipts beginning with '-' as positional values."""
    if (len(argv) >= 4 and argv[0] == 'feedback' and argv[-3] == 'review'
            and re.fullmatch(r'-[A-Za-z0-9_-]{31}', argv[-2])
            and argv[-1] in {'accepted', 'rejected', 'needs_info'}):
        return [*argv[:-2], '--', *argv[-2:]]
    return argv


def add_feedback_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("feedback", help="administer the private offline feedback inbox")
    parser.add_argument("--directory", type=Path, required=True)
    commands = parser.add_subparsers(dest="feedback_action", required=True)
    listing = commands.add_parser("list", help="list receipt metadata without user text")
    listing.add_argument("--status", choices=["submitted", "accepted", "rejected", "needs_info"])
    listing.add_argument("--limit", type=int, default=100)
    listing.add_argument("--offset", type=int, default=0)
    export = commands.add_parser("export", help="export untrusted content to a new private JSONL file")
    export.add_argument("--output", type=Path, required=True)
    review = commands.add_parser("review", help="record an offline review decision; does not edit facts")
    review.add_argument("receipt")
    review.add_argument("status", choices=["accepted", "rejected", "needs_info"])
    prune = commands.add_parser("prune", help="explicitly remove records older than 90 days")
    prune.add_argument("--confirm", action="store_true", required=True)
    backup = commands.add_parser("backup", help="create and verify a new SQLite backup")
    backup.add_argument("--output", type=Path, required=True)
    restore = commands.add_parser("restore", help="restore a backup into an empty private inbox")
    restore.add_argument("--source", type=Path, required=True)


def run_feedback_command(args: argparse.Namespace) -> int:
    repository = FeedbackRepository(args.directory)
    try:
        if args.feedback_action == "list":
            if not 1 <= args.limit <= 200 or args.offset < 0:
                raise ValueError("limit must be 1-200; offset must be nonnegative")
            rows = repository.rows(status=args.status, limit=args.limit, offset=args.offset)
            print(json.dumps([{k: row[k] for k in ("receipt_id", "status", "created_at", "reviewed_at")}
                              for row in rows], ensure_ascii=False))
        elif args.feedback_action == "export":
            # A snapshot avoids a changing inbox shifting pagination while exporting.
            with repository._connect() as db:
                db.execute("BEGIN")
                fd = create_private_file(args.output)
                with os.fdopen(fd, "w", encoding="utf-8") as target:
                    for row in db.execute("SELECT * FROM feedback ORDER BY created_at,receipt_id"):
                        value = dict(row)
                        value["payload"] = json.loads(value["payload"])
                        target.write(json.dumps(value, ensure_ascii=False) + "\n")
            print("feedback export saved; content remains untrusted")
        elif args.feedback_action == "review":
            repository.review(args.receipt, args.status)
            print("review saved; knowledge facts unchanged")
        elif args.feedback_action == "prune":
            print(f"expired feedback removed: {repository.prune()}")
        elif args.feedback_action == "backup":
            repository.backup(args.output)
            print("feedback backup verified")
        elif args.feedback_action == "restore":
            repository.restore(args.source)
            print("feedback restored to empty inbox")
        return 0
    except (FeedbackError, ValueError, OSError, sqlite3.Error):
        print("feedback operation failed; inspect the private inbox and permissions locally", file=sys.stderr)
        return 2

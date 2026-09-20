from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from elden_rag.ingest.quest_sources import validate_quest_source_manifest  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="校验角色支线外部来源、许可证和内容哈希")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=ROOT / "config" / "quest_sources.json",
    )
    parser.add_argument(
        "--metadata-only",
        action="store_true",
        help="只校验清单、许可证快照和策略，不要求本地来源工作副本",
    )
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    report = validate_quest_source_manifest(
        args.manifest,
        repository_root=ROOT,
        check_source_files=not args.metadata_only,
        check_git=not args.metadata_only,
    )
    rendered = json.dumps(report.as_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(rendered, encoding="utf-8", newline="\n")
    print(rendered, end="")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

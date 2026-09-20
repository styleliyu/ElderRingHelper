from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from elden_rag.ingest.quest_script_evidence import load_and_extract_script_evidence
from elden_rag.ingest.quest_script_sources import probe_quest_script_sources


ROOT = Path(__file__).resolve().parents[1]


def _representative_statuses(reason: str) -> list[dict[str, str]]:
    config = json.loads(
        (ROOT / "config" / "quest_representatives.json").read_text(encoding="utf-8")
    )
    return [
        {
            "case": str(item["case"]),
            "scope": str(item["scope"]),
            "status": "unknown",
            "reason": reason,
        }
        for item in config.get("representatives", [])
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="提取可追溯的支线脚本中间证据")
    parser.add_argument("--operations", type=Path)
    parser.add_argument("--profile", choices=("local-full", "public-demo"), default="local-full")
    args = parser.parse_args()
    if args.profile == "public-demo":
        print(json.dumps({"schema_version": 1, "profile": args.profile, "status": "unavailable", "representative_tasks": _representative_statuses("public_demo_proprietary_inputs_disabled"), "records": [], "issues": ["public_demo_proprietary_inputs_disabled"]}, ensure_ascii=False, indent=2))
        return 0
    configured = os.environ.get("ELDEN_RAG_DATA_ROOT")
    documents = ROOT / "data" / "normalized" / "documents.jsonl"
    if args.operations is None:
        probe = probe_quest_script_sources(repository_root=ROOT, profile=args.profile, input_root=Path(configured) if configured else None)
        print(json.dumps({"schema_version": 1, "profile": args.profile, "status": probe.status, "probe": probe.as_dict(), "representative_tasks": _representative_statuses("script_operations_unavailable"), "records": [], "issues": ["script_operations_unavailable"]}, ensure_ascii=False, indent=2))
        return 0
    build = load_and_extract_script_evidence(args.operations, dialogue_documents_path=documents)
    print(json.dumps(build.as_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

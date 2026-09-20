from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from elden_rag.ingest.quest_script_sources import probe_quest_script_sources


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe authorized local quest script inputs")
    parser.add_argument("--profile", choices=("local-full", "public-demo"), default="local-full")
    parser.add_argument("--input-root", type=Path)
    args = parser.parse_args()

    input_root = args.input_root
    if input_root is None:
        configured = os.environ.get("ELDEN_RAG_DATA_ROOT")
        input_root = Path(configured) if configured else None

    report = probe_quest_script_sources(
        repository_root=ROOT,
        profile=args.profile,
        input_root=input_root,
    )
    print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

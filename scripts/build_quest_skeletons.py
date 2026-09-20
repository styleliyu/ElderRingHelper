from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from elden_rag.ingest.quest_skeletons import (  # noqa: E402
    build_quest_skeletons,
    build_representative_quest_skeletons,
    write_quest_skeleton_build,
    write_representative_quest_build,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="构建角色支线流程骨架")
    parser.add_argument(
        "--mode",
        choices=("full", "representative"),
        default="full",
        help="构建全量 P3 骨架，或兼容地构建 P1 代表样例",
    )
    parser.add_argument(
        "--source-manifest",
        type=Path,
        default=ROOT / "config" / "quest_sources.json",
    )
    parser.add_argument(
        "--representatives",
        type=Path,
        default=ROOT / "config" / "quest_representatives.json",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=ROOT / "config" / "quest_full.json",
        help="全量模式使用的角色、地点和来源映射配置",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
    )
    args = parser.parse_args()
    if args.mode == "representative":
        output = args.output or ROOT / "artifacts" / "rag" / "p9-questlines-p1"
        build = build_representative_quest_skeletons(
            repository_root=ROOT,
            source_manifest_path=args.source_manifest,
            representative_config_path=args.representatives,
        )
        report = write_representative_quest_build(build, output)
    else:
        output = args.output or ROOT / "artifacts" / "rag" / "p9-questlines-p3"
        build = build_quest_skeletons(
            repository_root=ROOT,
            source_manifest_path=args.source_manifest,
            quest_config_path=args.config,
        )
        report = write_quest_skeleton_build(build, output)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

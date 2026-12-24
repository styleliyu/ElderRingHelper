"""Bind already collected original enemy inputs to a local-only manifest."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.ingest.detail_mechanics import _sha256


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    destination = args.destination.resolve()
    require_ignored(destination, project)
    snapshot = args.snapshot.resolve()
    source = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    paths = {
        "npc": project / "data/sources/eldenring-local-params/regulation-bin/NpcParam.param.xml",
        "regulation": project / "data/sources/eldenring-local-params/regulation.bin",
        "instances": snapshot / "npc-instances.jsonl", "healthbars": snapshot / "boss-healthbars.jsonl",
        "snapshot_manifest": snapshot / "manifest.json",
        "npc_definition": project / "tools/WitchyBND-3.0.1.0/Assets/Paramdex/ER/Defs/NpcParam.xml",
        "generator": Path(__file__).resolve(),
        "extractor_source": project / "scripts/p10_local_source_extractor/Program.cs",
    }
    manifest = {
        "schema_version": "p10-enemy-source-v1", "game_version": "1.17.1", "scope": "local-full",
        "license": "游戏专有内容；仅限用户个人学习和本地使用，不重新分发。",
        "regulation_sha256": source["archive_headers"]["regulation.bin"],
        "files": [{"role": role, "path": path.relative_to(project).as_posix(), "sha256": _sha256(path)} for role, path in paths.items()],
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
    print(json.dumps({"files": len(paths), "status": source["status"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

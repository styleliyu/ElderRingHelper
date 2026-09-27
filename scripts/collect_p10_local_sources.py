"""Read original game archives into an isolated local P10 evidence snapshot."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess

from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.ingest.player_acquisition import file_hash


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-root", type=Path, required=True)
    parser.add_argument("--tool-root", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--runtime", default="8.0.30")
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    game, tool, destination = args.game_root.resolve(), args.tool_root.resolve(), args.destination.resolve()
    require_ignored(destination / "manifest.json", project)
    require_ignored(tool / "bin/Extractor.dll", project)
    if destination.exists():
        raise ValueError("snapshot destination already exists")
    if file_hash(game / "regulation.bin") != file_hash(project / "data/sources/eldenring-local-params/regulation.bin"):
        raise ValueError("game regulation differs from the reviewed parameter version")
    archives = ("Data0", "Data1", "Data2", "Data3", "DLC")
    def archive_path(name: str, suffix: str) -> Path:
        return game / (name + suffix)
    game_before = {archive_path(name, ".bhd").relative_to(game).as_posix(): file_hash(archive_path(name, ".bhd")) for name in archives}
    game_before["regulation.bin"] = file_hash(game / "regulation.bin")
    sizes = {name: (archive_path(name, ".bdt").stat().st_size, archive_path(name, ".bdt").stat().st_mtime_ns)
             for name in archives}
    tools_before = {path.relative_to(project).as_posix(): file_hash(path)
                    for path in tool.iterdir() if path.is_file()}
    source_paths = [Path(__file__).resolve(), project / "scripts/p10_local_source_extractor/Program.cs",
                    project / "scripts/p10_local_source_extractor/Extractor.csproj"]
    warp_parameter = project / "data/sources/eldenring-local-params/regulation-bin/BonfireWarpParam.param.xml"
    source_paths.append(warp_parameter)
    gesture_parameter = project / "data/sources/eldenring-local-params/regulation-bin/GestureParam.param"
    gesture_definition = project / "tools/WitchyBND-3.0.1.0/Assets/Paramdex/ER/Defs/GestureParam.xml"
    source_paths.extend((gesture_parameter, gesture_definition))
    generator_hashes = {path.relative_to(project).as_posix(): file_hash(path) for path in source_paths}
    subprocess.run(["dotnet", "build", str(source_paths[2]), "--output", str(tool / "bin"),
                    "--nologo", "-v", "quiet"], check=True)
    subprocess.run(["dotnet", "exec", "--fx-version", args.runtime, str(tool / "bin/Extractor.dll"),
                    "extract", str(tool), str(game), str(destination), str(warp_parameter)], check=True)
    subprocess.run(["dotnet", "exec", "--fx-version", args.runtime, str(tool / "bin/Extractor.dll"),
                    "param", str(tool), str(gesture_parameter), str(gesture_definition),
                    str(destination / "gesture-params.jsonl")], check=True)
    if any(file_hash(game / name) != digest for name, digest in game_before.items()) or any(
        (archive_path(name, ".bdt").stat().st_size, archive_path(name, ".bdt").stat().st_mtime_ns) != value
        for name, value in sizes.items()
    ):
        raise ValueError("game archive changed during extraction")
    if any(file_hash(project / name) != digest for name, digest in tools_before.items()) or any(
        file_hash(project / name) != digest for name, digest in generator_hashes.items()
    ):
        raise ValueError("extraction tool changed during extraction")
    errors = (destination / "parse-errors.jsonl").read_text(encoding="utf-8").splitlines()
    manifest = {
        "schema_version": 1, "source_kind": "local_original_game", "scope": "local-full",
        "license": "游戏专有内容", "captured_at": "2026-09-27",
        "game_version": "exe 2.7.1.0; Steam build 25080141", "status": "partial" if errors else "collected",
        "usage_restrictions": "User-authorized original archives only; no mod data, execution of game scripts, publication or redistribution.",
        "archive_headers": game_before, "data_archive_sizes_and_mtimes": sizes,
        "tools": tools_before, "generators": generator_hashes, "runtime": args.runtime,
        "extractor_sha256": file_hash(tool / "bin/Extractor.dll"),
        "files": [{"path": path.name, "bytes": path.stat().st_size, "sha256": file_hash(path)}
                  for path in sorted(destination.iterdir()) if path.is_file()],
    }
    with (destination / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2, ensure_ascii=False, sort_keys=True)
    print(json.dumps({"status": manifest["status"], "parse_errors": len(errors), "files": len(manifest["files"])}))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())

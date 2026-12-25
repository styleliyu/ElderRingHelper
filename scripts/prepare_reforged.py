"""Inspect or stage an explicitly reviewed local Reforged transfer. No activation or network access."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from elden_rag.domain.dataset import Publication
from elden_rag.evaluation.baseline.inputs import digest, read
from elden_rag.evaluation.build.reforged import build_reforged
from elden_rag.evaluation.build.registration import check_package, stage, withdraw
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.ingest.reforged import Manifest, Record, load_transfer


def _output(path: Path) -> None:
    resolved = path.resolve()
    project = next((p for p in resolved.parents if (p / ".git").exists()), None)
    if project is None or not resolved.is_relative_to(project / "artifacts" / "rag"):
        raise ValueError("select a new private output under artifacts/rag")
    require_ignored(resolved, project)
    if resolved.exists():
        raise FileExistsError("output already exists")


def _run(args: argparse.Namespace) -> dict:
    if args.command == "schema":
        return {"manifest": Manifest.model_json_schema(), "record": Record.model_json_schema()}
    if args.command in ("withdraw", "stage"):
        _output(args.output)
        if args.command == "withdraw":
            withdraw(args.registry, args.output)
        else:
            stage(args.registry, args.output, directory=args.package, source=args.transfer, approval=args.approval,
                  runtime=args.runtime, feedback=args.feedback)
        return {"registry_sha256": digest(args.output), "activation": False}
    registry = read(args.registry)
    if registry.get("schema_version") != 2:
        raise ValueError("versioned registry required")
    base = Publication.model_validate(registry["base"])
    if args.command == "inspect":
        transfer = load_transfer(args.transfer, base=base)
        return {"purpose": transfer.manifest.purpose, "records": len(transfer.rows),
                "transfer_sha256": transfer.digest, "checks": "structure, digest, revision and baseline"}
    if args.command == "build":
        _output(args.package)
        settings = read(args.vector_config) if args.vector_config else None
        if settings is not None:
            settings["selection"] = dict(runtime_manifest_path=str(args.runtime.resolve(strict=True)))
        build_reforged(args.transfer, args.package, base=base, vectors=settings)
    checked = check_package(args.package, args.transfer, base=base)
    return {**{k: v for k, v in checked.report.items() if k not in ("files", "baseline")},
            "report_sha256": checked.report_sha256, "activation": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("schema")
    for action in ("inspect", "build", "check", "stage", "withdraw"):
        cmd = commands.add_parser(action)
        cmd.add_argument("--registry", type=Path, required=True)
        if action != "withdraw":
            cmd.add_argument("--transfer", type=Path, required=True)
        if action in ("build", "check", "stage"):
            cmd.add_argument("--package", type=Path, required=True)
        if action in ("stage", "withdraw"):
            cmd.add_argument("--output", type=Path, required=True)
        if action in ("build", "stage"):
            cmd.add_argument("--runtime", type=Path, required=action == "stage")
        if action == "build":
            cmd.add_argument("--vector-config", type=Path)
        if action == "stage":
            cmd.add_argument("--approval", required=True)
            cmd.add_argument("--feedback", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "build" and bool(args.vector_config) != bool(args.runtime):
        parser.error("--vector-config and --runtime must be provided together")
    try:
        print(json.dumps(_run(args), ensure_ascii=False, indent=2))
    except (ValueError, KeyError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

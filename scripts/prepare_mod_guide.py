"""Inspect and stage an independent mod guide locally. Never download data or switch a running server."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3

from elden_rag.evaluation.baseline.inputs import digest, read
from elden_rag.evaluation.build.mod_guide import build_guide, check_guide, pin_guide, stage_guide, withdraw_guide
from elden_rag.evaluation.build.package import require_private_output
from elden_rag.ingest.mod_guide import GuideEntry, GuideLink, GuideManifest, load_guide


def _run(args: argparse.Namespace) -> dict:
    if args.command == "schema":
        return {"manifest": GuideManifest.model_json_schema(), "entry": GuideEntry.model_json_schema(),
                "link": GuideLink.model_json_schema()}
    if args.command == "pin":
        require_private_output(args.output)
        pin_guide(args.package, args.source, args.output, approval=args.approval)
        return {"pin_sha256": digest(args.output), "activation": False}
    if args.command in ("withdraw", "stage"):
        require_private_output(args.output)
        if args.command == "withdraw":
            withdraw_guide(args.registry, args.output, args.dataset)
        else:
            stage_guide(args.registry, args.output, directory=args.package, source=args.source,
                        approval=args.approval, runtime=args.runtime, feedback=args.feedback)
        return {"registry_sha256": digest(args.output), "activation": False}
    if args.command == "inspect":
        guide = load_guide(args.source)
        return {"dataset": guide.manifest.dataset, "edition": guide.manifest.edition,
                "purpose": guide.manifest.purpose, "entries": len(guide.rows), "transfer_sha256": guide.digest,
                **guide.link_summary}
    if args.command == "build":
        require_private_output(args.package)
        settings = read(args.vector_config) if args.vector_config else None
        if settings is not None:
            settings["selection"] = dict(runtime_manifest_path=str(args.runtime.resolve(strict=True)))
        build_guide(args.source, args.package, vectors=settings)
    checked = check_guide(args.package, args.source)
    return {**{k: v for k, v in checked.report.items() if k not in ("files", "baseline")},
            "report_sha256": checked.report_sha256, "activation": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("schema")
    for action in ("inspect", "build", "check", "pin", "stage", "withdraw"):
        command = commands.add_parser(action)
        if action in ("stage", "withdraw"):
            command.add_argument("--registry", type=Path, required=True)
        if action in ("pin", "stage", "withdraw"):
            command.add_argument("--output", type=Path, required=True)
        if action != "withdraw":
            command.add_argument("--source", type=Path, required=True)
        else:
            command.add_argument("--dataset", required=True)
        if action in ("build", "check", "pin", "stage"):
            command.add_argument("--package", type=Path, required=True)
        if action in ("build", "stage"):
            command.add_argument("--runtime", type=Path, required=action == "stage")
        if action == "build":
            command.add_argument("--vector-config", type=Path)
        if action in ("pin", "stage"):
            command.add_argument("--approval", required=True)
        if action == "stage":
            command.add_argument("--feedback", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "build" and bool(args.vector_config) != bool(args.runtime):
        parser.error("--vector-config and --runtime must be provided together")
    try:
        print(json.dumps(_run(args), ensure_ascii=False, indent=2))
    except (ValueError, KeyError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

"""Prepare a validated, read-only typo index for an already built dataset."""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path
from elden_rag.evaluation.build.derived import prepare_fuzzy as prepare


def prepare_pair(source: Path, destination: Path, config: Path) -> None:
    source, destination = source.resolve(), destination.resolve()
    if destination.is_relative_to(source) or destination.exists():
        raise ValueError("use a new directory outside the source")
    names = ("eldenring", "convergence")
    for name in names:
        for part in ("rag", "detail"):
            if not (source / name / part / "current-manifest.json").is_file():
                raise ValueError(f"missing {name}/{part} manifest")
    destination.mkdir(parents=True)
    for name in names:
        for part in ("rag", "detail"):
            shutil.copytree(source / name / part, destination / name / part)
        prepare(destination / name / "rag", config)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--rag-root", type=Path)
    mode.add_argument("--pair", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--config", default=Path("config/rag/fuzzy.toml"), type=Path)
    arguments = parser.parse_args()
    if bool(arguments.pair) != bool(arguments.output):
        parser.error("--pair and --output must be used together")
    if arguments.pair:
        prepare_pair(arguments.pair, arguments.output, arguments.config)
    else:
        prepare(arguments.rag_root, arguments.config)

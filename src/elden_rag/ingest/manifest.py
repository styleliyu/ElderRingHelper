"""Immutable input fingerprints and P0 import diagnostics."""

from __future__ import annotations

import hashlib
from pathlib import Path

from elden_rag.domain.build_inputs import ImportReport, InputFile, InputManifest, RejectedRecord

__all__ = [
    "ImportReport", "InputFile", "InputManifest", "RejectedRecord", "build_manifest", "fingerprint",
]


def fingerprint(role: str, path: Path, *, base: Path) -> InputFile:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    stat = path.stat()
    try:
        display_path = path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        display_path = path.resolve().as_posix()
    return InputFile(
        role=role,
        path=display_path,
        sha256=digest.hexdigest(),
        size_bytes=stat.st_size,
        mtime_ns=stat.st_mtime_ns,
    )


def build_manifest(paths: dict[str, Path], *, base: Path) -> InputManifest:
    return InputManifest(
        files=tuple(fingerprint(role, path, base=base) for role, path in paths.items())
    )

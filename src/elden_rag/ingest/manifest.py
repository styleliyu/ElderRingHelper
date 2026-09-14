"""Immutable input fingerprints and P0 import diagnostics."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Literal

from pydantic import Field

from elden_rag.domain.p0 import StrictModel


class InputFile(StrictModel):
    role: str = Field(min_length=1)
    path: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)
    mtime_ns: int = Field(ge=0)


class InputManifest(StrictModel):
    schema_version: Literal[1] = 1
    files: tuple[InputFile, ...] = Field(min_length=1)


class RejectedRecord(StrictModel):
    role: str
    line: int = Field(ge=0)
    code: str
    message: str


class ImportReport(StrictModel):
    schema_version: Literal[1] = 1
    status: Literal["accepted", "rejected"]
    counts: dict[str, int]
    gaps: tuple[str, ...]
    rejected: tuple[RejectedRecord, ...]
    input_manifest: InputManifest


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

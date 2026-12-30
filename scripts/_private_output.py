"""Publish a complete private file once, without replacing a prior version."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
import os
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def staged_output(
    target: Path, *, directory: Path | None = None, verify: Callable[[], None] | None = None,
) -> Iterator[Path]:
    """Stage on the destination volume. A journal may need a separate staging parent."""
    folder = TemporaryDirectory(dir=directory or target.parent, prefix=".review-")
    try:
        candidate = Path(folder.name) / "pending"
        yield candidate
        with candidate.open("r+b") as stream:
            os.fsync(stream.fileno())
        if verify is not None:
            verify()
        # Never replace a concurrent winner. Windows rename is create-only.
        if os.name == "nt":
            candidate.rename(target)
        else:
            target.hardlink_to(candidate)
    except BaseException as first:
        try:
            folder.cleanup()
        except BaseException as cleanup:
            failures = [cleanup]
            if first.__cause__ is not None:
                failures.insert(0, first.__cause__)
            raise first from BaseExceptionGroup("private output cleanup failed", failures)
        raise
    else:
        folder.cleanup()

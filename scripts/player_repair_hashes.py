"""Bound the working set of the legacy player-repair table fingerprints."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from contextlib import ExitStack, contextmanager
import hashlib
import heapq
import json
from operator import itemgetter
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from typing import BinaryIO


_BATCH_BYTES = 4 * 1024 * 1024
_BATCH_ROWS = 8192
_FAN_IN = 32
_Record = tuple[bytes, bytes]
_KEY = itemgetter(0)


def _write_run(path: Path, rows: Iterable[_Record]) -> None:
    # Python tuple repr and JSON both escape literal NUL and LF in SQLite text.
    with path.open("xb") as stream:
        for key, value in rows:
            stream.write(key + b"\0" + value + b"\n")


def _read_run(stream: BinaryIO) -> Iterator[_Record]:
    for record in stream:
        if not record.endswith(b"\n"):
            raise ValueError("truncated table fingerprint run")
        key, value = record[:-1].split(b"\0", 1)
        yield key, value


@contextmanager
def _merge_runs(paths: Sequence[Path]) -> Iterator[Iterator[_Record]]:
    with ExitStack() as stack:
        streams = [stack.enter_context(path.open("rb")) for path in paths]
        yield heapq.merge(*map(_read_run, streams), key=_KEY)


def _digest(rows: Iterable[_Record]) -> str:
    result = hashlib.sha256(b"[")
    for index, (_, payload) in enumerate(rows):
        if index:
            result.update(b",")
        result.update(payload)
    result.update(b"]")
    return result.hexdigest()


def table_digest(db: sqlite3.Connection, table: str, *, scratch: Path) -> str:
    """Reproduce digest(sorted(rows, key=str)) in stable, bounded runs."""
    name = table.replace('"', '""')
    encoder = json.JSONEncoder(ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    batch: list[_Record] = []
    paths: list[Path] = []
    size = 0
    with TemporaryDirectory(prefix=".table-sort-", dir=scratch) as temp:
        def flush() -> None:
            batch.sort(key=_KEY)
            path = Path(temp) / f"0-{len(paths)}"
            _write_run(path, batch)
            paths.append(path)
            batch.clear()

        for row in db.execute(f'SELECT * FROM "{name}"'):
            # UTF-8 byte order preserves Python's Unicode code-point ordering.
            key, value = str(row).encode(), encoder.encode(row).encode()
            batch.append((key, value))
            size += len(key) + len(value)
            if size >= _BATCH_BYTES or len(batch) >= _BATCH_ROWS:
                flush()
                size = 0
        if not paths:
            batch.sort(key=_KEY)
            return _digest(batch)
        if batch:
            flush()

        level = 0
        while len(paths) > _FAN_IN:
            level += 1
            merged = []
            for start in range(0, len(paths), _FAN_IN):
                group = paths[start:start + _FAN_IN]
                path = Path(temp) / f"{level}-{len(merged)}"
                with _merge_runs(group) as rows:
                    _write_run(path, rows)
                merged.append(path)
                for part in group:
                    part.unlink()
            paths = merged
        with _merge_runs(paths) as rows:
            return _digest(rows)

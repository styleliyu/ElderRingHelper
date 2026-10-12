"""Snapshot the independent feedback SQLite store without exposing report text."""
from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3


def backup(source: Path, output: Path) -> dict:
    source, output = source.resolve(), output.resolve()
    if not source.is_file() or output == source:
        raise ValueError('source must be an existing feedback database')
    if not output.parent.is_dir():
        raise ValueError('create a private backup directory first')
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as db:
        with closing(sqlite3.connect(output)) as target:
            db.backup(target)
            if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('backup integrity check failed')
            tables = {r[0] for r in target.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'feedback', 'quota', 'daily', 'salts'} <= tables or target.execute('PRAGMA user_version').fetchone()[0] != 1:
                raise ValueError('not the feedback database schema')
    return {'status': 'passed', 'source': str(source), 'backup': str(output)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(backup(args.source, args.output)))


if __name__ == '__main__':
    main()

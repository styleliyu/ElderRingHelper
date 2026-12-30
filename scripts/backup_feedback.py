"""Snapshot the independent feedback SQLite store without exposing report text."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3

from elden_rag.storage.feedback_repository import (
    check_feedback_destination, copy_feedback_snapshot, create_private_file, feedback_snapshot_connection,
)

if __package__:
    from ._private_output import staged_output
else:
    from _private_output import staged_output


def backup(source: Path, output: Path) -> dict:
    source, output = source.resolve(), output.parent.resolve() / output.name
    if not source.is_file() or output == source:
        raise ValueError('source must be an existing feedback database')
    if not output.parent.is_dir():
        raise ValueError('create a private backup directory first')
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    with (
        staged_output(output, verify=lambda: check_feedback_destination(output)) as candidate,
        feedback_snapshot_connection(source, read_only=True) as db,
    ):
        os.close(create_private_file(candidate))
        with feedback_snapshot_connection(candidate, read_only=False) as target:
            copy_feedback_snapshot(db, target)
    return {'status': 'passed', 'source': str(source), 'backup': str(output)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = backup(args.source, args.output)
    except FileExistsError:
        parser.exit(1, 'The backup output already exists. Choose a new private path.\n')
    except ValueError:
        parser.exit(1, 'Check the feedback schema and select an empty private destination.\n')
    except sqlite3.Error:
        parser.exit(1, 'SQLite could not finish the backup. Check integrity and retry when idle.\n')
    except OSError:
        parser.exit(1, 'Check file permissions and free space in the private backup directory.\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()

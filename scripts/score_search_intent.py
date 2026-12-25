"""Score local bilingual search intent predictions. Print only aggregate JSON."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from elden_rag.evaluation.intent_metrics import score_search_intent


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        # argparse normally echoes unrecognized arguments, which may contain private paths.
        super().error("provide --gold and --predictions exactly once")


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(prog="score_search_intent.py", description=__doc__, allow_abbrev=False)
    parser.add_argument("--gold", type=Path, action="append", required=True,
                        help="JSONL with id, dataset, lang, labels")
    parser.add_argument("--predictions", type=Path, action="append", required=True,
                        help="JSONL with id, goals, optional ms")
    args = parser.parse_args(argv)
    if len(args.gold) != 1 or len(args.predictions) != 1:
        parser.error("duplicate input")
    try:
        result = score_search_intent(args.gold[0], args.predictions[0])
    except (OSError, UnicodeError):
        print("Cannot read both JSONL files as UTF-8.", file=sys.stderr)
        return 2
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    print(json.dumps(result, allow_nan=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

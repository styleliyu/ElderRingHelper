"""Train one local intent model from an explicit JSONL file. Print aggregate JSON only."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from elden_rag.evaluation.intent_training import IntentTrainingError, train_search_intent


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        # Ordinary argparse errors can echo private paths or pasted input.
        super().error("provide --train, --output and --features (text or text-bge) exactly once")


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(prog="train_search_intent.py", description=__doc__, allow_abbrev=False)
    parser.add_argument("--train", type=Path, action="append", required=True,
                        help="UTF-8 JSONL containing id, q, labels and resolved_names")
    parser.add_argument("--output", type=Path, action="append", required=True, help="new private model file")
    parser.add_argument("--features", choices=("text", "text-bge"), action="append", required=True,
                        help="text-bge also requires a normalized plain BGE 512-vector per row")
    args = parser.parse_args(argv)
    if any(len(value) != 1 for value in (args.train, args.output, args.features)):
        parser.error("duplicate option")
    try:
        summary = train_search_intent(args.train[0], args.output[0], args.features[0])
    except IntentTrainingError as exc:
        print(exc, file=sys.stderr)
        return 2
    except (OSError, ValueError, ArithmeticError, MemoryError):
        print("Cannot read training data, fit the model or create the private output.", file=sys.stderr)
        return 2
    print(json.dumps(summary, allow_nan=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

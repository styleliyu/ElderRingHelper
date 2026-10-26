"""Query one explicit local source dataset; --jsonl keeps resources loaded."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from elden_rag.application.source_search import SourceSearchRequestError, SourceSearchService


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--cache-root", type=Path, help="use a prepared projection cache outside the selected dataset")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--jsonl", action="store_true", help="read one query or JSON request per stdin line, until EOF")
    parser.add_argument("query", nargs="?")
    args = parser.parse_args()
    if args.jsonl == (args.query is not None):
        parser.error("provide either a query or --jsonl")
    if not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100")
    if args.query is not None and not args.query.strip():
        parser.error("query must be nonempty")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    options = {"cache_root": args.cache_root} if args.cache_root is not None else {}
    with SourceSearchService.open(args.dataset_root, **options) as service:
        if args.query is not None:
            print(json.dumps(service.search(args.query, limit=args.limit), ensure_ascii=False, indent=2))
            return 0
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                value = json.loads(line) if line.lstrip().startswith(("{", '"')) else line.strip()
                if isinstance(value, str):
                    query, limit = value, args.limit
                elif isinstance(value, dict) and not value.keys() - {"query", "limit"}:
                    query, limit = value.get("query"), value.get("limit", args.limit)
                else:
                    raise SourceSearchRequestError("expected a query string or an object with query and optional limit")
                response = service.search(query, limit=limit)
            except (json.JSONDecodeError, SourceSearchRequestError) as error:
                response = {"status": "invalid_request", "results": [], "error": str(error)}
            print(json.dumps(response, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

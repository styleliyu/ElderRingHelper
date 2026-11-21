"""Prepare a version-bound catalog projection before starting the service."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from elden_rag.application.serving_projection import prepare_catalog as prepare, prepare_search


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--detail', action='store_true')
    parser.add_argument('--search-root', type=Path, help='also prepare structured search for this selected RAG root')
    args = parser.parse_args()
    report = {'catalog': str(prepare(args.root.resolve(), detail=args.detail))}
    if args.search_root is not None:
        report['structured_search'] = str(prepare_search(args.search_root.resolve()))
    print(json.dumps(report))

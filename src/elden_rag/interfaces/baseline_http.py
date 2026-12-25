"""Run a local HTTP baseline with the production application factory."""
from __future__ import annotations

import argparse
import os
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--expanded", action="store_true")
    args = parser.parse_args()
    if not args.run_id.isascii() or not args.run_id.replace("-", "").isalnum():
        parser.error("use a simple run ID")
    for variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[variable] = "1"
    from elden_rag.evaluation.baseline.http import http
    from elden_rag.interfaces.api import create_app

    http(Path("artifacts/rag") / args.run_id / "http", args.browser, args.expanded, create_app=create_app)


if __name__ == "__main__":
    main()

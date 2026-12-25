"""Run one immutable local baseline phase from the repository root."""
import argparse
import os
from pathlib import Path
import subprocess
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("audit", "quality", "cold", "http"))
    parser.add_argument("run_id")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--idle", type=int, default=15)
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--expanded", action="store_true")
    args = parser.parse_args()
    if (not args.run_id.isascii() or not args.run_id.replace("-", "").isalnum()
            or args.rounds < 1 or args.idle < 0):
        parser.error("use a simple run ID, positive rounds and nonnegative idle seconds")
    if args.browser and args.phase != "http":
        parser.error("--browser requires http")
    for var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[var] = "1"
    out = Path("artifacts/rag") / args.run_id / args.phase
    if args.phase == "audit":
        from .audit import audit
        audit(out)
    elif args.phase == "quality":
        from .quality import quality
        quality(out)
    elif args.phase == "cold":
        from .performance import cold
        cold(out, args.rounds, args.idle, args.expanded)
    else:
        # Keep the historical CLI. Measure the server inside its own transport process.
        command = [sys.executable, "-m", "elden_rag.interfaces.baseline_http", args.run_id]
        if args.browser:
            command.append("--browser")
        if args.expanded:
            command.append("--expanded")
        raise SystemExit(subprocess.run(command).returncode)


if __name__ == "__main__":
    main()

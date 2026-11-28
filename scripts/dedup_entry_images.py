"""Offline SHA256 image deduplication between Vanilla and Convergence WebP trees."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def deduplicate(vanilla_root: Path, convergence_root: Path, *, apply: bool = False) -> dict[str, int | bool]:
    vanilla_root = vanilla_root.resolve()
    convergence_root = convergence_root.resolve()
    vanilla_by_hash: dict[str, Path] = {}
    vanilla_files = 0
    vanilla_bytes = 0
    for path in sorted(vanilla_root.rglob("*.webp")):
        if not path.is_file():
            continue
        vanilla_files += 1
        vanilla_bytes += path.stat().st_size
        vanilla_by_hash.setdefault(sha256_file(path), path)

    convergence_files = 0
    convergence_bytes = 0
    duplicate_files = 0
    duplicate_bytes = 0
    already_linked = 0
    linked_now = 0

    for path in sorted(convergence_root.rglob("*.webp")):
        if not path.is_file():
            continue
        convergence_files += 1
        stat_c = path.stat()
        convergence_bytes += stat_c.st_size
        digest = sha256_file(path)
        target = vanilla_by_hash.get(digest)
        if target is None:
            continue
        duplicate_files += 1
        duplicate_bytes += stat_c.st_size
        stat_v = target.stat()
        if stat_c.st_ino == stat_v.st_ino and stat_c.st_dev == stat_v.st_dev:
            already_linked += 1
            continue
        if apply:
            tmp = path.with_name(f".{path.name}.dedup-tmp")
            if tmp.exists():
                tmp.unlink()
            os.link(target, tmp)
            os.replace(tmp, path)
            linked_now += 1

    return {
        "applied": apply,
        "vanilla_files": vanilla_files,
        "vanilla_bytes": vanilla_bytes,
        "convergence_files": convergence_files,
        "convergence_bytes": convergence_bytes,
        "duplicate_files": duplicate_files,
        "duplicate_bytes": duplicate_bytes,
        "already_hardlinked": already_linked,
        "newly_hardlinked": linked_now,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vanilla-root", type=Path, required=True)
    parser.add_argument("--convergence-root", type=Path, required=True)
    parser.add_argument("--apply", action="store_true", help="Replace identical Convergence WebPs with hardlinks to Vanilla")
    args = parser.parse_args()
    print(json.dumps(deduplicate(args.vanilla_root, args.convergence_root, apply=args.apply), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""Collect pinned vanilla evidence for local P10 review, without executing it."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
from http.client import IncompleteRead
import json
from pathlib import Path, PurePosixPath
import time
import urllib.request

from elden_rag.evaluation.player_coverage import require_ignored


REPOSITORY = "4laric/er-archipelago"
REVISION = "b8173e6a6e3e58137ee11ffd8d6b3a91148917cb"
FILES = ("LICENSE", "PROVENANCE.md", *(
    "greenfield/" + name for name in (
        "enemy_drops.tsv", "shop_rows.tsv", "merchant_shops.tsv", "shop_open_ranges.tsv",
        "esd_gifts.tsv", "bell_handins.tsv", "flag_names.tsv", "lot_gates.tsv",
        "treasure_enablers.tsv", "msb_gated_treasures.tsv", "location_descriptions.tsv",
        "item_play_regions.tsv", "nearest_grace.tsv", "item_grace_coords.tsv", "map_names.tsv",
        "co_check_ids.tsv", "flag_lots.tsv", "key_item_contracts.tsv", "mine_material_sources.tsv",
    )
))
MAX_BYTES = 20 * 1024 * 1024
PLACEMENT_FILES = ("LICENSE", "PROVENANCE.md", "greenfield/msb_flag_region.tsv",
                   "greenfield/treasure_assets.tsv", "tools/datamine_msb_item_regions.py",
                   "tools/datamine_enemy_drops.py", "tools/datamine_merchant_shops.py")


def fetch(url: str) -> bytes:
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "elden-rag-p10-source-collection/1.0"})
            with urllib.request.urlopen(request, timeout=30) as response:
                content = response.read(MAX_BYTES + 1)
                if len(content) > MAX_BYTES:
                    raise ValueError("source exceeds collection limit")
                length = response.headers.get("Content-Length")
                if length and len(content) != int(length):
                    raise ValueError("incomplete source response")
            return content
        except (OSError, ValueError, IncompleteRead) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(attempt + 1)
    raise ValueError(f"source download failed: {last_error}") from last_error


def git_blob_hash(content: bytes) -> str:
    return hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest()


def source_target(root: Path, relative: str) -> Path:
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts or "\\" in relative:
        raise ValueError("unsafe source path")
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError("source path escapes snapshot")
    return target


def collect(destination: Path, license_path: Path, *, files: tuple[str, ...] = FILES) -> dict:
    if destination.exists():
        raise ValueError("snapshot destination already exists")
    tree = json.loads(fetch(f"https://api.github.com/repos/{REPOSITORY}/git/trees/{REVISION}?recursive=1"))
    if tree.get("truncated") or "tree" not in tree:
        raise ValueError("repository tree is incomplete")
    blobs = {row["path"]: row["sha"] for row in tree["tree"] if row["type"] == "blob"}
    if any(path not in blobs for path in files):
        raise ValueError("pinned source file is absent")

    def download(path: str) -> tuple[str, bytes, str]:
        url = f"https://raw.githubusercontent.com/{REPOSITORY}/{REVISION}/{path}"
        content = fetch(url)
        if git_blob_hash(content) != blobs[path]:
            raise ValueError(f"source differs from pinned Git blob: {path}")
        return path, content, url

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(download, files))
    if results[0][1] != license_path.read_bytes() or not results[0][1].startswith(b"MIT License"):
        raise ValueError("license differs from the existing approved source")
    destination.mkdir(parents=True)
    manifest = {
        "schema_version": 1, "status": "collected", "repository": REPOSITORY,
        "revision": REVISION, "captured_at": "2026-09-27", "license": "MIT", "scope": "local-full",
        "usage_restrictions": "Vanilla derived tables for local review only; no randomizer rules or game assets.",
        "files": [],
    }
    for path, content, url in results:
        target = source_target(destination, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(content)
        manifest["files"].append({
            "path": path, "url": url, "bytes": len(content), "git_blob_sha1": blobs[path],
            "sha256": hashlib.sha256(content).hexdigest(),
        })
    with (destination / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--profile", choices=("tables", "placements"), default="tables")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    destination = args.destination.resolve()
    require_ignored(destination / "manifest.json", root)
    manifest = collect(destination, root / "data/sources/github-p0/er_archipelago/LICENSE",
                       files=PLACEMENT_FILES if args.profile == "placements" else FILES)
    print(json.dumps({"status": manifest["status"], "files": len(manifest["files"]),
                      "bytes": sum(row["bytes"] for row in manifest["files"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

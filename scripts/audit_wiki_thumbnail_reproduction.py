"""Reproduce a private Mod collection's WebP bytes in memory with the installed Pillow.

    python -m scripts.audit_wiki_thumbnail_reproduction --collection DIR --reviewed-icons PATH

Use the same --slot N in two environments for a quick comparison. A full run
also recalculates the stored asset version. No files or approvals are written.
Exit codes are 0 for equality, 1 for drift, 2 for an incomplete check.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
from typing import Any

from elden_rag.evaluation.atlas_release import read_object, regular
from elden_rag.ingest.review_input import parse_review

if __package__:
    from .compare_atlas_inventory import read_inventory
    from .prepare_mod_collection import ReviewedIcon, _webp
else:
    from compare_atlas_inventory import read_inventory
    from prepare_mod_collection import ReviewedIcon, _webp


def _encoder() -> dict[str, str | None]:
    from PIL import __version__, features

    if not features.check("webp"):
        raise RuntimeError("Pillow lacks WebP support")
    return {"pillow": __version__, "libwebp": features.version("webp")}


def _reviewed(rows: bytes) -> dict[str, ReviewedIcon]:
    icons: dict[str, ReviewedIcon] = {}
    for line in rows.splitlines():
        icon = parse_review(line, ReviewedIcon, "reviewed icon")
        relative = PureWindowsPath(icon.image)
        if (icon.slug in icons or relative.anchor or ".." in relative.parts or ":" in icon.image
                or Path(icon.image).is_absolute()):
            raise ValueError("invalid icon review")
        icons[icon.slug] = icon
    return icons


def audit(collection: Path, reviewed_icons: Path, slot: int | None = None) -> dict[str, Any]:
    root = regular(collection.absolute(), directory=True)
    reviews = regular(reviewed_icons.absolute())
    inventory = read_inventory(root, reviews)
    total = len(inventory.icons)
    if not inventory.asset_version or not total or (slot is not None and not 1 <= slot <= total):
        raise ValueError("missing collection images or invalid slot")
    manifest = read_object(regular(root / "images" / "manifest.json"))
    image_root = regular(root / "images" / inventory.asset_version, directory=True)
    rows = reviews.read_bytes()
    icons = _reviewed(rows)
    encoder = _encoder()
    signature = sha256()
    mismatches = []
    checked = 0
    for index, eid in enumerate(sorted(inventory.icons), 1):
        if slot is not None and index != slot:
            continue
        icon = icons[eid.split(":")[2].removeprefix(inventory.cards.dataset + "-")]
        if icon.sha256 != inventory.originals[eid] or icon.image_url != inventory.icons[eid]:
            raise ValueError("changed icon review")
        regular(reviews.parent / icon.image)
        signature.update(eid.encode())
        encoded = _webp(reviews.parent, icon)
        for kind in ("detail", "thumb"):
            key = "thumbnail" if kind == "thumb" else kind
            meta = manifest["entries"][eid][key]
            relative_name = f"{kind}/{index:05d}.webp"
            expected = f"/media/entry-images/{inventory.asset_version}/{relative_name}"
            if meta["url"] != expected:
                raise ValueError("wrong icon assignment")
            path = regular(image_root / relative_name)
            if path.stat().st_size > 32 * 1024 * 1024:
                raise ValueError("oversized rendition")
            stored = path.read_bytes()
            signature.update(sha256(stored).digest())
            replayed, width, height = encoded[kind]
            if stored != replayed or (width, height) != (meta["width"], meta["height"]):
                mismatches.append(relative_name)
            checked += 1

    stored_version_matches = None if slot is not None else (
        inventory.asset_version == "ei-" + signature.hexdigest()[:16]
    )
    return {
        "dataset": inventory.cards.dataset, **inventory.versions(), **encoder,
        "review_sha256": sha256(rows).hexdigest(), "slot": slot,
        "originals_checked": checked // 2, "renditions_checked": checked,
        "renditions_matched": checked - len(mismatches), "difference_samples": mismatches[:10],
        "stored_version_matches": stored_version_matches, "authorization": "not_assessed",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--collection", required=True, type=Path)
    parser.add_argument("--reviewed-icons", required=True, type=Path)
    parser.add_argument("--slot", type=int, help="One-based rendition number, e.g. 351 for 00351.webp")
    args = parser.parse_args(argv)
    try:
        report = audit(args.collection, args.reviewed_icons, args.slot)
    except Exception as exc:
        # Image codecs may raise their own exceptions containing private source paths.
        print(json.dumps({"error": "reproduction_incomplete", "reason": type(exc).__name__}))
        return 2
    print(json.dumps(report, sort_keys=True))
    return int(bool(report["difference_samples"]) or report["stored_version_matches"] is False)


if __name__ == "__main__":
    raise SystemExit(main())

"""Fit the original L0 coordinate frame to unmarked PNG maps using local geography crops."""
from __future__ import annotations

import argparse
import base64
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3

import numpy as np
from PIL import Image

LAYERS = {"lands_between": "M00", "underground": "M01", "realm_of_shadow": "M10"}
FILES = {"M00": "Lands Between", "M01": "Lands Between Underground", "M10": "Land of Shadows"}


def references(detail: Path, layer: str) -> Iterator[tuple[int, int, Image.Image]]:
    manifest = json.loads((detail / "current-manifest.json").read_text(encoding="utf-8"))
    build = manifest["active_build_id"]
    database = (detail / manifest["database_path"]).resolve()
    catalogue = (detail / build / "catalog.sqlite3").resolve()
    seen = set()
    with closing(sqlite3.connect(catalogue.as_uri() + "?mode=ro&immutable=1", uri=True)) as catalog:
        owners = dict(catalog.execute("SELECT id, canonical_id FROM member"))
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        rows = db.execute("""
            SELECT entity_id, section_json FROM entry_enrichments
            WHERE build_id=? AND visibility='local_only' AND kind='geography' ORDER BY entity_id
        """, (build,))
        for member, raw in rows:
            if owners.get(member) != member:
                continue
            data = json.loads(raw)["data"]
            points = [p for p in data["positions"] if p["role"] == "reference"]
            for point, image in zip(points, data.get("map_images", ()), strict=True):
                if LAYERS.get(point["map_layer"]) != layer:
                    continue
                _, gx, gz, _ = map(int, point["map_id"][1:].split("_"))
                x = round((gx - 28) * 256 + 128 + point["x"])
                y = round((64 - gz) * 256 + 128 - point["z"])
                if (x, y) in seen:
                    continue
                seen.add((x, y))
                content = base64.b64decode(image["data_uri"].split(",", 1)[1], validate=True)
                with Image.open(io.BytesIO(content)) as crop:
                    if crop.size == (512, 512) and crop.format == "WEBP":
                        yield x, y, crop.convert("L")


def _details(image: Image.Image) -> np.ndarray:
    array = np.asarray(image, dtype=np.float32)
    detail = array.copy()
    for axis in (0, 1):
        detail -= (np.roll(array, 1, axis) + np.roll(array, -1, axis)) * .25
    detail[:2, :] = detail[-2:, :] = detail[:, :2] = detail[:, -2:] = 0
    return detail.clip(-30, 30)


def _locate(grid: np.ndarray, transformed: np.ndarray, shape: tuple[int, int],
            crop: Image.Image) -> tuple[int, int, float]:
    # The existing 512px reference depicts a 768px square at full world resolution.
    ref = _details(crop.resize((96, 96)))
    transform = np.fft.rfft2(ref, s=shape, axes=(0, 1))
    scores = np.fft.irfft2(transformed * transform.conj(), s=shape, axes=(0, 1))
    scores = scores[:grid.shape[0] - 95, :grid.shape[1] - 95]
    y, x = np.unravel_index(scores.argmax(), scores.shape)
    patch = grid[y:y + 96, x:x + 96]
    norm = float((np.sum(ref**2) * np.sum(patch**2))**.5)
    return (int(x) + 48) * 8, (int(y) + 48) * 8, float(scores[y, x]) / max(norm, 1e-8)


def _offset(matrix: np.ndarray, crop: Image.Image, at_x: int, at_y: int, radius: int) -> tuple[float, int, int]:
    half = 96
    sample = _details(crop.crop((192, 192, 320, 320)).resize((half * 2, half * 2), Image.Resampling.BILINEAR))
    norm = max(float(np.sum(sample**2)), 1e-8)
    scores = []
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            y, x = at_y + dy, at_x + dx
            patch = matrix[y - half:y + half, x - half:x + half]
            if patch.shape != sample.shape:
                continue
            score = float(np.sum(sample * patch)) / max((norm * float(np.sum(patch**2)))**.5, 1e-8)
            scores.append((score, dx, dy))
    return max(scores, default=(0., 0, 0))


def _patch(image: Image.Image, crop: Image.Image, x: int, y: int, radius: int):
    side = 104 + radius
    patch = image.crop((x - side, y - side, x + side, y + side))
    return _offset(_details(patch), crop, side, side, radius)


def calibrate(image: Image.Image, samples: list[tuple[int, int, Image.Image]]) -> tuple[dict, dict]:
    if len(samples) < 8 or min(image.size) < 768:
        raise ValueError("insufficient reference coverage")
    grid = _details(image.reduce(8))
    shape = tuple(1 << (size - 1).bit_length() for size in grid.shape)
    transformed = np.fft.rfft2(grid, s=shape, axes=(0, 1))
    samples = sorted(samples, key=lambda pt: -float(_details(pt[2].reduce(5)).std()))
    fit_set = min(12, len(samples) // 2)
    votes = Counter()
    for x, y, ref in samples[:fit_set]:
        u, v, coarse = _locate(grid, transformed, shape, ref)
        if coarse < .25:
            continue
        strength, dx, dy = _patch(image, ref, u, v, 6)
        if strength > .40:
            votes[(x - u - dx, y - v - dy)] += 1
    if not votes or votes.most_common(1)[0][1] * 2 <= fit_set:
        raise ValueError(f"reference crops did not agree on a translation: {votes}")
    (left, top), support = votes.most_common(1)[0]
    matches = [_patch(image, ref, x - left, y - top, 1) for x, y, ref in samples[fit_set:]]
    exact = sum(score >= .30 and dx == 0 and dy == 0 for score, dx, dy in matches)
    aligned = sum(score >= .30 for score, _, _ in matches)
    if aligned < .90 * len(matches) or exact < .85 * len(matches):
        raise ValueError(f"insufficient held-out agreement: {aligned} of {len(matches)}, {exact} exact")
    return {"origin_x": left, "origin_y": top, "scale": 1}, {
        "fit_count": fit_set, "fit_agreement": support, "holdout": len(matches),
        "same_pixel": exact, "within_one": aligned, "width": image.width, "height": image.height,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--detail", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output file")
    offsets = {}
    for layer, stem in FILES.items():
        refs = list(references(args.detail, layer))
        with Image.open(args.source / f"Map - {stem} (Discovered).png") as source:
            if source.format != "PNG" or source.width * source.height > 160_000_000:
                raise ValueError("unexpected map format or size")
            image = source.convert("L")
        offsets[layer], info = calibrate(image, refs)
        print(json.dumps({"layer": layer, **info, **offsets[layer]}), flush=True)
        image.close()
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(offsets, output, indent=2)


if __name__ == "__main__":
    main()

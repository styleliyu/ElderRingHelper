r"""Build a local WebP pyramid from three explicitly named PNGs, without enabling it.

    uv run --offline --no-sync --with pillow==13.0.0 python -B scripts/build_wiki_basemap.py \
        --source MAPS --calibration alignment.json --output NEW_DIRECTORY [--workers 1]
"""
from __future__ import annotations

import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from elden_rag.storage.wiki_basemap import (
    Basemap, LAYERS, MAX_PIXELS, SCHEMA, TILE_SIZE, Layer, calibration, highest_level,
)


SOURCES = {
    "M00": "Map - Lands Between (Discovered).png",
    "M01": "Map - Lands Between Underground (Discovered).png",
    "M10": "Map - Land of Shadows (Discovered).png",
}


def _open_png(path: Path) -> Image.Image:
    # The surface sheet can exceed Pillow's default threshold. Retain a finite cap.
    limit = Image.MAX_IMAGE_PIXELS
    try:
        Image.MAX_IMAGE_PIXELS = MAX_PIXELS
        image = Image.open(path, formats=["PNG"])
    finally:
        Image.MAX_IMAGE_PIXELS = limit
    if image.n_frames != 1:
        image.close()
        raise ValueError("expected a single non-animated PNG")
    return image


def _smaller(image: Image.Image, size: tuple[int, int], mode: str) -> Image.Image:
    # Keep premultiplied RGBA resize buffers small. Six input pixels on each side
    # cover the Lanczos support at a 2:1 reduction, including across tile seams.
    width, height = size
    ratio = image.height / height
    result = Image.new(mode, size)
    for top in range(0, height, 256):
        bottom = min(top + 256, height)
        start, end = top * ratio, min(image.height, bottom * ratio)
        source_top = max(0, math.floor(start) - 6)
        source_bottom = min(image.height, math.ceil(end) + 6)
        box = (0, start - source_top, image.width, end - source_top)
        with image.crop((0, source_top, image.width, source_bottom)) as strip:
            with strip.convert(mode) as pixels:
                with pixels.resize((width, bottom - top), Image.Resampling.LANCZOS, box=box) as band:
                    result.paste(band, (0, top))
    return result


def _encode(tile: Image.Image, mode: str, path: Path) -> str:
    with tile, tile.convert(mode) as pixels, BytesIO() as stream:
        pixels.info.clear()
        pixels.save(stream, format="WEBP", lossless=True, quality=60, method=3, exact=True)
        raw = stream.getvalue()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        output.write(raw)
    return sha256(raw).hexdigest()


def _pyramid(source: Path, root: Path, key: str, alignment: dict, workers: int,
             digests: dict[str, str]) -> Layer:
    image = _open_png(source)
    try:
        layer = Layer(id=key, width=image.width, height=image.height, max_level=highest_level(*image.size), **alignment)
        mode = "RGBA" if image.has_transparency_data else "RGB"
        image.load()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for level in range(layer.max_level, -1, -1):
                pending = deque()
                for name, box in layer.tiles(level):
                    task = pool.submit(_encode, image.crop(box), mode, root / name)
                    pending.append((name, task))
                    if len(pending) == 2 * workers:
                        first, encoded = pending.popleft()
                        digests[first] = encoded.result()
                for name, task in pending:
                    digests[name] = task.result()
                if level:
                    reduced = _smaller(image, layer.size(level - 1), mode)
                    image.close()
                    image = reduced
    finally:
        image.close()
    return layer


def build(source: Path, output: Path, calibration_path: Path, workers: int = 1) -> dict:
    if not 1 <= workers <= 4:
        raise ValueError("workers must be in the range 1..4")
    if any(str(path).startswith(("//", "\\\\")) for path in (source, output, calibration_path)):
        raise ValueError("expected local paths")
    if output.exists() or output.is_symlink():
        raise FileExistsError("output must be new")
    if (source.is_symlink() or not source.is_dir() or not calibration_path.is_file()
            or calibration_path.is_symlink() or calibration_path.stat().st_size > 65536):
        raise ValueError("expected local source and calibration files")
    alignment = calibration(calibration_path.read_bytes())
    available = {p.name: p for p in source.iterdir() if p.name in SOURCES.values()}
    if len(available) != len(SOURCES) or any(p.is_symlink() or not p.is_file() for p in available.values()):
        raise ValueError("all three named PNG files are required")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".wiki-basemap-", dir=output.parent.resolve()) as work:
        stage = Path(work)
        digests: dict[str, str] = {}
        layers = [asdict(_pyramid(available[SOURCES[key]], stage / "tiles", key, alignment[key], workers, digests))
                  for key in LAYERS]
        manifest = {"schema_version": SCHEMA, "dataset_id": "eldenring", "tile_size": TILE_SIZE,
                    "layers": layers, "tiles": digests}
        raw = (json.dumps(manifest, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
        digest = sha256(raw).hexdigest()
        path = stage / "manifest.json"
        path.write_bytes(raw)
        Basemap.read(path, digest)
        output.mkdir(exist_ok=False)
        (stage / "tiles").rename(output / "tiles")
        path.rename(output / "manifest.json")
    return {"manifest": "manifest.json", "sha256": digest, "tile_count": len(digests), "layers": layers}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=1)
    args = parser.parse_args(argv)
    try:
        result = build(args.source, args.output, args.calibration, args.workers)
    except (ValueError, OSError, OverflowError, Image.DecompressionBombError) as exc:
        parser.error(str(exc))
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

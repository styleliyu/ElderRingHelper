"""Content-pinned, local-only tile pyramids. The HTTP reader does not import Pillow."""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import asdict, dataclass
from functools import lru_cache
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import stat
from types import MappingProxyType


SCHEMA = "wiki-basemap-v1"
TILE_SIZE = 512
LAYERS = ("M00", "M01", "M10")
MAX_PIXELS = 1 << 29
_SHA256 = re.compile(r"[0-9a-f]{64}")
_MAX_MANIFEST = 4 * 1024 * 1024
_MAX_TILE = 2 * 1024 * 1024


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def _coordinate(value: object) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("invalid coordinate")
    return float(value)


def calibration(raw: bytes) -> dict[str, dict[str, float]]:
    data = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(data, dict) or set(data) != set(LAYERS):
        raise ValueError("expected all three map layers")
    for key, fields in data.items():
        if not isinstance(fields, dict) or set(fields) != {"origin_x", "origin_y", "scale"}:
            raise ValueError("invalid map calibration fields")
        data[key] = {name: _coordinate(value) for name, value in fields.items()}
        if data[key]["scale"] <= 0:
            raise ValueError("invalid map scale")
    return data


@dataclass(frozen=True)
class Layer:
    id: str
    width: int
    height: int
    origin_x: float
    origin_y: float
    scale: float
    max_level: int

    def __post_init__(self) -> None:
        if (self.id not in LAYERS or not all(type(v) is int and 1 <= v <= 32768 for v in (self.width, self.height))
                or self.width * self.height > MAX_PIXELS or type(self.max_level) is not int
                or self.max_level != highest_level(self.width, self.height)):
            raise ValueError("invalid map dimensions")
        for value in (self.origin_x, self.origin_y, self.scale):
            _coordinate(value)
        if self.scale <= 0:
            raise ValueError("invalid map scale")

    def size(self, level: int) -> tuple[int, int]:
        divisor = 1 << (self.max_level - level)
        return (self.width + divisor - 1) // divisor, (self.height + divisor - 1) // divisor

    def tiles(self, level: int) -> Iterator[tuple[str, tuple[int, int, int, int]]]:
        width, height = self.size(level)
        for top in range(0, height, TILE_SIZE):
            for left in range(0, width, TILE_SIZE):
                key = f"{self.id}/{level}/{left // TILE_SIZE}/{top // TILE_SIZE}.webp"
                yield key, (left, top, min(left + TILE_SIZE, width), min(top + TILE_SIZE, height))


def highest_level(width: int, height: int) -> int:
    return ((max(width, height) - 1) // TILE_SIZE).bit_length()


def _file(path: Path, expected: str, limit: int) -> bytes:
    if (not _SHA256.fullmatch(expected) or not path.is_absolute() or str(path).startswith(("//", "\\\\"))
            or ".." in path.parts or path.is_symlink() or path.resolve(strict=True) != path or not path.is_file()):
        raise ValueError("invalid local map file")
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= limit:
            raise ValueError("invalid local map file")
        raw = stream.read(info.st_size + 1)
    if (len(raw) != info.st_size or not os.path.samestat(info, path.stat())
            or sha256(raw).hexdigest() != expected):
        raise ValueError("unbound local map content")
    return raw


@lru_cache(maxsize=2)
def _decode(raw: bytes) -> tuple[tuple[Layer, ...], Mapping[str, str]]:
    data = json.loads(raw, object_pairs_hook=_unique)
    if (not isinstance(data, dict) or set(data) != {"schema_version", "tile_size", "dataset_id", "layers", "tiles"}
            or data["schema_version"] != SCHEMA or data["dataset_id"] != "eldenring"
            or type(data["tile_size"]) is not int or data["tile_size"] != TILE_SIZE
            or not isinstance(data["layers"], list) or len(data["layers"]) != len(LAYERS)):
        raise ValueError("invalid local map manifest")
    layers = tuple(Layer(**row) for row in data["layers"])
    tiles = data["tiles"]
    if tuple(row.id for row in layers) != LAYERS or not isinstance(tiles, dict):
        raise ValueError("invalid local map layers")
    count = 0
    for layer in layers:
        for level in range(layer.max_level + 1):
            for key, _ in layer.tiles(level):
                digest = tiles.get(key)
                if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
                    raise ValueError("missing or invalid tile")
                count += 1
    if len(tiles) != count:
        raise ValueError("unexpected tile")
    return layers, MappingProxyType(tiles)


@dataclass(frozen=True)
class Basemap:
    root: Path
    revision: str
    layers: tuple[Layer, ...]
    tiles: Mapping[str, str]

    @classmethod
    def read(cls, path: Path, revision: str) -> Basemap:
        # Re-read and pin the file each time, even when a previous parse is cached.
        layers, tiles = _decode(_file(path, revision, _MAX_MANIFEST))
        return cls(path.parent, revision, layers, tiles)

    def metadata(self, build: str) -> dict:
        return {"dataset_id": "eldenring", "build_id": build, "revision": self.revision, "tile_size": TILE_SIZE,
                "layers": [asdict(layer) for layer in self.layers]}

    def tile(self, layer: str, level: str, x: str, y: str) -> bytes:
        key = f"{layer}/{level}/{x}/{y}.webp"
        digest = self.tiles.get(key)
        if digest is None:
            raise ValueError("unknown tile")
        raw = _file(self.root / "tiles" / key, digest, _MAX_TILE)
        if (raw[:4] != b"RIFF" or raw[8:12] != b"WEBP" or raw[12:16] not in (b"VP8 ", b"VP8X", b"VP8L")
                or int.from_bytes(raw[4:8], "little") + 8 != len(raw)):
            raise ValueError("invalid tile")
        return raw

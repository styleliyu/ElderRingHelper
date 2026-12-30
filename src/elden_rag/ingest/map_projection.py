"""Conservative original-game landmark projection, independent of mod markers."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
import math


def project_landmark(area: int, gx: int, gz: int, xyz: Mapping[str, float],
                     conversions: Iterable[Mapping]) -> dict | None:
    """Resolve direct, consistent base anchors; omit ambiguous/chained maps.

    Map tiles have 256 world units per cell and a centre-local origin. Pixel
    coordinates address the original 41 x 41 L0 map texture atlas.
    """
    # Only the map identifier supplies the tile. Position metadata cannot
    # override it or carry an independently unverified layer into the result.
    coordinates = {k: xyz[k] for k in ("x", "y", "z")}
    if not all(math.isfinite(float(v)) for v in coordinates.values()):
        raise ValueError("non-finite map position")
    destinations = []
    if area in (60, 61):
        destinations.append((area, gx, gz, coordinates))
    else:
        for row in conversions:
            if (int(row["srcAreaNo"]), int(row["srcGridXNo"]), int(row["srcGridZNo"])) != (area, gx, gz):
                continue
            if row["isBasePoint"] not in (0, 1, "0", "1"):
                raise ValueError("invalid base point flag")
            if not int(row["isBasePoint"]) or int(row["dstAreaNo"]) not in (60, 61):
                continue
            moved = {k: float(v) - float(row["srcPos" + k.upper()]) + float(row["dstPos" + k.upper()])
                     for k, v in coordinates.items()}
            if not all(math.isfinite(v) for v in moved.values()):
                raise ValueError("non-finite projected position")
            destinations.append((int(row["dstAreaNo"]), int(row["dstGridXNo"]), int(row["dstGridZNo"]), moved))
    results = []
    for target_area, tx, tz, point in destinations:
        results.append({"area": target_area, "grid_x": tx, "grid_z": tz, **point,
                        "pixel_x": tx * 256 + 128 + point["x"] - 7168,
                        "pixel_y": 16640 - (tz * 256 + 128 + point["z"])})
    if not results:
        return None
    first = results[0]
    if any(r["area"] != first["area"] or not (0 <= r["pixel_x"] < 10496 and 0 <= r["pixel_y"] < 10496)
           for r in results):
        return None
    # A middle anchor can be close to both extremes even when they disagree.
    if len(results) > 1:
        for key in ("pixel_x", "pixel_y", "y"):
            values = [r[key] for r in results]
            if max(values) - min(values) > 0.1:
                return None
    return first

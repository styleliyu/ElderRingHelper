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
    if not all(math.isfinite(float(xyz[k])) for k in ("x", "y", "z")):
        raise ValueError("non-finite map position")
    destinations = []
    if area in (60, 61):
        destinations.append((area, gx, gz, dict(xyz)))
    else:
        for row in conversions:
            if (int(row["srcAreaNo"]), int(row["srcGridXNo"]), int(row["srcGridZNo"])) != (area, gx, gz):
                continue
            if not int(row["isBasePoint"]) or int(row["dstAreaNo"]) not in (60, 61):
                continue
            moved = {k: float(xyz[k]) - float(row["srcPos" + k.upper()]) + float(row["dstPos" + k.upper()]) for k in ("x", "y", "z")}
            destinations.append((int(row["dstAreaNo"]), int(row["dstGridXNo"]), int(row["dstGridZNo"]), moved))
    results = []
    for target_area, tx, tz, point in destinations:
        results.append({"area": target_area, "grid_x": tx, "grid_z": tz, **point,
                        "pixel_x": tx * 256 + 128 + point["x"] - 7168,
                        "pixel_y": 16640 - (tz * 256 + 128 + point["z"])})
    if not results:
        return None
    first = results[0]
    if any(r["area"] != first["area"] or any(abs(r[k] - first[k]) > 0.1 for k in ("pixel_x", "pixel_y", "y")) for r in results[1:]):
        return None
    if not (0 <= first["pixel_x"] < 10496 and 0 <= first["pixel_y"] < 10496):
        return None
    return first

"""Admit mod marker positions only when the original game independently agrees."""
from __future__ import annotations

from collections import defaultdict
import math
import re
from typing import Iterable


def vanilla_map(map_id: str) -> bool:
    match = re.fullmatch(r"m(\d{2})_(\d{2})_(\d{2})_(\d{2})", map_id)
    if not match:
        return False
    area = int(match[1])
    return area == 60 or 10 <= area < 20 or 30 <= area < 40


def verify_vanilla_markers(markers: Iterable[dict], treasures: Iterable[dict],
                           *, tolerance: float = 0.05) -> tuple[list[dict], dict]:
    if not math.isfinite(tolerance) or not 0 < tolerance <= 0.1:
        raise ValueError('coordinate tolerance must be within (0, 0.1]')
    native = defaultdict(list)
    for treasure in treasures:
        if vanilla_map(treasure['map_id']):
            native[int(treasure['lot'])].append(treasure)
    accepted, rejected = [], defaultdict(int)
    for marker in markers:
        if marker['lot_type'] != 1:
            rejected['not_map_item_lot'] += 1
            continue
        fields = marker['fields']
        area = int(fields.get('areaNo', 0))
        map_id = f"m{area:02}_{int(fields.get('gridXNo', 0)):02}_{int(fields.get('gridZNo', 0)):02}_00"
        if not vanilla_map(map_id):
            rejected['outside_vanilla_scope'] += 1
            continue
        if not all('pos' + axis in fields for axis in ('X', 'Y', 'Z')):
            rejected['missing_position'] += 1
            continue
        matches = []
        for treasure in native.get(marker['lot_id'], []):
            # Map content variants 00/01/02 share a tile but not distinct grids.
            if treasure['map_id'][:9] != map_id[:9]:
                continue
            point = treasure.get('position') or {}
            if all(axis.lower() in point and math.isfinite(float(point[axis.lower()]))
                   and abs(float(point[axis.lower()]) - fields['pos' + axis]) <= tolerance
                   for axis in ('X', 'Y', 'Z')):
                matches.append(treasure)
        if not matches:
            rejected['no_original_position_match'] += 1
            continue
        # The content builder expands this object into a pickup. Only the
        # three coordinates above have been independently matched.
        if any(set(row['position']) != {'x', 'y', 'z'} for row in matches):
            rejected['unexpected_position_fields'] += 1
            continue
        unique = {(r['map_id'], r['part'], tuple(sorted(r['position'].items()))) for r in matches}
        if len(unique) != 1:
            rejected['ambiguous_original_instance'] += 1
            continue
        accepted.append({'marker_id': marker['row_id'], 'lot_id': marker['lot_id'],
                         'original': matches[0], 'tolerance': tolerance})
    return accepted, {'accepted': len(accepted), 'rejected': dict(rejected),
                      'scope': 'vanilla_lands_between', 'position_source': 'original_game_instance'}

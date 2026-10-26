"""Explicit Mod weapon derivations, without vanilla affinity offsets or names."""
from __future__ import annotations

from collections import defaultdict
from typing import Any


def affinity_groups(table: Any, names: dict[str, str], issues: list[dict]) -> dict[str, tuple[str, str]]:
    candidates: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for key, row in table.rows.items():
        base_id = str(row.values.get("originEquipWep", -1))
        if key == base_id or key not in names or base_id not in names:
            continue
        base = table.rows.get(base_id)
        if base is None or base.values.get("originEquipWep") != int(base_id):
            continue
        # All available reinforcement origins must identify the same root.
        if (row.values.get("wepType") != base.values.get("wepType")
                or base.values.get("wepType") in {81, 83, 85, 86}
                or any(row.values.get(f"originEquipWep{i}", -1) not in {-1, int(base_id)} for i in range(1, 26))):
            continue
        # The displayed modifier is sourced from this Mod's actual name. Its
        # extended affinities do not share the vanilla category/label mapping.
        base_name, name = names[base_id], names[key]
        if not name.endswith(base_name) or name == base_name:
            continue
        modifier = name[:-len(base_name)].strip()
        if not modifier:
            continue
        candidates[base_id].append((key, modifier))
    result = {}
    for root, members in candidates.items():
        labels = [label for _, label in members]
        if len(labels) != len(set(labels)):
            issues.append({"kind": "affinity_labels_ambiguous", "root": root})
            continue
        result[root] = (root, "standard")
        result.update({key: (root, label) for key, label in members})
    return result

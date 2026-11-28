"""Explicit Mod weapon derivations, without vanilla affinity offsets or names."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

# Reviewed against this Mod's EquipParamWeapon: all available originEquipWep
# references point to 18110000; the base is type 3, derivatives type 29. The
# independently rooted 18115000 remains separate. No global type guard is relaxed.
REVIEWED_DERIVATIONS = {
    "18110000": ("守卫枪剑", "守卫剑枪", 3, 29),
}


def _common_suffix(values: list[str]) -> str:
    if len(values) < 2:
        return ""
    shortest = min(values, key=len)
    length = 0
    for index in range(1, len(shortest) + 1):
        char = shortest[-index]
        if all(value[-index] == char for value in values):
            length = index
        else:
            break
    return shortest[-length:] if length else ""


def affinity_groups(
    table: Any,
    names: dict[str, str],
    issues: list[dict],
    names_en: dict[str, str] | None = None,
) -> dict[str, tuple[str, str]]:
    candidates: dict[str, list[tuple[str, str]]] = defaultdict(list)
    english_candidates: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for key, row in table.rows.items():
        base_id = str(row.values.get("originEquipWep", -1))
        if key == base_id or key not in names or base_id not in names:
            continue
        base = table.rows.get(base_id)
        if base is None or base.values.get("originEquipWep") != int(base_id):
            continue
        # All available reinforcement origins must identify the same root.
        reviewed = REVIEWED_DERIVATIONS.get(base_id)
        exception = bool(reviewed and names[base_id] == reviewed[0]
                         and names[key].endswith(reviewed[1])
                         and base.values.get("wepType") == reviewed[2]
                         and row.values.get("wepType") == reviewed[3])
        if ((row.values.get("wepType") != base.values.get("wepType") and not exception)
                or base.values.get("wepType") in {81, 83, 85, 86}
                or any(row.values.get(f"originEquipWep{i}", -1) not in {-1, int(base_id)} for i in range(1, 26))):
            continue
        # The displayed modifier is sourced from this Mod's actual name. Its
        # extended affinities do not share the vanilla category/label mapping.
        base_name, name = (reviewed[1] if exception else names[base_id]), names[key]
        if name.endswith(base_name) and name != base_name:
            modifier = name[:-len(base_name)].strip()
            if modifier:
                candidates[base_id].append((key, modifier))
            continue
        if name.startswith(f"{base_name}（") and name.endswith("）"):
            modifier = name[len(base_name) + 1:-1].strip()
            if modifier:
                candidates[base_id].append((key, modifier))
            continue
        if names_en and key in names_en and base_id in names_en:
            en_name, base_en = names_en[key], names_en[base_id]
            if en_name != base_en and en_name.endswith(" " + base_en):
                en_modifier = en_name[:-len(base_en)].strip()
                if en_modifier:
                    english_candidates[base_id].append((key, name, en_modifier))
    for root, members in english_candidates.items():
        suffix = _common_suffix([zh_name for _, zh_name, _ in members])
        zh_modifiers = [zh_name[:-len(suffix)].strip() for _, zh_name, _ in members] if len(suffix) >= 2 else []
        use_zh = bool(zh_modifiers) and all(zh_modifiers) and len(zh_modifiers) == len(set(zh_modifiers))
        for index, (key, _, en_modifier) in enumerate(members):
            candidates[root].append((key, zh_modifiers[index] if use_zh else en_modifier))
    result = {}
    for root, members in candidates.items():
        labels = [label for _, label in members]
        if len(labels) != len(set(labels)):
            issues.append({"kind": "affinity_labels_ambiguous", "root": root})
            continue
        result[root] = (root, "standard")
        result.update({key: (root, label) for key, label in members})
    return result

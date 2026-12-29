"""Browse presets for the local vanilla 1.17.1 map, keyed by article identity."""
from __future__ import annotations

from typing import Literal


LootView = Literal[
    "all", "compact", "gear", "magic", "upgrades", "common",
    "growth", "stones", "gloveworts", "tears", "fragments", "cookbooks", "bearings",
]


def _goods(*ids: int) -> frozenset[str]:
    return frozenset(f"er:goods:{key}" for key in ids)

# Frequent crafting ingredients only. Route counts include shops and duplicate
# sources, so a large count alone must never hide a rare or progression item.
_COMMON = _goods(
    15000, 15020, 15030, 15100, 15340, 15341,
    20650, 20680, 20720, 20760, 20775, 20802,
    2020001, 2020002, 2020003,
)
_BLESSINGS_AND_FLASKS = _goods(10010, 10020, 2010000, 2010100)
_STONES = _goods(*range(10100, 10108), 10140, *range(10160, 10169), 10200)
_GLOVEWORTS = _goods(*range(10900, 10920))
_MATERIALS = {
    "upgrades": _BLESSINGS_AND_FLASKS | _STONES | _GLOVEWORTS,
    "stones": _STONES,
    "gloveworts": _GLOVEWORTS,
}
# Gaps are intentional. A translated name or an unused slot is not evidence of membership.
_ITEMS = {
    "fragments": _goods(*range(8600, 8619), *range(2008600, 2008605)),
    "tears": _goods(11000, 11001, 11002, 11004, *range(11006, 11017), *range(11018, 11032),
                    *range(2011000, 2011080, 10)),
    "bearings": _goods(*range(8910, 8914), *range(8915, 8934), *range(8935, 8949),
                       *range(8951, 8966), *range(2008900, 2008910)),
    "cookbooks": _goods(
        *range(9300, 9304), *range(9305, 9314), *range(9320, 9324), *range(9325, 9332),
        *range(9340, 9349), 9360, 9361, 9363, 9364, 9365, 9380, *range(9383, 9393),
        *range(9400, 9404), 9420, 9421, 9422, 9423, 9440, 9441, *range(2009307, 2009333),
        *range(2009334, 2009346),
    ),
}
_SLOTS = _goods(10030, 10040)


def matches_loot(view: LootView, article: str, kind: str) -> bool:
    if view == "all":
        return True
    if view in ("compact", "common"):
        common = kind == "material" and article in _COMMON
        return common if view == "common" else not common
    if view in _MATERIALS:
        return kind == "material" and article in _MATERIALS[view]
    if view in _ITEMS:
        return kind == "item" and article in _ITEMS[view]
    if view == "growth":
        return ((kind == "material" and article in _BLESSINGS_AND_FLASKS)
                or (kind == "consumable" and article in _SLOTS))
    if view == "gear":
        return kind in {"weapon", "shield", "armor", "talisman", "ash_of_war"}
    if view == "magic":
        return kind in {"sorcery", "incantation", "spirit_ash"}
    raise ValueError("invalid map loot view")

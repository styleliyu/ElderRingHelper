"""Withdraw superseded filter claims on the shared, pinned vanilla readers.

Only the IDs and original filter columns are needed here. A public request must
never consult local proof files or import replacement methods, sellers or places.
"""
from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from elden_rag.storage.acquisition_repairs import (
    AcquisitionRepairs, _SHOP_REVIEWS, _digest, _pair, _withdrawn_pickups,
)

if TYPE_CHECKING:
    from elden_rag.storage.repository import ReadOnlyRepository


# Negative review decisions on 1.17.1. The row digest binds each source ID to
# its exact member, acquisition ID, method and region on both mounted readers.
_PICKUPS = (
    7770000, 7770019, 7770023, 7770062, 7770075, 7770107, 7770161, 7770162, 7770165,
    7770624, 7770906, 7770907, 7770908, 7770909, 7770911, 7770913, 7771482, 7771483,
    7771545, 7771547, 7771548, 7771549, 7771550, 7772033, 7772060, 7772061, 7772076,
    7772092, 7772102, 7772119, 7772193, 7772200, 7772201, 7772202, 7772203, 7772204,
    7772205, 7772206, 7772207, 7772208, 7772210, 7772211, 7772231, 7772234, 7772250,
    7772263, 7772276, 7772293, 7772336, 7772340, 7772429, 7772445, 7772449, 7772687,
    7772819, 7772820, 7772821, 7772868, 7772869, 7772985, 7772986, 7772987, 7772989,
    7773017, 7773072, 7773086, 7773087, 7773097, 7773208, 7773257, 7773258, 7773333,
    7773334, 7773427, 7773428, 7773429, 7773430, 7773494, 7773495, 7773539, 7773701,
    7773702, 7773729, 7773732, 7773749, 7773759, 7773766, 7773767, 7773768, 7773769,
    7773770, 7773771, 7773772, 7773773, 7773774, 7773775, 7773776, 7773777, 7773778,
    7773779, 7773780, 7773781, 7773782, 7773783, 7773919, 7774021, 7774113, 7774114, 7774176,
    7774203, 7774217, 7774227, 7774267, 7774270, 7774310, 7774368, 7774412, 7774420,
    7774421, 7774430, 7774463, 7774464,
)
_MENUS = (7770455, 7770457, 7770459, 7770506, 7770517, 7770518)
_ROWS = "853732efb22040e9876a909ed9ac807590862c4070505dd8402516af0d63084b"


def _filters(repo: ReadOnlyRepository) -> list[tuple[str, str, str, str]]:
    ids = [*map(str, _PICKUPS), *map(str, _MENUS), *(r[1] for r in _SHOP_REVIEWS)]
    placeholders = ",".join("?" for _ in ids)
    rows = repo._ro_conn().execute(f"""
        SELECT acquisition_id, entity_id, region, acquisition_type
        FROM main.acquisitions WHERE build_id=? AND acquisition_id LIKE 'er-ap:%'
          AND source_record_id IN ({placeholders}) ORDER BY acquisition_id
    """, (repo.build_id, *ids))
    return [tuple(row) for row in rows]


def public_filter_omissions(rag: ReadOnlyRepository, detail: ReadOnlyRepository) -> AcquisitionRepairs | None:
    """A shared index can lose a filter assertion, never gain one from private corrections."""
    try:
        if not _pair(rag, detail):
            return None
        rows = _filters(rag)
        if _digest(rows) != _ROWS or rows != _filters(detail):
            return None
    except (AttributeError, IndexError, KeyError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error):
        return None

    excluded = frozenset(f"er-ap:{source}:{slot}:{member}" for member, source, slots, *_ in _SHOP_REVIEWS
                         for slot in slots)
    menus = {str(source) for source in _MENUS}
    masked = frozenset(key for key, _, _, method in rows if method == "merchant" and key.split(":")[1] in menus)
    pickups = {key: (member, region) for key, member, region, method in rows if method == "pickup"}
    # Each misattributed shop group includes its independent control. Kalé's
    # entry still supports the same region and method for the crafting kit.
    lost, retained = set(), set()
    for key, member, region, method in rows:
        if method == "merchant":
            (lost if key in excluded or key in masked else retained).add((member, region))
    withdrawn = _withdrawn_pickups(rag, detail, filters_only=True)
    return AcquisitionRepairs(
        replacements={}, excluded=excluded.union(withdrawn), by_id={}, by_entity={}, _originals={},
        removed_merchant_regions=frozenset(lost - retained),
        withheld_pickups=pickups | withdrawn, withheld_merchant_places=masked,
    )

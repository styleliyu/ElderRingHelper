"""Pair duplicate vanilla shop sources without changing either acquisition."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
import json
import re
from typing import Any

from elden_rag.storage.map_routes import acquisition_evidence


_Row = dict[str, Any]
_ID = re.compile(r"(?:er-ap:[0-9]+|p10-shop):(?P<slot>[0-9]+):er:[a-z_]+:[0-9]+")
_PLACES = ("region", "region_zh", "location", "location_zh")
_TERMS = ("source_entity_id", "earliest_stage", "is_repeatable", "prerequisites", "requirements")


def _sources(row: _Row, located: bool) -> dict[str, _Row] | None:
    if not acquisition_evidence(row):
        return None
    refs = {ref["source_id"]: ref for ref in row["source_refs"]}
    if len(refs) != len(row["source_refs"]):
        return None
    locations = refs.pop("er_archipelago_locations", None)
    if set(refs) != {"local_regulation", "p10_archipelago_vanilla_tables"}:
        return None
    revision = refs["p10_archipelago_vanilla_tables"].get("revision")
    if not isinstance(revision, str) or not revision.strip():
        return None
    if located != bool(locations) or (locations and locations.get("revision") != revision):
        return None
    regulation = refs["local_regulation"].get("revision")
    return refs if isinstance(regulation, str) and regulation.strip() else None


def _same_terms(first: _Row, second: _Row, slot: str) -> bool:
    # Only the rune-price projection attests the slot. A shared stock flag or price is insufficient.
    payment = first.get("requirements")
    if not isinstance(payment, list) or len(payment) != 1 or not isinstance(payment[0], dict):
        return False
    cost = payment[0]
    if (cost.get("currency") != "runes" or type(cost.get("quantity")) is not int or cost["quantity"] < 0
            or cost.get("evidence_id") != f"ShopLineupParam:{slot}:value"):
        return False
    try:
        # Keep JSON booleans distinct from 0/1, including in nested conditions.
        return json.dumps([first[k] for k in _TERMS], sort_keys=True, allow_nan=False) == json.dumps(
            [second[k] for k in _TERMS], sort_keys=True, allow_nan=False,
        )
    except (KeyError, TypeError, ValueError):
        return False


def shop_counterparts(rows: Iterable[dict[str, Any]]) -> dict[str, str]:
    """Map each bare shop ID to its unique located counterpart in the full candidate set."""
    groups: dict[str, list[_Row]] = defaultdict(list)
    for row in rows:
        key = row.get("acquisition_id")
        if row.get("acquisition_type") == "merchant" and isinstance(key, str) and (match := _ID.fullmatch(key)):
            groups[match["slot"]].append(row)

    result = {}
    for slot, group in groups.items():
        if len(group) != 2:
            continue
        located, bare = sorted(group, key=lambda row: row["acquisition_id"])
        member = located.get("entity_id")
        record = located.get("source_record_id")
        if (located["acquisition_id"] != f"er-ap:{record}:{slot}:{member}"
                or bare["acquisition_id"] != f"p10-shop:{slot}:{member}"
                or not re.fullmatch(r"shop_rows\.tsv:[0-9]+", str(bare.get("source_record_id")))
                or bare.get("entity_id") != member
                or not located.get("build_id") or located["build_id"] != bare.get("build_id")
                or located.get("game_version") != bare.get("game_version")
                or any(row.get("local_param_row_id") != slot for row in group)
                or not any(isinstance(located.get(k), str) and located[k].strip() for k in _PLACES)
                or any(bare.get(k) is not None for k in _PLACES)):
            continue
        refs = _sources(located, True)
        if refs and refs == _sources(bare, False) and _same_terms(located, bare, slot):
            result[bare["acquisition_id"]] = located["acquisition_id"]
    return result

"""Match parameter routes independently of display text and external record IDs."""
from collections import defaultdict
from collections.abc import Mapping
from typing import Any

_SHOP_METHODS = frozenset({"merchant", "remembrance_exchange", "dragon_communion_exchange", "ash_duplication"})
_SLOTS = frozenset("12345678")
_MAP_METHODS = frozenset({"pickup", "map_lot", "chest", "boss_reward"})


def same_route_origin(mod: Mapping[str, Any], base: Mapping[str, Any]) -> bool:
    if mod["entity_id"] != base["entity_id"]:
        return False
    row = str(mod.get("local_param_row_id") or "")
    if not row or row != str(base.get("local_param_row_id") or ""):
        return False
    record = str(mod.get("source_record_id") or "")
    parts = record.split(":")
    method = mod["acquisition_type"]
    if method in _SHOP_METHODS:
        if base["acquisition_type"] not in _SHOP_METHODS or record != f"ShopLineupParam:{row}":
            return False
    else:
        if method == "enemy_drop":
            table = "ItemLotParam_enemy"
            if base["acquisition_type"] != method:
                return False
        elif method in _MAP_METHODS and base["acquisition_type"] in _MAP_METHODS:
            table = "ItemLotParam_map"
        else:
            return False
        if len(parts) != 3 or parts[:2] != [table, row] or parts[2] not in _SLOTS:
            return False
    if record != base.get("source_record_id") and record not in (base.get("source_tags") or ()):
        # Older er-ap projections store only the external ID. A cleaned join must
        # have independently resolved this exact product, slot and place first.
        if not (mod.get("reviewed_place_id") == base.get("acquisition_id")
                and mod.get("location") and mod["location"] == base.get("location")
                and mod.get("region") == base.get("region")):
            return False
    if base.get("source_entity_id") and mod.get("source_entity_id") != base["source_entity_id"]:
        return False
    old_flag, new_flag = base.get("source_flag_id"), mod.get("source_flag_id")
    if old_flag and not new_flag:
        return False
    return method in _SHOP_METHODS or str(old_flag or "") == str(new_flag or "")


def attach_reviewed_places(
    routes: list[dict[str, Any]],
    reviewed: list[dict[str, Any]],
    identities: dict[str, dict[str, Any]],
) -> None:
    """Bind cleaned external places to matched parameter slots, even on older baselines."""
    candidates: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for place in reviewed:
        if place["verification_status"] != "verified_item_id_with_derived_region":
            continue
        for tag in place["source_tags"]:
            if tag.startswith(("ItemLotParam_map:", "ShopLineupParam:")):
                candidates[place["entity_id"], tag].append(place)
    for route in routes:
        eid = route["entity_id"]
        identity = identities.get(eid, {})
        if (identity.get("mapping_status") != "matched" or identity.get("original_entity_id") != eid
                or identity.get("replacement_of") or route.get("location") or route.get("region")):
            continue
        places = [
            item for item in candidates.get((eid, route["source_record_id"]), ())
            if same_route_origin(route, item)
        ]
        if len(places) != 1:
            continue
        place = places[0]
        route["region"] = place["region"]
        route["location"] = place["location"]
        if route["acquisition_type"] == "map_lot":
            route["acquisition_type"] = place["acquisition_type"]
        route["reviewed_place_id"] = place["acquisition_id"]
        route["source_tags"].append(place["acquisition_id"])
        route["source_refs"] = [*route["source_refs"], *place["source_refs"]]


def attach_enemy_providers(
    routes: list[dict[str, Any]],
    base_routes: Mapping[str, list[dict[str, Any]]],
    identities: dict[str, dict[str, Any]],
) -> None:
    """A P10 provider is usable only when the same NPC rows still award the same slot."""
    for route in routes:
        if route["acquisition_type"] != "enemy_drop" or route.get("source_entity_id"):
            continue
        eid = route["entity_id"]
        if identities.get(eid, {}).get("mapping_status") != "matched":
            continue
        npc_rows = {tag for tag in route["source_tags"] if tag.startswith("npc_param:")}
        if not npc_rows:
            continue
        _, row, slot = route["source_record_id"].split(":")
        providers = set()
        for base in base_routes.get(eid, ()):
            provider = base.get("source_entity_id")
            if not provider or identities.get(provider, {}).get("mapping_status") != "matched":
                continue
            if base["acquisition_id"] != f"p10-enemy:{provider}:{row}:{slot}:{eid}":
                continue
            if npc_rows.intersection(base["source_tags"]):
                providers.add(provider)
        if len(providers) == 1:
            route["source_entity_id"] = providers.pop()
            route["source_tags"] = [tag for tag in route["source_tags"] if tag != "unnamed_npc"]

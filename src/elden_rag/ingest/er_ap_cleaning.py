"""Slot-aware, product-verified er-ap acquisition cleaning and structured auditing.

Fixes three root causes in legacy P0 er-ap ingestion:
1. Same-flag multi-row ItemLot collisions (e.g. Dragon Greatclaw vs Dragonclaw Shield,
   Gargoyle's Greatsword vs Gargoyle's Twinblade, Winged Serpent Helm vs Flame Spear)
   where dict comprehension overwrote earlier rows.
2. Multi-row SHOP_ROW_IDS / multi-slot ItemLot broadcasts where a single item description
   (e.g. Thawfrost Boluses) was fanned out onto unrelated products (e.g. Dragonice).
3. Unverified coordinate-proximity landmark contradictions (e.g. Farum Azula + near
   Starscourge Radahn) and mixed-item strings leaking into public locations.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
import re
from typing import Any

ITEM_LOT_PREFIXES: dict[int, str] = {
    1: "goods",
    2: "weapon",
    3: "protector",
    4: "accessory",
    5: "gem",
}

SHOP_PREFIXES: dict[int, str] = {
    0: "weapon",
    1: "protector",
    2: "accessory",
    3: "goods",
    4: "gem",
}

_SWEEP_NOTE_RE = re.compile(r"\s*(?:\(sweep[^)]*\)|,\s*may be sweep-granted by .*$)", re.IGNORECASE)
_MAP_TILE_RE = re.compile(r"\s*\(?\bm\d{2}(?:_\d{2}){1,3}\b\)?", re.IGNORECASE)
_SOURCE_FLAG_RE = re.compile(r"\s*\[[^\]]*\]\s*$")
_LEADING_TAG_RE = re.compile(r"^\[[^\]]+\]\s*")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")
_TRAILING_QTY_RE = re.compile(r"(?:\s*[x×]\s*\d+|\s*\+\d+|\s*\(\d+\))+$", re.IGNORECASE)
_COORD_ESTIMATE_RE = re.compile(
    r"(?:\b(?:near|around|north of|south of|east of|west of|above|below|by)\s+[^,;()]+|\(region unconfirmed\)|\b\d+\s*m\b)",
    re.IGNORECASE,
)

# Landmarks whose canonical region is strictly known; if paired with a conflicting
# er-ap region header (e.g. Farum Azula + near Starscourge Radahn), strip the
# contradictory proximity estimate from the public location and log to audit.
_LANDMARK_CANONICAL_REGIONS: dict[str, frozenset[str]] = {
    "starscourge radahn": frozenset({"caelid", "wailing dunes", "redmane castle"}),
    "malenia": frozenset({"haligtree", "elphael"}),
    "morgott": frozenset({"leyndell", "ashen capital"}),
    "godrick": frozenset({"stormveil", "limgrave"}),
    "rennala": frozenset({"liurnia", "raya lucaria academy"}),
    "rykard": frozenset({"mt. gelmir", "volcano manor"}),
    "fire giant": frozenset({"mountaintops", "mountaintops of the giants", "flame peak"}),
    "mohg": frozenset({"mohgwyn"}),
    "maliketh": frozenset({"farum azula", "crumbling farum azula"}),
}


def clean_er_ap_text(description: str) -> str:
    return _MAP_TILE_RE.sub("", _SOURCE_FLAG_RE.sub("", _SWEEP_NOTE_RE.sub("", description))).strip()


def normalize_item_label(value: str | None) -> str:
    if not value:
        return ""
    text = _LEADING_TAG_RE.sub("", value.strip())
    text = _TRAILING_QTY_RE.sub("", text).strip()
    text = re.sub(r"^ash of war:\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^战灰[：:]\s*", "", text)
    return _NON_ALNUM_RE.sub("", text.casefold())


def parse_er_ap_description(region: str, raw_description: str) -> dict[str, str | None]:
    """Split an er-ap location string into structured audit components."""
    cleaned = clean_er_ap_text(raw_description)
    body = cleaned.split(" :: ", 1)[1].strip() if " :: " in cleaned else cleaned
    described_item: str | None = None
    provider_or_place: str | None = None
    if " - " in body:
        left, right = body.split(" - ", 1)
        described_item = _LEADING_TAG_RE.sub("", left.strip()).strip() or None
        provider_or_place = right.strip() or None
    else:
        provider_or_place = body or None

    coord_match = _COORD_ESTIMATE_RE.search(provider_or_place or "")
    coord_estimate = coord_match.group(0).strip() if coord_match else None
    return {
        "region": region,
        "described_item": described_item,
        "provider_or_place": provider_or_place,
        "coord_estimate": coord_estimate,
        "raw_description": cleaned,
    }


def _has_region_landmark_conflict(region: str, place_text: str | None) -> str | None:
    if not place_text:
        return None
    region_norm = region.strip().casefold()
    place_norm = place_text.casefold()
    for landmark, allowed_regions in _LANDMARK_CANONICAL_REGIONS.items():
        if landmark in place_norm and not any(r in region_norm or region_norm in r for r in allowed_regions):
            return landmark
    return None


def _entity_label_keys(entity: Mapping[str, Any]) -> set[str]:
    keys: set[str] = set()
    for field in ("name_en", "name_zh"):
        norm = normalize_item_label(entity.get(field))
        if norm:
            keys.add(norm)
    return keys


def _item_matches_entity(described_item: str | None, entity: Mapping[str, Any]) -> bool:
    if not described_item:
        return False
    desc_norm = normalize_item_label(described_item)
    if not desc_norm:
        return False
    entity_keys = _entity_label_keys(entity)
    if desc_norm in entity_keys:
        return True
    # Allow exact plural/singular suffix match for consumables/ammo (e.g. Boluses)
    for key in entity_keys:
        if desc_norm.rstrip("s") == key.rstrip("s") and len(desc_norm) >= 4:
            return True
    return False


def _acquisition_method(tags: Sequence[str], lot_kind: str | None, *, has_shop_rows: bool = False) -> str:
    tag_set = {str(t).casefold() for t in tags}
    if "shop" in tag_set or has_shop_rows:
        return "merchant"
    if "boss" in tag_set:
        return "boss_reward"
    if lot_kind == "enemy" or "enemy_drop" in tag_set:
        return "enemy_drop"
    if lot_kind == "map":
        return "pickup"
    return "unknown"


def _valid_lot_slots(row: Mapping[str, Any], explicit_slots: Sequence[int] | None) -> list[tuple[int, str]]:
    """Extract valid (slot, entity_id) pairs while filtering zero-weight placeholder slots."""
    slots = list(explicit_slots) if explicit_slots else list(range(1, 9))
    has_any_weight_col = any(f"lotItemBasePoint{s:02d}" in row for s in slots)
    weighted_hits: list[tuple[int, str]] = []
    all_hits: list[tuple[int, str]] = []
    for slot in slots:
        suffix = f"{slot:02d}"
        try:
            cat = int(row.get(f"lotItemCategory{suffix}", "-1"))
            item_id = int(row.get(f"lotItemId{suffix}", "0") or "0")
        except (TypeError, ValueError):
            continue
        prefix = ITEM_LOT_PREFIXES.get(cat)
        if not prefix or item_id <= 0:
            continue
        eid = f"er:{prefix}:{item_id}"
        all_hits.append((slot, eid))
        if has_any_weight_col:
            try:
                base_pt = int(row.get(f"lotItemBasePoint{suffix}", "0") or "0")
                cum_pt = int(row.get(f"cumulateLotPoint{suffix}", "0") or "0")
            except (TypeError, ValueError):
                base_pt, cum_pt = 0, 0
            if base_pt > 0 or cum_pt > 0:
                weighted_hits.append((slot, eid))
    return weighted_hits if has_any_weight_col else all_hits


def _compose_product_location(
    *,
    region: str,
    entity: Mapping[str, Any],
    provider_or_place: str | None,
    conflict_landmark: str | None,
) -> str:
    product_name = str(entity.get("name_en") or entity.get("name_zh") or entity["entity_id"])
    if conflict_landmark or not provider_or_place:
        return f"{region} :: {product_name}"
    return f"{region} :: {product_name} - {provider_or_place}"


def build_cleaned_er_ap_acquisitions(
    *,
    entities: Sequence[Mapping[str, Any]],
    locations: Mapping[str, Sequence[tuple[str, int, int]]],
    location_tags: Mapping[int, Sequence[str]],
    shop_row_ids: Mapping[str, Sequence[int | str]],
    check_lots: Mapping[str, Mapping[str, Mapping[str, Any]]],
    lot_rows: Mapping[str, Mapping[str, Mapping[str, Any]]],
    shop_rows: Mapping[str, Mapping[str, Any]],
    source_refs: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Generate slot- and product-verified er-ap acquisition records plus per-item audit log."""
    entity_by_id = {str(e["entity_id"]): e for e in entities}

    # Preserve ALL ItemLot rows sharing a getItemFlagId (never overwrite earlier rows!).
    lot_rows_by_flag: dict[str, dict[str, list[str]]] = {"map": defaultdict(list), "enemy": defaultdict(list)}
    for kind in ("map", "enemy"):
        for row_id, row in sorted(lot_rows.get(kind, {}).items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0):
            flag = row.get("getItemFlagId")
            if flag not in {None, "", "0"}:
                lot_rows_by_flag[kind][str(flag)].append(str(row_id))

    records: list[dict[str, Any]] = []
    audit_entries: list[dict[str, Any]] = []
    stats: Counter[str] = Counter()
    method_counts: Counter[str] = Counter()
    seen_acq_ids: set[str] = set()

    for region, rows in locations.items():
        for raw_desc, external_location_id, flag_id in rows:
            stats["source_locations"] += 1
            ext_id_str = str(external_location_id)
            flag_key = str(flag_id)
            tags = list(location_tags.get(external_location_id) or location_tags.get(ext_id_str) or ())
            shop_ids_for_loc = list(shop_row_ids.get(ext_id_str) or shop_row_ids.get(external_location_id) or ())
            parsed = parse_er_ap_description(region, raw_desc)
            described_item = parsed["described_item"]
            provider_or_place = parsed["provider_or_place"]
            conflict_landmark = _has_region_landmark_conflict(region, provider_or_place)

            lot_kind = next(
                (
                    kind
                    for kind in ("enemy", "map")
                    if flag_key in check_lots.get(kind, {}) or flag_key in lot_rows_by_flag[kind]
                ),
                None,
            )
            method = _acquisition_method(tags, lot_kind, has_shop_rows=bool(shop_ids_for_loc))

            # Candidate tuple: (entity_id, local_row_id, slot_or_None)
            raw_candidates: list[tuple[str, str, int | None]] = []
            if method == "merchant":
                for row_id in shop_ids_for_loc:
                    rid_str = str(row_id)
                    row = shop_rows.get(rid_str, {})
                    try:
                        prefix = SHOP_PREFIXES.get(int(row.get("equipType", "-1")))
                        eq_id = int(row.get("equipId") or "0")
                    except (TypeError, ValueError):
                        continue
                    if prefix and eq_id > 0:
                        raw_candidates.append((f"er:{prefix}:{eq_id}", rid_str, None))
            elif method in {"pickup", "enemy_drop", "boss_reward"}:
                if lot_kind is None:
                    stats["no_local_param_join"] += 1
                    continue
                lot_ref = check_lots.get(lot_kind, {}).get(flag_key)
                if lot_ref:
                    target_row_ids = [str(lot_ref["lot"])]
                    explicit_slots = list(lot_ref.get("slots") or ())
                else:
                    target_row_ids = list(lot_rows_by_flag[lot_kind].get(flag_key, ()))
                    explicit_slots = None
                for rid_str in target_row_ids:
                    row = lot_rows.get(lot_kind, {}).get(rid_str, {})
                    for slot, eid in _valid_lot_slots(row, explicit_slots):
                        raw_candidates.append((eid, rid_str, slot))
            else:
                stats["no_local_param_join"] += 1
                continue

            # Keep only entities present in the local corpus
            in_corpus = [(eid, rid, slot) for eid, rid, slot in raw_candidates if eid in entity_by_id]
            if not in_corpus:
                stats["no_local_item_candidate"] += 1
                continue

            unique_eids = sorted({eid for eid, _, _ in in_corpus})
            selected: list[tuple[str, str, int | None]] = []

            if len(unique_eids) == 1:
                selected = in_corpus
                eid0 = unique_eids[0]
                name_matched = _item_matches_entity(described_item, entity_by_id[eid0])
                if conflict_landmark or (described_item and not name_matched):
                    status = "pending_review" if described_item and not name_matched else "fixed"
                    reason = (
                        f"region_landmark_conflict:{conflict_landmark}"
                        if conflict_landmark
                        else "single_candidate_name_mismatch"
                    )
                    audit_entries.append(
                        {
                            "external_location_id": ext_id_str,
                            "flag_id": flag_key,
                            "method": method,
                            "status": status,
                            "reason": reason,
                            "selected_entities": [] if status == "pending_review" else [eid0],
                            "excluded_entities": [eid0] if status == "pending_review" else [],
                            **parsed,
                        }
                    )
                    stats["suspicious_audited"] += 1
                    stats[f"audit_{status}"] += 1
                    if status == "pending_review":
                        continue
            else:
                # Multiple distinct products share this external location / flag!
                # Never broadcast a single-item description across unrelated rows/slots.
                matched = [cand for cand in in_corpus if _item_matches_entity(described_item, entity_by_id[cand[0]])]
                excluded = [cand for cand in in_corpus if cand not in matched]
                if matched:
                    selected = matched
                    audit_entries.append(
                        {
                            "external_location_id": ext_id_str,
                            "flag_id": flag_key,
                            "method": method,
                            "status": "fixed",
                            "reason": "product_name_disambiguated_multi_candidate",
                            "selected_entities": sorted({c[0] for c in matched}),
                            "excluded_entities": sorted({c[0] for c in excluded}),
                            **parsed,
                        }
                    )
                    stats["suspicious_audited"] += 1
                    stats["audit_fixed"] += 1
                elif described_item is None:
                    # Shared multi-reward event without a conflicting single-item name
                    selected = in_corpus
                    audit_entries.append(
                        {
                            "external_location_id": ext_id_str,
                            "flag_id": flag_key,
                            "method": method,
                            "status": "confirmed_shared",
                            "reason": "shared_event_multi_reward_no_single_item_conflict",
                            "selected_entities": unique_eids,
                            "excluded_entities": [],
                            **parsed,
                        }
                    )
                    stats["suspicious_audited"] += 1
                    stats["audit_confirmed_shared"] += 1
                else:
                    # Named single item but none of the multiple candidates matched -> quarantine (do NOT fan out!)
                    audit_entries.append(
                        {
                            "external_location_id": ext_id_str,
                            "flag_id": flag_key,
                            "method": method,
                            "status": "pending_review",
                            "reason": "multi_candidate_no_slot_or_name_match",
                            "selected_entities": [],
                            "excluded_entities": unique_eids,
                            **parsed,
                        }
                    )
                    stats["suspicious_audited"] += 1
                    stats["audit_pending_review"] += 1
                    continue

            # Deduplicate per (external_location_id, local_row_id, entity_id) while generating clean product locations
            for eid, local_row_id, _slot in sorted({(c[0], c[1], c[2]) for c in selected}, key=lambda x: (x[0], x[1], x[2] or 0)):
                acq_id = f"er-ap:{ext_id_str}:{local_row_id}:{eid}"
                if acq_id in seen_acq_ids:
                    continue
                seen_acq_ids.add(acq_id)
                entity = entity_by_id[eid]
                # Use per-product clean location when multi-reward shared or landmark conflicted
                if conflict_landmark or len(unique_eids) > 1:
                    pub_location = _compose_product_location(
                        region=region,
                        entity=entity,
                        provider_or_place=provider_or_place,
                        conflict_landmark=conflict_landmark,
                    )
                else:
                    pub_location = parsed["raw_description"]

                verification = (
                    "pending_region"
                    if ("region unconfirmed" in raw_desc.casefold() or conflict_landmark)
                    else "verified_item_id_with_derived_region"
                )
                method_counts[method] += 1
                records.append(
                    {
                        "schema_version": 1,
                        "acquisition_id": acq_id,
                        "entity_id": eid,
                        "region": region,
                        "location": pub_location,
                        "acquisition_type": method,
                        "source_entity": None,
                        "requirements": None,
                        "prerequisites": None,
                        "earliest_stage": None,
                        "is_repeatable": None,
                        "source_record_id": ext_id_str,
                        "source_flag_id": flag_key,
                        "local_param_row_id": local_row_id,
                        "source_tags": [*tags, (
                            f"ShopLineupParam:{local_row_id}" if _slot is None
                            else f"ItemLotParam_{lot_kind}:{local_row_id}:{_slot}"
                        )],
                        "verification_status": verification,
                        "source_refs": [dict(ref) for ref in source_refs],
                    }
                )

    summary = {
        **dict(sorted(stats.items())),
        "acquisitions_emitted": len(records),
        "by_acquisition_type": dict(sorted(method_counts.items())),
    }
    return records, audit_entries, summary

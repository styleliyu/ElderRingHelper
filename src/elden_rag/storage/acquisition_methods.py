"""Keep an AP location, but use the proven grant method of the same vanilla lot."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import re
import sqlite3
from typing import TYPE_CHECKING, Any

from elden_rag.domain.acquisition import disputed_acquisition_field
from elden_rag.storage.chest_proof import verified_chest_groups
from elden_rag.storage.dialogue_proof import verified_dialogue_slots
from elden_rag.storage.landmark_acquisitions import _AP_SOURCE, _CAVE_NOTE, _GATED_SOURCE
from elden_rag.storage.local_repairs import _RepairInputs
from elden_rag.storage.map_grace_snapshot import _LOT_SOURCE, _TABLES, _digest, _registered
from elden_rag.storage.map_routes import acquisition_evidence
from elden_rag.storage.npc_drop_proof import verified_npc_drops

if TYPE_CHECKING:
    from elden_rag.storage.repository import ReadOnlyRepository

_SLOTS = _TABLES["flag_lots.tsv"][1]
_DIALOGUE = "427782187591a5afd1eda9bc643403adc64575ee9b44c54b1bacacd2e04d84c6"
# Sorted pairs of AP and event IDs checked against the registered item catalogue.
_CHEST_PAIRS = "ca06802c0f96925a3a539587c6d172a3b19abb16ad3ae166f5aca0ae057a0e89"
_MIRRORED_PAIRS = "a54468411cc3355c3ae63842fd7c6a127b5267778ca4b48f94db32b477beafc7"
_Row = dict[str, Any]


@dataclass(frozen=True, slots=True)
class _Grant:
    member: str
    flag: str
    slot: str
    method: str
    record: str
    ap: str | None = None
    dialogue: str | None = None
    npcs: tuple[str, ...] = ()


def _load(repo: ReadOnlyRepository, grants: dict[str, _Grant]) -> dict[str, list[_Row]]:
    rows: dict[str, list[_Row]] = defaultdict(list)
    params = ",".join("?" for _ in grants)
    for raw in repo._ro_conn().execute(f"""
        SELECT * FROM main.acquisitions WHERE build_id=? AND local_param_row_id IN ({params})
        ORDER BY acquisition_id
    """, (repo.build_id, *grants)):
        lot = raw["local_param_row_id"]
        if raw["source_flag_id"] == grants[lot].flag:
            rows[lot].append(repo._decode_row("acquisitions", raw))
    return rows


def _grant_rows(repo: ReadOnlyRepository, items: tuple[tuple[str, _Grant], ...]) -> dict[str, list[_Row]]:
    return _load(repo, dict(items))


def _project(lot: str, grant: _Grant, ap: _Row, event: _Row, registered: set[str]) -> _Row | None:
    for row in (ap, event):
        if (row["entity_id"] != grant.member or row["local_param_row_id"] != lot
                or row["source_flag_id"] != grant.flag or not acquisition_evidence(row)):
            return None
    source = ap["source_record_id"]
    if (ap["acquisition_type"] != "pickup" or not re.fullmatch("[1-9][0-9]*", source or "")
            or ap["acquisition_id"] != f"er-ap:{source}:{lot}:{grant.member}"
            or ap["verification_status"] not in ("pending_region", "verified_item_id_with_derived_region")
            or any(ap[key] is not None for key in (
                "source_entity_id", "earliest_stage", "is_repeatable", "requirements", "prerequisites",
            ))
            or disputed_acquisition_field(ap)
            or event["acquisition_type"] != grant.method or event["source_record_id"] != grant.record
            or event["acquisition_id"] != f"p10-event:{grant.method}:{lot}:{lot}:{grant.slot}:{grant.member}"
            or event["verification_status"] != "pending_region"):
        return None
    if grant.method == "chest":
        proof = _GATED_SOURCE
    elif (grant.method == "quest_reward" and grant.ap == source and grant.dialogue
          and event.get("source_tags") == [grant.dialogue, "audit:prerequisites_sanitized"]):
        proof = _DIALOGUE
    elif (grant.method == "enemy_drop" and grant.ap == source and grant.npcs
          and event.get("source_tags") == [*grant.npcs, "audit:prerequisites_sanitized"]
          and event.get("source_entity_id") is None):
        proof = _LOT_SOURCE
    else:
        return None
    clues = {_digest(ref) for ref in ap["source_refs"]}
    facts = {_digest(ref): ref for ref in event["source_refs"]}
    if (len(ap["source_refs"]) != 2 or clues != {_LOT_SOURCE, _AP_SOURCE}
            or len(facts) != len(event["source_refs"]) or not {_LOT_SOURCE, _SLOTS, proof} <= facts.keys()
            or not (clues | facts.keys()) - {_CAVE_NOTE} <= registered):
        return None
    # The event verifies the method. Its conditions, NPC, position and distance stay on its own row.
    extra = [facts[key] for key in (proof, _SLOTS) if key not in clues]
    return {**ap, "acquisition_type": grant.method, "source_refs": [*ap["source_refs"], *extra]}


def _paired(
    repo: ReadOnlyRepository, other: ReadOnlyRepository, grants: dict[str, _Grant], registered: set[str],
    *, inputs: _RepairInputs | None = None, npc_events: dict[str, _Row] | None = None,
) -> dict[str, tuple[_Row, _Row]]:
    result = {}
    if not grants:
        return result
    # Selection also depends on the grant's flag. Keep its entire ordered
    # record in the key, then compare and project each layer independently.
    inputs = inputs or _RepairInputs()
    items = tuple(grants.items())
    peer = inputs.read(_grant_rows, items, reader=other)
    for lot, rows in inputs.read(_grant_rows, items, reader=repo).items():
        if len(rows) != 2 or rows != [{**row, "build_id": repo.build_id} for row in peer.get(lot, ())]:
            continue
        ap, event = rows
        if updated := _project(lot, grants[lot], ap, event, registered):
            result[ap["acquisition_id"]] = (ap, updated)
            if npc_events is not None and grants[lot].npcs:
                npc_events[event["acquisition_id"]] = event
    return result


def verified_methods(
    repo: ReadOnlyRepository, other: ReadOnlyRepository, *, inputs: _RepairInputs | None = None,
) -> tuple[dict[str, tuple[_Row, _Row]], dict[str, _Row]]:
    """Only called after checking both database identities and their common vanilla baseline."""
    try:
        inputs = inputs or _RepairInputs()
        registered = (inputs.read(_registered, repo._ro_conn(), repo.build_id)
                      & inputs.read(_registered, other._ro_conn(), other.build_id))
        if not {_LOT_SOURCE, _AP_SOURCE, _SLOTS} <= registered:
            return {}, {}
        single, mirrored = inputs.read(verified_chest_groups)
        result = {}
        for slots, expected in ((single, _CHEST_PAIRS), (mirrored, _MIRRORED_PAIRS)):
            chests = {
                lot: _Grant(member, flag, slot, "chest", f"msb_gated_treasures.tsv:{lot}")
                for lot, (member, flag, slot) in slots.items()
            }
            pairs = _paired(repo, other, chests, registered, inputs=inputs)
            ids = sorted(
                (key, f"p10-event:chest:{lot}:{lot}:{chests[lot].slot}:{raw['entity_id']}")
                for key, (raw, _) in pairs.items() if (lot := raw["local_param_row_id"])
            )
            if _digest(ids) == expected:
                result.update(pairs)
        gifts = {
            lot: _Grant(member, flag, slot, "quest_reward", record, ap, tag)
            for lot, (member, flag, slot, ap, record, tag) in inputs.read(verified_dialogue_slots).items()
            if lot not in single and lot not in mirrored
        }
        result.update(_paired(repo, other, gifts, registered, inputs=inputs))
        drops = {
            lot: _Grant(member, flag, slot, "enemy_drop", record, ap, npcs=tags)
            for lot, (member, flag, slot, ap, record, tags) in inputs.read(verified_npc_drops).items()
            if lot not in single and lot not in mirrored and lot not in gifts
        }
        npc_events = {}
        result.update(_paired(repo, other, drops, registered, inputs=inputs, npc_events=npc_events))
        return result, npc_events
    except (OSError, sqlite3.Error, KeyError, ValueError, TypeError, AttributeError, IndexError):
        return {}, {}

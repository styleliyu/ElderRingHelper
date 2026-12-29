"""Verify the method of an isolated vanilla NPC lot, without inferring a named seller or a position."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError

from elden_rag.storage import dialogue_proof as grants
from elden_rag.storage.map_grace_snapshot import _digest
from elden_rag.storage.map_points import _file
from elden_rag.storage.world_graces import _rows


_PARAM = grants._PARAMS / "regulation-bin/NpcParam.param.xml"
_NPC_SHA = "4673a1afe6dbdbd8bdf842cc95a7d30c2a1a139b3647c652361cae4a2f47c7a2"
_INSTANCES = "npc-instances.jsonl"
_GATED = "greenfield/msb_gated_treasures.tsv"
# Original AP products, native dialogue and competing grants are replayed in the private test.
_REVIEWED = "c2729c661c3b27fd7599b7fcab98de680f86a4ef47081a59329082fe210668aa"
_Drop = tuple[str, str, str, str, str, tuple[str, ...]]


def drop_inputs() -> tuple[Path, ...]:
    return (grants._ROOT / _PARAM, grants._ROOT / grants._NATIVE / _INSTANCES, grants._ROOT / grants._TABLES / _GATED)


def _placed_params(native: Path) -> set[str]:
    files = grants._files(json.loads(_file(native / "manifest.json", grants._NATIVE_SHA)))
    assets = Counter()
    for line in _file(native / "asset-manifest.jsonl", files["asset-manifest.jsonl"]).splitlines():
        asset = json.loads(line)
        assets[asset["path"], asset["sha256"]] += 1
    placed = set()
    for line in _file(native / _INSTANCES, files[_INSTANCES]).splitlines():
        row = json.loads(line)
        if (row["asset_path"] != f"/map/mapstudio/{row['map_id']}.msb.dcx"
                or assets[row["asset_path"], row["asset_sha256"]] != 1):
            raise ValueError("unbound character projection")
        placed.add(str(row["npc_param_id"]))
    return placed


def _drop_bindings() -> dict[str, _Drop]:
    root = grants._ROOT
    files = grants._files(json.loads(_file(root / grants._TABLES / "manifest.json", grants._TABLES_SHA)))
    _file(root / grants._TABLES / "LICENSE", files["LICENSE"])
    blocked = {row["item_lot"] for row in grants._table(files, "greenfield/esd_gifts.tsv")}
    blocked.update(row["item_lot_id"] for row in grants._table(files, _GATED))
    params = _rows(root / _PARAM, _NPC_SHA, "NpcParam")
    owners: dict[str, list[str]] = defaultdict(list)
    for pid, row in params.items():
        lot = row["itemLotId_map"]
        if int(lot) > 0 and lot not in blocked:
            owners[lot].append(pid)
    raw = _file(root / "data/p0/acquisitions.jsonl", grants._AP_SHA)
    rows = [json.loads(line) for line in raw.splitlines()]
    counts = [Counter(row[key] for row in rows) for key in ("entity_id", "source_flag_id", "source_record_id")]
    candidates = set(owners).intersection(row["local_param_row_id"] for row in rows if row["acquisition_type"] == "pickup")
    slots = grants.isolated_slots(candidates, grants._table(files, "greenfield/flag_lots.tsv"))
    placed = _placed_params(root / grants._NATIVE)
    result = {}
    for row in rows:
        lot, ap = row["local_param_row_id"], row["source_record_id"]
        if lot not in slots:
            continue
        member, flag, slot = slots[lot]
        ids = sorted(owners[lot], key=int)
        if (row["acquisition_type"] != "pickup" or row["entity_id"] != member or row["source_flag_id"] != flag
                or not re.fullmatch("[1-9][0-9]*", ap) or row["acquisition_id"] != f"er-ap:{ap}:{lot}:{member}"
                or any(c[key] != 1 for c, key in zip(counts, (member, flag, ap), strict=True))
                or not placed.intersection(ids) or len({params[pid]["nameId"] for pid in ids}) != 1):
            continue
        result[lot] = member, flag, slot, ap, "NpcParam:" + ids[0], tuple("npc_param:" + pid for pid in ids)
    return result


def verified_npc_drops() -> dict[str, _Drop]:
    try:
        bindings = _drop_bindings()
        return bindings if _digest(bindings) == _REVIEWED else {}
    except (OSError, ValueError, LookupError, TypeError, AttributeError, RuntimeError, csv.Error, ParseError):
        return {}

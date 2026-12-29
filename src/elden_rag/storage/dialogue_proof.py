"""Reproduce reviewed vanilla dialogue grants from the local, pinned read inputs."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError

from elden_rag.storage.map_grace_snapshot import _LOT_TYPES, _digest
from elden_rag.storage.map_points import _file
from elden_rag.storage.world_graces import _rows


_ROOT = Path(__file__).resolve().parents[3]
_DATA = Path("data/sources/p10-acquisition")
_TABLES = _DATA / "archipelago-b8173e6-tables"
_NATIVE = _DATA / "local-game-v13"
_PARAMS = Path("data/sources/eldenring-local-params")
_TABLES_SHA = "226caf7e00f0e182566d4d47657f669d97663af5c9db24f0377d53c487c6d818"
_NATIVE_SHA = "dec2e8a32b4ed3c9b5342bcf58d5c3943101a2aa08f94984557df0d6d3543edc"
_LOTS_SHA = "65b51392ec892ba10980aa7c78f1d9a28120b89e56973626a093a2405870904b"
_AP_SHA = "014ed5aafeb69b342cd69b2ef770a571b077a3ad633cdcecc7e56c0ad68bac04"
_SOURCES_SHA = "c9ed4ad26c110f342155431a29b35bf9a357004bef5a268ccf65f83dedcffc91"

# SHA-256 of canonical [lot, member, flag, slot, AP record, ESD row, dialogue path].
# Offline review also checked AP full IDs, native ESD calls and competing grants.
# The v13 manifest pins those call projections even on hosts without the raw scripts.
_REVIEWED = frozenset({
    "bccc2cca2bb07f76d81a1e645f04e3dee8544e408344a3e613831d9172502959",
    "ffe8b19891b0a63d637d4fe66eb1d1cfc756fd268a1ddc92a45a37d36781c7fa",
    "2478ab94edf25f7ff14271298b0301e399be7bee43e35c442c71ed1ba5d3af80",
    "ec4a6ff255f8a089f99b9cd321edec82df149a493abdc329f852ca00abc881b4",
    "a3f7feb0e7a24cbad9868f08bc07d8812c261e41111b05a7c64518aeba9bf577",
    "d8787b265096815ead2a9e226dfaefcb3da4ca2d14505b71ba412ff6b910179e",
})
_Slot = tuple[str, str, str, str, str, str]


def dialogue_inputs() -> tuple[Path, ...]:
    return (
        _ROOT / "data/p0/acquisitions.jsonl", _ROOT / "config/p0_sources.json",
        _ROOT / _PARAMS / "regulation.bin", _ROOT / _PARAMS / "regulation-bin/ItemLotParam_map.param.xml",
        *(_ROOT / _TABLES / name for name in (
            "manifest.json", "LICENSE", "greenfield/esd_gifts.tsv", "greenfield/flag_lots.tsv",
        )),
        *(_ROOT / _NATIVE / name for name in (
            "manifest.json", "asset-manifest.jsonl", "parse-errors.jsonl", "treasures.jsonl", "event-awards.jsonl",
        )),
    )


def _files(manifest: dict) -> dict[str, str]:
    files = {row["path"]: row["sha256"] for row in manifest["files"]}
    if (len(files) != len(manifest["files"]) or manifest["scope"] != "local-full"
            or manifest["status"] != "collected"):
        raise ValueError("ambiguous dialogue snapshot")
    return files


def _blocked_lots() -> set[str]:
    game = json.loads(_file(_ROOT / _NATIVE / "manifest.json", _NATIVE_SHA))
    sources = json.loads(_file(_ROOT / "config/p0_sources.json", _SOURCES_SHA))
    regulation = game["archive_headers"]["regulation.bin"]
    if (game["source_kind"] != "local_original_game" or game["game_version"] != sources["game_version"]
            or sources["sources"]["local_regulation"]["revision"] != "sha256:" + regulation):
        raise ValueError("different regulation")
    _file(_ROOT / _PARAMS / "regulation.bin", regulation)
    files = _files(game)
    _file(_ROOT / _NATIVE / "asset-manifest.jsonl", files["asset-manifest.jsonl"])
    errors = _ROOT / _NATIVE / "parse-errors.jsonl"
    if errors.resolve(strict=True) != errors or not errors.is_file() or errors.stat().st_size:
        raise ValueError("unverified original extraction")
    return {
        str(json.loads(line)["lot"])
        for name in ("treasures.jsonl", "event-awards.jsonl")
        for line in _file(_ROOT / _NATIVE / name, files[name]).splitlines()
    }


def _table(files: dict[str, str], name: str) -> list[dict[str, str]]:
    raw = _file(_ROOT / _TABLES / name, files[name])
    lines = (line for line in raw.decode("utf-8").splitlines() if line.strip() and not line.startswith("#"))
    return list(csv.DictReader(lines, delimiter="\t"))


def isolated_slots(candidates: set[str], flags: list[dict[str, str]]) -> dict[str, tuple[str, str, str]]:
    """One map slot, one product, no adjacent lot, treasure or event award."""
    uses = Counter(row["flag"] for row in flags)
    products = Counter((row["category"], row["item_id"]) for row in flags)
    slots = defaultdict(list)
    for row in flags:
        if row["table"] == "map":
            slots[row["lot"]].append(row)
    blocked = _blocked_lots()
    lots = _rows(_ROOT / _PARAMS / "regulation-bin/ItemLotParam_map.param.xml", _LOTS_SHA, "ItemLotParam_map")
    lot_flags = Counter(row["getItemFlagId"] for row in lots.values())
    grants = {}
    for lot in candidates:
        if (lot in blocked or len(slots[lot]) != 1
                or str(int(lot) - 1) in lots or str(int(lot) + 1) in lots):
            continue
        item, = slots[lot]
        flag, slot = item["flag"], item["slot"]
        row = lots[lot]
        weighted = [str(i) for i in range(1, 9) if int(row[f"lotItemBasePoint{i:02}"]) > 0]
        if (int(flag) <= 0 or uses[flag] != 1 or lot_flags[flag] != 1 or row["getItemFlagId"] != flag
                or products[item["category"], item["item_id"]] != 1 or weighted != [slot]
                or int(item["num"]) <= 0 or int(item["item_id"]) <= 0):
            continue
        product = tuple(row[f"lotItem{attr}0{slot}"] for attr in ("Id", "Category", "Num"))
        if product != (item["item_id"], item["category"], item["num"]):
            continue
        member = f"er:{_LOT_TYPES[item['category']]}:{item['item_id']}"
        grants[lot] = member, flag, slot
    return grants


def _grants() -> dict[str, tuple[str, str, str, str, str]]:
    files = _files(json.loads(_file(_ROOT / _TABLES / "manifest.json", _TABLES_SHA)))
    _file(_ROOT / _TABLES / "LICENSE", files["LICENSE"])
    gifts = _table(files, "greenfield/esd_gifts.tsv")
    paths = Counter(row["item_lot"] for row in gifts)
    slots = isolated_slots({lot for lot, count in paths.items() if count == 1}, _table(files, "greenfield/flag_lots.tsv"))
    grants = {}
    for index, path in enumerate(gifts, 1):
        lot = path["item_lot"]
        if lot not in slots:
            continue
        member, flag, slot = slots[lot]
        tag = f"dialogue_path:{path['talk_id']}:{path['gate_flag']}:{path['gate_sense']}"
        grants[lot] = member, flag, slot, f"esd_gifts.tsv:{index}", tag
    return grants


def verified_dialogue_slots() -> dict[str, _Slot]:
    """Return the complete reviewed set for a local pair check, or no evidence."""
    try:
        grants = _grants()
        result = {}
        members, flags, records = Counter(), Counter(), Counter()
        for line in _file(_ROOT / "data/p0/acquisitions.jsonl", _AP_SHA).splitlines():
            row = json.loads(line)
            lot, record = row["local_param_row_id"], row["source_record_id"]
            members[row["entity_id"]] += 1
            flags[row["source_flag_id"]] += 1
            records[record] += 1
            if lot not in grants:
                continue
            member, flag, slot, source, tag = grants[lot]
            if (row["acquisition_type"] != "pickup" or row["entity_id"] != member
                    or row["source_flag_id"] != flag or not re.fullmatch("[1-9][0-9]*", record)
                    or row["acquisition_id"] != f"er-ap:{record}:{lot}:{member}"):
                continue
            binding = member, flag, slot, record, source, tag
            if _digest([lot, *binding]) in _REVIEWED:
                result[lot] = binding
        if len(result) != len(_REVIEWED) or any(
            members[member] != 1 or flags[flag] != 1 or records[record] != 1
            for member, flag, _, record, _, _ in result.values()
        ):
            return {}
        return result
    except (OSError, ValueError, LookupError, TypeError, AttributeError, RuntimeError, csv.Error, ParseError):
        return {}

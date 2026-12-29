"""Optional, local-only straight-line references for already visible vanilla acquisitions."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import json
import math
from pathlib import Path
import re
import sqlite3
import stat
from typing import Any

from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.local_repairs import active_repairs
from elden_rag.storage.map_points import _file
from elden_rag.storage.map_routes import (
    _local_record, acquisition_decoder, acquisition_evidence, flat_source_key, vanilla_routes_available,
)
from elden_rag.storage.overlay import canonical_json, file_identity, sha256_text


_DETAIL = ("p5-41657e2e69d7897f", "34d2d1756423d4c52c6c918b8a75c91bad50bef8320b3f1fc2ba83aadc5feaed")
_RAG = ("p1-d2fe4baf7e0b5b1e", "3f5f2275d8f6d828d9befcd9fbf70f7e3b8fc036ddb27e557c6806a27bbd1a74")
_WARP = "sha256:d80f9aa8e6a652446dfdf91b5cda0fe7b981c2c29e0b1e862393c41e046f3cf8"
_REVISION = "b8173e6a6e3e58137ee11ffd8d6b3a91148917cb"
_ROOT = Path(__file__).resolve().parents[3]
_DIR = "data/sources/p10-acquisition/archipelago-b8173e6-tables/greenfield/"
# Byte digest from the pinned local snapshot and source_key from the approved
# detail build. The latter binds the full fact record, including its use notice.
_TABLES = {
    "nearest_grace.tsv": (
        "1ff5ace36b3997f3767b78895190e068acf433083372868141cf2a5b6ab74946",
        "49520798c2972c60630af17d2b2d7fbc3b4eb66cf4147e1926ca9d064d34eeb7",
    ),
    "item_grace_coords.tsv": (
        "53be1e864f68abd8095b0af182e42f1a8e02d086fe924e251ab39dc739a316df",
        "b233e152b720b9fbdb9fc18da0a11b36fd5f768081e0b2e2261a8aec8dd08f9c",
    ),
    "flag_lots.tsv": (
        "88fd3cf24c013bbdc5b3c1336ff526aacc7fa266eb6aa2211cf6c68d08f852c2",
        "b41d5d4d9dc8c65b3bca72ed87eb0a4c77d9bdc4cf320f3b6788b17c80ad795d",
    ),
}
_LOT_SOURCE = "def49fe2519e9b1dd7e95ed65b8a8ff5d4ae44182df7e1c2639aeed16b7d4bc5"
_WARP_SOURCE = "e080da39762752d9ec06dc06edb7949d7e8d388c259b5ed8294faca01a220087"
_LANGUAGES = frozenset({
    "2ef7c05f38b9c380ac210072390298e876a84e2b46470fd3d44774e3d51142cd",
    "c9cf53c04b74f4de2d8f9a9bc2f51d432fee88efd76e5522b22c4b2742b07243",
})
_LOT_TYPES = {"1": "goods", "2": "weapon", "3": "protector", "4": "accessory", "5": "gem"}
_INVALID = (AttributeError, KeyError, IndexError, OSError, RuntimeError, TypeError, ValueError, OverflowError,
            csv.Error, sqlite3.Error)


def snapshot_identity(repo: DetailReadOnlyRepository) -> tuple | None:
    """Stat the three fixed inputs without opening them or hashing them on cache hits."""
    try:
        manifest = repo.manifest
        options, baseline = manifest["options"], manifest["rag_baseline"]
        if (repo._closed or not vanilla_routes_available(repo) or manifest["schema_version"] != 2
                or (repo.build_id, manifest["database_sha256"]) != _DETAIL
                or (baseline["build_id"], baseline["database_sha256"]) != _RAG
                or not all(_local_record(r) for r in (manifest, options, options["entry_content"], baseline))
                or repo.verified_database_identity is None):
            return None
        files = []
        for name, (digest, _) in _TABLES.items():
            path = _ROOT / _DIR / name
            if not path.is_absolute() or path.drive.startswith("\\\\") or path.resolve(strict=True) != path:
                return None
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 1024 * 1024:
                return None
            files.append((digest, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
        return "grace-v1", _REVISION, tuple(files)
    except _INVALID:
        return None


def _digest(value: Any) -> str:
    return sha256_text(canonical_json(value))


class _SourceDigests:
    """Reuse byte-equivalent provenance, never the authorization decision for a row."""

    def __init__(self) -> None:
        self._cache: dict[tuple, frozenset[str]] = {}

    def __call__(self, refs: list[dict]) -> frozenset[str]:
        key = flat_source_key(refs)
        if key is None:
            return frozenset(_digest(ref) for ref in refs)
        if key not in self._cache:
            self._cache[key] = frozenset(_digest(ref) for ref in refs)
        return self._cache[key]


def _registered(db: sqlite3.Connection, build: str) -> set[str]:
    result = {}
    for record in db.execute("""
        SELECT source_key,source_id,kind,path,revision,captured_at,game_version,license,usage_restrictions
        FROM sources WHERE build_id=? AND kind='fact' AND dataset IS NULL
    """, (build,)):
        ref = dict(record)
        key = ref.pop("source_key")
        if key in result:
            return set()
        if key == _digest(ref) and _local_record(ref):
            result[key] = ref
    if not result.keys() >= {_LOT_SOURCE, _WARP_SOURCE, *_LANGUAGES}:
        return set()
    for name, (_, key) in _TABLES.items():
        ref = result.get(key)
        if (not ref or ref["path"] != _DIR + name or ref["revision"] != _REVISION
                or ref["source_id"] != "p10_archipelago_vanilla_tables" or ref["license"] != "MIT"):
            return set()
    return set(result)


def _table(name: str) -> list[dict]:
    raw = _file(_ROOT / _DIR / name, _TABLES[name][0])
    lines = (line for line in raw.decode("utf-8").splitlines() if line and not line.startswith("#"))
    return list(csv.DictReader(lines, delimiter="\t"))


def _positions(db: sqlite3.Connection, build: str) -> dict[str, tuple[str, int]]:
    places = {}
    source_keys = _SourceDigests()
    for eid, zh, en, refs in db.execute("""
        SELECT entity_id,name_zh,name_en,source_refs_json FROM entities
        WHERE build_id=? AND entity_type='location'
    """, (build,)):
        if zh and en and source_keys(json.loads(refs)) == _LANGUAGES:
            places[eid] = en
    warps = defaultdict(list)
    for record in db.execute("""
        SELECT entity_key,entity_kind,authoritative_id,name_en,payload_json,source_refs_json,content_hash,visibility
        FROM structured_entities WHERE build_id=? AND entity_kind='grace'
    """, (build,)):
        row = dict(record)
        payload = row["payload"] = json.loads(row.pop("payload_json"))
        refs = json.loads(row.pop("source_refs_json"))
        rid, key = row["authoritative_id"], payload["event_flag_id"]
        if type(key) is not int or key <= 0:
            continue
        # Count even invalid duplicates. A second record makes this key ambiguous.
        matches = warps[str(key)]
        matches.append(None)
        visibility, expected = row.pop("visibility"), row.pop("content_hash")
        if (visibility != "local_only" or expected != _digest(row) or payload.get("disabled") is not False
                or row["entity_key"] != "er:grace:" + rid or payload.get("is_warp_destination") is not True
                or type(payload.get("text_id")) is not int or payload["text_id"] <= 0
                or len(refs) != 1 or not _local_record(refs[0]) or refs[0]["source_id"] != "local_regulation"
                or refs[0]["table"] != "BonfireWarpParam" or refs[0]["record_id"] != rid
                or refs[0]["game_version"] != "1.17.1" or refs[0]["revision"] != _WARP
                or refs[0]["visibility"] != "local_only"):
            continue
        matches[-1] = payload

    nearest = _table("nearest_grace.tsv")
    counts = Counter(row["flag"] for row in nearest)
    coords = defaultdict(list)
    for row in _table("item_grace_coords.tsv"):
        coords[row["kind"], row["key"]].append(row)
    result = {}
    for row in nearest:
        flag, key = row["flag"], row["grace_key"]
        items, graces, targets = coords["item", flag], coords["grace", key], warps[key]
        if (row["via"] or counts[flag] != 1 or len(items) != 1 or len(graces) != 1
                or len(targets) != 1 or targets[0] is None):
            continue
        item, grace, warp = items[0], graces[0], targets[0]
        place = f"er:place:{warp['text_id']}"
        frame = f"m{warp['area_no']:02}_{warp['grid_x']:02}_{warp['grid_z']:02}_"
        if (grace["map_id"] != item["map_id"] or not re.fullmatch(frame + "[0-9]{2}", grace["map_id"])
                or not row["grace_name"] or places.get(place) != row["grace_name"] or grace["name"] != row["grace_name"]):
            continue
        start, end = (tuple(float(r[k]) for k in "xyz") for r in (item, grace))
        local = tuple(warp["position"][k] for k in "xyz")
        if (all(type(v) in (int, float) and math.isfinite(v) for v in (*start, *end, *local))
                and math.dist(end, local) <= 0.01):
            result[flag] = place, round(math.dist(start, end))
    return result


def _slots() -> dict[tuple[str, str, str], str]:
    lots, members, slot_counts = defaultdict(set), defaultdict(list), Counter()
    for row in _table("flag_lots.tsv"):
        if row["table"] != "map":
            continue
        flag, lot = row["flag"], row["lot"]
        lots[flag].add(lot)
        slot_counts[lot, row["slot"]] += 1
        prefix = _LOT_TYPES.get(row["category"])
        if prefix and int(row["num"]) > 0 and re.fullmatch("[1-8]", row["slot"]):
            members[flag, lot, f"er:{prefix}:{row['item_id']}"].append(row["slot"])
    return {key: slots[0] for key, slots in members.items()
            if len(slots) == 1 and len(lots[key[0]]) == 1 and slot_counts[key[1], slots[0]] == 1}


def _bound(row: dict, registered: set[str], slot: str, source_keys: _SourceDigests) -> bool:
    refs = row["source_refs"]
    keys = source_keys(refs)
    if (not keys <= registered or _LOT_SOURCE not in keys or not acquisition_evidence(row)
            or row["verification_status"] not in ("pending_region", "verified_item_id_with_derived_region")):
        return False
    method, lot, member = row["acquisition_type"], row["local_param_row_id"], row["entity_id"]
    key = row["acquisition_id"]
    if key == f"er-ap:{row['source_record_id']}:{lot}:{member}":
        return any(r["source_id"] == "er_archipelago_locations" and r["revision"] == _REVISION for r in refs)
    return (key in {f"{family}:{method}:{lot}:{lot}:{slot}:{member}"
                    for family in ("p10-event", "p10-placement", "p10-local")}
            and any(r["source_id"] == "p10_archipelago_vanilla_tables" and r["revision"] == _REVISION for r in refs))


def measured_references(repo: DetailReadOnlyRepository, rows: list[dict]) -> dict[str, tuple[str, int]]:
    """Return only (place ID, rounded straight-line metres) for matching, visible raw rows."""
    try:
        if (not rows or (identity := snapshot_identity(repo)) is None
                or repo.database_path.drive.startswith("\\\\")
                or file_identity(repo.database_path) != repo.verified_database_identity):
            return {}
        db = repo._ro_conn()
        registered = _registered(db, repo.build_id)
        if not registered:
            return {}
        positions = _positions(db, repo.build_id)
        slots = _slots()
        source_keys = _SourceDigests()
        plan = active_repairs(repo)
        selected = {}
        for row in rows:
            key = row["acquisition_id"]
            if plan and key in plan.method_updates:
                if row.get("acquisition_type") not in ("chest", "enemy_drop") or row != plan.method_updates[key]:
                    selected[key] = None
                    continue
                row = plan.original(row)
            selected[key] = row if key not in selected else None
        result = {}
        records = db.execute("""
            SELECT * FROM acquisitions WHERE build_id=? AND acquisition_type IN ('pickup','chest')
        """, (repo.build_id,))
        decode = acquisition_decoder(repo, records)
        for record in records:
            key, flag = record["acquisition_id"], record["source_flag_id"]
            row = selected.get(key)
            slot = slots.get((flag, record["local_param_row_id"], record["entity_id"]))
            if (row and slot and flag in positions and row == decode(record)
                    and _bound(row, registered, slot, source_keys)):
                result[key] = positions[flag]
        return result if snapshot_identity(repo) == identity else {}
    except _INVALID:
        return {}

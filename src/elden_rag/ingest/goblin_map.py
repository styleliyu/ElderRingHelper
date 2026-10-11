"""Read MFGD v3 markers without loading the mod or accessing game memory.

Format reference: VirusAlex/ERR-MapForGoblins-DLL tools/mapblob.py (MIT).
Only structural decoding is performed; callers must verify placements against
their original game data. A mod's display position is not a dungeon entrance.
"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

FIELDS = (
    "iconId", "dispMask00", "dispMask01", "pad2_0", "areaNo", "gridXNo", "gridZNo",
    "posX", "posY", "posZ", "textId1", "textId2", "textId3", "textDisableFlagId1",
    "textDisableFlagId2", "textDisableFlagId3", "textEnableFlag2Id1", "textEnableFlag2Id2",
    "clearedEventFlagId", "selectMinZoomStep",
)
HEAD = struct.Struct("<IIBBBBhhHHIffI")
MAX_BLOB = 32 * 1024 * 1024


def decode_blob(raw: bytes) -> list[dict]:
    if len(raw) < 14 or raw[:4] != b"MFGD":
        raise ValueError("missing MFGD header")
    version, count, names_size = struct.unpack_from("<HII", raw, 4)
    if version != 3 or count > 100_000 or names_size > len(raw) - 14:
        raise ValueError("unsupported or malformed MFGD header")
    names = raw[14:14 + names_size]
    offset = 14 + names_size
    rows, seen = [], set()
    try:
        for _ in range(count):
            row_id, mask, category, lot_type, aggregate, state_show, geom, suffix, name_index, _, lot, x, z, state_flag = HEAD.unpack_from(raw, offset)
            offset += HEAD.size
            if mask >> len(FIELDS) or row_id in seen or lot_type not in (0, 1, 2) or state_show not in (0, 1, 2):
                raise ValueError("invalid or duplicate marker")
            if name_index >= names_size or (name_index and names[name_index - 1] != 0):
                raise ValueError("invalid marker name offset")
            name_end = names.index(b"\0", name_index)
            fields = {}
            for bit, field in enumerate(FIELDS):
                if mask & (1 << bit):
                    fmt = "<f" if field in {"posX", "posY", "posZ"} else "<I"
                    fields[field] = struct.unpack_from(fmt, raw, offset)[0]
                    offset += 4
            if not all(math.isfinite(value) for value in (x, z, *fields.values())):
                raise ValueError("non-finite marker position")
            seen.add(row_id)
            rows.append({"row_id": row_id, "category": category, "lot_type": lot_type,
                         "lot_id": lot, "lot_aggregate": aggregate, "state_show": state_show,
                         "state_flag": state_flag, "object_name": names[name_index:name_end].decode("utf-8"),
                         "real_x": x, "real_z": z, "fields": fields})
    except (struct.error, UnicodeError, IndexError) as exc:
        raise ValueError("truncated or invalid marker data") from exc
    if offset != len(raw):
        raise ValueError("unexpected trailing marker data")
    return rows


def read_dll(path: Path) -> list[dict]:
    data = path.read_bytes()
    blobs = []
    for offset in range(len(data) - 2):
        if data[offset] != 0x78 or data[offset + 1] not in (1, 0x5E, 0x9C, 0xDA):
            continue
        try:
            decoder = zlib.decompressobj()
            raw = decoder.decompress(data[offset:], MAX_BLOB + 1)
        except zlib.error:
            continue
        if raw.startswith(b"MFGD"):
            if not decoder.eof or len(raw) > MAX_BLOB:
                raise ValueError("oversized or incomplete marker blob")
            blobs.append(decode_blob(raw))
    if len(blobs) != 1:
        raise ValueError("expected exactly one MFGD blob")
    return blobs[0]

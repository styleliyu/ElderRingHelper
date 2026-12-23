"""Stream-extract and verify Convergence Mod native icons from its shipped 00_solo.tpfbhd/tpfbdt.

Two subcommands:
  extract: Stream-reads only requested icon IDs (+ icon 0 placeholder probe) from the
           local Convergence raw archive using Oodle (oo2core_6_win64.dll), verifies
           duplicate binder entries for payload identity, decodes DDS via Pillow, checks
           alpha & placeholder collisions, renders thumb (160px) and detail (1024px) WebP
           with alpha roundtrip verification, and writes rendered-manifest.json.
  package: Binds rendered verified icons to a specific Convergence RAG + Detail build into
           a self-contained EntryImageStore release (manifest.json + hardlinked WebPs).
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import ctypes
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import struct
import zipfile
import zlib
from typing import Any

from elden_rag.ingest.tht_icons import extract_entity_icon_ids

_MENU_KNOWLEDGE_RE = re.compile(r"MENU_Knowledge_(\d+)\.tpf(?:\.dcx)?$", re.IGNORECASE)


def _load_oodle(dll_path: Path):
    oo2 = ctypes.CDLL(str(dll_path.resolve()))
    fn = oo2.OodleLZ_Decompress
    fn.argtypes = [
        ctypes.c_void_p, ctypes.c_size_t,
        ctypes.c_void_p, ctypes.c_size_t,
        ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_void_p, ctypes.c_size_t,
        ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_size_t,
        ctypes.c_int,
    ]
    fn.restype = ctypes.c_ssize_t
    return fn


def _decompress_dcx(data: bytes, oodle_decompress: Any) -> bytes:
    if data[:4] != b"DCX\x00":
        return data
    if data[0x18:0x1C] != b"DCS\x00":
        raise ValueError("unexpected DCX header (missing DCS)")
    usize, csize = struct.unpack_from(">II", data, 0x1C)
    algo = data[0x28:0x2C]
    dca_idx = data.index(b"DCA\x00", 0x24)
    dca_size = struct.unpack_from(">I", data, dca_idx + 4)[0]
    payload = data[dca_idx + dca_size : dca_idx + dca_size + csize]
    if algo == b"KRAK":
        out = ctypes.create_string_buffer(usize)
        res = oodle_decompress(payload, len(payload), out, usize, 1, 0, 0, None, 0, None, None, None, 0, 3)
        if res != usize:
            raise ValueError(f"Oodle decompress failed: got {res}, expected {usize}")
        return out.raw
    if algo == b"DFLT":
        return zlib.decompress(payload)
    raise ValueError(f"unsupported DCX algorithm: {algo!r}")


def _parse_tpf_single_dds(tpf: bytes) -> tuple[str, bytes]:
    if tpf[:4] != b"TPF\x00":
        raise ValueError("not a TPF container")
    _data_size, tex_count, _platform, _flag2, encoding, _ = struct.unpack_from("<IIBBBB", tpf, 4)
    if tex_count != 1:
        raise ValueError(f"expected 1 texture per icon TPF, got {tex_count}")
    foff, fsize, _fmt, _ttype, _mips, _tflags, noff, _float_flag = struct.unpack_from("<IIBBBBII", tpf, 0x10)
    if encoding == 1:
        end = tpf.index(b"\x00\x00", noff)
        if (end - noff) % 2 == 1:
            end += 1
        tname = tpf[noff:end].decode("utf-16le", errors="replace")
    else:
        end = tpf.index(b"\x00", noff)
        tname = tpf[noff:end].decode("shift_jis", errors="replace")
    dds = tpf[foff : foff + fsize]
    if dds[:4] != b"DDS ":
        raise ValueError("TPF payload does not start with DDS magic")
    return tname, dds


def _parse_bhf4(bhd: bytes) -> list[dict[str, Any]]:
    if bhd[:4] != b"BHF4":
        raise ValueError("expected BHF4 header")
    file_count = struct.unpack_from("<i", bhd, 0x0C)[0]
    header_size = struct.unpack_from("<q", bhd, 0x10)[0]
    fhdr = struct.unpack_from("<q", bhd, 0x20)[0]
    entries: list[dict[str, Any]] = []
    pos = header_size
    for _ in range(file_count):
        _flags, _pad, csize, usize, doff, fid, noff = struct.unpack_from("<IIQQIiI", bhd, pos)
        end = bhd.index(b"\x00", noff)
        name = bhd[noff:end].decode("ascii", errors="replace")
        entries.append({
            "binder_id": fid,
            "name": name,
            "offset": doff,
            "compressed_size": csize,
            "uncompressed_size": usize,
        })
        pos += fhdr
    return entries


def _render_dds_to_webp(
    icon_id: int,
    dds_bytes: bytes,
    output: Path,
    placeholder_digest: str | None,
) -> dict[str, Any]:
    from PIL import Image

    record: dict[str, Any] = {"icon_id": icon_id, "dds_bytes": len(dds_bytes)}
    try:
        with Image.open(io.BytesIO(dds_bytes)) as src:
            if src.format != "DDS":
                raise ValueError(f"unexpected image format: {src.format}")
            src.load()
            image = src.convert("RGBA")
            record["source_size"] = list(src.size)
            record["alpha_bbox"] = list(image.getchannel("A").getbbox() or ())
        record["pixel_digest"] = hashlib.sha256(image.tobytes()).hexdigest()
        if not record["alpha_bbox"]:
            record["status"] = "blank"
        elif icon_id == 0:
            record["status"] = "placeholder_reference"
        elif placeholder_digest and record["pixel_digest"] == placeholder_digest:
            record["status"] = "matches_placeholder"
        else:
            record["status"] = "verified"
            variants: dict[str, Any] = {}
            for kind, limit in (("thumb", 160), ("detail", 1024)):
                variant = image.copy()
                variant.thumbnail((limit, limit), Image.Resampling.LANCZOS)
                rel = f"{kind}/{icon_id:05}.webp"
                dest = output / rel
                variant.save(dest, format="WEBP", quality=88, method=4)
                with Image.open(dest) as chk:
                    chk.load()
                    if chk.format != "WEBP" or chk.size != variant.size:
                        raise ValueError("invalid WebP roundtrip")
                    if chk.convert("RGBA").getchannel("A").tobytes() != variant.getchannel("A").tobytes():
                        raise ValueError("alpha changed during WebP encoding")
                variants[kind] = {"path": rel, "size": list(variant.size), "bytes": dest.stat().st_size}
            record["variants"] = variants
    except (OSError, ValueError, NotImplementedError) as exc:
        record["status"] = "decode_failed"
        record["error"] = str(exc)
    return record


def cmd_extract(args: argparse.Namespace) -> None:
    # Determine all requested icon IDs from Convergence detail entities + 5 icon param tables
    detail_manifest = json.loads((args.convergence_detail / "current-manifest.json").read_text(encoding="utf-8"))
    detail_db_path = args.convergence_detail / detail_manifest["database_path"]
    build_id = detail_manifest["active_build_id"]
    with closing(sqlite3.connect(detail_db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        gids = [
            (str(r[0]), str(r[1]))
            for r in db.execute(
                "SELECT entity_id, game_id FROM entities WHERE build_id=? AND game_id IS NOT NULL",
                (build_id,),
            )
        ]
    conv_icons = extract_entity_icon_ids(gids, args.convergence_params)

    # Optionally skip icons already covered by verified vanilla cross-dataset mapping
    skip_icons: set[int] = set()
    if args.only_unmapped_from_mapping and args.only_unmapped_from_mapping.is_file():
        existing_map = json.loads(args.only_unmapped_from_mapping.read_text(encoding="utf-8")).get("entries") or {}
        mapped_eids = set(existing_map.keys())
        wanted = sorted({
            ic for eid, ic in conv_icons.items()
            if ic > 0 and eid not in mapped_eids
        })
    else:
        wanted = sorted({ic for ic in conv_icons.values() if ic > 0})
    wanted_set = set(wanted) | {0}
    print(f"[extract] requesting {len(wanted)} unique positive Convergence icon IDs (+ placeholder 0)", flush=True)

    oodle_fn = _load_oodle(args.oodle_dll)
    zf = zipfile.ZipFile(args.archive)
    bhd_member = "convergence-raw-20261025/sources/mod/menu/hi/00_solo.tpfbhd"
    bdt_member = "convergence-raw-20261025/sources/mod/menu/hi/00_solo.tpfbdt"
    bhf_entries = _parse_bhf4(zf.read(bhd_member))

    targets: list[tuple[int, int, dict[str, Any]]] = []
    icon_entry_counts: Counter[int] = Counter()
    for ent in bhf_entries:
        m = _MENU_KNOWLEDGE_RE.search(ent["name"].replace("\\", "/"))
        if not m:
            continue
        icon_id = int(m.group(1))
        if icon_id in wanted_set:
            icon_entry_counts[icon_id] += 1
            targets.append((ent["offset"], icon_id, ent))

    # Sort strictly by byte offset so we read 00_solo.tpfbdt in one single forward stream pass!
    targets.sort(key=lambda item: item[0])
    print(f"[extract] streaming {len(targets)} binder slices ({len(icon_entry_counts)} unique icons) from 00_solo.tpfbdt ...", flush=True)

    raw_by_icon: dict[int, list[tuple[dict[str, Any], str, bytes]]] = defaultdict(list)
    pos = 0
    with zf.open(bdt_member) as stream:
        for offset, icon_id, ent in targets:
            if offset < pos:
                raise ValueError(f"overlapping binder slice at offset {offset} < {pos}")
            skip = offset - pos
            while skip > 0:
                chunk = stream.read(min(skip, 1 << 20))
                if not chunk:
                    raise EOFError(f"unexpected EOF skipping to offset {offset}")
                skip -= len(chunk)
                pos += len(chunk)
            csize = ent["compressed_size"]
            buf = bytearray()
            rem = csize
            while rem > 0:
                chunk = stream.read(rem)
                if not chunk:
                    raise EOFError(f"unexpected EOF reading {ent['name']}")
                buf.extend(chunk)
                rem -= len(chunk)
                pos += len(chunk)
            tpf = _decompress_dcx(bytes(buf), oodle_fn)
            tname, dds = _parse_tpf_single_dds(tpf)
            raw_by_icon[icon_id].append((ent, tname, dds))

    print(f"[extract] decompressed {len(raw_by_icon)} unique icons; checking duplicates & rendering WebP ...", flush=True)

    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "thumb").mkdir()
    (args.output / "detail").mkdir()

    identical_copies: list[dict[str, Any]] = []
    conflicting_icons: list[dict[str, Any]] = []
    ready_dds: dict[int, tuple[bytes, dict[str, Any]]] = {}

    for icon_id, variants in sorted(raw_by_icon.items()):
        first_ent, first_tname, first_dds = variants[0]
        if len(variants) > 1:
            if all(v[2] == first_dds for v in variants[1:]):
                identical_copies.append({"icon_id": icon_id, "occurrences": len(variants)})
            else:
                conflicting_icons.append({
                    "icon_id": icon_id,
                    "reason": "different DDS payloads for one icon ID in 00_solo; no runtime precedence assumed",
                    "entries": [
                        {
                            "entry": v[0]["name"],
                            "binder_id": v[0]["binder_id"],
                            "offset": v[0]["offset"],
                            "dds_bytes": len(v[2]),
                            "sha256": hashlib.sha256(v[2]).hexdigest(),
                        }
                        for v in variants
                    ],
                })
                continue
        ready_dds[icon_id] = (
            first_dds,
            {
                "entry": first_ent["name"],
                "binder_id": first_ent["binder_id"],
                "texture": first_tname,
                "occurrences": len(variants),
            },
        )

    placeholder_digest: str | None = None
    images: dict[int, dict[str, Any]] = {}
    if 0 in ready_dds:
        dds0, meta0 = ready_dds[0]
        rec0 = _render_dds_to_webp(0, dds0, args.output, None)
        rec0.update(meta0)
        images[0] = rec0
        placeholder_digest = rec0.get("pixel_digest")

    def _work(item: tuple[int, tuple[bytes, dict[str, Any]]]) -> tuple[int, dict[str, Any]]:
        ic, (dds, meta) = item
        rec = _render_dds_to_webp(ic, dds, args.output, placeholder_digest)
        rec.update(meta)
        return ic, rec

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for ic, rec in pool.map(_work, [(ic, v) for ic, v in sorted(ready_dds.items()) if ic != 0]):
            images[ic] = rec

    status_counts = Counter(r["status"] for r in images.values())
    missing_ids = sorted(set(wanted) - set(raw_by_icon.keys()))
    report = {
        "schema_version": 1,
        "source_archive": str(args.archive.resolve()),
        "requested_positive_icons": len(wanted),
        "extracted_unique_icons": len(raw_by_icon),
        "verified_icons": status_counts["verified"],
        "status_counts": dict(sorted(status_counts.items())),
        "identical_copies_count": len(identical_copies),
        "conflicting_icons_count": len(conflicting_icons),
        "missing_icon_ids": missing_ids,
        "conflicting_icons": conflicting_icons,
        "identical_copies": identical_copies[:30],
        "images": {str(ic): rec for ic, rec in sorted(images.items())},
    }
    (args.output / "rendered-manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "requested": len(wanted),
        "verified": status_counts["verified"],
        "status_counts": dict(sorted(status_counts.items())),
        "identical_copies": len(identical_copies),
        "conflicting_icons": len(conflicting_icons),
        "missing": len(missing_ids),
    }, ensure_ascii=False), flush=True)


def cmd_package(args: argparse.Namespace) -> None:
    rendered = json.loads((args.rendered / "rendered-manifest.json").read_text(encoding="utf-8"))
    images_by_icon: dict[int, dict[str, Any]] = {
        int(k): v for k, v in rendered["images"].items() if v.get("status") == "verified"
    }
    rag_manifest = json.loads((args.convergence_root / "rag/current-manifest.json").read_text(encoding="utf-8"))
    detail_manifest = json.loads((args.convergence_root / "detail/current-manifest.json").read_text(encoding="utf-8"))
    rag_build_id = rag_manifest["active_build_id"]
    detail_build_id = detail_manifest["active_build_id"]
    if detail_manifest["rag_baseline"]["build_id"] != rag_build_id:
        raise ValueError("unpaired RAG and detail builds in convergence_root")

    detail_db_path = args.convergence_root / "detail" / detail_manifest["database_path"]
    with closing(sqlite3.connect(detail_db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        gids = [
            (str(r[0]), str(r[1]))
            for r in db.execute(
                "SELECT entity_id, game_id FROM entities WHERE build_id=? AND game_id IS NOT NULL",
                (detail_build_id,),
            )
        ]
    conv_icons = extract_entity_icon_ids(gids, args.convergence_params)

    # Optionally exclude entities that should stay on verified vanilla cross-dataset mapping
    exclude_eids: set[str] = set()
    if args.exclude_vanilla_matched_from_db:
        with closing(sqlite3.connect(detail_db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            for eid, sec in db.execute(
                "SELECT entity_id, section_json FROM entry_enrichments WHERE build_id=? AND kind='dataset_diff'",
                (detail_build_id,),
            ):
                data = json.loads(sec)["data"]
                if (
                    data.get("dataset_id") == "convergence"
                    and data.get("paired_dataset_id") == "eldenring"
                    and data.get("status") in {"modified", "unchanged", "partial"}
                    and data.get("paired_entity_id")
                ):
                    # Keep native only if this icon was explicitly rendered into rendered-manifest
                    pass

    selected: dict[str, int] = {}
    for eid, ic in sorted(conv_icons.items()):
        if eid in exclude_eids:
            continue
        if ic in images_by_icon:
            selected[eid] = ic

    if not selected:
        raise ValueError("no verified native Convergence icons matched target build entities")

    resources: dict[str, dict[str, Any]] = {}
    used_icons = sorted(set(selected.values()))
    for ic in used_icons:
        rec = images_by_icon[ic]
        for kind in ("thumb", "detail"):
            var = rec["variants"][kind]
            src_file = args.rendered / var["path"]
            resources[var["path"]] = {
                "sha256": hashlib.sha256(src_file.read_bytes()).hexdigest(),
                "bytes": src_file.stat().st_size,
                "size": var["size"],
            }

    identity = {
        "dataset_id": "convergence",
        "entries": selected,
        "resources": resources,
        "rag_build_id": rag_build_id,
        "detail_build_ids": [detail_build_id],
    }
    version = "ei-" + hashlib.sha256(json.dumps(identity, sort_keys=True).encode("utf-8")).hexdigest()[:16]

    args.output.mkdir(parents=True, exist_ok=False)
    for kind in ("thumb", "detail"):
        (args.output / version / kind).mkdir(parents=True, exist_ok=False)
    for rel in resources:
        (args.output / version / rel).hardlink_to(args.rendered / rel)

    entries: dict[str, Any] = {}
    for eid, ic in sorted(selected.items()):
        rec = images_by_icon[ic]
        entries[eid] = {
            "thumbnail": {
                "url": f"/media/entry-images/{version}/{rec['variants']['thumb']['path']}",
                "width": rec["variants"]["thumb"]["size"][0],
                "height": rec["variants"]["thumb"]["size"][1],
            },
            "detail": {
                "url": f"/media/entry-images/{version}/{rec['variants']['detail']['path']}",
                "width": rec["variants"]["detail"]["size"][0],
                "height": rec["variants"]["detail"]["size"][1],
            },
        }

    manifest = {
        "schema_version": 1,
        "asset_version": version,
        "rag_build_id": rag_build_id,
        "detail_build_ids": [detail_build_id],
        "entries": entries,
    }
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "asset_version": version,
        "rag_build_id": rag_build_id,
        "detail_build_id": detail_build_id,
        "native_entities": len(entries),
        "distinct_icons": len(used_icons),
    }, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ext = sub.add_parser("extract")
    p_ext.add_argument("--archive", type=Path, required=True)
    p_ext.add_argument("--oodle-dll", type=Path, default=Path("tools/WitchyBND-3.0.1.0/oo2core_6_win64.dll"))
    p_ext.add_argument("--convergence-detail", type=Path, required=True)
    p_ext.add_argument("--convergence-params", type=Path, required=True)
    p_ext.add_argument("--only-unmapped-from-mapping", type=Path, default=None)
    p_ext.add_argument("--output", type=Path, required=True)
    p_ext.add_argument("--workers", type=int, default=8)
    p_ext.set_defaults(run=cmd_extract)

    p_pkg = sub.add_parser("package")
    p_pkg.add_argument("--rendered", type=Path, required=True)
    p_pkg.add_argument("--convergence-root", type=Path, required=True)
    p_pkg.add_argument("--convergence-params", type=Path, required=True)
    p_pkg.add_argument("--exclude-vanilla-matched-from-db", action="store_true")
    p_pkg.add_argument("--output", type=Path, required=True)
    p_pkg.set_defaults(run=cmd_package)

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()

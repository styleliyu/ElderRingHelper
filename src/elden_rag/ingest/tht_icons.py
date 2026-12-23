"""The Hollow Throne (重回巅峰) icon ownership, digest and license permission audit."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import re
import sqlite3
import struct
from typing import Any

from elden_rag.domain.dataset import Evidence, Icon
from elden_rag.ingest.convergence import read_param
from elden_rag.ingest.knowledge import Writer
from elden_rag.ingest.tht_adapter import THT_LICENSE, THT_RELEASE_VERSION

_MENU_KNOWLEDGE_RE = re.compile(r"MENU_Knowledge_(\d+)\.dds$", re.IGNORECASE)
_MOD_EXTENDED_ICON_FLOOR = 40000

_ICON_TABLES_BY_NAMESPACE: dict[str, tuple[str, tuple[str, ...]]] = {
    "Weapon": ("EquipParamWeapon", ("iconId",)),
    "Protector": ("EquipParamProtector", ("iconIdM", "iconIdF")),
    "Accessory": ("EquipParamAccessory", ("iconId",)),
    "Goods": ("EquipParamGoods", ("iconId",)),
    "Gem": ("EquipParamGem", ("iconId",)),
}


def inspect_dds_header(path: Path) -> dict[str, Any]:
    """Parse DDS header metadata without external image dependencies."""
    raw = path.read_bytes()
    if len(raw) < 128 or raw[0:4] != b"DDS ":
        raise ValueError(f"invalid DDS header: {path.name}")
    header_size, _flags, height, width = struct.unpack_from("<IIII", raw, 4)
    if header_size != 124 or width <= 0 or height <= 0:
        raise ValueError(f"invalid DDS dimensions: {path.name} ({width}x{height})")
    pf_flags = struct.unpack_from("<I", raw, 80)[0]
    fourcc = raw[84:88].decode("ascii", errors="replace").strip("\x00")
    dxgi_format: int | None = None
    if fourcc == "DX10" and len(raw) >= 132:
        dxgi_format = struct.unpack_from("<I", raw, 128)[0]
    has_alpha = bool((pf_flags & 0x1) or fourcc in {"DXT3", "DXT5", "DX10"})
    return {
        "file_name": path.name,
        "bytes": len(raw),
        "sha256": sha256(raw).hexdigest(),
        "width": int(width),
        "height": int(height),
        "fourcc": fourcc,
        "dxgi_format": dxgi_format,
        "alpha": has_alpha,
    }


def _scan_mod_native_dds(solo_dds_dir: Path) -> dict[int, tuple[Path, dict[str, Any]]]:
    found: dict[int, tuple[Path, dict[str, Any]]] = {}
    if not solo_dds_dir.exists():
        return found
    for path in sorted(solo_dds_dir.rglob("*.dds")):
        match = _MENU_KNOWLEDGE_RE.search(path.name)
        if not match:
            continue
        icon_id = int(match.group(1))
        if icon_id in found:
            raise ValueError(f"duplicate mod DDS icon id: {icon_id}")
        found[icon_id] = (path, inspect_dds_header(path))
    return found


def _load_icon_tables(param_dir: Path) -> dict[str, Any]:
    needed: dict[str, set[str]] = defaultdict(set)
    for table, cols in _ICON_TABLES_BY_NAMESPACE.values():
        needed[table].update(cols)
    loaded: dict[str, Any] = {}
    for table, cols in needed.items():
        path = param_dir / f"{table}.param.xml"
        if path.exists():
            loaded[table] = read_param(param_dir, table, fields=frozenset(cols)).rows
        else:
            loaded[table] = {}
    return loaded


def _row_field_value(row: Any, col: str) -> Any:
    if hasattr(row, "values"):
        if col in row.values:
            return row.values[col]
        if hasattr(row, "defaults"):
            return row.defaults.get(col)
        return None
    if isinstance(row, dict):
        return row.get(col)
    return None


def _parse_game_id(game_id: str) -> tuple[str | None, str | None]:
    if ":" not in game_id:
        return None, None
    ns, tail = game_id.rsplit(":", 1)
    if tail.isdigit():
        return ns, tail
    return ns, None


def _entity_icon_id(
    game_id: str,
    tables: dict[str, Any],
) -> tuple[str | None, str | None, int | None]:
    ns, row_id = _parse_game_id(game_id)
    if ns is None or row_id is None:
        return None, None, None
    spec = _ICON_TABLES_BY_NAMESPACE.get(ns)
    if spec is None:
        return None, None, None
    table_name, cols = spec
    row = tables.get(table_name, {}).get(row_id)
    if row is None:
        return table_name, None, None
    for col in cols:
        raw = _row_field_value(row, col)
        if raw is not None:
            try:
                val = int(float(raw))
            except (TypeError, ValueError):
                val = 0
            if val > 0:
                return table_name, col, val
    return table_name, cols[0], None


def _collect_vanilla_icon_ids(vanilla_param_dir: Path | None) -> set[int] | None:
    if vanilla_param_dir is None or not vanilla_param_dir.exists():
        return None
    tables = _load_icon_tables(vanilla_param_dir)
    ids: set[int] = set()
    for table_name, cols in _ICON_TABLES_BY_NAMESPACE.values():
        for row in tables.get(table_name, {}).values():
            for col in cols:
                raw = _row_field_value(row, col)
                try:
                    val = int(float(raw))
                except (TypeError, ValueError):
                    continue
                if val > 0:
                    ids.add(val)
    return ids


def extract_entity_icon_ids(
    entities: list[tuple[str, str]],
    param_dir: Path,
) -> dict[str, int]:
    """Return {entity_id: icon_id} for all entities whose param table resolves a positive iconId."""
    tables = _load_icon_tables(param_dir)
    result: dict[str, int] = {}
    for eid, gid in entities:
        _table, _col, icon_id = _entity_icon_id(gid, tables)
        if icon_id is not None and icon_id > 0:
            result[eid] = int(icon_id)
    return result


def audit_tht_icons(
    db: sqlite3.Connection,
    release_key: str,
    param_dir: Path,
    solo_dds_dir: Path,
    *,
    vanilla_param_dir: Path | None = None,
) -> dict[str, Any]:
    """Audit icon ownership, digests and binding coverage for one THT standard store."""
    mod_dds = _scan_mod_native_dds(solo_dds_dir)
    tables = _load_icon_tables(param_dir)
    vanilla_icons = _collect_vanilla_icon_ids(vanilla_param_dir)

    entities = db.execute(
        "SELECT id, kind, game_id, primary_flag FROM entities WHERE release=? ORDER BY id",
        (release_key,),
    ).fetchall()

    native_groups: dict[int, list[str]] = defaultdict(list)
    missing_overlay_groups: dict[int, list[str]] = defaultdict(list)
    vanilla_ref_entities: list[str] = []
    no_icon_entities: list[str] = []

    for row in entities:
        eid = str(row["id"])
        gid = str(row["game_id"] or "")
        _table, _col, icon_id = _entity_icon_id(gid, tables)
        if icon_id is None:
            no_icon_entities.append(eid)
            continue
        if icon_id in mod_dds:
            native_groups[icon_id].append(eid)
        elif vanilla_icons is not None:
            if icon_id in vanilla_icons:
                vanilla_ref_entities.append(eid)
            else:
                missing_overlay_groups[icon_id].append(eid)
        elif icon_id >= _MOD_EXTENDED_ICON_FLOOR:
            missing_overlay_groups[icon_id].append(eid)
        else:
            vanilla_ref_entities.append(eid)

    native_assets: list[dict[str, Any]] = []
    for icon_id, (dds_path, meta) in sorted(mod_dds.items()):
        linked = sorted(native_groups.get(icon_id, []))
        rel_path = dds_path.relative_to(solo_dds_dir).as_posix()
        native_assets.append(
            {
                "icon_id": icon_id,
                "asset": f"MENU_Knowledge_{icon_id}",
                "relative_path": rel_path,
                "sha256": meta["sha256"],
                "width": meta["width"],
                "height": meta["height"],
                "fourcc": meta["fourcc"],
                "dxgi_format": meta["dxgi_format"],
                "alpha": meta["alpha"],
                "bytes": meta["bytes"],
                "linked_entities": linked,
                "linked_count": len(linked),
                "shared_across_entities": len(linked) > 1,
            }
        )

    missing_overlay = [
        {"icon_id": icon_id, "entities": sorted(eids), "count": len(eids)}
        for icon_id, eids in sorted(missing_overlay_groups.items())
    ]

    mod_bound_total = sum(item["linked_count"] for item in native_assets)
    unreferenced_dds = [item["asset"] for item in native_assets if item["linked_count"] == 0]

    return {
        "schema_version": 1,
        "release": release_key,
        "summary": {
            "total_entities": len(entities),
            "mod_native_dds_files": len(native_assets),
            "mod_native_referenced_dds": sum(1 for item in native_assets if item["linked_count"] > 0),
            "mod_native_unreferenced_dds": len(unreferenced_dds),
            "mod_native_bound_entities": mod_bound_total,
            "mod_native_shared_icon_groups": sum(1 for item in native_assets if item["shared_across_entities"]),
            "vanilla_baseline_icon_entities": len(vanilla_ref_entities),
            "missing_mod_overlay_icons": len(missing_overlay),
            "missing_mod_overlay_entities": sum(item["count"] for item in missing_overlay),
            "no_icon_entities": len(no_icon_entities),
        },
        "native_assets": native_assets,
        "unreferenced_dds": unreferenced_dds,
        "missing_overlay": missing_overlay,
        "license_policy": {
            "default_uses": ["local"],
            "display_authorized_for_public": False,
            "vanilla_atlas_borrowed": False,
            "controlled_mapping_supported": True,
            "note": (
                "The Hollow Throne ships 14 incremental DDS icons via Gideon without base 00_solo atlas. "
                "Default Evidence uses=('local',) blocks display binding until explicit local-preview approval; "
                "vanilla baseline icons are never copied into mod assets and may only be referenced via a "
                "version-bound, identity- and iconId-verified image permission mapping manifest."
            ),
        },
    }


def bind_tht_icons(
    writer: Writer,
    audit: dict[str, Any],
    solo_dds_dir: Path,
    *,
    allow_local_display: bool = False,
    revision: str = THT_RELEASE_VERSION,
) -> dict[str, Any]:
    """Bind verified mod-native DDS icons through Writer.icon with strict permission checks."""
    uses: tuple[str, ...] = ("local", "display") if allow_local_display else ("local",)
    assets_bound = 0
    links_bound = 0

    for item in audit["native_assets"]:
        linked = set(item["linked_entities"])
        if not linked:
            continue
        dds_path = solo_dds_dir / Path(item["relative_path"])
        evidence = Evidence(
            owner=writer.pub.identity,
            source="tht-standard-solo-dds",
            revision=revision,
            locator=f"solo/{item['relative_path']}#sha256={item['sha256'][:16]}",
            license=THT_LICENSE,
            uses=uses,  # type: ignore[arg-type]
            reviewed=True,
        )
        icon = Icon(
            asset=item["asset"],
            kind="original",
            sha256=item["sha256"],
            width=int(item["width"]),
            height=int(item["height"]),
            alpha=bool(item["alpha"]),
            evidence=evidence,
        )
        writer.icon(icon, linked, dds_path)
        assets_bound += 1
        links_bound += len(linked)

    return {
        "allow_local_display": allow_local_display,
        "assets_bound": assets_bound,
        "links_bound": links_bound,
    }

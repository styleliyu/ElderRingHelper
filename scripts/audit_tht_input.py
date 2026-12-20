"""Run stage-1 input audit and isolated WitchyBND extraction for The Hollow Throne."""
from __future__ import annotations

import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.ingest.tht_audit import audit_tht_source_tree, file_sha256


KEY_PARAM_TABLES = (
    "EquipParamWeapon",
    "EquipParamProtector",
    "EquipParamAccessory",
    "EquipParamGoods",
    "EquipParamGem",
    "Magic",
    "SwordArtsParam",
    "ReinforceParamWeapon",
    "AttackElementCorrectParam",
    "CalcCorrectGraph",
    "SpEffectParam",
    "NpcParam",
    "CharaInitParam",
    "ShopLineupParam",
    "ShopLineupParam_Recipe",
    "EquipMtrlSetParam",
    "ItemLotParam_map",
    "ItemLotParam_enemy",
    "BonfireWarpParam",
    "BuddyParam",
    "BuddyStoneParam",
)


def _run_witchy(witchy: Path, target: Path) -> None:
    proc = subprocess.run(
        [str(witchy), "-s", "-c", "-p", "-u", str(target)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"WitchyBND failed ({proc.returncode}) on {target.name}: {proc.stdout}\n{proc.stderr}"
        )


def _copy_verified(src: Path, dst: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    src_sha = file_sha256(src)
    dst_sha = file_sha256(dst)
    if src_sha != dst_sha:
        raise ValueError(f"copy digest mismatch for {dst.name}")
    return dst_sha


def _param_rows(path: Path) -> dict[str, dict[str, str]]:
    root = ET.parse(path).getroot()
    defaults = {f.attrib["name"]: f.get("defaultValue", "") for f in root.findall("./fields/field")}
    rows: dict[str, dict[str, str]] = {}
    for row in root.findall("./rows/row"):
        key = row.attrib["id"]
        if key in rows:
            raise ValueError(f"duplicate param row {key} in {path.name}")
        rows[key] = defaults | {k: v for k, v in row.attrib.items() if k not in {"id", "name"}}
    return rows


def _norm(value: str | None) -> str | Decimal | None:
    if value is None:
        return None
    try:
        dec = Decimal(value)
        return dec if dec.is_finite() else value
    except InvalidOperation:
        return value


def _diff_param_tables(base_dir: Path, mod_dir: Path) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for table in KEY_PARAM_TABLES:
        base_candidates = [base_dir / "regulation-bin" / f"{table}.param.xml", base_dir / "extracted" / f"{table}.param.xml"]
        base_path = next((p for p in base_candidates if p.is_file()), None)
        mod_path = mod_dir / f"{table}.param.xml"
        if not mod_path.is_file():
            result[table] = {"status": "missing_in_mod"}
            continue
        if base_path is None:
            result[table] = {"status": "missing_in_vanilla_extracted", "mod_sha256": file_sha256(mod_path)}
            continue
        base_rows = _param_rows(base_path)
        mod_rows = _param_rows(mod_path)
        shared = base_rows.keys() & mod_rows.keys()
        changed = []
        for key in sorted(shared, key=int):
            diff_fields = sorted(
                field
                for field in base_rows[key].keys() | mod_rows[key].keys()
                if _norm(base_rows[key].get(field)) != _norm(mod_rows[key].get(field))
            )
            if diff_fields:
                changed.append({"row_id": key, "changed_fields": diff_fields})
        result[table] = {
            "status": "compared",
            "vanilla_rows": len(base_rows),
            "mod_rows": len(mod_rows),
            "shared_ids": len(shared),
            "changed_shared_ids": len(changed),
            "unchanged_shared_ids": len(shared) - len(changed),
            "only_in_mod_ids": sorted(mod_rows.keys() - base_rows.keys(), key=int),
            "only_in_vanilla_ids": sorted(base_rows.keys() - mod_rows.keys(), key=int),
            "changed_samples": changed[:10],
        }
    return result


def _diff_standard_vs_randomizer_params(std_dir: Path, rand_dir: Path) -> dict[str, dict]:
    std_files = {p.name: p for p in sorted(std_dir.glob("*.param"))}
    rand_files = {p.name: p for p in sorted(rand_dir.glob("*.param"))}
    differing_binary = sorted(
        name for name in std_files.keys() & rand_files.keys()
        if file_sha256(std_files[name]) != file_sha256(rand_files[name])
    )
    table_diffs: dict[str, dict] = {}
    for name in differing_binary:
        table = name.removesuffix(".param")
        std_xml = std_dir / f"{table}.param.xml"
        rand_xml = rand_dir / f"{table}.param.xml"
        if std_xml.is_file() and rand_xml.is_file():
            s_rows = _param_rows(std_xml)
            r_rows = _param_rows(rand_xml)
            shared = s_rows.keys() & r_rows.keys()
            changed = [
                {
                    "row_id": key,
                    "changed_fields": sorted(
                        f for f in s_rows[key].keys() | r_rows[key].keys()
                        if _norm(s_rows[key].get(f)) != _norm(r_rows[key].get(f))
                    ),
                }
                for key in sorted(shared, key=int)
                if any(_norm(s_rows[key].get(f)) != _norm(r_rows[key].get(f)) for f in s_rows[key].keys() | r_rows[key].keys())
            ]
            table_diffs[table] = {
                "standard_rows": len(s_rows),
                "randomizer_rows": len(r_rows),
                "only_in_standard_ids": sorted(s_rows.keys() - r_rows.keys(), key=int),
                "only_in_randomizer_ids": sorted(r_rows.keys() - s_rows.keys(), key=int),
                "changed_shared_count": len(changed),
                "changed_samples": changed[:15],
            }
        else:
            table_diffs[table] = {"binary_diff_only": True}
    return {
        "only_in_standard_tables": sorted(std_files.keys() - rand_files.keys()),
        "only_in_randomizer_tables": sorted(rand_files.keys() - std_files.keys()),
        "differing_binary_tables": differing_binary,
        "table_diffs": table_diffs,
    }


def _inventory_fmg_dir(directory: Path) -> list[dict]:
    items = []
    for xml_path in sorted(directory.glob("*.fmg.xml")):
        root = ET.parse(xml_path).getroot()
        entries = root.findall("./entries/text")
        statuses: Counter[str] = Counter()
        for node in entries:
            val = (node.text or "").strip()
            if not val:
                statuses["empty"] += 1
            elif val.lower() in {"%null%", "dummy", "dlc dummy", "[error]", "<error>"}:
                statuses["placeholder"] += 1
            else:
                statuses["text"] += 1
        items.append({
            "file": xml_path.name,
            "rows": len(entries),
            "statuses": dict(statuses),
            "sha256": file_sha256(xml_path),
        })
    return items


def run_stage1(
    mod_root: Path,
    *,
    vanilla_sources_root: Path,
    output_dir: Path,
    witchy_exe: Path,
    archive_zip: Path | None = None,
) -> dict:
    project_root = Path(__file__).resolve().parents[1]
    require_ignored(output_dir / "audit-manifest.json", project_root)
    if output_dir.exists():
        raise FileExistsError(f"output directory already exists; choose a fresh directory: {output_dir}")

    audit = audit_tht_source_tree(
        mod_root,
        vanilla_sources_root=vanilla_sources_root,
        archive_zip=archive_zip,
        hash_all_active=False,
    )

    output_dir.mkdir(parents=True, exist_ok=False)
    decoded_std = output_dir / "decoded/standard"
    decoded_rand = output_dir / "decoded/randomizer-negative"
    decoded_icons = output_dir / "decoded/icons"

    # 1. Copy and unpack standard-mode regulation.bin
    std_reg = decoded_std / "regulation.bin"
    _copy_verified(mod_root / "mod/regulation.bin", std_reg)
    _run_witchy(witchy_exe, std_reg)
    std_reg_dir = decoded_std / "regulation-bin"
    if not std_reg_dir.is_dir():
        raise RuntimeError("expected regulation-bin directory after WitchyBND unpack")

    # 2. Copy and unpack standard-mode zhocn and zhotw msg bundles
    msg_inventory: dict[str, dict[str, list[dict]]] = {}
    for lang in ("zhocn", "zhotw"):
        msg_inventory[lang] = {}
        for kind in ("item", "menu"):
            src = mod_root / f"mod/msg/{lang}/{kind}_dlc02.msgbnd.dcx"
            if not src.is_file():
                continue
            dst = decoded_std / "msg" / lang / f"{kind}_dlc02.msgbnd.dcx"
            _copy_verified(src, dst)
            _run_witchy(witchy_exe, dst)
            unpacked = dst.parent / f"{kind}_dlc02-msgbnd-dcx"
            msg_inventory[lang][kind] = _inventory_fmg_dir(unpacked)

    # 3. Copy and unpack randomizer regulation.bin into an isolated negative-only folder
    rand_reg = decoded_rand / "regulation.bin"
    _copy_verified(mod_root / "mod/bin/randomizer/regulation.bin", rand_reg)
    _run_witchy(witchy_exe, rand_reg)
    rand_reg_dir = decoded_rand / "regulation-bin"

    # 4. Copy and unpack the 14 Gideon THT solo detail icon TPF overlays
    solo_icons: list[dict] = []
    solo_src_dir = mod_root / "mod/menu/deploy/projects/THT/solo"
    if solo_src_dir.is_dir():
        for tpf_src in sorted(solo_src_dir.glob("*.tpf.dcx")):
            tpf_dst = decoded_icons / "solo" / tpf_src.name
            tpf_sha = _copy_verified(tpf_src, tpf_dst)
            _run_witchy(witchy_exe, tpf_dst)
            unpacked_dir = tpf_dst.parent / tpf_src.name.replace(".", "-")
            dds_files = sorted(unpacked_dir.glob("*.dds")) if unpacked_dir.is_dir() else []
            solo_icons.append({
                "tpf_file": tpf_src.name,
                "tpf_sha256": tpf_sha,
                "dds_files": [
                    {"name": d.name, "bytes": d.stat().st_size, "sha256": file_sha256(d)}
                    for d in dds_files
                ],
            })

    # 5. Binary-compare all standard-mode param files against vanilla regulation-bin
    vanilla_reg_dir = vanilla_sources_root / "eldenring-local-params/regulation-bin"
    std_params = {p.name: p for p in sorted(std_reg_dir.glob("*.param"))}
    van_params = {p.name: p for p in sorted(vanilla_reg_dir.glob("*.param"))}
    changed_param_bins = sorted(
        name for name in std_params.keys() & van_params.keys()
        if file_sha256(std_params[name]) != file_sha256(van_params[name])
    )

    std_version = ET.parse(std_reg_dir / "_witchy-bnd4.xml").getroot().findtext("version")
    van_version = ET.parse(vanilla_reg_dir / "_witchy-bnd4.xml").getroot().findtext("version")
    rand_version = ET.parse(rand_reg_dir / "_witchy-bnd4.xml").getroot().findtext("version")

    extraction_summary = {
        "standard_regulation_version": std_version,
        "vanilla_regulation_version": van_version,
        "randomizer_regulation_version": rand_version,
        "standard_param_binary_count": len(std_params),
        "standard_param_xml_count": len(list(std_reg_dir.glob("*.param.xml"))),
        "vanilla_param_binary_count": len(van_params),
        "only_in_mod_param_tables": sorted(std_params.keys() - van_params.keys()),
        "only_in_vanilla_param_tables": sorted(van_params.keys() - std_params.keys()),
        "changed_binary_param_tables_count": len(changed_param_bins),
        "changed_binary_param_tables": changed_param_bins,
        "key_param_comparisons": _diff_param_tables(vanilla_sources_root / "eldenring-local-params", std_reg_dir),
        "standard_vs_randomizer_regulation": _diff_standard_vs_randomizer_params(std_reg_dir, rand_reg_dir),
        "msg_inventory": msg_inventory,
        "solo_detail_icon_overlays": solo_icons,
    }

    full_report = audit | {"extraction": extraction_summary}
    (output_dir / "audit-manifest.json").write_text(
        json.dumps(full_report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return full_report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mod-root", type=Path, required=True)
    parser.add_argument("--vanilla-sources", type=Path, default=Path("data/sources"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--witchy", type=Path, default=Path("tools/WitchyBND-3.0.1.0/WitchyBND.exe"))
    parser.add_argument("--archive-zip", type=Path, default=None)
    args = parser.parse_args()

    report = run_stage1(
        args.mod_root,
        vanilla_sources_root=args.vanilla_sources,
        output_dir=args.output,
        witchy_exe=args.witchy,
        archive_zip=args.archive_zip,
    )
    print(json.dumps({
        "status": report["status"],
        "baseline_exact_match": report["baseline"]["exact_match"],
        "archive_exact_match": (report["archive_verification"] or {}).get("exact_match"),
        "standard_regulation_version": report["extraction"]["standard_regulation_version"],
        "changed_binary_param_tables_count": report["extraction"]["changed_binary_param_tables_count"],
        "randomizer_diff_tables": report["extraction"]["standard_vs_randomizer_regulation"]["differing_binary_tables"],
        "solo_icon_tpf_count": len(report["extraction"]["solo_detail_icon_overlays"]),
        "missing_inputs_count": len(report["missing_inputs"]),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

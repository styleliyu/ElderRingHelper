"""Audit an isolated WitchyBND extraction; never build or activate a dataset.

Text rows retain their language, table and layer. Same-table parameter IDs are
comparison candidates only, not verified entity identities or gameplay changes.
"""
from __future__ import annotations

import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from elden_rag.evaluation.player_coverage import require_ignored


TABLES = (
    "EquipParamWeapon", "EquipParamProtector", "EquipParamAccessory", "EquipParamGoods",
    "EquipParamGem", "Magic", "SwordArtsParam", "ReinforceParamWeapon", "SpEffectParam",
    "NpcParam", "ItemLotParam_map", "ItemLotParam_enemy", "ShopLineupParam",
)


def parameter_rows(path: Path) -> dict[str, dict[str, str]]:
    root = ET.parse(path).getroot()
    defaults = {field.attrib["name"]: field.get("defaultValue", "") for field in root.findall("./fields/field")}
    rows = {}
    for row in root.findall("./rows/row"):
        key = row.attrib["id"]
        if key in rows:
            raise ValueError(f"duplicate parameter row {key}: {path}")
        rows[key] = defaults | {name: value for name, value in row.attrib.items() if name not in {"id", "name"}}
    return rows


def normalized(value: str | None) -> str | Decimal | None:
    if value is None:
        return None
    try:
        number = Decimal(value)
        return number if number.is_finite() else value
    except InvalidOperation:
        return value


def compare_parameters(original: dict, mod: dict) -> dict:
    shared = original.keys() & mod.keys()
    changed = []
    for key in sorted(shared, key=int):
        fields = sorted(name for name in original[key].keys() | mod[key].keys()
                        if normalized(original[key].get(name)) != normalized(mod[key].get(name)))
        if fields:
            changed.append({"row_id": key, "fields": fields})
    return {
        "original_rows": len(original), "mod_rows": len(mod), "shared_ids": len(shared),
        "changed_shared_ids": len(changed), "equal_shared_ids": len(shared) - len(changed),
        "only_in_mod_ids": sorted(mod.keys() - original.keys(), key=int),
        "only_in_original_ids": sorted(original.keys() - mod.keys(), key=int),
        "changed_samples": changed[:10], "identity_status": "unreviewed",
    }


def text_rows(path: Path) -> list[dict]:
    rows = []
    seen = set()
    for entry in ET.parse(path).getroot().findall("./entries/text"):
        key = entry.attrib["id"]
        if key in seen:
            raise ValueError(f"duplicate text row {key}: {path}")
        seen.add(key)
        value = entry.text or ""
        stripped = value.strip()
        placeholder = stripped.lower() in {"%null%", "dummy", "dlc dummy", "[error]", "<error>"}
        rows.append({"record_id": key, "text": value,
                     "status": "empty" if not stripped else "placeholder" if placeholder else "candidate"})
    return rows


def inspect(mod: Path, snapshot: Path, original: Path, output: Path) -> dict:
    project = Path(__file__).resolve().parents[1]
    require_ignored(output / "report.json", project)
    # Refuse output within either source tree and retain previous audit runs.
    for source in (mod, original, snapshot):
        if output == source or source in output.parents:
            raise ValueError("output must be separate from source and extraction directories")
    copies = [(mod / "mod/regulation.bin", snapshot / "regulation.bin")]
    copies += [(mod / f"mod/msg/{language}/{kind}_dlc02.msgbnd.dcx",
                snapshot / f"{language}/{kind}_dlc02.msgbnd.dcx")
               for language in ("zhocn", "engus") for kind in ("item", "menu")]
    for source, copy in copies:
        if source.read_bytes() != copy.read_bytes():
            raise ValueError(f"snapshot differs from supplied Mod: {source.name}")
    mod_params = snapshot / "regulation-bin"
    revision = ET.parse(mod_params / "_witchy-bnd4.xml").getroot().findtext("version")
    original_revision = ET.parse(original / "regulation-bin/_witchy-bnd4.xml").getroot().findtext("version")
    comparisons = {}
    source_errors = []
    for table in TABLES:
        candidates = [original / folder / f"{table}.param.xml" for folder in ("regulation-bin", "extracted")]
        base = next((path for path in candidates if path.is_file()), None)
        source = mod_params / f"{table}.param.xml"
        if base is None or not source.is_file():
            comparisons[table] = {"status": "missing_comparison_input"}
            continue
        try:
            comparisons[table] = {
                "original_path": str(base), "mod_path": str(source),
                **compare_parameters(parameter_rows(base), parameter_rows(source)),
            }
        except ValueError as error:
            # Keep the raw extraction and quarantine ambiguous tables instead of
            # picking a duplicate row or abandoning all other preparation work.
            comparisons[table] = {"status": "ambiguous_source", "error": str(error)}
            source_errors.append(str(error))
    tables = []
    pending = []
    for language in ("zhocn", "engus"):
        for kind in ("item", "menu"):
            files = sorted((snapshot / language / f"{kind}_dlc02-msgbnd-dcx").glob("*.fmg.xml"))
            if not files:
                raise ValueError(f"missing extracted text tables: {language}/{kind}")
            for path in files:
                name = path.name.removesuffix(".fmg.xml")
                layer = "dlc01" if name.endswith("_dlc01") else "dlc02" if name.endswith("_dlc02") else "base"
                meta = {"language": language, "bundle": kind, "table": name, "layer": layer,
                        "source": str(path.relative_to(snapshot))}
                try:
                    rows = text_rows(path)
                except ValueError as error:
                    source_errors.append(str(error))
                    tables.append(meta | {"status": "ambiguous_source"})
                    continue
                tables.append(meta | {"rows": len(rows), "statuses": dict(Counter(row["status"] for row in rows))})
                pending.extend(meta | row for row in rows)
    inventory = Counter()
    for path in (mod / "mod").rglob("*"):
        if path.is_file():
            relative = path.relative_to(mod / "mod")
            inventory[relative.parts[0]] += 1
    report = {
        "status": "prepared_not_imported", "dataset_candidate": "convergence",
        "version_marker": (mod / "version.txt").read_text(encoding="utf-8-sig").strip(),
        "mod_root": str(mod), "snapshot_root": str(snapshot),
        "parameter_revision": revision, "original_parameter_revision": original_revision,
        "baseline_status": "revision_matches_exact_base_unconfirmed" if revision == original_revision else "revision_mismatch",
        "parameter_tables": len(list(mod_params.glob("*.param.xml"))), "inventory": dict(inventory),
        "source_errors": source_errors, "import_ready": False,
        "copied_inputs": [{"source": str(source), "copy": str(copy), "bytes": source.stat().st_size,
                           "source_mtime_ns": source.stat().st_mtime_ns} for source, copy in copies],
        "text_tables": tables, "text_rows": len(pending), "parameter_comparison_candidates": comparisons,
        "limits": ["Text layers are not merged or marked as DLC ownership.",
                   "Candidate text may contain internal labels; not a publishable entity list.",
                   "Matching numeric row IDs do not establish matching entity identity.",
                   "Only-in-Mod rows do not establish new gameplay entities; absent rows do not establish removal.",
                   "Map, event, DLL behaviour and runtime conditional effects are not interpreted.",
                   "No serving database, current manifest, vectors or original sources changed."],
    }
    output.mkdir(parents=True, exist_ok=False)
    (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (output / "text-rows.jsonl").open("w", encoding="utf-8") as stream:
        for row in pending:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mod-root", required=True, type=Path)
    parser.add_argument("--snapshot-root", required=True, type=Path)
    parser.add_argument("--original-params", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = inspect(*(path.resolve() for path in (args.mod_root, args.snapshot_root, args.original_params, args.output)))
    print(json.dumps({"status": report["status"], "parameter_tables": report["parameter_tables"],
                      "text_tables": len(report["text_tables"]), "text_rows": report["text_rows"]}))


if __name__ == "__main__":
    main()

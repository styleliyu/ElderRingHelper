"""Rebuild the local collision checks in memory, without saving or approving records.

uv run --offline --no-sync python -B -m scripts.audit_wiki_acquisition_repairs --release VANILLA_DIR
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sqlite3

from elden_rag.domain.acquisition import sanitize_acquisition_dict
from elden_rag.ingest.er_ap_cleaning import build_cleaned_er_ap_acquisitions
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage import acquisition_repairs as repair
from scripts import build_p0_knowledge as p0


_ARCHIVE = "00d75b6941478d11db0ffd72a36a75f993044fcb2a8951d46f15658283d13963"
_ENEMY = "50b814ad208467208a76cee23490975d8857a48557e1f409ebfff3de0e8dd77b"
_SHOP = "16b54699b2500cc7e311baf6236f2909f81064cde93934d15a6997e54c92c27e"


def _check(path: Path, expected: str) -> None:
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("unregistered file")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("input changed")


def _inputs() -> tuple[list[dict], dict]:
    spec = p0.load_json(p0.CONFIG_PATH.with_name("github_p0_sources.json"))["sources"]["er_archipelago"]
    archive = p0.load_json(p0.ER_ARCHIPELAGO.parent / "manifest.json")
    record, = (r for r in archive["sources"] if r["source_id"] == "er_archipelago")
    if (repair._digest(record) != _ARCHIVE or [r["path"] for r in record["files"]] != spec["files"]
            or any(record[key] != value for key, value in spec.items() if key != "files")):
        raise ValueError("registration changed")
    for row in record["files"]:
        _check(p0.ER_ARCHIPELAGO / row["path"], row["sha256"])
    config = p0.load_json(p0.CONFIG_PATH)
    refs = [p0.source_ref(config, key) for key in ("local_regulation", "er_archipelago_locations")]
    if [repair._digest(ref) for ref in refs] != [repair._REGULATION, repair._LOCATION]:
        raise ValueError("source usage changed")
    _check(p0.LOCAL_REGULATION_BND.parent / "regulation.bin", refs[0]["revision"].removeprefix("sha256:"))
    tables = {}
    for name, digest in (("ItemLotParam_map", repair._MAP_LOTS), ("ItemLotParam_enemy", _ENEMY),
                         ("ShopLineupParam", _SHOP)):
        path = p0.LOCAL_REGULATION_BND / (name + ".param.xml")
        _check(path, digest)
        tables[name] = p0.load_param(path)
    return refs, tables


def _rebuild(detail: DetailReadOnlyRepository, rag: ReadOnlyRepository) -> dict[str, dict]:
    refs, tables = _inputs()
    source = p0.ER_ARCHIPELAGO_TABLES
    items = p0.load_python_literal(source / "item_ids.py", "LOCATION_ITEM")
    catalogue = p0.load_python_literal(source / "item_ids.py", "ITEM_CATALOG")
    lots = p0.load_json(p0.ER_ARCHIPELAGO_LOTS)
    entities = [dict(row) for row in detail._ro_conn().execute(
        "SELECT entity_id,name_en,name_zh,entity_type FROM entities WHERE build_id=?", (detail.build_id,)
    )]
    rebuilt, audits, _ = build_cleaned_er_ap_acquisitions(
        entities=entities, locations=p0.load_python_literal(source / "data.py", "LOCATIONS"),
        location_tags=p0.load_python_literal(source / "location_tags.py", "LOCATION_TAGS"),
        shop_row_ids=p0.load_python_literal(source / "shop_data.py", "SHOP_ROW_IDS"),
        check_lots=lots, shop_rows=tables["ShopLineupParam"], source_refs=refs,
        lot_rows={"map": tables["ItemLotParam_map"], "enemy": tables["ItemLotParam_enemy"]},
    )
    fixed = {(a["external_location_id"], a["selected_entities"][0]) for a in audits
             if a["status"] == "fixed" and a["reason"] == "product_name_disambiguated_multi_candidate"
             and len(a["selected_entities"]) == 1}
    names = {r["entity_id"]: r["name_en"] for r in entities}
    old, current = defaultdict(list), defaultdict(list)
    unavailable = repair._unavailable_exchanges(detail, rag)
    for row in detail.iter_acquisitions():
        if row["acquisition_id"] in unavailable:
            continue
        current[row["entity_id"]].append(row)
        if row["acquisition_id"].startswith("er-ap:"):
            old[row["source_record_id"]].append(row)
    result = {}
    for row in rebuilt:
        key, member, flag = row["source_record_id"], row["entity_id"], row["source_flag_id"]
        if (row["acquisition_type"] != "boss_reward" or (key, member) not in fixed
                or row["verification_status"] != "verified_item_id_with_derived_region"
                or len(old[key]) != 1 or len(current[member]) != 1):
            continue
        before, award = old[key][0], current[member][0]
        if (before["entity_id"] == member or before["source_flag_id"] != flag
                or award["acquisition_type"] != "boss_reward" or award["source_flag_id"] != flag
                or sanitize_acquisition_dict(award) is not None
                or not award["acquisition_id"].startswith(("p10-boss-reward:", "p10-event:boss_reward:"))
                or award["local_param_row_id"] != row["local_param_row_id"]):
            continue
        name = items[int(key)]
        full = catalogue[name]
        lot_id = row["local_param_row_id"]
        lot = tables["ItemLotParam_map"][lot_id]
        slot, = (int(tag.split(":")[-1]) for tag in row["source_tags"] if tag.startswith("ItemLotParam_map:"))
        suffix = f"{slot:02}"
        if (name != names[member] or full not in lots["items"][flag] or p0.decode_full_item_id(full) != member
                or not award["acquisition_id"].endswith(f":{lot_id}:{slot}:{member}")
                or int(lot["lotItemNum" + suffix]) <= 0 or int(lot["lotItemBasePoint" + suffix]) <= 0):
            raise ValueError("item and slot disagree")
        binding = repair._digest([before["acquisition_id"], award["acquisition_id"], flag, row["region"]])
        if binding in result:
            raise ValueError("repeated binding")
        result[binding] = row
    return result


def audit(release: Path) -> dict:
    with (ReadOnlyRepository.open_current(release / "rag") as rag,
          DetailReadOnlyRepository.open_current(release / "detail") as detail):
        if not repair._pair(rag, detail):
            raise ValueError("unexpected pair")
        rebuilt = _rebuild(detail, rag)
        if not rebuilt or rebuilt.keys() != repair._BINDINGS:
            raise ValueError("binding set changed")
        scopes = Counter()
        for repo, other in ((rag, detail), (detail, rag)):
            plan = repair.acquisition_repairs(repo, other)
            if not plan or set(plan.by_id) != {row["acquisition_id"] for row in rebuilt.values()}:
                raise ValueError("reader disagrees")
            for row in rebuilt.values():
                fixed = plan.by_id[row["acquisition_id"]]
                location = row["location"].partition(" - ")[2]
                if fixed["location"] not in (None, location) or fixed["source_entity_id"] is not None:
                    raise ValueError("unsupported location or provider")
                expected = {k: v for k, v in row.items() if k not in {"schema_version", "source_entity", "location"}}
                if not expected.items() <= fixed.items():
                    raise ValueError("projection mismatch")
                if repo is detail:
                    scopes["reference" if fixed["location"] else "region_only"] += 1
        return {"status": "matched", "bindings": len(rebuilt), "layers": 2, **scopes}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True)
    try:
        print(json.dumps(audit(parser.parse_args().release), sort_keys=True))
    except (IndexError, KeyError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
        raise SystemExit(f"Acquisition source or projection check failed ({type(exc).__name__}).") from None

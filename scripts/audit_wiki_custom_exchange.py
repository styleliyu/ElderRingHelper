"""Read-only review of the vanilla type-5 transposition, never an acquisition import.

Run with python -m scripts.audit_wiki_custom_exchange --release VANILLA_DIR.
An optional --provider-run compares retained XML against an earlier local review.
--run NAME writes private evidence only. --check-run NAME checks it byte-for-byte.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable, Iterable
from contextlib import closing
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, TypeVar
from xml.etree import ElementTree

from elden_rag.application.catalog import CatalogService
from elden_rag.application.topic_remembrances import read_remembrances
from elden_rag.domain.p0 import SourceRef
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.ingest.player_acquisition import REVISION, SHOP_TYPES, file_hash, read_tsv, verify_snapshot
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.map_routes import _local_record
from elden_rag.storage.provider_audit import digest, pinned_manifest
from elden_rag.storage.topic_remembrances import (
    _BUILD, _CUSTOM_DETAIL, _REGULATION, _TABLE_PATH, _registered, is_remembrance_exchange, remembrances_available,
)

if __package__:
    from ._private_output import staged_output
else:
    from _private_output import staged_output


ROOT = Path(__file__).resolve().parents[1]
_T = TypeVar("_T")
SLOT = "101932"
SHOP_LINE = 486
VERSION = "1.17.1"
TABLES = ("shop_rows", "merchant_shops", "shop_open_ranges")
PARAMETERS = {
    "ShopLineupParam": SLOT, "EquipMtrlSetParam": "900054", "EquipParamCustomWeapon": "4400039",
    "EquipParamWeapon": "3500000", "EquipParamGem": "400000", "SwordArtsParam": "4000",
}
MEMBERS = {
    "material": ("er:goods:2002900", "consumable"),
    "weapon": ("er:weapon:" + PARAMETERS["EquipParamWeapon"], "weapon"),
    "ash": ("er:gem:" + PARAMETERS["EquipParamGem"], "ash_of_war"),
    "ash_skill": ("er:skill:" + PARAMETERS["SwordArtsParam"], "skill"),
    "base_default_skill": ("er:skill:101", "skill"),
}


class ReviewMismatch(ValueError):
    """Only static diagnostics may be printed by the command."""


def require(ok: object, message: str) -> None:
    if not ok:
        raise ReviewMismatch(message)


def single(values: Iterable[_T], label: str) -> _T:
    rows = list(values)
    require(len(rows) == 1, label)
    return rows[0]


def _param(path: Path, key: str, *, on_chunk: Callable[[bytes], None] | None = None) -> dict[str, str]:
    """Parse a single row and let the caller pin the very same byte stream."""
    defaults, selected = {}, []
    parser = ElementTree.XMLPullParser()
    with path.open("rb") as stream:
        while chunk := stream.read(64 * 1024):
            if on_chunk is not None:
                on_chunk(chunk)
            parser.feed(chunk)
            for _, element in parser.read_events():
                if element.tag == "field":
                    defaults[element.attrib["name"]] = element.get("defaultValue", "")
                elif element.tag == "row" and element.attrib["id"] == key:
                    selected.append(defaults | element.attrib)
                element.clear()
    parser.close()
    return single(selected, "missing or ambiguous parameter row")


def _inputs(build: dict) -> tuple[dict, dict, dict]:
    source = ROOT / "data/sources"
    params = source / "eldenring-local-params"
    ap = source / "p10-acquisition/archipelago-b8173e6-tables"
    manifest_path = source / "detail-structured/source_manifest.json"
    require(all(p.resolve() == p for p in (manifest_path, params / "regulation.bin", ap / "manifest.json")),
            "redirected evidence manifest")
    manifest_bytes = manifest_path.read_bytes()
    manifest_sha = sha256(manifest_bytes).hexdigest()
    detail = build["detail_input_manifest"]
    require(detail["game_version"] == VERSION and all(
        build[name]["source_manifest_sha256"] == manifest_sha
        for name in ("detail_input_manifest", "recipe_input_manifest", "structured_input_manifest")
    ), "unbound parameter manifest")
    manifest = json.loads(manifest_bytes)
    canonical = manifest["canonical_source"]
    regulation = file_hash(params / "regulation.bin")
    require(_local_record(canonical) and _local_record(manifest) and "sha256:" + regulation == _REGULATION
            and canonical["sha256"] == regulation and canonical["game_executable_file_version"] == "2.7.1.0"
            and int(canonical["regulation_version_code"]) == 11711000, "wrong canonical regulation")
    parameter_rows, hashes = {}, {}
    for name, key in PARAMETERS.items():
        folder = "extracted" if name in ("EquipParamWeapon", "EquipParamGem", "SwordArtsParam") else "regulation-bin"
        path = params / folder / (name + ".param.xml")
        require(path.resolve() == path, "redirected parameter")
        checksum = sha256()
        parameter_rows[name] = _param(path, key, on_chunk=checksum.update)
        hashes[name] = checksum.hexdigest()
        if name != "ShopLineupParam":
            record = single((r for r in manifest["tables"] if r["name"] == name), "unbound parameter")
            require(_local_record(record) and ROOT / record["path"] == path and record["sha256"] == hashes[name],
                    "parameter manifest mismatch")
            if name in ("EquipParamCustomWeapon", "EquipParamWeapon"):
                require(detail["table_hashes"][name] == hashes[name], "detail parameter mismatch")
        else:
            # The retained shop XML is absent from this build's manifest. Never
            # silently carry the gap forward when a later build starts binding it.
            require(not any(r["name"] == name for r in manifest["tables"])
                    and name not in detail["table_hashes"], "shop binding changed")
    snapshot = verify_snapshot(ap, required=tuple(f"greenfield/{name}.tsv" for name in TABLES))
    require(_local_record(snapshot), "withdrawn shop snapshot")
    tables = {name: read_tsv(ap / f"greenfield/{name}.tsv") for name in TABLES}
    return parameter_rows, tables, {
        "regulation_sha256": regulation, "source_manifest_sha256": manifest_sha,
        "param_sha256": hashes, "ap_revision": REVISION, "shop_manifest_sha256": file_hash(ap / "manifest.json"),
    }


def review_configuration(params: dict, tables: dict) -> dict:
    shop, material, custom = (params[t] for t in ("ShopLineupParam", "EquipMtrlSetParam", "EquipParamCustomWeapon"))
    require(all(params[t]["id"] == key for t, key in PARAMETERS.items()), "wrong parameter identity")
    line, stock = single(((i, row) for i, row in enumerate(tables["shop_rows"], 1)
                          if row["row_id"] == SLOT), "ambiguous shop")
    require(line == SHOP_LINE and all(stock[a] == shop[b] for a, b in (
        ("equip_type", "equipType"), ("equip_id", "equipId"), ("value", "value"),
        ("stock_flag", "eventFlag_forStock"), ("sell_qty", "sellQuantity"), ("release_flag", "eventFlag_forRelease"),
    )), "independent shop fields differ")
    opener = single((row for row in tables["shop_open_ranges"] if int(row["begin"]) <= int(SLOT) <= int(row["end"])),
                    "missing or ambiguous opening")
    merchant = single((row for row in tables["merchant_shops"] if row["row_id"] == SLOT), "ambiguous merchant")
    slots = [int(r["row_id"]) for r in tables["shop_rows"]
             if int(opener["begin"]) <= int(r["row_id"]) <= int(opener["end"])]
    require(opener["opener"] == "OpenTranspositionShop" and re.fullmatch(r"[0-9]+", merchant["talk_id"])
            and opener["talk_ids"] == "t" + merchant["talk_id"]
            and (opener["begin"], opener["end"]) == ("101898", "101949")
            and len(slots) == int(opener["check_rows"]) == 51 and set(slots) == set(range(101898, 101949)),
            "opening or merchant mismatch")
    require(shop["equipType"] == "5" and shop["equipId"] == custom["id"] and shop["mtrlId"] == material["id"]
            and shop["costType"] == shop["value"] == shop["eventFlag_forRelease"] == "0"
            and shop["setNum"] == shop["sellQuantity"] == shop["value_Magnification"] == "1"
            and int(shop["eventFlag_forStock"]) > 0, "unexpected offer or price")
    require(material["materialCate01"] == "4" and material["itemNum01"] == "1"
            and "er:goods:" + material["materialId01"] == MEMBERS["material"][0]
            and all(material[f"materialId{i:02}"] == "-1" for i in range(2, 7)), "incomplete trade requirements")
    require(custom["reinforceLv"] == "0" and custom["baseWepId"] == params["EquipParamWeapon"]["id"]
            and custom["gemId"] == params["EquipParamGem"]["id"]
            and params["EquipParamGem"]["swordArtsParamId"] == params["SwordArtsParam"]["id"]
            and "er:skill:" + params["EquipParamWeapon"]["swordArtsParamId"] == MEMBERS["base_default_skill"][0],
            "unbound custom weapon or skill")
    return {
        "slot": SLOT, "shop_record": line, "configuration_id": custom["id"], "material_set": material["id"],
        "material_quantity": int(material["itemNum01"]), "additional_runes": int(shop["value"]),
        "upgrade_level": int(custom["reinforceLv"]), "configured_offers": 1,
        "stock_flag_present": int(shop["eventFlag_forStock"]) > 0, "menu_conditions": "unknown",
    }


def _bindings(repo: ReadOnlyRepository) -> None:
    db, build = repo._ro_conn(), repo.build_id
    require(not repo.public_only and not repo.is_mod_guide and not getattr(repo, "_overlay_mode", False)
            and _local_record(repo.manifest), "unapproved repository")
    # The sibling verifies the registered source pair, never the missing slot's costs.
    rows = db.execute("""
        SELECT * FROM acquisitions WHERE build_id=? AND
          (local_param_row_id IN (?, '101933') OR acquisition_id LIKE 'p10-shop:101932:%'
           OR source_record_id=? OR requirements_json LIKE '%EquipMtrlSetParam:900054:%')
    """, (build, SLOT, f"shop_rows.tsv:{SHOP_LINE}"))
    sibling = repo._decode_row("acquisitions", single(rows, "slot already mapped or sibling missing"))
    require(sibling["local_param_row_id"] == "101933" and is_remembrance_exchange(sibling)
            and len(sibling["requirements"]) == 1 and sibling["requirements"][0]["entity_id"] == MEMBERS["material"][0],
            "sibling registration changed")
    registered = _registered(repo)
    refs = [SourceRef.model_validate(r) for r in sibling["source_refs"]]
    shop = single((r for r in refs if r.source_id == "p10_archipelago_vanilla_tables"), "shop source mismatch")
    merchant = shop.model_copy(update={"path": _TABLE_PATH + "merchant_shops.tsv"})
    require(registered.issuperset(refs) and merchant in registered
            and not any(r.path == _TABLE_PATH + "shop_open_ranges.tsv" for r in registered),
            "shop registration changed")
    regulation = single((r for r in refs if r.source_id == "local_regulation"), "regulation source mismatch")
    bindings = db.execute("""
        SELECT * FROM weapon_skill_relations WHERE build_id=? AND weapon_entity_id=?
          AND (is_default=1 OR skill_entity_id=? OR EXISTS (SELECT 1 FROM json_each(gem_entity_ids_json) WHERE value=?))
    """, (build, MEMBERS["weapon"][0], MEMBERS["ash_skill"][0], MEMBERS["ash"][0])).fetchall()
    verify_skills(bindings, regulation)


def verify_skills(bindings: list[sqlite3.Row], regulation: SourceRef) -> None:
    expected = {
        (MEMBERS["base_default_skill"][0], "built_in", "default_active", 1, 1, ()),
        (MEMBERS["ash_skill"][0], "ash_compatible", "compatible_candidate", 0, 0, (MEMBERS["ash"][0],)),
    }
    require(len(bindings) == 2 and {(r["skill_entity_id"], r["binding_kind"], r["slot_role"], r["is_primary"],
            r["is_default"], tuple(json.loads(r["gem_entity_ids_json"]))) for r in bindings} == expected,
            "ambiguous weapon skill")
    for row in bindings:
        require(row["resolution_status"] == "resolved" and row["is_replaceable"] == 1
                and row["compatibility_category"]
                and row["compatibility_category"] == bindings[0]["compatibility_category"]
                and [SourceRef.model_validate(r) for r in json.loads(row["source_refs_json"])] == [regulation],
                "invalid skill evidence")


def verify_equipment(equipment: dict, sources: list, hashes: dict) -> None:
    variant = single(
        (v for v in equipment["custom_variants"] if v["variant_id"] == PARAMETERS["EquipParamCustomWeapon"]),
        "custom configuration missing or ambiguous",
    )
    require(variant["mapped"] is True and variant["affinity"] == "standard"
            and type(variant["upgrade_level"]) is int and variant["upgrade_level"] == 0
            and str(variant["gem_id"]) == PARAMETERS["EquipParamGem"], "custom configuration mismatch")
    base = single((r for r in equipment["rows"] if r["affinity"] == "standard"
                   and type(r["upgrade_level"]) is int and r["upgrade_level"] == 0), "missing base configuration")
    for table, data in (("EquipParamCustomWeapon", variant), ("EquipParamWeapon", base)):
        ref = single((r for r in data["source_refs"] if r["table"] == table), "missing equipment evidence")
        require(ref in sources and _local_record(ref) and ref["source_id"] == "local_regulation"
                and ref["record_id"] == PARAMETERS[table] and ref["game_version"] == VERSION
                and ref["visibility"] == "local_only" and ref["revision"] == "sha256:" + hashes[table],
                "equipment evidence mismatch")


def _visible_members(catalog: CatalogService) -> dict:
    result = {}
    for role, (member, kind) in MEMBERS.items():
        article = catalog.article_for_member(member)
        require(article == member and member in catalog.member_ids.get(article, ())
                and catalog.article_types.get(article) == [kind] and catalog.article_names.get(article),
                "unreachable or wrong member")
        result[role] = {"member_id": member, "article_id": article, "entity_type": kind}
    return result


def _private(name: str, *, previous: bool = False) -> Path:
    require(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name) and not Path(name).is_reserved(), "invalid review name")
    root = ROOT / "artifacts/rag"
    path = (root / "wiki-providers" / name / "summary.json" if previous
            else root / "wiki-custom-exchange" / (name + ".json"))
    require(path.resolve() == path and not path.is_symlink(), "redirected review")
    require_ignored(path, ROOT)
    return path


def compare_review(previous: dict, pins: dict, inputs: dict) -> str:
    identity = {key: previous[key] for key in ("schema", "dataset", "release", "version", "inputs")}
    prior = identity["inputs"]
    require(_local_record(previous) and previous["status"] == "review_only" and previous["audit_id"] == digest(identity)
            and identity["schema"] == "provider-audit-v1" and identity["dataset"] == "eldenring"
            and identity["release"] == pins and identity["version"] == VERSION and prior["game"] == _BUILD
            and prior["ap_revision"] == REVISION and prior["regulation_sha256"] == inputs["regulation_sha256"]
            and prior["manifest_sha256"]["archipelago-b8173e6-tables"] == inputs["shop_manifest_sha256"]
            and all(prior["param_sha256"][key] == inputs["param_sha256"][key]
                    for key in ("ShopLineupParam", "EquipMtrlSetParam")), "provider review changed")
    return previous["audit_id"]


def audit(release: Path, provider_run: str | None = None) -> dict[str, Any]:
    require(not release.drive.startswith("\\\\"), "local release required")
    pins = json.loads((ROOT / "config/rag/catalog-release.json").read_bytes())["player-v5"]["eldenring"]
    require(tuple(pins["detail"]) == _CUSTOM_DETAIL and 5 not in SHOP_TYPES, "recheck release or importer")
    with (DetailReadOnlyRepository.open_current(release / "detail") as detail,
          ReadOnlyRepository.open_current(release / "rag") as rag):
        build = pinned_manifest(detail, rag, pins)
        require(remembrances_available(detail), "unavailable remembrance evidence")
        _bindings(detail)
        _bindings(rag)
        params, tables, inputs = _inputs(build)
        prior_id = None
        if provider_run is not None:
            prior_id = compare_review(json.loads(_private(provider_run, previous=True).read_bytes()), pins, inputs)
        configuration = review_configuration(params, tables)
        data, refs = single(detail._ro_conn().execute("""
            SELECT computed_json,source_refs_json FROM detail_records WHERE build_id=? AND entity_id=?
              AND detail_kind='weapon' AND game_version=? AND context='shared' AND visibility='local_only'
        """, (detail.build_id, MEMBERS["weapon"][0], VERSION)), "invalid weapon detail")
        verify_equipment(json.loads(data)["equipment"], json.loads(refs), inputs["param_sha256"])
        with closing(CatalogService(detail)) as catalog:
            members = _visible_members(catalog)
            groups = read_remembrances(catalog, detail)
            pending = [(g.entity_id, g.pending_custom_rewards) for g in groups if g.pending_custom_rewards]
            require(pending == [(MEMBERS["material"][0], 1)], "pending status changed")
            group = single((g for g in groups if g.pending_custom_rewards), "pending group missing")
            require([reward.entity_id for reward in group.rewards] == ["er:goods:2004700"],
                    "mapped rewards changed")
    result = {
        "schema": "custom-exchange-review-v1", "status": "review_only", "release": pins, "version": VERSION,
        "inputs": inputs, "previous_review": prior_id, "configuration": configuration, "members": members,
        "shop_xml_cross_check": "matched_previous_review" if prior_id else "retained_only",
        "runtime_eligible": False, "acquisition_id": None, "official_rewards_added": 0,
        "gaps": ["ordinary_shop_xml_not_build_bound", "opening_range_not_registered",
                 "no_runtime_slot_to_material_and_variant", "no_type5_acquisition_projection"],
    }
    return {**result, "audit_id": digest(result)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", required=True, type=Path)
    parser.add_argument("--provider-run")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run")
    mode.add_argument("--check-run")
    args = parser.parse_args(argv)
    try:
        review = audit(args.release, args.provider_run)
        if args.run is not None or args.check_run is not None:
            path = _private(args.run if args.run is not None else args.check_run)
            payload = (json.dumps(review, sort_keys=True, allow_nan=False, indent=2) + "\n").encode()
            if args.check_run is not None:
                require(path.read_bytes() == payload, "review differs")
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                with staged_output(path) as candidate:
                    candidate.write_bytes(payload)
    except (OSError, ValueError, TypeError, LookupError, RuntimeError, AttributeError, OverflowError,
            sqlite3.Error, ElementTree.ParseError, csv.Error) as error:
        reason = str(error) if isinstance(error, ReviewMismatch) else type(error).__name__
        print(json.dumps({"error": "custom_exchange_review_incomplete", "reason": reason}))
        return 1
    print(json.dumps({k: review[k] for k in ("status", "runtime_eligible", "official_rewards_added", "gaps")}
                     | {"previous_review_matched": review["previous_review"] is not None}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

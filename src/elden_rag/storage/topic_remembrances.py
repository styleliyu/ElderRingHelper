"""Local vanilla exchange evidence. A material set alone does not open a shop."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import json
import re
from typing import Any

from elden_rag.domain.p0 import SourceRef
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_routes import _local_record, acquisition_evidence, vanilla_routes_available


_REGULATION = "sha256:766521f9508de3a3532df61c45a1c2d93340f1ff7ed8306ab20df761712ca2ab"
_TABLES = "b8173e6a6e3e58137ee11ffd8d6b3a91148917cb"
_BUILD = "exe 2.7.1.0; Steam build 25080141"
_TABLE_PATH = "data/sources/p10-acquisition/archipelago-b8173e6-tables/greenfield/"
# Bind the reviewed license and use notices from p0_sources and player_acquisition.
# A replacement notice needs a fresh review even if version IDs stay the same.
_TERMS_SHA256 = "f5bbf62b5a64f30f435f563634c60e0a61030559022e6853e0f5e651597c10ed"

# OpenTranspositionShop in the pinned shop_open_ranges.tsv. The corresponding
# shop_rows.tsv records are contiguous, numbered from 1 after comments/header.
# The declared end 101949 has no stock row. Record 502 is 101948.
_SHOP_BEGIN, _SHOP_END = 101898, 101949
_FIRST_RECORD, _LAST_RECORD = 452, 502
_CUSTOM_ROW = 101932
_CUSTOM_DETAIL = ("p5-41657e2e69d7897f", "34d2d1756423d4c52c6c918b8a75c91bad50bef8320b3f1fc2ba83aadc5feaed")
_CUSTOM_MEMBERS = (("er:weapon:3500000", "weapon"), ("er:gem:400000", "ash_of_war"))


def remembrances_available(repository: DetailReadOnlyRepository) -> bool:
    if (getattr(repository, "_closed", False) or getattr(repository, "verified_database_identity", None) is None
            or not vanilla_routes_available(repository)):
        return False
    manifest = repository.manifest
    options = manifest["options"]
    return (all(_local_record(record) for record in (manifest, options, options["entry_content"]))
            and re.fullmatch(r"[0-9a-f]{64}", str(manifest.get("database_sha256", ""))) is not None)


def matches_original_regulation(source: SourceRef) -> bool:
    return (source.source_id == "local_regulation" and source.game_version == _BUILD
            and source.path == "data/sources/eldenring-local-params" and source.revision == _REGULATION)


def _source_pair(row: Mapping[str, Any]) -> tuple[SourceRef, SourceRef] | None:
    refs = row.get("source_refs")
    if not isinstance(refs, (tuple, list)) or len(refs) != 2 or not acquisition_evidence(dict(row)):
        return None
    try:
        regulation, shops = sorted((SourceRef.model_validate(r) for r in refs), key=lambda ref: ref.source_id)
    except ValueError:
        return None
    if (not matches_original_regulation(regulation)
            or shops.source_id != "p10_archipelago_vanilla_tables" or shops.revision != _TABLES
            or shops.game_version is not None or shops.license != "MIT" or shops.path != _TABLE_PATH + "shop_rows.tsv"):
        return None
    terms = [(ref.license, ref.usage_restrictions) for ref in (regulation, shops)]
    if sha256(json.dumps(terms, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest() != _TERMS_SHA256:
        return None
    return regulation, shops


def _material(row: Mapping[str, Any]) -> str | None:
    costs = row.get("requirements")
    if not isinstance(costs, (tuple, list)) or not 1 <= len(costs) <= 2:
        return None
    material, currency = None, False
    for cost in costs:
        if (not isinstance(cost, Mapping) or type(cost.get("quantity")) is not int or not 0 < cost["quantity"] < 2**53
                or set(cost) - {"entity_id", "currency", "quantity", "summary_zh", "summary_en", "evidence_id"}):
            return None
        evidence = cost.get("evidence_id")
        if "entity_id" in cost:
            if (material or "currency" in cost or not isinstance(cost["entity_id"], str)
                    or not re.fullmatch(r"er:goods:[0-9]{1,10}", cost["entity_id"])
                    or cost["quantity"] != 1 or not isinstance(evidence, str)
                    or not re.fullmatch(r"EquipMtrlSetParam:[0-9]+:1", evidence)):
                return None
            material = cost["entity_id"]
        elif (not currency and cost.get("currency") == "runes"
              and evidence == f"ShopLineupParam:{row['local_param_row_id']}:value"):
            currency = True
        else:
            return None
    return material


def _exchange(row: Mapping[str, Any]) -> tuple[str, tuple[SourceRef, SourceRef]] | None:
    if not isinstance(row, Mapping) or row.get("visibility", "local_only") not in ("local_only", "public_only"):
        return None
    key, member = row.get("local_param_row_id"), row.get("entity_id")
    if (row.get("acquisition_type") != "remembrance_exchange"
            or row.get("verification_status") not in ("pending_region", "verified_item_id_with_derived_region")
            or not isinstance(key, str) or not re.fullmatch(r"[0-9]{6}", key)
            or not isinstance(member, str) or not re.fullmatch(r"er:(?:weapon|accessory|goods|gem):[0-9]{1,10}", member)
            or row.get("acquisition_id") != f"p10-shop:{key}:{member}"
            or row.get("prerequisites") not in (None, (), []) or row.get("earliest_stage") is not None
            or row.get("source_flag_id") is not None or row.get("source_tags") not in (None, (), [])):
        return None
    slot = int(key)
    record = _FIRST_RECORD + slot - _SHOP_BEGIN
    if (not _SHOP_BEGIN <= slot <= _SHOP_END or record > _LAST_RECORD or slot == _CUSTOM_ROW
            or row.get("source_record_id") != f"shop_rows.tsv:{record}"):
        return None
    sources, material = _source_pair(row), _material(row)
    return (material, sources) if material and sources else None


def is_remembrance_exchange(row: Mapping[str, Any]) -> bool:
    """Check a *raw* vanilla acquisition before the detail projector strips its evidence.

    Requires acquisition_type, acquisition_id, entity_id, local_param_row_id,
    source_record_id, verification_status, source_refs and requirements. Lists
    and tuples are accepted. The caller still owns dataset, build and access checks.
    """
    return _exchange(row) is not None


@dataclass(frozen=True, slots=True)
class Exchange:
    row: dict[str, Any]
    material_id: str
    reward_type: str
    pending_members: tuple[tuple[str, str], ...] = ()


def _registered(repository: DetailReadOnlyRepository) -> set[SourceRef]:
    result = set()
    for row in repository._ro_conn().execute("""
        SELECT source_id,kind,path,revision,captured_at,game_version,license,usage_restrictions
        FROM sources WHERE build_id=? AND kind='fact' AND dataset IS NULL
          AND source_id IN ('local_regulation','p10_archipelago_vanilla_tables')
    """, (repository.build_id,)):
        try:
            result.add(SourceRef.model_validate(dict(row)))
        except ValueError:
            continue
    return result


def _custom_anchor(repo: DetailReadOnlyRepository, row: dict, material: str, shops: SourceRef,
                   registered: set[SourceRef]) -> bool:
    # The independent local check in test_topic_remembrances.py binds the type-5
    # shop row to one custom configuration. It has no acquisition in this build.
    # Its sibling must still have the exact same material, with the seller source
    # registered. Neither component becomes an independently exchangeable reward.
    merchant = shops.model_copy(update={"path": _TABLE_PATH + "merchant_shops.tsv"})
    return bool(
        (repo.build_id, repo.manifest["database_sha256"]) == _CUSTOM_DETAIL
        and merchant in registered and material == "er:goods:2002900"
        and row["acquisition_id"] == "p10-shop:101933:er:goods:2004700"
        and len(row["requirements"]) == 1
        and row["requirements"][0]["evidence_id"] == "EquipMtrlSetParam:900055:1"
    )


def exchange_rows(repository: DetailReadOnlyRepository) -> tuple[Exchange, ...]:
    """Check the registered source records and both endpoints in bounded batches."""
    if not remembrances_available(repository):
        return ()
    db = repository._ro_conn()
    registered = _registered(repository)
    raw = db.execute("""
        SELECT * FROM acquisitions WHERE build_id=?
          AND (acquisition_type='remembrance_exchange' OR local_param_row_id=?)
        ORDER BY acquisition_id
    """, (repository.build_id, str(_CUSTOM_ROW))).fetchall()
    slots = Counter(row["local_param_row_id"] for row in raw)
    ids = {eid for eid, _ in _CUSTOM_MEMBERS}
    candidates = []
    for record in raw:
        if slots[record["local_param_row_id"]] != 1:
            continue
        try:
            row = repository._decode_row("acquisitions", record)
        except (TypeError, ValueError):
            continue
        if not (checked := _exchange(row)):
            continue
        material, sources = checked
        if not registered.issuperset(sources):
            continue
        ids.update((row["entity_id"], material))
        pending = str(_CUSTOM_ROW) not in slots and _custom_anchor(repository, row, material, sources[1], registered)
        candidates.append((row, material, pending))
    entities = {eid: (kind, sub) for eid, kind, sub in db.execute("""
        SELECT entity_id,entity_type,subcategory FROM entities
        WHERE build_id=? AND entity_id IN (SELECT value FROM json_each(?))
    """, (repository.build_id, json.dumps(sorted(ids))))}
    custom = all(entities.get(key, (None,))[0] == kind for key, kind in _CUSTOM_MEMBERS)
    return tuple(
        Exchange(row, material, entities[row["entity_id"]][0], _CUSTOM_MEMBERS if pending and custom else ())
        for row, material, pending in candidates
        if entities.get(material) == ("consumable", "items.remembrances") and row["entity_id"] in entities
    )

"""Base casting costs for reviewed right-hand enchantments in the local detail build."""
from __future__ import annotations

import json
from typing import Any

from pydantic import Field

from elden_rag.domain.detail_mechanics import MECHANICS_SCHEMA_VERSION, ParamSourceRef
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage import weapon_effects as effects
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.overlay import canonical_json, sha256_text


WEAPON_SPELLS = {
    f"er:goods:{number}": kind
    for kind, numbers in (
        ("sorcery", (4460, 4490, 4660)),
        ("incantation", (6250, 6320, 6770, 6960, 6970, 7230)),
    )
    for number in numbers
}


class SpellRequirements(StrictModel):
    intelligence: int = Field(strict=True, ge=0, le=99)
    faith: int = Field(strict=True, ge=0, le=99)
    arcane: int = Field(strict=True, ge=0, le=99)


class SpellCost(StrictModel):
    requirements: SpellRequirements
    fp: int = Field(strict=True, ge=0)
    slots: int = Field(strict=True, ge=1)


def _integer(value: Any) -> int:
    # P5 stores these quantities as floats. Do not truncate or coerce missing values.
    if type(value) is int or (type(value) is float and value.is_integer()):
        return int(value)
    raise ValueError("invalid spell quantity")


def _cost(
    row: dict[str, Any], key: str, build: str, revision: str, extractor: str,
) -> SpellCost | None:
    kind = WEAPON_SPELLS[key]
    if (row["build_id"] != build or row["entity_id"] != key or row["detail_kind"] != kind
            or row["game_version"] != effects._VERSION or row["context"] != "shared"
            or row["upgrade_level"] is not None or row["affinity"] is not None
            or row["visibility"] != "local_only"
            or row["record_key"] != f"{key}|{kind}|{effects._VERSION}|shared||"):
        return None
    payload = {k: v for k, v in row.items() if k not in ("build_id", "detail_record_id", "record_key", "record_hash")}
    payload.update(schema_version=MECHANICS_SCHEMA_VERSION, record_id=row["detail_record_id"])
    if sha256_text(canonical_json(payload)) != row["record_hash"]:
        return None
    raw, = row["source_refs"]
    ref = ParamSourceRef.model_validate(raw)
    if (raw.get("visibility") != "local_only" or ref.source_id != "local_regulation" or ref.table != "Magic"
            or f"er:goods:{ref.record_id}" != key or ref.game_version != effects._VERSION
            or ref.revision != revision or ref.extractor_version != extractor):
        return None
    base = row["base"]
    if (base["spell_type"] != kind or base["flags"]["is_enchant"] is not True
            or base["flags"]["is_shield_enchant"] is not False):
        return None
    return SpellCost(
        requirements=SpellRequirements(**{k: _integer(v) for k, v in base["requirements"].items()}),
        fp=_integer(base["cost"]["fp"]), slots=_integer(base["slots"]),
    )


def read_spell_costs(repository: DetailReadOnlyRepository, visible: list[str]) -> dict[str, SpellCost]:
    """The caller already verified each visible Goods identity and its local sources."""
    keys = tuple(key for key in visible if key in WEAPON_SPELLS)
    try:
        if not keys or not effects._approved(repository):
            return {}
        mount = effects._mount(repository)
        source, = repository._ro_conn().execute("""
            SELECT json_extract(manifest_json, '$.detail_input_manifest') FROM main.build_manifest
            WHERE build_id=? AND schema_version=2 AND manifest_sha256=?
        """, (repository.build_id, repository.manifest["manifest_sha256"])).fetchall()
        manifest = json.loads(source[0])
        if (manifest["game_version"] != effects._VERSION
                or manifest["source_manifest_sha256"] != effects._MANIFEST_SHA):
            return {}
        revision = "sha256:" + manifest["table_hashes"]["Magic"]
        records = repository.detail_records_for_entities(keys, game_version=effects._VERSION, context="shared")
        costs = {}
        for key in keys:
            try:
                row, = records[key]
                cost = _cost(row, key, repository.build_id, revision, manifest["extractor_version"])
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
            if cost is not None:
                costs[key] = cost
        if mount == effects._mount(repository) and effects._approved(repository):
            return costs
    except effects._INVALID:
        return {}
    return {}

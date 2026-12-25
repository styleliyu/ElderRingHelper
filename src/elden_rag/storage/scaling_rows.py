"""Shared release and source verification for direct and indexed scaling reads."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any

from elden_rag.domain.equipment import NumericPredicate
from elden_rag.domain.weapon_scaling import ScalingTable, ScalingUnavailable, parse_scaling_table, scaling_layout
from elden_rag.storage.repository import ReadOnlyRepository


_Refs = tuple[dict[str, Any], ...]
_ParameterPair = tuple[str, int, str, str]


def read_scaling_table(repository: ReadOnlyRepository) -> ScalingTable:
    options = repository.manifest.get("options")
    version = options.get("detail_game_version") if isinstance(options, Mapping) else None
    if repository.public_only or not isinstance(version, str) or not repository._table_exists("entry_enrichments"):
        raise ScalingUnavailable("no_scaling_table")
    layout = scaling_layout(version)
    rows = repository._ro_conn().execute(
        "SELECT section_json FROM entry_enrichments WHERE build_id=? AND entity_id=? "
        "AND kind='mechanic' AND visibility='local_only' LIMIT 2",
        (repository.build_id, layout.source_id),
    ).fetchall()
    if len(rows) != 1 or not isinstance(rows[0][0], str):
        raise ScalingUnavailable("no_unique_scaling_table")
    raw = rows[0][0]
    try:
        section = json.loads(raw)
    except ValueError as exc:
        raise ScalingUnavailable("invalid_scaling_table") from exc
    return parse_scaling_table(layout, section, "sha256:" + hashlib.sha256(raw.encode()).hexdigest())


def weapon_parameters(refs: _Refs) -> _ParameterPair | None:
    param = [ref for ref in refs if ref["table"] == "EquipParamWeapon"]
    rates = [ref for ref in refs if ref["table"] == "ReinforceParamWeapon"]
    if len(param) != 1 or len(rates) != 1:
        return None
    if not all(re.fullmatch(r"[0-9]{1,20}", ref["record_id"])
               and re.fullmatch(r"[A-Za-z0-9_.:-]+", ref["source_id"]) and ".." not in ref["source_id"]
               for ref in (param[0], rates[0])):
        return None
    return param[0]["record_id"], int(rates[0]["record_id"]), param[0]["revision"], rates[0]["revision"]


@dataclass(slots=True)
class UpgradeSeries:
    """The highest recorded level requires the whole track, before any other filters."""

    base: _ParameterPair | None = None
    levels: int = 0
    valid: bool = True

    def add(self, level: int, refs: _Refs, ids: _ParameterPair | None) -> None:
        if (ids is None or level > 25 or ids[1] < level or (self.levels & (1 << level))
                or any(not ref["_inheritance"].complete_series for ref in refs if "_inheritance" in ref)):
            self.valid = False
            return
        base = ids[0], ids[1] - level, ids[2], ids[3]
        if self.base is not None and self.base != base:
            self.valid = False
        self.base = base
        self.levels |= 1 << level

    @property
    def maximum(self) -> int | None:
        if not self.valid or self.levels <= 1 or self.levels & (self.levels + 1):
            return None
        return self.levels.bit_length() - 1


def scaling_scope(
    repository: ReadOnlyRepository, entity_ids: frozenset[str], contexts: frozenset[str],
    manual: Sequence[NumericPredicate], branches: Sequence[Sequence[NumericPredicate]],
) -> tuple[frozenset[str], frozenset[str]]:
    projection = getattr(repository, "_serving_reads", None)
    if projection is not None and projection.kind == "detail":
        # Use the projection to narrow the owners only. Never cap displayed rows
        # before checking their coefficient, upgrade level and raw provenance.
        numeric = bool(branches or manual)
        candidates, ids = projection.equipment(
            branches=branches, manual=manual, entity_ids=entity_ids if numeric else frozenset(),
            contexts=contexts, include_configurations=False, selected=None,
        )
        return (frozenset(candidates) if numeric else entity_ids & ids), ids
    ids = frozenset(row[0] for row in repository._ro_conn().execute(
        "SELECT DISTINCT entity_id FROM detail_records WHERE build_id=? "
        "AND detail_kind IN ('weapon','shield','ammo')", (repository.build_id,),
    ))
    return entity_ids & ids, ids

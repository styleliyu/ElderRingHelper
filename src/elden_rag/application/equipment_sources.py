"""Bind Mod measurements to their own parameter sources without expanding the article."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from elden_rag.storage.weapon_matrix import matches_weapon_parameter


_Row = Mapping[str, Any]
_WEAPON = "EquipParamWeapon"
_RATE = "ReinforceParamWeapon"
_TABLES = (_WEAPON, _RATE, "SpEffectParam")
_OVERLAY = "the-hollow-throne"


@dataclass(slots=True)
class ParameterBinding:
    """The two Mod importers store different evidence for the same projection."""

    owner: str
    reinforcement: int
    revisions: dict[tuple[str, str], str]
    overlay: _Row | None = None
    _series: dict[str | None, tuple[str, int, str] | None] = field(default_factory=dict, init=False)
    _primary: bool = field(default=False, init=False)

    def index_levels(self, rows: list | tuple, current: Callable[[_Row], bool]) -> None:
        """Bind each explicit form to its own +0 row, independent of row order."""
        self._primary = any(isinstance(row, Mapping) and row.get("affinity") == "standard" for row in rows)
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            affinity = row.get("affinity")
            if affinity is not None and not isinstance(affinity, str):
                continue
            level = row.get("upgrade_level")
            if type(level) is not int or level != 0:
                continue
            if affinity in self._series:
                self._series[affinity] = None
                continue
            refs = row.get("source_refs", ())
            if not current(row) or not self.matches(refs, 0, affinity) or len(refs) == 1:
                self._series[affinity] = None
                continue
            weapon = next(ref["record_id"] for ref in refs if ref["table"] == _WEAPON)
            rate = next(ref for ref in refs if ref["table"] == _RATE)
            self._series[affinity] = weapon, int(rate["record_id"]), rate["revision"]

    def matches(self, refs: list | tuple, level: int | None, affinity: str | None) -> bool:
        # An inherited overlay can have the exact article citation in place
        # of separate parameter pointers. Never treat half a pair as inherited.
        if len(refs) == 1:
            return self.overlay is not None and refs[0] == self.overlay
        if not 2 <= len(refs) <= 5:
            return False
        weapon = rate = rate_revision = None
        dataset = _OVERLAY if self.overlay else "convergence"
        pairs: set[tuple[str, str]] = set()
        for ref in refs:
            table, record_id = ref.get("table"), ref.get("record_id")
            if (table not in _TABLES or not _canonical_id(record_id) or not ref.get("revision")
                    or ref.get("dataset", dataset) != dataset or ref.get("dataset_id", dataset) != dataset
                    or ("record_ids" in ref and ref["record_ids"] != [record_id])):
                return False
            key = table, record_id
            if key in pairs:
                return False
            pairs.add(key)
            if self.overlay is None:
                if ref.get("source_id") != "local_regulation" or self.revisions.get(key) != ref["revision"]:
                    return False
            elif ref.get("source_id") != f"{_OVERLAY}:{table}:{record_id}":
                return False
            if table == _WEAPON:
                if weapon is not None or (self.overlay and self.overlay["revision"] != ref["revision"]):
                    return False
                weapon = record_id
            elif table == _RATE:
                if rate is not None:
                    return False
                rate = record_id
                rate_revision = ref["revision"]
        if not weapon or not rate:
            return False
        if affinity in self._series and self._series[affinity] != (weapon, int(rate) - (level or 0), rate_revision):
            return False
        if weapon == self.owner.rsplit(":", 1)[-1]:
            if self._primary and affinity not in (None, "standard"):
                return False
            return rate == str(self.reinforcement + (level or 0))
        # The overlay importer uses the original affinity offsets when it
        # materializes multiple explicit forms inside a primary projection.
        # The parent's own reinforcement series does not apply to those forms.
        return (self.overlay is not None and affinity is not None and level is not None
                and matches_weapon_parameter(self.owner, affinity, weapon)
                and int(rate) >= level and (int(rate) - level) % 100 == 0)


def _canonical_id(value: Any) -> bool:
    return (isinstance(value, str) and len(value) <= 20 and value.isascii() and value.isdecimal()
            and (len(value) == 1 or value[0] != "0"))


def bind_parameters(record: _Row, owner: str, inputs: _Row, dataset: str | None) -> ParameterBinding | None:
    """Require the parameter ID and the evidence shape emitted by the importer."""
    weapon_id = owner.rsplit(":", 1)[-1]
    base = record.get("base")
    if inputs.get("parameter_configuration") != weapon_id or not isinstance(base, Mapping):
        return None
    refs = record.get("source_refs", ())
    if not refs or any(
        dataset and (ref.get("dataset", dataset) != dataset or ref.get("dataset_id", dataset) != dataset)
        for ref in refs
    ):
        return None
    if "reinforce_type_id" in base:
        origin = base["reinforce_type_id"]
        head = refs[0]
        if (type(origin) is not int or origin < 0 or len(refs) != 1
                or (dataset and dataset != _OVERLAY)
                or head.get("dataset") != _OVERLAY or head.get("table") != _WEAPON
                or head.get("kind") != "fact" or not head.get("revision")
                or head.get("source_id") != f"{_OVERLAY}:{_WEAPON}:{weapon_id}"
                or head.get("record_ids") != [weapon_id] or head.get("record_id", weapon_id) != weapon_id):
            return None
        return ParameterBinding(owner, origin, {}, overlay=head)
    references = base.get("references")
    origin = references.get("reinforce_type_id") if isinstance(references, Mapping) else None
    if type(origin) is not int or origin < 0 or (dataset and dataset != "convergence"):
        return None
    revisions = {}
    for ref in refs:
        table, record_id = ref.get("table"), ref.get("record_id")
        if (ref.get("source_id") != "local_regulation" or table not in _TABLES
                or not _canonical_id(record_id) or not ref.get("revision") or (table, record_id) in revisions
                or ("record_ids" in ref and ref["record_ids"] != [record_id])):
            return None
        revisions[table, record_id] = ref["revision"]
    if (_WEAPON, weapon_id) not in revisions:
        return None
    return ParameterBinding(owner, origin, revisions)

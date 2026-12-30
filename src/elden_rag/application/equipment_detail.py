"""Request-scoped equipment reads for an entry and its explicitly linked forms."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import math
import re
import sys
from typing import Any

from elden_rag.application.equipment_sources import bind_parameters
from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.equipment_evidence import valid_axes
from elden_rag.storage.weapon_matrix import weapon_display_allowed


_Row = Mapping[str, Any]
_Members = dict[str, _Row]
_Records = tuple[_Row, ...]


def _current(row: _Row) -> bool:
    uses = row.get("uses")
    return (row.get("revoked", False) is False and row.get("withdrawn", False) is False
            and row.get("reviewed", True) is True and weapon_display_allowed(row)
            and ("uses" not in row or isinstance(uses, list) and "local" in uses
                 and all(isinstance(use, str) for use in uses)))


@dataclass(slots=True)
class EquipmentReads:
    """Never lend member or parameter data to a different article or request."""

    repository: Any
    affinity_label: Callable[[str], str] = field(kw_only=True)
    build_id: str | None = None
    dataset_id: str | None = None
    game_version: str | None = field(default=None, kw_only=True)
    context: str | None = field(default=None, kw_only=True)
    _selection: dict[str, str] = field(default_factory=dict, init=False)
    _records: dict[str, _Records] = field(default_factory=dict, init=False)
    _members: dict[str, _Members] = field(default_factory=dict, init=False)
    _rejected: set[str] = field(default_factory=set, init=False)
    _version: str | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        if self.build_id is None:
            self.build_id = getattr(self.repository, "build_id", None)
        manifest = getattr(self.repository, "manifest", None)
        options = manifest.get("options") if isinstance(manifest, Mapping) else None
        if isinstance(options, Mapping):
            self._version = options.get("detail_game_version")
        if self.game_version is not None:
            self._selection["game_version"] = self.game_version
        if self.context is not None:
            self._selection["context"] = self.context

    def _bound(self, row: _Row) -> bool:
        return (_current(row) and row.get("build_id", self.build_id) == self.build_id
                and (not self.dataset_id or row.get("dataset_id", self.dataset_id) == self.dataset_id))

    def _record(self, row: _Row) -> bool:
        return (self._bound(row)
                and (not self._version or row.get("game_version", self._version) == self._version))

    def _selected(self, row: _Row) -> bool:
        return self._record(row) and all(row.get(key) == value for key, value in self._selection.items())

    def _member(self, row: _Row, key: str, kind: str) -> bool:
        if (not isinstance(row, Mapping) or row.get("entity_id") != key or row.get("entity_type") != kind
                or not self._record(row)):
            return False
        game_id = row.get("game_id")
        if isinstance(game_id, str) and game_id.startswith(("Weapon:", "Goods:")):
            family = "Goods" if kind == "spirit_ash" else "Weapon"
            if game_id != family + ":" + key.rsplit(":", 1)[-1]:
                return False
        refs = row.get("source_refs", ())
        return isinstance(refs, (list, tuple)) and all(isinstance(ref, Mapping) and _current(ref) for ref in refs)

    def same_name(self, entity: _Row) -> _Members:
        read_ids = getattr(self.repository, "same_named_entity_ids", None)
        if not callable(read_ids):
            return {}
        ids = tuple(dict.fromkeys(read_ids(entity["entity_id"])))
        field = "name_zh" if entity.get("name_zh") else "name_en"
        name = entity.get(field)
        if not name or entity["entity_id"] not in ids or len(ids) < 2:
            return {}
        data = self.repository.get_entities_many(ids)
        if not isinstance(data, Mapping):
            return {}
        rows = {key: data[key] for key in ids if key in data
                and self._member(data[key], key, entity["entity_type"]) and data[key].get(field) == name}
        return rows if len(rows) > 1 and entity["entity_id"] in rows else {}

    def stats(self, members: _Members) -> dict[str, list[_Row]]:
        grouped = self.repository.stats_for_entities(tuple(members))
        # Convergence's legacy stat rows use the release without its regulation suffix.
        versions = (None, self._version, self._version.partition("/")[0] if self._version else None)
        return {key: [
            row for row in grouped.get(key, ())
            if isinstance(row, Mapping) and self._bound(row) and row.get("entity_id", key) == key
            and (not self._version or row.get("game_version") in versions)
        ] for key in members}

    def records(self, entity_id: str) -> _Records:
        if entity_id not in self._records:
            read = getattr(self.repository, "detail_records_for_entity", None)
            rows = tuple(read(entity_id, **self._selection)) if callable(read) else ()
            # Some original-game articles intentionally include multiple members.
            # Separate Mod affinity records, in contrast, must belong to the exact ID.
            allowed = (entity_id,)
            if any(row.get("entity_id", entity_id) != entity_id for row in rows):
                article = getattr(self.repository, "article_member_ids", None)
                if callable(article):
                    allowed = article(entity_id)
            self._records[entity_id] = tuple(
                row for row in rows if row.get("entity_id", entity_id) in allowed and self._selected(row)
            )
            if len(self._records[entity_id]) != len(rows):
                self._rejected.add(entity_id)
        return self._records[entity_id]

    def load_variants(self, ids: list[str]) -> None:
        missing = [key for key in ids if key not in self._records]
        if not missing:
            return
        values = self.repository.detail_records_for_entities(missing, **self._selection)
        for key in missing:
            rows = tuple(values.get(key, ()))
            self._records[key] = tuple(
                row for row in rows if row.get("entity_id", key) == key and self._selected(row)
            )
            if len(self._records[key]) != len(rows):
                self._rejected.add(key)

    def allows_siblings(self, key: str) -> bool:
        """Only expand a standard-only article. Rejected points still own their slots."""
        records = self.records(key)
        if key in self._rejected:
            return False
        standard = self.affinity_label("standard")
        for record in records:
            computed = record.get("computed")
            if not isinstance(computed, Mapping) or computed.get("equipment") is None:
                continue
            equipment = computed["equipment"]
            if not isinstance(equipment, Mapping) or not isinstance(equipment.get("rows"), (list, tuple)):
                return False
            for point in equipment["rows"]:
                if not isinstance(point, Mapping):
                    return False
                form = point.get("affinity")
                if form is not None and (not isinstance(form, str) or self.affinity_label(form) != standard):
                    return False
        return True

    def projected(
        self, key: str, kind: str | None, affinity: str | None = None,
    ) -> list[dict[str, Any]] | None:
        """None means a legacy record. A rejected projection never revives legacy stats."""
        records = self.records(key)
        label = self.affinity_label
        target = label(affinity) if affinity else None
        found = key in self._rejected
        points: dict[tuple, dict[str, Any] | None] = {}
        for record in records:
            computed = record.get("computed")
            if not isinstance(computed, Mapping) or "equipment" not in computed:
                continue
            projection = computed["equipment"]
            if projection is None:
                continue
            if not isinstance(projection, Mapping) or projection.get("schema_version") != EQUIPMENT_PROJECTION_VERSION:
                raise ValueError("unsupported equipment projection version")
            found = True
            context, version = record.get("context"), record.get("game_version")
            if not isinstance(version, str) or not version or context not in ("shared", "pvp", "pve"):
                continue
            owner = record.get("entity_id", key)
            if not isinstance(owner, str):
                continue
            scopes = (record, computed, projection)
            if not all(self._scope(scope, owner, kind, context, version)
                       and _valid_sources(scope.get("source_refs", ()), version) for scope in scopes):
                continue
            axes = [scope for scope in scopes if scope.get("affinity") is not None
                    or scope.get("upgrade_level") is not None]
            rows = projection.get("rows")
            if not isinstance(rows, (list, tuple)):
                continue
            binding = None
            inputs = computed.get("inputs")
            if self._parameter_record(record, inputs, kind):
                if not self._parameter_inputs(record, inputs, owner, kind, context, version):
                    continue
                binding = bind_parameters(record, owner, inputs, self.dataset_id)
                if binding is None:
                    continue
                if binding.overlay is not None:
                    binding.index_levels(rows, lambda point: (
                        self._scope(point, owner, kind, context, version) and valid_axes(point)
                        and _valid_measurements(point) and _valid_sources(point.get("source_refs", ()), version)
                        and self._point_sources(point, owner, kind, context, version, target)
                    ))
            for row in rows:
                if not isinstance(row, Mapping) or not self._scope(row, owner, kind, context, version):
                    continue
                raw, level = row.get("affinity"), row.get("upgrade_level")
                # Older sparse displays have no level axis. Supplying null
                # for validation must not create a selectable +0 value.
                coordinates = row if binding else {"affinity": raw, "upgrade_level": level}
                if not valid_axes(coordinates) or not _valid_measurements(row):
                    continue
                form = label(raw) if raw else target
                if (target and form != target) or (axes and any(
                    not _matches_axes(scope, form, level, label) for scope in axes
                )):
                    continue
                refs = row.get("source_refs", ())
                member = owner if affinity or (raw is None and owner.startswith("er:weapon:")) else None
                if not _valid_sources(refs, version, member):
                    continue
                if binding and (not binding.matches(refs, level, raw)
                                or not self._point_sources(row, owner, kind, context, version, target)):
                    continue
                coordinate = (version, context, form, level)
                if coordinate in points:
                    points[coordinate] = None
                    continue
                value = dict(row)
                value.update(game_version=version, context=context, projection_version=EQUIPMENT_PROJECTION_VERSION)
                if raw is None and affinity is not None:
                    value["affinity"] = affinity
                value["damage_types"] = value.get("attack_power")
                value["scaling"] = value.get("scaling_coefficients")
                points[coordinate] = value
        return [point for point in points.values() if point is not None] if found else None

    def _scope(self, row: _Row, member: str, kind: str | None, context: str, version: str | None) -> bool:
        return (self._bound(row) and row.get("member_id", member) == member and row.get("entity_id", member) == member
                and row.get("game_version", version) == version and row.get("context", context) == context
                and (not kind or (row.get("detail_kind", kind) == kind and row.get("equipment_type", kind) == kind)))

    def _parameter_record(self, record: _Row, inputs: Any, kind: str | None) -> bool:
        if isinstance(inputs, Mapping) and "parameter_configuration" in inputs:
            return True
        base = record.get("base")
        return (self.dataset_id in ("convergence", "the-hollow-throne")
                and kind in ("weapon", "shield", "ammo") and isinstance(base, Mapping)
                and ("reinforce_type_id" in base or "references" in base))

    def _parameter_inputs(
        self, record: _Row, inputs: Any, owner: str, kind: str | None, context: str, version: str | None,
    ) -> bool:
        base = record.get("base")
        if not isinstance(base, Mapping):
            return False
        for scope in (inputs, base, base.get("references", {})):
            if not isinstance(scope, Mapping) or not self._scope(scope, owner, kind, context, version):
                return False
            refs = scope.get("source_refs", ())
            if not _valid_sources(refs, version, owner) or any(
                not self._scope(ref, owner, kind, context, version) for ref in refs
            ):
                return False
        return True

    def _point_sources(
        self, point: _Row, owner: str, kind: str | None, context: str, version: str, target: str | None,
    ) -> bool:
        # A merged matrix can cite a different weapon member for each form.
        refs = point.get("source_refs", ())
        member = owner
        for ref in refs:
            if ref.get("table") == "EquipParamWeapon" and "record_id" in ref:
                member = f"{owner.rsplit(':', 1)[0]}:{ref['record_id']}"
                break
        label = self.affinity_label
        form = label(point["affinity"]) if point.get("affinity") else target or label("standard")
        return all(self._scope(ref, member, kind, context, version)
                   and _matches_axes(ref, form, point.get("upgrade_level"), label) for ref in refs)

    def infusion_enabled(self, entity_id: str, kind: str) -> bool | None:
        """A capability belongs to the exact base weapon, never to a sibling."""
        result = None
        for record in self.records(entity_id):
            computed = record.get("computed")
            inputs = computed.get("inputs") if isinstance(computed, Mapping) else None
            if not isinstance(inputs, Mapping) or "infusion_enabled" not in inputs:
                continue
            value = inputs["infusion_enabled"]
            version = record.get("game_version", self._version)
            if type(value) is not bool or (result is not None and value != result):
                return None
            for scope in (record, computed, inputs):
                if not self._scope(scope, entity_id, kind, "shared", version):
                    return None
                refs = scope.get("source_refs", ())
                if not _valid_sources(refs, version, entity_id):
                    return None
            if (self._parameter_record(record, inputs, kind)
                    and (not self._parameter_inputs(record, inputs, entity_id, kind, "shared", version)
                         or bind_parameters(record, entity_id, inputs, self.dataset_id) is None)):
                return None
            result = value
        return result

    def members(self, entity: _Row) -> _Members:
        key = entity["entity_id"]
        if key not in self._members:
            group = self._load_group(entity)
            self._members[key] = group
            for member_id in group:
                self._members[member_id] = group
        return self._members[key]

    def _load_group(self, entity: _Row) -> _Members:
        read_ids = getattr(self.repository, "identity_member_ids", None)
        read_many = getattr(self.repository, "get_entities_many", None)
        if not callable(read_ids) or not callable(read_many):
            return {}
        key = entity["entity_id"]
        kind = entity.get("entity_type")
        family = "goods" if kind == "spirit_ash" else "weapon"
        identity = entity.get("identity_id")
        if not isinstance(identity, str) or kind not in ("weapon", "shield", "spirit_ash"):
            return {}
        parts = identity.split(":")
        if (len(parts) != 6 or parts[:3] != ["er", "identity", "entry"] or parts[4] != family
                or not parts[3] or parts[3] == "eldenring"
                or (self.dataset_id and parts[3] != self.dataset_id) or not self._bound(entity)):
            return {}
        ids = tuple(read_ids(key))
        if (len(ids) < 2 or key not in ids
                or not all(isinstance(item, str) and re.fullmatch(rf"er:{family}:[0-9]{{1,20}}", item) for item in ids)
                or len(set(ids)) != len(ids)):
            return {}
        rows = read_many(ids)
        if not isinstance(rows, Mapping) or set(rows) != set(ids):
            return {}
        primary_count = 0
        forms: set[str] = set()
        for member_id, row in rows.items():
            if not self._member(row, member_id, kind) or row.get("identity_id") != identity:
                return {}
            primary = row.get("identity_primary")
            if type(primary) not in (bool, int) or primary not in (0, 1):
                return {}
            if bool(primary) != (member_id == f"er:{family}:{parts[5]}"):
                return {}
            primary_count += int(primary)
            form = row.get("form_id")
            if family == "goods":
                if not isinstance(form, str) or not re.fullmatch(r"reinforcement:(?:0|[1-9][0-9]?)", form):
                    return {}
                if bool(primary) != (form == "reinforcement:0"):
                    return {}
            elif primary:
                if form is not None and (not isinstance(form, str)
                                         or self.affinity_label(form) != self.affinity_label("standard")):
                    return {}
                form = "affinity:standard"
            elif not isinstance(form, str) or not form.startswith("affinity:") or not form[9:].strip():
                return {}
            if family == "weapon":
                form = self.affinity_label(form)
            if not form or form in forms:
                return {}
            forms.add(form)
        if primary_count != 1 or not self._matches(entity, rows[key]):
            return {}
        if family == "weapon":
            return dict(sorted(rows.items(), key=lambda pair: (
                not pair[1]["identity_primary"], int(pair[0].rsplit(":", 1)[1]),
            )))
        return dict(rows)

    def _matches(self, entity: _Row, member: _Row) -> bool:
        return self._bound(entity) and all(
            entity.get(field) == member.get(field)
            for field in ("entity_id", "identity_id", "identity_primary", "entity_type", "form_id")
        )

    def confirm_primary(self, response: _Row | None, primary: _Row) -> bool:
        """Check the newly fetched article against the exact group used for the redirect."""
        entity = response.get("entity") if response else None
        if (response and response.get("status") == "found" and self._bound(response)
                and isinstance(entity, Mapping) and self._matches(entity, primary)):
            return True
        self._members[primary["entity_id"]].clear()
        return False


def _matches_axes(scope: _Row, form: str | None, level: int | None, label: Callable[[str], str]) -> bool:
    outer_form = scope.get("affinity")
    outer_level = scope.get("upgrade_level")
    return ((outer_form is None or (isinstance(outer_form, str) and label(outer_form) == form))
            and (outer_level is None or (type(outer_level) is int and outer_level == level)))


_REVISION = re.compile(r"sha256:[0-9a-f]{64}")
_PARAMETERS = ("EquipParamWeapon", "ReinforceParamWeapon", "SpEffectParam")


def _valid_sources(refs: Any, version: str | None, member: str | None = None) -> bool:
    return isinstance(refs, (list, tuple)) and all(_source(ref, version, member) for ref in refs)


def _source(ref: Any, version: str | None, member: str | None) -> bool:
    if not isinstance(ref, Mapping) or not _current(ref) or ref.get("game_version", version) != version:
        return False
    if ref.get("table") in _PARAMETERS and "revision" in ref:
        revision = ref["revision"]
        if not isinstance(revision, str) or not _REVISION.fullmatch(revision):
            return False
    # A complete matrix can cite many members. A separately stored Mod form
    # can only use the weapon parameter row belonging to that specific form.
    if member and ref.get("table") == "EquipParamWeapon" and ref.get("record_id") is not None:
        return ref["record_id"] == member.rsplit(":", 1)[-1]
    return True


def _measurement(value: Any, signed: bool = False) -> bool:
    if value is None:
        return True
    if type(value) is int:
        return (signed or value >= 0) and abs(value) <= sys.float_info.max
    return type(value) is float and math.isfinite(value) and (signed or value >= 0)


def _valid_measurements(row: _Row) -> bool:
    omitted = row.get("not_applicable_fields", ())
    if not isinstance(omitted, (tuple, list)):
        return False
    for field_name in omitted:
        if not isinstance(field_name, str) or row.get(field_name) is not None:
            return False
        if "." in field_name:
            key, _, subfield = field_name.partition(".")
            values = row.get(key)
            if isinstance(values, Mapping) and values.get(subfield) is not None:
                return False
    if not _measurement(row.get("weight")) or not _measurement(row.get("guard_boost")):
        return False
    for key in ("attack_power", "requirements", "guard_absorption", "status_buildup", "scaling_coefficients"):
        values = row.get(key)
        if values is None:
            continue
        if not isinstance(values, Mapping):
            return False
        # Some Mod weapons have a negative attribute scaling coefficient.
        signed = key == "scaling_coefficients"
        for value in values.values():
            if not _measurement(value, signed):
                return False
    return True

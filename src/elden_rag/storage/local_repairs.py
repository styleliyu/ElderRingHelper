"""Bind corrections or public omissions to the exact repositories of one request."""
from __future__ import annotations

from collections.abc import Callable, Hashable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cached_property
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from threading import Lock
from typing import TYPE_CHECKING, Any, TypeVar

if TYPE_CHECKING:
    from elden_rag.storage.acquisition_repairs import AcquisitionRepairs
    from elden_rag.storage.repository import ReadOnlyRepository


_active: ContextVar[tuple[tuple[object, Any], ...]] = ContextVar("acquisition_repairs", default=())
_T = TypeVar("_T")


class _RepairInputs:
    """Read-only inputs shared only while building the two directions of one local pair."""

    def __init__(self, *, shared: bool = False) -> None:
        # Public omissions and standalone audit calls retain direct reads.
        self._reads: dict[tuple, Any] | None = {} if shared else None

    def read(
        self, load: Callable[..., _T], *args: Hashable, reader: ReadOnlyRepository | None = None,
    ) -> _T:
        if self._reads is None:
            return load(*args) if reader is None else load(reader, *args)
        # Both readers stay alive throughout _load. Never key on build ID alone
        # or share a lookup between the two different source registries.
        binding = () if reader is None else (id(reader), reader._ro_conn(), reader.build_id)
        key = load, binding, args
        if key not in self._reads:
            self._reads[key] = load(*args) if reader is None else load(reader, *args)
        return self._reads[key]


@contextmanager
def use_repairs(*pairs: tuple[object, AcquisitionRepairs | LocalRepairPair]) -> Iterator[None]:
    token = _active.set(pairs)
    try:
        yield
    finally:
        _active.reset(token)


def active_repairs(repo: object) -> AcquisitionRepairs | None:
    for owner, value in _active.get():
        if owner is repo and not getattr(owner, "_closed", False) and not getattr(owner, "public_only", False):
            return value.for_repository(repo) if isinstance(value, LocalRepairPair) else value
    return None


def dialogue_grant(repo: object, row: Mapping[str, Any]) -> bool:
    if row.get("acquisition_type") != "quest_reward":
        return False
    plan = active_repairs(repo)
    return bool(plan and plan.method_updates.get(row.get("acquisition_id")) == row)


def npc_drop(repo: object, row: Mapping[str, Any]) -> bool:
    if row.get("acquisition_type") != "enemy_drop":
        return False
    plan = active_repairs(repo)
    key = row.get("acquisition_id")
    return bool(plan and (plan.method_updates.get(key) == row or plan.npc_events.get(key) == row))


def _revision(plan: AcquisitionRepairs, *, compare_layers: bool = False) -> str:
    rows = plan.replacements | plan.method_updates | plan.merchant_updates | plan.npc_events
    if compare_layers:
        rows = {key: {k: v for k, v in row.items() if k != "build_id"} for key, row in rows.items()}
    data = json.dumps([
        rows, sorted(plan.excluded), plan.menu_sellers, sorted(plan.removed_merchant_regions),
        plan.withheld_pickups, sorted(plan.withheld_merchant_places), plan.location_labels,
    ], sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(data.encode()).hexdigest()


def repair_revision(repo: object) -> str:
    for owner, value in _active.get():
        if owner is repo:
            plan = active_repairs(repo)
            if plan:
                return value.revision if isinstance(value, LocalRepairPair) else _revision(plan)
    return ""


def _method_inputs() -> tuple:
    """Track proof files once per read, including absent files that may be restored."""
    from elden_rag.storage.acquisition_labels import LABELS
    from elden_rag.storage.acquisition_repairs import merchant_inputs
    from elden_rag.storage.chest_proof import chest_inputs
    from elden_rag.storage.dialogue_proof import dialogue_inputs
    from elden_rag.storage.npc_drop_proof import drop_inputs
    from elden_rag.storage.world_graces import _stamp

    inputs = []
    checked_dirs: set[Path] = set()
    for path in dict.fromkeys((*chest_inputs(), *dialogue_inputs(), *drop_inputs(), *merchant_inputs(), LABELS)):
        try:
            stamp = _stamp(path, checked_dirs)
        except (OSError, ValueError, RuntimeError):
            stamp = None
        inputs.append((path, stamp))
    return tuple(inputs)


class LocalRepairPair:
    """Both sides must agree before a corrected acquisition can appear on either one."""

    def __init__(self, search: ReadOnlyRepository, detail: ReadOnlyRepository) -> None:
        self.search = search
        self.detail = detail
        self._lock = Lock()
        self.revision = ""
        self._plans: tuple[AcquisitionRepairs, AcquisitionRepairs] | None = None
        self._loaded = False
        self._inputs: tuple | None = None
        self._identities = tuple(getattr(r, "verified_database_identity", None) for r in (search, detail))

    def still_mounted(self) -> bool:
        """Check both files once per request before allowing a cached local plan."""
        from elden_rag.storage.overlay import file_identity

        try:
            return all(
                identity is not None and not repo.public_only and not repo._closed
                and repo.verified_database_identity == identity == file_identity(repo.database_path)
                for repo, identity in zip((self.search, self.detail), self._identities, strict=True)
            )
        except (AttributeError, OSError, TypeError, ValueError):
            return False

    def for_request(self) -> LocalRepairPair:
        """Never change the plan or revision of an in-flight request."""
        if self._loaded and self._inputs != _method_inputs():
            return LocalRepairPair(self.search, self.detail)
        return self

    @cached_property
    def public_omissions(self) -> AcquisitionRepairs | None:
        from elden_rag.storage.acquisition_omissions import public_filter_omissions

        return public_filter_omissions(self.search, self.detail)

    def _load(self) -> tuple[AcquisitionRepairs, AcquisitionRepairs] | None:
        from elden_rag.storage.acquisition_repairs import acquisition_repairs

        stamps = _method_inputs()
        inputs = _RepairInputs(shared=True)
        left = acquisition_repairs(self.search, self.detail, inputs=inputs)
        right = acquisition_repairs(self.detail, self.search, inputs=inputs)
        if stamps != _method_inputs():
            return None
        self._inputs = stamps
        if not left or not right or left.by_id.keys() != right.by_id.keys():
            return None
        if _revision(left, compare_layers=True) != _revision(right, compare_layers=True):
            return None
        self.revision = _revision(left) + "." + _revision(right)
        return left, right

    def for_repository(self, repo: object) -> AcquisitionRepairs | None:
        if repo is not self.search and repo is not self.detail:
            return None
        if any(r.public_only or getattr(r, "_closed", False) or r.verified_database_identity is None
               for r in (self.search, self.detail)):
            return None
        if not self._loaded:
            with self._lock:
                if not self._loaded:
                    try:
                        self._plans = self._load()
                    except (OSError, sqlite3.Error, ValueError, TypeError, LookupError, AttributeError, RuntimeError):
                        self._plans = None
                    self._loaded = True
        return self._plans[0 if repo is self.search else 1] if self._plans else None

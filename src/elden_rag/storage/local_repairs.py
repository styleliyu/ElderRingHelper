"""Limit checked acquisition corrections to the exact repositories of a local read."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
import sqlite3
from threading import Lock
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from elden_rag.storage.acquisition_repairs import AcquisitionRepairs
    from elden_rag.storage.repository import ReadOnlyRepository


_active: ContextVar[tuple[tuple[object, Any], ...]] = ContextVar("acquisition_repairs", default=())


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


def _revision(plan: AcquisitionRepairs, *, compare_layers: bool = False) -> str:
    rows = plan.replacements
    if compare_layers:
        rows = {key: {k: v for k, v in row.items() if k != "build_id"} for key, row in rows.items()}
    data = json.dumps([rows, sorted(plan.excluded)], sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(data.encode()).hexdigest()


def repair_revision(repo: object) -> str:
    for owner, value in _active.get():
        if owner is repo:
            plan = active_repairs(repo)
            if plan:
                return value.revision if isinstance(value, LocalRepairPair) else _revision(plan)
    return ""


class LocalRepairPair:
    """Both sides must agree before a corrected acquisition can appear on either one."""

    def __init__(self, search: ReadOnlyRepository, detail: ReadOnlyRepository) -> None:
        self.search = search
        self.detail = detail
        self._lock = Lock()
        self.revision = ""
        self._plans: tuple[AcquisitionRepairs, AcquisitionRepairs] | None = None
        self._loaded = False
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

    def _load(self) -> tuple[AcquisitionRepairs, AcquisitionRepairs] | None:
        from elden_rag.storage.acquisition_repairs import acquisition_repairs

        left = acquisition_repairs(self.search, self.detail)
        right = acquisition_repairs(self.detail, self.search)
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

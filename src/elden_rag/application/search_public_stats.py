"""Validate standalone public measurements against the live release, never a local catalog."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
import sqlite3
from typing import Any

from elden_rag.application.entry_chapters import displayable_record
from elden_rag.domain.p0 import SourceRef
from elden_rag.storage import ReadOnlyRepository, RepositoryVersionError


def _active(reader: ReadOnlyRepository, build_id: str) -> bool:
    if not (isinstance(reader, ReadOnlyRepository) and reader.public_only is True
            and reader.verified_public_release is True and not getattr(reader, "is_mod_guide", False)):
        return False
    manifest = reader.manifest
    return bool(
        build_id and reader.build_id == manifest.get("active_build_id") == build_id
        and manifest.get("build_id", build_id) == build_id
        and manifest.get("revoked", False) is False and manifest.get("withdrawn", False) is False
    )


def _sources(row: dict[str, Any]) -> frozenset[SourceRef]:
    if not row.get("source_refs") or not displayable_record(row) or row.get("availability", "available") != "available":
        return frozenset()
    try:
        refs = frozenset(SourceRef.model_validate(ref) for ref in row["source_refs"])
    except (ValueError, TypeError):
        return frozenset()
    version = row.get("game_version")
    if (not isinstance(version, str) or not version.strip()
            or any(ref.kind != "fact" or ref.usage_restrictions not in ("public", "public_only")
                   or not ref.revision.strip() or not ref.license.strip() or not ref.path.strip()
                   or ref.game_version != version for ref in refs)):
        return frozenset()
    return refs


def released_measurements(
    reader: ReadOnlyRepository, build_id: str, owners: frozenset[str],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Keep only sourced rows registered on this release and independently cited by their owner."""
    try:
        if not owners or not _active(reader, build_id):
            return {}
        candidates = []
        identifiers: Counter[str] = Counter()
        sources: set[SourceRef] = set()
        for owner, rows in reader.stats_for_entities(owners).items():
            if owner not in owners:
                continue
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("stat_id"), str) or not row["stat_id"].strip():
                    continue
                identifiers[row["stat_id"]] += 1
                if row.get("entity_id") != owner or row.get("build_id") != build_id or not (refs := _sources(row)):
                    continue
                sources.update(refs)
                candidates.append((owner, row, refs))
        if not candidates:
            return {}
        submitted = tuple(ref.model_dump(mode="json") for ref in sources)
        registered = {SourceRef.model_validate(ref) for ref in reader.registered_fact_sources(submitted)}
        # One entity may have records from several independent sources. A
        # citation for a different record cannot authorize this record.
        by_owner: dict[str, dict[frozenset[SourceRef], list[dict[str, Any]]]] = {}
        for owner, row, refs in candidates:
            if identifiers[row["stat_id"]] == 1 and refs <= registered:
                by_owner.setdefault(owner, {}).setdefault(refs, []).append(row)
        verified: dict[str, dict[str, dict[str, Any]]] = {}
        # A batch carries one distinct citation set per owner. The number of
        # passes depends on per-owner variety, not the number of entities.
        while by_owner:
            batch = {owner: sets.popitem() for owner, sets in by_owner.items()}
            by_owner = {owner: sets for owner, sets in by_owner.items() if sets}
            bound = reader.entities_citing_any({
                owner: tuple(ref.model_dump(mode="json") for ref in refs) for owner, (refs, _) in batch.items()
            })
            for owner in batch.keys() & bound:
                for row in batch[owner][1]:
                    verified.setdefault(owner, {})[row["stat_id"]] = row
        return verified if _active(reader, build_id) else {}
    except (AttributeError, OSError, RepositoryVersionError, sqlite3.Error, TypeError, ValueError, KeyError):
        return {}


def _same_value(projected: Any, observed: Any) -> bool:
    if isinstance(projected, Mapping):
        return (isinstance(observed, Mapping) and projected.keys() == observed.keys()
                and all(_same_value(value, observed[key]) for key, value in projected.items()))
    return type(projected) is type(observed) and projected == observed


def verified_configurations(
    reader: ReadOnlyRepository, matches: dict[str, tuple[dict[str, Any], ...]],
) -> dict[str, tuple[dict[str, Any], ...]]:
    """A cached structured row must agree with the still authorized source on every displayed axis."""
    live = released_measurements(reader, getattr(reader, "build_id", ""), frozenset(matches))
    result = {}
    for owner, records in live.items():
        rows = tuple(
            row for row in matches[owner]
            if row.get("entity_id", owner) == owner and not row.get("unknown")
            and isinstance(row.get("values"), Mapping) and row["values"]
            and (source := records.get(row.get("stat_id")))
            and all(_same_value(row.get(k), source.get(k)) for k in ("context", "affinity", "upgrade_level"))
            and all(_same_value(value, source.get(k)) for k, value in row["values"].items())
        )
        if rows:
            result[owner] = rows
    return result

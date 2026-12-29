"""Validate the two live records behind a named shared-weight and theme intersection."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from sqlite3 import Error as SQLiteError
from typing import Any

from elden_rag.domain.p0 import SourceRef
from elden_rag.retrieval.readers import StructuredReader


Row = Mapping[str, Any]
_MESSAGES = ("local_game_zh_text", "local_game_en_text")
_TAG = ("entity_id", "theme", "subtype", "relation", "basis", "evidence")
_STAT = ("entity_id", "stat_id", "context", "game_version", "weight", "upgrade_level", "affinity",
         "damage_types", "requirements", "status_buildup", "fp_cost", "stamina_cost")


def _active(row: Row, *, public: bool) -> bool:
    uses = row.get("uses")
    return (
        row.get("withdrawn", False) is False and row.get("revoked", False) is False
        and row.get("reviewed", True) is True and row.get("availability", "available") == "available"
        and ("uses" not in row or isinstance(uses, (list, tuple)) and ("display" if public else "local") in uses)
        and (not public or row.get("display_allowed", True) is True
             and row.get("publicly_releasable", True) is True
             and row.get("visibility", "public") in ("public", "public_only"))
    )


def _references(refs: Any) -> frozenset[SourceRef]:
    if not isinstance(refs, (list, tuple)) or not refs:
        return frozenset()
    try:
        parsed = frozenset(SourceRef.model_validate(ref) for ref in refs)
    except (TypeError, ValueError):
        return frozenset()
    if any(ref.kind != "fact" or not all(v.strip() for v in (
            ref.source_id, ref.path, ref.revision, ref.license, ref.usage_restrictions)) for ref in parsed):
        return frozenset()
    return parsed


def _supports(refs: frozenset[SourceRef], version: str) -> bool:
    # A supporting reference can be unversioned. It cannot anchor the measurement by itself.
    return any(r.game_version == version for r in refs) and all(r.game_version in (None, version) for r in refs)


def _weight(index: Row, live: Row, owner: str, build: str, public: bool) -> frozenset[SourceRef]:
    version = live.get("game_version")
    if (live.get("build_id") != build or live.get("entity_id") != owner or not live.get("stat_id")
            or not isinstance(version, str) or not version.strip() or live.get("context") != "shared"
            or any(index.get(k) != live.get(k) for k in _STAT)):
        return frozenset()
    for row in (index, live):
        weight = row.get("weight")
        if (not _active(row, public=public) or row.get("build_id", build) != build
                or type(weight) not in (float, int) or not math.isfinite(weight)):
            return frozenset()
    refs = _references(live.get("source_refs"))
    return refs if _supports(refs, version) else frozenset()


def _tag(index: Row, live: Row, build: str, version: str, stat: frozenset[SourceRef],
         registered: set[SourceRef], public: bool, allow_text: bool) -> bool:
    payload = live.get("payload")
    if (not isinstance(payload, Mapping) or payload.get("schema_version") != 1
            or live.get("build_id") != build or not live.get("fact_id")
            or index.get("fact_id") != live["fact_id"] or payload.get("tag_id") != live["fact_id"]
            or payload.get("include_in_build") is not True or payload.get("source_refs") != live.get("source_refs")
            or any(not live.get(k) or index.get(k) != live[k] or payload.get(k) != live[k] for k in _TAG)
            or any(row.get("fact_type") != "theme_tag" or type(row.get("include_in_build")) is not int
                   or row["include_in_build"] != 1 for row in (index, live))
            or any(not _active(row, public=public) or row.get("build_id", build) != build
                   for row in (index, live, payload))):
        return False
    # The tag itself has no game_version. Text and regulation may have independent revisions.
    refs = _references(live.get("source_refs"))
    if not refs <= registered or not _supports(refs, version):
        return False
    same_origin = [(r, s) for r in refs for s in stat if (r.source_id, r.path) == (s.source_id, s.path)]
    if any(r.revision != s.revision for r, s in same_origin):
        return False
    if live["basis"] == "structured_mechanism":
        # P0 mechanism tags take their evidence directly from the numeric record.
        return any(r.source_id not in _MESSAGES and r.game_version == s.game_version == version
                   for r, s in same_origin)
    if live["basis"] == "game_text":
        return allow_text
    return live["basis"] == "manual_annotation"


def verified_weight_tags(
    reader: StructuredReader, tags: Mapping[str, Sequence[Row]], stats: Mapping[str, tuple[Row, ...]],
    *, public: bool,
) -> dict[str, tuple[Row, ...]]:
    """Keep only the exact projected tag rows proved by this build's shared measurement."""
    ids = tuple(owner for owner, rows in tags.items() if rows and len(stats.get(owner, ())) == 1)
    if not ids:
        return {}
    try:
        build = reader.build_id
        if not isinstance(build, str) or not build or reader.manifest.get("active_build_id") != build:
            return {}
        standalone = getattr(reader, "verified_public_release", False) is True
        facts = reader.facts_for_entities(ids)
        values = reader.stats_for_entities(ids)
        sources = {ref for group in (facts, values) for rows in group.values()
                   for row in rows for ref in _references(row.get("source_refs"))}
        registered = _references(reader.registered_fact_sources(tuple(r.model_dump(mode="json") for r in sources)))
    except (AttributeError, KeyError, TypeError, RuntimeError, ValueError, SQLiteError):
        return {}
    result, origins = {}, {}
    for owner in ids:
        live = [row for row in values.get(owner, ()) if row.get("context") == "shared"]
        if len(live) != 1:
            continue
        stat = _weight(stats[owner][0], live[0], owner, build, public)
        if not stat or not stat <= registered:
            continue
        by_id = {r["fact_id"]: r for r in facts.get(owner, ()) if r.get("entity_id") == owner
                 and isinstance(r.get("fact_id"), str)}
        verified = tuple(row for row in tags[owner] if isinstance(row.get("fact_id"), str) and _tag(
            row, by_id.get(row.get("fact_id"), {}), build, live[0]["game_version"], stat, registered,
            public, not public or standalone,
        ))
        if verified:
            result[owner] = verified
            # The builder registers even a foreign row's references. Require independent evidence
            # on the equipment itself, excluding message files as a basis for numeric weight.
            origins[owner] = tuple(
                ref.model_dump(mode="json") for ref in stat if ref.game_version == live[0]["game_version"]
                and ref.source_id not in _MESSAGES
            )
    try:
        confirmed = reader.entities_citing_any(origins) if origins else frozenset()
    except (AttributeError, KeyError, TypeError, RuntimeError, ValueError, SQLiteError):
        return {}
    return {owner: rows for owner, rows in result.items() if owner in confirmed}

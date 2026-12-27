"""Mod guide rows with their own local evidence. No base-game geography is consulted."""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
import re
from typing import Any, Literal

from elden_rag.domain.acquisition import sanitize_acquisition_dict
from elden_rag.storage.overlay import canonical_json, file_identity, sha256_text
from elden_rag.storage.repository import ReadOnlyRepository


_CONVERGENCE = "convergence"
_THRONE = "the-hollow-throne"
_VERSIONS = {
    _CONVERGENCE: "convergence-3.0.2.0/regulation-11711000",
    _THRONE: "tht-1.17.1-2026.09.28/regulation-11711000",
}
_CAPTIONS = (
    "sha256:892168edc299e79b8d53142d90642ff90cd7d7a9f4ff38c9b78302f8ae06e0e3",
    "sha256:ddb7e98bac4df77c8b3a1a4cffd5ead3434f7a424cd3b5d4f39e4b9b75d38715",
)
_MANUAL = "sha256:3ffff2808e326d711f9972f8bc0cb846d5ce1b537d127df11163e87a956ccd98"
_Row = dict[str, Any]


@dataclass(frozen=True, slots=True)
class ModGuide:
    member: str
    acquisition: str
    method: str
    source: Literal["in_game_guide", "author_guide"]
    hint: str
    location: str | None


def _local(record: Mapping[str, Any], dataset: str) -> bool:
    uses = record.get("uses")
    return (
        record.get("reviewed", True) is True and record.get("withdrawn", False) is False
        and record.get("revoked", False) is False and record.get("public_only", False) is False
        and record.get("dataset_id", dataset) == dataset and record.get("dataset", dataset) == dataset
        and ("uses" not in record or isinstance(uses, list) and "local" in uses
             and all(isinstance(value, str) for value in uses))
    )


def _mounted(repo: ReadOnlyRepository, dataset: str, schema: int) -> bool:
    if dataset not in _VERSIONS or repo is None:
        return False
    try:
        manifest = repo.manifest
        if (repo.public_only or repo.is_mod_guide or repo._closed or not _local(manifest, dataset)
                or manifest.get("profile", "local-full") != "local-full"
                or manifest["schema_version"] != schema or manifest["active_build_id"] != repo.build_id
                or not repo.verified_database_identity
                or file_identity(repo.database_path) != repo.verified_database_identity):
            return False
        base = manifest.get("overlay_base")
        if dataset == _CONVERGENCE:
            return not repo._overlay_mode and base is None
        return bool(
            repo._overlay_mode and base["mode"] == "standard" and base["format_version"] == 2
            and base["release"] == {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"}
            and all(repo._overlay_base_info[k] == base[k] for k in ("build_id", "database_sha256"))
        )
    except (AttributeError, KeyError, TypeError, OSError):
        return False


def mod_routes_available(repo: ReadOnlyRepository, dataset_id: str) -> bool:
    """Additional capability check after the request's two-layer player-v5 approval."""
    if not _mounted(repo, dataset_id, 2):
        return False
    options = repo.manifest.get("options")
    if (not isinstance(options, Mapping) or not _local(options, dataset_id)
            or options.get("detail_game_version") != _VERSIONS[dataset_id]):
        return False
    if dataset_id == _CONVERGENCE:
        projection = options.get("player_repair_v2")
        return bool(isinstance(projection, Mapping) and _local(projection, dataset_id)
                    and projection.get("dataset_id") == dataset_id and projection.get("sanitize_acquisitions") is True)
    return True


def mod_pair_available(detail: ReadOnlyRepository, search: ReadOnlyRepository | None, dataset: str) -> bool:
    if search is None or not mod_routes_available(detail, dataset) or not _mounted(search, dataset, 1):
        return False
    peer = detail.manifest.get("rag_baseline")
    return bool(
        isinstance(peer, Mapping) and _local(peer, dataset) and peer.get("build_id") == search.build_id
        and peer.get("database_sha256") and peer["database_sha256"] == search.manifest.get("database_sha256")
        and ("manifest_sha256" not in peer or peer["manifest_sha256"] == search.manifest.get("manifest_sha256"))
    )


def _caption_rows(repo: ReadOnlyRepository) -> Iterator[_Row]:
    db = repo._ro_conn()
    registered = set()
    for raw in db.execute("""
        SELECT source_key,source_id,kind,path,revision,captured_at,game_version,license,usage_restrictions
        FROM main.sources WHERE build_id=? AND dataset IS NULL AND kind='fact'
        AND source_id GLOB 'convergence:entry:goods:*:GoodsCaption*:line:*'
    """, (repo.build_id,)):
        ref = dict(raw)
        key = ref.pop("source_key")
        if key == sha256_text(canonical_json(ref)):
            registered.add(key)
    for raw in db.execute("""
        SELECT * FROM main.acquisitions WHERE build_id=?
        AND acquisition_id GLOB 'convergence:entry:goods:*:GoodsCaption:line:*'
    """, (repo.build_id,)):
        row = repo._decode_row("acquisitions", raw)
        refs = row.get("source_refs")
        if isinstance(refs, list) and refs and all(sha256_text(canonical_json(r)) in registered for r in refs):
            yield row


def _manual_rows(repo: ReadOnlyRepository) -> Iterator[_Row]:
    # An overlay acquisition visible in the assembled view may inherit *both*
    # location and region. Only the standalone manual rows have their own proof.
    for raw in repo._ro_conn().execute("""
        SELECT a.*,p.digest FROM acquisitions a
        JOIN main.ov_acquisitions_local l ON l.acquisition_id=a.acquisition_id AND l.entity_id=a.entity_id
        JOIN main.ov_source_pool p ON p.ref_id=l.source_ref_id AND p.payload_json=a.source_refs_json
        JOIN main.ov_members m ON m.entity_id=l.entity_id
        JOIN main.ov_acquisition_decisions d ON d.mod_acquisition_id=l.acquisition_id AND d.entity_id=l.entity_id
        WHERE a.build_id=? AND a.acquisition_type='author_guide' AND l.acquisition_type='author_guide'
          AND a.requirements_json=l.requirements_json AND d.decision='local_only' AND d.base_acquisition_id IS NULL
          AND NOT EXISTS (SELECT 1 FROM main.ov_acquisitions_removed r WHERE r.acquisition_id=l.acquisition_id)
          AND ((m.storage_mode='local_full' AND m.mapping_status='new' AND d.reason='local_entity_local_full')
            OR (m.storage_mode='field_override' AND m.mapping_status='matched' AND d.reason='no_local_param_row_id'))
    """, (repo.build_id,)):
        row = dict(raw)
        if row.pop("digest") == sha256_text(row["source_refs_json"]):
            yield repo._decode_row("acquisitions", row)


def _caption(row: _Row, refs: list[_Row], condition: _Row) -> bool:
    goods = row.get("local_param_row_id")
    doc = f"convergence:entry:goods:{goods}:GoodsCaption"
    if (not isinstance(goods, str) or not goods.isascii() or not goods.isdigit()
            or row.get("source_tags") != ["convergence_in_game_guide"]
            or row.get("verification_status") != "pending_region"
            or row.get("acquisition_type") not in ("merchant", "chest", "enemy_drop", "unknown")
            or row.get("requirements") or condition.get("mapping_status") != "in_game_guide"
            or condition.get("document_id") != doc or len(refs) not in (1, 2)):
        return False
    for i, ref in enumerate(refs):
        prefix = doc + (":en" if i else "")
        lang = "engus" if i else "zhocn"
        if (ref.get("game_version") != "convergence-3.0.2.0" or ref.get("revision") != _CAPTIONS[i]
                or not str(ref.get("path")).startswith(f"local://convergence/msg/{lang}/")
                or not re.fullmatch(rf"{prefix}:line:[0-9]+", str(ref.get("source_id")))):
            return False
    key = refs[0]["source_id"]
    return row["acquisition_id"] in (key, f"{key}:{row['entity_id']}")


def _manual(row: _Row, refs: list[_Row], condition: _Row) -> bool:
    ref = refs[0]
    records = ref.get("record_ids")
    return bool(
        len(refs) == 1 and ref.get("dataset") == _THRONE and ref.get("source_id") == "tht:author_manual"
        and ref.get("game_version") == _VERSIONS[_THRONE] and ref.get("revision") == _MANUAL
        and ref.get("path") == ref.get("url") == "local://the-hollow-throne/manual"
        and isinstance(records, list) and len(records) == 2 and records[0] == row["acquisition_id"]
        and isinstance(records[1], str) and records[1] and records[1] in condition["summary_zh"]
        and re.fullmatch("tht:claim:(acq|ash):[a-z0-9-]+", row["acquisition_id"])
        and row.get("verification_status") == "verified_source_record_identity"
        and row.get("source_tags") == ["author_guide"] and row.get("acquisition_type") == "author_guide"
        and not row.get("location") and not row.get("prerequisites") and not row.get("local_param_row_id")
    )


def _guide(row: _Row, dataset: str) -> ModGuide | None:
    key, member = row.get("acquisition_id"), row.get("entity_id")
    refs = row.get("source_refs")
    if (not isinstance(key, str) or row.get("source_record_id") != key or not isinstance(member, str)
            or not _local(row, dataset) or any(row.get(k) is not None for k in (
                "region", "source_entity_id", "source_flag_id", "earliest_stage", "is_repeatable"))
            or not isinstance(refs, list) or not refs or not all(
                isinstance(ref, dict) and _local(ref, dataset) and ref.get("kind") == "fact"
                and ref.get("usage_restrictions") == "local-full"
                and isinstance(ref.get("license"), str) and ref["license"].strip() for ref in refs)):
        return None
    caption = dataset == _CONVERGENCE
    field = "prerequisites" if caption else "requirements"
    conditions = row.get(field)
    if (not isinstance(conditions, list) or len(conditions) != 1 or not isinstance(conditions[0], dict)
            or not _local(conditions[0], dataset) or not isinstance(conditions[0].get("summary_zh"), str)):
        return None
    if not (_caption if caption else _manual)(row, refs, conditions[0]):
        return None
    projected = sanitize_acquisition_dict(row)
    if not projected or not projected[field]:
        return None
    hint = projected[field][0].get("summary_zh")
    location = projected["location"]
    # Accept only the two explicit forms used by guide_acquisitions. A mere
    # substring of an instruction cannot attest a location, even if unique.
    if (not hint or hint != conditions[0]["summary_zh"] or location != row.get("location")
            or location and hint != location and not hint.startswith(f"于{location}击败")):
        return None
    return ModGuide(member, key, row["acquisition_type"], "in_game_guide" if caption else "author_guide",
                    hint, location)


def _rows(repo: ReadOnlyRepository, dataset: str) -> dict[str, _Row]:
    result = {}
    excluded = repo.excluded_acquisition_ids
    for row in (_caption_rows if dataset == _CONVERGENCE else _manual_rows)(repo):
        key = row["acquisition_id"]
        if key in result:
            raise ValueError("ambiguous Mod guide acquisition")
        if row["build_id"] == repo.build_id and key not in excluded:
            result[key] = row
    return result


def mod_guides(detail: ReadOnlyRepository, search: ReadOnlyRepository, dataset: str) -> Iterator[ModGuide]:
    """Keep only the exact same guide member, text and source on both approved layers."""
    if not mod_pair_available(detail, search, dataset):
        return
    peer = _rows(search, dataset)
    for key, row in _rows(detail, dataset).items():
        if key in peer and row == {**peer[key], "build_id": detail.build_id}:
            if guide := _guide(row, dataset):
                yield guide

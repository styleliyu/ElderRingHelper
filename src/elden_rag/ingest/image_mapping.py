"""Controlled, version-bound image permission mapping and vanilla skill/variant utilities.

Enforces the revised DATASET-CONTRACT Icon rules:
- Never borrow unverified icons across datasets.
- Cross-dataset icon reuse must be expressed as an independent versioned mapping
  manifest bound to target dataset/release/rag_build_id/detail_build_ids and the
  exact source manifest SHA-256 and asset_version.
- Per-entry records store explicit verification_basis and never implicitly inherit
  unverified `alternatives` from the source manifest.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from typing import Any

from elden_rag.ingest.review_input import load_review_json

IMAGE_MAPPING_SCHEMA_VERSION = 1
IMAGE_MAPPING_RULES_VERSION = "image-mapping-v2"

ALLOWED_MAPPING_VERIFICATION_BASES = frozenset({
    "same_entity_verified_icon_id_match",
    "skill_direct_ash",
    "skill_unique_weapon",
    "skill_shared_weapon_same_icon",
})


def manifest_sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _manifest_identity(path: Path) -> tuple[int, int, int, int]:
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def _read_manifest(path: Path) -> tuple[dict[str, Any], str, tuple[int, int, int, int]]:
    # The bound digest and the permissions must describe the same bytes.
    identity = _manifest_identity(path)
    raw = path.read_bytes()
    doc = load_review_json(raw.decode("utf-8"))
    if (not isinstance(doc, dict) or type(doc.get("schema_version")) is not int
            or doc["schema_version"] != 1):
        raise ValueError("unsupported source image manifest schema_version")
    if (not isinstance(doc.get("asset_version"), str)
            or not re.fullmatch(r"ei-[0-9a-f]{16}", doc["asset_version"])
            or not isinstance(doc.get("entries"), dict)):
        raise ValueError("invalid source image manifest")
    return doc, sha256(raw).hexdigest(), identity


def _paired_icon(entry: object, version: str) -> int | None:
    if not isinstance(entry, Mapping):
        return None
    thumb, detail = entry.get("thumbnail"), entry.get("detail")
    if not isinstance(thumb, Mapping) or not isinstance(detail, Mapping):
        return None
    prefix = f"/media/entry-images/{version}/"
    url = thumb.get("url")
    if not isinstance(url, str) or not url.startswith(prefix + "thumb/"):
        return None
    name = url.removeprefix(prefix + "thumb/")
    if not re.fullmatch(r"[0-9]{5}\.webp", name) or detail.get("url") != prefix + "detail/" + name:
        return None
    return int(name[:5])


def _extract_icon_id_from_url(url: str | None) -> int | None:
    if not isinstance(url, str) or not url:
        return None
    stem = Path(url).stem
    return int(stem) if stem.isdecimal() and int(stem) > 0 else None


def build_skill_image_bindings(
    *,
    skill_entity_ids: Iterable[str],
    weapon_skill_relations: Sequence[Mapping[str, Any]],
    source_entries: Mapping[str, Mapping[str, Any]] | None = None,
    resolved_sources: Mapping[str, Mapping[str, Any]] | None = None,
    canonical_weapon_map: Mapping[str, str] | None = None,
    direct_ash_by_skill: Mapping[str, Iterable[str]] | None = None,
    valid_ash_entity_ids: Iterable[str] | None = None,
    default_source_dataset: str = "eldenring",
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Map skill entities to verified icons via (1) direct Ash of War -> (2) unique dedicated weapon.

    Invariants enforced:
    - Uses only target-dataset relations and target-dataset approved image candidates.
    - Normalizes weapon variants through ``canonical_weapon_map`` so one weapon's
      infusion rows are never misclassified as conflicting weapons, while distinct
      weapons sharing a skill never get arbitrarily collapsed to one weapon.
    - When a skill has one or more direct Ash of War relations in the target dataset
      whose Ash entity has no approved image (e.g., an added/replaced Ash without
      native art), it NEVER bypasses the Ash to borrow a weapon icon.
    - Returns (mapping_records, audit_summary). Ambiguous/unverified skills stay
      unmapped with explicit per-skill reasons.
    """
    valid_ashes = {str(a) for a in valid_ash_entity_ids} if valid_ash_entity_ids is not None else None
    canon_wep = dict(canonical_weapon_map or {})

    # Build unified approved candidate lookup: entity_id -> {source_dataset, source_entity_id, icon_id, thumb_url}
    candidates: dict[str, dict[str, Any]] = {}
    if resolved_sources is not None:
        for eid, meta in resolved_sources.items():
            if not isinstance(meta, Mapping):
                continue
            icon_id = meta.get("icon_id")
            thumb_url = meta.get("thumb_url")
            if icon_id is None and isinstance(thumb_url, str):
                icon_id = _extract_icon_id_from_url(thumb_url)
            if type(icon_id) is not int or icon_id <= 0:
                continue
            src_ds = str(meta.get("source_dataset") or default_source_dataset)
            src_eid = str(meta.get("source_entity_id") or eid)
            candidates[str(eid)] = {
                "source_dataset": src_ds,
                "source_entity_id": src_eid,
                "source_variant": meta.get("source_variant"),
                "icon_id": icon_id,
                "thumb_url": str(thumb_url or f"{src_ds}:{icon_id}"),
            }
    elif source_entries is not None:
        for eid, entry in source_entries.items():
            if not isinstance(entry, Mapping):
                continue
            thumb = entry.get("thumbnail")
            thumb_url = thumb.get("url") if isinstance(thumb, Mapping) else None
            if not isinstance(thumb_url, str) or not thumb_url:
                continue
            icon_id = _extract_icon_id_from_url(thumb_url)
            if icon_id is None:
                continue
            candidates[str(eid)] = {
                "source_dataset": default_source_dataset,
                "source_entity_id": str(eid),
                "source_variant": None,
                "icon_id": icon_id,
                "thumb_url": thumb_url,
            }

    ash_ids_by_skill: dict[str, set[str]] = defaultdict(set)
    weapon_ids_by_skill: dict[str, set[str]] = defaultdict(set)

    if direct_ash_by_skill:
        for sid, aids in direct_ash_by_skill.items():
            for aid in aids:
                sa = str(aid)
                if sa and (valid_ashes is None or sa in valid_ashes):
                    ash_ids_by_skill[str(sid)].add(sa)

    for rel in weapon_skill_relations:
        skill_id = str(rel.get("skill_entity_id") or "")
        if not skill_id:
            continue
        wep_id = str(rel.get("weapon_entity_id") or "")
        binding_kind = str(rel.get("binding_kind") or "")
        is_default = bool(rel.get("is_default"))
        if wep_id and (binding_kind in ("built_in", "default", "builtin", "weapon_default") or is_default):
            weapon_ids_by_skill[skill_id].add(canon_wep.get(wep_id, wep_id))
        gems = rel.get("gem_entity_ids")
        if gems is None:
            gems = rel.get("gem_entity_ids_json")
        if isinstance(gems, str):
            try:
                gems = json.loads(gems)
            except ValueError:
                gems = ()
        if isinstance(gems, (list, tuple, set)):
            for gid in gems:
                sg = str(gid) if gid else ""
                if sg and (valid_ashes is None or sg in valid_ashes):
                    ash_ids_by_skill[skill_id].add(sg)
        elif rel.get("ash_entity_id"):
            sa = str(rel["ash_entity_id"])
            if sa and (valid_ashes is None or sa in valid_ashes):
                ash_ids_by_skill[skill_id].add(sa)

    def _signature(meta: Mapping[str, Any]) -> tuple[str, int, str]:
        return (str(meta["source_dataset"]), int(meta["icon_id"]), str(meta["thumb_url"]))

    bindings: dict[str, dict[str, Any]] = {}
    stats: Counter[str] = Counter()
    unresolved_reasons: dict[str, dict[str, Any]] = {}

    for skill_id in sorted({str(s) for s in skill_entity_ids}):
        if skill_id in candidates:
            stats["already_has_direct_entry"] += 1
            continue

        all_ashes = sorted(ash_ids_by_skill.get(skill_id, ()))
        if all_ashes:
            verified_ashes = [aid for aid in all_ashes if aid in candidates]
            unverified_ashes = [aid for aid in all_ashes if aid not in candidates]
            if not verified_ashes or unverified_ashes:
                # Never bypass an unverified/replaced direct Ash of War to guess from a weapon.
                reason = "direct_ash_unverified_or_missing_image"
                stats[reason] += 1
                unresolved_reasons[skill_id] = {
                    "skill_entity_id": skill_id,
                    "reason": reason,
                    "direct_ashes": all_ashes[:5],
                    "unverified_ashes": unverified_ashes[:5],
                }
                continue
            ash_sigs = {_signature(candidates[aid]) for aid in verified_ashes}
            if len(ash_sigs) == 1:
                chosen_ash = verified_ashes[0]
                meta = candidates[chosen_ash]
                bindings[skill_id] = {
                    "source_dataset": meta["source_dataset"],
                    "source_entity_id": meta["source_entity_id"],
                    "source_variant": meta["source_variant"],
                    "icon_id": meta["icon_id"],
                    "verification_basis": "skill_direct_ash",
                    "derived_via_entity_id": chosen_ash,
                    "derived_via_kind": "ash_of_war",
                    "candidate_count": len(verified_ashes),
                }
                stats["mapped_by_direct_ash"] += 1
                continue
            reason = "ambiguous_multiple_ashes"
            stats[reason] += 1
            unresolved_reasons[skill_id] = {
                "skill_entity_id": skill_id,
                "reason": reason,
                "direct_ashes": verified_ashes[:5],
            }
            continue

        # Tier 2: Unique dedicated built-in/default weapon (canonicalized across infusions)
        all_weapons = sorted(weapon_ids_by_skill.get(skill_id, ()))
        if not all_weapons:
            reason = "no_relation_candidate"
            stats[reason] += 1
            unresolved_reasons[skill_id] = {
                "skill_entity_id": skill_id,
                "reason": reason,
            }
            continue

        verified_weapons = [wid for wid in all_weapons if wid in candidates]
        if len(all_weapons) == 1:
            if not verified_weapons:
                reason = "unique_weapon_missing_image"
                stats[reason] += 1
                unresolved_reasons[skill_id] = {
                    "skill_entity_id": skill_id,
                    "reason": reason,
                    "weapon_candidates": all_weapons,
                }
                continue
            chosen_wep = verified_weapons[0]
            meta = candidates[chosen_wep]
            bindings[skill_id] = {
                "source_dataset": meta["source_dataset"],
                "source_entity_id": meta["source_entity_id"],
                "source_variant": meta["source_variant"],
                "icon_id": meta["icon_id"],
                "verification_basis": "skill_unique_weapon",
                "derived_via_entity_id": chosen_wep,
                "derived_via_kind": "weapon",
                "candidate_count": 1,
            }
            stats["mapped_by_unique_weapon"] += 1
            continue

        # Multiple distinct canonical weapons carry this skill by default.
        # Only bind if EVERY weapon has a verified image AND they all share the exact same icon.
        if len(verified_weapons) == len(all_weapons):
            wep_sigs = {_signature(candidates[wid]) for wid in verified_weapons}
            if len(wep_sigs) == 1:
                chosen_wep = verified_weapons[0]
                meta = candidates[chosen_wep]
                bindings[skill_id] = {
                    "source_dataset": meta["source_dataset"],
                    "source_entity_id": meta["source_entity_id"],
                    "source_variant": meta["source_variant"],
                    "icon_id": meta["icon_id"],
                    "verification_basis": "skill_shared_weapon_same_icon",
                    "derived_via_entity_id": chosen_wep,
                    "derived_via_kind": "weapon",
                    "candidate_count": len(verified_weapons),
                }
                stats["mapped_by_shared_weapon_same_icon"] += 1
                continue

        reason = "ambiguous_multiple_weapons"
        stats[reason] += 1
        unresolved_reasons[skill_id] = {
            "skill_entity_id": skill_id,
            "reason": reason,
            "weapon_candidates": all_weapons[:5],
        }

    return bindings, {
        "total_skills": len(set(skill_entity_ids)),
        "mapped_total": len(bindings),
        "counts": dict(sorted(stats.items())),
        "unresolved_samples": list(unresolved_reasons.values())[:25],
        "unresolved_by_skill": unresolved_reasons,
    }


def audit_armor_variants(
    *,
    source_entries: Mapping[str, Mapping[str, Any]],
    protector_param_rows: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Audit armor entries with male/female icon differences against manifest alternatives."""
    with_alternatives: list[dict[str, Any]] = []
    missing_gender_variant: list[dict[str, Any]] = []

    for row_id, row in sorted(protector_param_rows.items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0):
        eid = f"er:protector:{row_id}"
        entry = source_entries.get(eid)
        if entry is None:
            continue
        raw_m = row.get("iconIdM")
        raw_f = row.get("iconIdF")
        try:
            id_m = int(float(raw_m)) if raw_m not in (None, "") else 0
            id_f = int(float(raw_f)) if raw_f not in (None, "") else 0
        except (TypeError, ValueError):
            id_m, id_f = 0, 0
        alts = entry.get("alternatives") or ()
        if alts:
            with_alternatives.append(
                {
                    "entity_id": eid,
                    "icon_id_m": id_m,
                    "icon_id_f": id_f,
                    "alternative_labels": [str(a.get("label") or "") for a in alts if isinstance(a, Mapping)],
                }
            )
        elif id_m > 0 and id_f > 0 and id_m != id_f:
            missing_gender_variant.append(
                {
                    "entity_id": eid,
                    "icon_id_m": id_m,
                    "icon_id_f": id_f,
                }
            )

    return {
        "armor_with_alternatives_count": len(with_alternatives),
        "armor_with_alternatives": with_alternatives,
        "armor_distinct_mf_without_alternatives_count": len(missing_gender_variant),
        "armor_distinct_mf_without_alternatives": missing_gender_variant[:25],
    }


def rebind_image_manifest(
    *,
    source_manifest_path: Path,
    target_rag_build_id: str,
    target_detail_build_ids: Sequence[str],
    extra_entries: Mapping[str, Mapping[str, Any]] | None = None,
    output_manifest_path: Path,
) -> dict[str, Any]:
    """Create a metadata-rebound manifest.json pointing to new build IDs without copying WebP assets.

    `extra_entries` can supply additional verified entries (e.g. vanilla skill icon bindings)
    that reference existing WebP URLs inside the same `asset_version`.
    """
    src, _, identity = _read_manifest(source_manifest_path)
    asset_version = src["asset_version"]

    merged_entries: dict[str, Any] = dict(src["entries"])
    added = 0
    if extra_entries:
        for eid, binding in sorted(extra_entries.items()):
            if eid in merged_entries:
                continue
            if not _paired_icon(binding, asset_version):
                raise ValueError(f"extra entry {eid} references foreign asset_version or mismatched icon")
            merged_entries[eid] = {
                "thumbnail": dict(binding["thumbnail"]),
                "detail": dict(binding["detail"]),
            }
            added += 1

    rebound = {
        "schema_version": 1,
        "asset_version": asset_version,
        "rag_build_id": target_rag_build_id,
        "detail_build_ids": sorted({str(b) for b in target_detail_build_ids if b}),
        "entries": dict(sorted(merged_entries.items())),
    }
    output_manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_manifest_path.parent) as folder:
        staged = Path(folder) / "manifest.json"
        with staged.open("w", encoding="utf-8") as fh:
            json.dump(rebound, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        digest = manifest_sha256(staged)
        if identity != _manifest_identity(source_manifest_path):
            raise ValueError("source image manifest changed during rebind")
        staged.replace(output_manifest_path)
    return {
        "output_manifest_path": output_manifest_path.as_posix(),
        "asset_version": asset_version,
        "rag_build_id": target_rag_build_id,
        "detail_build_ids": rebound["detail_build_ids"],
        "source_entry_count": len(src["entries"]),
        "added_entry_count": added,
        "total_entry_count": len(rebound["entries"]),
        "manifest_sha256": digest,
    }


def build_cross_dataset_image_mapping(
    *,
    target_dataset: str,
    target_release: str,
    target_rag_build_id: str,
    target_detail_build_ids: Sequence[str],
    source_manifest_path: Path,
    source_dataset: str = "eldenring",
    target_entities: Iterable[Mapping[str, Any]],
    identity_relations: Mapping[str, tuple[str, str | None]] | None = None,
    target_icon_ids: Mapping[str, int] | None = None,
    source_icon_ids: Mapping[str, int] | None = None,
    native_entity_ids: Iterable[str] = (),
    verified_alternatives_by_entity: Mapping[str, Sequence[str]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build a controlled, version-bound cross-dataset image permission mapping manifest.

    Rules enforced:
    1. Native mod-owned icons (`native_entity_ids`) take precedence and are NOT mapped here.
    2. `replaced` / `added` / `removed` entities are NEVER mapped to vanilla icons.
    3. Both an approved same-entity decision and matching positive icon IDs are required.
    4. Unverified `alternatives` from the source manifest are NOT inherited unless
       explicitly listed in `verified_alternatives_by_entity`.
    """
    src, src_sha, identity = _read_manifest(source_manifest_path)
    src_version = src["asset_version"]
    src_entries: Mapping[str, Any] = src["entries"]
    native_set = set(native_entity_ids)

    entries: dict[str, dict[str, Any]] = {}
    stats: Counter[str] = Counter()

    for ent in sorted(target_entities, key=lambda e: str(e["entity_id"])):
        eid = str(ent["entity_id"])
        if eid in native_set:
            stats["skipped_native_icon_owned"] += 1
            continue

        decision = (identity_relations or {}).get(eid)
        if not decision:
            stats["skipped_no_identity_decision"] += 1
            continue
        relation, src_eid = decision
        if relation != "same_entity" or not src_eid:
            stats[f"blocked_relation:{relation}"] += 1
            continue
        if src_eid not in src_entries:
            stats["skipped_missing_in_source_manifest"] += 1
            continue
        t_icon = (target_icon_ids or {}).get(eid)
        s_icon = (source_icon_ids or {}).get(src_eid)
        if type(t_icon) is not int or type(s_icon) is not int or min(t_icon, s_icon) < 1:
            stats["skipped_missing_icon_id"] += 1
            continue
        if t_icon != s_icon:
            stats["blocked_icon_id_changed"] += 1
            continue
        if _paired_icon(src_entries[src_eid], src_version) != s_icon:
            stats["blocked_source_icon_mismatch"] += 1
            continue

        record: dict[str, Any] = {
            "source_dataset": source_dataset,
            "source_entity_id": src_eid,
            "source_variant": None,
            "icon_id": t_icon,
            "verification_basis": "same_entity_verified_icon_id_match",
        }
        if verified_alternatives_by_entity and eid in verified_alternatives_by_entity:
            src_alts = {
                str(a.get("label"))
                for a in (src_entries[src_eid].get("alternatives") or ())
                if isinstance(a, Mapping) and a.get("label")
            }
            approved_alts = [lbl for lbl in verified_alternatives_by_entity[eid] if lbl in src_alts]
            if approved_alts:
                record["source_alternatives"] = approved_alts
        entries[eid] = record
        stats["mapped_entries"] += 1

    mapping_manifest = {
        "schema_version": IMAGE_MAPPING_SCHEMA_VERSION,
        "rules_version": IMAGE_MAPPING_RULES_VERSION,
        "target_dataset": target_dataset,
        "target_release": target_release,
        "target_rag_build_id": target_rag_build_id,
        "target_detail_build_ids": sorted({str(b) for b in target_detail_build_ids if b}),
        "source_dataset": source_dataset,
        "source_asset_version": src_version,
        "source_manifest_sha256": src_sha,
        "entries": dict(sorted(entries.items())),
    }
    if identity != _manifest_identity(source_manifest_path):
        raise ValueError("source image manifest changed during mapping")
    return mapping_manifest, {
        "target_dataset": target_dataset,
        "mapped_total": len(entries),
        "counts": dict(sorted(stats.items())),
    }

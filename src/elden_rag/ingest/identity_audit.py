"""Repeatable cross-dataset identity audit table and variant alignment."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal

from elden_rag.domain.dataset import Release
from elden_rag.ingest.review_input import active_review, placeholder

IdentityRelation = Literal["same_entity", "replaced", "added", "removed", "unresolved"]
ReviewStatus = Literal["approved", "pending", "rejected"]

VALID_IDENTITY_RELATIONS: frozenset[str] = frozenset(
    {"same_entity", "replaced", "added", "removed", "unresolved"}
)


@dataclass(frozen=True)
class IdentityDecision:
    dataset: str
    release: str
    mode: str
    entity_id: str
    variant_key: str
    base_id: str | None
    relation: IdentityRelation
    evidence: tuple[str, ...]
    review_status: ReviewStatus

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["evidence"] = list(self.evidence)
        return data


def _review_baseline(review: Mapping[str, Any], dataset: str, release: str, mode: str) -> Release | None:
    if not active_review(review) or review.get("mode", mode) != mode:
        raise ValueError("inactive identity review or wrong mode")
    if "target_release" in review:
        owner = Release.model_validate(review["target_release"])
        if (owner.dataset, owner.release) != (dataset, release):
            raise ValueError("identity review belongs to another target release")
    if "base_release" not in review:
        return None
    base = Release.model_validate(review["base_release"])
    if base.dataset != "eldenring":
        raise ValueError("expected a vanilla identity baseline")
    return base


def build_identity_decisions(
    *,
    dataset: str,
    release: str,
    mode: str,
    vanilla_entities: Iterable[Mapping[str, Any]],
    mod_entities: Iterable[Mapping[str, Any]],
    review: Mapping[str, Any],
    mod_variants: Sequence[tuple[str, str]] = (),
    vanilla_variants: Iterable[tuple[str, str]] = (),
) -> list[IdentityDecision]:
    """Build deterministic identity decisions for primary entries, variants, and tombstones.

    Primary identity equality never proves all child upgrade/affinity rows match;
    variants lacking an exact same-granularity baseline remain `unresolved`.
    """
    base = _review_baseline(review, dataset, release, mode)
    raw_check = f"vanilla_{base.release}_raw_check" if base else None
    vanilla_ids = {str(e["entity_id"]) for e in vanilla_entities}
    vanilla_var_set = {(str(eid), str(vkey)) for eid, vkey in vanilla_variants}
    review_entities: Mapping[str, Mapping[str, Any]] = review.get("entities") or {}

    decisions: list[IdentityDecision] = []
    primary_by_id: dict[str, IdentityDecision] = {}

    # 1. Explicit removed tombstones
    for tomb in review.get("removed_tombstones") or ():
        tomb_id = str(tomb["tombstone_id"])
        orig_id = str(tomb["original_entity_id"])
        if tomb_id in primary_by_id:
            raise ValueError("duplicate primary identity")
        reason = tomb.get("reason")
        reason = reason.strip() if isinstance(reason, str) else ""
        removed = bool(reason and not placeholder(reason) and orig_id in vanilla_ids and active_review(tomb))
        decisions.append(
            IdentityDecision(
                dataset=dataset,
                release=release,
                mode=mode,
                entity_id=tomb_id,
                variant_key="primary",
                base_id=orig_id if removed else None,
                relation="removed" if removed else "unresolved",
                evidence=(f"review:tombstone:{reason}",),
                review_status="approved" if removed else "pending",
            )
        )
        primary_by_id[tomb_id] = decisions[-1]

    # 2. Live Mod entities
    for ent in sorted(mod_entities, key=lambda row: str(row["entity_id"])):
        eid = str(ent["entity_id"])
        if eid in primary_by_id:
            raise ValueError("duplicate primary identity")
        rmeta = review_entities.get(eid) or {}
        m_status = str(rmeta.get("mapping_status") or "unknown")
        d_status = str(rmeta.get("diff_status") or "unknown")
        orig_id = rmeta.get("original_entity_id")
        orig_str = str(orig_id) if orig_id else None
        replaced_id = rmeta.get("replacement_of")
        replaced_str = str(replaced_id) if replaced_id else None

        ev: list[str] = [f"review:mapping={m_status}", f"review:diff={d_status}"]
        if rmeta.get("reason"):
            ev.append(f"review:reason={rmeta['reason']}")

        relation: IdentityRelation = "unresolved"
        base_id: str | None = None
        r_status: ReviewStatus = "pending"

        dimensions = rmeta.get("compared_dimensions")
        checks = dimensions if isinstance(dimensions, (tuple, list)) else ()
        reused = "reused_id_review" in checks
        unused_slot = "vanilla_placeholder_audit" in checks
        if not active_review(rmeta):
            ev.append("review:inactive")
        elif m_status == "new" and d_status == "added":
            # The THT adapter distinguishes a reviewed replacement from a new
            # entry occupying a previously unused slot. A shared ID proves neither.
            target = replaced_str or (eid if reused else None)
            if any(isinstance(check, str) and check.startswith("vanilla_")
                   and check.endswith(("_raw_check", "_raw_presence_check")) and check != raw_check
                   for check in checks):
                ev.append("review:conflicting_baseline_check")
            elif (target in vanilla_ids and orig_str in (None, target) and not unused_slot
                    and (not reused or target == eid)):
                relation, base_id = "replaced", target
                ev.append("review:reused_id_review" if reused else "review:replacement_of")
                r_status = "approved"
            elif target is None and orig_str is None and (eid not in vanilla_ids or unused_slot):
                relation = "added"
                if unused_slot:
                    ev.append("review:vanilla_placeholder_audit")
                    r_status = "approved"
                elif raw_check and raw_check in checks:
                    ev.append(f"review:{raw_check}")
                    r_status = "approved"
                elif rmeta.get("reviewed") is True or rmeta.get("review_status") == "approved":
                    r_status = "approved"
                else:
                    ev.append("review:missing_baseline_absence_check")
        elif (m_status == "matched" and orig_str in vanilla_ids and d_status != "added"
              and not (replaced_str or reused or unused_slot)):
            relation = "same_entity"
            base_id = orig_str
            r_status = "approved" if d_status in ("unchanged", "modified") else "pending"
        elif orig_str in vanilla_ids:
            base_id = orig_str

        decisions.append(
            IdentityDecision(
                dataset=dataset,
                release=release,
                mode=mode,
                entity_id=eid,
                variant_key="primary",
                base_id=base_id,
                relation=relation,
                evidence=tuple(ev),
                review_status=r_status,
            )
        )
        primary_by_id[eid] = decisions[-1]

    # 3. Equipment / spirit-ash variants (affinity + upgrade level)
    for eid, vkey in sorted({(str(e), str(v)) for e, v in mod_variants}):
        if vkey == "primary":
            raise ValueError("reserved identity variant key")
        primary = primary_by_id.get(eid)
        p_rel = primary.relation if primary and primary.review_status == "approved" else "unresolved"
        p_base = primary.base_id if primary else None
        if p_rel == "same_entity" and p_base and (p_base, vkey) in vanilla_var_set:
            decisions.append(
                IdentityDecision(
                    dataset=dataset,
                    release=release,
                    mode=mode,
                    entity_id=eid,
                    variant_key=vkey,
                    base_id=p_base,
                    relation="same_entity",
                    evidence=(f"variant:matched_baseline:{p_base}:{vkey}",),
                    review_status="approved",
                )
            )
        elif p_rel == "added" or (p_rel == "replaced" and (p_base, vkey) in vanilla_var_set):
            decisions.append(
                IdentityDecision(
                    dataset=dataset,
                    release=release,
                    mode=mode,
                    entity_id=eid,
                    variant_key=vkey,
                    base_id=p_base,
                    relation=p_rel,
                    evidence=(f"variant:inherits_primary_{p_rel}",),
                    review_status="approved",
                )
            )
        else:
            decisions.append(
                IdentityDecision(
                    dataset=dataset,
                    release=release,
                    mode=mode,
                    entity_id=eid,
                    variant_key=vkey,
                    base_id=p_base,
                    relation="unresolved",
                    evidence=(f"variant:missing_same_granularity_baseline:{vkey}",),
                    review_status="pending",
                )
            )

    return decisions


def summarize_identity_decisions(decisions: Sequence[IdentityDecision]) -> dict[str, Any]:
    primary = [d for d in decisions if d.variant_key == "primary"]
    variants = [d for d in decisions if d.variant_key != "primary"]
    return {
        "total": len(decisions),
        "primary_total": len(primary),
        "variant_total": len(variants),
        "primary_by_relation": dict(sorted(Counter(d.relation for d in primary).items())),
        "variant_by_relation": dict(sorted(Counter(d.relation for d in variants).items())),
        "by_review_status": dict(sorted(Counter(d.review_status for d in decisions).items())),
    }


def write_identity_table(path: Path, decisions: Sequence[IdentityDecision]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as stage:
        temporary = Path(stage) / path.name
        with temporary.open("x", encoding="utf-8", newline="\n") as fh:
            for decision in decisions:
                fh.write(json.dumps(decision.to_dict(), ensure_ascii=False, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        temporary.replace(path)
    return path

"""Repeatable cross-dataset identity audit table and variant alignment."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any, Literal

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
    vanilla_by_id = {str(e["entity_id"]): dict(e) for e in vanilla_entities}
    vanilla_var_set = {(str(eid), str(vkey)) for eid, vkey in vanilla_variants}
    review_entities: Mapping[str, Mapping[str, Any]] = review.get("entities") or {}

    decisions: list[IdentityDecision] = []
    primary_relation_by_id: dict[str, tuple[IdentityRelation, str | None]] = {}

    # 1. Explicit removed tombstones
    for tomb in review.get("removed_tombstones") or ():
        tomb_id = str(tomb["tombstone_id"])
        orig_id = str(tomb["original_entity_id"])
        reason = str(tomb.get("reason") or "reviewed_removed_tombstone")
        decisions.append(
            IdentityDecision(
                dataset=dataset,
                release=release,
                mode=mode,
                entity_id=tomb_id,
                variant_key="primary",
                base_id=orig_id,
                relation="removed",
                evidence=(f"review:tombstone:{reason}",),
                review_status="approved",
            )
        )

    # 2. Live Mod entities
    for ent in sorted(mod_entities, key=lambda row: str(row["entity_id"])):
        eid = str(ent["entity_id"])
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

        relation: IdentityRelation
        base_id: str | None = None
        r_status: ReviewStatus = "pending"

        if replaced_str or (
            m_status == "new"
            and (
                (orig_str and orig_str in vanilla_by_id)
                or (eid in vanilla_by_id and str(rmeta.get("reason") or "").lower().find("replac") >= 0)
            )
        ):
            relation = "replaced"
            base_id = replaced_str or orig_str or (eid if eid in vanilla_by_id else None)
            r_status = "approved"
        elif m_status == "new" or d_status == "added":
            if eid in vanilla_by_id:
                # Reused vanilla ID marked as new/added -> explicit replacement
                relation = "replaced"
                base_id = eid
                ev.append("id_reused_from_vanilla_as_new")
                r_status = "approved"
            else:
                relation = "added"
                base_id = None
                r_status = "approved"
        elif m_status == "matched" and orig_str and orig_str in vanilla_by_id:
            relation = "same_entity"
            base_id = orig_str
            r_status = "approved" if d_status in ("unchanged", "modified") else "pending"
        else:
            relation = "unresolved"
            base_id = orig_str if (orig_str and orig_str in vanilla_by_id) else None
            r_status = "pending"

        primary_relation_by_id[eid] = (relation, base_id)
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

    # 3. Equipment / spirit-ash variants (affinity + upgrade level)
    for eid, vkey in sorted({(str(e), str(v)) for e, v in mod_variants}):
        p_rel, p_base = primary_relation_by_id.get(eid, ("unresolved", None))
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
        elif p_rel in ("added", "replaced"):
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
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for decision in decisions:
            fh.write(json.dumps(decision.to_dict(), ensure_ascii=False, sort_keys=True) + "\n")
    return path

"""Versioned private mechanic declaration schema, loader, and validator.

Implements the Batch E contract:
- Every published mechanic declaration MUST carry verifiable provenance
  (non-empty ``source_refs`` and ``evidence_level != 'pending'``), guaranteeing
  100% evidence completeness for published declarations.
- Unverified candidates MUST remain ``status='pending_verification'`` with an
  explicit ``verification_gap`` explaining what source/parser is missing.
- Out-of-scope entries (e.g. Randomizer-only tutorial tables) are explicitly
  recorded as ``status='excluded'`` with an ``exclusion_reason``.
- Omnipotent grace merchant is represented exclusively as a mechanic entry,
  never as per-item acquisition routes.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from elden_rag.domain.entry_detail import (
    DatasetDiffData,
    DatasetDiffSection,
    DetailContext,
    DetailSourceRef,
    MechanicData,
    MechanicRelatedEntity,
    MechanicRuleItem,
    MechanicSection,
    MechanicThresholdRow,
)
from elden_rag.ingest.review_input import load_review_json

MECHANIC_DECLARATION_SCHEMA_VERSION = 1

MechanicStatus = Literal["published", "pending_verification", "excluded"]
MechanicEvidenceLevel = Literal["game_param", "game_text", "author_manual", "pending"]
MechanicModDiffStatus = Literal["added", "modified", "unchanged"]


def _integer_version(value: Any) -> int:
    if type(value) is not int:
        raise ValueError("expected an integer schema version")
    return value


_SchemaVersion = Annotated[Literal[1], BeforeValidator(_integer_version)]


class MechanicSourceRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: str = Field(min_length=1)
    kind: Literal["fact", "opinion"] = "fact"
    locator: str = Field(min_length=1)
    revision: str = Field(min_length=1)
    source_digest: str | None = None
    page_or_table: str | None = None
    captured_at: date | None = None
    game_version: str | None = None
    license: str = "专有游戏与 Mod 内容（本地只读声明）"
    usage_restrictions: str = "local-full"
    url: str | None = None


class MechanicRuleDecl(MechanicRuleItem):
    """Keep each effect and its exceptions attached to the original trigger."""


class MechanicThresholdDecl(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str = Field(min_length=1)
    range_display: str = Field(min_length=1)
    value_display: str | None = None
    note: str | None = None


class MechanicRelatedDecl(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    name_zh: str | None = None
    name_en: str | None = None
    role: str | None = None


class MechanicDeclaration(BaseModel):
    """Strict versioned schema for one game/Mod mechanic entry."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: _SchemaVersion = MECHANIC_DECLARATION_SCHEMA_VERSION
    mechanic_id: str = Field(pattern=r"^er:mechanic:[a-z0-9][a-z0-9._:-]*$")
    dataset_id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,47}$")
    release: str = Field(min_length=1)
    mode: str = Field(default="standard", min_length=1)
    status: MechanicStatus
    subcategory: str = Field(default="system_mechanic", min_length=1)
    is_dlc: bool | None = None
    name_zh: str = Field(min_length=1)
    name_en: str | None = None
    aliases: tuple[str, ...] = ()
    summary_zh: str = Field(min_length=1)
    summary_en: str | None = None
    applies_to: tuple[str, ...] = ()
    rules: tuple[MechanicRuleDecl, ...] = ()
    thresholds: tuple[MechanicThresholdDecl, ...] = ()
    limitations: tuple[str, ...] = ()
    vanilla_comparison: str | None = None
    global_impacts: tuple[str, ...] = ()
    related_entities: tuple[MechanicRelatedDecl, ...] = ()
    evidence_level: MechanicEvidenceLevel
    mod_diff_status: MechanicModDiffStatus | None = None
    source_refs: tuple[MechanicSourceRef, ...] = ()
    verification_gap: str | None = None
    exclusion_reason: str | None = None
    tutorial_table_refs: tuple[str, ...] = ()

    @model_validator(mode="after")
    def enforce_evidence_boundaries(self) -> "MechanicDeclaration":
        if self.dataset_id == "eldenring" and self.mod_diff_status is not None:
            raise ValueError(
                f"vanilla mechanic {self.mechanic_id} cannot declare mod_diff_status={self.mod_diff_status!r}"
            )
        if self.status == "published":
            if not self.source_refs:
                raise ValueError(
                    f"published mechanic {self.mechanic_id} requires non-empty source_refs"
                )
            if any(not value.strip() for ref in self.source_refs
                   for value in (ref.source_id, ref.locator, ref.revision)):
                raise ValueError("published mechanic has blank source evidence")
            if self.evidence_level == "pending":
                raise ValueError(
                    f"published mechanic {self.mechanic_id} cannot have evidence_level='pending'"
                )
            if not self.rules and not self.thresholds:
                raise ValueError(
                    f"published mechanic {self.mechanic_id} must declare at least one rule or threshold"
                )
        elif self.status == "pending_verification":
            if not self.verification_gap or not self.verification_gap.strip():
                raise ValueError(
                    f"pending_verification mechanic {self.mechanic_id} requires verification_gap"
                )
        elif self.status == "excluded":
            if not self.exclusion_reason or not self.exclusion_reason.strip():
                raise ValueError(
                    f"excluded mechanic {self.mechanic_id} requires exclusion_reason"
                )
        return self


def _records(data: bytes) -> Iterator[Any]:
    raw = data.decode("utf-8").strip()
    if raw.startswith("["):
        yield from load_review_json(raw)
    else:
        for line in raw.splitlines():
            if line.strip():
                yield load_review_json(line)


def load_mechanic_declarations(path: Path) -> list[MechanicDeclaration]:
    """Load and strictly validate JSONL or JSON array mechanic declarations."""
    return parse_mechanic_declarations(path.read_bytes())


def parse_mechanic_declarations(data: bytes) -> list[MechanicDeclaration]:
    declarations: list[MechanicDeclaration] = []
    seen_keys: set[tuple[str, str]] = set()
    for item in _records(data):
        decl = MechanicDeclaration.model_validate(item)
        key = (decl.dataset_id, decl.mechanic_id)
        if key in seen_keys:
            raise ValueError(f"duplicate mechanic declaration: {key}")
        seen_keys.add(key)
        declarations.append(decl)
    return declarations


def summarize_mechanic_declarations(
    declarations: list[MechanicDeclaration],
) -> dict[str, Any]:
    """Compute publication and evidence-completeness metrics."""
    status_counts = Counter(d.status for d in declarations)
    published = [d for d in declarations if d.status == "published"]
    published_with_evidence = [
        d for d in published if d.source_refs and d.evidence_level != "pending"
    ]
    completeness = (
        len(published_with_evidence) / len(published) if published else 1.0
    )
    by_dataset: dict[str, dict[str, int]] = {}
    for d in declarations:
        bucket = by_dataset.setdefault(
            d.dataset_id, {"published": 0, "pending_verification": 0, "excluded": 0, "candidate_total": 0}
        )
        bucket[d.status] += 1
        bucket["candidate_total"] += 1
    return {
        "schema_version": MECHANIC_DECLARATION_SCHEMA_VERSION,
        "candidate_total": len(declarations),
        "published_count": status_counts["published"],
        "pending_verification_count": status_counts["pending_verification"],
        "excluded_count": status_counts["excluded"],
        "published_evidence_completeness": completeness,
        "by_dataset": by_dataset,
    }


def declaration_to_entity_and_enrichment(
    decl: MechanicDeclaration,
) -> tuple[dict[str, Any], MechanicSection]:
    """Project a published MechanicDeclaration into an entity row and MechanicSection.

    Only ``status == 'published'`` declarations may be projected to runtime records.
    """
    if decl.status != "published":
        raise ValueError(
            f"cannot project non-published mechanic {decl.mechanic_id} (status={decl.status})"
        )
    detail_sources = tuple(
        DetailSourceRef(
            source_id=src.source_id,
            kind=src.kind,
            revision=src.revision,
            captured_at=src.captured_at,
            game_version=src.game_version or decl.release,
            license=src.license,
            usage_restrictions=src.usage_restrictions,
            url=src.url,
        )
        for src in decl.source_refs
    )
    entity_row: dict[str, Any] = {
        "schema_version": 1,
        "entity_id": decl.mechanic_id,
        "game_id": None,
        "entity_type": "mechanic",
        "subcategory": decl.subcategory,
        "name_zh": decl.name_zh,
        "name_en": decl.name_en,
        "aliases": list(decl.aliases),
        "identity_id": None,
        "form_id": None,
        "identity_primary": True,
        "is_dlc": decl.is_dlc,
        "description": decl.summary_zh,
        "verification_status": "verified_source_record_identity",
        "source_refs": [src.model_dump(mode="json") for src in detail_sources],
    }
    section = MechanicSection(
        availability="available",
        context=DetailContext(game_version=decl.release, context="shared"),
        data=MechanicData(
            dataset_id=decl.dataset_id,
            mode=decl.mode,
            summary=decl.summary_zh,
            applies_to=decl.applies_to,
            rules=decl.rules,
            thresholds=tuple(
                MechanicThresholdRow(
                    label=t.label,
                    range_display=t.range_display,
                    value_display=t.value_display,
                    note=t.note,
                )
                for t in decl.thresholds
            ),
            limitations=decl.limitations,
            vanilla_comparison=decl.vanilla_comparison,
            global_impacts=decl.global_impacts,
            related_entities=tuple(
                MechanicRelatedEntity(
                    entity_id=rel.entity_id,
                    name_zh=rel.name_zh,
                    name_en=rel.name_en,
                    role=rel.role,
                )
                for rel in decl.related_entities
            ),
            evidence_level=decl.evidence_level,
        ),
        source_refs=detail_sources,
    )
    return entity_row, section


TutorialClaimReviewStatus = Literal["approved", "pending_review", "disputed", "excluded"]


class TutorialClaim(BaseModel):
    """Atomic versioned tutorial/manual claim aligned with CATALOG-REPAIR Batch E schema."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: _SchemaVersion = MECHANIC_DECLARATION_SCHEMA_VERSION
    claim_id: str = Field(min_length=1)
    dataset: str = Field(pattern=r"^[a-z][a-z0-9-]{0,47}$")
    release: str = Field(min_length=1)
    mode: str = Field(min_length=1)
    subject: str = Field(min_length=1)
    predicate: str = Field(min_length=1)
    value: str = Field(min_length=1)
    locale: str = Field(default="zh-CN", min_length=2)
    source_digest: str = Field(min_length=16)
    page_or_table: str = Field(min_length=1)
    review_status: TutorialClaimReviewStatus
    conditions: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    related_entity_ids: tuple[str, ...] = ()
    replaces: str | None = None
    param_corroboration: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def require_approved_evidence(self) -> "TutorialClaim":
        if self.review_status == "approved" and any(
            not value.strip() for value in (self.claim_id, self.page_or_table, self.value, self.source_digest)
        ):
            raise ValueError("approved tutorial claim has blank evidence")
        return self


def load_tutorial_claims(path: Path) -> list[TutorialClaim]:
    """Load and strictly validate atomic tutorial claims from JSONL or JSON array."""
    return parse_tutorial_claims(path.read_bytes())


def parse_tutorial_claims(data: bytes) -> list[TutorialClaim]:
    claims: list[TutorialClaim] = []
    seen_ids: set[str] = set()
    for item in _records(data):
        claim = TutorialClaim.model_validate(item)
        if claim.claim_id in seen_ids:
            raise ValueError(f"duplicate tutorial claim_id: {claim.claim_id}")
        seen_ids.add(claim.claim_id)
        claims.append(claim)
    return claims


def summarize_tutorial_claims(claims: list[TutorialClaim]) -> dict[str, Any]:
    """Summarize review statuses and predicate coverage for atomic tutorial claims."""
    by_status = Counter(c.review_status for c in claims)
    by_predicate = Counter(c.predicate for c in claims)
    approved = [c for c in claims if c.review_status == "approved"]
    approved_evidenced = [c for c in approved if c.source_digest and c.page_or_table]
    return {
        "schema_version": MECHANIC_DECLARATION_SCHEMA_VERSION,
        "total_claims": len(claims),
        "by_status": dict(sorted(by_status.items())),
        "by_predicate": dict(sorted(by_predicate.items())),
        "approved_evidence_completeness": (len(approved_evidenced) / len(approved)) if approved else 1.0,
    }


def build_mechanic_search_text(decl: MechanicDeclaration) -> str:
    """Build rich, searchable plain text for a published MechanicDeclaration chunk."""
    lines: list[str] = [decl.name_zh]
    if decl.name_en and decl.name_en != decl.name_zh:
        lines.append(decl.name_en)
    if decl.aliases:
        lines.append("别名：" + "、".join(decl.aliases))
    lines.append(decl.summary_zh)
    if decl.applies_to:
        lines.append("适用范围：" + "、".join(decl.applies_to))
    for rule in decl.rules:
        parts = [rule.title]
        if rule.trigger:
            parts.append(f"触发：{rule.trigger}")
        parts.append(rule.description)
        if rule.effect:
            parts.append(f"效果：{rule.effect}")
        parts.extend(f"例外：{exception}" for exception in rule.exceptions)
        lines.append("；".join(parts))
    for th in decl.thresholds[:24]:
        bits = [th.label, th.range_display]
        if th.value_display:
            bits.append(th.value_display)
        if th.note:
            bits.append(th.note)
        lines.append(" · ".join(bits))
    if decl.limitations:
        lines.append("限制与例外：" + "；".join(decl.limitations))
    if decl.vanilla_comparison:
        lines.append("原版对比：" + decl.vanilla_comparison)
    return "\n".join(line for line in lines if line.strip())


def declaration_to_dataset_diff_section(
    decl: MechanicDeclaration,
) -> dict[str, Any] | None:
    """Build an explicit, Pydantic-validated dataset_diff enrichment for a Mod mechanic.

    Returns None for vanilla declarations or Mod declarations without an explicit
    verified ``mod_diff_status`` (never defaults unknown statuses to ``added``).
    """
    if decl.status != "published" or decl.dataset_id == "eldenring" or decl.mod_diff_status is None:
        return None
    detail_sources = tuple(
        DetailSourceRef(
            source_id=src.source_id,
            kind=src.kind,
            revision=src.revision,
            captured_at=src.captured_at,
            game_version=src.game_version or decl.release,
            license=src.license,
            usage_restrictions=src.usage_restrictions,
            url=src.url,
        )
        for src in decl.source_refs
    )
    summary = (decl.vanilla_comparison or "").strip() or (
        "Mod 新增机制（经实证来源确认）"
        if decl.mod_diff_status == "added"
        else ("Mod 修改了原版基础规则（经实证来源确认）" if decl.mod_diff_status == "modified" else "与原版机制一致")
    )
    section = DatasetDiffSection(
        availability="available",
        context=DetailContext(game_version=decl.release, context="shared"),
        data=DatasetDiffData(
            dataset_id=decl.dataset_id,
            paired_dataset_id="eldenring",
            status=decl.mod_diff_status,
            paired_entity_id=None,
            paired_name_zh=None,
            paired_name_en=None,
            compared_dimensions=("mechanic_declaration",),
            diff_items=(),
            coverage_note=summary,
        ),
        source_refs=detail_sources,
    )
    return section.model_dump(mode="json")


def load_published_mechanics_for_dataset(
    path: Path,
    *,
    dataset_id: str,
    release: str,
    mode: str = "standard",
) -> list[MechanicDeclaration]:
    """Load strictly validated published mechanics scoped to one dataset/release/mode."""
    out: list[MechanicDeclaration] = []
    for decl in load_mechanic_declarations(path):
        if decl.status != "published":
            continue
        if decl.dataset_id != dataset_id or decl.mode != mode:
            continue
        if decl.release != release:
            continue
        out.append(decl)
    return out


__all__ = [
    "MECHANIC_DECLARATION_SCHEMA_VERSION",
    "MechanicDeclaration",
    "MechanicEvidenceLevel",
    "MechanicModDiffStatus",
    "MechanicRelatedDecl",
    "MechanicRuleDecl",
    "MechanicSourceRef",
    "MechanicStatus",
    "MechanicThresholdDecl",
    "TutorialClaim",
    "TutorialClaimReviewStatus",
    "build_mechanic_search_text",
    "declaration_to_dataset_diff_section",
    "declaration_to_entity_and_enrichment",
    "load_mechanic_declarations",
    "parse_mechanic_declarations",
    "parse_tutorial_claims",
    "load_published_mechanics_for_dataset",
    "load_tutorial_claims",
    "summarize_mechanic_declarations",
    "summarize_tutorial_claims",
]

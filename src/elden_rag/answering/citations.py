"""Deterministic citation existence and support-boundary auditing.

The model is not trusted to decide whether its own citations are valid.  This
module checks the provider output against the exact ``EvidenceBundle`` that
was sent to it.  The default rules are deliberately structural: evidence
strength, conflict membership and source presence are facts the program can
prove.  ``strict_text_support`` adds a conservative lexical rule for offline
fixtures and review tooling; it is not presented as semantic entailment.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import hashlib
import json
import math
import re
import unicodedata
from typing import Any, Literal

from elden_rag.domain.answer import (
    AnswerResponse,
    Evidence,
    EvidenceBundle,
    ProviderOutput,
)


CITATION_AUDIT_VERSION = "p3-citation-audit-v1"
CitationAuditStatus = Literal["passed", "failed", "skipped"]
ClaimAuditStatus = Literal["supported", "qualified", "uncertain", "failed"]


@dataclass(frozen=True, slots=True)
class CitationAuditPolicy:
    """Review rules that can be tightened for a frozen answer fixture.

    ``required_evidence_ids`` and ``forbidden_evidence_ids`` are intended for
    human-authored golden cases.  They are never inferred from provider text.
    """

    required_evidence_ids: tuple[str, ...] = ()
    forbidden_evidence_ids: tuple[str, ...] = ()
    strict_text_support: bool = False
    require_direct_for_supported: bool = True
    require_all_conflict_variants: bool = True

    def __post_init__(self) -> None:
        required = tuple(dict.fromkeys(str(item).strip() for item in self.required_evidence_ids if str(item).strip()))
        forbidden = tuple(dict.fromkeys(str(item).strip() for item in self.forbidden_evidence_ids if str(item).strip()))
        if set(required) & set(forbidden):
            raise ValueError("required and forbidden evidence IDs must be disjoint")
        if type(self.strict_text_support) is not bool:
            raise TypeError("strict_text_support must be boolean")
        if type(self.require_direct_for_supported) is not bool:
            raise TypeError("require_direct_for_supported must be boolean")
        if type(self.require_all_conflict_variants) is not bool:
            raise TypeError("require_all_conflict_variants must be boolean")
        object.__setattr__(self, "required_evidence_ids", required)
        object.__setattr__(self, "forbidden_evidence_ids", forbidden)

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any] | None) -> "CitationAuditPolicy":
        if value is None:
            return cls()
        allowed = {
            "required_evidence_ids",
            "forbidden_evidence_ids",
            "strict_text_support",
            "require_direct_for_supported",
            "require_all_conflict_variants",
        }
        unknown = set(value) - allowed
        if unknown:
            raise ValueError(f"unknown citation audit option(s): {', '.join(sorted(unknown))}")
        return cls(**{key: value[key] for key in allowed if key in value})

    def as_dict(self) -> dict[str, Any]:
        return {
            "required_evidence_ids": list(self.required_evidence_ids),
            "forbidden_evidence_ids": list(self.forbidden_evidence_ids),
            "strict_text_support": self.strict_text_support,
            "require_direct_for_supported": self.require_direct_for_supported,
            "require_all_conflict_variants": self.require_all_conflict_variants,
        }


@dataclass(frozen=True, slots=True)
class ClaimCitationAudit:
    """Safe per-claim citation diagnostics; claim text is intentionally absent."""

    claim_id: str
    claim_confidence: str
    evidence_ids: tuple[str, ...]
    valid_evidence_ids: tuple[str, ...]
    unknown_evidence_ids: tuple[str, ...]
    conflict_group_ids: tuple[str, ...]
    status: ClaimAuditStatus
    reason_codes: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return self.status != "failed"

    @property
    def support_status(self) -> str:
        return self.status

    def as_dict(self) -> dict[str, Any]:
        return {
            "claim_id": self.claim_id,
            "claim_confidence": self.claim_confidence,
            "evidence_ids": list(self.evidence_ids),
            "valid_evidence_ids": list(self.valid_evidence_ids),
            "unknown_evidence_ids": list(self.unknown_evidence_ids),
            "conflict_group_ids": list(self.conflict_group_ids),
            "status": self.status,
            "passed": self.passed,
            "reason_codes": list(self.reason_codes),
        }


@dataclass(frozen=True, slots=True)
class CitationAuditResult:
    """Result of auditing one parsed provider output against one Bundle."""

    version: str
    status: CitationAuditStatus
    passed: bool
    claim_count: int
    claims_with_citations: int
    valid_claim_count: int
    unsupported_claim_count: int
    citation_coverage: float | None
    bundle_evidence_ids: tuple[str, ...]
    cited_evidence_ids: tuple[str, ...]
    unknown_evidence_ids: tuple[str, ...]
    missing_citation_claim_ids: tuple[str, ...]
    forbidden_evidence_ids: tuple[str, ...]
    required_evidence_ids: tuple[str, ...]
    missing_required_evidence_ids: tuple[str, ...]
    failure_codes: tuple[str, ...]
    claims: tuple[ClaimCitationAudit, ...] = ()
    review_required: bool = False

    @property
    def coverage(self) -> float | None:
        return self.citation_coverage

    @property
    def answer_citation_coverage(self) -> float | None:
        return self.citation_coverage

    @property
    def error_category(self) -> str:
        if "unknown_evidence_id" in self.failure_codes or "forbidden_evidence_id" in self.failure_codes:
            return "forged_citation"
        if "missing_citation" in self.failure_codes or "required_evidence_missing" in self.failure_codes:
            return "citation_missing"
        return "citation_unsupported"

    @property
    def error_message(self) -> str:
        messages = {
            "forged_citation": "answer provider referenced evidence outside the supplied bundle",
            "citation_missing": "answer provider returned a claim without the required evidence binding",
            "citation_unsupported": "answer provider returned a claim not supported by the supplied evidence",
        }
        return messages[self.error_category]

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "status": self.status,
            "passed": self.passed,
            "claim_count": self.claim_count,
            "claims_with_citations": self.claims_with_citations,
            "valid_claim_count": self.valid_claim_count,
            "unsupported_claim_count": self.unsupported_claim_count,
            "citation_coverage": self.citation_coverage,
            "bundle_evidence_ids": list(self.bundle_evidence_ids),
            "cited_evidence_ids": list(self.cited_evidence_ids),
            "unknown_evidence_ids": list(self.unknown_evidence_ids),
            "missing_citation_claim_ids": list(self.missing_citation_claim_ids),
            "forbidden_evidence_ids": list(self.forbidden_evidence_ids),
            "required_evidence_ids": list(self.required_evidence_ids),
            "missing_required_evidence_ids": list(self.missing_required_evidence_ids),
            "failure_codes": list(self.failure_codes),
            "claims": [claim.as_dict() for claim in self.claims],
            "review_required": self.review_required,
        }

    to_dict = as_dict

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "CitationAuditResult":
        """Rehydrate the compact audit stored in an AnswerResponse trace."""

        claims: list[ClaimCitationAudit] = []
        for raw_claim in value.get("claims", ()):
            if not isinstance(raw_claim, Mapping):
                continue
            claims.append(
                ClaimCitationAudit(
                    claim_id=str(raw_claim.get("claim_id") or "<unknown-claim>"),
                    claim_confidence=str(raw_claim.get("claim_confidence") or "supported"),
                    evidence_ids=tuple(str(item) for item in raw_claim.get("evidence_ids", ()) if str(item)),
                    valid_evidence_ids=tuple(str(item) for item in raw_claim.get("valid_evidence_ids", ()) if str(item)),
                    unknown_evidence_ids=tuple(str(item) for item in raw_claim.get("unknown_evidence_ids", ()) if str(item)),
                    conflict_group_ids=tuple(str(item) for item in raw_claim.get("conflict_group_ids", ()) if str(item)),
                    status=str(raw_claim.get("status") or "failed"),  # type: ignore[arg-type]
                    reason_codes=tuple(str(item) for item in raw_claim.get("reason_codes", ()) if str(item)),
                )
            )
        return cls(
            version=str(value.get("version") or CITATION_AUDIT_VERSION),
            status=str(value.get("status") or "failed"),  # type: ignore[arg-type]
            passed=bool(value.get("passed", False)),
            claim_count=int(value.get("claim_count", len(claims))),
            claims_with_citations=int(value.get("claims_with_citations", 0)),
            valid_claim_count=int(value.get("valid_claim_count", 0)),
            unsupported_claim_count=int(value.get("unsupported_claim_count", 0)),
            citation_coverage=(
                float(value["citation_coverage"])
                if value.get("citation_coverage") is not None
                else None
            ),
            bundle_evidence_ids=tuple(str(item) for item in value.get("bundle_evidence_ids", ()) if str(item)),
            cited_evidence_ids=tuple(str(item) for item in value.get("cited_evidence_ids", ()) if str(item)),
            unknown_evidence_ids=tuple(str(item) for item in value.get("unknown_evidence_ids", ()) if str(item)),
            missing_citation_claim_ids=tuple(str(item) for item in value.get("missing_citation_claim_ids", ()) if str(item)),
            forbidden_evidence_ids=tuple(str(item) for item in value.get("forbidden_evidence_ids", ()) if str(item)),
            required_evidence_ids=tuple(str(item) for item in value.get("required_evidence_ids", ()) if str(item)),
            missing_required_evidence_ids=tuple(str(item) for item in value.get("missing_required_evidence_ids", ()) if str(item)),
            failure_codes=tuple(str(item) for item in value.get("failure_codes", ()) if str(item)),
            claims=tuple(claims),
            review_required=bool(value.get("review_required", False)),
        )

    from_dict = from_mapping


class CitationAuditError(ValueError):
    """Raised by explicit validation helpers when an audit did not pass."""

    def __init__(self, result: CitationAuditResult) -> None:
        super().__init__(result.error_message)
        self.result = result


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _conflict_groups(bundle: EvidenceBundle) -> dict[str, frozenset[str]]:
    """Read selector conflict diagnostics and conservatively infer fact groups."""

    result: dict[str, frozenset[str]] = {}
    diagnostics = bundle.diagnostics.get("conflicts")
    if isinstance(diagnostics, Mapping):
        for group_id, value in sorted(diagnostics.items(), key=lambda item: str(item[0])):
            if not isinstance(value, Mapping):
                continue
            ids = tuple(
                dict.fromkeys(
                    str(item).strip()
                    for item in value.get("evidence_ids", ())
                    if str(item).strip()
                )
            )
            if len(ids) > 1:
                result[str(group_id)] = frozenset(ids)

    grouped: dict[tuple[Any, ...], list[Evidence]] = {}
    for evidence in bundle.evidence:
        if not isinstance(evidence.structured_fact, Mapping):
            continue
        fact = evidence.structured_fact
        field = next(
            (
                fact.get(name)
                for name in (
                    "conflict_group_id",
                    "fact_key",
                    "field",
                    "stat_field",
                    "property",
                    "key",
                    "attribute",
                )
                if fact.get(name) is not None
            ),
            "<fact>",
        )
        group_key = (
            tuple(sorted(evidence.entity_ids or ((evidence.entity_id or ""),))),
            evidence.game_version,
            evidence.data_version,
            evidence.evidence_type,
            str(field),
        )
        grouped.setdefault(group_key, []).append(evidence)
    for group_key, members in grouped.items():
        distinct = {_canonical_json(item.structured_fact) for item in members}
        ids = frozenset(item.evidence_id for item in members)
        if len(distinct) < 2 or len(ids) < 2:
            continue
        digest = hashlib.sha256(_canonical_json(group_key).encode("utf-8")).hexdigest()[:16]
        result.setdefault("inferred:" + digest, ids)
    return result


def _scalar_values(value: Any) -> tuple[str, ...]:
    values: list[str] = []
    if isinstance(value, Mapping):
        for key, item in value.items():
            values.extend(_scalar_values(key))
            values.extend(_scalar_values(item))
    elif isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            values.extend(_scalar_values(item))
    elif isinstance(value, bool):
        values.append(str(value).casefold())
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if math.isfinite(float(value)):
            values.append(str(value))
    elif isinstance(value, str) and value.strip():
        values.append(value.strip())
    return tuple(values)


def _normalise_text(value: str) -> str:
    return "".join(
        char
        for char in unicodedata.normalize("NFKC", value).casefold()
        if char.isalnum() or char.isspace()
    )


def _lexically_supports(claim_text: str, evidence: Evidence) -> bool:
    """Conservative support probe used only when strict fixture mode is on."""

    claim = _normalise_text(claim_text)
    if not claim:
        return False
    values = evidence.text or ""
    if evidence.structured_fact is not None:
        # A numeric value is an especially important boundary: a different
        # number must not pass merely because the field name was cited.
        evidence_numbers = set(re.findall(r"[-+]?\d+(?:\.\d+)?", claim))
        fact_numbers = set(
            re.findall(
                r"[-+]?\d+(?:\.\d+)?",
                _normalise_text(_canonical_json(evidence.structured_fact)),
            )
        )
        if evidence_numbers and not evidence_numbers <= fact_numbers:
            return False
        scalar_values = tuple(_normalise_text(item) for item in _scalar_values(evidence.structured_fact))
        scalar_values = tuple(item for item in scalar_values if item)
        if any(len(item) >= 2 and item in claim for item in scalar_values):
            return True
        if evidence_numbers and evidence_numbers <= fact_numbers:
            return True
        values = " ".join(_scalar_values(evidence.structured_fact))
    evidence_text = _normalise_text(values)
    if not evidence_text:
        return False
    if evidence_text in claim or claim in evidence_text:
        return True
    claim_tokens = set(re.findall(r"[a-z0-9]+", claim))
    evidence_tokens = set(re.findall(r"[a-z0-9]+", evidence_text))
    if claim_tokens & evidence_tokens:
        return True
    claim_cjk = {claim[index : index + 2] for index in range(max(len(claim) - 1, 0)) if all("\u3400" <= char <= "\u9fff" for char in claim[index : index + 2])}
    evidence_cjk = {evidence_text[index : index + 2] for index in range(max(len(evidence_text) - 1, 0)) if all("\u3400" <= char <= "\u9fff" for char in evidence_text[index : index + 2])}
    return bool(claim_cjk & evidence_cjk)


def _coerce_output(value: ProviderOutput | AnswerResponse | Mapping[str, Any]) -> tuple[str, str | None, tuple[Any, ...]]:
    if isinstance(value, ProviderOutput):
        return value.status, value.answer, value.claims
    if isinstance(value, AnswerResponse):
        return value.status, value.answer, value.claims
    if isinstance(value, Mapping):
        try:
            output = ProviderOutput.model_validate(value)
        except Exception as exc:
            raise TypeError("citation audit input must be valid ProviderOutput or AnswerResponse") from exc
        return output.status, output.answer, output.claims
    raise TypeError("citation audit input must be ProviderOutput or AnswerResponse")


def _coerce_policy(
    policy: CitationAuditPolicy | Mapping[str, Any] | None,
    *,
    required_evidence_ids: Iterable[str],
    forbidden_evidence_ids: Iterable[str],
    strict_text_support: bool | None,
) -> CitationAuditPolicy:
    if policy is None:
        selected = CitationAuditPolicy()
    elif isinstance(policy, CitationAuditPolicy):
        selected = policy
    elif isinstance(policy, Mapping):
        selected = CitationAuditPolicy.from_mapping(policy)
    else:
        raise TypeError("citation audit policy must be CitationAuditPolicy or a mapping")
    required = tuple(selected.required_evidence_ids) + tuple(str(item) for item in required_evidence_ids)
    forbidden = tuple(selected.forbidden_evidence_ids) + tuple(str(item) for item in forbidden_evidence_ids)
    return CitationAuditPolicy(
        required_evidence_ids=required,
        forbidden_evidence_ids=forbidden,
        strict_text_support=selected.strict_text_support if strict_text_support is None else strict_text_support,
        require_direct_for_supported=selected.require_direct_for_supported,
        require_all_conflict_variants=selected.require_all_conflict_variants,
    )


def audit_citations(
    output: ProviderOutput | AnswerResponse | Mapping[str, Any] | EvidenceBundle,
    bundle: EvidenceBundle | ProviderOutput | AnswerResponse | Mapping[str, Any] | None = None,
    *,
    policy: CitationAuditPolicy | Mapping[str, Any] | None = None,
    required_evidence_ids: Iterable[str] = (),
    forbidden_evidence_ids: Iterable[str] = (),
    strict_text_support: bool | None = None,
) -> CitationAuditResult:
    """Audit one answer output against its exact input Bundle.

    Both ``audit_citations(output, bundle)`` and the historical-looking
    ``audit_citations(bundle, output)`` order are accepted to keep adapters
    easy to replace.  Non-``ok`` outputs are skipped because they contain no
    factual claims; the caller still returns their explicit business status.
    """

    if isinstance(output, EvidenceBundle):
        output, bundle = bundle, output
    if not isinstance(bundle, EvidenceBundle):
        raise TypeError("citation audit requires an EvidenceBundle")
    if output is None:
        raise TypeError("citation audit requires provider output")
    status, _answer, claims = _coerce_output(output)  # type: ignore[arg-type]
    selected_policy = _coerce_policy(
        policy,
        required_evidence_ids=required_evidence_ids,
        forbidden_evidence_ids=forbidden_evidence_ids,
        strict_text_support=strict_text_support,
    )
    bundle_ids = tuple(bundle.evidence_ids)
    known = set(bundle_ids)
    if status != "ok":
        return CitationAuditResult(
            version=CITATION_AUDIT_VERSION,
            status="skipped",
            passed=True,
            claim_count=0,
            claims_with_citations=0,
            valid_claim_count=0,
            unsupported_claim_count=0,
            citation_coverage=None,
            bundle_evidence_ids=bundle_ids,
            cited_evidence_ids=(),
            unknown_evidence_ids=(),
            missing_citation_claim_ids=(),
            forbidden_evidence_ids=(),
            required_evidence_ids=selected_policy.required_evidence_ids,
            missing_required_evidence_ids=(),
            failure_codes=(),
            review_required=False,
        )

    by_id = {item.evidence_id: item for item in bundle.evidence}
    conflicts = _conflict_groups(bundle)
    claim_audits: list[ClaimCitationAudit] = []
    cited_ids: list[str] = []
    unknown_ids: set[str] = set()
    forbidden_ids: set[str] = set()
    missing_claims: list[str] = []
    failures: list[str] = []
    review_required = False
    for claim in claims:
        claim_id = str(getattr(claim, "claim_id", "<missing-claim-id>"))
        evidence_ids = tuple(dict.fromkeys(str(item).strip() for item in getattr(claim, "evidence_ids", ()) if str(item).strip()))
        cited_ids.extend(item for item in evidence_ids if item not in cited_ids)
        valid_ids = tuple(item for item in evidence_ids if item in known)
        unknown = tuple(item for item in evidence_ids if item not in known)
        unknown_ids.update(unknown)
        forbidden = tuple(item for item in valid_ids if item in set(selected_policy.forbidden_evidence_ids))
        forbidden_ids.update(forbidden)
        reasons: list[str] = []
        if not evidence_ids:
            missing_claims.append(claim_id)
            reasons.append("missing_citation")
        if unknown:
            reasons.append("unknown_evidence_id")
        if forbidden:
            reasons.append("forbidden_evidence_id")
        if not valid_ids and evidence_ids:
            reasons.append("no_valid_evidence")

        claim_confidence = str(getattr(claim, "confidence", "supported"))
        conflict_ids = tuple(
            group_id
            for group_id, members in conflicts.items()
            if set(valid_ids) & set(members)
        )
        for group_id in conflict_ids:
            members = conflicts[group_id]
            if selected_policy.require_all_conflict_variants and not members <= set(valid_ids):
                reasons.append("conflict_variant_not_covered")
            if claim_confidence == "supported":
                reasons.append("conflict_presented_as_supported")

        evidence_items = [by_id[item] for item in valid_ids]
        if selected_policy.require_direct_for_supported and claim_confidence == "supported":
            if any(item.strength != "direct" for item in evidence_items):
                reasons.append("weak_evidence_presented_as_supported")
        if selected_policy.strict_text_support and evidence_items:
            if not any(_lexically_supports(str(getattr(claim, "text", "")), item) for item in evidence_items):
                reasons.append("claim_not_supported_by_text")
        if evidence_items and any(
            item.text and not selected_policy.strict_text_support for item in evidence_items
        ):
            # A direct prose citation is structurally auditable but semantic
            # paraphrase still needs human review.  This flag is informational;
            # it never turns a failed boundary check into a pass.
            review_required = True

        if reasons:
            status_value: ClaimAuditStatus = "failed"
            for reason in reasons:
                if reason not in failures:
                    failures.append(reason)
        elif claim_confidence == "uncertain":
            status_value = "uncertain"
        elif claim_confidence == "qualified":
            status_value = "qualified"
        else:
            status_value = "supported"
        claim_audits.append(
            ClaimCitationAudit(
                claim_id=claim_id,
                claim_confidence=claim_confidence,
                evidence_ids=evidence_ids,
                valid_evidence_ids=valid_ids,
                unknown_evidence_ids=unknown,
                conflict_group_ids=conflict_ids,
                status=status_value,
                reason_codes=tuple(dict.fromkeys(reasons)),
            )
        )

    cited_set = set(cited_ids)
    missing_required = tuple(
        item for item in selected_policy.required_evidence_ids if item not in cited_set
    )
    if missing_claims and "missing_citation" not in failures:
        failures.append("missing_citation")
    if unknown_ids and "unknown_evidence_id" not in failures:
        failures.append("unknown_evidence_id")
    if forbidden_ids and "forbidden_evidence_id" not in failures:
        failures.append("forbidden_evidence_id")
    if missing_required:
        failures.append("required_evidence_missing")
    valid_count = sum(claim.passed for claim in claim_audits)
    claim_count = len(claim_audits)
    coverage = valid_count / claim_count if claim_count else None
    return CitationAuditResult(
        version=CITATION_AUDIT_VERSION,
        status="failed" if failures else "passed",
        passed=not failures,
        claim_count=claim_count,
        claims_with_citations=sum(bool(claim.evidence_ids) for claim in claim_audits),
        valid_claim_count=valid_count,
        unsupported_claim_count=claim_count - valid_count,
        citation_coverage=coverage,
        bundle_evidence_ids=bundle_ids,
        cited_evidence_ids=tuple(cited_ids),
        unknown_evidence_ids=tuple(sorted(unknown_ids)),
        missing_citation_claim_ids=tuple(missing_claims),
        forbidden_evidence_ids=tuple(sorted(forbidden_ids)),
        required_evidence_ids=selected_policy.required_evidence_ids,
        missing_required_evidence_ids=missing_required,
        failure_codes=tuple(dict.fromkeys(failures)),
        claims=tuple(claim_audits),
        review_required=review_required,
    )


def validate_citations(
    output: ProviderOutput | AnswerResponse | Mapping[str, Any],
    bundle: EvidenceBundle,
    **kwargs: Any,
) -> CitationAuditResult:
    """Audit and raise ``CitationAuditError`` on a failed boundary."""

    result = audit_citations(output, bundle, **kwargs)
    if not result.passed:
        raise CitationAuditError(result)
    return result


audit_answer_citations = audit_citations
validate_answer_citations = validate_citations
check_citations = audit_citations
CitationAudit = CitationAuditResult


__all__ = [
    "CITATION_AUDIT_VERSION",
    "CitationAudit",
    "CitationAuditError",
    "CitationAuditPolicy",
    "CitationAuditResult",
    "CitationAuditStatus",
    "ClaimCitationAudit",
    "audit_answer_citations",
    "audit_citations",
    "check_citations",
    "validate_answer_citations",
    "validate_citations",
]

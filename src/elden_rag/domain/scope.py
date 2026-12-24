"""Dataset-driven content scope (Base / DLC) capability assessment and request resolution.

Pure domain module with zero I/O or dataset-name hardcoding: any dataset whose primary
catalog entities have verified Base/DLC attribution above threshold automatically enables
Base/DLC filtering; datasets lacking coverage fall back to ``all`` with an explicit reason
by default or raise ``ScopeNotSupportedError`` when strict mode is requested.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

ContentScope = Literal["all", "base", "dlc"]

SCOPE_COVERAGE_THRESHOLD = 0.85
SCOPE_REASON_INSUFFICIENT_COVERAGE = "insufficient_scope_coverage"
SCOPE_REASON_NO_ENTITIES = "no_catalog_entities"

_UNSUPPORTED_NOTICE_ZH = "当前资料集暂无可靠的本体／DLC 范围资料，已改为显示全部内容。"
_UNSUPPORTED_NOTICE_EN = "Base/DLC scope metadata is unavailable for this dataset; showing all content."


@dataclass(frozen=True)
class ScopeCapability:
    supported: bool
    status: Literal["supported", "unsupported"]
    supported_scopes: tuple[ContentScope, ...]
    coverage_ratio: float
    total_entities: int
    known_entities: int
    base_entities: int
    dlc_entities: int
    unknown_entities: int
    reason: str | None = None
    message_zh: str | None = None
    message_en: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "supported": self.supported,
            "status": self.status,
            "supported_scopes": list(self.supported_scopes),
            "coverage_ratio": self.coverage_ratio,
            "total_entities": self.total_entities,
            "known_entities": self.known_entities,
            "base_entities": self.base_entities,
            "dlc_entities": self.dlc_entities,
            "unknown_entities": self.unknown_entities,
            "reason": self.reason,
            "message_zh": self.message_zh,
            "message_en": self.message_en,
        }


@dataclass(frozen=True)
class ScopeResolution:
    requested_scope: ContentScope
    effective_scope: ContentScope
    adjusted: bool
    reason: str | None = None
    message_zh: str | None = None
    message_en: str | None = None


class ScopeNotSupportedError(ValueError):
    """Raised when a strict-mode caller requests a Base/DLC scope not supported by the dataset."""

    code: str = "scope_not_supported"

    def __init__(self, requested_scope: ContentScope, capability: ScopeCapability) -> None:
        self.requested_scope = requested_scope
        self.capability = capability
        super().__init__(
            f"content scope '{requested_scope}' is not supported by this dataset "
            f"(reason={capability.reason or 'unsupported'}, supported_scopes={list(capability.supported_scopes)})"
        )


def compute_scope_capability(
    *,
    total: int,
    base_count: int,
    dlc_count: int,
    known_count: int | None = None,
    min_coverage_ratio: float = SCOPE_COVERAGE_THRESHOLD,
) -> ScopeCapability:
    """Assess whether a dataset can reliably filter by Base / DLC content scope."""
    total_n = max(0, int(total))
    base_n = max(0, int(base_count))
    dlc_n = max(0, int(dlc_count))
    if known_count is None:
        known_n = min(total_n, base_n + dlc_n)
    else:
        known_n = max(0, min(total_n, int(known_count)))
    unknown_n = max(0, total_n - known_n)

    if total_n == 0:
        return ScopeCapability(
            supported=False,
            status="unsupported",
            supported_scopes=("all",),
            coverage_ratio=0.0,
            total_entities=0,
            known_entities=0,
            base_entities=0,
            dlc_entities=0,
            unknown_entities=0,
            reason=SCOPE_REASON_NO_ENTITIES,
            message_zh=_UNSUPPORTED_NOTICE_ZH,
            message_en=_UNSUPPORTED_NOTICE_EN,
        )

    ratio = round(known_n / total_n, 4)
    if ratio >= min_coverage_ratio and (base_n > 0 or dlc_n > 0):
        return ScopeCapability(
            supported=True,
            status="supported",
            supported_scopes=("all", "base", "dlc"),
            coverage_ratio=ratio,
            total_entities=total_n,
            known_entities=known_n,
            base_entities=base_n,
            dlc_entities=dlc_n,
            unknown_entities=unknown_n,
            reason=None,
            message_zh=None,
            message_en=None,
        )

    return ScopeCapability(
        supported=False,
        status="unsupported",
        supported_scopes=("all",),
        coverage_ratio=ratio,
        total_entities=total_n,
        known_entities=known_n,
        base_entities=base_n,
        dlc_entities=dlc_n,
        unknown_entities=unknown_n,
        reason=SCOPE_REASON_INSUFFICIENT_COVERAGE,
        message_zh=_UNSUPPORTED_NOTICE_ZH,
        message_en=_UNSUPPORTED_NOTICE_EN,
    )


def scope_capability_from_catalog(catalog_service: Any) -> ScopeCapability:
    """Compute scope capability directly from a CatalogService's in-memory scope sets (O(1))."""
    all_ids = getattr(catalog_service, "_all_entity_ids", None)
    base_ids = getattr(catalog_service, "_scope_base_ids", None)
    dlc_ids = getattr(catalog_service, "_scope_dlc_ids", None)
    if all_ids is None or base_ids is None or dlc_ids is None:
        return compute_scope_capability(total=0, base_count=0, dlc_count=0)
    known = base_ids | dlc_ids
    return compute_scope_capability(
        total=len(all_ids),
        base_count=len(base_ids),
        dlc_count=len(dlc_ids),
        known_count=len(known),
    )


def scope_capability_from_repository(repository: Any) -> ScopeCapability:
    """Fallback scope assessment directly from a ReadOnlyRepository when CatalogService is absent."""
    if repository is None:
        return compute_scope_capability(total=0, base_count=0, dlc_count=0)
    reader = getattr(repository, "iter_catalog_entities", None) or getattr(repository, "iter_entities", None)
    if not callable(reader):
        return compute_scope_capability(total=0, base_count=0, dlc_count=0)
    total = 0
    base_n = 0
    dlc_n = 0
    known_n = 0
    for ent in reader():
        if ent.get("identity_id") and not ent.get("identity_primary", 1):
            continue
        total += 1
        val = ent.get("is_dlc")
        if val is not None:
            known_n += 1
            if val:
                dlc_n += 1
            else:
                base_n += 1
    return compute_scope_capability(
        total=total,
        base_count=base_n,
        dlc_count=dlc_n,
        known_count=known_n,
    )


def resolve_scope_request(
    requested_scope: ContentScope,
    capability: ScopeCapability,
    *,
    strict: bool = False,
) -> ScopeResolution:
    """Resolve a caller's requested scope against dataset capabilities.

    - ``requested_scope == "all"`` is always accepted without adjustment.
    - When ``capability.supported`` is True, ``base``/``dlc`` pass through unchanged.
    - When ``capability.supported`` is False:
      - ``strict=True`` raises ``ScopeNotSupportedError`` (HTTP 422 ``scope_not_supported``).
      - ``strict=False`` falls back to ``"all"`` with ``adjusted=True`` and an explicit reason.
    """
    if requested_scope == "all":
        return ScopeResolution(
            requested_scope="all",
            effective_scope="all",
            adjusted=False,
            reason=None,
            message_zh=None,
            message_en=None,
        )
    if capability.supported and requested_scope in capability.supported_scopes:
        return ScopeResolution(
            requested_scope=requested_scope,
            effective_scope=requested_scope,
            adjusted=False,
            reason=None,
            message_zh=None,
            message_en=None,
        )
    if strict:
        raise ScopeNotSupportedError(requested_scope, capability)
    return ScopeResolution(
        requested_scope=requested_scope,
        effective_scope="all",
        adjusted=True,
        reason=capability.reason or SCOPE_REASON_INSUFFICIENT_COVERAGE,
        message_zh=capability.message_zh or _UNSUPPORTED_NOTICE_ZH,
        message_en=capability.message_en or _UNSUPPORTED_NOTICE_EN,
    )

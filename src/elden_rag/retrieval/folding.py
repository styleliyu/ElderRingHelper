"""Display-only identity and variant folding.

Folding never changes the stable entity IDs carried by evidence.  It only
chooses a representative for a category row and keeps every variant attached
for expansion.  Explicit identity metadata is preferred; name-only folding is
opt-in unless records share a stable game ID.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any
import unicodedata

from elden_rag.retrieval.fusion import FusedCandidate, candidate_sort_key


def _normalise(value: Any) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def _as_mapping(value: Any) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    if hasattr(value, "model_dump"):
        dumped = value.model_dump()
        if isinstance(dumped, Mapping):
            return dumped
    raise TypeError("entity metadata must be mappings or Pydantic models")


def _candidate_metadata(candidate: FusedCandidate, entities: Mapping[str, Any] | None) -> dict[str, Any]:
    metadata: dict[str, Any] = {}
    if entities is not None and candidate.entity_id in entities:
        metadata.update(_as_mapping(entities[candidate.entity_id]))
    # Test doubles and offline retrievers often attach the display fields
    # directly to diagnostics.  They supplement (never overwrite) entity
    # records supplied by the repository.
    for key in (
        "entity_type",
        "name_zh",
        "name_en",
        "game_id",
        "identity_id",
        "form_id",
        "identity_primary",
        "is_dlc",
        "fold_key",
    ):
        if key not in metadata and key in candidate.diagnostics:
            metadata[key] = candidate.diagnostics[key]
    metadata.setdefault("entity_id", candidate.entity_id)
    metadata.setdefault("entity_type", candidate.entity_type)
    return metadata


def _display_name(metadata: Mapping[str, Any], entity_id: str) -> str:
    return str(metadata.get("name_zh") or metadata.get("name_en") or entity_id)


def _fold_key(
    candidate: FusedCandidate,
    metadata: Mapping[str, Any],
    *,
    allow_name_only: bool,
    form_anchor_ids: frozenset[str] = frozenset(),
    cross_type_identities: bool = False,
) -> tuple[str, ...]:
    entity_type = str(metadata.get("entity_type") or "unknown")
    if candidate.entity_id in form_anchor_ids:
        # A form anchor is an explicit user boundary.  Keep the display row
        # tied to that concrete entity even when identity_id is shared.
        return ("form", entity_type, candidate.entity_id)
    explicit = metadata.get("fold_key")
    if explicit:
        return ("explicit", entity_type, str(explicit))
    identity_id = metadata.get("identity_id")
    if identity_id:
        if cross_type_identities:
            return ("identity", str(identity_id))
        return ("identity", entity_type, str(identity_id))
    # A form record can be safely grouped with an identity-primary record when
    # both expose the same stable game ID.  A differing game ID is a hard
    # boundary even if the display names happen to match.
    game_id = str(metadata.get("game_id") or "")
    name = _normalise(_display_name(metadata, candidate.entity_id))
    if name and (allow_name_only or game_id):
        return ("name", entity_type, game_id, name)
    # Without identity/game metadata, keeping rows separate is safer than
    # merging unrelated same-name entities.
    return ("entity", candidate.entity_id)


@dataclass(frozen=True, slots=True)
class VariantDisplay:
    entity_id: str
    game_id: str | None
    identity_id: str | None
    form_id: str | None
    name_zh: str | None
    name_en: str | None
    entity_type: str
    is_dlc: bool | None
    candidate: FusedCandidate

    def as_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "game_id": self.game_id,
            "identity_id": self.identity_id,
            "form_id": self.form_id,
            "name_zh": self.name_zh,
            "name_en": self.name_en,
            "entity_type": self.entity_type,
            "is_dlc": self.is_dlc,
            "channels": list(self.candidate.channels),
            "evidence_ids": list(self.candidate.evidence_ids),
        }


@dataclass(frozen=True, slots=True)
class DisplayGroup:
    """One category row after display folding."""

    group_id: str
    entity_type: str
    display_name: str
    representative: FusedCandidate
    variants: tuple[VariantDisplay, ...]
    content_scope: str
    is_dlc: bool | None
    has_dlc_variants: bool
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    @property
    def entity_id(self) -> str:
        return self.representative.entity_id

    @property
    def variant_entity_ids(self) -> tuple[str, ...]:
        return tuple(variant.entity_id for variant in self.variants)

    @property
    def variant_count(self) -> int:
        return len(self.variants)

    @property
    def score(self) -> float:
        return self.representative.score

    @property
    def evidence_ids(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                evidence
                for variant in self.variants
                for evidence in variant.candidate.evidence_ids
            )
        )

    def expand(self) -> tuple[VariantDisplay, ...]:
        """Return the underlying variants without rewriting their IDs."""

        return self.variants

    def as_dict(self) -> dict[str, Any]:
        return {
            "group_id": self.group_id,
            "entity_id": self.entity_id,
            "entity_type": self.entity_type,
            "display_name": self.display_name,
            "score": self.score,
            "variant_count": self.variant_count,
            "variant_entity_ids": list(self.variant_entity_ids),
            "variants": [variant.as_dict() for variant in self.variants],
            "content_scope": self.content_scope,
            "is_dlc": self.is_dlc,
            "has_dlc_variants": self.has_dlc_variants,
            "evidence_ids": list(self.evidence_ids),
        }


@dataclass(frozen=True, slots=True)
class FoldingResult:
    groups: tuple[DisplayGroup, ...]
    build_id: str | None

    @property
    def items(self) -> tuple[DisplayGroup, ...]:
        return self.groups

    @property
    def total(self) -> int:
        return len(self.groups)

    @property
    def candidates(self) -> tuple[FusedCandidate, ...]:
        return tuple(group.representative for group in self.groups)

    def by_type(self) -> dict[str, tuple[DisplayGroup, ...]]:
        grouped: dict[str, list[DisplayGroup]] = defaultdict(list)
        for group in self.groups:
            grouped[group.entity_type].append(group)
        return {key: tuple(grouped[key]) for key in sorted(grouped)}

    def as_dict(self) -> dict[str, Any]:
        return {
            "build_id": self.build_id,
            "total": self.total,
            "groups": [group.as_dict() for group in self.groups],
        }


def _scope(values: tuple[bool, ...]) -> tuple[str, bool | None, bool]:
    if not values:
        return "unknown", None, False
    if all(values):
        return "dlc", True, False
    if any(values):
        return "mixed", False, True
    return "base_game", False, False


def fold_candidates(
    candidates: Iterable[FusedCandidate],
    entities: Mapping[str, Any] | None = None,
    *,
    allow_name_only: bool = False,
    form_anchor_ids: Iterable[str] = (),
    cross_type_identities: bool = False,
    prefer_primary_affinities: bool = False,
) -> FoldingResult:
    """Fold safe identity/variant rows for display.

    ``entities`` may contain dictionaries from ``ReadOnlyRepository`` or
    Pydantic domain entities.  Missing metadata never causes an unsafe
    same-name merge.
    """

    requested_forms = frozenset(str(value) for value in form_anchor_ids if str(value))
    values = tuple(
        candidate
        for candidate in candidates
        if not requested_forms or candidate.entity_id in requested_forms
    )
    for candidate in values:
        if not isinstance(candidate, FusedCandidate):
            raise TypeError("fold_candidates expects FusedCandidate values")
    builds = {candidate.build_id for candidate in values}
    if len(builds) > 1:
        raise ValueError("cannot fold candidates from different builds")
    metadata = {
        candidate.entity_id: _candidate_metadata(candidate, entities)
        for candidate in values
    }
    buckets: dict[tuple[str, ...], list[FusedCandidate]] = defaultdict(list)
    for candidate in values:
        buckets[
            _fold_key(
                candidate,
                metadata[candidate.entity_id],
                allow_name_only=allow_name_only,
                form_anchor_ids=requested_forms,
                cross_type_identities=cross_type_identities,
            )
        ].append(candidate)

    groups: list[DisplayGroup] = []
    for key, bucket in buckets.items():
        bucket.sort(key=candidate_sort_key)
        if key[:1] == ("identity",) and any(
            str(metadata[item.entity_id].get("identity_id") or "").startswith((
                "er:identity:entry:convergence:npc:",
                "er:identity:entry:the-hollow-throne:goods-appearance:",
            ))
            for item in bucket
        ):
            bucket.sort(key=lambda item: (not metadata[item.entity_id].get("identity_primary"), candidate_sort_key(item)))
        if prefer_primary_affinities and key[:1] == ("identity",) and all(
            metadata[item.entity_id].get("entity_type") == "weapon"
            and str(metadata[item.entity_id].get("form_id") or "").startswith("affinity:")
            for item in bucket
        ):
            # Select an admitted base row, with its own evidence. Explicit form
            # anchors and structured numeric matches retain their boundaries.
            bucket.sort(key=lambda item: (not metadata[item.entity_id].get("identity_primary"), candidate_sort_key(item)))
        representative = bucket[0]
        variants: list[VariantDisplay] = []
        dlc_values: list[bool] = []
        for candidate in bucket:
            item = metadata[candidate.entity_id]
            is_dlc = item.get("is_dlc")
            is_dlc_bool = None if is_dlc is None else bool(is_dlc)
            if is_dlc_bool is not None:
                dlc_values.append(is_dlc_bool)
            variants.append(
                VariantDisplay(
                    entity_id=candidate.entity_id,
                    game_id=str(item["game_id"]) if item.get("game_id") is not None else None,
                    identity_id=str(item["identity_id"]) if item.get("identity_id") is not None else None,
                    form_id=str(item["form_id"]) if item.get("form_id") is not None else None,
                    name_zh=str(item["name_zh"]) if item.get("name_zh") is not None else None,
                    name_en=str(item["name_en"]) if item.get("name_en") is not None else None,
                    entity_type=str(item.get("entity_type") or "unknown"),
                    is_dlc=is_dlc_bool,
                    candidate=candidate,
                )
            )
        entity_type = str(metadata[representative.entity_id].get("entity_type") or representative.entity_type)
        display_name = _display_name(metadata[representative.entity_id], representative.entity_id)
        content_scope, is_dlc, has_dlc_variants = _scope(tuple(dlc_values))
        group_id = ":".join(key)
        groups.append(
            DisplayGroup(
                group_id=group_id,
                entity_type=entity_type,
                display_name=display_name,
                representative=representative,
                variants=tuple(variants),
                content_scope=content_scope,
                is_dlc=is_dlc,
                has_dlc_variants=has_dlc_variants,
                diagnostics={"fold_key": key, "variant_count": len(variants)},
            )
        )
    groups.sort(key=lambda group: (candidate_sort_key(group.representative), group.group_id))
    return FoldingResult(tuple(groups), next(iter(builds)) if builds else None)


def fold(*args: Any, **kwargs: Any) -> FoldingResult:
    return fold_candidates(*args, **kwargs)


def collapse_candidates(*args: Any, **kwargs: Any) -> FoldingResult:
    return fold_candidates(*args, **kwargs)


fold_variants = fold_candidates
collapse_variants = fold_candidates


__all__ = [
    "DisplayGroup",
    "FoldingResult",
    "VariantDisplay",
    "collapse_candidates",
    "collapse_variants",
    "fold",
    "fold_candidates",
    "fold_variants",
]

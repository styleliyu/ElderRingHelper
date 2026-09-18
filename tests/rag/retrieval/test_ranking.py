"""P1-T10 fusion, display folding and cursor contracts."""

from __future__ import annotations

from dataclasses import replace

import pytest

from elden_rag.retrieval import (
    Candidate,
    CursorMismatch,
    fold_candidates,
    filter_hash,
    fuse_candidates,
    paginate,
    paginate_groups,
)


def _candidate(
    entity_id: str,
    channel: str,
    score: float,
    *,
    matched_terms: tuple[str, ...] = (),
    query_terms: tuple[str, ...] = (),
    fields: tuple[str, ...] = (),
    relation_layer: str | None = None,
    entity_type: str = "weapon",
    name_match_kinds: tuple[str, ...] = (),
    alias_types: tuple[str, ...] = (),
    hit_channel: str | None = None,
    matched_values: tuple[str, ...] | None = None,
) -> Candidate:
    diagnostics = {
        "entity_type": entity_type,
        "matched_terms": matched_terms,
        "query_terms": query_terms,
    }
    if relation_layer is not None:
        diagnostics["relation_layer"] = relation_layer
    if channel == "exact":
        diagnostics["matched_values"] = matched_values or ("黑刀",)
    if name_match_kinds:
        diagnostics["name_match_kinds"] = name_match_kinds
    if alias_types:
        diagnostics["alias_types"] = alias_types
    if hit_channel is not None:
        diagnostics["hit_channel"] = hit_channel
    return Candidate(
        entity_id=entity_id,
        channel=channel,  # type: ignore[arg-type]
        matched_fields=fields,
        raw_score=score,
        evidence_ids=(f"evidence:{entity_id}",),
        build_id="build-a",
        diagnostics=diagnostics,
    )


def test_fusion_has_hard_exact_and_full_coverage_priorities() -> None:
    exact = _candidate("entity-exact", "exact", 1.0, fields=("name_zh",))
    full = _candidate(
        "entity-full",
        "bm25",
        999.0,
        matched_terms=("黑刀", "阴谋之夜"),
        query_terms=("黑刀", "阴谋之夜"),
        fields=("all_terms",),
    )
    partial = _candidate(
        "entity-partial",
        "structured",
        9999.0,
        matched_terms=("黑刀",),
        query_terms=("黑刀", "阴谋之夜"),
    )

    first = fuse_candidates((partial, exact, full), query_terms=("黑刀", "阴谋之夜"))
    second = fuse_candidates((full, partial, exact), query_terms=("黑刀", "阴谋之夜"))

    assert [item.entity_id for item in first.candidates] == ["entity-exact", "entity-full", "entity-partial"]
    assert [item.entity_id for item in second.candidates] == ["entity-exact", "entity-full", "entity-partial"]
    assert first.candidates[0].diagnostics["fusion_features"]["name_match_priority"] == 5


def test_p3_fixed_name_channel_priority_precedes_body_mentions() -> None:
    candidates = (
        _candidate(
            "official-exact",
            "exact",
            1.0,
            name_match_kinds=("exact",),
            alias_types=("name_zh",),
            matched_values=("official exact",),
        ),
        _candidate(
            "official-contains",
            "exact",
            100.0,
            name_match_kinds=("contains",),
            alias_types=("name_en",),
            matched_values=("official contains",),
        ),
        _candidate(
            "exact-alias",
            "exact",
            1000.0,
            name_match_kinds=("exact",),
            alias_types=("alias",),
            matched_values=("alias value",),
        ),
        _candidate(
            "fuzzy",
            "exact",
            9999.0,
            name_match_kinds=("fuzzy",),
            alias_types=("name_en",),
            hit_channel="fuzzy",
            matched_values=("fuzzy value",),
        ),
        _candidate("body", "bm25", 99999.0, matched_terms=("query",)),
    )

    result = fuse_candidates(reversed(candidates), query="query", query_terms=("query",))

    assert [item.entity_id for item in result.candidates] == [
        "official-exact",
        "official-contains",
        "exact-alias",
        "fuzzy",
        "body",
    ]


def test_mixed_official_contains_and_exact_alias_uses_primary_match_pair() -> None:
    official_contains = _candidate(
        "official-contains",
        "exact",
        1.0,
        name_match_kinds=("contains",),
        alias_types=("name_zh",),
    )
    mixed = _candidate(
        "mixed",
        "exact",
        100.0,
        name_match_kinds=("exact", "contains"),
        alias_types=("alias", "name_zh"),
    )
    mixed = replace(
        mixed,
        diagnostics={
            **mixed.diagnostics,
            "primary_alias_type": "alias",
            "primary_name_match_kind": "exact",
        },
    )

    result = fuse_candidates((mixed, official_contains), query="query")

    assert [item.entity_id for item in result.candidates] == [
        "official-contains",
        "mixed",
    ]


def test_cross_channel_entity_merge_keeps_highest_reason_and_unique_evidence() -> None:
    exact = _candidate(
        "same-entity",
        "exact",
        10.0,
        name_match_kinds=("exact",),
        alias_types=("name_zh",),
    )
    exact = replace(
        exact,
        reasons=("exact official name",),
        evidence_ids=("evidence:shared",),
    )
    body = _candidate("same-entity", "bm25", 999.0, matched_terms=("黑刀",))
    body = replace(
        body,
        reasons=("body mention",),
        evidence_ids=("evidence:shared", "evidence:body"),
    )

    result = fuse_candidates((body, exact), query="黑刀", query_terms=("黑刀",))

    assert len(result.candidates) == 1
    assert result.candidates[0].reasons == ("exact official name", "body mention")
    assert result.candidates[0].evidence_ids == ("evidence:shared", "evidence:body")


def test_relation_candidates_are_weak_without_explicit_relation_intent() -> None:
    cooccurrence = _candidate(
        "entity-cooccurrence",
        "bm25",
        1000.0,
        relation_layer="cooccurrence",
    )
    direct = _candidate(
        "entity-direct",
        "structured",
        1.0,
        relation_layer="direct",
    )

    ordinary = fuse_candidates((cooccurrence,), relationship_enabled=False)
    explicit = fuse_candidates((cooccurrence, direct), relationship_enabled=True)

    assert ordinary.candidates == ()
    assert ordinary.weak_candidates[0].entity_id == "entity-cooccurrence"
    assert [item.entity_id for item in explicit.candidates] == ["entity-direct", "entity-cooccurrence"]
    assert explicit.weak_candidates == ()


def test_folding_merges_only_shared_identity_and_keeps_variants_expandable() -> None:
    base = _candidate("base", "exact", 10.0)
    dlc = _candidate("dlc", "bm25", 2.0)
    unrelated = _candidate("unrelated", "exact", 9.0)
    fused = fuse_candidates((base, dlc, unrelated), query="黑刀")
    folded = fold_candidates(
        fused.candidates,
        {
            "base": {"entity_type": "weapon", "name_zh": "黑刀", "identity_id": "knife", "game_id": "g", "is_dlc": False},
            "dlc": {"entity_type": "weapon", "name_zh": "黑刀", "identity_id": "knife", "game_id": "g", "is_dlc": True},
            "unrelated": {"entity_type": "weapon", "name_zh": "黑刀", "identity_id": "other", "game_id": "h", "is_dlc": False},
        },
    )

    assert folded.total == 2
    merged = next(group for group in folded.groups if group.variant_count == 2)
    assert merged.variant_entity_ids == ("base", "dlc")
    assert merged.content_scope == "mixed"
    assert {variant.entity_id for variant in merged.expand()} == {"base", "dlc"}


def test_cursor_round_trip_and_filter_or_build_binding() -> None:
    candidates = tuple(
        fuse_candidates((_candidate(f"entity-{index}", "bm25", float(index)),)).candidates[0]
        for index in range(3)
    )
    binding = filter_hash({"query": "黑刀", "content_scope": "all"})
    first = paginate(candidates, limit=2, build_id="build-a", filter_hash=binding)
    assert [item.entity_id for item in first.items] == ["entity-2", "entity-1"]
    assert first.next_cursor
    second = paginate(candidates, limit=2, cursor=first.next_cursor, build_id="build-a", filter_hash=binding)
    assert [item.entity_id for item in second.items] == ["entity-0"]
    assert second.next_cursor is None

    with pytest.raises(CursorMismatch):
        paginate(candidates, limit=2, cursor=first.next_cursor, build_id="other-build", filter_hash=binding)
    with pytest.raises(CursorMismatch):
        paginate(candidates, limit=2, cursor=first.next_cursor, build_id="build-a", filter_hash=filter_hash({"query": "别的查询"}))


def test_grouped_pagination_returns_per_category_totals_and_one_cursor() -> None:
    weapon = tuple(fuse_candidates((_candidate(f"weapon-{i}", "bm25", float(i)),)).candidates[0] for i in range(3))
    location = tuple(fuse_candidates((_candidate(f"location-{i}", "bm25", float(i), entity_type="location"),)).candidates[0] for i in range(2))
    page = paginate_groups({"weapon": weapon, "location": location}, limit_per_group=2, build_id="build-a")

    assert page.total == 5
    assert page.groups["weapon"].total == 3
    assert page.groups["location"].total == 2
    assert page.next_cursor
    next_page = paginate_groups(
        {"weapon": weapon, "location": location},
        limit_per_group=2,
        cursor=page.next_cursor,
        build_id="build-a",
        filter_hash=page.filter_hash,
    )
    assert [item.entity_id for item in next_page.groups["weapon"].items] == ["weapon-0"]
    assert next_page.groups["location"].items == ()

"""Opt-in loopback TestClient check against the currently pinned vanilla edition."""
from __future__ import annotations

from collections import Counter

import pytest

from elden_rag.storage.map_grace_snapshot import snapshot_identity
from tests.rag.interfaces.test_map_routes_current import _get, _walk, current_vanilla


pytestmark = pytest.mark.private_current


def test_current_gatefront_article_pages_match_independent_radius_scan(current_vanilla):
    client = current_vanilla
    if snapshot_identity(client.app.state.detail_projection_service.repository) is None:
        pytest.skip("requires the three local, pinned acquisition tables")
    grace, = _get(client, "graces", q="Gatefront")["items"]
    _, raw = _walk(client, "routes", grace_id=grace["id"])
    assert len(raw) == 61 and len({r["entity_id"] for r in raw}) == 25
    for radius in (50, 100, 165):
        candidates = [r for r in raw if min(r["grace_refs"][0]["distances_m"]) <= radius]
        grouped = Counter(row["entity_id"] for row in candidates)
        args = dict(grace_id=grace["id"], within_m=radius)
        seen = {}
        cursor = None
        while True:
            page = _get(client, "routes", **args, limit=7, group_by="article",
                        **({"cursor": cursor} if cursor else {}))
            assert (page["total"], page["article_total"]) == (len(candidates), len(grouped))
            assert page["methods"] == Counter(r["method"] for r in candidates)
            assert page["entity_types"] == Counter(r["entity_type"] for r in candidates)
            assert page["scopes"] == Counter(r["scope"] for r in candidates)
            assert page["article_route_totals"] == {
                row["entity_id"]: grouped[row["entity_id"]] for row in page["items"]
            }
            for row in page["items"]:
                owner = row["entity_id"]
                assert owner not in seen
                seen[owner] = row
                original = next(r for r in candidates if r["route_id"] == row["route_id"])
                distances = row["grace_refs"][0]["distances_m"]
                assert distances == [d for d in original["grace_refs"][0]["distances_m"] if d <= radius]
                assert min(distances) == min(min(r["grace_refs"][0]["distances_m"]) for r in candidates
                                             if r["entity_id"] == owner)
            cursor = page["next_cursor"]
            if not cursor:
                break
        assert seen.keys() == grouped.keys()
        owner, count = grouped.most_common(1)[0]
        details, rows = _walk(client, "routes", **args, entity_id=owner)
        assert details["total"] == count and seen[owner] in rows


def test_current_graces_round_trip_and_distinguish_homonyms(current_vanilla):
    client = current_vanilla
    state = client.app.state
    if snapshot_identity(state.detail_projection_service.repository) is None:
        pytest.skip("requires the three local, pinned acquisition tables")
    page, groups = _walk(client, "graces")
    assert (page["total"], page["route_total"], page["article_total"]) == (392, 4084, 1091)
    assert Counter(group["identity"] for group in groups) == {"entity": 386, "text": 6}
    assert len({group["id"] for group in groups}) == len(groups)
    assert sum(page["scopes"].values()) == sum(page["entity_types"].values()) == page["route_total"]
    same_name = next(group["name"] for group in groups if group["identity"] == "text"
                     and sum(x["name"].startswith(group["name"] + "（") for x in groups) == 2)
    matches = _get(client, "graces", q=same_name)["items"]
    assert len(matches) == len({g["entity_id"] for g in matches}) == 3
    assert len({g["name"] for g in matches}) == len({g["name_en"] for g in matches}) == 3
    assert sum(g["entity_id"] is None for g in matches) == 1
    for group in matches:
        result, rows = _walk(client, "routes", grace_id=group["id"])
        assert result["article_total"] == group["article_total"] == len({r["entity_id"] for r in rows})
        assert group["total"] == len({r["route_id"] for r in rows})
        assert Counter(r["method"] for r in rows) == group["methods"]
        assert all(r["source_kind"] == "acquisition" and r["place_id"] is None for r in rows)
        refs = [r["grace_refs"][0] for r in rows]
        assert all(len(r["grace_refs"]) == 1 for r in rows)
        assert all(ref["id"] == group["id"] and ref["entity_id"] == group["entity_id"] for ref in refs)
        distances = [d for ref in refs for d in ref["distances_m"]]
        assert (len(distances), min(distances), max(distances)) == (
            group["distance_total"], group["distance_min_m"], group["distance_max_m"],
        )
        assert [ref["distances_m"][0] for ref in refs] == sorted(min(ref["distances_m"]) for ref in refs)
        first = rows[0]
        filtered = _get(client, "routes", grace_id=group["id"], q=first["name"],
                        entity_type=first["entity_type"], method=first["method"], scope=first["scope"],
                        acquisition_id=first["acquisition_id"])
        assert filtered["items"] == [first]

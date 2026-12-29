"""Public location questions use published titles, never private descriptions or map roles."""
from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
import pytest

from tests.rag.interfaces.test_map_routes_current import current_vanilla
from tests.rag.interfaces.test_public_read import PROXY, site


_SHACK = "画家的破屋赐福"
_BASE = {"er:place:610002", "er:place:6100600", "er:place:620032", "er:place:6200602"}
_DLC = {"er:place:6805901"}
_PRIVATE_QUESTIONS = (
    "盖利德的沼泽南岸",
    "盖利德腐败湖沼南侧的水边地点记录是哪处",
    "哪种骨灰能召唤两只会投掷魔力壶的小恶魔？",
    "哪种骨灰能召唤一对扔魔力壶的小恶魔？",
    "哪种骨灰能召唤会投掷火焰壶的小恶魔？",
    "Which spirit ashes summon imps that throw magic pots?",
    "哪种骨灰能召唤大嘴小恶魔？",
    "Which spirit ashes summon a bigmouth imp?",
    "能召唤两只小恶魔的骨灰在哪儿获取？",
    "能召唤两只离群野狼的骨灰在哪儿获取？",
    "Where can I get the spirit ashes that summon two imps?",
    "Where can I obtain the Lone Wolf Ashes that summon two wolves?",
    "Where can I buy the spirit ashes that summon two imps?",
    "哪种战灰能召唤两个小恶魔？",
    "Which Ash of War summons two imps?",
)


def _deny_private_reads(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected(*args, **kwargs):
        pytest.fail("Public title search reached private evidence or relaxed retrieval")

    state = client.app.state
    monkeypatch.setattr(state.knowledge_facade, "search", unexpected)
    monkeypatch.setattr(state.catalog_service, "facets_for_query", unexpected)
    monkeypatch.setattr(state.search_service.repository, "chunks_for_evidence", unexpected)
    if state.detail_projection_service is not None:
        monkeypatch.setattr(state.detail_projection_service.repository, "enrichments_for_entity", unexpected)


def _search(
    client: TestClient, text: str, *, headers: dict[str, str] | None = PROXY, view: str = "full", **options: Any,
) -> dict:
    response = client.post(f"/v1/search?view={view}", headers=headers, json={
        "query": text, "include_facets": True, "retain_results": True, **options,
    })
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    data = response.json()
    assert not {"request", "query_plan", "channel_latency_ms"} & data.keys()
    for row in [*data["weak_results"], *(item for group in data["groups"] for item in group["results"])]:
        assert not {"evidence", "preview", "source_refs", "variants"} & row.keys()
        assert not row.get("intent_section")
    return data


def _assert_no_strong_hits(data: dict) -> None:
    assert data["status"] == "no_results" and data["total"] == 0
    assert data["groups"] == [] and not data["ordered_result_ids"]
    assert not any(data["facets"].values())
    zh, en = (data["query_conditions"][field] for field in ("notices", "notices_en"))
    assert zh and len(zh) == len(en) and all(zh) and all(en) and zh != en


@pytest.mark.parametrize("text", _PRIVATE_QUESTIONS)
def test_public_description_cannot_reach_private_search_or_relaxed_facets(site, monkeypatch, text):
    _, client = site
    _deny_private_reads(client, monkeypatch)
    for options in ({}, {"entity_types": ["weapon"]}, {"automatic_conditions": False},
                    {"ignored_conditions": ["question"]}):
        result = _search(client, text, **options)
        _assert_no_strong_hits(result)
        assert result["weak_results"] == [] and result["next_cursor"] is None
        if "骨灰" in text or "ashes" in text.lower():
            assert "骨灰名称" in result["query_conditions"]["notices"][0]
        if "战灰" in text or "of war" in text.lower():
            assert "战灰名称" in result["query_conditions"]["notices"][0]


def test_public_war_effects_use_only_listed_titles_in_the_requested_scope(site, monkeypatch):
    app, client = site
    _deny_private_reads(client, monkeypatch)
    catalog = app.state.catalog_service
    base = {"name": "战灰：唤起海潮", "name_en": "Ash of War: Tidal Surge", "type": "ash_of_war",
            "types": ["ash_of_war"], "dlc": 0}
    rows = [
        {**base, "id": "wave"}, {**base, "id": "hidden", "withdrawn": True},
        {**base, "id": "impact", "name": "战灰：重击", "name_en": "Ash of War: Impact"},
        {**base, "id": "unlisted"}, {**base, "id": "local", "visibility": "local_only"},
        {**base, "id": "spirit", "type": "spirit_ash", "types": ["spirit_ash"]},
    ]
    monkeypatch.setattr(catalog, "names_for_browse", lambda sort: iter(rows))
    monkeypatch.setattr(catalog, "member_ids", {r["id"]: (r["id"],) for r in rows if r["id"] != "unlisted"})
    monkeypatch.setattr(catalog, "article_for_member", lambda eid: eid)
    for query in ("召唤海潮的战灰", "哪种战灰能召唤海潮？", "Which Ash of War summons a tidal surge?"):
        result = _search(client, query)
        assert result["ordered_result_ids"] == ["wave"] and result["query_conditions"]["notices_en"]
        _assert_no_strong_hits(_search(client, query, entity_types=["spirit_ash"]))
    for query in ("哪种战灰能召唤两只海潮鹰？", "Which Ash of War summons two tidal surges?",
                  "Which Ash of War summons an imp?"):
        _assert_no_strong_hits(_search(client, query))


@pytest.fixture
def public_places(site, monkeypatch):
    app, client = site
    _deny_private_reads(client, monkeypatch)
    catalog = app.state.catalog_service
    place = {"name": "星河驿站", "name_en": "Star Station", "type": "location", "types": ["location"], "dlc": 0}
    rows = [
        {**place, "id": "east"}, {**place, "id": "west"},
        {**place, "id": "withdrawn", "withdrawn": True}, {**place, "id": "removed"},
        {**place, "id": "local", "visibility": "local_only"},
        {**place, "id": "similar", "name": "星河驿站外", "name_en": "Outer Star Station"},
        {**place, "id": "item", "type": "weapon", "types": ["weapon"]},
        {**place, "id": "south", "name": "星辉湖（南岸）", "name_en": "Southern Star Lake Shore"},
        {**place, "id": "north", "name": "星辉湖（北岸）", "name_en": "Northern Star Lake Shore"},
        {**place, "id": "hidden", "name": "星辉湖（南岸）", "name_en": "Southern Star Lake Shore", "revoked": True},
    ]
    monkeypatch.setattr(catalog, "names_for_browse", lambda sort: iter(rows))
    monkeypatch.setattr(catalog, "member_ids", {r["id"]: (r["id"],) for r in rows if r["id"] != "removed"})
    monkeypatch.setattr(catalog, "article_for_member", lambda eid: eid)
    monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://wiki.example")
    return client


def test_public_name_alternatives_exclude_withdrawn_unlisted_and_other_kinds(public_places):
    client = public_places
    for text in ("星河驿站赐福", "Star Station Site of Grace"):
        first = _search(client, text, headers=None, limit_per_group=1)
        _assert_no_strong_hits(first)
        assert first["next_cursor"] and [row["entity_id"] for row in first["weak_results"]] == ["east"]
        last = _search(client, text, headers=None, limit_per_group=1, cursor=first["next_cursor"])
        _assert_no_strong_hits(last)
        assert last["next_cursor"] is None and [row["entity_id"] for row in last["weak_results"]] == ["west"]


def test_only_a_displayable_title_proves_the_requested_direction(public_places):
    for query in ("星辉湖的南岸是哪处？", "Which place is on the southern shore of Star Lake?"):
        data = _search(public_places, query, headers=None)
        assert data["total"] == 1 and data["ordered_result_ids"] == ["south"]
        assert data["facets"] == {"types": [{"value": "location", "count": 1}]}
        assert not data["weak_results"]
    unknown = _search(public_places, "星辉湖东岸是哪处？", headers=None)
    _assert_no_strong_hits(unknown)
    assert not unknown["weak_results"]


@pytest.mark.private_current
def test_current_place_weak_results_follow_scope_and_reject_mixed_cursors(current_vanilla, monkeypatch):
    client = current_vanilla
    body = {"query": _SHACK, "limit_per_group": 1, "retain_results": True, "include_facets": True}
    direct = client.post("/v1/search?view=player", json=body).json()
    assert direct["total"] == 2 and direct["next_cursor"]
    assert direct["groups"][0]["results"][0]["intent_section"] == "geography"
    public = _search(client, _SHACK, limit_per_group=1)
    assert public["next_cursor"]
    for headers, cursor, change in (
        (PROXY, direct["next_cursor"], {}), (None, public["next_cursor"], {}),
        (PROXY, public["next_cursor"], {"content_scope": "dlc"}),
        (PROXY, public["next_cursor"], {"query": "画家的破屋地图地标"}),
    ):
        denied = client.post("/v1/search?view=player", headers=headers, json={**body, **change, "cursor": cursor})
        assert denied.status_code == 409 and denied.json()["code"] == "cursor_mismatch"

    _deny_private_reads(client, monkeypatch)
    for scope, expected in (("base", _BASE), ("dlc", _DLC), ("all", _BASE | _DLC)):
        cursor = None
        seen = []
        for _ in expected:
            page = _search(client, _SHACK, view="player", content_scope=scope, limit_per_group=1, cursor=cursor)
            _assert_no_strong_hits(page)
            assert page["effective_scope"] == scope
            row, = page["weak_results"]
            assert row["display_name"] == "画家的破屋" and row["entity_type"] == "location"
            seen.append(row["entity_id"])
            cursor = page["next_cursor"]
            assert bool(cursor) == (len(seen) < len(expected))
        assert set(seen) == expected


@pytest.mark.private_current
def test_current_position_requires_public_title_and_never_infers_private_descriptions(current_vanilla, monkeypatch):
    client = current_vanilla
    _deny_private_reads(client, monkeypatch)
    text = "艾奥尼亚沼泽的南岸是哪处？"
    data = _search(client, text)
    assert data["status"] == "ok" and data["total"] == 1 and not data["weak_results"]
    assert data["ordered_result_ids"] == ["er:place:640016"]
    row, = data["groups"][0]["results"]
    assert row["entity_id"] == "er:place:640016" and row["display_name"] == "艾奥尼亚沼泽（南岸）"
    assert not _search(client, text, content_scope="dlc")["groups"]
    for question in _PRIVATE_QUESTIONS:
        for options in ({}, {"entity_types": ["weapon"]}, {"automatic_conditions": False}):
            result = _search(client, question, **options)
            _assert_no_strong_hits(result)
            assert result["weak_results"] == [] and result["next_cursor"] is None

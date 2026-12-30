"""Only approved location titles participate in public lookups, even on a warm local app."""
from __future__ import annotations

from contextlib import closing

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import catalog_builder
from elden_rag.application.catalog import CatalogService
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.pagination import filter_hash
from tests.rag.ingest.test_entry_suggestions import _row, dataset
from tests.rag.interfaces.test_public_read import DIRECT, PROXY, WEAPON, site


pytestmark = pytest.mark.synthetic_contract

PLACE = "demo:location:mist-observatory"
ALIAS = "Cloudspire"
HINTS = {"zh": "近「试验参照点」", "en": "Near Private Test Beacon"}
TITLES = ("雾谷观测台", "Mistvale Observatory")


@pytest.fixture
def places(site, monkeypatch):
    app, client = site
    state = app.state
    repo = state.search_service.repository
    aliases = repo.aliases_for_entity
    records = repo.iter_alias_records
    find = repo.find_alias_matches

    def variant(eid):
        return {**aliases(eid)[0], "alias_id": "fixture:" + eid, "alias": ALIAS,
                "normalized_alias": ALIAS.lower(), "alias_type": "alias"}

    def lookup(query, **options):
        if query.casefold() == ALIAS.lower():
            return tuple({**row, "alias_type": "alias", "alias": ALIAS}
                         for row in find(TITLES[0], **options))
        return find(query, **options)

    monkeypatch.setattr(repo, "iter_alias_records", lambda: iter([*records(), variant(PLACE), variant(WEAPON)]))
    monkeypatch.setattr(repo, "aliases_for_entity", lambda eid: [*aliases(eid), variant(eid)]
                        if eid in (PLACE, WEAPON) else aliases(eid))
    monkeypatch.setattr(repo, "find_alias_matches", lookup)
    monkeypatch.setattr(catalog_builder, "build_location_disambiguation", lambda *_: ({}, {PLACE: HINTS}))
    detail = state.knowledge_facade.get_entry_detail(PLACE)
    entry = detail.entry.model_copy(update={
        "disambiguation_hint": HINTS["zh"], "disambiguation_hint_en": HINTS["en"], "aliases": (ALIAS,),
    })
    monkeypatch.setattr(state.knowledge_facade, "get_entry_detail", lambda request: detail.model_copy(
        update={"entry": entry},
    ))
    with closing(CatalogService(repo, use_prepared=False)) as catalog:
        monkeypatch.setattr(state, "catalog_service", catalog)
        yield client


def _read(client, path, public=True, **body):
    headers = PROXY if public else {}
    response = client.post("/v1/" + path, headers=headers, json=body)
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    return response.json()


def _no_hints(row):
    assert not row.get("disambiguation_hint") and not row.get("disambiguation_hint_en")
    assert not row.get("matched_name") and not row.get("hint") and not row.get("hint_en")


@pytest.mark.parametrize("name_only", [False, True])
def test_public_place_aliases_do_not_change_other_hits_facets_or_local_cache(places, name_only):
    for public in (False, True, False, True):
        result = _read(places, "catalog", public, query=ALIAS, name_only=name_only)
        rows = {item["id"]: item for item in result["items"]}
        assert set(rows) == ({WEAPON} if public else {WEAPON, PLACE})
        assert result["total"] == len(rows)
        assert {f["value"] for f in result["facets"]["types"]} == (
            {"weapon"} if public else {"weapon", "location"}
        )
        if name_only:
            assert all(item["matched_name"] == ALIAS for item in rows.values())
    assert not _read(places, "catalog", query=ALIAS, name_only=name_only, limit=1, offset=1)["items"]
    for text in HINTS.values():
        assert _read(places, "catalog", False, query=text)["total"] == 1
        assert _read(places, "catalog", query=text)["total"] == 0
    for options in ({"query": ALIAS, "require_all_terms": True}, {"exact_names": [ALIAS]}):
        assert _read(places, "catalog", types=["location"], **options)["items"] == []


@pytest.mark.parametrize("title", TITLES)
def test_public_titles_keep_normal_categories_and_omit_local_badges(places, title):
    for options in ({}, {"query": title}, {"query": title, "name_only": True},
                    {"query": title, "require_all_terms": True}, {"exact_names": [title]}):
        result = _read(places, "catalog", types=["location"], **options)
        row, = result["items"]
        assert row["id"] == PLACE and row["types"] == ["location"]
        assert (row["name"], row["name_en"]) == TITLES
        _no_hints(row)
    for public in (True, False, True):
        result = _read(places, "search", public, query=title, retain_results=True)
        assert result["ordered_result_ids"] == [PLACE]
        hit = result["groups"][0]["results"][0]
        if public:
            _no_hints(hit)
        else:
            assert hit["disambiguation_hint"] == HINTS["zh"]
            assert hit["disambiguation_hint_en"] == HINTS["en"]
    question = title + ("赐福" if title == TITLES[0] else " Site of Grace")
    weak, = _read(places, "search", query=question)["weak_results"]
    assert weak["entity_id"] == PLACE
    _no_hints(weak)
    for lang in ("zh", "en"):
        for path in ("/entries/?type=location&", "/entries/" + PLACE + "?"):
            page = places.get(path + "lang=" + lang, headers=PROXY)
            assert page.status_code == 200
            assert all(text not in page.text for text in [*HINTS.values(), ALIAS])
    for public in (False, True, False):
        entry = places.get("/v1/entries/" + PLACE + "/detail", headers=PROXY if public else {}).json()["entry"]
        if public:
            _no_hints(entry)
            assert entry["aliases"] == []
        else:
            assert entry["aliases"] == [ALIAS] and entry["disambiguation_hint"] == HINTS["zh"]


@pytest.mark.parametrize("title", TITLES)
def test_only_a_complete_title_can_join_other_names_in_a_verified_release(places, title):
    catalog = places.app.state.catalog_service
    query = f"焰星短刃 {title}"
    assert PLACE in catalog.public_search_members(query, released=True)
    assert PLACE not in catalog.public_search_members(query)
    assert PLACE not in catalog.public_search_members(query, released=True, all_terms=True)
    for unapproved in (ALIAS, *HINTS.values(), title[:-1], title + "X"):
        assert PLACE not in catalog.public_search_members(f"焰星短刃 {unapproved}", released=True)


def test_public_place_alias_cannot_reenter_search_through_facets_or_retained_hits(places):
    for public in (False, True, False):
        result = _read(places, "search", public, query=ALIAS, entity_types=["location"],
                       retain_results=True, include_facets=True)
        if public:
            assert not result["groups"] and not result["weak_results"]
            assert not result["ordered_result_ids"] and not result["next_cursor"]
            assert all(not item["count"] for item in result["facets"]["types"] if item["value"] == "location")
        else:
            assert result["ordered_result_ids"] == [PLACE]


def test_stale_local_hits_cannot_restore_restricted_place_or_continue_an_old_page(places, monkeypatch):
    state = places.app.state
    facade = state.knowledge_facade
    stale = facade.search(SearchRequest(TITLES[0], retain_results=True))
    stale = stale.model_copy(update={"weak_results": stale.groups[0].results, "next_cursor": "stale"})
    requests = []

    def replay(query):
        requests.append(filter_hash(query))
        return stale

    monkeypatch.setattr(facade, "search", replay)
    for dataset_id, build_id in (("eldenring", "first"), ("eldenring", "second"), ("convergence", "second")):
        monkeypatch.setattr(state, "dataset_id", dataset_id)
        monkeypatch.setattr(state.catalog_service, "build_id", build_id)
        result = _read(places, "search", query=ALIAS, retain_results=True)
        assert not result["total"] and not result["groups"] and not result["weak_results"]
        assert not result["ordered_result_ids"] and not result["next_cursor"] and not result["facets"]
    assert len(set(requests)) == 3


def test_public_multi_dataset_suggestions_filter_before_limit_and_after_catalog_replacement(dataset, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)

    def book(key, name):
        app = dataset(key, [_row("same", name, "Test Spire", kind="location"), _row("other", "公示物品")],
                      anchors={"same": [ALIAS], "other": [ALIAS + " blade"]}, public_only=False)
        app.state.catalog_service.article_disambiguation["same"] = HINTS
        return app

    root = book("eldenring", "测试高台")
    child = book("convergence", "测试塔楼")
    root.state.dataset_apps["convergence"] = child
    books = ["eldenring", "convergence"]
    with TestClient(root, **DIRECT) as client:
        for public in (False, True, False, True):
            result = _read(client, "entry-suggestions", public, datasets=books, query=ALIAS, limit=2)
            assert [(row["dataset"], row["id"]) for row in result["items"]] == [
                (key, "other" if public else "same") for key in books
            ]
            rows = _read(client, "entry-suggestions", public, datasets=books, query="Test Spire")["items"]
            assert [row["name"] for row in rows] == ["测试高台", "测试塔楼"]
            for row in rows:
                if public:
                    _no_hints(row)
                else:
                    assert row["hint"] == HINTS["zh"] and row["hint_en"] == HINTS["en"]
        replacement = book("convergence", "换版高台")
        child.state.catalog_service = replacement.state.catalog_service
        result = _read(client, "entry-suggestions", datasets=books, query="测试塔楼")
        assert result["items"] == []
        assert _read(client, "entry-suggestions", datasets=books, query="换版高台")["items"][0]["id"] == "same"
        root.state.dataset_apps["convergence"] = root
        assert _read(client, "entry-suggestions", datasets=books, query=ALIAS)["unavailable"] == ["convergence"]


def test_delayed_or_replaced_anchors_never_expand_public_place_names(dataset, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    app = dataset("eldenring", [_row("spot", "星港", "Star Port", kind="location")],
                  anchors={"spot": [ALIAS]}, public_only=False)
    service = app.state.search_service
    loaded = service.retrievers
    service.retrievers = {}
    with TestClient(app, **DIRECT) as client:
        def suggest(text, public):
            return _read(client, "entry-suggestions", public, datasets=["eldenring"], query=text)["items"]

        assert suggest("Star Port", True)
        assert not suggest(ALIAS, False)
        service.retrievers = loaded
        assert suggest(ALIAS, False) and not suggest(ALIAS, True)
        service.serving_dataset_id = "convergence"
        assert not suggest(ALIAS, False)
        service.serving_dataset_id = "eldenring"
        loaded["structured"]._anchor_values = {"spot": (("New spelling", ""),)}
        assert not suggest(ALIAS, False)
        assert suggest("New spelling", False) and not suggest("New spelling", True)

"""Exercise live catalogue changes without opening a listener or a private index."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import replace
import gc
import os
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import quote
import weakref

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from elden_rag.application import SearchService
from elden_rag.application.diff_presentation import project_public_dataset_diff_dict
from elden_rag.config import Profile
from elden_rag.domain.entry_detail import EntryDetail
from elden_rag.interfaces import catalog_routes, datasets, entry_suggestions, public_detail, seo_discovery, seo_pages
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.datasets import _bind_replacements
from elden_rag.interfaces.seo_urls import PublicCatalog
from elden_rag.storage import ReadOnlyRepository
from tests.rag.ingest.test_entry_suggestions import _request, _row, dataset
from tests.rag.interfaces.test_dataset_comparisons import mounted, package, review
from tests.rag.interfaces.test_public_dataset_media import _rows, registry
from tests.rag.interfaces.test_public_entry_chapters import _catalog_site, _detail, _diff
from tests.rag.interfaces.test_seo_publication import _ID, _MOD, _multisite
from tests.rag.release.test_wiki_recovery import BASE, MOD, OTHER, SWORD, _mount, _release

pytestmark = pytest.mark.synthetic_contract
DIRECT = {"base_url": "http://127.0.0.1", "client": ("127.0.0.1", 4567)}


@pytest.mark.parametrize("faults", [(), ("b",), ("c", "b")])
def test_unstarted_datasets_close_in_reverse_and_keep_first_error(faults):
    calls = []
    errors = {name: OSError(name) for name in faults}

    def child(name):
        app = FastAPI()

        def close_catalog():
            calls.append((name, "catalog"))
            if name in errors:
                raise errors[name]

        app.state.catalog_service = SimpleNamespace(close=close_catalog)
        app.state.search_service = SimpleNamespace(close=lambda: calls.append((name, "search")))
        return app

    children = (child(name) for name in "abc")
    if errors:
        with pytest.raises(OSError) as exc:
            datasets.close_unstarted_datasets(children)
        assert exc.value is errors[faults[0]]
        if len(faults) > 1:
            assert exc.value.__cause__.exceptions == (errors[faults[1]],)
    else:
        datasets.close_unstarted_datasets(children)
    assert calls == [(name, resource) for name in "cba" for resource in ("catalog", "search")]
    datasets.close_unstarted_datasets(iter(()))


def test_unstarted_dataset_restores_borrowed_service_before_closing_readers():
    calls = []
    child = FastAPI()

    def restore():
        calls.append("restore")
        raise OSError("restore")

    child.state.release_service_binding = restore
    child.state.detail_projection_service = SimpleNamespace(close=lambda: calls.append("detail"))
    child.state.search_service = SimpleNamespace(close=lambda: calls.append("search"))
    with pytest.raises(OSError, match="restore"):
        datasets.close_unstarted_datasets([child])
    assert calls == ["restore", "detail", "search"]


@pytest.mark.parametrize("fails", [False, True])
def test_original_mounted_readers_own_the_entire_child_release(monkeypatch, fails):
    calls = []
    failure = OSError("original reader")
    children = [FastAPI(), FastAPI()]

    def release(child, *, owned):
        calls.append((child, owned))
        if fails and child is children[1]:
            raise failure

    def unexpected(*_):
        pytest.fail("the mounted reader callback already owns this resource")

    monkeypatch.setattr(datasets, "release_visual_services", unexpected)
    for child in children:
        child.state.release_mounted_readers = release
        child.state.release_service_binding = unexpected
        child.state.search_service = SimpleNamespace(close=unexpected)
    if fails:
        with pytest.raises(OSError) as exc:
            datasets.close_unstarted_datasets(children)
        assert exc.value is failure
    else:
        datasets.close_unstarted_datasets(children)
    assert calls == [(children[1], True), (children[0], True)]


def test_retaining_a_catalog_endpoint_does_not_keep_its_icon_index(monkeypatch):
    indexes = []
    factory = catalog_routes.IconTextIndex

    def index():
        instance = factory()
        indexes.append(weakref.ref(instance))
        return instance

    def install():
        app = FastAPI()
        app.state.dataset_id = "eldenring"
        app.state.icon_search = None
        catalog_routes.install_catalog_routes(app)
        assert indexes[-1]() is not None
        return next(route.endpoint for route in app.routes if getattr(route, "path", None) == "/v1/icon-search")

    monkeypatch.setattr(catalog_routes, "IconTextIndex", index)
    monkeypatch.setattr(catalog_routes, "install_visual_services", lambda *_args, **_kwargs: None)
    endpoints = [install(), install()]
    gc.collect()
    assert len(endpoints) == len(indexes) == 2
    assert all(ref() is None for ref in indexes)


def test_warm_suggestions_filter_withdrawals_before_the_requested_limit(dataset):
    app = dataset("eldenring", [_row("a", "银剑"), _row("b", "银剑二式")])
    with TestClient(app) as client:
        assert _request(client, "银剑", limit=1)["items"][0]["id"] == "a"
        members = app.state.catalog_service.member_ids
        original = members.pop("a")
        assert [item["id"] for item in _request(client, "银剑", limit=1)["items"]] == ["b"]
        members["a"] = original
        assert _request(client, "银剑", limit=1)["items"][0]["id"] == "a"
        titles = app.state.catalog_service.article_names
        title = titles.pop("a")
        assert [item["id"] for item in _request(client, "银剑", limit=1)["items"]] == ["b"]
        titles["a"] = "已更名"
        assert [item["id"] for item in _request(client, "银剑", limit=1)["items"]] == ["b"]
        titles["a"] = title
        assert _request(client, "银剑", limit=1)["items"][0]["id"] == "a"


def test_warm_alias_rechecks_its_actual_member_and_live_spelling_before_limiting(dataset):
    app = dataset("eldenring", [
        _row("boss", "黑骑士", kind="boss", identity_id="same"),
        _row("primary", "尤基", kind="character", identity_id="same", identity_primary=True),
        _row("second", "骑士长", "Rider of Dawn"),
    ], anchors={"boss": ["Rider"]})
    catalog = app.state.catalog_service
    anchors = app.state.search_service.retrievers["structured"]._anchor_values
    with TestClient(app) as client:
        def first():
            return _request(client, "rider", limit=1)["items"][0]["id"]

        assert first() == "primary"
        for mapping, key, value in (
            (catalog.member_ids, "primary", ("primary",)),
            (anchors, "boss", (("Other Name", "other"),)),
        ):
            with pytest.MonkeyPatch.context() as patch:
                patch.setitem(mapping, key, value)
                assert first() == "second"
                assert _request(client, "尤基")["items"][0]["id"] == "primary"
            assert first() == "primary"


def test_warm_public_suggestions_honor_live_visibility_and_next_best_spelling(dataset):
    app = dataset("eldenring", [
        _row("first", "银剑", "Moonlit Sword"),
        _row("next", "银剑二式", "Moon Two"),
    ], anchors={"first": ["Moon"]})
    catalog = app.state.catalog_service
    row = next(item for item in catalog._sorted_rows if item["id"] == "first")
    anchors = app.state.search_service.retrievers["structured"]._anchor_values
    with TestClient(app) as client:
        def ids():
            return [item["id"] for item in _request(client, "Moon", limit=2)["items"]]

        assert ids() == ["first", "next"]
        with pytest.MonkeyPatch.context() as patch:
            patch.setitem(anchors, "first", (("Other", "other"),))
            assert ids() == ["next", "first"]
        assert ids() == ["first", "next"]
        for field, value in (("revoked", True), ("availability", "unavailable"), ("visibility", "local_only")):
            with pytest.MonkeyPatch.context() as patch:
                patch.setitem(row, field, value)
                assert ids() == ["next"]
                assert _request(client, "银剑", limit=1)["items"][0]["id"] == "next"
            assert ids() == ["first", "next"]


def test_partial_edition_withdrawal_clears_both_replacement_directions(tmp_path):
    with _mount(_release(tmp_path, "new")) as client:
        app = client.app
        base = app.state.catalog_service
        child = app.state.dataset_apps[MOD]
        guide = child.state.catalog_service
        # Isolate the delivery of one already reviewed pair from evidence extraction.
        child.state.mod_items = {OTHER: object()}
        base.replacements_for = lambda *_: {OTHER: SWORD}
        base.article_names_en[SWORD] = "Base sword"
        guide.article_names_en[OTHER] = "Mod sword"
        _bind_replacements(app)
        path = f"/v1/entries/{SWORD}/detail"
        assert client.get(path).json()["replacements"][0]["entity_id"] == OTHER
        for mapping, removed in (
            (app.state.dataset_publications, MOD), (guide.member_ids, OTHER),
            (guide.article_names, OTHER), (base.member_ids, SWORD), (app.state.dataset_apps, MOD),
        ):
            with pytest.MonkeyPatch.context() as patch:
                patch.delitem(mapping, removed)
                assert not app.state.mod_replacements.get(SWORD)
                assert not child.state.mod_replacements.get(OTHER)
                assert not client.get(path).json().get("replacements")
            assert client.get(path).json()["replacements"][0]["entity_id"] == OTHER


def test_reviewed_replacement_drops_both_detail_links_when_either_label_changes(tmp_path):
    with _mount(_release(tmp_path, "new")) as client:
        root = client.app
        child = root.state.dataset_apps[MOD]
        base, guide = root.state.catalog_service, child.state.catalog_service
        child.state.mod_items = {OTHER: object()}
        base.replacements_for = lambda *_: {OTHER: SWORD}
        base.article_names_en[SWORD] = "Base sword"
        guide.article_names_en[OTHER] = "Mod sword"
        _bind_replacements(root)
        # The stand-in card is used only for the verified mapping, never as a response DTO.
        child.state.mod_items = {}

        def pair():
            def targets(url):
                response = client.get(url)
                assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
                return [row["entity_id"] for row in response.json().get("replacements", ())]

            return targets(f"/v1/entries/{SWORD}/detail"), targets(f"/datasets/{MOD}/v1/entries/{OTHER}/detail")

        assert pair() == ([OTHER], [SWORD])
        for catalog, eid in ((base, SWORD), (guide, OTHER)):
            for names in (catalog.article_names, catalog.article_names_en):
                with pytest.MonkeyPatch.context() as change:
                    change.setitem(names, eid, "unreviewed label")
                    assert pair() == ([], [])
                assert pair() == ([OTHER], [SWORD])


def test_standalone_catalogue_checks_both_readers_without_a_registry(tmp_path, monkeypatch):
    root = _release(tmp_path, "new").root
    for key in tuple(os.environ):
        if key.startswith("ELDEN_RAG_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("ELDEN_RAG_DATA_ROOT", str(root / BASE))
    with ReadOnlyRepository.open_current(root / BASE / "rag") as reader, closing(
        SearchService(reader, profile=Profile.LOCAL_FULL)
    ) as service:
        app = create_app(
            service, output_root=root / BASE / "rag", detail_output_root=root / BASE / "detail",
            config_path=root / BASE / "local-full.toml", project_root=root,
            mcp_enabled=False, mcp_http_enabled=False, ui_enabled=False,
        )
        assert app.state.dataset_binding.publication is None
        detail = app.state.detail_projection_service.repository
        assert detail is not reader
        with TestClient(app, headers={"Via": "edge"}, **DIRECT) as client:
            def visibility():
                choices = [
                    client.get("/v1/datasets" + suffix).json()["datasets"][0]
                    for suffix in ("", "?include_unavailable=true")
                ]
                suggestions = client.post("/v1/entry-suggestions", json={"query": "Moon", "datasets": [BASE]})
                return (
                    choices[0]["available"], choices[1]["available"], "catalog_summary" in choices[1],
                    SWORD in suggestions.text, "/entries/" in client.get("/llms.txt").text,
                    quote(SWORD, safe="") in client.get("/sitemap.xml").text,
                )

            assert visibility() == (True,) * 6
            for repo in (reader, detail):
                for key, value in (("withdrawn", True), ("options", {"revoked": True})):
                    with monkeypatch.context() as patch:
                        patch.setitem(repo._current_manifest, key, value)
                        assert visibility() == (False,) * 6
                    assert visibility() == (True,) * 6


def test_warm_selector_and_seo_drop_either_changed_reader_and_release_endpoints(tmp_path):
    def exercise():
        with _mount(_release(tmp_path, "new")) as client:
            root = client.app
            child = root.state.dataset_apps[MOD]
            retained = [r.endpoint for r in root.routes if getattr(r, "path", None) in {
                "/sitemap.xml", "/sitemap-{target}.xml", "/llms.txt", "/v1/datasets",
            }]
            assert len(retained) == 4
            prefix = f"/datasets/{MOD}"

            def available():
                rows = client.get("/v1/datasets?include_unavailable=true").json()["datasets"]
                return next(row["available"] for row in rows if row["id"] == MOD)

            assert available() and prefix in client.get("/llms.txt").text
            assert client.get(f"/sitemap-{MOD}.xml").status_code == 200
            for service in (child.state.search_service, child.state.detail_projection_service):
                manifest = service.repository._current_manifest
                for field, value in (("revoked", True), ("withdrawn", True), ("options", {"revoked": True}),
                                     ("database_sha256", "0" * 64), ("active_build_id", None)):
                    with pytest.MonkeyPatch.context() as patch:
                        patch.setitem(manifest, field, value)
                        assert not available()
                        assert prefix not in client.get("/llms.txt").text
                        assert client.get(f"/sitemap-{MOD}.xml").status_code == 503
                        assert client.get(prefix + "/v1/health").status_code == 404
                    assert available() and client.get(prefix + "/v1/health").status_code == 200
            return retained, [weakref.ref(x) for x in (
                root, root.state, root.state.sitemaps, child, child.state, child.state.catalog_service,
                child.state.search_service.repository, child.state.detail_projection_service.repository,
            )]

    endpoints, refs = exercise()
    gc.collect()
    assert endpoints and not [type(ref()).__name__ for ref in refs if ref() is not None]


@pytest.mark.parametrize("change", ["removed", "member", "service", "equivalent"])
def test_indexed_icon_reference_requires_the_live_destination_grant(tmp_path, monkeypatch, change):
    from tests.rag.interfaces.test_indexed_icon_search import _TARGET, _atlas, _ids, _ref

    with _atlas(tmp_path) as client:
        state = client.app.state.dataset_apps["coast"].state
        grants = state.indexed_icon_sources
        source, members = grants[BASE]
        search = state.icon_search.search_reference
        body = {"reference": _ref(), "limit": 1}

        def read():
            return client.post(_TARGET, json=body, headers={"Via": "edge"})

        baseline = read()
        assert baseline.status_code == 200 and _ids(baseline.json()["cards"]) == [["shared", "grouped"]]
        with monkeypatch.context() as patch:
            def rebind(**kwargs):
                cards = search(**kwargs)
                new = dict(grants)
                if change == "removed":
                    del new[BASE]
                elif change == "member":
                    new[BASE] = (source, frozenset(members) - {"shared"})
                elif change == "service":
                    new[BASE] = (SimpleNamespace(manifest=source.manifest), members)
                else:
                    new[BASE] = (source, frozenset(members))
                patch.setattr(state, "indexed_icon_sources", new)
                return cards

            observed = Mock(side_effect=rebind)
            patch.setattr(state.icon_search, "search_reference", observed)
            result = read()
            observed.assert_called_once()
            if change == "equivalent":
                assert result.status_code == 200 and result.json() == baseline.json()
            else:
                assert result.status_code == 422 and "cards" not in result.json()
                assert "no-store" in result.headers["cache-control"]
        assert read().json() == baseline.json()


def test_name_only_icon_hint_never_queries_the_private_index_or_serves_cards(tmp_path, monkeypatch):
    from tests.rag.interfaces.test_icon_text_search import _catalog
    from tests.rag.interfaces.test_indexed_icon_search import _TARGET, _atlas, _ids, _ref

    with closing(_catalog()) as catalog, _atlas(tmp_path, coast_catalog=catalog) as client, TestClient(
        client.app, **DIRECT,
    ) as local:
        state = client.app.state.dataset_apps["coast"].state
        payload = {"reference": _ref(), "query": "曜轮 amber", "limit": 1}
        baseline = local.post(_TARGET, json=payload)
        assert baseline.status_code == 200 and _ids(baseline.json()["cards"]) == [["grouped"]]
        with monkeypatch.context() as patch:
            patch.setattr(catalog.repository, "public_only", True)
            blocked = Mock(side_effect=AssertionError("name-only catalogue read the image or text index"))
            patch.setattr(state.icon_search, "search_reference", blocked)
            patch.setattr(state.icon_text_index, "match", blocked)
            patch.setattr(catalog, "eligible_entity_ids", blocked)
            for hint in ("曜轮 amber", "Star Ring"):
                result = local.post(_TARGET, json={**payload, "query": hint})
                assert result.status_code == 200 and result.json()["cards"] == []
                assert "no-store" in result.headers["cache-control"]
            assert local.post(_TARGET, json={"reference": _ref()}).status_code == 503
            blocked.assert_not_called()
        assert local.post(_TARGET, json=payload).json() == baseline.json()


def test_unavailable_image_manifest_removes_links_and_counts_but_preserves_text(tmp_path, monkeypatch):
    release = _release(tmp_path, "new")
    with _mount(release) as client:
        store = client.app.state.entry_images
        check = Mock(wraps=store.check_current)
        monkeypatch.setattr(store, "check_current", check)

        def view(headers, available):
            assert client.get(release.media_path, headers=headers).status_code == (200 if available else 404)
            for path, data in (
                ("/v1/datasets?include_unavailable=true", None),
                ("/v1/catalog", {"types": ["weapon"]}),
                ("/v1/search?view=player", {"query": "Moonveil"}),
                ("/v1/entry-suggestions", {"query": "Moon", "datasets": ["eldenring"]}),
                ("/v1/entries/summary", {"entity_ids": [SWORD]}),
                (f"/v1/entries/{SWORD}/detail", None),
                (f"/entries/{SWORD}", None),
            ):
                check.reset_mock()
                response = (client.get(path, headers=headers) if data is None
                            else client.post(path, headers=headers, json=data))
                assert response.status_code == 200
                check.assert_called_once()
                if path.startswith("/v1/datasets"):
                    row = response.json()["datasets"][0]
                    assert row["available"] and row["catalog_summary"]["illustrated"] == (2 if available else 0)
                    assert bool(row["capabilities"].get("similar_icons")) is available
                else:
                    assert "名刀月隐" in response.text
                    assert ("/media/entry-images/" in response.text) is available
                    if path == "/v1/catalog":
                        assert response.json()["total"] == 2
                        assert response.json()["illustrated"] == (2 if available else 0)

        for headers in ({}, {"Via": "edge"}):
            view(headers, True)
            check.side_effect = OSError("manifest unavailable")
            view(headers, False)
            check.side_effect = None
            view(headers, True)

            for method in ("file", "get"):
                read = getattr(store, method)
                with monkeypatch.context() as patch:
                    def detach(*args, **kwargs):
                        result = read(*args, **kwargs)
                        patch.setattr(client.app.state, "entry_images", None)
                        return result

                    patch.setattr(store, method, detach)
                    if method == "file":
                        stale = client.get(release.media_path, headers=headers)
                    else:
                        stale = client.post("/v1/entries/summary", json={"entity_ids": [SWORD]}, headers=headers)
                    assert client.app.state.entry_images is None
                    assert stale.status_code == 503 and "no-store" in stale.headers["cache-control"]
                    assert "/media/entry-images/" not in stale.text
            view(headers, True)


def test_root_suggestions_respect_each_child_reader_and_recover_locally(dataset, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    root = dataset("eldenring", [_row("a", "银剑")], anchors={"a": ["Moon"]}, public_only=False)
    key = "coast-guide"
    child = dataset(key, [_row("b", "银剑")], anchors={"b": ["Moon"]}, public_only=False)
    child.state.catalog_service.public_names_only = True
    child.state.search_service.repository = SimpleNamespace(public_only=False)
    root.state.dataset_apps = {key: child}
    with TestClient(root, **DIRECT) as client, TestClient(child, **DIRECT) as direct:
        def ids():
            return [item["id"] for item in _request(client, "Moon", ["eldenring", key])["items"]]

        assert ids() == ["a", "b"]
        child.state.search_service.repository.public_only = True
        assert not _request(direct, "Moon", [key])["items"]
        assert ids() == ["a"]
        assert _request(client, "银剑", [key])["items"][0]["id"] == "b"
        child.state.search_service.repository.public_only = False
        assert ids() == ["a", "b"]
        child.state.catalog_service.repository.public_only = True
        assert not _request(direct, "Moon", [key])["items"]
        assert ids() == ["a"]
        assert _request(client, "银剑", [key])["items"][0]["id"] == "b"
        child.state.catalog_service.repository.public_only = False
        assert ids() == ["a", "b"]
        root.state.catalog_service.repository.public_only = True
        assert ids() == ["a"]
        root.state.catalog_service.repository.public_only = False
        assert ids() == ["a", "b"]


@pytest.mark.parametrize("change", ["detach", "close", "public", "spelling"])
def test_suggestions_discard_a_late_withdrawal_and_refill_from_the_other_dataset(dataset, monkeypatch, change):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    root = dataset("eldenring", [_row("next", "Moon Sword")], public_only=False)
    key = "coast-guide"
    child = dataset(key, [_row("first", "银剑")], anchors={"first": ["Moon"]}, public_only=False)
    child.state.catalog_service.public_names_only = True
    root.state.dataset_apps[key] = child
    original = entry_suggestions._item
    with TestClient(root, **DIRECT) as client:
        def hits():
            return [i["id"] for i in _request(client, "Moon", [key, "eldenring"], limit=1)["items"]]

        assert hits() == ["first"]
        with monkeypatch.context() as patch:
            def withdraw(site, catalog, entry, **kwargs):
                result = original(site, catalog, entry, **kwargs)
                if site is child:
                    if change == "detach":
                        patch.delitem(root.state.dataset_apps, key)
                    elif change == "public":
                        patch.setattr(catalog.repository, "public_only", True)
                    elif change == "spelling":
                        aliases = site.state.search_service.retrievers["structured"]._anchor_values
                        patch.setitem(aliases, "first", (("Other", "other"),))
                    else:
                        patch.setattr(catalog, "_closed", True)
                return result

            patch.setattr(entry_suggestions, "_item", withdraw)
            assert hits() == ["next"]
        assert hits() == ["first"]


@pytest.mark.parametrize("change", ["member", "spelling", "visibility"])
def test_late_withdrawal_refills_the_page_within_one_dataset(dataset, monkeypatch, change):
    app = dataset("eldenring", [
        _row("first", "银剑", "Moonlit Sword"), _row("next", "月轮", "Moon Two"),
    ], anchors={"first": ["Moon"]})
    catalog = app.state.catalog_service
    row = next(row for row in catalog._sorted_rows if row["id"] == "first")
    aliases = app.state.search_service.retrievers["structured"]._anchor_values
    original = entry_suggestions._item
    with TestClient(app) as client:
        def ids():
            page = _request(client, "Moon", limit=1)
            assert not page["unavailable"]
            return [item["id"] for item in page["items"]]

        assert ids() == ["first"]
        with monkeypatch.context() as patch:
            def withdraw(site, catalog, entry, **kwargs):
                result = original(site, catalog, entry, **kwargs)
                if entry.id == "first":
                    if change == "member":
                        patch.delitem(catalog.member_ids, "first")
                    elif change == "spelling":
                        patch.setitem(aliases, "first", (("Other", "other"),))
                    else:
                        patch.setitem(row, "withdrawn", True)
                return result

            patch.setattr(entry_suggestions, "_item", withdraw)
            assert ids() == ["next"]
        assert ids() == ["first"]


@pytest.mark.parametrize("picker", [False, True])
def test_picker_downgrades_detached_mounts_and_restores_only_the_original(registry, picker):
    with TestClient(registry, **DIRECT) as client:
        key = "full-guide"
        original = _rows(client, picker)
        child = registry.state.dataset_apps.pop(key)
        missing = _rows(client, picker)
        assert not missing[key]["available"]
        assert not any(missing[key]["capabilities"].values())
        assert "catalog_summary" not in missing[key] and "mod_collection" not in missing[key]
        assert key not in missing["eldenring"]["capabilities"]["indexed_icon_sources"]
        registry.state.dataset_apps[key] = child
        assert _rows(client, picker) == original


def test_picker_checks_visibility_per_child_and_retries_unavailable_summaries(registry):
    key = "full-guide"
    child = registry.state.dataset_apps[key]
    catalog = child.state.catalog_service
    summary = catalog.summary

    def broken():
        raise OSError("private path")

    with TestClient(registry, **DIRECT) as client:
        catalog.summary = broken
        assert "catalog_summary" not in _rows(client, True)[key]
        catalog.summary = summary
        assert _rows(client, True)[key]["catalog_summary"]["total"] == 7
        child.state.search_service.repository.public_only = True
        catalog.public_names_only = True
        visible = _rows(client, True)
        assert visible[key]["capabilities"]["catalog_names_only"]
        assert "mod_collection" not in visible[key]
        assert key not in visible["eldenring"]["capabilities"]["indexed_icon_sources"]
        assert visible["eldenring"]["capabilities"]["icon_search"]
        child.state.search_service.repository.public_only = False
        assert _rows(client, True)[key]["mod_collection"]["with_facts"] == 4


@pytest.mark.parametrize("change", ["unmount", "close", "build"])
def test_picker_discards_an_earlier_summary_withdrawn_while_reading_another(registry, monkeypatch, change):
    key = "coast"
    affected = registry.state.dataset_apps[key].state.catalog_service
    last = registry.state.dataset_apps["full-guide"].state.catalog_service
    summary = last.summary
    with TestClient(registry, **DIRECT) as client:
        baseline = _rows(client, True)
        assert baseline[key]["available"] and "catalog_summary" in baseline[key]
        with monkeypatch.context() as patch:
            def during_read():
                if change == "unmount":
                    patch.delitem(registry.state.dataset_apps, key)
                elif change == "close":
                    patch.setattr(affected, "_closed", True, raising=False)
                else:
                    patch.setattr(affected, "build_id", "newer")
                return summary()

            patch.setattr(last, "summary", during_read)
            rows = _rows(client, True)
            assert not rows[key]["available"] and "catalog_summary" not in rows[key]
            assert key not in rows["eldenring"]["capabilities"]["indexed_icon_sources"]
            assert rows["full-guide"]["catalog_summary"] == baseline["full-guide"]["catalog_summary"]
        assert _rows(client, True) == baseline


def test_picker_never_reads_a_later_summary_after_its_mount_was_withdrawn(registry, monkeypatch):
    key = "full-guide"
    base = registry.state.catalog_service
    summary = base.summary
    child = registry.state.dataset_apps[key].state.catalog_service
    with TestClient(registry, **DIRECT) as client:
        baseline = _rows(client, True)
        with monkeypatch.context() as patch:
            def withdraw():
                patch.delitem(registry.state.dataset_apps, key)
                return summary()

            patch.setattr(base, "summary", withdraw)
            observed = Mock(wraps=child.summary)
            patch.setattr(child, "summary", observed)
            rows = _rows(client, True)
            observed.assert_not_called()
            assert not rows[key]["available"] and "catalog_summary" not in rows[key]
        assert _rows(client, True) == baseline


def test_picker_checks_each_index_source_once_and_rechecks_the_next_request(registry, monkeypatch):
    mounts = {"eldenring": registry, **registry.state.dataset_apps}
    checked, permissions = Counter(), Counter()
    available = datasets.DatasetBinding.catalog_available
    public = datasets.public_only_reader

    def track_binding(binding):
        checked[binding.key] += 1
        return available(binding)

    def track_policy(app):
        permissions[app.state.catalog_service.build_id] += 1
        return public(app)

    monkeypatch.setattr(datasets.DatasetBinding, "catalog_available", track_binding)
    monkeypatch.setattr(datasets, "public_only_reader", track_policy)
    with TestClient(registry, **DIRECT) as client:
        for index, restricted in enumerate((False, True, False), 1):
            mounts["full-guide"].state.search_service.repository.public_only = restricted
            caps = _rows(client, True)["eldenring"]["capabilities"]
            assert ("full-guide" in caps["indexed_icon_sources"]) is not restricted
            assert checked == permissions == Counter(dict.fromkeys(mounts, index))


@pytest.mark.parametrize("key", ["eldenring", "coast"])
def test_picker_withholds_closed_and_changed_projections_even_if_they_remain_registered(registry, key):
    app = registry if key == "eldenring" else registry.state.dataset_apps[key]
    catalog = app.state.catalog_service
    with TestClient(registry, **DIRECT) as client:
        baseline = _rows(client, True)
        for name, value in (("build_id", "other"), ("_closed", True)):
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(catalog, name, value, raising=False)
                rows = _rows(client, True)
                assert not rows[key]["available"] and "catalog_summary" not in rows[key]
                peer = "coast" if key == "eldenring" else "eldenring"
                assert key not in rows[peer]["capabilities"]["indexed_icon_sources"]
            assert _rows(client, True) == baseline


@pytest.mark.parametrize("failure", ["unmount", "edition", "closed", "detail", "replaced"])
@pytest.mark.parametrize("key", ["first", "second"])
def test_comparison_drops_only_the_invalid_side_after_use(tmp_path, failure, key):
    plan = review()
    app, _ = mounted(plan, *package(tmp_path, plan))
    path = "/v1/dataset-comparisons?entity_id="
    with closing(app.state.comparison_store), TestClient(app) as client:
        baseline = client.get(path + "sword").json()["items"]
        assert len(baseline) == 3
        child = app.state.dataset_apps[key]
        with pytest.MonkeyPatch.context() as patch:
            if failure == "unmount":
                patch.delitem(app.state.dataset_apps, key)
            elif failure == "edition":
                pub = app.state.dataset_publications[key]
                patch.setitem(app.state.dataset_publications, key, pub.model_copy(update={"detail_sha256": "e" * 64}))
            elif failure == "closed":
                patch.setattr(child.state.catalog_service, "_closed", True, raising=False)
            elif failure == "detail":
                patch.setattr(child.state, "detail_enabled", False)
            else:
                patch.setattr(child.state, "catalog_service", SimpleNamespace(article_names={"blade": "unbound"}))
            assert client.get(path + "sword").json()["items"] == [
                row for row in baseline if row["target"]["dataset_id"] != key
            ]
            response = client.get(f"/datasets/{key}" + path + ("blade" if key == "first" else "other"))
            assert response.status_code in (404, 503)
            assert response.headers["cache-control"] == "private, no-store"
        restored = client.get(path + "sword")
        assert restored.json()["items"] == baseline
        assert restored.headers["cache-control"] == "private, no-store"


@pytest.mark.parametrize("change", ["member", "edition", "restored_target", "source"])
def test_comparisons_recheck_both_sides_after_reading_labels(tmp_path, monkeypatch, change):
    plan = review()
    app, _ = mounted(plan, *package(tmp_path, plan))
    route = "/v1/dataset-comparisons?entity_id=sword"
    with closing(app.state.comparison_store), TestClient(app) as client:
        view = app.state.comparison_view
        labels = view._label
        baseline = client.get(route).json()["items"]
        assert len(baseline) == 3
        first, second = (app.state.dataset_apps[key].state.catalog_service for key in ("first", "second"))
        with monkeypatch.context() as patch:
            def withdraw(address, *, removed=False):
                label = labels(address, removed=removed)
                if removed:
                    if change == "edition":
                        patch.delitem(app.state.dataset_publications, "first")
                    elif change == "member":
                        patch.delitem(first.article_names, "blade")
                    elif change == "restored_target":
                        patch.setitem(second.article_names, "gone", "available again")
                    else:
                        patch.delitem(app.state.catalog_service.article_names, "sword")
                return label

            patch.setattr(view, "_label", withdraw)
            response = client.get(route)
            assert "no-store" in response.headers["cache-control"]
            if change == "source":
                assert response.status_code == 404 and "blade" not in response.text
            else:
                expected = {"member": baseline[1:], "edition": baseline[2:], "restored_target": baseline[:2]}
                assert response.status_code == 200 and response.json()["items"] == expected[change]
        assert client.get(route).json()["items"] == baseline


def test_no_comparison_or_removal_without_the_current_base(tmp_path):
    plan = review()
    app, _ = mounted(plan, *package(tmp_path, plan))
    path = "/v1/dataset-comparisons?entity_id="
    with closing(app.state.comparison_store), TestClient(app) as client:
        assert len(client.get(path + "sword").json()["items"]) == 3
        app.state.dataset_publications.pop("eldenring")
        for url in (path + "sword", "/datasets/first" + path + "blade"):
            response = client.get(url)
            assert response.status_code == 503 and "sword" not in response.text
            assert response.headers["cache-control"] == "private, no-store"


def test_search_and_catalog_require_both_original_registrations(tmp_path):
    with _mount(_release(tmp_path, "new")) as client:
        root = client.app
        for key, prefix, denied in (("eldenring", "", 503), (MOD, f"/datasets/{MOD}", 404)):
            endpoints = [(prefix + "/v1/catalog", {"types": ["weapon"]}),
                         (prefix + "/v1/search", {"query": "名刀月隐"})]
            for url, body in endpoints:
                assert SWORD in client.post(url, json=body).text
            with pytest.MonkeyPatch.context() as patch:
                patch.delitem(root.state.dataset_publications, key)
                for url, body in endpoints:
                    response = client.post(url, json=body)
                    assert response.status_code == denied and SWORD not in response.text
                    assert response.headers["cache-control"] == "private, no-store"
            for url, body in endpoints:
                assert SWORD in client.post(url, json=body).text


@pytest.mark.parametrize("surface", ["projection", "zh", "en"])
@pytest.mark.parametrize("loss", ["source", "member", "edition"])
def test_base_reference_must_survive_the_entire_public_projection(monkeypatch, surface, loss):
    raw = _detail()
    section = _diff()
    data = section["data"]
    section["data"] = project_public_dataset_diff_dict({**data, "diff_items": data["diff_items"][:1]})
    raw["sections"].append(section)
    detail = EntryDetail.model_validate(raw)
    source = detail.entry.entity_id
    target = data["paired_entity_id"]
    allowed = {source: True, target: True}
    visible = Mock(side_effect=allowed.__contains__)
    dataset = data["dataset_id"]
    app = FastAPI()
    state = app.state
    state.dataset_id = dataset
    state.catalog_service = SimpleNamespace(member_ids={source: (source,)}, build_id=detail.build_id)
    state.knowledge_facade = SimpleNamespace(get_entry_detail=lambda _: detail)
    owner = PublicCatalog(dataset, baseline="v1", entry_visible=allowed.__contains__)
    state.public_catalogs = (owner, PublicCatalog(BASE, release="v1", entry_visible=visible))
    seo_pages.install_seo_routes(app, dataset_id=dataset)
    path = "/entries/" + quote(source, safe="") + "?lang=" + surface
    with TestClient(app) as client:
        def read():
            if surface == "projection":
                result = public_detail.public_detail(state, source, detail)
                return result.model_dump_json() if result is not None else ""
            response = client.get(path)
            if response.status_code != 200:
                assert response.status_code == 503 and "no-store" in response.headers["cache-control"]
            return response.text

        assert "77777" in read()
        assert [call.args for call in visible.call_args_list] == [(target,), (target,)]
        with monkeypatch.context() as patch:
            module, name = ((public_detail, "_chapter_data") if surface == "projection"
                            else (seo_pages, "_render_shell"))
            render = getattr(module, name)

            def change(*args, **kwargs):
                result = render(*args, **kwargs)
                if not args or args[0] == "dataset_diff":
                    if loss in {"source", "member"}:
                        patch.delitem(allowed, source if loss == "source" else target)
                    else:
                        patch.setattr(state, "public_catalogs", (owner, PublicCatalog(BASE, release="v2")))
                return result

            patch.setattr(module, name, change)
            value = read()
            assert "77777" not in value and "Paired Blade" not in value and "对应剑" not in value
        assert "77777" in read()


@pytest.mark.parametrize("path", ["/entries/", "/entries/current", "/entries/current?lang=en"])
def test_html_discards_members_withdrawn_before_rendering_finishes(path, monkeypatch):
    app, _ = _catalog_site([{"id": "current", "type": "weapon", "name": "Visible"}])
    catalog = app.state.catalog_service
    with TestClient(app) as client:
        baseline = client.get(path)
        assert baseline.status_code == 200 and "/entries/current" in baseline.text
        with monkeypatch.context() as patch:
            render = seo_pages._render_shell

            def withdraw(**kwargs):
                html = render(**kwargs)
                patch.delitem(catalog.member_ids, "current")
                return html

            patch.setattr(seo_pages, "_render_shell", withdraw)
            response = client.get(path)
            assert response.status_code in {404, 503} and "no-store" in response.headers["cache-control"]
            assert "/entries/current" not in response.text and "Visible" not in response.text
        assert client.get(path).text == baseline.text


def test_sitemap_removes_withdrawn_articles_even_with_unchanged_dictionary_size():
    app, _ = _catalog_site([{"id": "old", "type": "weapon", "name": "Old"}])
    with TestClient(app) as client:
        assert "/entries/old" in client.get("/sitemap.xml").text
        members = app.state.catalog_service.member_ids
        members.pop("old")
        members["new"] = ("new",)
        for url in ("/sitemap.xml", "/sitemap-eldenring.xml"):
            body = client.get(url).text
            assert "/entries/old" not in body and "/entries/new" in body


def test_sitemap_drops_an_edition_changed_during_compression(monkeypatch):
    app, _ = _catalog_site([{"id": "old", "type": "weapon", "name": "Old"}])
    members = app.state.catalog_service.member_ids
    encode = seo_discovery._gzip_shard

    def withdraw(*args):
        data = encode(*args)
        members["old"] = ()
        return data

    with TestClient(app) as client:
        with monkeypatch.context() as patch:
            patch.setattr(seo_discovery, "_gzip_shard", withdraw)
            result = client.get("/sitemap.xml")
            assert result.status_code == 503 and "no-store" in result.headers["cache-control"]
        assert "/entries/old" not in client.get("/sitemap.xml").text
        members["old"] = ("old",)
        assert "/entries/old" in client.get("/sitemap.xml").text


@pytest.mark.parametrize("phase", ["cache", "index"])
def test_sitemap_rechecks_the_source_after_obtaining_the_response(monkeypatch, phase):
    app = _multisite()
    child = app.state.dataset_apps[_MOD]
    for site in (app, child):
        site.state.catalog_service.build_id = "synthetic"
        site.state.catalog_service.member_ids = {_ID: (_ID,)}
    app.state.public_catalogs = seo_discovery.mounted_catalogs(app)
    cache = app.state.sitemaps
    root, other = "/sitemap-eldenring.xml", f"/sitemap-{_MOD}.xml"
    path = root if phase == "cache" else "/sitemap.xml"
    with TestClient(app) as client:
        assert quote(_ID, safe="") in client.get(root).text
        assert quote(_ID, safe="") in client.get(other).text
        other_shard = cache.shards[_MOD, 1]
        with monkeypatch.context() as patch:
            service, name = (cache, "_encoded") if phase == "cache" else (seo_discovery, "_index")
            render = getattr(service, name)

            def withdraw(*args):
                data = render(*args)
                patch.delitem(app.state.dataset_publications, "eldenring")
                return data

            patch.setattr(service, name, withdraw)
            result = client.get(path)
            assert result.status_code == 503 and "no-store" in result.headers["cache-control"]
            assert root not in result.text and quote(_ID, safe="") not in result.text
            assert ("eldenring", 1) not in cache.shards
            assert cache.shards[_MOD, 1] is other_shard
            assert cache.size == sum(map(len, cache.shards.values()))
        assert quote(_ID, safe="") in client.get(root).text


def test_sitemap_uses_the_same_live_link_permission_as_the_directory():
    app, _ = _catalog_site([{"id": "old", "type": "weapon", "name": "Old"}])
    allowed = {"old"}
    app.state.public_catalogs = (replace(app.state.public_catalogs[0], entry_visible=allowed.__contains__),)
    with TestClient(app) as client:
        for visible in (True, False, True):
            if visible:
                allowed.add("old")
            else:
                allowed.clear()
            for path in ("/entries/", "/sitemap.xml", "/sitemap-eldenring.xml"):
                assert ("/entries/old" in client.get(path).text) is visible


def test_targeted_sitemap_preserves_an_unrelated_warm_shard(monkeypatch):
    app = _multisite()
    child = app.state.dataset_apps[_MOD]
    for site in (app, child):
        site.state.catalog_service.build_id = "synthetic"
        site.state.catalog_service.member_ids = {_ID: (_ID,)}
    app.state.public_catalogs = seo_discovery.mounted_catalogs(app)
    encode = Mock(wraps=seo_discovery._gzip_shard)
    monkeypatch.setattr(seo_discovery, "_gzip_shard", encode)
    with TestClient(app) as client:
        path = "/sitemap-eldenring.xml"
        other = f"/sitemap-{_MOD}.xml"
        original = client.get(path)
        assert original.status_code == 200 and quote(_ID, safe="") in original.text
        assert quote(_ID, safe="") in client.get(other).text
        child.state.catalog_service.member_ids[_ID] = ()
        assert quote(_ID, safe="") not in client.get(other).text
        assert client.get(path).content == original.content
        assert encode.call_count == 3


def test_sitemap_rechecks_the_primary_when_only_its_group_changes():
    app, _ = _catalog_site([{"id": "one", "type": "weapon", "name": "One"}])
    members = app.state.catalog_service.member_ids
    with TestClient(app) as client:
        for group in (("one",), ("other",), (), ("one", "other")):
            members["one"] = group
            for url in ("/sitemap.xml", "/sitemap-eldenring.xml"):
                document = client.get(url).text
                assert ("/entries/one" in document) is ("one" in group)
                assert "/entries/other" not in document


@pytest.mark.parametrize("change", ["detached", "withdrawn", "closed"])
def test_navigation_discovery_and_direct_mount_drop_a_withdrawn_edition(change):
    app = _multisite()
    prefix = f"/datasets/{_MOD}/entries/"
    article = quote(_ID, safe="")
    with TestClient(app) as client:
        assert prefix in client.get("/entries/").text
        assert client.get(prefix + article).status_code == 200
        with pytest.MonkeyPatch.context() as patch:
            child = app.state.dataset_apps[_MOD]
            if change == "detached":
                patch.delitem(app.state.dataset_apps, _MOD)
            elif change == "withdrawn":
                patch.delitem(app.state.dataset_publications, _MOD)
            else:
                patch.setattr(child.state.catalog_service, "_closed", True, raising=False)
            for page in ("/llms.txt", "/entries/", "/entries/" + article):
                assert prefix not in client.get(page).text
            for page in (prefix, prefix + article):
                response = client.get(page)
                assert response.status_code in (404, 503)
                assert "no-store" in response.headers["cache-control"]
        assert client.get(prefix + article).status_code == 200

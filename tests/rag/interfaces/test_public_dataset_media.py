"""Request-scoped media policy for discovery and the dataset picker."""
from __future__ import annotations

from copy import deepcopy
import json
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from elden_rag.interfaces import datasets, wiki_topics


pytestmark = pytest.mark.synthetic_contract
_GAMES = ["eldenring", "coast"]
_VISUAL = ("visual_search", "similar_icons", "icon_search")
_GUIDES = {
    "full-guide": (True, True, True),
    "indexed-guide": (False, True, False),
    "plain-guide": (False, False, False),
}
_SOURCES = [*_GAMES, "full-guide", "indexed-guide"]


def _app(key: str, visual: bool = True, indexed: bool = True, matcher: bool = True) -> FastAPI:
    app = FastAPI()
    state = app.state
    state.search_service = SimpleNamespace(repository=SimpleNamespace(public_only=False), vector_retriever=object())
    state.detail_enabled = True
    summary = {"total": 7, "illustrated": 3, "facets": {"types": {}}}
    state.catalog_service = SimpleNamespace(build_id=key, article_names={"visible": "title"}, summary=lambda: summary)
    state.visual_search = object() if visual else None
    if indexed:
        state.entry_images = object()
        icons = Mock(spec=datasets.IconSearchService)
        icons.matcher = object() if matcher else None
        icons.manifest = SimpleNamespace(build=SimpleNamespace(dataset_id=key, detail_build_id=key))
        icons.visual = SimpleNamespace(
            images=state.entry_images,
            store=SimpleNamespace(manifest=icons.manifest, entries=[SimpleNamespace(entity_id="visible")]),
        )
        icons.compatible_with.return_value = True
        state.icon_search = icons
    return app


@pytest.fixture
def registry(tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("ELDEN_RAG_COMPARISON_ROOT", raising=False)
    root = _app("eldenring")
    children = {"coast": _app("coast"), **{key: _app(key, *caps) for key, caps in _GUIDES.items()}}
    entries = [{"id": key, "label": key} for key in children]
    entries.append({"id": "missing-guide", "overlay_isolated": True, "isolate_overlay_failure": True})
    path = tmp_path / "registry.json"
    path.write_text(json.dumps({"schema_version": 1, "datasets": entries}), encoding="utf-8")

    def open_child(app, entry, *_):
        if entry["id"] not in children:
            raise datasets.OverlayBaselineError("private-mount-diagnostic")
        metadata = {}
        if entry["id"] == "full-guide":
            metadata["mod_collection"] = {"items": 5, "illustrated": 2, "with_facts": 4}
        return children[entry["id"]], metadata

    monkeypatch.setattr(datasets, "_open_child", open_child)
    datasets.install_datasets(root, path)
    return root


def _rows(client, picker, **kwargs):
    response = client.get("/v1/datasets" + ("?include_unavailable=true" if picker else ""), **kwargs)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert "private-mount-diagnostic" not in response.text
    assert response.json()["default"] == "eldenring"
    rows = {row["id"]: row for row in response.json()["datasets"]}
    assert ("missing-guide" in rows) is picker
    if picker:
        assert rows["missing-guide"]["available"] is False
        assert "media_policy" not in rows["missing-guide"]
        assert "entry_links" in rows["eldenring"]["capabilities"]
    else:
        assert "entry_links" not in rows["eldenring"]["capabilities"]
    return rows


def _assert_public(rows, picker):
    assert {key for key, row in rows.items() if "media_policy" in row} == set(_GUIDES)
    assert rows["full-guide"]["mod_collection"] == {"items": 5, "illustrated": 0, "with_facts": 4}
    assert "mod_collection" not in rows["plain-guide"]
    for key, expected in _GUIDES.items():
        row = rows[key]
        assert row["media_policy"] == {
            "mode": "guide_text_only_v1", "mounted": dict(zip(_VISUAL, expected, strict=True)),
        }
        assert all(type(flag) is bool for flag in row["media_policy"]["mounted"].values())
        assert not set((*_VISUAL, "indexed_icon_sources")).intersection(row["capabilities"])
        assert row["capabilities"]["catalog"] and row["capabilities"]["detail"]
        if picker:
            assert row["catalog_summary"] == {"total": 7, "illustrated": 0, "facets": {"types": {}}}
        else:
            assert "catalog_summary" not in row
    for key in _GAMES:
        caps = rows[key]["capabilities"]
        assert all(caps[name] for name in _VISUAL)
        assert caps["indexed_icon_sources"] == _GAMES
        if picker:
            assert rows[key]["catalog_summary"]["illustrated"] == 3


def test_reading_collections_is_rechecked_only_for_the_public_vanilla_picker(registry, monkeypatch):
    available = Mock(return_value=True)
    monkeypatch.setattr(wiki_topics, "reading_collections_available", available)
    forwarded = {"X-Forwarded-For": "192.0.2.1"}

    def advertised(rows):
        return {key: row["capabilities"]["reading_collections"] for key, row in rows.items()
                if "reading_collections" in row["capabilities"]}

    with TestClient(registry, base_url="http://localhost", client=("127.0.0.1", 4001)) as client:
        assert not advertised(_rows(client, True))
        assert not advertised(_rows(client, False, headers=forwarded))
        available.assert_not_called()
        shown = advertised(_rows(client, True, headers=forwarded))
        assert set(shown) == {"eldenring"} and shown["eldenring"] is True
        assert not advertised(_rows(client, True))
        available.assert_called_once_with(registry)
        available.reset_mock()
        available.return_value = False
        assert not advertised(_rows(client, True, headers=forwarded))
        available.assert_called_once_with(registry)


def test_unavailable_vanilla_never_advertises_reading_collections(monkeypatch):
    available = Mock(return_value=True)
    monkeypatch.setattr(wiki_topics, "reading_collections_available", available)
    app = FastAPI()
    app.state.search_service = None
    datasets.install_datasets(app, None)
    with TestClient(app) as client:
        row = client.get("/v1/datasets?include_unavailable=true").json()["datasets"][0]
        assert row["available"] is False
        assert "reading_collections" not in row["capabilities"]
        available.assert_not_called()


def test_policy_observes_current_services_after_both_listings_are_cached(registry):
    app = registry.state.dataset_apps["full-guide"]
    with TestClient(registry) as client:
        for picker in (False, True):
            assert all(_rows(client, picker)["full-guide"]["media_policy"]["mounted"].values())
        app.state.icon_search.matcher = None
        assert _rows(client, False)["full-guide"]["media_policy"]["mounted"] == {
            "visual_search": True, "similar_icons": True, "icon_search": False,
        }
        datasets.release_visual_services(app)
        for picker in (False, True):
            assert not any(_rows(client, picker)["full-guide"]["media_policy"]["mounted"].values())


@pytest.mark.parametrize("picker", [False, True])
def test_names_only_guide_exposes_just_type_counts_and_preserves_local_metadata(registry, picker):
    catalog = registry.state.dataset_apps["full-guide"].state.catalog_service
    catalog.public_names_only = True
    summary = {
        "total": 7, "illustrated": 3, "type_counts": {"weapon": 5, "armor": 2},
        "category_counts": {"all": 7, "weapons": 5, "armor": 2},
        "facets": {
            "types": [{"value": "weapon", "count": 5, "label": "private"}],
            "guide_roles": [{"value": "private", "count": 1}],
        },
        "numeric_fields": {"private": {"max": 9}}, "category_labels": {"private": "details"},
        "mod_diff_applicable": True, "unreviewed": True,
    }
    catalog.summary = lambda: summary
    with TestClient(registry, base_url="http://localhost", client=("127.0.0.1", 4001)) as client:
        previous = _rows(client, picker)
        assert "catalog_names_only" not in previous["full-guide"]["capabilities"]
        assert previous["full-guide"]["mod_collection"]["with_facts"] == 4
        public = _rows(client, picker, headers={"X-Forwarded-For": "192.0.2.1"})
        assert [k for k, row in public.items() if row["capabilities"].get("catalog_names_only")] == ["full-guide"]
        guide = public["full-guide"]
        assert guide["capabilities"]["catalog_names_only"] is True
        assert "mod_collection" not in guide
        assert guide["media_policy"]["mode"] == "guide_text_only_v1"
        assert not set((*_VISUAL, "indexed_icon_sources")).intersection(guide["capabilities"])
        if picker:
            assert previous["full-guide"]["catalog_summary"] == summary
            assert guide["catalog_summary"] == {
                "total": 7, "illustrated": 0, "type_counts": {"weapon": 5, "armor": 2},
                "category_counts": {"all": 7, "weapons": 5, "armor": 2},
                "facets": {"types": [{"value": "armor", "count": 2}, {"value": "weapon", "count": 5}]},
                "numeric_fields": {}, "category_labels": {}, "mod_diff_applicable": False,
            }
        else:
            assert "catalog_summary" not in guide
        assert _rows(client, picker) == previous


@pytest.mark.parametrize("picker", [False, True])
def test_remote_and_forwarded_reads_preserve_cached_choices_and_local_sources(registry, picker):
    originals = [deepcopy(registry.state.dataset_choices(mode)) for mode in (False, True)]
    with (TestClient(registry, base_url="http://localhost", client=("127.0.0.1", 4001)) as local,
          TestClient(registry, base_url="http://localhost", client=("192.0.2.1", 4002)) as remote):
        _assert_public(_rows(remote, picker), picker)
        previous = _rows(local, picker)
        assert all("media_policy" not in row for row in previous.values())
        assert previous["full-guide"]["mod_collection"]["illustrated"] == 2
        for key in _SOURCES:
            assert previous[key]["capabilities"]["indexed_icon_sources"] == _SOURCES
        for key, expected in _GUIDES.items():
            assert tuple(previous[key]["capabilities"].get(name, False) for name in _VISUAL) == expected
            if picker:
                assert previous[key]["catalog_summary"]["illustrated"] == 3
        _assert_public(_rows(local, picker, headers={"X-Forwarded-For": "127.0.0.1"}), picker)
        assert _rows(local, picker) == previous
        assert [registry.state.dataset_choices(mode) for mode in (False, True)] == originals
        assert list(registry.state.indexed_icon_sources) == _SOURCES
        assert list(registry.state.dataset_apps["full-guide"].state.indexed_icon_sources) == _SOURCES


@pytest.mark.parametrize("public_mode", ["public_base_url", "public_repository"])
@pytest.mark.parametrize("warm_picker", [False, True])
def test_loopback_never_bypasses_public_mode_or_marks_a_detached_guide(
    registry, monkeypatch, public_mode, warm_picker,
):
    if public_mode == "public_base_url":
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
    else:
        registry.state.search_service.repository.public_only = True
    with TestClient(registry, base_url="http://localhost", client=("127.0.0.1", 4001)) as client:
        _assert_public(_rows(client, False), False)
        if warm_picker:
            _assert_public(_rows(client, True), True)
        registry.state.dataset_apps.pop("full-guide")
        for picker in (False, True):
            detached = _rows(client, picker)["full-guide"]
            assert "media_policy" not in detached
            assert detached["mod_collection"]["illustrated"] == 0
            assert not set((*_VISUAL, "indexed_icon_sources")).intersection(detached["capabilities"])

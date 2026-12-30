"""A text hint narrows eligible icon bindings without becoming an image hit."""
from __future__ import annotations

from base64 import b64encode
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import numpy as np
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.search_service import SearchService
from elden_rag.interfaces.api import create_app
from elden_rag.retrieval.icon_match import IconMatcher
from elden_rag.storage import ReadOnlyRepository
from tests.rag.interfaces.test_indexed_icon_search import (
    _BASE, _DESTINATION, _RGB, _TARGET, _atlas, _ids, _mount, _ref,
)


pytestmark = pytest.mark.synthetic_contract
_PUBLIC = {"X-Forwarded-Host": "wiki.example"}
_LOCAL = dict(base_url="http://127.0.0.1", client=("127.0.0.1", 3210))
_ENTRIES = {
    "shared": ("星锻剑", "Star Blade", "藏有青铜纹饰"),
    "grouped": ("星环术", "Star Ring", "在星锻剑旁展开琥珀光环"),
    "nearby": ("星火刀", "Star Knife", "薄雾中发光"),
    "other": ("松针", "Pine Needle", "无关图案"),
}


def _catalog():
    repo = SimpleNamespace(
        build_id="coast-detail", public_only=False,
        iter_entities=lambda: (
            dict(entity_id=eid, entity_type=_DESTINATION[eid][0], name_zh=zh, name_en=en,
                 description=text, is_dlc=eid == "nearby")
            for eid, (zh, en, text) in _ENTRIES.items()
        ),
        iter_alias_records=lambda: iter([
            dict(entity_id="grouped", alias_id="synthetic-alias", alias_type="alias", alias="曜轮"),
            dict(entity_id="grouped", alias_id="revoked-alias", alias_type="alias", alias="旧星", revoked=True),
            dict(entity_id="shared", alias_id="technical", alias_type="internal", alias="internal-index"),
        ]),
        iter_catalog_descriptions=lambda: iter([("grouped", "A bright amber halo beside the Star Blade")]),
        iter_stats=lambda: iter([
            dict(entity_id="shared", context="shared", weight=8),
            dict(entity_id="nearby", context="shared", weight=2),
        ]),
        iter_acquisitions=lambda: iter([
            dict(entity_id="shared", region="Limgrave", acquisition_type="pickup"),
            dict(entity_id="grouped", region="Caelid", acquisition_type="merchant"),
            dict(entity_id="nearby", region="Caelid", acquisition_type="pickup"),
        ]),
    )
    return CatalogService(repo, use_prepared=False)


@pytest.fixture(scope="module")
def text_atlas(tmp_path_factory):
    # Register the actual reader first. Each test can reproject that same reader.
    root = tmp_path_factory.mktemp("icon-text-references")
    with closing(_catalog()) as catalog, _atlas(root, coast_catalog=catalog) as client:
        yield client


@pytest.fixture
def library(text_atlas, monkeypatch):
    """Keep the checked M2 matrices and run the real catalogue and pixel matcher."""
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    state = text_atlas.app.state.dataset_apps["coast"].state
    icons = state.icon_search
    gallery = np.full((len(icons.visual.store.keys), 32, 32, 4), 34, dtype=np.uint8)
    gallery[..., 3] = 255
    gallery[:, 5:12, 5:12, 0] = 240
    shared = gallery[icons.visual.store.keys.index(icons.visual.entries["shared"].asset_sha256)]
    shared[..., :3] = 34
    shared[4:28, 13:18, 1] = 230
    shared[21:25, 9:22, 2] = 185
    rgb = b64encode(shared[..., :3].repeat(7, axis=0).repeat(7, axis=1).tobytes()).decode("ascii")
    monkeypatch.setattr(icons, "matcher", IconMatcher(gallery))
    reader = state.catalog_service.repository
    with closing(CatalogService(reader, use_prepared=False)) as catalog, TestClient(text_atlas.app, **_LOCAL) as client:
        monkeypatch.setattr(state, "catalog_service", catalog)
        yield client, rgb


def _cards(client, body, *, public=False):
    response = client.post(_TARGET, json=body, headers=_PUBLIC if public else {})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    data = response.json()
    assert set(data) == {"dataset_id", "build_id", "cards"}
    assert (data["dataset_id"], data["build_id"]) == ("coast", "coast-detail")
    for card in data["cards"]:
        assert set(card) == {"thumbnail", "entries", "match"}
        assert card["entries"] and all(set(e) == {"id", "type", "name", "name_en"} for e in card["entries"])
    return data["cards"]


@pytest.mark.parametrize("query", ["星环术", "  ＳＴＡＲ  ring  ", "曜轮", "琥珀", "Amber HALO", "曜轮  amber"])
def test_text_matches_the_same_visible_member_in_the_target_catalogue(library, query):
    client, _ = library
    cards = _cards(client, {"reference": _ref(), "query": query})
    assert _ids(cards) == [["grouped"]]
    assert cards[0]["match"] == "strong"


@pytest.mark.parametrize("source", ["entity_id", "reference", "rgb"])
def test_all_sources_intersect_hints_without_joining_siblings_or_falling_back(library, source):
    client, rgb = library
    body = {source: {"entity_id": "nearby", "reference": _ref(), "rgb": rgb}[source]}
    pure = _cards(client, body)
    assert pure and _cards(client, {**body, "query": "  \t "}) == pure
    selected = _cards(client, {**body, "query": "青铜"})
    assert _ids(selected) == [["shared"]]
    assert selected[0]["match"] == pure[0]["match"]
    for hint in ("青铜 琥珀", "青铜 曜轮", "不存在的图标"):
        assert not _cards(client, {**body, "query": hint})


@pytest.mark.parametrize("title", ["星锻剑", "Star Blade"])
def test_a_filtered_exact_title_cannot_match_another_entry_by_mention(library, title):
    client, _ = library
    hint = {"reference": _ref(), "query": title}
    assert not _cards(client, {**hint, "types": ["spell"]})
    assert _ids(_cards(client, hint)) == [["shared"]]


@pytest.mark.parametrize("title", ["星锻剑", "Star Blade"])
def test_unindexed_title_cannot_supply_a_siblings_incidental_match(library, monkeypatch, title):
    client, rgb = library
    state = client.app.state.dataset_apps["coast"].state
    # The reader has a visible weapon, but this edition has no vector for it.
    monkeypatch.delitem(state.icon_search.visual.entries, "shared")
    for source in ({"reference": _ref()}, {"rgb": rgb}, {"entity_id": "nearby"}):
        body = {**source, "types": ["spell"]}
        assert not _cards(client, {**body, "query": title})
        assert _ids(_cards(client, {**body, "query": "琥珀"})) == [["grouped"]]


def test_same_title_retains_all_visible_owners_in_one_catalogue_pass(monkeypatch):
    from elden_rag.application.icon_text_search import IconTextIndex

    for eid in ("shared", "grouped", "nearby"):
        monkeypatch.setitem(_ENTRIES, eid, ("同名", "Twin", ""))
    with closing(_catalog()) as catalog:
        scans = []

        class CountedRows(list):
            def __iter__(self):
                scans.append(1)
                return super().__iter__()

        catalog._sorted_rows = CountedRows(catalog._sorted_rows)
        index = IconTextIndex()
        ids = frozenset(catalog.article_names)
        for phrase in ("同名", " ＴＷＩＮ "):
            scans.clear()
            assert index.match(
                catalog, ids, ids, query=phrase, public=False, guide=False, cards=None,
            ) == {"shared", "grouped", "nearby"}
            assert len(scans) == 1


def test_same_title_different_assets_and_types_are_filtered_on_the_owning_member(library, monkeypatch):
    client, rgb = library
    state = client.app.state.dataset_apps["coast"].state
    for eid in ("shared", "grouped", "nearby", "other"):
        monkeypatch.setitem(_ENTRIES, eid, ("同名", "Twin", ""))
    with closing(CatalogService(state.catalog_service.repository, use_prepared=False)) as catalog:
        monkeypatch.setattr(state, "catalog_service", catalog)
        hint = {"reference": _ref(), "query": "Twin"}
        assert _ids(_cards(client, hint)) == [["shared", "grouped"], ["nearby"]]
        assert _ids(_cards(client, {"rgb": rgb, "query": "同名"})) == [["shared", "grouped"]]
        assert _ids(_cards(client, {**hint, "types": ["spell"]})) == [["grouped"]]
        assert _ids(_cards(client, {**hint, "scope": "dlc"})) == [["nearby"]]
        catalog.member_ids.pop("shared")
        assert _ids(_cards(client, hint)) == [["grouped"], ["nearby"]]
        assert not _cards(client, {**hint, "scope": "base", "types": ["weapon"]})


def test_filter_before_card_limit_and_intersect_existing_facets(library):
    client, _ = library
    request = {"reference": _ref(), "query": "star", "limit": 1}
    assert _ids(_cards(client, {**request, "types": ["spell"]})) == [["grouped"]]
    assert _ids(_cards(client, {**request, "query": "星火刀"})) == [["nearby"]]
    assert _ids(_cards(client, {**request, "scope": "dlc", "strict_scope": True})) == [["nearby"]]
    filters = {**request, "regions": ["Caelid"], "acquisition_types": ["merchant"]}
    assert _ids(_cards(client, filters)) == [["grouped"]]
    assert not _cards(client, {**filters, "types": ["weapon"]})
    light = {**request, "numeric_conditions": [{"field": "weight", "operator": "lt", "value": 5}]}
    assert _ids(_cards(client, light)) == [["nearby"]]
    assert not _cards(client, {**light, "query": "星锻剑"})
    assert not _cards(client, {**request, "scope": "base", "query": "星火刀"})
    assert not _cards(client, {"entity_id": "nearby", "query": "星火刀"})


def test_text_length_boundary_and_unsupported_catalogue_modes(library):
    client, _ = library
    request = {"reference": _ref(), "query": "星环术".ljust(200)}
    assert _ids(_cards(client, request)) == [["grouped"]]
    for options in ({"offset": 1}, {"require_all_terms": True}, {"name_only": True}):
        assert client.post(_TARGET, json={**request, **options}).status_code == 422


def test_pixels_must_pass_appearance_threshold_even_for_an_exact_name(library):
    client, rgb = library
    assert _ids(_cards(client, {"rgb": rgb, "query": "曜轮"})) == [["grouped"]]
    assert not _cards(client, {"rgb": _RGB, "query": "星锻剑"})
    assert not _cards(client, {"rgb": rgb, "query": "松针"})


def test_pixel_candidates_cannot_bypass_threshold_or_member_filter(library, monkeypatch):
    client, rgb = library
    icons = client.app.state.dataset_apps["coast"].state.icon_search
    keys = icons.visual.store.keys
    shared = keys.index(icons.visual.entries["shared"].asset_sha256)
    nearby = keys.index(icons.visual.entries["nearby"].asset_sha256)
    scores = {shared: icons.manifest.threshold - 0.01, nearby: 1.0}
    monkeypatch.setattr(icons.matcher, "match", lambda *args, **kwargs: scores)
    request = {"rgb": rgb, "query": "星环术", "limit": 1}
    assert not _cards(client, request)
    scores[shared] = icons.manifest.threshold
    assert _ids(_cards(client, request)) == [["grouped"]]


@pytest.mark.parametrize("source", [{"entity_id": "nearby"}, {"reference": _ref()}], ids=["local", "cross"])
def test_hint_never_promotes_nonpositive_indexed_neighbours(library, monkeypatch, source):
    client, _ = library
    icons = client.app.state.dataset_apps["coast"].state.icon_search
    keys = icons.visual.store.keys
    other = keys.index(icons.visual.entries["other"].asset_sha256)
    shared = keys.index(icons.visual.entries["shared"].asset_sha256)
    # Both queries point along the shared asset's axis. Vary only the candidate.
    orthogonal = icons.vectors[other].copy()
    vectors = icons.vectors.copy()
    monkeypatch.setattr(icons, "vectors", vectors)
    for cosine in (0.0, -1.0, 0.25):
        vectors[other] = cosine * vectors[shared] + np.sqrt(1 - cosine**2) * orthogonal
        assert ["other"] in _ids(_cards(client, source))
        cards = _cards(client, {**source, "query": "松针"})
        if cosine > 0:
            assert _ids(cards) == [["other"]] and cards[0]["match"] == "possible"
        else:
            assert not cards


def test_bad_pixel_encoding_and_matcher_errors_keep_raw_inputs_private(library, monkeypatch, caplog):
    client, rgb = library
    private = "PRIVATEPIXELS!" + rgb[len("PRIVATEPIXELS!"):]
    response = client.post(_TARGET, json={"rgb": private, "query": "private-hint"})
    assert response.status_code == 422
    assert "PRIVATEPIXELS" not in response.text and "private-hint" not in response.text

    def fail(*args, **kwargs):
        raise ValueError("PRIVATEPIXELS private-hint")

    icons = client.app.state.dataset_apps["coast"].state.icon_search
    monkeypatch.setattr(icons.matcher, "match", fail)
    response = client.post(_TARGET, json={"rgb": rgb, "query": "曜轮"})
    assert response.status_code == 503
    assert "PRIVATEPIXELS" not in response.text and "private-hint" not in response.text
    assert "PRIVATEPIXELS" not in caplog.text and "private-hint" not in caplog.text


def test_public_media_accepts_only_visible_primary_names_after_local_index_warmup(library, monkeypatch):
    client, _ = library
    local = {"reference": _ref(), "query": "曜轮 amber"}
    assert _ids(_cards(client, local)) == [["grouped"]]
    for query in ("旧星", "internal-index"):
        assert not _cards(client, {"reference": _ref(), "query": query})
    for query in ("星环术", "STAR RING"):
        assert _ids(_cards(client, {"reference": _ref(), "query": query}, public=True)) == [["grouped"]]
    for query in ("曜轮", "琥珀", "amber halo", "星环术 曜轮", "coast-grouped", "coast-extra-10"):
        assert not _cards(client, {"reference": _ref(), "query": query}, public=True)
    assert _ids(_cards(client, local)) == [["grouped"]]
    repo = client.app.state.dataset_apps["coast"].state.catalog_service.repository
    monkeypatch.setattr(repo, "public_only", True)
    assert not _cards(client, local)


def test_prose_is_read_once_per_target_and_never_for_a_public_or_exact_title_request(library, monkeypatch):
    client, _ = library
    state = client.app.state.dataset_apps["coast"].state
    repo = state.catalog_service.repository
    reads = []
    for attr in ("iter_alias_records", "iter_entities", "iter_catalog_descriptions"):
        reader = getattr(repo, attr)

        def count(name=attr, read=reader):
            reads.append(name)
            return read()

        monkeypatch.setattr(repo, attr, count)

    hint = {"reference": _ref(), "query": "曜轮"}
    assert not _cards(client, hint, public=True)
    assert not _cards(client, {**hint, "types": ["missing"]})
    assert _ids(_cards(client, {**hint, "query": "Star Ring"})) == [["grouped"]]
    assert not reads
    for term in ("曜轮", "琥珀", "AMBER", "曜轮  amber"):
        assert _ids(_cards(client, {**hint, "query": term})) == [["grouped"]]
    assert sorted(reads) == ["iter_alias_records", "iter_catalog_descriptions", "iter_entities"]

    # The dataset router rejects a swapped reader, even if its build ID matches.
    new_reader = SimpleNamespace(**vars(repo))
    new_reader.iter_alias_records = lambda: iter(())
    monkeypatch.setattr(state.catalog_service, "repository", new_reader)
    response = client.post(_TARGET, json=hint)
    assert response.status_code == 404 and "曜轮" not in response.text


def test_registered_same_build_reader_without_aliases_still_matches_description_over_http(library, tmp_path):
    original, _ = library
    hint = {"reference": _ref(), "query": "曜轮"}
    assert _ids(_cards(original, hint)) == [["grouped"]]
    reader = original.app.state.dataset_apps["coast"].state.catalog_service.repository
    new_reader = SimpleNamespace(**vars(reader))
    new_reader.iter_alias_records = lambda: iter(())
    # Register the new projection before the dataset router captures reader identity.
    with (
        closing(CatalogService(new_reader, use_prepared=False)) as catalog,
        _atlas(tmp_path, coast_catalog=catalog) as atlas,
        TestClient(atlas.app, **_LOCAL) as client,
    ):
        assert client.app.state.dataset_bindings["coast"].repository is new_reader
        assert not _cards(client, hint)
        assert _ids(_cards(client, {**hint, "query": "琥珀"})) == [["grouped"]]
    assert _ids(_cards(original, hint)) == [["grouped"]]


def test_text_index_does_not_reuse_aliases_on_a_new_reader_with_the_same_build(monkeypatch):
    from elden_rag.application.icon_text_search import IconTextIndex

    with closing(_catalog()) as catalog:
        index = IconTextIndex()
        ids = frozenset({"grouped"})

        def match(query):
            return index.match(catalog, ids, ids, query=query, public=False, guide=False, cards=None)

        assert match("曜轮") == ids
        reader = SimpleNamespace(**vars(catalog.repository))
        reader.iter_alias_records = lambda: iter(())
        monkeypatch.setattr(catalog, "repository", reader)
        assert not match("曜轮")
        assert match("琥珀") == ids


@pytest.mark.parametrize("change", ["replace", "public", "close", "edition"])
def test_reader_withdrawal_during_icon_indexing_never_releases_private_matches(change):
    from elden_rag.application.icon_text_search import IconTextIndex

    with closing(_catalog()) as catalog:
        reader = catalog.repository
        aliases = reader.iter_alias_records
        index = IconTextIndex()
        ids = frozenset({"grouped"})

        def withdraw():
            yield from aliases()
            if change == "replace":
                catalog.repository = SimpleNamespace(**vars(reader))
            elif change == "public":
                reader.public_only = True
            elif change == "close":
                catalog.close()
            else:
                reader.build_id = "other"

        reader.iter_alias_records = withdraw
        assert not index.match(catalog, ids, ids, query="曜轮", public=False, guide=False, cards=None)
        if change != "close":
            catalog.repository = reader
            reader.public_only = False
            reader.build_id = catalog.build_id
            reader.iter_alias_records = lambda: iter(())
            assert not index.match(catalog, ids, ids, query="曜轮", public=False, guide=False, cards=None)


def test_retained_text_index_does_not_pin_a_withdrawn_catalogue_or_its_reader():
    import gc
    from weakref import ref
    from elden_rag.application.icon_text_search import IconTextIndex

    class Reader(SimpleNamespace):
        pass

    index = IconTextIndex()
    ids = frozenset({"grouped"})

    def warm():
        with closing(_catalog()) as catalog:
            reader = Reader(**vars(catalog.repository))
            reader.owner = catalog
            catalog.repository = reader
            assert index.match(catalog, ids, ids, query="曜轮", public=False, guide=False, cards=None) == ids
            return ref(catalog), ref(reader)

    refs = warm()
    gc.collect()
    assert all(link() is None for link in refs)


def test_standalone_icon_route_rechecks_reader_and_rejects_a_different_edition(tmp_path, monkeypatch):
    # A standalone app has no child registration. Exercise the route's own
    # cache invalidation and 503 response independently of the registry's 404.
    monkeypatch.setenv("ELDEN_RAG_VISUAL_ROOT", str(tmp_path / "visual"))
    monkeypatch.setenv("ELDEN_RAG_ICON_ROOT", str(tmp_path / "icons"))
    for key in ("PUBLIC_BASE_URL", "VISUAL_ENCODER_ROOT", "ICON_GALLERY_ROOT"):
        monkeypatch.delenv(f"ELDEN_RAG_{key}", raising=False)
    with closing(_catalog()) as catalog:
        app = _mount(tmp_path, "coast", _DESTINATION, catalog=catalog)
        with TestClient(app, **_LOCAL) as client:
            def search(query):
                return client.post(_BASE, json={"entity_id": "nearby", "query": query})

            assert _ids(search("曜轮").json()["cards"]) == [["grouped"]]
            reader = SimpleNamespace(**vars(catalog.repository))
            reader.iter_alias_records = lambda: iter(())
            monkeypatch.setattr(catalog, "repository", reader)
            assert search("曜轮").json()["cards"] == []
            assert _ids(search("琥珀").json()["cards"]) == [["grouped"]]
            monkeypatch.setattr(catalog, "build_id", "other-edition")
            invalid = search("private-needle")
            assert invalid.status_code == 503
            assert "private-needle" not in invalid.text and "cards" not in invalid.json()


def test_hidden_or_redacted_description_cannot_open_an_english_match(library, monkeypatch):
    client, _ = library
    repo = client.app.state.dataset_apps["coast"].state.catalog_service.repository
    entities = list(repo.iter_entities())
    for row in entities:
        if row["entity_id"] == "grouped":
            row["display_allowed"] = False
        if row["entity_id"] == "shared":
            row["description"] = r"C:\hidden-art\sword"
    monkeypatch.setattr(repo, "iter_entities", lambda: iter(entities))
    for term in ("琥珀", "amber halo", "hidden-art", "[redacted]"):
        assert not _cards(client, {"reference": _ref(), "query": term})


@pytest.mark.parametrize("removed", [False, True], ids=["withdrawn", "missing-members"])
def test_a_withdrawn_target_loses_cached_text_without_hiding_its_sibling(library, monkeypatch, removed):
    client, _ = library
    catalog = client.app.state.dataset_apps["coast"].state.catalog_service
    hint = {"reference": _ref(), "query": "曜轮"}
    assert _ids(_cards(client, hint)) == [["grouped"]]
    if removed:
        monkeypatch.delitem(catalog.member_ids, "grouped")
    else:
        target = next(row for row in catalog._sorted_rows if row["id"] == "grouped")
        monkeypatch.setitem(target, "withdrawn", True)
    assert not _cards(client, hint)
    assert _ids(_cards(client, {**hint, "query": "青铜"})) == [["shared"]]


def test_an_unlisted_local_member_cannot_supply_the_source_image(library, monkeypatch):
    client, _ = library
    catalog = client.app.state.dataset_apps["coast"].state.catalog_service
    local = {"entity_id": "nearby", "query": "青铜"}
    assert _ids(_cards(client, local)) == [["shared"]]
    monkeypatch.setitem(catalog.member_ids, "nearby", ())
    assert not _cards(client, local)


@pytest.mark.parametrize("source", ["reference", "rgb"])
@pytest.mark.parametrize("removed", ["row", "member", "image"])
def test_plain_icon_cards_recheck_each_shared_member_after_withdrawal(library, monkeypatch, source, removed):
    client, rgb = library
    state = client.app.state.dataset_apps["coast"].state
    catalog = state.catalog_service
    request = {source: rgb if source == "rgb" else _ref(), "limit": 1}
    assert _ids(_cards(client, request)) == [["shared", "grouped"]]
    if removed == "row":
        row = next(row for row in catalog._sorted_rows if row["id"] == "shared")
        monkeypatch.setitem(row, "withdrawn", True)
    elif removed == "member":
        monkeypatch.setitem(catalog.member_ids, "shared", ())
    else:
        monkeypatch.delitem(state.entry_images.images, "shared")
    assert _ids(_cards(client, request)) == [["grouped"]]


@pytest.mark.parametrize("source", ["reference", "entity_id", "rgb"])
@pytest.mark.parametrize("change", ["row", "member", "image", "type", "name", "removed", "plain"])
def test_final_icon_read_rechecks_the_selected_shared_member(library, monkeypatch, source, change):
    client, rgb = library
    state = client.app.state.dataset_apps["coast"].state
    catalog = state.catalog_service
    images = state.entry_images
    original = images.thumbnail_path
    calls = []

    def read(image):
        result = original(image)
        calls.append(image.thumbnail.url)
        if change in ("row", "plain"):
            row = next(row for row in catalog._sorted_rows if row["id"] == "grouped")
            monkeypatch.setitem(row, "withdrawn", True)
        elif change == "member":
            monkeypatch.setitem(catalog.member_ids, "grouped", ())
        elif change == "image":
            monkeypatch.delitem(images.images, "grouped")
        elif change == "type":
            monkeypatch.setitem(catalog.article_types, "grouped", ("weapon",))
        elif change == "name":
            monkeypatch.setitem(catalog.article_names, "grouped", "新标题")
        else:
            monkeypatch.delitem(catalog.article_names, "grouped")
        return result

    monkeypatch.setattr(images, "thumbnail_path", read)
    body = {source: {"reference": _ref(), "entity_id": "nearby", "rgb": rgb}[source], "limit": 1}
    if change != "plain":
        body["query"] = "琥珀"
    assert _ids(_cards(client, body)) == ([["shared"]] if change == "plain" else [])
    assert len(calls) == 1


def test_icon_cards_only_display_current_catalogue_labels(library, monkeypatch):
    client, rgb = library
    catalog = client.app.state.dataset_apps["coast"].state.catalog_service
    monkeypatch.setitem(catalog.article_names, "grouped", "星环新名")
    monkeypatch.setitem(catalog.article_names_en, "grouped", None)
    card = _cards(client, {"rgb": rgb, "types": ["spell"]})[0]
    assert card["entries"] == [{"id": "grouped", "type": "spell", "name": "星环新名", "name_en": None}]


@pytest.mark.parametrize("source", ["reference", "rgb", "entity_id"])
def test_reclassified_shared_member_cannot_inherit_its_old_icon_or_prose(library, monkeypatch, source):
    client, rgb = library
    catalog = client.app.state.dataset_apps["coast"].state.catalog_service
    body = {source: {"reference": _ref(), "rgb": rgb, "entity_id": "nearby"}[source], "limit": 1}
    assert _ids(_cards(client, body)) == [["shared", "grouped"]]
    assert _ids(_cards(client, {**body, "query": "琥珀"})) == [["grouped"]]
    monkeypatch.setitem(catalog.article_types, "grouped", ("weapon",))
    assert _ids(_cards(client, body)) == [["shared"]]
    assert not _cards(client, {**body, "query": "琥珀"})


def test_reference_cannot_use_wrong_type_from_shared_source(library, monkeypatch):
    client, _ = library
    source = client.app.state.catalog_service
    monkeypatch.setattr(source, "article_types", {"shared": ("spell",), "same-image": ("spell",)}, raising=False)
    assert client.post(_TARGET, json={"reference": _ref()}).status_code == 422
    assert _ids(_cards(client, {"reference": _ref(eid="same-image"), "limit": 1})) == [["grouped", "shared"]]


def test_text_hints_do_not_reuse_prose_across_a_guide_permission_change(library):
    from elden_rag.application.icon_text_search import IconTextIndex

    client, _ = library
    catalog = client.app.state.dataset_apps["coast"].state.catalog_service
    index = IconTextIndex()
    ids = frozenset({"grouped"})

    def matches(guide, cards):
        return index.match(catalog, ids, ids, query="琥珀", public=False, guide=guide, cards=cards)

    assert matches(False, None) == ids
    assert matches(True, {}) == frozenset()
    assert matches(False, None) == ids


def test_text_hints_rebuild_when_same_catalogue_gains_indexed_entries(library):
    from elden_rag.application.icon_text_search import IconTextIndex

    client, _ = library
    catalog = client.app.state.dataset_apps["coast"].state.catalog_service
    index = IconTextIndex()
    shared = frozenset({"shared"})
    both = shared | {"grouped"}
    for indexed, query, expected in [(shared, "青铜", shared), (both, "曜轮", {"grouped"})]:
        assert index.match(catalog, indexed, both, query=query, public=False, guide=False, cards=None) == expected


@pytest.mark.parametrize("changed", ["dataset", "catalogue", "images"])
def test_a_mismatched_target_never_returns_cards_or_the_private_hint(library, monkeypatch, changed):
    client, _ = library
    state = client.app.state.dataset_apps["coast"].state
    if changed == "images":
        monkeypatch.setattr(state, "entry_images", object())
    elif changed == "catalogue":
        monkeypatch.setattr(state.catalog_service, "build_id", "different-detail")
    else:
        icons = state.icon_search
        build = icons.manifest.build.model_copy(update={"dataset_id": "different"})
        monkeypatch.setattr(icons, "manifest", icons.manifest.model_copy(update={"build": build}))
    response = client.post(_TARGET, json={"reference": _ref(), "query": "private-needle"})
    if changed == "catalogue":
        assert response.status_code == 404 and not response.content
        assert response.headers["cache-control"] == "private, no-store"
    else:
        assert response.status_code == 503
        assert "private-needle" not in response.text and "cards" not in response.json()


def test_public_guide_media_remains_disabled_with_a_text_hint(tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_VISUAL_ENCODER_ROOT", raising=False)
    monkeypatch.delenv("ELDEN_RAG_ICON_GALLERY_ROOT", raising=False)
    monkeypatch.setenv("ELDEN_RAG_VISUAL_ROOT", str(tmp_path / "visual"))
    monkeypatch.setenv("ELDEN_RAG_ICON_ROOT", str(tmp_path / "icons"))
    app = _mount(tmp_path, "example-guide", {"sample": ("weapon", 1)})
    assert app.state.icon_search is not None
    with TestClient(app, **_LOCAL) as client:
        response = client.post(_BASE, json={"entity_id": "sample", "query": "sample"}, headers=_PUBLIC)
        assert response.status_code == 503


def test_empty_text_range_still_rejects_hidden_and_stale_references(library):
    client, _ = library
    for ref in (_ref(eid="hidden", number=4), {**_ref(), "build_id": "wrong"}):
        response = client.post(_TARGET, json={"reference": ref, "query": "nothing-here"})
        assert response.status_code == 422 and "nothing-here" not in response.text


@pytest.mark.parametrize("withdrawal", ["missing-members", "withdrawn-row"])
def test_reference_rechecks_the_source_binding_after_mount(library, monkeypatch, withdrawal):
    client, _ = library
    source = client.app.state.catalog_service
    members = {eid: (eid,) for eid in source.article_names}
    rows = {eid: {"id": eid, "name": name} for eid, name in source.article_names.items()}
    monkeypatch.setattr(source, "member_ids", members, raising=False)
    monkeypatch.setattr(source, "_sorted_rows", tuple(rows.values()), raising=False)
    request = {"reference": _ref(), "query": "曜轮"}
    assert _ids(_cards(client, request)) == [["grouped"]]
    if withdrawal == "missing-members":
        del members["shared"]
    else:
        rows["shared"]["withdrawn"] = True
    assert "shared" in source.article_names
    response = client.post(_TARGET, json=request)
    assert response.status_code == 422
    assert "cards" not in response.json() and "曜轮" not in response.text


def test_icon_validation_never_echoes_queries_or_pixels(monkeypatch, caplog):
    for setting in ("DATASETS_CONFIG", "VISUAL_ROOT", "ICON_ROOT", "ICON_GALLERY_ROOT"):
        monkeypatch.delenv("ELDEN_RAG_" + setting, raising=False)
    fixture = Path(__file__).resolve().parents[3] / "tests/fixtures/synthetic_release/release-manifest.json"
    marker = "private-query-marker"
    pixels = "PRIVATEPIXELS" + _RGB[len("PRIVATEPIXELS"):]
    with (
        ReadOnlyRepository.open_manifest(fixture) as repo,
        closing(SearchService(repo, defer_retrieval=True)) as service,
        TestClient(create_app(service, mcp_enabled=False, ui_enabled=False), **_LOCAL) as client,
    ):
        for query in (None, 42, False, [marker], {"hint": marker}, marker + "x" * 201):
            response = client.post(_BASE, json={"rgb": pixels, "query": query})
            assert response.status_code == 422
            assert marker not in response.text and "PRIVATEPIXELS" not in response.text
        response = client.post(_BASE, json={"rgb": pixels, "entity_id": "other", "query": marker})
        assert response.status_code == 422
        assert marker not in response.text and "PRIVATEPIXELS" not in response.text
    assert marker not in caplog.text and "PRIVATEPIXELS" not in caplog.text


@pytest.mark.parametrize(("hint", "winner"), [
    ("ash", "shared"), ("Ash of War", "shared"), ("ＡｓＨ　ＯＦ　ｗａ", "shared"),
    ("sun cre", "shared"), ("环术 fOr", "grouped"), ("锻剑", "shared"), ("よ風", "grouped"),
    ("slash ward", None), ("oft forward", None), ("环术 ash", None),
])
def test_shared_icon_english_prefixes_start_each_word_in_visible_titles(library, monkeypatch, hint, winner):
    client, _ = library
    # The second title contains all three fragments inside unrelated words.
    monkeypatch.setitem(_ENTRIES, "shared", ("星锻剑", "Ash of War: Sun-Crest", "青铜纹饰"))
    monkeypatch.setitem(_ENTRIES, "grouped", ("星环术·そよ風", "Soft-Forward Slash", "光环"))
    state = client.app.state.dataset_apps["coast"].state
    with closing(CatalogService(state.catalog_service.repository, use_prepared=False)) as catalog:
        monkeypatch.setattr(state, "catalog_service", catalog)
        for public in (False, True):
            cards = _cards(client, {"reference": _ref(), "query": hint}, public=public)
            assert _ids(cards) == ([[winner]] if winner else [])


def test_local_description_prefixes_skip_embedded_hits_and_retain_later_words(library, monkeypatch):
    client, _ = library
    repo = client.app.state.dataset_apps["coast"].state.catalog_service.repository
    text = "Unleashing soft sparks forward. Hearth:artful-glyphs."
    monkeypatch.setattr(repo, "iter_catalog_descriptions", lambda: iter([("grouped", text)]))
    for hint in ("unlea spa", "art gly"):
        body = {"reference": _ref(), "query": hint}
        assert _ids(_cards(client, body)) == [["grouped"]]
        assert not _cards(client, body, public=True)
    for hint in ("Ash of War", "arks", "unlea ward"):
        assert not _cards(client, {"reference": _ref(), "query": hint})

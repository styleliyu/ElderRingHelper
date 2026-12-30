"""Cross-catalogue neighbours from mounted, build-bound icon matrices only."""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
import pytest

from elden_rag.domain.multimodal import VisualBuild
from elden_rag.domain.scope import compute_scope_capability
from elden_rag.interfaces import datasets
from elden_rag.interfaces.catalog_routes import install_catalog_routes
from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.visual_store import IconManifest, VisualManifest


pytestmark = pytest.mark.synthetic_contract
_BASE = "/v1/icon-search"
_TARGET = "/datasets/coast/v1/icon-search"
_RGB = "A" * 200704
_SOURCE = {
    "shared": ("weapon", 1), "same-image": ("spell", 1), "other": ("weapon", 3),
    "hidden": ("weapon", 4), "unindexed": ("weapon", 5),
}
_DESTINATION = {
    "shared": ("weapon", 1), "grouped": ("spell", 1), "alternate": ("armor", 2),
    "nearby": ("weapon", 6), "other": ("weapon", 3),
    **{f"extra-{n}": ("tool", n) for n in range(10, 26)},
}


def _prefix(dataset):
    return "" if dataset == "eldenring" else f"/datasets/{dataset}"


def _version(dataset):
    return "ei-" + sha256(dataset.encode()).hexdigest()[:16]


def _url(dataset, number, kind="detail"):
    return f"{_prefix(dataset)}/media/entry-images/{_version(dataset)}/{kind}/{number:05}.webp"


def _ref(dataset="eldenring", *, eid="shared", number=1):
    return dict(dataset_id=dataset, build_id=f"{dataset}-detail", entity_id=eid, detail_url=_url(dataset, number))


def _package(root: Path, dataset, entries, revision):
    """Use the production manifest readers, with tiny orthogonal synthetic descriptors."""
    folder = root / "visual" / dataset
    folder.mkdir(parents=True)
    images, rows, axes = {}, [], {}

    def resource(number, kind):
        url = _url(dataset, number, kind).removeprefix(_prefix(dataset))
        path = folder / _version(dataset) / kind / f"{number:05}.webp"
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(f"{kind}-{number}".encode())
        return dict(url=url, width=64, height=64)

    def image(eid, kind, number, variant=None, *, indexed=True):
        if indexed:
            key = sha256(f"detail-{number}".encode()).hexdigest()
            rows.append(dict(asset_sha256=key, entity_id=eid, name=f"{dataset}-{eid}",
                             entity_type=kind, variant=variant))
            # Same vector, different asset. A near neighbour is still only possible.
            axes[key] = 1 if number == 6 else number
        data = dict(thumbnail=resource(number, "thumb"), detail=resource(number, "detail"))
        if variant:
            data["label"] = variant
        return data

    for eid, (kind, number) in entries.items():
        images[eid] = image(eid, kind, number, indexed=eid != "unindexed")
    if dataset == "eldenring":
        images["shared"]["alternatives"] = [
            image("shared", "weapon", 2, "blue"), image("shared", "weapon", 7, "unindexed", indexed=False),
        ]
    rag, detail = f"{dataset}-rag", f"{dataset}-detail"
    (folder / "manifest.json").write_text(json.dumps(dict(
        schema_version=1, asset_version=_version(dataset), rag_build_id=rag,
        detail_build_ids=[detail], entries=images,
    )), encoding="utf-8")
    store = EntryImageStore(folder, rag_build_id=rag, dataset_id=dataset, api_prefix=_prefix(dataset))
    (folder / "entries.json").write_text(json.dumps(rows), encoding="utf-8")
    vectors = np.zeros((len(axes), 768), dtype=np.float16)
    for i, key in enumerate(sorted(axes)):
        vectors[i, axes[key]] = 1
    # The M1 vectors deliberately contain no discriminating information.
    text_vectors = np.zeros_like(vectors)
    text_vectors[:, 0] = 1
    np.save(folder / "vectors.npy", text_vectors)
    common = dict(
        build=VisualBuild(dataset_id=dataset, rag_build_id=rag, detail_build_id=detail,
                          image_manifest_sha256=store.manifest_sha256),
        model="google/siglip2-base-patch16-224", revision=revision,
        entries_sha256=sha256((folder / "entries.json").read_bytes()).hexdigest(),
    )
    visual = VisualManifest(
        **common, schema_version=1, preprocessing="black-premultiplied-bilinear-224-v1",
        encoder_sha256="a" * 64, tokenizer_sha256="b" * 64, threshold=0.1, strong_threshold=0.2,
        vectors_sha256=sha256((folder / "vectors.npy").read_bytes()).hexdigest(),
    )
    (folder / "visual-manifest.json").write_text(visual.model_dump_json(), encoding="utf-8")
    icons = root / "icons" / dataset
    icons.mkdir(parents=True)
    np.save(icons / "vectors.npy", vectors)
    manifest = IconManifest(
        **common, schema_version=2, preprocessing="charcoal-34-bilinear-224-v1",
        gallery_sha256="c" * 64, threshold=0.9,
        vectors_sha256=sha256((icons / "vectors.npy").read_bytes()).hexdigest(),
    )
    (icons / "icon-manifest.json").write_text(manifest.model_dump_json(), encoding="utf-8")
    return store


def _mount(root, dataset, entries, revision="same", *, catalog=None):
    app = FastAPI()
    state = app.state
    state.dataset_id = dataset
    state.search_service = SimpleNamespace()
    state.detail_enabled = True
    state.entry_images = _package(root, dataset, entries, revision) if entries else None
    visible = {key: key for key in entries if key != "hidden"}

    def eligible(query):
        return frozenset(key for key in visible if (
            (not query.types or entries[key][0] in query.types)
            and (query.scope == "all" or (query.scope == "dlc") == (key == "nearby"))
            and (not query.regions or key in query.regions)
        ))

    state.catalog_service = catalog if catalog is not None else SimpleNamespace(
        build_id=f"{dataset}-detail", article_names=visible, eligible_entity_ids=eligible,
        resolve_regions=lambda regions: regions, summary=lambda: {"facets": {}},
    )
    state.scope_capability = compute_scope_capability(total=2, base_count=1, dlc_count=1)
    install_catalog_routes(app)
    return app


@contextmanager
def _atlas(root, *, coast_catalog=None):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("ELDEN_RAG_VISUAL_ROOT", str(root / "visual"))
        patch.setenv("ELDEN_RAG_ICON_ROOT", str(root / "icons"))
        for key in ("ICON_GALLERY_ROOT", "VISUAL_ENCODER_ROOT", "COMPARISON_ROOT"):
            patch.delenv(f"ELDEN_RAG_{key}", raising=False)
        base = _mount(root, "eldenring", _SOURCE)
        children = {
            "coast": _mount(root, "coast", _DESTINATION, catalog=coast_catalog),
            "old": _mount(root, "old", _SOURCE, "other"),
            "plain": _mount(root, "plain", {}),
            "hidden": _mount(root, "hidden", {"hidden": ("weapon", 4)}),
        }
        config = root / "registry.json"
        config.write_text(json.dumps(dict(
            schema_version=1, datasets=[dict(id=key, label=key) for key in children],
        )), encoding="utf-8")
        patch.setattr(datasets, "_open_child", lambda app, entry, *_: (children[entry["id"]], {}))
        datasets.install_datasets(base, config)
        with TestClient(base) as client:
            yield client


@pytest.fixture(scope="module")
def atlas(tmp_path_factory):
    with _atlas(tmp_path_factory.mktemp("icon-references")) as client:
        yield client


def test_release_drops_mapped_icon_files_even_when_a_reference_callback_survives(tmp_path, monkeypatch):
    from weakref import ref

    from elden_rag.interfaces.visual_setup import release_visual_services

    monkeypatch.setenv("ELDEN_RAG_VISUAL_ROOT", str(tmp_path / "visual"))
    monkeypatch.setenv("ELDEN_RAG_ICON_ROOT", str(tmp_path / "icons"))
    for key in ("ICON_GALLERY_ROOT", "VISUAL_ENCODER_ROOT"):
        monkeypatch.delenv(f"ELDEN_RAG_{key}", raising=False)
    app = _mount(tmp_path, "eldenring", _SOURCE)
    app.state.visual_search = app.state.icon_search.visual
    app.state.indexed_icon_sources = {"eldenring": (app.state.icon_search, {})}
    visible = app.state.icon_search.reference_visible
    vectors = [ref(app.state.icon_search.vectors), ref(app.state.visual_search.store.vectors)]
    assert visible("shared")
    release_visual_services(app)
    assert not visible("shared")
    assert all(array() is None for array in vectors)
    for path in tmp_path.rglob("vectors.npy"):
        path.rename(path.with_suffix(".released"))


def _ids(cards):
    return [[entry["id"] for entry in card["entries"]] for card in cards]


def test_registry_advertises_only_visible_mounted_source_indices_with_matching_towers(atlas):
    for suffix in ("", "?include_unavailable=true"):
        choices = atlas.get("/v1/datasets" + suffix).json()["datasets"]
        caps = {row["id"]: row["capabilities"] for row in choices}
        for name in ("eldenring", "coast"):
            assert caps[name]["indexed_icon_sources"] == ["eldenring", "coast"]
            assert caps[name]["similar_icons"] and "icon_search" not in caps[name]
        assert caps["old"]["indexed_icon_sources"] == ["old"]
        assert "indexed_icon_sources" not in caps["plain"]
        assert "indexed_icon_sources" not in caps["hidden"]


def test_grouped_recommendation_opens_the_type_of_the_reference_first(atlas):
    for source, leads in [("same-image", ["grouped", "shared"]), ("shared", ["shared", "grouped"])]:
        response = atlas.post(_TARGET, json={"reference": _ref(eid=source), "limit": 1})
        assert response.status_code == 200
        assert _ids(response.json()["cards"]) == [leads]


@pytest.mark.parametrize("owner", ["eldenring", "coast"])
@pytest.mark.parametrize("component", ["icons/icon-manifest.json", "icons/vectors.npy", "visual/entries.json"])
@pytest.mark.parametrize("during", [False, True])
def test_replaced_icon_package_invalidates_only_affected_reference_or_target(tmp_path, monkeypatch, owner, component, during):
    with _atlas(tmp_path) as client:
        body = {"reference": _ref(eid="same-image"), "limit": 1}
        assert _ids(client.post(_TARGET, json=body).json()["cards"]) == [["grouped", "shared"]]
        folder, filename = component.split("/")
        asset = tmp_path / folder / owner / filename
        def replace():
            if filename == "vectors.npy":
                stamp = asset.stat()
                os.utime(asset, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 2_000_000_000))
            else:
                asset.unlink()

        if during:
            original = np.einsum

            def score(*args, **kwargs):
                result = original(*args, **kwargs)
                replace()
                return result

            monkeypatch.setattr(np, "einsum", score)
        else:
            replace()
        stale = client.post(_TARGET, json=body)
        assert stale.status_code == (422 if owner == "eldenring" else 503)
        assert "cards" not in stale.json()
        healthy = client.post(_TARGET if owner == "eldenring" else _BASE, json={"entity_id": "shared"})
        assert healthy.status_code == 200 and healthy.json()["cards"]


def test_restored_icon_metadata_needs_a_fresh_mount_and_does_not_restore_old_peer_grants(tmp_path):
    from elden_rag.interfaces.visual_setup import install_visual_services

    with _atlas(tmp_path) as client:
        path = tmp_path / "icons" / "eldenring" / "icon-manifest.json"
        raw = path.read_bytes()
        old = client.app.state.icon_search
        body = {"entity_id": "shared", "limit": 1}
        expected = client.post(_BASE, json=body)
        assert expected.status_code == 200 and expected.json()["cards"]
        path.unlink()
        assert client.post(_BASE, json=body).status_code == 503
        path.write_bytes(raw + b" ")
        assert client.post(_BASE, json=body).status_code == 503
        install_visual_services(client.app)
        assert old.vectors is None and client.app.state.icon_search is not old
        assert client.post(_BASE, json=body).json() == expected.json()
        assert client.post(_TARGET, json={"reference": _ref()}).status_code == 422


def test_remount_rejects_old_peers_and_keeps_reference_visibility_checks(tmp_path):
    from elden_rag.interfaces.visual_setup import install_visual_services

    with _atlas(tmp_path) as client:
        app = client.app
        original = app.state.icon_search
        body = {"reference": _ref(), "limit": 1}
        assert client.post(_TARGET, json=body).status_code == 200
        install_visual_services(app)
        assert app.state.icon_search is not original and original.vectors is None
        assert client.post(_TARGET, json=body).status_code == 422
        datasets._bind_indexed_icons(app, [
            dict(id=key, available=True, capabilities={}) for key in ("eldenring", "coast")
        ])
        assert _ids(client.post(_TARGET, json=body).json()["cards"]) == [["shared", "grouped"]]
        row = {"id": "shared", "withdrawn": True}
        app.state.catalog_service._sorted_rows = [row]
        assert client.post(_TARGET, json=body).status_code == 422
        row["withdrawn"] = False
        assert client.post(_TARGET, json=body).status_code == 200


@pytest.mark.parametrize("number", [1, 2])
def test_reference_requires_live_detail_bytes_for_the_selected_variant(tmp_path, number):
    with _atlas(tmp_path) as client:
        body = {"reference": _ref(number=number), "limit": 1}
        assert client.post(_TARGET, json=body).status_code == 200
        images = client.app.state.entry_images
        images.files[f"detail/{number:05}.webp"].write_bytes(b"replaced")
        response = client.post(_TARGET, json=body)
        assert response.status_code == 422
        assert "cards" not in response.json()
        body["reference"] = _ref(number=3 - number)
        assert client.post(_TARGET, json=body).status_code == 200
        if number == 1:
            assert client.post(_BASE, json={"entity_id": "shared"}).json()["cards"] == []


@pytest.mark.parametrize("kind", ["detail", "thumb"])
def test_unservable_top_asset_does_not_consume_the_only_result_slot(tmp_path, kind):
    with _atlas(tmp_path) as client:
        state = client.app.state.dataset_apps["coast"].state
        body = {"reference": _ref(), "limit": 1}
        assert _ids(client.post(_TARGET, json=body).json()["cards"]) == [["shared", "grouped"]]
        state.entry_images.files[f"{kind}/00001.webp"].unlink()
        assert state.entry_images.file(_version("coast"), kind, "00001.webp") is None
        cards = client.post(_TARGET, json=body).json()["cards"]
        assert _ids(cards) == [["nearby"]]
        assert cards[0]["match"] == "possible" and cards[0]["thumbnail"] == _url("coast", 6, "thumb")


def test_cross_dataset_neighbours_keep_target_scope_and_grouping_but_allow_a_shared_id(atlas):
    response = atlas.post(_TARGET, json={"reference": _ref(), "limit": 100})
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"dataset_id", "build_id", "cards"}
    assert data["dataset_id"] == "coast" and data["build_id"] == "coast-detail"
    cards = data["cards"]
    assert len(cards) == 12
    assert _ids(cards[:2]) == [["shared", "grouped"], ["nearby"]]
    assert cards[0]["match"] == "strong" and all(c["match"] == "possible" for c in cards[1:])
    assert all(set(c) == {"thumbnail", "match", "entries"} for c in cards)
    assert all(c["thumbnail"].startswith("/datasets/coast/media/entry-images/") for c in cards)
    for filters, expected in [
        ({"scope": "dlc", "strict_scope": True}, [["nearby"]]),
        ({"types": ["spell"]}, [["grouped"]]), ({"regions": ["other"]}, [["other"]]),
        ({"types": ["unknown"]}, []), ({"types": ["weapon"], "limit": 1}, [["shared"]]),
    ]:
        result = atlas.post(_TARGET, json={"reference": _ref(), **filters})
        assert result.status_code == 200 and _ids(result.json()["cards"]) == expected


def test_exact_alternative_is_selected_and_all_same_entry_variants_are_excluded_locally(atlas):
    selected = _ref(number=2)
    cross = atlas.post(_TARGET, json={"reference": selected, "limit": 1}).json()["cards"]
    assert _ids(cross) == [["alternate"]] and cross[0]["match"] == "strong"
    reverse = atlas.post(_BASE, json={"reference": _ref("coast", eid="alternate", number=2)}).json()["cards"]
    assert reverse[0]["thumbnail"] == _url("eldenring", 2, "thumb")
    for body in ({"reference": selected}, {"reference": _ref()}, {"entity_id": "shared"}):
        local = atlas.post(_BASE, json=body).json()["cards"]
        assert _ids(local) == [["other"]] and local[0]["match"] == "possible"


@pytest.mark.parametrize("reference", [
    _ref("missing"), _ref("old"), _ref("plain"), _ref("hidden", eid="hidden", number=4),
    _ref(eid="hidden", number=4), _ref(eid="unindexed", number=5),
    _ref(eid="missing"), _ref(eid="other"), _ref(number=7), _ref(number=3),
    {**_ref(), "build_id": "eldenring-rag"}, {**_ref(), "build_id": "outdated"},
    {**_ref(), "detail_url": _url("coast", 1)},
])
def test_stale_hidden_wrong_entity_and_unindexed_references_are_rejected_even_for_empty_ranges(atlas, reference):
    response = atlas.post(_TARGET, json={"reference": reference, "types": ["unknown"]})
    assert response.status_code == 422
    assert reference["detail_url"] not in response.text and "cards" not in response.json()


@pytest.mark.parametrize("url", [
    "https://example.invalid/icon.webp", "file:///private/image", "C:\\private\\icon.webp",
    _url("eldenring", 1, "thumb"), _url("eldenring", 1) + "?cache=1",
    _url("eldenring", 1).replace("/detail/", "/thumb/../detail/"),
])
def test_reference_is_an_exact_local_detail_resource_and_never_a_user_path(atlas, url):
    assert atlas.post(_TARGET, json={"reference": {**_ref(), "detail_url": url}}).status_code == 422


@pytest.mark.parametrize("body", [
    {}, {"reference": {}}, {"reference": {**_ref(), "extra": "x"}},
    {"entity_id": "shared", "reference": _ref()}, {"rgb": _RGB, "reference": _ref()},
    {"rgb": _RGB, "entity_id": "shared"}, {"reference": _ref(), "query": ["text"]},
    {"reference": _ref(), "offset": 1}, {"reference": _ref(), "require_all_terms": True},
], ids=["none", "incomplete", "unknown", "id-ref", "upload-ref", "upload-id", "bad-text", "page", "strict-terms"])
def test_icon_search_requires_exactly_one_source(atlas, body):
    assert atlas.post(_TARGET, json=body).status_code == 422


@pytest.mark.parametrize(("field", "value"), [
    ("model", "other-tower"), ("revision", "other-checkpoint"), ("preprocessing", "another-background"),
    ("schema_version", 3),
])
def test_tower_identity_is_rechecked_at_query_time(atlas, monkeypatch, field, value):
    source = atlas.app.state.icon_search
    monkeypatch.setattr(source, "manifest", source.manifest.model_copy(update={field: value}))
    assert atlas.post(_TARGET, json={"reference": _ref()}).status_code == 422


@pytest.mark.parametrize("change", ["before", "during", "withdrawn"])
def test_cross_catalogue_reference_must_remain_bound_during_scoring(atlas, monkeypatch, change):
    source = atlas.app.state.icon_search
    original = np.einsum
    calls = []

    def invalidate(*args, **kwargs):
        calls.append(1)
        if change == "withdrawn":
            monkeypatch.delitem(source.visual.images.images, "shared")
        else:
            monkeypatch.setattr(source.visual.images, "mapping_sha256", "f" * 64)
        return original(*args, **kwargs)

    if change == "before":
        monkeypatch.setattr(source.visual.images, "mapping_sha256", "f" * 64)
    monkeypatch.setattr(np, "einsum", invalidate)
    response = atlas.post(_TARGET, json={"reference": _ref()})
    assert response.status_code == 422
    assert "cards" not in response.json() and _ref()["detail_url"] not in response.text
    assert len(calls) == (0 if change == "before" else 1)


@pytest.mark.parametrize(("removed", "expected"), [
    (["grouped"], ["shared"]), (["shared"], ["grouped"]), (["shared", "grouped"], ["nearby"]),
])
def test_cross_catalogue_withdrawal_does_not_consume_a_group_slot(atlas, monkeypatch, removed, expected):
    target = atlas.app.state.dataset_apps["coast"].state.icon_search
    original = np.einsum

    def withdraw(*args, **kwargs):
        for eid in removed:
            monkeypatch.delitem(target.visual.images.images, eid)
        return original(*args, **kwargs)

    monkeypatch.setattr(np, "einsum", withdraw)
    response = atlas.post(_TARGET, json={"reference": _ref(), "limit": 1})
    assert response.status_code == 200
    assert _ids(response.json()["cards"]) == [expected]


@pytest.mark.parametrize("surviving", [None, "nearby"])
def test_bulk_withdrawal_skips_remaining_hidden_thumbnails(atlas, monkeypatch, surviving):
    state = atlas.app.state.dataset_apps["coast"].state
    rows = [{"id": key} for key in state.catalog_service.article_names]
    monkeypatch.setattr(state.catalog_service, "_sorted_rows", rows, raising=False)
    checked = []
    original = state.entry_images.thumbnail_path

    def read(image):
        result = original(image)
        checked.append(image.thumbnail.url)
        for row in rows:
            if row["id"] != surviving:
                row["withdrawn"] = True
        return result

    monkeypatch.setattr(state.entry_images, "thumbnail_path", read)
    response = atlas.post(_TARGET, json={"reference": _ref(), "limit": 1 if not surviving else 4})
    assert response.status_code == 200
    assert _ids(response.json()["cards"]) == ([[surviving]] if surviving else [])
    assert len(checked) == (4 if surviving else 1)


def test_final_thumbnail_withdrawal_recovers_the_next_eligible_icon(atlas, monkeypatch):
    images = atlas.app.state.dataset_apps["coast"].state.entry_images
    original = images.thumbnail_path
    checked = []

    def read(image):
        path = original(image)
        if not checked:
            for eid in ("shared", "grouped"):
                monkeypatch.delitem(images.images, eid)
        checked.append(image.thumbnail.url)
        return path

    monkeypatch.setattr(images, "thumbnail_path", read)
    response = atlas.post(_TARGET, json={"reference": _ref(), "limit": 1})
    assert response.status_code == 200
    assert _ids(response.json()["cards"]) == [["nearby"]]
    assert checked == [_url("coast", n, "thumb") for n in (1, 6)]


@pytest.mark.parametrize("value", [np.nan, np.inf, -np.inf])
@pytest.mark.parametrize("cross", [False, True])
def test_nonfinite_neighbour_scores_report_a_fault_and_recover(atlas, monkeypatch, value, cross):
    from elden_rag.application import visual_search_service as service

    body = {"reference": _ref()} if cross else {"entity_id": "nearby"}
    with monkeypatch.context() as patch:
        if cross:
            patch.setattr(np, "einsum", lambda _, matrix, _v: np.full(len(matrix), value))
        else:
            patch.setattr(service, "matrix_scores", lambda matrix, _: [value] * len(matrix))
        response = atlas.post(_TARGET, json=body)
        assert response.status_code == 503 and "cards" not in response.json()
    assert atlas.post(_TARGET, json=body).json()["cards"]


def test_no_pixel_matching_for_a_withdrawn_only_candidate(atlas, monkeypatch):
    target = atlas.app.state.dataset_apps["coast"].state.icon_search
    calls = []
    monkeypatch.delitem(target.visual.images.images, "alternate")
    monkeypatch.setattr(target, "matcher", SimpleNamespace(match=lambda *_a, **_kw: calls.append(1) or {}))
    response = atlas.post(_TARGET, json={"rgb": _RGB, "types": ["armor"]})
    assert response.status_code == 200 and response.json()["cards"] == []
    assert not calls


def test_detached_child_cannot_still_lend_its_index_to_a_mounted_peer(atlas, monkeypatch):
    body = {"reference": _ref("coast", eid="alternate", number=2)}
    assert atlas.post(_BASE, json=body).json()["cards"]
    monkeypatch.delitem(atlas.app.state.dataset_apps, "coast")
    response = atlas.post(_BASE, json=body)
    assert response.status_code == 422
    assert "cards" not in response.json() and body["reference"]["detail_url"] not in response.text


@pytest.mark.parametrize("kind", ["pixels", "empty", "neighbours", "cross"])
def test_withdrawing_target_while_matching_discards_result(atlas, monkeypatch, kind):
    from elden_rag.application import visual_search_service as service

    state = atlas.app.state.dataset_apps["coast"].state
    icons = state.icon_search
    calls = []

    def withdraw():
        calls.append(True)
        monkeypatch.setattr(state, "icon_search", None)

    if kind in ("pixels", "empty"):
        def match(pixels, indices, *, threshold):
            withdraw()
            return {} if kind == "empty" else {indices[0]: threshold}

        monkeypatch.setattr(icons, "matcher", SimpleNamespace(match=match))
        body = {"rgb": _RGB}
    else:
        module, name = (np, "einsum") if kind == "cross" else (service, "matrix_scores")
        original = getattr(module, name)

        def score(*args, **kwargs):
            withdraw()
            return original(*args, **kwargs)

        monkeypatch.setattr(module, name, score)
        body = {"reference": _ref()} if kind == "cross" else {"entity_id": "nearby"}
    response = atlas.post(_TARGET, json=body)
    assert calls == [True]
    assert response.status_code == 503
    assert "cards" not in response.json() and _RGB not in response.text


def test_local_image_source_withdrawn_while_scoring_cannot_return_neighbours(atlas, monkeypatch):
    from elden_rag.application import visual_search_service as service

    icons = atlas.app.state.dataset_apps["coast"].state.icon_search
    original = service.matrix_scores

    def score(*args, **kwargs):
        monkeypatch.delitem(icons.visual.images.images, "nearby")
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "matrix_scores", score)
    response = atlas.post(_TARGET, json={"entity_id": "nearby"})
    assert response.status_code == 200 and response.json()["cards"] == []


def test_retained_cross_library_error_does_not_pin_either_matrix(tmp_path, monkeypatch):
    from weakref import ref
    from elden_rag.interfaces.visual_setup import release_visual_services

    with _atlas(tmp_path) as client:
        root = client.app
        child = root.state.dataset_apps["coast"]
        source, target = root.state.icon_search, child.state.icon_search
        refs = [ref(source.vectors), ref(target.vectors)]
        original = np.einsum

        def score(*args, **kwargs):
            scores = original(*args, **kwargs)
            release_visual_services(child)
            release_visual_services(root)
            return scores

        monkeypatch.setattr(np, "einsum", score)
        with pytest.raises(ValueError, match="released") as caught:
            target.search_reference(source=source, allowed=frozenset(_DESTINATION), limit=1, **_ref())
        assert caught.value.__traceback__ is not None
        assert all(link() is None for link in refs)


@pytest.mark.parametrize("cross", [False, True])
@pytest.mark.parametrize("chained", [False, True])
def test_failed_neighbour_scoring_does_not_own_retired_maps(tmp_path, monkeypatch, cross, chained):
    from weakref import ref
    from elden_rag.application import visual_search_service as service
    from elden_rag.interfaces.visual_setup import release_visual_services

    def compute(*_args):
        raise ValueError("invalid matrix")

    def fail(*args, **_kwargs):
        if chained:
            try:
                compute(*args)
            except ValueError as error:
                raise RuntimeError("neighbour scoring failed") from error
        raise RuntimeError("neighbour scoring failed")

    with _atlas(tmp_path) as client:
        root = client.app
        child = root.state.dataset_apps["coast"]
        source, target = root.state.icon_search, child.state.icon_search
        refs = [ref(source.vectors), ref(target.vectors)]
        monkeypatch.setattr(np, "einsum", fail)
        monkeypatch.setattr(service, "matrix_scores", fail)
        with pytest.raises(RuntimeError, match="neighbour scoring failed") as caught:
            if cross:
                target.search_reference(source=source, allowed=frozenset(_DESTINATION), limit=1, **_ref())
            else:
                target.search(entity_id="nearby", pixels=None, allowed=frozenset(_DESTINATION), limit=1)
        release_visual_services(child)
        release_visual_services(root)
        assert caught.value.__traceback__ is not None
        if chained:
            assert isinstance(caught.value.__cause__, ValueError)
            assert caught.value.__cause__.__traceback__ is not None
        assert all(link() is None for link in refs)


def test_uploaded_pixels_and_missing_indices_keep_their_original_capabilities(atlas, monkeypatch):
    assert atlas.post(_TARGET, json={"rgb": _RGB}).status_code == 503
    assert atlas.post("/datasets/plain/v1/icon-search", json={"reference": _ref()}).status_code == 503
    target = atlas.app.state.dataset_apps["coast"].state.icon_search

    def match(pixels, indices, *, threshold):
        assert len(pixels) == 224 * 224 * 3 and len(indices) == 1
        return {indices[0]: threshold}

    monkeypatch.setattr(target, "matcher", SimpleNamespace(match=match))
    cards = atlas.post(_TARGET, json={"rgb": _RGB, "types": ["armor"]}).json()["cards"]
    assert _ids(cards) == [["alternate"]] and cards[0]["match"] == "strong"


@pytest.mark.parametrize(("dataset", "permission"), [("eldenring", "entry_links"), ("sample-guide", "guide_mentions")])
@pytest.mark.parametrize("withdraw", ["permission", "index", "reader"])
def test_batch_crop_rechecks_local_edition_and_permission_after_each_match(
    tmp_path, monkeypatch, dataset, permission, withdraw,
):
    from elden_rag.interfaces import catalog_routes
    from elden_rag.interfaces.visual_setup import release_visual_services

    monkeypatch.setenv("ELDEN_RAG_VISUAL_ROOT", str(tmp_path / "visual"))
    monkeypatch.setenv("ELDEN_RAG_ICON_ROOT", str(tmp_path / "icons"))
    for key in ("PUBLIC_BASE_URL", "ICON_GALLERY_ROOT", "VISUAL_ENCODER_ROOT"):
        monkeypatch.delenv("ELDEN_RAG_" + key, raising=False)
    app = _mount(tmp_path, dataset, _SOURCE)
    state = app.state
    icons = state.icon_search
    build = state.catalog_service.build_id
    reader = SimpleNamespace(build_id=build, public_only=False)
    state.catalog_service.repository = reader
    state.detail_projection_service = SimpleNamespace(repository=reader)
    sources = {dataset: (icons, frozenset(icons.visual.entries))}
    state.indexed_icon_sources = sources
    caps = {}
    calls = []

    def match(pixels, indices, *, threshold):
        calls.append(len(pixels))
        if len(calls) == 1:
            if withdraw == "permission":
                caps.clear()
            elif withdraw == "index":
                state.indexed_icon_sources = {}
            else:
                state.detail_projection_service.repository = SimpleNamespace(build_id=build)
        return {indices[0]: threshold}

    icons.matcher = SimpleNamespace(match=match)
    body = {"rgb": _RGB, "batch_build": build, "types": ["weapon"], "limit": 12, "query": ""}
    try:
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
            # Tiny catalogues have no release pins. Supply the capability bit
            # only after checking the unapproved reader is denied by default.
            assert client.post(_BASE, json=body).status_code == 403
            monkeypatch.setattr(catalog_routes, "entry_capabilities", lambda *_a, **_kw: caps)
            caps[permission] = True
            assert client.post(_BASE, json={**body, "batch_build": "old"}).status_code == 403
            forwarded = client.post(_BASE, json=body, headers={"X-Forwarded-Host": "wiki.example"})
            assert forwarded.status_code == (503 if dataset.endswith("-guide") else 403)
            assert client.post(_BASE, json={"entity_id": "shared", "batch_build": build}).status_code == 422
            assert not calls
            response = client.post(_BASE, json=body)
            assert response.status_code == 403 and "cards" not in response.json() and _RGB not in response.text
            caps[permission] = True
            state.indexed_icon_sources = sources
            state.detail_projection_service.repository = reader
            recovered = client.post(_BASE, json=body)
            assert recovered.status_code == 200 and recovered.json()["cards"]
            assert calls == [224 * 224 * 3] * 2
    finally:
        release_visual_services(app)

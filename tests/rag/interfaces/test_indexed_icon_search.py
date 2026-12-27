"""Cross-catalogue neighbours from mounted, build-bound icon matrices only."""
from __future__ import annotations

from hashlib import sha256
import json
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


def _mount(root, dataset, entries, revision="same"):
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

    state.catalog_service = SimpleNamespace(
        build_id=f"{dataset}-detail", article_names=visible, eligible_entity_ids=eligible,
        resolve_regions=lambda regions: regions, summary=lambda: {"facets": {}},
    )
    state.scope_capability = compute_scope_capability(total=2, base_count=1, dlc_count=1)
    install_catalog_routes(app)
    return app


@pytest.fixture(scope="module")
def atlas(tmp_path_factory):
    root = tmp_path_factory.mktemp("icon-references")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("ELDEN_RAG_VISUAL_ROOT", str(root / "visual"))
        patch.setenv("ELDEN_RAG_ICON_ROOT", str(root / "icons"))
        for key in ("ICON_GALLERY_ROOT", "VISUAL_ENCODER_ROOT", "COMPARISON_ROOT"):
            patch.delenv(f"ELDEN_RAG_{key}", raising=False)
        base = _mount(root, "eldenring", _SOURCE)
        children = {
            "coast": _mount(root, "coast", _DESTINATION),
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

"""V02. Cold mounts of two synthetic releases only, with no listener or live registry."""

from __future__ import annotations

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing, contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from threading import Barrier
from types import SimpleNamespace
from typing import Iterator
import weakref

from fastapi.testclient import TestClient
import numpy as np
import pytest

from elden_rag.application import SearchService
from elden_rag.config import Profile
from elden_rag.domain.dataset import Address, Evidence, Mapping, Publication, Release
from elden_rag.domain.multimodal import VisualBuild
from elden_rag.evaluation.build.comparisons import build_comparisons
from elden_rag.evaluation.comparison_inventory import snapshots
from elden_rag.ingest.comparison_review import ComparisonReview
from elden_rag.interfaces.api import create_app
from elden_rag.retrieval.pagination import filter_hash
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.visual_store import IconManifest, VisualManifest
from tests.rag.interfaces.test_map_points import ENV, MARKERS, PICKER, ROUTES, _bundle, _encoded
from tests.rag.interfaces.test_scope_capabilities import _build_dataset_pair
from tests.rag.interfaces.test_ui_shell import _write_dist

from .test_verify_catalog_release import CHANGED, ICON


pytestmark = pytest.mark.synthetic_contract
BASE, MOD = "eldenring", "tide"
SWORD, OTHER = "er:weapon:9060000", "er:weapon:9060001"
PAIR = "/v1/dataset-comparisons"
PREFIX = "/datasets/" + MOD
ROOT = Path(__file__).resolve().parents[3]


def _digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _write(path: Path, value: dict | list) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


@dataclass(frozen=True)
class ReleaseFixture:
    root: Path
    base: Publication
    rag: str
    detail: str
    comparison: str
    media_path: str
    route: str
    point_pin: str
    review_pin: str


def _layer(folder: Path, dataset: str, baseline: dict | None = None) -> dict:
    pointer = folder / "current-manifest.json"
    current = json.loads(pointer.read_bytes())
    path = folder / current["database_path"]
    build = current["active_build_id"]
    with closing(sqlite3.connect(path)) as db:
        db.execute("UPDATE chunks SET sources_json = json_set(sources_json, '$[0].dataset', ?)", (dataset,))
        if baseline and dataset == BASE:
            refs = [dict(source_id="local_regulation", kind="fact", game_version="1.17.1",
                         license="synthetic-test-only", usage_restrictions="local")]
            db.execute("""
                INSERT INTO acquisitions
                (acquisition_id, build_id, entity_id, region, location, acquisition_type,
                 local_param_row_id, source_record_id, source_tags_json, verification_status, source_refs_json)
                VALUES ('synthetic-chest', ?, ?, 'Test region', 'Test tower', 'chest',
                        'test-row', 'test-source', '[]', 'verified', ?)
            """, (build, SWORD, json.dumps(refs)))
        db.commit()
    binding = dict(database_sha256=_digest(path))
    if baseline:
        binding.update(rag_baseline=baseline, options=dict(
            detail_game_version="1.17.1",
            entry_content=dict(version="entry-content-build-v1", enrichments=sha256(b"synthetic").hexdigest()),
        ))
    manifest = folder / current["build_manifest_path"]
    _write(manifest, json.loads(manifest.read_bytes()) | binding)
    _write(pointer, current | binding | dict(build_manifest_sha256=_digest(manifest)))
    return dict(build_id=build, database_sha256=binding["database_sha256"])


def _databases(root: Path, dataset: str, tag: str, baseline: Release | None) -> tuple[Publication, str, str]:
    pair = _build_dataset_pair(root / dataset, dataset_id=tag + dataset[:3])
    rag = _layer(pair["rag_root"], dataset)
    detail = _layer(pair["detail_root"], dataset, rag)
    owner = Release(game=BASE, dataset=dataset, release="synthetic-" + tag)
    pub = Publication(identity=owner, baseline=baseline, scope="snapshot", languages=("zh-CN", "en"),
                      label_en="Synthetic " + dataset, rag_sha256=rag["database_sha256"],
                      detail_sha256=detail["database_sha256"])
    return pub, rag["build_id"], detail["build_id"]


def _comparison(root: Path, base: Publication, mod: Publication, rag: str, detail: str) -> str:
    hybrid = (ROOT / "config/rag/hybrid-serving.toml").read_text(encoding="utf-8")
    (root / "offline.toml").write_text(hybrid.replace("enabled = true", "enabled = false", 1), encoding="utf-8")
    child = dict(
        id=MOD, label="潮汐测试", version=mod.identity.release, publication=mod.model_dump(mode="json"),
        config_path=f"{MOD}/local-full.toml", project_root=MOD, data_root=MOD,
        rag_root=f"{MOD}/rag", detail_root=f"{MOD}/detail", rag_build_id=rag, detail_build_id=detail,
        feedback_root="feedback-tide", hybrid_config_path="offline.toml", require_hybrid=False,
        vector_manifest_path="unused", runtime_manifest_path="unused",
    )
    registry = _write(root / "registry.json", dict(
        schema_version=2, base=base.model_dump(mode="json"), datasets=[child],
    ))
    link = Mapping(
        original=Address(owner=base.identity, entity=SWORD),
        target=Address(owner=mod.identity, entity=OTHER), status="matched",
        proof=Evidence(owner=mod.identity, source="synthetic-recovery", locator="private-synthetic",
                       revision=mod.identity.release, license="synthetic", reviewed=True, uses=("local", "display")),
    )
    plan = ComparisonReview(schema_version=1, base=base, mods=(mod,), mappings=(link,))
    review = _write(root / "comparison-review.json", plan.model_dump(mode="json"))
    pin, count = build_comparisons(review, root / "comparisons", approved_review=_digest(review),
                                   stores=snapshots(registry, root / BASE / "detail"))
    assert count == 1
    return pin


def _gallery(level: int) -> np.ndarray:
    pixels = np.zeros((2, 32, 32, 4), dtype=np.uint8)
    pixels[:, :, :, 3] = 255
    pixels[0, :16, :, :3] = level
    pixels[1, :, :16, :3] = level
    return pixels


def _images(root: Path, tag: str, rag: str, detail: str) -> str:
    """Two synthetic WebPs and tiny, deliberately identical nearest-neighbour vectors."""
    folder = root / "visual" / BASE
    version = "ei-" + sha256(tag.encode()).hexdigest()[:16]
    entries, rows = {}, []
    for number, (eid, image) in enumerate(((SWORD, ICON), (OTHER, CHANGED)), start=1):
        pair = {}
        for kind in ("detail", "thumb"):
            relative = f"{version}/{kind}/{number:05}.webp"
            file = folder / relative
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(image)
            pair["detail" if kind == "detail" else "thumbnail"] = dict(
                url="/media/entry-images/" + relative, width=2, height=1,
            )
        entries[eid] = pair
        rows.append(dict(asset_sha256=sha256(image).hexdigest(), entity_id=eid,
                         name="Synthetic " + str(number), entity_type="weapon", variant=None))
    manifest = _write(folder / "manifest.json", dict(schema_version=1, asset_version=version,
                      rag_build_id=rag, detail_build_ids=[detail], entries=entries))
    common = dict(
        build=VisualBuild(dataset_id=BASE, rag_build_id=rag, detail_build_id=detail,
                          image_manifest_sha256=_digest(manifest)),
        model="google/siglip2-base-patch16-224", revision="synthetic-" + tag,
        entries_sha256=_digest(_write(folder / "entries.json", rows)),
    )
    vectors = np.zeros((2, 768), dtype=np.float16)
    vectors[:, 0] = 1
    icons = root / "icons" / BASE
    icons.mkdir(parents=True)
    np.save(icons / "gallery.npy", _gallery(200 if tag == "old" else 210))
    for directory in (folder, icons):
        np.save(directory / "vectors.npy", vectors)
    visual = VisualManifest(**common, schema_version=1, preprocessing="black-premultiplied-bilinear-224-v1",
                            encoder_sha256="a" * 64, tokenizer_sha256="b" * 64, threshold=.1,
                            strong_threshold=.2, vectors_sha256=_digest(folder / "vectors.npy"))
    index = IconManifest(**common, schema_version=2, preprocessing="charcoal-34-bilinear-224-v1",
                         gallery_sha256=_digest(icons / "gallery.npy"), threshold=.9,
                         vectors_sha256=_digest(icons / "vectors.npy"))
    _write(folder / "visual-manifest.json", visual.model_dump(mode="json"))
    _write(icons / "icon-manifest.json", index.model_dump(mode="json"))
    return entries[SWORD]["detail"]["url"]


def _points(root: Path, detail: str, digest: str) -> tuple[str, str, str]:
    source, review = _bundle()
    route = filter_hash(("map-routes-v1", BASE, detail, digest, "acquisition", "synthetic-chest"))
    for file, key in ((source, "markers"), (review, "approvals")):
        file.update(build_id=detail, detail_sha256=digest)
        sheet = file["sheets"][0]
        file["sheets"] = [sheet]
        sheet["space"]["build_id"] = detail
        row = sheet[key][0]
        row.update(entity_id=SWORD, member_id=SWORD, build_id=detail, acquisition_id="synthetic-chest",
                   route_id=route, method="chest")
        sheet[key] = [row]
    left, right = _encoded(source, review)
    (root / "points.json").write_bytes(left)
    (root / "review.json").write_bytes(right)
    return route, sha256(left).hexdigest(), sha256(right).hexdigest()


def _release(root: Path, tag: str) -> ReleaseFixture:
    base, rag, detail = _databases(root, BASE, tag, None)
    mod, mod_rag, mod_detail = _databases(root, MOD, tag, base.identity)
    comparison = _comparison(root, base, mod, mod_rag, mod_detail)
    _write(root / "config/rag/catalog-release.json", {"player-v5": {BASE: {
        "rag": [rag, base.rag_sha256], "detail": [detail, base.detail_sha256],
    }}})
    _write_dist(root)
    return ReleaseFixture(root, base, rag, detail, comparison, _images(root, tag, rag, detail),
                          *_points(root, detail, base.detail_sha256))


@pytest.fixture(scope="module")
def releases(tmp_path_factory: pytest.TempPathFactory) -> tuple[ReleaseFixture, ReleaseFixture]:
    root = tmp_path_factory.mktemp("synthetic-recovery")
    return _release(root / "previous", "old"), _release(root / "candidate", "new")


@contextmanager
def _mount(active: ReleaseFixture, *, withdrawn: frozenset[str] = frozenset(),
           resources: ReleaseFixture | None = None, gallery: ReleaseFixture | None = None,
           registry: Path | None = None, optional: frozenset[str] = frozenset()) -> Iterator[TestClient]:
    pack = resources or active
    root = active.root
    with pytest.MonkeyPatch.context() as env:
        for key in tuple(os.environ):
            if key.startswith("ELDEN_RAG_"):
                env.delenv(key)
        env.setenv("ELDEN_RAG_DATA_ROOT", str(root / BASE))
        if "comparison" not in withdrawn:
            env.setenv("ELDEN_RAG_COMPARISON_ROOT", str(pack.root / "comparisons"))
            env.setenv("ELDEN_RAG_COMPARISON_SHA256", pack.comparison)
        if "images" not in withdrawn:
            env.setenv("ELDEN_RAG_ENTRY_IMAGES_ROOT", str(pack.root / "visual" / BASE))
            env.setenv("ELDEN_RAG_VISUAL_ROOT", str(pack.root / "visual"))
            env.setenv("ELDEN_RAG_ICON_ROOT", str(pack.root / "icons"))
            if "gallery" not in withdrawn:
                env.setenv("ELDEN_RAG_ICON_GALLERY_ROOT", str((gallery or pack).root / "icons"))
        if "points" not in withdrawn:
            pins = (pack.root / "points.json", pack.point_pin, pack.root / "review.json", pack.review_pin)
            for name, pin in zip(ENV, pins, strict=True):
                env.setenv(name, str(pin))
        with ReadOnlyRepository.open_current(root / BASE / "rag") as repo:
            service = SearchService(repo, profile=Profile.LOCAL_FULL)
            with closing(service):
                app = create_app(
                    service, output_root=root / BASE / "rag", detail_output_root=root / BASE / "detail",
                    config_path=root / BASE / "local-full.toml", project_root=root, mcp_enabled=False,
                    ui_enabled=True, ui_default_entry=True, ui_dist=root / "dist",
                    datasets_config_path=registry or root / "registry.json", optional_datasets=optional,
                )
                with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 43121)) as client:
                    yield client


def _reading(client: TestClient, release: ReleaseFixture, *, images: bool) -> dict:
    redirect = client.get("/", follow_redirects=False)
    assert redirect.status_code == 307 and redirect.headers["location"] == "/ui/"
    shell = client.get("/ui/")
    assert shell.status_code == 200 and "P6 shell" in shell.text
    diagnostics = client.get("/v1/diagnostics").json()
    assert (diagnostics["build_id"], diagnostics["detail"]["build_id"]) == (release.rag, release.detail)
    picker = client.get(PICKER)
    assert picker.status_code == 200 and picker.headers["cache-control"] == "private, no-store"
    choices = {row["id"]: row for row in picker.json()["datasets"]}
    assert set(choices) == {BASE, MOD}
    discovered = {row["id"]: row for row in client.get("/v1/datasets").json()["datasets"]}
    assert discovered.keys() == choices.keys()
    for dataset, row in choices.items():
        assert row["available"] and row["capabilities"]["catalog"] and row["capabilities"]["detail"]
        for key in ("dataset_comparison", "similar_icons", "icon_search", "indexed_icon_sources"):
            assert row["capabilities"].get(key) == discovered[dataset]["capabilities"].get(key)
        assert row["release"]["release"] == release.base.identity.release
        summary = row["catalog_summary"]
        assert summary["total"] == 6 and summary["category_counts"]["weapons"] == 2
        assert summary["illustrated"] == (2 if dataset == BASE and images else 0)
        page = client.post(row["api_prefix"] + "/v1/catalog", json={"types": ["weapon"]})
        assert page.status_code == 200
        assert page.json()["total"] == 2 and {item["id"] for item in page.json()["items"]} == {SWORD, OTHER}
        assert ("/media/entry-images/" in page.text) == (dataset == BASE and images)
        for name in ("名刀月隐", "Moonveil"):
            result = client.post(row["api_prefix"] + "/v1/search?view=player", json={"query": name})
            assert result.status_code == 200
            assert result.json()["ordered_result_ids"] == [SWORD]
            assert ("/media/entry-images/" in result.text) == (dataset == BASE and images)
    return choices


def _comparisons(client: TestClient, choices: dict, enabled: bool) -> None:
    for key in (BASE, MOD):
        assert bool(choices[key]["capabilities"].get("dataset_comparison")) == enabled
    forward = client.get(PAIR, params={"entity_id": SWORD})
    reverse = client.get(PREFIX + PAIR, params={"entity_id": OTHER})
    assert forward.status_code == reverse.status_code == (200 if enabled else 503)
    assert "private-synthetic" not in forward.text + reverse.text
    if enabled:
        link, = forward.json()["items"]
        assert link["status"] == "matched" and reverse.json()["items"] == [link]
        for field, dataset, entity in (("original", BASE, SWORD), ("target", MOD, OTHER)):
            label = link[field]
            assert (label["dataset_id"], label["entity_id"]) == (dataset, entity)
            assert label["release"] == choices[dataset]["release"]["release"]
    else:
        assert "items" not in forward.json() and "items" not in reverse.json()


def _media(client: TestClient, release: ReleaseFixture, caps: dict, enabled: bool, upload: bool) -> None:
    assert bool(caps.get("similar_icons")) == enabled
    assert caps.get("indexed_icon_sources", []) == ([BASE] if enabled else [])
    assert bool(caps.get("icon_search")) == upload
    detail = client.get(f"/v1/entries/{SWORD}/detail")
    summary = client.post("/v1/entries/summary", json={"entity_ids": [SWORD]})
    assert detail.status_code == summary.status_code == 200
    assert detail.json()["build_id"] == summary.json()["build_id"] == release.detail
    assert detail.json()["entry"]["entity_id"] == summary.json()["items"][0]["entity_id"] == SWORD
    suggestions = client.post("/v1/entry-suggestions", json={"query": "Moonveil", "datasets": [BASE]})
    assert suggestions.status_code == 200 and suggestions.json()["items"][0]["id"] == SWORD
    for response in (detail, summary, suggestions):
        assert (release.media_path in response.text) == enabled
        assert ("/media/entry-images/" in response.text) == enabled
    for kind in ("detail", "thumb"):
        path = release.media_path.replace("/detail/", f"/{kind}/")
        local = client.get(path)
        assert local.status_code == (200 if enabled else 404)
        assert client.get(PREFIX + path).status_code == 404
        if enabled:
            assert local.content == ICON and local.headers["cache-control"] == "private, no-store"
        else:
            assert client.get(path, headers={"Host": "outside.example"}).status_code == 404
    icons = client.post("/v1/icon-search", json={"entity_id": SWORD})
    assert icons.status_code == (200 if enabled else 503)
    if enabled:
        assert icons.json()["build_id"] == release.detail
        assert icons.json()["cards"][0]["entries"][0]["id"] == OTHER
    else:
        assert "cards" not in icons.json()
    pixels = _gallery(200)[0, :, :, :3].repeat(7, axis=0).repeat(7, axis=1).tobytes()
    matched = client.post("/v1/icon-search", json={"rgb": b64encode(pixels).decode()})
    assert matched.status_code == (200 if upload else 503)
    if upload:
        expected = SWORD if sha256(ICON).digest() < sha256(CHANGED).digest() else OTHER
        assert matched.json()["cards"][0]["entries"][0]["id"] == expected
    else:
        assert "cards" not in matched.json()


def _public_pages(client: TestClient, release: ReleaseFixture, images: bool) -> None:
    for lang, name in (("zh", "名刀月隐"), ("en", "Moonveil")):
        listing = client.get("/entries", params={"type": "weapon", "lang": lang})
        article = client.get(f"/entries/{SWORD}", params={"lang": lang})
        assert listing.status_code == article.status_code == 200
        assert name in listing.text and name in article.text
        assert (release.media_path in article.text) == images
        assert "must-revalidate" in article.headers["cache-control"]
        if not images:
            assert "/media/entry-images/" not in listing.text + article.text
    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert "/media/entry-images/" not in sitemap.text and "private-synthetic" not in sitemap.text


def _positions(client: TestClient, release: ReleaseFixture, caps: dict, enabled: bool,
               *, child_mounted: bool = True) -> None:
    assert caps["map_routes"] and caps["map_markers"] is enabled
    params = {"entity_id": SWORD, "route_id": release.route}
    route = client.get(ROUTES, params=params)
    assert route.status_code == 200 and route.json()["total"] == 1
    clue, = route.json()["items"]
    assert (clue["method"], clue["location"], clue["route_id"]) == ("chest", "Test tower", release.route)
    assert route.json()["marker_status"] == ("verified_subset" if enabled else "no_verified_positions")
    points = client.get(MARKERS, params=params)
    assert points.status_code == 200 and points.headers["cache-control"] == "private, no-store"
    assert points.json()["build_id"] == release.detail
    assert not any(key in points.text for key in ("private-", "test-source", "projection_sha256"))
    if enabled:
        sheet, = points.json()["sheets"]
        marker, = sheet["source"]["markers"]
        assert (marker["entity_id"], marker["route_id"], marker["x"], marker["y"]) == (SWORD, release.route, 7.5, 2)
    else:
        assert points.json()["availability"] == "no_data" and points.json()["sheets"] == []
    child = client.get(PREFIX + MARKERS)
    if child_mounted:
        assert child.status_code == 200 and child.json()["sheets"] == []
    else:
        assert child.status_code == 404 and "sheets" not in child.json()


ALL = frozenset({"images", "gallery", "points", "comparison"})


def _check(client: TestClient, release: ReleaseFixture, expected: frozenset[str]) -> None:
    choices = _reading(client, release, images="images" in expected)
    base = choices[BASE]["capabilities"]
    _comparisons(client, choices, "comparison" in expected)
    _media(client, release, base, "images" in expected, {"gallery", "images"} <= expected)
    _public_pages(client, release, "images" in expected)
    _positions(client, release, base, "points" in expected)


def test_switch_rejects_old_deep_links_and_recovers_the_last_allowed_pair(releases):
    old, new = releases
    assert old.base.rag_sha256 != new.base.rag_sha256 and old.base.detail_sha256 != new.base.detail_sha256
    assert old.route != new.route and old.comparison != new.comparison and old.media_path != new.media_path
    for active, stale in ((old, new), (new, old), (old, new)):
        with _mount(active) as client:
            _check(client, active, ALL)
            assert client.get(stale.media_path).status_code == 404
            ref = dict(dataset_id=BASE, entity_id=SWORD, build_id=stale.detail, detail_url=stale.media_path)
            assert client.post("/v1/icon-search", json={"reference": ref}).status_code == 422
            for path in (MARKERS, ROUTES):
                data = client.get(path, params={"route_id": stale.route}).json()
                assert data["availability"] == "empty" and not data.get("sheets", data.get("items"))


@pytest.mark.parametrize("disabled", [frozenset({key}) for key in sorted(ALL)] + [ALL],
                         ids=["comparison", "gallery", "images", "points", "all"])
def test_latest_withdrawal_is_reapplied_to_every_cold_mount(releases, disabled):
    previous, candidate = releases
    for active in (candidate, previous):
        # Operator input is newer than either immutable release. Old files still exist.
        assert (active.root / "review.json").is_file()
        assert (active.root / "visual" / BASE / "manifest.json").is_file()
        assert (active.root / "comparisons/manifest.json").is_file()
        with _mount(active, withdrawn=disabled) as client:
            _check(client, active, ALL - disabled)


@pytest.mark.parametrize("reverse", [False, True], ids=["old-on-new", "new-on-old"])
def test_valid_resources_from_another_release_do_not_cross_mount(releases, reverse):
    resources, active = reversed(releases) if reverse else releases
    with _mount(active, resources=resources) as client:
        _check(client, active, frozenset())
        assert client.get(resources.media_path).status_code == 404


@pytest.mark.parametrize("field,disabled", [
    ("comparison", "comparison"), ("point_pin", "points"), ("review_pin", "points"),
])
def test_old_digest_with_current_file_closes_only_the_dependent_capability(releases, field, disabled):
    previous, candidate = releases
    stale = replace(candidate, **{field: getattr(previous, field)})
    with _mount(candidate, resources=stale) as client:
        _check(client, candidate, ALL - {disabled})


def test_stale_pixel_gallery_only_disables_uploads(releases):
    previous, candidate = releases
    with _mount(candidate, gallery=previous) as client:
        _check(client, candidate, ALL - {"gallery"})


@pytest.mark.parametrize("field", ["rag_sha256", "detail_sha256"])
def test_invalid_core_publication_stops_recovery_before_any_endpoint_is_served(releases, tmp_path, field):
    previous, candidate = releases
    manifest = json.loads((previous.root / "registry.json").read_bytes())
    manifest["base"][field] = getattr(candidate.base, field)
    bad = _write(tmp_path / "invalid-rollback.json", manifest)
    with pytest.raises(ValueError, match="publication does not match mounted databases"):
        with _mount(previous, registry=bad):
            pytest.fail("a rollback with mismatched core hashes reached serving")
    with _mount(candidate, withdrawn=ALL) as client:
        _check(client, candidate, frozenset())


def test_warm_marker_reader_honours_revocation_and_rejects_forwarded_requests(releases, tmp_path, monkeypatch):
    _, candidate = releases
    with _mount(candidate) as client:
        _check(client, candidate, ALL)
        for headers in ({"X-Forwarded-For": "127.0.0.1"}, {"Origin": "https://outside.example"}):
            caps = client.get(PICKER, headers=headers).json()["datasets"][0]["capabilities"]
            assert not caps["map_routes"] and not caps["map_markers"]
            assert not client.get(MARKERS, headers=headers).json()["sheets"]
        with monkeypatch.context() as public:
            public.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
            caps = client.get(PICKER).json()["datasets"][0]["capabilities"]
            assert not caps["map_routes"] and not caps["map_markers"]
            assert client.get(MARKERS).json()["availability"] == "no_data"
            assert not client.get(ROUTES).json()["items"]
        review = json.loads((candidate.root / "review.json").read_bytes())
        review["sheets"][0]["approvals"][0]["decision"] = "revoked"
        revoked = _write(tmp_path / "revoked-synthetic-review.json", review)
        with monkeypatch.context() as patch:
            patch.setenv(ENV[2], str(revoked))
            patch.setenv(ENV[3], _digest(revoked))
            _check(client, candidate, ALL - {"points"})


@pytest.fixture
def opened_databases(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[sqlite3.Connection]]:
    """Keep real connections alive so GC cannot make a missing close() look successful."""
    connect = sqlite3.connect
    opened: list[sqlite3.Connection] = []

    def track(*args, **kwargs) -> sqlite3.Connection:
        db = connect(*args, **kwargs)
        opened.append(db)
        return db

    monkeypatch.setattr(sqlite3, "connect", track)
    try:
        yield opened
    finally:
        for db in opened:
            db.close()


def _assert_closed(databases: list[sqlite3.Connection]) -> None:
    assert databases
    for db in databases:
        with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
            db.execute("SELECT 1")


@pytest.mark.parametrize("when", ["publishing", "before_start", "serving"])
@pytest.mark.parametrize("withdraw", ["registration", "reader", "comparison"])
def test_withdrawing_a_mount_does_not_transfer_resource_ownership(
    releases, opened_databases, monkeypatch, when, withdraw,
):
    from elden_rag.interfaces import seo_urls

    factory = create_app
    publish = seo_urls.mounted_catalogs
    calls = []
    changed = []
    borrowed = SimpleNamespace(close=lambda: calls.append("borrowed"))

    def change(root):
        changed.append(when)
        child = root.state.dataset_apps[MOD]
        if withdraw == "registration":
            del root.state.dataset_apps[MOD]
            if when != "serving":
                child.state.mcp_http_enabled = True
                child.state.mcp_server = SimpleNamespace(session_manager=SimpleNamespace(
                    run=lambda: pytest.fail("started a withdrawn child's session"),
                ))
        elif withdraw == "reader":
            child.state.search_service = borrowed
        else:
            assert root.state.comparison_store is not None
            root.state.comparison_store = borrowed

    def inject(*args, **kwargs):
        root = factory(*args, **kwargs)
        if when == "before_start":
            change(root)
        return root

    def withdraw_during_publication(root):
        result = publish(root)
        if when == "publishing" and not changed and MOD in root.state.dataset_apps:
            change(root)
        return result

    monkeypatch.setattr(seo_urls, "mounted_catalogs", withdraw_during_publication)
    monkeypatch.setitem(globals(), "create_app", inject)
    with _mount(releases[0]) as client:
        if when == "serving":
            assert client.get("/v1/health").status_code == 200
            change(client.app)
    assert changed == [when]
    assert calls == []
    _assert_closed(opened_databases)


@pytest.mark.parametrize("fail_cleanup", [False, True])
def test_child_startup_failure_releases_all_prepared_siblings(
    tmp_path, opened_databases, monkeypatch, fail_cleanup,
):
    release = _release(tmp_path / "siblings", "new")
    root = release.root
    registry = json.loads((root / "registry.json").read_bytes())
    for sibling in ("wave", "reef"):
        pub, rag, detail = _databases(root, sibling, "new", release.base.identity)
        extra = {k: v.replace(MOD, sibling) if isinstance(v, str) else v
                 for k, v in registry["datasets"][0].items()}
        extra.update(label=sibling, publication=pub.model_dump(mode="json"),
                     rag_build_id=rag, detail_build_id=detail)
        registry["datasets"].append(extra)
    path = _write(root / "siblings.json", registry)
    closed = []

    @asynccontextmanager
    async def broken_session():
        raise OSError("cannot start first session")
        yield

    def intercept(*args, **kwargs):
        app = create_app_original(*args, **kwargs)
        children = app.state.dataset_apps
        assert list(children) == [MOD, "wave", "reef"]
        children[MOD].state.mcp_http_enabled = True
        children[MOD].state.mcp_server = SimpleNamespace(session_manager=SimpleNamespace(run=broken_session))
        for key, child in children.items():
            service = child.state.search_service

            def close(name=key, original=service.close):
                closed.append(name)
                original()
                if fail_cleanup and name == "reef":
                    raise RuntimeError("failed sibling cleanup")

            monkeypatch.setattr(service, "close", close)
        return app

    create_app_original = create_app
    monkeypatch.setitem(globals(), "create_app", intercept)
    start = len(opened_databases)
    with pytest.raises(OSError, match="cannot start first session") as error:
        with _mount(release, registry=path, withdrawn=frozenset({"comparison", "images"})):
            pytest.fail("startup succeeded")
    assert sorted(closed) == sorted([MOD, "wave", "reef"])
    _assert_closed(opened_databases[start:])
    if fail_cleanup:
        assert isinstance(error.value.__cause__, RuntimeError)


def test_failed_child_mount_then_restricted_rollback_and_recovery(releases, tmp_path, opened_databases):
    previous, candidate = releases
    registry = json.loads((candidate.root / "registry.json").read_bytes())
    child, = registry["datasets"]
    for key in ("config_path", "project_root", "data_root", "rag_root", "detail_root", "feedback_root",
                "hybrid_config_path", "vector_manifest_path", "runtime_manifest_path"):
        child[key] = str(candidate.root / child[key])
    # Fail after the child has already opened both repositories.
    child["detail_build_id"] = "p5-wrong-version"
    broken = _write(tmp_path / "invalid-child.json", registry)
    with pytest.raises(ValueError, match="dataset detail build does not match registration"):
        with _mount(candidate, registry=broken):
            pytest.fail("the required child cannot be dropped silently")
    assert len(opened_databases) >= 4
    _assert_closed(opened_databases)

    with _mount(candidate, registry=broken, optional=frozenset({MOD})) as client:
        picker = client.get(PICKER)
        base, missing = picker.json()["datasets"]
        assert base["available"] and not base["capabilities"].get("dataset_comparison")
        assert missing["id"] == MOD and not missing["available"] and "catalog_summary" not in missing
        assert not any(missing["capabilities"].get(key) for key in ("detail", "catalog", "dataset_comparison"))
        assert not any(token in picker.text for token in ("p5-wrong-version", "ValueError", "invalid-child"))
        assert [row["id"] for row in client.get("/v1/datasets").json()["datasets"]] == [BASE]
        assert client.get(PREFIX + f"/v1/entries/{SWORD}/detail").status_code == 404
        assert client.get(PAIR, params={"entity_id": SWORD}).status_code == 503
        _media(client, candidate, base["capabilities"], True, True)
        _positions(client, candidate, base["capabilities"], True, child_mounted=False)
    _assert_closed(opened_databases)

    # The old package contains media and comparisons, but new withdrawals still apply.
    withdrawn = frozenset({"comparison", "images"})
    with _mount(previous, withdrawn=withdrawn) as client:
        _check(client, previous, ALL - withdrawn)
        assert client.get(candidate.media_path).status_code == 404
    _assert_closed(opened_databases)
    with _mount(candidate) as client:
        _check(client, candidate, ALL)
    _assert_closed(opened_databases)


def test_concurrent_local_and_forwarded_reads_release_resources_after_interruption(releases, opened_databases):
    _, candidate = releases
    gate = Barrier(2, timeout=10)
    forwarded = {"X-Forwarded-For": "127.0.0.1"}

    def read_pair(public: bool) -> None:
        headers = forwarded if public else {}
        gate.wait()
        picker = client.get(PICKER, headers=headers)
        assert picker.status_code == 200 and picker.headers["cache-control"] == "private, no-store"
        base, mod = picker.json()["datasets"]
        assert (base["id"], mod["id"]) == (BASE, MOD)
        assert base["capabilities"]["map_markers"] is not public
        assert base["capabilities"]["map_routes"] is not public
        gate.wait()
        response = client.get(MARKERS, params={"entity_id": SWORD}, headers=headers)
        assert response.status_code == 200
        assert bool(response.json()["sheets"]) is not public
        assert response.headers["cache-control"] == "private, no-store"

    with pytest.raises(RuntimeError, match="synthetic interruption"):
        with _mount(candidate) as client:
            app = client.app
            vectors = [weakref.ref(app.state.icon_search.vectors),
                       weakref.ref(app.state.icon_search.visual.store.vectors)]
            with ThreadPoolExecutor(max_workers=2) as pool:
                for order in ((False, True), (True, False)):
                    list(pool.map(read_pair, order))
            assert all(ref() is not None for ref in vectors)
            _media(client, candidate, client.get(PICKER).json()["datasets"][0]["capabilities"], True, True)
            raise RuntimeError("synthetic interruption")
    _assert_closed(opened_databases)
    # Keep both applications alive across these checks, without forcing a GC cycle.
    for active in (app, app.state.dataset_apps[MOD]):
        assert active.state.icon_search is active.state.visual_search is None
        assert not active.state.indexed_icon_sources
    assert all(ref() is None for ref in vectors)
    with _mount(candidate, withdrawn=ALL) as restarted:
        _check(restarted, candidate, frozenset())
    _assert_closed(opened_databases)

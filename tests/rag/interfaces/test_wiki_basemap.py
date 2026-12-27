"""Synthetic-only coverage. Use uv run --offline --no-sync --with pillow==13.0.0 for PNG builds."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import os
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from elden_rag.config import Profile
from elden_rag.interfaces.wiki_basemap import install_wiki_basemap
from elden_rag.storage.wiki_basemap import Basemap, LAYERS, SCHEMA, calibration, highest_level


pytestmark = pytest.mark.synthetic_contract
BASE = "/v1/map/basemap"
PATH = "ELDEN_RAG_WORLD_MAP"
PIN = "ELDEN_RAG_WORLD_MAP_SHA256"
CAL = {key: {"origin_x": -3.25, "origin_y": 100, "scale": 0.5} for key in LAYERS}
# A 1×1 RGBA pixel encoded with WebP lossless, so no Pillow installation is needed by the reader.
PIXEL = bytes.fromhex("524946461c000000574542505650384c0f0000002f000000100710fd8f460422a2ff0100")


def test_level_boundaries():
    for edge, level in [(1, 0), (512, 0), (513, 1), (1024, 1), (1025, 2), (5940, 4), (10000, 5)]:
        assert highest_level(edge, 1) == highest_level(1, edge) == level


@pytest.mark.parametrize("change", [
    {"scale": 0}, {"scale": -1}, {"scale": float("nan")}, {"scale": "2"},
    {"origin_x": float("inf")}, {"origin_y": True}, {"extra": 6},
])
def test_calibration_must_be_explicit_and_finite(change):
    with pytest.raises(ValueError):
        calibration(json.dumps({**CAL, "M01": CAL["M01"] | change}).encode())


def test_all_layers_required_once():
    raw = json.dumps(CAL).encode()
    assert calibration(raw) == CAL
    for invalid in (raw.replace(b"M00", b"M01"), b"{}", b"[]", raw.replace(b"M10", b"M11")):
        with pytest.raises(ValueError):
            calibration(invalid)


def test_build_uneven_png_pyramid_is_exact_and_repeatable(tmp_path, capsys):
    image = pytest.importorskip("PIL.Image")
    from scripts import build_wiki_basemap as builder

    inputs = tmp_path / "source"
    inputs.mkdir()
    settings = tmp_path / "alignment.json"
    settings.write_text(json.dumps(CAL), encoding="utf-8")
    original = {
        "M00": image.new("RGBA", (1025, 517), (50, 22, 140, 255)),
        "M01": image.new("RGB", (512, 512), (118, 8, 40)),
        "M10": image.new("P", (487, 594), 0),
    }
    original["M00"].putalpha(image.linear_gradient("L").resize((1025, 517)))
    original["M10"].putpalette([255, 0, 80, 45, 55, 66])
    original["M10"].info["transparency"] = 0
    original["M10"].paste(1, (30, 200, 70, 539))
    for key, pixels in original.items():
        pixels.save(inputs / builder.SOURCES[key])
    (inputs / "other.png").write_bytes(b"not an input")
    limit = image.MAX_IMAGE_PIXELS
    output = tmp_path / "first"
    assert builder.main(["--source", str(inputs), "--output", str(output), "--calibration", str(settings)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert image.MAX_IMAGE_PIXELS == limit
    assert builder.build(inputs, tmp_path / "second", settings, workers=2) == report
    assert report["tile_count"] == 9 + 1 + 3
    path = output / "manifest.json"
    assert not list(output.rglob("*.png"))
    assert b".png" not in path.read_bytes() and b"source" not in path.read_bytes()
    bundle = Basemap.read(path, report["sha256"])
    for layer in bundle.layers:
        target = original[layer.id].convert("RGBA")
        for level in range(layer.max_level, -1, -1):
            width, height = target.size
            assert layer.size(level) == target.size
            if level == 0:
                assert max(width, height) <= 512
            stitched = image.new("RGBA", target.size)
            for name, (left, top, right, bottom) in layer.tiles(level):
                raw = bundle.tile(*name.removesuffix(".webp").split("/"))
                with image.open(BytesIO(raw)) as decoded:
                    assert decoded.size == (right - left, bottom - top)
                    stitched.paste(decoded.convert("RGBA"), (left, top))
            assert stitched.tobytes() == target.tobytes()
            if level:
                target = target.resize(((width + 1) // 2, (height + 1) // 2), image.Resampling.LANCZOS)
    with pytest.raises(FileExistsError):
        builder.build(inputs, output, settings)
    assert sha256(path.read_bytes()).hexdigest() == report["sha256"]


def test_bad_input_leaves_no_publishable_output(tmp_path):
    image = pytest.importorskip("PIL.Image")
    from scripts import build_wiki_basemap as builder

    settings = tmp_path / "alignment.json"
    settings.write_text(json.dumps(CAL), encoding="utf-8")
    output = tmp_path / "out"
    for key in ("M00", "M01"):
        image.new("RGB", (2, 3)).save(tmp_path / builder.SOURCES[key])
    with pytest.raises(ValueError):
        builder.build(tmp_path, output, settings)
    image.new("RGB", (2, 3)).save(tmp_path / builder.SOURCES["M10"], format="JPEG")
    limit = image.MAX_IMAGE_PIXELS
    with pytest.raises(OSError):
        builder.build(tmp_path, output, settings)
    assert not output.exists() and not list(tmp_path.glob(".wiki-basemap-*"))
    assert image.MAX_IMAGE_PIXELS == limit


def _service(name, digest):
    repo = SimpleNamespace(build_id=name, manifest={"database_sha256": digest}, public_only=False,
                           is_mod_guide=False, verified_database_identity=(1, 2, 3, 4))
    return SimpleNamespace(repository=repo, profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring")


@pytest.fixture
def atlas(tmp_path, monkeypatch):
    app = FastAPI()
    install_wiki_basemap(app)
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    state = app.state
    state.dataset_id = "eldenring"
    state.local_entry_pins = {"eldenring": {"rag": ["rag", "a" * 64], "detail": ["detail", "b" * 64]}}
    state.search_service = _service("rag", "a" * 64)
    state.detail_projection_service = _service("detail", "b" * 64)
    state.detail_diagnostics = {"status": "ready"}
    repo = state.detail_projection_service.repository
    state.catalog_service = SimpleNamespace(repository=repo, build_id=repo.build_id)
    repo.manifest.update(
        rag_baseline={"build_id": "rag", "database_sha256": "a" * 64},
        options={"detail_game_version": "1.17.1",
                 "entry_content": {"version": "entry-content-build-v1", "enrichments": "c" * 64}},
    )
    repo.iter_acquisitions = lambda: iter(())
    repo._ro_conn = lambda: None
    manifest = {
        "schema_version": SCHEMA, "tile_size": 512, "dataset_id": "eldenring",
        "layers": [dict(id=key, width=1, height=1, max_level=0, **CAL[key]) for key in LAYERS],
        "tiles": {f"{key}/0/0/0.webp": sha256(PIXEL).hexdigest() for key in LAYERS},
    }
    for key in manifest["tiles"]:
        path = tmp_path / "tiles" / key
        path.parent.mkdir(parents=True)
        path.write_bytes(PIXEL)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    revision = sha256(manifest_path.read_bytes()).hexdigest()
    monkeypatch.setenv(PATH, str(manifest_path))
    monkeypatch.setenv(PIN, revision)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 46900)) as client:
        yield SimpleNamespace(client=client, state=state, repo=repo, manifest=manifest,
                              path=manifest_path, revision=revision, tile=path,
                              url=f"{BASE}/{revision}/M10/0/0/0.webp")


def _hidden(atlas, **kwargs):
    for path in (BASE, atlas.url):
        result = atlas.client.get(path, **kwargs)
        assert result.status_code == 404 and not result.content
        assert result.headers["cache-control"] == "private, no-store"


def test_metadata_and_tile_reads_are_pinned_without_revealing_source_files(atlas):
    metadata = atlas.client.get(BASE)
    assert metadata.status_code == 200
    assert metadata.headers["cache-control"] == "private, no-store"
    assert metadata.json() == {"dataset_id": "eldenring", "build_id": "detail", "revision": atlas.revision,
                               "tile_size": 512, "layers": atlas.manifest["layers"]}
    for key in LAYERS:
        response = atlas.client.get(atlas.url.replace("/M10/", f"/{key}/"))
        assert response.status_code == 200 and response.content == PIXEL
        assert response.headers["content-type"] == "image/webp"
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["cross-origin-resource-policy"] == "same-origin"
        assert response.headers["x-content-type-options"] == "nosniff"
    for invalid in ("manifest.json", "M00.png", "M00/0/0/0.png", "M99/0/0/0.webp", "M00/1/0/0.webp",
                    "M00/0/0/1.webp", "M00/0/00/0.webp", "M01/-1/0/0.webp", "M10/0/0/0.webp?download=1"):
        assert atlas.client.get(f"{BASE}/{atlas.revision}/{invalid}").status_code == 404
    assert atlas.client.get(atlas.url.replace(atlas.revision, "1" * 64)).status_code == 404
    assert atlas.client.get(BASE + "?dataset=convergence").status_code == 404


@pytest.mark.parametrize("headers", [
    {"host": "external.invalid"}, {"x-forwarded-for": "127.0.0.1"}, {"sec-fetch-site": "cross-site"},
    {"origin": "http://localhost"}, {"via": "proxy"},
])
def test_only_same_origin_loopback_readers(atlas, headers):
    _hidden(atlas, headers=headers)


def test_loopback_host_alone_does_not_authorize_a_remote_client(atlas):
    with TestClient(atlas.client.app, base_url="http://127.0.0.1", client=("192.0.2.5", 46900)) as remote:
        _hidden(SimpleNamespace(client=remote, url=atlas.url))


@pytest.mark.parametrize("reason", [
    "no_pin", "no_path", "wrong_pin", "relative", "public_url", "public_repo", "invalid_baseline",
    "mod", "guide", "different_rag", "different_detail", "no_route_projection",
])
def test_disabled_or_unapproved_is_hidden(atlas, monkeypatch, reason):
    if reason == "no_pin":
        monkeypatch.delenv(PIN)
    elif reason == "no_path":
        monkeypatch.delenv(PATH)
    elif reason == "wrong_pin":
        monkeypatch.setenv(PIN, "0" * 64)
    elif reason == "relative":
        monkeypatch.chdir(atlas.path.parent)
        monkeypatch.setenv(PATH, atlas.path.name)
    elif reason == "public_url":
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
    elif reason == "public_repo":
        atlas.repo.public_only = True
    elif reason == "invalid_baseline":
        atlas.repo.manifest["rag_baseline"]["database_sha256"] = "c" * 64
    elif reason in ("mod", "guide"):
        atlas.state.dataset_id = "convergence" if reason == "mod" else "onimusha-guide"
    elif reason == "different_rag":
        atlas.state.search_service.repository.verified_database_identity = None
    elif reason == "different_detail":
        atlas.repo.manifest["database_sha256"] = "d" * 64
    elif reason == "no_route_projection":
        del atlas.repo.manifest["options"]["entry_content"]
    _hidden(atlas)


def test_cached_manifest_and_tile_are_revalidated_even_if_same_length_and_timestamp(atlas):
    assert atlas.client.get(atlas.url).status_code == 200
    for path in (atlas.tile, atlas.path):
        timestamp = path.stat().st_mtime_ns
        before = path.read_bytes()
        path.write_bytes(before[:-1] + b"!")
        os.utime(path, ns=(timestamp, timestamp))
        assert atlas.client.get(atlas.url).status_code == 404
        path.write_bytes(before)
        assert atlas.client.get(atlas.url).status_code == 200
    atlas.path.unlink()
    _hidden(atlas)


def test_hardlinks_do_not_become_download_endpoints(atlas, tmp_path):
    (tmp_path / "other.webp").hardlink_to(atlas.tile)
    assert atlas.client.get(atlas.url).status_code == 404
    (tmp_path / "other.json").hardlink_to(atlas.path)
    _hidden(atlas)


def test_even_a_pinned_png_cannot_be_served_as_a_tile(atlas, monkeypatch):
    atlas.tile.write_bytes(b"\x89PNG\r\n\x1a\nprivate")
    atlas.manifest["tiles"]["M10/0/0/0.webp"] = sha256(atlas.tile.read_bytes()).hexdigest()
    atlas.path.write_text(json.dumps(atlas.manifest), encoding="utf-8")
    revision = sha256(atlas.path.read_bytes()).hexdigest()
    monkeypatch.setenv(PIN, revision)
    assert atlas.client.get(BASE).status_code == 200
    response = atlas.client.get(atlas.url.replace(atlas.revision, revision))
    assert response.status_code == 404 and not response.content


@pytest.mark.parametrize("change", ["extra", "missing", "layers", "dataset", "max_level", "scale", "sha256"])
def test_invalid_manifests_closed_even_when_pinned(atlas, monkeypatch, change):
    data = atlas.manifest
    if change == "extra":
        data["tiles"]["../private.png"] = "a" * 64
    elif change == "missing":
        data["tiles"].popitem()
    elif change == "layers":
        data["layers"][1]["id"] = "M00"
    elif change == "dataset":
        data["dataset_id"] = "convergence"
    elif change == "max_level":
        data["layers"][0]["max_level"] = 10
    elif change == "scale":
        data["layers"][0]["scale"] = 0
    elif change == "sha256":
        data["tiles"]["M00/0/0/0.webp"] = "A" * 64
    atlas.path.write_text(json.dumps(data), encoding="utf-8")
    revision = sha256(atlas.path.read_bytes()).hexdigest()
    monkeypatch.setenv(PIN, revision)
    atlas.url = atlas.url.replace(atlas.revision, revision)
    _hidden(atlas)

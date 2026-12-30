from __future__ import annotations

import json
import os
from pathlib import Path
import runpy
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import SearchService
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.entry_images import EntryImageStore

ROOT = Path(__file__).resolve().parents[2]
BUILD = runpy.run_path(str(ROOT / "scripts/prepare_entry_images.py"))
VERSION = "ei-1234567890abcdef"


def _current_rag_root() -> Path:
    """Use the explicit vanilla rag/detail pair when testing a separate worktree."""
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    return Path(root) / "rag" if root else ROOT / "artifacts/rag"


def image_release(root: Path, build_id: str, entity_id: str = "er:weapon:9060000") -> dict:
    entries = {}
    image = {}
    for kind, key, size in (("thumb", "thumbnail", 160), ("detail", "detail", 1024)):
        file = root / VERSION / kind / "10000.webp"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"test transport bytes")
        image[key] = {"url": f"/media/entry-images/{VERSION}/{kind}/10000.webp", "width": size, "height": size}
    entries[entity_id] = image
    manifest = {"schema_version": 1, "asset_version": VERSION, "rag_build_id": build_id, "entries": entries}
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return image


def test_spell_goods_identity_never_uses_same_numbered_magic_icon():
    refs = BUILD["icon_references"](
        {"entity_id": "er:goods:4000", "game_id": "Goods:4000"},
        {"EquipParamGoods": {"4000": {"iconId": "6000"}}, "Magic": {"4000": {"iconId": "4000"}}},
    )
    assert [(r["table"], r["row_id"], r["icon_id"]) for r in refs] == [("EquipParamGoods", "4000", 6000)]


def test_param_defaults_and_gender_variants_are_preserved(tmp_path):
    (tmp_path / "EquipParamProtector.param.xml").write_text(
        '<param><fields><field name="iconIdM" defaultValue="0"/><field name="iconIdF" defaultValue="99"/></fields>'
        '<rows><row id="100" iconIdM="88"/><row id="200" iconIdF="0"/></rows></param>', encoding="utf-8",
    )
    table = BUILD["load_params"](tmp_path, "EquipParamProtector")
    refs = BUILD["icon_references"]({"entity_id": "er:protector:100", "game_id": "Protector:100"}, {"EquipParamProtector": table})
    assert [(r["field"], r["icon_id"]) for r in refs] == [("iconIdM", 88), ("iconIdF", 99)]
    missing = BUILD["icon_references"]({"entity_id": "er:protector:200", "game_id": "Protector:200"}, {"EquipParamProtector": table})
    assert all(r["status"] == "missing_icon_reference" for r in missing)
    unsupported = BUILD["icon_references"]({"entity_id": "er:skill:100", "game_id": "SwordArts:100"}, {})
    assert unsupported[0]["status"] == "unsupported_namespace"


def test_store_rejects_other_build_external_urls_and_missing_files(tmp_path):
    image_release(tmp_path, "p1-test")
    store = EntryImageStore(tmp_path, rag_build_id="p1-test")
    assert store.get("er:weapon:9060000", build_id="p1-other") is None
    assert store.file(VERSION, "detail", "../manifest.json") is None
    assert store.file("ei-0000000000000000", "thumb", "10000.webp") is None
    with pytest.raises(ValueError, match="paired"):
        EntryImageStore(tmp_path, rag_build_id="p1-other")
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    manifest["entries"]["er:weapon:9060000"]["detail"]["url"] = "https://example.com/1.webp"
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        EntryImageStore(tmp_path, rag_build_id="p1-test")
    image_release(tmp_path, "p1-test")
    (tmp_path / VERSION / "detail/10000.webp").unlink()
    with pytest.raises(ValueError, match="missing"):
        EntryImageStore(tmp_path, rag_build_id="p1-test")


def test_shared_frozen_image_metadata_still_validates_each_entry(tmp_path):
    image_release(tmp_path, "p1-test")
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    first = next(iter(manifest["entries"]))
    manifest["entries"]["another"] = manifest["entries"][first].copy()
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    store = EntryImageStore(tmp_path, rag_build_id="p1-test", api_prefix="/datasets/convergence")
    assert store.images[first] is store.images["another"]
    assert store.images[first].detail.url.startswith("/datasets/convergence/")
    manifest["entries"]["another"]["unexpected"] = True
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        EntryImageStore(tmp_path, rag_build_id="p1-test")


@pytest.mark.parametrize('directory_link', [False, True])
def test_batched_image_inventory_still_rejects_links_outside_release(tmp_path, directory_link):
    image_release(tmp_path, 'p1-test')
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / '10000.webp').write_bytes(b'outside image')
    file = tmp_path / VERSION / 'detail/10000.webp'
    file.unlink()
    link = file.parent if directory_link else file
    if directory_link:
        link.rmdir()
    try:
        link.symlink_to(outside if directory_link else outside / '10000.webp', target_is_directory=directory_link)
    except OSError:
        pytest.skip('filesystem does not permit creating symlinks')
    with pytest.raises(ValueError, match='escapes'):
        EntryImageStore(tmp_path, rag_build_id='p1-test')


def test_dataset_images_are_scoped_and_do_not_share_root_routes(tmp_path):
    root_images, mod_images = tmp_path / "original", tmp_path / "mod"
    root_images.mkdir()
    mod_images.mkdir()
    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repository:
        original = image_release(root_images, repository.build_id)
        image_release(mod_images, repository.build_id)
        (mod_images / VERSION / "detail/10000.webp").write_bytes(b"different mod image")
        parent = create_app(SearchService(repository), entry_images_root=root_images, mcp_enabled=False)
        child = create_app(SearchService(repository), dataset_id="convergence", entry_images_root=mod_images,
                           ui_enabled=False, mcp_enabled=False)
        parent.mount("/datasets/convergence", child)
        with TestClient(parent, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
            mod_image = child.state.entry_images.get("er:weapon:9060000", build_id=repository.build_id)
            assert mod_image.detail.url == "/datasets/convergence" + original["detail"]["url"]
            assert client.get(original["detail"]["url"]).content == b"test transport bytes"
            assert client.get(mod_image.detail.url).content == b"different mod image"
            assert client.get(mod_image.detail.url, headers={"Via": "edge"}).status_code == 404
            assert client.get(mod_image.detail.url.replace(VERSION, "ei-0000000000000000")).status_code == 404
            assert parent.state.entry_images.get("er:weapon:9060000", build_id=repository.build_id).detail.url == original["detail"]["url"]
    with pytest.raises(ValueError, match="prefix"):
        EntryImageStore(mod_images, rag_build_id="p1-test", api_prefix="/datasets/../original")


def test_api_uses_same_binding_across_queries_catalog_and_detail(tmp_path):
    with ReadOnlyRepository.open_current(_current_rag_root()) as repository:
        expected = image_release(tmp_path, repository.build_id)
        active = SearchService(repository)
        with TestClient(create_app(active, entry_images_root=tmp_path, mcp_enabled=False, detail_enabled=True)) as client:
            catalog = client.post("/v1/catalog", json={"query": "Moonveil"}).json()
            assert catalog["items"][0]["image"]["detail"] == expected["detail"]
            for query in ("Moonveil", "月隐"):
                response = client.post("/v1/search", json={"query": query}).json()
                result = next(r for g in response["groups"] for r in g["results"] if r["entity_id"] == "er:weapon:9060000")
                assert result["image"]["thumbnail"] == expected["thumbnail"]
                assert "base64" not in json.dumps(result["image"])
            detail = client.get("/v1/entries/er:weapon:9060000/detail").json()
            assert detail["image"]["detail"] == expected["detail"]
            asset = client.get(expected["detail"]["url"])
            assert asset.status_code == 200 and asset.headers["content-type"] == "image/webp"
            assert asset.headers["cache-control"] == "public, no-cache, must-revalidate"
            assert client.get(f"/media/entry-images/{VERSION}/detail/manifest.json").status_code == 404
            missing = client.get("/v1/entries/er:weapon:1000000/detail").json()
            assert missing["image"] is None
        # Transport decoration must not leak into the shared service/MCP cache.
        from elden_rag.retrieval import SearchRequest
        response = active.search(SearchRequest("Moonveil"))
        assert all(r.image is None for g in response.groups for r in g.results)


def test_public_image_requires_at_least_one_still_listed_owner(tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repo:
        ids = [row["entity_id"] for row in repo.iter_entities()]
        image = image_release(tmp_path, repo.build_id, ids[0])
        path = tmp_path / "manifest.json"
        manifest = json.loads(path.read_bytes())
        manifest["entries"] = dict.fromkeys(ids, image)
        path.write_text(json.dumps(manifest), encoding="utf-8")
        app = create_app(SearchService(repo), entry_images_root=tmp_path, mcp_enabled=False)
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
            public = {"X-Forwarded-Host": "wiki.example"}
            members = app.state.catalog_service.member_ids
            assert len(members) > 1
            for eid in tuple(members):
                assert client.get(image["thumbnail"]["url"], headers=public).status_code == 200
                monkeypatch.delitem(members, eid)
            for resource in image.values():
                assert client.get(resource["url"], headers=public).status_code == 404
                retained = client.get(resource["url"])
                assert retained.status_code == 200 and "no-store" in retained.headers["cache-control"]


def test_withdrawn_manifest_blocks_bound_media_until_a_verified_remount(tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repo:
        eid = next(repo.iter_entities())["entity_id"]
        image = image_release(tmp_path, repo.build_id, eid)
        app = create_app(SearchService(repo), entry_images_root=tmp_path, mcp_enabled=False)
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
            url = image["thumbnail"]["url"]
            assert client.get(url).status_code == 200
            path = tmp_path / "manifest.json"
            raw = path.read_bytes()
            path.unlink()
            assert client.get(url).status_code == 404
            path.write_bytes(raw + b" ")
            assert client.get(url).status_code == 404
            restored = EntryImageStore(tmp_path, rag_build_id=repo.build_id)
            assert restored.file(VERSION, "thumb", "10000.webp") is not None


@pytest.mark.parametrize("fault", ["removed", "directory", "empty", "replaced"])
def test_serving_withdrawn_file_returns_not_found_without_breaking_other_assets(tmp_path, monkeypatch, fault):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repo:
        eid = next(repo.iter_entities())["entity_id"]
        image = image_release(tmp_path, repo.build_id, eid)
        app = create_app(SearchService(repo), entry_images_root=tmp_path, mcp_enabled=False)
        path = tmp_path / VERSION / "detail/10000.webp"
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3210),
                        raise_server_exceptions=False) as client:
            assert client.get(image["detail"]["url"]).status_code == 200
            path.unlink()
            if fault == "directory":
                path.mkdir()
            elif fault == "empty":
                path.touch()
            elif fault == "replaced":
                path.write_bytes(b"unapproved replacement")
            for headers in ({}, {"Via": "proxy"}):
                result = client.get(image["detail"]["url"], headers=headers)
                assert result.status_code == 404
                assert b"unapproved" not in result.content
                assert client.get(image["thumbnail"]["url"], headers=headers).status_code == 200


def test_disabled_visual_endpoints_and_invalid_pixels_preserve_search(tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_VISUAL_ROOT", raising=False)
    monkeypatch.delenv("ELDEN_RAG_VISUAL_ENCODER_ROOT", raising=False)
    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repo:
        image_release(tmp_path, repo.build_id)
        app = create_app(SearchService(repo), entry_images_root=tmp_path, mcp_enabled=False)
        with TestClient(app) as client:
            capabilities = client.get("/v1/datasets").json()["datasets"][0]["capabilities"]
            assert not {"visual_search", "similar_icons", "icon_search"}.intersection(capabilities)
            assert client.post("/v1/visual-search", json={"query": "silver sword"}).status_code == 503
            assert client.post("/v1/icon-search", json={"entity_id": "one"}).status_code == 503
            invalid = client.post("/v1/icon-search", json={"rgb": "private-image-content"})
            assert invalid.status_code == 422 and "private-image-content" not in invalid.text
            assert client.post("/v1/search", json={"query": "Moonveil"}).status_code == 200


def test_bad_image_manifest_keeps_text_services_available(tmp_path):
    (tmp_path / "manifest.json").write_text("{}")
    with ReadOnlyRepository.open_current(_current_rag_root()) as repository:
        with TestClient(create_app(SearchService(repository), entry_images_root=tmp_path, mcp_enabled=False)) as client:
            assert client.post("/v1/catalog", json={}).status_code == 200
            assert client.post("/v1/search", json={"query": "Moonveil"}).status_code == 200
            assert client.get(f"/media/entry-images/{VERSION}/detail/10000.webp").status_code == 404


def test_release_excludes_only_unreliable_entities_and_rejects_stale_review(tmp_path):
    rendered = tmp_path / "rendered"
    rendered.mkdir()
    for kind in ("thumb", "detail"):
        (rendered / kind).mkdir()
        (rendered / kind / "01101.webp").write_bytes(b"synthetic image transport fixture")
    record = {"icon_id": 1101, "pixel_digest": "pixels-a", "status": "decoded_pending_visual_review", "variants": {
        kind: {"path": f"{kind}/01101.webp", "size": [160, 160] if kind == "thumb" else [1024, 1024]} for kind in ("thumb", "detail")}}
    save = BUILD["save"]
    save(rendered / "images.json", [record])
    groups = [{"entity_id": entity_id, "member_ids": [entity_id], "references": [
        {"entity_id": entity_id, "icon_id": 1101, "field": field}]} for entity_id, field in (
            ("er:protector:10000", "iconIdF"), ("er:goods:2020014", "iconId"))]
    save(rendered / "bindings.candidate.json", {"build_id": "p1-test", "groups": groups})
    review = {"schema_version": 1, "build_id": "p1-test", "approved_icon_ids": [1101],
              "approved_pixel_digests": {"1101": "pixels-old"},
              "excluded_entity_ids": {"er:protector:10000": "generic slot collides with material"}}
    save(tmp_path / "review.json", review)
    args = SimpleNamespace(rendered=rendered, review=tmp_path / "review.json", output=tmp_path / "release", detail_manifest=[])
    with pytest.raises(ValueError, match="stale"):
        BUILD["release"](args)
    assert not args.output.exists()
    review["approved_pixel_digests"]["1101"] = "pixels-a"
    save(args.review, review)
    BUILD["release"](args)
    first = json.loads((args.output / "manifest.json").read_text())
    assert set(first["entries"]) == {"er:goods:2020014"}
    (rendered / "detail/01101.webp").write_bytes(b"different encoded resource")
    args.output = tmp_path / "release-next"
    BUILD["release"](args)
    second = json.loads((args.output / "manifest.json").read_text())
    assert second["asset_version"] != first["asset_version"]

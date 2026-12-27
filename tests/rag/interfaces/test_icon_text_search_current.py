"""Opt-in in-process checks against the registered local atlas and its seven M1/M2 indexes."""
from __future__ import annotations

import base64
from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
from typing import NamedTuple

from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.domain.dataset import Publication
from elden_rag.domain.scope import scope_capability_from_catalog
from elden_rag.interfaces.catalog_routes import install_catalog_routes
from elden_rag.interfaces.datasets import _bind_indexed_icons
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.local_repairs import LocalRepairPair, use_repairs
from elden_rag.storage.mod_items import check_mod_sources, read_mod_items
from elden_rag.storage.reading_mentions import english_descriptions
from elden_rag.storage.visual_store import MountedIconFiles


pytestmark = pytest.mark.private_current
BASE = "eldenring"
DATASETS = (
    BASE, "convergence", "the-hollow-throne", "reforged-guide",
    "clever-guide", "onimusha-guide", "age-of-night-guide",
)
SKILL, WEAPON = "er:skill:1194", "er:weapon:23080000"
REPAIRED = "er:weapon:3150000"
GUIDE_ITEM = "er:ash_of_war:clever-guide-blackflame-seppuku"


class _Atlas(NamedTuple):
    client: TestClient
    apps: dict[str, FastAPI]
    galleries: Path
    pair: LocalRepairPair


def _prefix(key):
    return "" if key == BASE else f"/datasets/{key}"


@pytest.fixture(scope="module")
def atlas():
    root = os.environ.get("ELDEN_RAG_ICON_TEST_ROOT")
    indexes = os.environ.get("ELDEN_RAG_ICON_INDEX_TEST_ROOT")
    if not root or not indexes or os.environ.get("ELDEN_RAG_PUBLIC_BASE_URL"):
        pytest.skip("requires a local atlas registry and the matching combined icon index root")
    root, indexes = Path(root).resolve(), Path(indexes).resolve()
    registry = json.loads((root / "registry.json").read_bytes())
    records = {r["id"]: r for r in registry["datasets"] if r.get("images_root")}
    # The base is registered in the sibling release and images trees, outside the child list.
    sibling = records["convergence"]
    vanilla = (root / sibling["detail_root"]).parent.parent / BASE
    records[BASE] = {
        "detail_root": vanilla / "detail", "publication": registry["base"],
        "images_root": (root / sibling["images_root"]).parent / BASE,
    }
    assert set(records) == set(DATASETS)
    with ExitStack() as stack, pytest.MonkeyPatch.context() as patch:
        patch.setenv("ELDEN_RAG_VISUAL_ROOT", str(indexes / "m1"))
        patch.setenv("ELDEN_RAG_ICON_ROOT", str(indexes / "m2"))
        patch.setenv("ELDEN_RAG_ICON_GALLERY_ROOT", str(indexes / "m2"))
        patch.delenv("ELDEN_RAG_VISUAL_ENCODER_ROOT", raising=False)
        files = MountedIconFiles()
        apps = {}
        for key in DATASETS:
            registration = records[key]
            publication = Publication.model_validate(registration["publication"])
            repo = stack.enter_context(DetailReadOnlyRepository.open_current(root / registration["detail_root"]))
            baseline = repo.manifest["rag_baseline"]
            assert publication.identity.dataset == key
            assert (repo.manifest["database_sha256"], baseline["database_sha256"]) == (
                publication.detail_sha256, publication.rag_sha256,
            )
            if key != BASE:
                assert (registration["detail_build_id"], registration["rag_build_id"]) == (
                    repo.build_id, baseline["build_id"],
                )
            app = apps[key] = FastAPI()
            state = app.state
            state.dataset_id = key
            catalog = state.catalog_service = stack.enter_context(closing(CatalogService(repo)))
            state.scope_capability = scope_capability_from_catalog(catalog)
            mapping = registration.get("image_mapping_manifest")
            images = state.entry_images = EntryImageStore(
                root / registration["images_root"], rag_build_id=baseline["build_id"],
                dataset_id=key, api_prefix=_prefix(key),
                mapping_manifest_path=root / mapping if mapping else None,
                source_stores={BASE: apps[BASE].state.entry_images} if mapping else None,
            )
            if mapping:
                assert repo.build_id in images.mapping_build_ids
                assert images.mapping_meta["target_release"] == publication.identity.release
            catalog.bind_illustrations({
                eid for eid in catalog.article_names if images.get(eid, build_id=repo.build_id)
            })
            if key.endswith("-guide"):
                items = read_mod_items(
                    root / registration["mod_items_manifest"], digest=registration["mod_items_sha256"],
                    dataset=key, edition=publication.identity.release, rag_build=baseline["build_id"],
                    detail_build=repo.build_id, article_ids=catalog.article_names, images=images,
                )
                check_mod_sources(items, publication.identity, repo)
                state.mod_items = items
            install_catalog_routes(app, icon_files=files)
            assert state.icon_search and state.icon_search.matcher
            if key != BASE:
                apps[BASE].mount(_prefix(key), app)
        base = apps[BASE]
        base.state.dataset_apps = {k: v for k, v in apps.items() if k != BASE}
        _bind_indexed_icons(base, [{"id": k, "available": True, "capabilities": {}} for k in DATASETS])
        rag = stack.enter_context(ReadOnlyRepository.open_current(vanilla / "rag"))
        pair = LocalRepairPair(rag, base.state.catalog_service.repository)
        with TestClient(base, base_url="http://127.0.0.1", client=("127.0.0.1", 4456)) as client:
            yield _Atlas(client, apps, indexes / "m2", pair)


def _primary(atlas, key, eid=None):
    store = atlas.apps[key].state.icon_search.visual.store
    return next(r for r in store.entries if r.variant is None and (eid is None or r.entity_id == eid))


def _upload(atlas, key, row):
    """Expand the verified, premultiplied gallery sample in memory. Never persist a query image."""
    icons = atlas.apps[key].state.icon_search
    store = icons.visual.store
    gallery = store.open_gallery(atlas.galleries, icons.manifest)
    rgba = gallery[store.keys.index(row.asset_sha256)].astype(np.float32)
    rgb = (rgba[..., :3] + 34 * (1 - rgba[..., 3:4] / 255)).round().clip(0, 255).astype(np.uint8)
    return base64.b64encode(rgb.repeat(7, 0).repeat(7, 1).tobytes()).decode("ascii")


def _cards(atlas, key, *, public=False, **body):
    headers = {"x-forwarded-for": "127.0.0.1"} if public else {}
    response = atlas.client.post(_prefix(key) + "/v1/icon-search", json=body, headers=headers)
    assert response.status_code == 200
    assert response.headers.get("cache-control") == "private, no-store"
    data = response.json()
    catalog = atlas.apps[key].state.catalog_service
    assert set(data) == {"dataset_id", "build_id", "cards"}
    assert (data["dataset_id"], data["build_id"]) == (key, catalog.build_id)
    assert all(set(card) == {"thumbnail", "match", "entries"} for card in data["cards"])
    assert all(set(entry) == {"id", "type", "name", "name_en"}
               for card in data["cards"] for entry in card["entries"])
    groups = [tuple(entry["id"] for entry in card["entries"]) for card in data["cards"]]
    assert all(catalog.article_for_member(eid) == eid for group in groups for eid in group)
    return groups


def _expect(atlas, key, eid, **body):
    # Keep assertion diagnostics to identifiers only, including for uploaded samples.
    groups = _cards(atlas, key, **body)
    assert groups == ([(eid,)] if eid else [])


def test_original_image_routes_stay_bound_and_reject_extra_controls(atlas):
    for key, app in atlas.apps.items():
        state = app.state
        assert set(state.indexed_icon_sources) == set(DATASETS)
        rows = state.icon_search.visual.store.entries
        assert all(state.catalog_service.article_for_member(r.entity_id) == r.entity_id for r in rows)
        row = _primary(atlas, key)
        groups = _cards(atlas, key, rgb=_upload(atlas, key, row))
        assert row.entity_id in groups[0]
    for extra in ({"offset": 1}, {"require_all_terms": True}, {"name_only": True}, {"query": "x" * 201},
                  {"query": 123}):
        response = atlas.client.post("/v1/icon-search", json={"entity_id": SKILL, **extra})
        assert response.status_code == 422
    blocked = atlas.client.post(
        _prefix("clever-guide") + "/v1/icon-search", json={"entity_id": GUIDE_ITEM},
        headers={"x-forwarded-for": "127.0.0.1"},
    )
    assert blocked.status_code == 503


@pytest.mark.parametrize("key", DATASETS)
def test_registered_images_intersect_visible_names_and_types_in_each_catalogue(atlas, key):
    state = atlas.apps[key].state
    row = _primary(atlas, key)
    eid = row.entity_id
    rgb = _upload(atlas, key, row)
    assert row.name and row.name_en
    for query in (row.name, row.name_en):
        hits = _cards(atlas, key, rgb=rgb, query=query, types=list(state.catalog_service.article_types[eid]))
        assert eid in hits[0]
    _expect(atlas, key, None, rgb=rgb, query=row.name, types=["unavailable-type"])
    _expect(atlas, key, None, rgb=rgb, query="zzznosuchregisteredicon")
    _expect(atlas, key, None, rgb=base64.b64encode(bytes(224 * 224 * 3)).decode("ascii"), query=row.name)


def test_shared_icon_disambiguation_and_local_neighbour_exclusion(atlas):
    skill = _primary(atlas, BASE, SKILL)
    weapon = _primary(atlas, BASE, WEAPON)
    assert skill.asset_sha256 == weapon.asset_sha256
    rgb = _upload(atlas, BASE, skill)
    original = _cards(atlas, BASE, rgb=rgb, limit=1)
    assert set(original[0]) == {SKILL, WEAPON}
    blank = _cards(atlas, BASE, rgb=rgb, limit=1, query="   ")
    assert blank == original
    for entry in (skill, weapon):
        for query in (entry.name, entry.name_en):
            _expect(atlas, BASE, entry.entity_id, rgb=rgb, query=query, limit=1)
    _expect(atlas, BASE, WEAPON, rgb=rgb, query=weapon.name, public=True, limit=1)
    _expect(atlas, BASE, None, rgb=rgb, query=weapon.name, types=[skill.entity_type])
    _expect(atlas, BASE, None, entity_id=SKILL, query=weapon.name)
    neighbour = _cards(atlas, BASE, entity_id=WEAPON, limit=1)[0][0]
    _expect(atlas, BASE, WEAPON, entity_id=neighbour, query=weapon.name, limit=1)
    _expect(atlas, BASE, None, rgb=rgb, query=_primary(atlas, BASE, REPAIRED).name)


def test_reference_uses_only_target_text_and_its_own_build(atlas):
    state = atlas.apps[BASE].state
    build = state.catalog_service.build_id
    image = state.entry_images.get(SKILL, build_id=build)
    reference = dict(dataset_id=BASE, build_id=build, entity_id=SKILL, detail_url=image.detail.url)
    for target in ("convergence", "the-hollow-throne"):
        entry = _primary(atlas, target, WEAPON)
        _expect(atlas, target, WEAPON, reference=reference, query=entry.name_en, limit=1)
        _expect(atlas, target, None, reference=reference, query=entry.name, types=["skill"])
    _expect(atlas, BASE, None, reference=reference, query=_primary(atlas, BASE, WEAPON).name)
    _expect(atlas, "clever-guide", None, reference=reference, query=_primary(atlas, BASE, WEAPON).name)
    stale = atlas.client.post("/datasets/convergence/v1/icon-search", json={
        "reference": {**reference, "build_id": "stale"}, "query": "zzznosuchregisteredicon",
    })
    assert stale.status_code == 422


def test_local_guide_aliases_and_verified_bilingual_summaries(atlas):
    key = "clever-guide"
    row = _primary(atlas, key, GUIDE_ITEM)
    card = atlas.apps[key].state.mod_items[GUIDE_ITEM]
    label_fields = (row.name, row.name_en, card.summary_zh, card.summary_en)
    alias = next(a for a in row.aliases if all(a.casefold() not in value.casefold() for value in label_fields))
    rgb = _upload(atlas, key, row)
    for query in (alias, card.summary_zh[:24], card.summary_en[:48]):
        _expect(atlas, key, GUIDE_ITEM, rgb=rgb, query=query, limit=1)
    _expect(atlas, BASE, None, rgb=rgb, query=alias)


def test_owned_game_descriptions_never_escape_a_warm_local_index(atlas):
    repo = atlas.apps[BASE].state.catalog_service.repository
    zh = repo.get_entity(REPAIRED)["description"]
    en = english_descriptions(repo, {REPAIRED})[REPAIRED]
    rgb = _upload(atlas, BASE, _primary(atlas, BASE, REPAIRED))
    for query in (zh[-24:], en[-48:]):
        _expect(atlas, BASE, REPAIRED, rgb=rgb, query=query)
        _expect(atlas, BASE, None, rgb=rgb, query=query, public=True)


def test_repaired_reward_region_is_scoped_to_the_active_local_pair(atlas):
    pair = atlas.pair
    plan = pair.for_repository(pair.detail)
    assert plan is not None
    reward, = plan.by_entity[REPAIRED]
    weapon = _primary(atlas, BASE, REPAIRED)
    body = dict(rgb=_upload(atlas, BASE, weapon), query=weapon.name,
                regions=[reward["region"]], acquisition_types=["boss_reward"])
    _expect(atlas, BASE, None, **body)
    with use_repairs((pair.search, pair), (pair.detail, pair)):
        _expect(atlas, BASE, REPAIRED, **body)
        _expect(atlas, BASE, None, **body, scope="dlc", strict_scope=True)
        _expect(atlas, BASE, None, **{**body, "acquisition_types": ["merchant"]})
    _expect(atlas, BASE, None, **body)


def test_english_word_starts_keep_shared_ashes_without_unrelated_skills(atlas):
    source = "er:gem:10000"
    groups = _cards(atlas, BASE, entity_id=source, query="Ash of War", limit=12)
    hits = {eid for group in groups for eid in group}
    # The two ashes share their images with skills. The goods entry uses the plural form.
    assert {"er:gem:548000", "er:gem:11800", "er:goods:9116"} <= hits
    assert hits.isdisjoint({"er:skill:4210", "er:skill:118"})

    # Both skills are valid neighbours when their own names supply the word prefix.
    for eid in ("er:skill:4210", "er:skill:118"):
        skill = _primary(atlas, BASE, eid)
        word = next(w for w in skill.name_en.split() if w.isascii() and w.isalpha() and len(w) > 4)
        for query in (word[:4], f"{skill.name[:2]} {word[:4]}"):
            _expect(atlas, BASE, eid, entity_id=source, query=query, types=["skill"], limit=1)

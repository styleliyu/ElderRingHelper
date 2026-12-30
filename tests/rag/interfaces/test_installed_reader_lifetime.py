"""Keep the actual FastAPI endpoints alive across mount retirement."""

from __future__ import annotations

import gc
from pathlib import Path
from types import SimpleNamespace
from weakref import ref

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from elden_rag.interfaces import (
    mod_change_index, provided_items, quest_crossings, quest_directory, quest_places, quest_rewards,
    quest_text_items, reading_mentions, wearable_effects, wiki_topics, world_landmarks,
)
from elden_rag.storage.overlay import file_identity
from tests.rag.release.test_wiki_recovery import BASE, MOD, PREFIX, SWORD, _mount, _release


pytestmark = pytest.mark.synthetic_contract


@pytest.mark.parametrize(("module", "constructors"), [
    (provided_items, ("ProviderEvidence",)),
    (quest_crossings, ("QuestCrossingIndex",)),
    (quest_directory, ("QuestDirectoryReader",)),
    (quest_places, ("QuestPlaceIndex",)),
    (quest_rewards, ("QuestRewardIndex", "ItemMentionReader")),
    (quest_text_items, ("QuestItemMentionIndex",)),
    (reading_mentions, ("ReadingMentionsReader", "GuideMentionsReader")),
    (wiki_topics, ("TopicReader",)),
    (world_landmarks, ("WorldLandmarkReader", "WorldGracePinReader")),
    (wearable_effects, ("WearableEffectReader",)),
    (mod_change_index, ("Lock",)),
], ids=lambda value: value.__name__.rsplit(".", 1)[-1] if hasattr(value, "__name__") else None)
def test_retained_endpoints_do_not_keep_readers_or_locks(
    module, constructors: tuple[str, ...], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    readers, locks = [], []

    def track(constructor):
        def create(*args, **kwargs):
            reader = constructor(*args, **kwargs)
            if module is mod_change_index:
                locks.append(ref(reader))
            else:
                readers.append(ref(reader))
                if isinstance(reader, item_mentions):
                    locks.extend((ref(reader.index._lock), ref(reader.forward._lock)))
                else:
                    locks.append(ref(reader._lock))
            return reader

        return create

    item_mentions = quest_rewards.ItemMentionReader
    for name in constructors:
        monkeypatch.setattr(module, name, track(getattr(module, name)))

    def install():
        app = FastAPI()
        installer = getattr(module, "install_" + module.__name__.rsplit(".", 1)[-1])
        if module is wearable_effects:
            installer(app, tmp_path)
        else:
            installer(app)
        endpoints = [route.endpoint for route in app.routes if route.path.startswith("/v1/")]
        return app, endpoints

    root, root_endpoints = install()
    child, child_endpoints = install()
    root.mount("/datasets/test", child)
    assert root_endpoints and child_endpoints
    slots = len(constructors) + int(module is quest_rewards)
    assert len(locks) == len({id(handle()) for handle in locks}) == 2 * slots
    assert all(handle() is not None for handle in readers + locks)
    del root, child
    gc.collect()
    assert all(handle() is None for handle in readers + locks)
    assert root_endpoints[0] is not child_endpoints[0]


def test_warmed_topic_and_mentions_endpoints_release_both_catalogs_and_projections(tmp_path: Path) -> None:
    pack = _release(tmp_path / "pair", "new")

    def exercise():
        endpoints, services = [], []
        with _mount(pack) as client:
            for prefix, dataset, app in (
                ("", BASE, client.app), (PREFIX, MOD, client.app.state.dataset_apps[MOD]),
            ):
                state = app.state
                services.extend(ref(obj) for obj in (
                    app, state.catalog_service, state.detail_projection_service, state.detail_projection_service.repository,
                ))
                endpoints.extend(route.endpoint for route in app.routes if getattr(route, "path", None) in {
                    "/v1/topics", "/v1/entries/{entity_id}/mentions",
                })
                path = prefix + f"/v1/entries/{SWORD}"
                assert client.get(path + "/detail").status_code == 200
                mentions = client.get(path + "/mentions")
                assert mentions.status_code == 200 and mentions.json()["dataset_id"] == dataset
            topics = client.get("/v1/topics")
            assert topics.status_code == 200
            assert client.get(PREFIX + "/v1/topics").status_code == 404
            assert client.get("/v1/topics", headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 404
            assert client.get("/v1/topics").json() == topics.json()
        return endpoints, services

    endpoints, services = exercise()
    gc.collect()
    assert len(set(endpoints)) == 4
    assert all(handle() is None for handle in services)


def test_wearable_routes_share_one_reader_but_a_borrowed_endpoint_cannot_use_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, child = FastAPI(), FastAPI()
    build = "p5-0123456789abcdef"
    seen = []

    def snapshot(request, response):
        if not request.app.state.allowed:
            raise PermissionError
        return request.app.state.catalog, request.app.state.detail, None, build

    def effects(catalog, repository, reader, body, **kwargs):
        seen.append(reader)
        return wearable_effects.WearableEffects(build_id=build, items=())

    def catalog(catalog, repository, reader, body, **kwargs):
        seen.append(reader)
        return {"items": []}

    monkeypatch.setattr(wearable_effects, "_equipment_snapshot", snapshot)
    monkeypatch.setattr(wearable_effects, "read_wearable_effects", effects)
    monkeypatch.setattr(wearable_effects, "read_wearable_catalog", catalog)
    for app in (root, child):
        app.state.allowed = True
        app.state.catalog, app.state.detail = object(), object()
        wearable_effects.install_wearable_effects(app, tmp_path)
    path = "/v1/wearable-effects"
    endpoint = next(route.endpoint for route in root.routes if route.path == path)
    child.add_api_route("/borrowed", endpoint, methods=["POST"])
    root.mount(PREFIX, child)
    body = {"build_id": build, "entity_ids": []}
    with TestClient(root) as client:
        for prefix in ("", PREFIX):
            assert client.post(prefix + path, json=body).status_code == 200
            assert client.post(prefix + path + "/catalog", json={"build_id": build}).status_code == 200
        assert seen[0] is seen[1] and seen[2] is seen[3] and seen[0] is not seen[2]
        assert client.post(PREFIX + "/borrowed", json=body).status_code == 503
        child.state.allowed = False
        assert client.post(PREFIX + path, json=body).status_code == 404
        assert len(seen) == 4
        assert client.post(path, json=body).status_code == 200 and seen[-1] is seen[0]


def test_mod_index_and_bound_catalog_retire_together_after_interrupted_rebuild(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = []

    class Catalog:
        def __init__(self, version: str) -> None:
            self.version = version

    class Index:
        def __init__(self, catalog: Catalog, owner: str) -> None:
            self.owner, self.version = owner, catalog.version
            built.append(self.version)
            if self.version == "interrupted":
                catalog.version = "changed"

        def page(self, kind, q, offset, limit, entity_type, original_id):
            return mod_change_index.ModChangePage(
                dataset_id=self.owner, build_id=self.version, kind=kind, kinds=("all",), kind_counts={"all": 0},
                entity_type=entity_type, entity_types=(), entity_type_counts={"all": 0}, q=q, original_id=original_id,
                offset=offset, limit=limit, total=0, items=(), next_offset=None,
            )

    def snapshot(request):
        if not request.app.state.allowed:
            raise HTTPException(404)
        catalog = request.app.state.catalog
        return "convergence", catalog, catalog.version

    monkeypatch.setattr(mod_change_index, "_snapshot", snapshot)
    monkeypatch.setattr(mod_change_index, "ModChangeIndex", Index)

    def exercise():
        app = FastAPI()
        app.state.allowed = True
        first = app.state.catalog = Catalog("first")
        mod_change_index.install_mod_change_index(app)
        path = "/v1/mod-changes"
        endpoint = next(route.endpoint for route in app.routes if route.path == path)
        with TestClient(app) as client:
            assert client.get(path).json()["build_id"] == "first"
            app.state.allowed = False
            assert client.get(path).status_code == 404
            app.state.allowed = True
            app.state.catalog = Catalog("interrupted")
            assert client.get(path).status_code == 503
            app.state.catalog = first
            assert client.get(path).json()["build_id"] == "first"
            final = app.state.catalog = Catalog("final")
            assert client.get(path).json()["build_id"] == "final"
        return endpoint, ref(final)

    endpoint, catalog = exercise()
    gc.collect()
    assert built == ["first", "interrupted", "final"]
    assert callable(endpoint) and catalog() is None


def test_quest_indexes_remain_distinct_and_recheck_grants_after_warmup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = FastAPI()
    state = app.state
    state.dataset_id = BASE
    state.catalog_service = SimpleNamespace(article_for_member=lambda member: member)
    state.knowledge_facade = SimpleNamespace(get_entry_detail=lambda _: None)
    for key in ("search_service", "detail_projection_service"):
        path = tmp_path / key
        path.write_bytes(b"synthetic")
        repo = SimpleNamespace(build_id=key, manifest={"database_sha256": "a" * 64},
                               database_path=path, verified_database_identity=file_identity(path))
        setattr(state, key, SimpleNamespace(repository=repo))
    access = dict(quest_rewards=True, quest_places=True, entry_links=True, wiki_topics=True)
    used = []

    def rewards(catalog, repo, index, *, entity_id, mention_reader, **kwargs):
        used.append((index, mention_reader))
        return quest_rewards.QuestRewards(dataset_id=BASE, build_id=repo.build_id, entity_id=entity_id,
                                          availability="empty")

    def text(catalog, repo, index, **kwargs):
        used.append(index)
        return quest_text_items.QuestTextItems(build_id=repo.build_id, availability="empty", total=0, items=())

    def directory(reader, catalog, repo, **kwargs):
        used.append(reader)
        return quest_directory.QuestDirectory(build_id=repo.build_id, items=())

    def crossings(catalog, repo, index, *, entity_id, **kwargs):
        used.append(index)
        return quest_crossings.QuestCrossings(build_id=repo.build_id, entity_id=entity_id, items=())

    for module in (quest_rewards, quest_crossings):
        monkeypatch.setattr(module, "check_entry_read", lambda *args: dict(access))
    monkeypatch.setattr(quest_rewards, "read_quest_rewards", rewards)
    monkeypatch.setattr(quest_text_items, "read_quest_text_items", text)
    monkeypatch.setattr(quest_directory.QuestDirectoryReader, "read", directory)
    monkeypatch.setattr(quest_crossings, "read_quest_crossings", crossings)
    quest_rewards.install_quest_rewards(app)
    quest_directory.install_quest_directory(app)
    quest_text_items.install_quest_text_items(app)
    quest_crossings.install_quest_crossings(app)
    paths = (f"/v1/entries/{SWORD}/quest-rewards", "/v1/topics/quest-choices/text-items",
             "/v1/topics/quest-choices/directory", f"/v1/entries/{SWORD}/quest-crossings")
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 43121)) as client:
        for _ in range(2):
            for route in paths:
                assert client.get(route).status_code == 200
        assert used[:4] == used[4:]
        reward_index, mentions = used[0]
        assert mentions.index is not used[1] and mentions.forward._lock is not mentions.index._lock
        access["quest_places"] = False
        assert client.get(paths[0]).status_code == 200
        assert used[-1] == (reward_index, None)
        assert client.get(paths[1]).status_code == client.get(paths[3]).status_code == 404
        for route in paths[1:]:
            assert client.get(route, headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 404
        assert len(used) == 9

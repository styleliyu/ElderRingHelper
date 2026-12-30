"""Exercise shared entry grants at the point of use, independent of weapon-specific checks."""
from __future__ import annotations

from copy import copy
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException, Request, Response
import pytest

from elden_rag.config import Profile
from elden_rag.interfaces import boss_resistances, entry_access, entry_links
from elden_rag.storage.overlay import file_identity


pytestmark = pytest.mark.synthetic_contract


@pytest.fixture
def local_request(monkeypatch, tmp_path):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    app = FastAPI()
    state = app.state
    state.dataset_id = "eldenring"
    state.detail_enabled = True
    state.detail_diagnostics = {"status": "ready", "build_id": "detail"}
    state.knowledge_facade = object()
    pins = {"rag": ["rag", "a" * 64], "detail": ["detail", "b" * 64]}
    state.local_entry_pins = {"eldenring": pins}

    def service(layer):
        build, sha = pins[layer]
        path = tmp_path / layer
        path.write_bytes(layer.encode())
        repo = SimpleNamespace(
            manifest={"active_build_id": build, "database_sha256": sha},
            build_id=build, database_path=path, verified_database_identity=file_identity(path),
            _closed=False, public_only=False, is_mod_guide=False,
        )
        return SimpleNamespace(repository=repo, serving_dataset_id=state.dataset_id, profile=Profile.LOCAL_FULL)

    state.search_service = service("rag")
    state.detail_projection_service = service("detail")
    detail = state.detail_projection_service.repository
    detail.manifest["rag_baseline"] = {"build_id": "rag", "database_sha256": pins["rag"][1]}
    state.catalog_service = SimpleNamespace(repository=detail, build_id="detail", _closed=False)
    return Request({"type": "http", "app": app, "scheme": "http", "path": "/",
                    "headers": [(b"host", b"localhost")], "query_string": b"", "client": ("127.0.0.1", 4321)})


def _approved(request):
    return entry_access._approved_game(request.app, request, dataset_id=request.app.state.dataset_id)


@pytest.mark.parametrize("guide", [False, True])
@pytest.mark.parametrize("layer", ["search_service", "detail_projection_service"])
def test_file_backed_grants_require_the_same_file_and_live_manifest(local_request, guide, layer):
    app = local_request.app
    state = app.state
    if guide:
        state.dataset_id = "coast-guide"
        state.mod_items = {"id": object()}
        for service in (state.search_service, state.detail_projection_service):
            service.serving_dataset_id = service.repository.guide_dataset_id = state.dataset_id
            service.repository.is_mod_guide = True
        entry_access.bind_guide_reading(app, "a" * 64)

    def allowed():
        return entry_access.guide_mentions_available(app, local_request) if guide else _approved(local_request)

    repo = getattr(state, layer).repository
    assert allowed()
    repo.manifest["options"] = {"revoked": True}
    assert not allowed()
    del repo.manifest["options"]
    assert allowed()
    repo.database_path.write_bytes(b"replacement")
    assert not allowed()
    repo.database_path.unlink()
    assert not allowed()


@pytest.mark.parametrize("dataset", ["convergence", "coast-guide"])
def test_mounted_child_grant_ends_on_detach_or_reader_replacement(local_request, dataset):
    root, child = FastAPI(), local_request.app
    root.state.dataset_apps = {dataset: child}
    state = child.state
    state.dataset_id = dataset
    state.local_entry_pins[dataset] = state.local_entry_pins["eldenring"]
    for service in (state.search_service, state.detail_projection_service):
        service.serving_dataset_id = dataset
        if dataset.endswith("-guide"):
            service.repository.guide_dataset_id = dataset
            service.repository.is_mod_guide = True
    if dataset.endswith("-guide"):
        state.mod_items = {"id": object()}
        entry_access.bind_guide_reading(child, "a" * 64)
    state.dataset_binding = entry_access.DatasetBinding.capture(root, dataset, child)

    def allowed():
        if dataset.endswith("-guide"):
            return entry_access.guide_mentions_available(child, local_request)
        return _approved(local_request)

    assert allowed()
    root.state.dataset_apps.clear()
    assert not allowed()
    root.state.dataset_apps[dataset] = child
    assert allowed()
    original = state.search_service.repository
    state.search_service.repository = copy(original)
    assert not allowed()
    state.search_service.repository = original
    assert allowed()


def test_unmount_during_game_capability_read_discards_the_whole_grant(local_request, monkeypatch):
    root, child = FastAPI(), local_request.app
    state = child.state
    state.dataset_id = "convergence"
    state.local_entry_pins[state.dataset_id] = state.local_entry_pins["eldenring"]
    state.search_service.serving_dataset_id = state.detail_projection_service.serving_dataset_id = state.dataset_id
    root.state.dataset_apps = {state.dataset_id: child}
    state.dataset_binding = entry_access.DatasetBinding.capture(root, state.dataset_id, child)

    def detach(*args):
        root.state.dataset_apps.clear()
        return True

    monkeypatch.setattr(entry_access, "mod_pair_available", detach)
    assert _approved(local_request)
    assert not any(entry_access.entry_capabilities(child, local_request, dataset_id=state.dataset_id).values())
    assert not root.state.dataset_apps


@pytest.mark.parametrize("dataset", ["eldenring", "convergence", "the-hollow-throne"])
def test_game_grant_allows_optional_metadata_and_requires_active_bound_scopes(local_request, dataset):
    state = local_request.app.state
    pins = state.local_entry_pins
    state.dataset_id = dataset
    pins[dataset] = pins["eldenring"]
    pins["baseline"] = {"rag": ["base1", "c" * 64], "detail": ["base2", "d" * 64]}
    scopes = []
    for layer, service in (("rag", state.search_service), ("detail", state.detail_projection_service)):
        service.serving_dataset_id = dataset
        manifest = service.repository.manifest
        scopes.append(manifest)
        if dataset == "the-hollow-throne":
            build, sha = pins["baseline"][layer]
            manifest["overlay_base"] = {"build_id": build, "database_sha256": sha}
            scopes.append(manifest["overlay_base"])
    assert _approved(local_request)
    scopes.append(state.detail_projection_service.repository.manifest["rag_baseline"])
    for service in (state.search_service, state.detail_projection_service):
        scopes.append(service.repository.manifest.setdefault("options", {}))
    for scope in scopes:
        for flag in ("revoked", "withdrawn"):
            scope[flag] = True
            assert not _approved(local_request)
            scope[flag] = False
            assert _approved(local_request)


@pytest.mark.parametrize("layer", ["search_service", "detail_projection_service"])
@pytest.mark.parametrize("scope, flag", [(None, "withdrawn"), ("options", "revoked")])
@pytest.mark.parametrize("when", ["before", "during"])
def test_game_grant_prevents_or_discards_boss_reads(local_request, monkeypatch, layer, scope, flag, when):
    manifest = getattr(local_request.app.state, layer).repository.manifest
    target = manifest if scope is None else manifest.setdefault(scope, {})
    calls = []

    def rows(*args):
        calls.append(True)
        if when == "during":
            target[flag] = True
        return ()

    monkeypatch.setattr(boss_resistances, "EntryDetailService", lambda _: SimpleNamespace(
        build_id="detail", profile="local-full", is_public_profile=False,
    ))
    monkeypatch.setattr(boss_resistances, "resistance_rows", rows)
    assert _approved(local_request)
    if when == "before":
        target[flag] = True
    with pytest.raises(HTTPException) as error:
        boss_resistances.boss_resistances(local_request, Response())
    assert error.value.status_code == (404 if when == "before" else 503)
    assert error.value.headers["Cache-Control"] == "private, no-store"
    assert len(calls) == int(when == "during")
    target.pop(flag)
    assert _approved(local_request)


@pytest.mark.parametrize("owner", ["search_service", "detail_projection_service", "ui_config"])
def test_picker_rechecks_quest_permissions_after_reward_lookup(local_request, monkeypatch, owner):
    app = local_request.app
    state = app.state
    state.search_service.quest_enabled = state.detail_projection_service.quest_enabled = True
    state.ui_config = SimpleNamespace(quest_player_enabled=True)
    monkeypatch.setattr(entry_access, "vanilla_routes_available", lambda _: False)
    monkeypatch.setattr(entry_access, "vanilla_matrix_version", lambda _: None)
    monkeypatch.setattr(entry_access, "vanilla_rewards_available", lambda _: True)
    monkeypatch.setattr(entry_access, "vanilla_quest_places_available", lambda _: True)

    def features():
        return entry_access.entry_capabilities(app, local_request, dataset_id="eldenring")

    baseline = features()
    assert baseline["quest_rewards"] and baseline["quest_places"] and baseline["wiki_topics"]
    with monkeypatch.context() as patch:
        def changed(_):
            switch = "quest_player_enabled" if owner == "ui_config" else "quest_enabled"
            patch.setattr(getattr(state, owner), switch, False)
            return True

        patch.setattr(entry_access, "vanilla_rewards_available", changed)
        seen = features()
        assert seen["entry_links"]
        assert not seen["quest_rewards"] and not seen["quest_places"] and not seen["wiki_topics"]
    assert features() == baseline


@pytest.mark.parametrize("case", ["withdrawal", "reader_swap"])
@pytest.mark.parametrize("read", ["capabilities", "decoration", "links"])
def test_current_pair_is_required_through_the_last_local_read(local_request, monkeypatch, case, read):
    app = local_request.app
    state = app.state
    service = state.search_service
    changed = []

    def revoke(*args, **kwargs):
        changed.append(True)
        if case == "withdrawal":
            service.repository.manifest["withdrawn"] = True
        else:
            service.repository = copy(service.repository)
        return object()

    monkeypatch.setattr(entry_access, "vanilla_routes_available", lambda _: False)
    monkeypatch.setattr(entry_access, "vanilla_matrix_version", lambda _: None)
    assert entry_access.entry_capabilities(app, local_request, dataset_id="eldenring")["entry_links"]
    if read == "capabilities":
        monkeypatch.setattr(entry_access, "vanilla_matrix_version", revoke)
        assert not any(entry_access.entry_capabilities(app, local_request, dataset_id="eldenring").values())
    elif read == "decoration":
        monkeypatch.setattr(entry_access, "attach_place_variants", revoke)
        original = SimpleNamespace(entry=SimpleNamespace(entity_id="place", entity_type="location"))
        assert entry_access.attach_local_reading(local_request, SimpleNamespace(), original) is original
    else:
        monkeypatch.setattr(entry_links, "read_entry_links", revoke)
        entry_links.install_entry_links(app)
        endpoint = next(r.endpoint for r in app.routes if r.path.endswith("/links"))
        with pytest.raises(HTTPException) as error:
            endpoint(local_request, Response(), "entry", "skill", "out", 3, None, None)
        assert error.value.status_code == 503
        assert error.value.headers["Cache-Control"] == "private, no-store"
    assert changed == [True]

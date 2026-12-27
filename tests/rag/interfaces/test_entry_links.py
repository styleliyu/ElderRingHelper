"""Local skill-link HTTP contract. No private release files are needed."""
from __future__ import annotations

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.config import Profile
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.entry_access import install_entry_access
from elden_rag.interfaces.entry_links import install_entry_links
from elden_rag.storage.skill_owners import SkillBinding, SkillOwnerHit

pytestmark = pytest.mark.synthetic_contract
W1, W2, W3 = "er:weapon:1", "er:weapon:2", "er:weapon:3"
SHIELD = "er:weapon:4"
S1, S2 = "er:skill:1", "er:skill:2"
ASH, OTHER = "er:gem:1", "er:gem:2"
LOCAL = ("127.0.0.1", 44000)


def _service(dataset, build, digest):
    repo = SimpleNamespace(
        build_id=build, manifest={"database_sha256": digest}, public_only=False,
        is_mod_guide=False, verified_database_identity=(1, 2, 3, 4),
    )
    return SimpleNamespace(repository=repo, profile=Profile.LOCAL_FULL, serving_dataset_id=dataset)


@pytest.fixture
def mounted(tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("ELDEN_RAG_DATASETS_CONFIG", raising=False)
    config = tmp_path / "config/rag"
    config.mkdir(parents=True)
    spec = {"detail": ["detail", "a" * 64], "rag": ["search", "b" * 64]}
    (config / "catalog-release.json").write_text(json.dumps({
        "player-v5": {"eldenring": spec, "convergence": spec},
    }), encoding="utf-8")
    app = create_app(facade=KnowledgeFacade(), detail_enabled=False, mcp_enabled=False)
    state = app.state
    state.detail_projection_service = _service("eldenring", *spec["detail"])
    state.search_service = _service("eldenring", *spec["rag"])
    state.detail_diagnostics = {"status": "ready"}
    repo = state.detail_projection_service.repository
    repo.manifest["rag_baseline"] = {"build_id": "search", "database_sha256": "b" * 64}
    catalog = state.catalog_service = object.__new__(CatalogService)
    catalog.build_id = repo.build_id
    catalog.repository = repo
    catalog.article_types = {
        W1: ["weapon"], W3: ["weapon"], SHIELD: ["shield"],
        S1: ["skill"], ASH: ["ash_of_war"], OTHER: ["ash_of_war"],
    }
    catalog.article_names = {key: "same title" for key in catalog.article_types}
    catalog.article_names_en = {SHIELD: "Shield"}
    catalog.member_ids = {key: (key,) for key in catalog.article_types}
    catalog.member_ids.update({W1: (W1, W2), S1: (S1, S2)})
    catalog._all_entity_ids = frozenset(catalog.article_names)
    catalog._canonical_by_member = {
        member: key for key, members in catalog.member_ids.items() for member in members
    }
    catalog.equipment_hints = {W1: {"weapon_type": 7}, W2: {"weapon_type": 7}, W3: {"weapon_type": 8}}
    rows = (
        SkillBinding(W2, SkillOwnerHit("default", S2), True),
        SkillBinding(W1, SkillOwnerHit("compatible", S1, ASH), True),
        SkillBinding(W2, SkillOwnerHit("compatible", S2, OTHER), True),
        SkillBinding(W3, SkillOwnerHit("compatible", S1, ASH), True),
        SkillBinding(SHIELD, SkillOwnerHit("compatible", S1, ASH), True),
    )

    def bindings(members, *, incoming, compatible):
        return tuple(
            row for row in rows if (row.hit.mode == "compatible") == compatible
            and (bool({row.hit.skill_id, row.hit.ash_id} & members) if incoming else row.weapon_id in members)
        )

    repo.skill_bindings = bindings

    install_entry_access(app, tmp_path)
    install_entry_links(app)

    def client(peer=LOCAL, host="127.0.0.1"):
        return TestClient(app, base_url=f"http://{host}", client=peer)

    return state, client


def _get(client, entity=S1, direction="in", kind="ash_compatible", **params):
    return client.get(f"/v1/entries/{entity}/links", params={"kind": kind, "direction": direction, **params})


def test_picker_checks_each_mount_and_request_without_caching_access_or_loading_edges(mounted):
    state, open_client = mounted
    local = open_client()
    remote = open_client(peer=("192.0.2.1", 9000))
    cached = [
        {"id": key, "available": key != "missing", "capabilities": {"catalog": True}}
        for key in ("eldenring", "convergence", "other-guide", "missing")
    ]
    state.dataset_choices = lambda include: cached
    state.dataset_apps["other-guide"] = SimpleNamespace(state=SimpleNamespace(dataset_id="other-guide"))
    state.dataset_apps["convergence"] = local.app  # A mismatched registration must not reuse a grant.
    repo = state.detail_projection_service.repository
    repo.skill_bindings = lambda *args, **kwargs: pytest.fail("discovery loaded the skill index")

    def flags(client):
        response = client.get("/v1/datasets?include_unavailable=true")
        assert response.headers["cache-control"] == "private, no-store"
        return [row["capabilities"]["entry_links"] for row in response.json()["datasets"]]

    assert flags(local) == [True, False, False, False]
    assert flags(remote) == [False] * 4
    assert flags(local) == [True, False, False, False]
    assert all(row["capabilities"] == {"catalog": True} for row in cached)
    repo.public_only = True
    assert flags(local) == [False] * 4
    repo.public_only = False
    repo.manifest["database_sha256"] = "9" * 64
    assert flags(local) == [False] * 4


def test_bidirectional_members_and_ash_identity_survive_folding_and_paging(mounted):
    state, open_client = mounted
    client = open_client()
    response = _get(client, limit=1)
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    page = response.json()
    assert (page["dataset_id"], page["build_id"], page["total"]) == ("eldenring", "detail", 3)
    assert page["availability"] == "available" and page["weapon_types"] == [7, 8]
    first, = page["items"]
    assert first["id"] == W1 and first["name_en"] is None and first["weapon_type"] == 7
    assert all(b["slot_role"] == "compatible_candidate" and b["replaceable"] for b in first["bindings"])
    assert {(row["weapon_id"], row["skill_id"], row["ash_id"]) for row in first["bindings"]} == {
        (W1, S1, ASH), (W2, S2, OTHER),
    }
    assert len({row["edge_id"] for row in first["bindings"]}) == 2
    second = _get(client, limit=2, cursor=page["next_cursor"]).json()
    assert [item["id"] for item in second["items"]] == [W3, SHIELD]
    assert second["next_cursor"] is None and second["items"][1]["name_en"] == "Shield"
    for item in [first, *second["items"]]:
        reverse, = _get(client, item["id"], "out").json()["items"]
        assert reverse["id"] == S1 and reverse["bindings"] == item["bindings"]
    exact, = _get(client, OTHER).json()["items"]
    assert exact["bindings"] == [first["bindings"][1]]
    assert _get(client, W2, "out").json()["items"][0]["bindings"] == exact["bindings"]
    default = _get(client, kind="built_in").json()
    assert default["total"] == 1 and default["items"][0]["bindings"][0]["ash_id"] is None
    assert state.catalog_service.article_names[W1] == state.catalog_service.article_names[W3]


def test_category_filter_empty_and_invalid_queries(mounted):
    _, open_client = mounted
    client = open_client()
    subset = _get(client, weapon_type=8).json()
    assert subset["weapon_types"] == [7, 8] and subset["total"] == 1 and subset["items"][0]["id"] == W3
    assert _get(client, weapon_type=99).json()["availability"] == "empty"
    assert _get(client, ASH, kind="built_in").json()["availability"] == "not_applicable"
    assert _get(client, W1).json()["availability"] == "not_applicable"
    assert _get(client, "er:skill:missing").status_code == 404
    for params in ({"kind": "related"}, {"direction": "both"}, {"cursor": "bad"}, {"limit": 101},
                   {"weapon_type": -1}, {"limit": 0}):
        assert _get(client, **params).status_code == 422
    token = _get(client, limit=1).json()["next_cursor"]
    assert _get(client, ASH, cursor=token).status_code == 409
    assert _get(client, weapon_type=7, cursor=token).status_code == 409
    assert _get(client, kind="built_in", cursor=token).status_code == 409


@pytest.mark.parametrize("failure", [
    "detail_digest", "search_build", "pair", "guide", "foreign", "public", "unverified", "overlay", "catalog",
    "host", "origin", "proxy", "site", "remote", "cross_site", "via",
])
def test_unapproved_mount_or_transport_has_no_counts_or_members(mounted, monkeypatch, failure):
    state, open_client = mounted
    repo = state.detail_projection_service.repository
    if failure == "detail_digest":
        repo.manifest["database_sha256"] = "9" * 64
    elif failure == "search_build":
        state.search_service.repository.build_id = "older"
    elif failure == "pair":
        repo.manifest["rag_baseline"]["build_id"] = "older"
    elif failure == "guide":
        state.dataset_id = "other-guide"
    elif failure == "foreign":
        state.search_service.serving_dataset_id = "convergence"
    elif failure == "public":
        repo.public_only = True
    elif failure == "unverified":
        repo.verified_database_identity = None
    elif failure == "overlay":
        repo.manifest["overlay_base"] = {}
    elif failure == "catalog":
        state.catalog_service.build_id = "older"
    elif failure == "site":
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
    repo.skill_bindings = lambda *args, **kwargs: pytest.fail("restricted repository was queried")
    client = open_client(peer=("192.0.2.1", 9000) if failure == "remote" else LOCAL,
                         host="example.invalid" if failure == "host" else "127.0.0.1")
    if failure == "proxy":
        client.headers["X-Forwarded-For"] = "127.0.0.1"
    elif failure == "via":
        client.headers["Via"] = "1.1 test"
    elif failure == "cross_site":
        client.headers["Sec-Fetch-Site"] = "cross-site"
    elif failure == "origin":
        client.headers["Origin"] = "https://example.invalid"
    page = _get(client).json()
    assert page["availability"] == "no_data"
    assert not page["items"] and not page["total"] and not page["weapon_types"] and not page["next_cursor"]


def test_invisible_ash_wrong_counterpart_and_no_data_are_distinct(mounted):
    state, open_client = mounted
    client = open_client()
    state.catalog_service.article_types[ASH] = ["skill"]
    page = _get(client).json()
    assert page["total"] == 1 and page["items"][0]["bindings"][0]["ash_id"] == OTHER
    state.catalog_service.article_types[W1] = ["weapon", "skill"]
    assert _get(client).json()["availability"] == "empty"
    state.detail_projection_service.repository.skill_bindings = lambda *_args, **_kwargs: None
    assert _get(client).json()["availability"] == "no_data"
    state.detail_diagnostics["status"] = "unavailable"
    assert _get(client).status_code == 503


def test_lookups_remain_bound_to_current_dataset_and_approved_pair(mounted):
    state, open_client = mounted
    client = open_client()
    token = _get(client, limit=1).json()["next_cursor"]
    state.dataset_id = "convergence"
    assert _get(client).json()["availability"] == "no_data"
    state.search_service.serving_dataset_id = state.detail_projection_service.serving_dataset_id = "convergence"
    assert _get(client, cursor=token).status_code == 409
    state.detail_projection_service.repository.public_only = True
    assert _get(client).json()["availability"] == "no_data"


def test_overlay_requires_both_registered_baselines_and_rejects_missing_pins(mounted):
    state, open_client = mounted
    client = open_client(host="localhost")
    client.headers.update({"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"})
    state.dataset_id = "the-hollow-throne"
    pins = state.local_entry_pins
    pins[state.dataset_id] = pins["eldenring"]
    pins["baseline"] = {"rag": ["parent1", "c" * 64], "detail": ["parent2", "d" * 64]}
    for layer, service in (("rag", state.search_service), ("detail", state.detail_projection_service)):
        service.serving_dataset_id = state.dataset_id
        build, digest = pins["baseline"][layer]
        service.repository.manifest["overlay_base"] = {"build_id": build, "database_sha256": digest}
    assert _get(client).json()["availability"] == "available"
    for service in (state.search_service, state.detail_projection_service):
        base = service.repository.manifest["overlay_base"]
        digest = base["database_sha256"]
        base["database_sha256"] = "0" * 64
        assert _get(client).json()["availability"] == "no_data"
        base["database_sha256"] = digest
    state.local_entry_pins = {}
    assert _get(client).json()["availability"] == "no_data"

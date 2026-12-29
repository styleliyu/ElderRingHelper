"""Public editorial collections share the live catalogue, never the private topic projections."""
from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import topic_collections, wiki_topics
from elden_rag.application.catalog import CatalogService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.config import Profile
from elden_rag.domain.dataset import Publication, Release
from elden_rag.interfaces import wiki_topics as routes
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.seo_urls import PublicCatalog
from elden_rag.storage.overlay import file_identity
from tests.rag.interfaces.test_map_routes_current import current_vanilla
from tests.rag.interfaces.test_wiki_topics import BOOK, OTHER, PART


PATH = "/v1/reading/collections"
PROXY = {"Via": "gateway"}
RAG = "p1-" + "1" * 16
DETAIL = "p5-" + "2" * 16
ENTRIES = (*PART.entries, *OTHER.chapters[0].entries)


def test_editorial_release_pins_match_the_approved_catalogue():
    release = Path(__file__).resolve().parents[3] / "config/rag/catalog-release.json"
    vanilla = json.loads(release.read_bytes())["player-v5"]["eldenring"]
    assert routes._READING_RAG == tuple(vanilla["rag"])
    assert routes._READING_DETAIL == tuple(vanilla["detail"])


def _service(tmp_path, build, digest):
    database = tmp_path / f"{build}.sqlite"
    database.touch()
    repo = SimpleNamespace(
        build_id=build, database_path=database, verified_database_identity=file_identity(database),
        public_only=False, is_mod_guide=False,
        manifest={"active_build_id": build, "database_sha256": digest},
    )
    return SimpleNamespace(
        repository=repo, build_id=build, profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring",
    )


@pytest.fixture
def mounted(monkeypatch, tmp_path):
    for key in ("ELDEN_RAG_PUBLIC_BASE_URL", "ELDEN_RAG_DATASETS_CONFIG", "ELDEN_RAG_MAP_POINTS"):
        monkeypatch.delenv(key, raising=False)
    app = create_app(facade=KnowledgeFacade(), detail_enabled=True, mcp_enabled=False)
    state = app.state
    monkeypatch.setattr(routes, "_READING_RAG", (RAG, "a" * 64))
    monkeypatch.setattr(routes, "_READING_DETAIL", (DETAIL, "b" * 64))
    state.public_catalogs = (PublicCatalog("eldenring"),)
    state.local_entry_pins = {"eldenring": {"rag": [RAG, "a" * 64], "detail": [DETAIL, "b" * 64]}}
    state.search_service = _service(tmp_path, RAG, "a" * 64)
    state.knowledge_facade.search_service = state.search_service
    state.detail_projection_service = _service(tmp_path, DETAIL, "b" * 64)
    state.detail_diagnostics = {"status": "ready", "build_id": DETAIL}
    detail = state.detail_projection_service.repository
    detail.manifest.update({
        "rag_baseline": {"build_id": RAG, "database_sha256": "a" * 64},
        "options": {"detail_game_version": "1.17.1"},
    })
    rows = {eid: {
        "entity_id": eid, "build_id": DETAIL, "name_zh": "PRIVATE-NAME", "description": "PRIVATE-TEXT",
        "source_refs": [{"source_id": "PRIVATE-SOURCE", "reviewed": True, "uses": ["display"]}],
    } for eid in ENTRIES}
    detail.get_entities_many = lambda ids: {eid: rows[eid] for eid in ids if eid in rows}
    catalog = state.catalog_service = object.__new__(CatalogService)
    catalog.build_id, catalog.repository = DETAIL, detail
    catalog._canonical_by_member = {eid: eid for eid in ENTRIES}
    catalog._all_entity_ids = frozenset(ENTRIES)
    catalog.article_names = {eid: row["name_zh"] for eid, row in rows.items()}
    catalog.member_ids = {eid: (eid,) for eid in ENTRIES}
    monkeypatch.setattr(topic_collections, "_editorial_order", lambda: (BOOK, OTHER))

    def forbidden(*args, **kwargs):
        pytest.fail("reading collections must not load private detail, acquisition or topic data")

    monkeypatch.setattr(state.knowledge_facade, "get_entry_detail", forbidden)
    monkeypatch.setattr(routes, "read_collection_acquisitions", forbidden)
    monkeypatch.setattr(wiki_topics, "read_remembrances", forbidden)
    monkeypatch.setattr(wiki_topics, "read_quest_choices", forbidden)
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 4400)) as client:
        yield client, state, rows


def _read(client, *, status=200, path=PATH, headers=PROXY, **kwargs):
    response = client.get(path, headers=headers, **kwargs)
    assert response.status_code == status
    assert response.headers["cache-control"] == "private, no-store"
    assert "PRIVATE-" not in response.text
    data = response.json()
    if status != 200:
        assert data["build_id"] is None
        assert set(data) == {"code", "schema_version", "build_id", "message"}
    return data


def _expected(build_id, *cards):
    return {
        "dataset_id": "eldenring", "build_id": build_id,
        "items": json.loads(json.dumps([asdict(card) for card in cards])),
    }


def _picker(client):
    response = client.get("/v1/datasets", params={"include_unavailable": True}, headers=PROXY)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    return next(row["capabilities"] for row in response.json()["datasets"] if row["id"] == "eldenring")


@pytest.mark.synthetic_contract
class TestReadingCollections:
    def test_backlinks_keep_the_visibility_check_on_the_entire_collection(self, mounted):
        client, _, rows = mounted
        params = {"article": PART.entries[0]}
        assert _read(client, params=params) == _expected(DETAIL, BOOK)
        rows[PART.entries[1]]["source_refs"][0]["revoked"] = True
        assert _read(client, params=params) == _expected(DETAIL)
        assert _read(client, params={"article": "er:weapon:999"}) == _expected(DETAIL)
        _read(client, path="/v1/topics/collections", params=params, status=404)

    def test_only_editorial_content_is_available_to_external_and_public_clients(self, mounted, monkeypatch):
        client, _, _ = mounted
        expected = _expected(DETAIL, BOOK, OTHER)
        assert routes.reading_collections_available(client.app) is True
        assert _read(client, headers={}) == _read(client) == expected
        with TestClient(client.app, base_url="https://site.invalid", client=("192.0.2.2", 4410)) as remote:
            assert _read(remote, headers={}) == expected
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://site.invalid")
        assert _read(client, headers={}) == expected

    def test_public_directory_does_not_open_the_private_topic_routes(self, mounted, monkeypatch):
        client, state, _ = mounted
        detail = state.detail_projection_service.repository
        detail.manifest["options"]["entry_content"] = {
            "version": "entry-content-build-v1", "enrichments": "d" * 64,
        }
        detail.iter_acquisitions = lambda: ()
        detail._ro_conn = lambda: None
        assert _read(client, path="/v1/topics/collections", headers={}) == _expected(DETAIL, BOOK, OTHER)
        for headers in (PROXY, {}):
            if not headers:
                monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://site.invalid")
            assert _read(client, headers=headers)["items"]
            for suffix in ("", "/collections", "/remembrances", "/quest-choices",
                           f"/collections/{BOOK.slug}/acquisitions"):
                _read(client, path="/v1/topics" + suffix, headers=headers, status=404)

    def test_public_release_is_independent_of_private_access_configuration(self, mounted):
        client, state, _ = mounted
        state.local_entry_pins = {}
        assert _read(client) == _expected(DETAIL, BOOK, OTHER)
        _read(client, path="/v1/topics/collections", headers={}, status=404)
        del state.local_entry_pins
        assert _read(client) == _expected(DETAIL, BOOK, OTHER)
        detail = state.detail_projection_service.repository
        detail.manifest["database_sha256"] = "c" * 64
        state.local_entry_pins = {"eldenring": {"rag": [RAG, "a" * 64], "detail": [DETAIL, "c" * 64]}}
        _read(client, status=404)

    @pytest.mark.parametrize("params", [
        {"dataset_id": "eldenring"}, {"include": "acquisition"}, {"build_id": DETAIL},
        [("slug", BOOK.slug), ("slug", "PRIVATE-QUERY")], {"unknown": ""},
        {"article": "PRIVATE-QUERY"}, {"article": "er:weapon:1", "include": "acquisition"},
        [("article", PART.entries[0]), ("article", PART.entries[1])],
    ])
    def test_query_cannot_select_data_or_override_the_edition(self, mounted, params):
        client, _, _ = mounted
        _read(client, status=422, params=params)

    def test_only_live_pinned_vanilla_mounts_are_eligible(self, mounted, monkeypatch):
        client, state, _ = mounted
        catalog, rag = state.catalog_service, state.search_service.repository
        detail = catalog.repository
        assert _read(client)["items"]
        for obj, key, value in (
            (state, "dataset_id", "convergence"), (state, "dataset_id", "the-hollow-throne"),
            (state, "dataset_id", "unknown"), (state, "detail_enabled", False),
            (state, "public_catalogs", ()), (state, "detail_diagnostics", {"status": "unavailable"}),
            (state, "catalog_service", None), (state, "detail_projection_service", None),
            (state, "search_service", None), (state, "knowledge_facade", None),
            (catalog, "build_id", "other"), (catalog, "repository", rag),
        ):
            with monkeypatch.context() as patch:
                patch.setattr(obj, key, value)
                assert not routes.reading_collections_available(client.app), key
                _read(client, status=404)
        for service in (state.search_service, state.detail_projection_service):
            repo = service.repository
            for obj, key, value in (
                (service, "serving_dataset_id", "convergence"), (service, "profile", None),
                (repo, "build_id", "other"), (repo, "_closed", True), (repo, "verified_database_identity", None),
                (repo, "is_mod_guide", True), (repo, "public_only", True), (repo, "_overlay_mode", True),
            ):
                with monkeypatch.context() as patch:
                    patch.setattr(obj, key, value, raising=False)
                    assert not routes.reading_collections_available(client.app), key
                    _read(client, status=404)
        assert _read(client) == _expected(DETAIL, BOOK, OTHER)

    def test_manifest_changes_are_checked_after_a_successful_read(self, mounted, monkeypatch):
        client, state, _ = mounted
        rag = state.search_service.repository.manifest
        detail = state.detail_projection_service.repository.manifest
        baseline = detail["rag_baseline"]
        expected = _read(client)
        for obj, key, value in (
            (rag, "active_build_id", DETAIL), (detail, "active_build_id", RAG),
            (rag, "database_sha256", "c" * 64), (detail, "database_sha256", "c" * 64),
            (baseline, "build_id", "other"), (baseline, "database_sha256", "d" * 64),
            (rag, "overlay_base", {}), (detail, "overlay_base", {}),
            (rag, "withdrawn", True), (detail, "revoked", True),
            (detail["options"], "withdrawn", True), (baseline, "revoked", True),
            (detail["options"], "detail_game_version", "other"), (detail["options"], "detail_game_version", None),
        ):
            with monkeypatch.context() as patch:
                patch.setitem(obj, key, value)
                assert not routes.reading_collections_available(client.app), key
                _read(client, status=404)
        assert _read(client) == expected

    def test_picker_and_directory_recheck_the_registered_pair_without_mutating_cached_choices(self, mounted):
        client, state, _ = mounted
        identity = Release(game="eldenring", dataset="eldenring", release="1.17.1")
        base = Publication(
            identity=identity, scope="snapshot", label_en="Original", languages=("zh", "en"),
            rag_sha256="a" * 64, detail_sha256="b" * 64,
        )
        choice = {"id": "eldenring", "available": True, "capabilities": {"catalog": True}}
        state.dataset_choices = lambda include_unavailable: [choice]
        state.dataset_publications = {"eldenring": base}
        state.public_catalogs = (PublicCatalog("eldenring", "1.17.1"),)
        caps = _picker(client)
        assert caps["reading_collections"] is True and caps["wiki_topics"] is False
        expected = _read(client)
        for update in (
            {"identity": identity.model_copy(update={"dataset": "convergence"})},
            {"identity": identity.model_copy(update={"release": "unknown"})},
            {"rag_sha256": "c" * 64}, {"detail_sha256": "c" * 64},
        ):
            state.dataset_publications = {"eldenring": base.model_copy(update=update)}
            assert not _picker(client).get("reading_collections")
            _read(client, status=404)
        state.dataset_publications = {"convergence": base}
        _read(client, status=404)
        state.dataset_publications = {"eldenring": base}
        site, = state.public_catalogs
        for invalid in ((), (site, site), (PublicCatalog("convergence"),), (PublicCatalog("eldenring"),),
                        (PublicCatalog("eldenring", "unknown"),)):
            state.public_catalogs = invalid
            assert not _picker(client).get("reading_collections")
            _read(client, status=404)
        state.public_catalogs = (site,)
        assert _picker(client) == caps
        assert _read(client) == expected
        assert choice["capabilities"] == {"catalog": True}

    def test_standalone_mount_still_obeys_live_public_link_eligibility(self, mounted):
        client, state, _ = mounted
        visible = set(ENTRIES)
        state.public_catalogs = (PublicCatalog("eldenring", entry_visible=visible.__contains__),)
        assert _read(client) == _expected(DETAIL, BOOK, OTHER)
        visible.remove(PART.entries[0])
        assert _read(client) == _expected(DETAIL, OTHER)
        visible.clear()
        assert not routes.reading_collections_available(client.app)
        _read(client, status=404)

    @pytest.mark.parametrize("service", ["search_service", "detail_projection_service"])
    def test_verified_file_identity_is_rechecked_on_both_mounts(self, mounted, service):
        client, state, _ = mounted
        assert _read(client)["items"]
        repo = getattr(state, service).repository
        repo.database_path.write_bytes(b"replaced")
        assert not routes.reading_collections_available(client.app)
        _read(client, status=404)

    def test_batch_failure_or_mid_read_withdrawal_cannot_return_a_stale_list(self, mounted, monkeypatch):
        client, state, _ = mounted
        detail = state.detail_projection_service.repository
        lookup = detail.get_entities_many
        expected = _read(client)

        def fail(ids):
            raise sqlite3.OperationalError("PRIVATE-DATABASE")

        def withdraw(ids):
            rows = lookup(ids)
            patch.setitem(detail.manifest, "withdrawn", True)
            return rows

        for interrupted in (fail, withdraw):
            with monkeypatch.context() as patch:
                patch.setattr(detail, "get_entities_many", interrupted)
                _read(client, status=404)
            assert _read(client) == expected

    @pytest.mark.parametrize("issue", [
        "missing", "wrong_id", "wrong_build", "withdrawn", "source_revoked", "local_only", "unlisted",
        "alias", "empty_membership", "unknown_availability",
    ])
    def test_one_unavailable_article_removes_its_whole_card_immediately(self, mounted, issue):
        client, state, rows = mounted
        catalog = state.catalog_service
        assert _read(client) == _expected(DETAIL, BOOK, OTHER)
        eid = PART.entries[1]
        row = rows[eid]
        if issue == "missing":
            rows.pop(eid)
        elif issue == "wrong_id":
            row["entity_id"] = PART.entries[0]
        elif issue == "wrong_build":
            row["build_id"] = RAG
        elif issue == "withdrawn":
            row["withdrawn"] = True
        elif issue == "source_revoked":
            row["source_refs"][0]["revoked"] = True
        elif issue == "local_only":
            row["source_refs"][0]["usage_restrictions"] = "local_only"
        elif issue == "unlisted":
            catalog._all_entity_ids -= {eid}
        elif issue == "alias":
            catalog._canonical_by_member[eid] = PART.entries[0]
        elif issue == "empty_membership":
            catalog.member_ids[eid] = ()
        elif issue == "unknown_availability":
            row["availability"] = "unknown"
        assert _read(client) == _expected(DETAIL, OTHER)
        catalog.member_ids.pop(ENTRIES[-1])
        _read(client, status=404)


@pytest.mark.private_current
def test_current_vanilla_shares_only_the_editorial_collections(current_vanilla, monkeypatch):
    from elden_rag.application.topic_legendaries import LEGENDARIES
    from elden_rag.application.topic_motifs import MOTIFS
    from elden_rag.application.topic_playstyles import PLAYSTYLES

    client = current_vanilla
    monkeypatch.setattr(client.app.state, "local_entry_pins", {})
    catalog = client.app.state.catalog_service
    cards = (*LEGENDARIES, *MOTIFS, *PLAYSTYLES)
    assert (len(LEGENDARIES), len(MOTIFS), len(PLAYSTYLES)) == (4, 10, 81)
    assert len(cards) == len({card.slug for card in cards}) == 95
    assert routes.reading_collections_available(client.app)
    caps = _picker(client)
    assert caps["reading_collections"] is True and caps["wiki_topics"] is False
    assert _read(client) == _expected(catalog.build_id, *cards)
    ids = sorted({eid for card in cards for chapter in card.chapters for eid in chapter.entries})
    assert len(ids) == 2814
    for start in range(0, len(ids), 100):
        batch = ids[start:start + 100]
        response = client.post("/v1/entries/summary", json={"entity_ids": batch}, headers=PROXY)
        assert response.status_code == 200
        assert response.json()["build_id"] == catalog.build_id
        assert [item["entity_id"] for item in response.json()["items"]] == batch
    for suffix in ("", "/collections", "/collections/shield-offense/acquisitions",
                   "/collections/arrow-fletching/acquisitions", "/remembrances", "/quest-choices"):
        _read(client, path="/v1/topics" + suffix, status=404)

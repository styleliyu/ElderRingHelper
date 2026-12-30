"""Exercise real request gates with synthetic topic content and no listening socket."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, replace
import json
import sqlite3
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from elden_rag.application import wiki_topics as topics
from elden_rag.application import topic_collections
from elden_rag.application.topic_collection_model import Chapter, Collection
from elden_rag.config import Profile
from elden_rag.domain.entry_detail import EntryDetail, EntryDetailRequest
from elden_rag.interfaces.wiki_topics import install_wiki_topics


pytestmark = pytest.mark.synthetic_contract
ROOT = "/v1/topics"
OFFERS = ROOT + "/remembrances"
CHOICES = ROOT + "/quest-choices"
COLLECTIONS = ROOT + "/collections"
PART = Chapter("第一组", "Part one", "分组导读。", "Group introduction.", ("er:weapon:1", "er:weapon:2"))
BOOK = Collection("test-set", "一套", "First set", "导读。", "Reading guide.", (PART,), 2)
ACQUISITIONS = f"{COLLECTIONS}/{BOOK.slug}/acquisitions"
OTHER = Collection("another-theme", "主题", "Second set", "一条线索。", "Follow a thread.",
                   (replace(PART, entries=("er:goods:4",)),))


def _material(key: int) -> topics.RemembranceGroup:
    material = f"er:goods:{key}"
    return topics.RemembranceGroup.model_validate({
        "entity_id": material, "name": "private material", "name_en": None, "scope": "base",
        "pending_custom_rewards": 1, "rewards": [{
            "entity_id": "er:weapon:1", "name": "private item", "name_en": None, "scope": "unknown",
            "entity_type": "weapon", "acquisitions": [{
                "member_id": "er:weapon:2", "acquisition_id": f"p10-shop:{101900 + key}:er:weapon:2",
                "requirements": [{"entity_id": material, "currency": None, "quantity": 1}],
            }],
        }],
    })


def _fork(key: int) -> topics.QuestChoiceGroup:
    def stage(order):
        return {
            "stage_id": f"er:quest:test:stage:{order}", "display_order": order,
            "title_zh": "private title", "title_en": None, "recap_zh": None, "recap_en": None,
            "next_zh": None, "next_en": None, "warning_zh": None, "warning_en": None,
            "script_verification_status": "unverified", "evidence_level": "guide",
        }

    return topics.QuestChoiceGroup.model_validate({
        "quest_id": "er:quest:test", "quest_name": "private quest", "quest_name_en": None, "scope": "dlc",
        "characters": [{"entity_id": "er:npc:1", "member_id": "er:npc:2", "name": "private actor", "name_en": None}],
        "source": stage(key), "choices": [{
            "transition_id": f"er:quest-transition:test:{key}", "kind": "failure",
            "label_zh": None, "label_en": None, "evidence_level": "reviewed_derivation", "target": stage(key + 1),
        }],
    })


@pytest.fixture
def local(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("ELDEN_RAG_MAP_POINTS", raising=False)
    app = FastAPI()
    state = app.state
    state.dataset_id = "eldenring"
    state.local_entry_pins = {"eldenring": {"rag": ["rag", "a" * 64], "detail": ["detail", "b" * 64]}}

    def service(key):
        build, digest = state.local_entry_pins["eldenring"][key]
        repo = SimpleNamespace(
            public_only=False, is_mod_guide=False, build_id=build, verified_database_identity=(1, 2, 3),
            manifest={"database_sha256": digest}, _ro_conn=lambda: None, iter_acquisitions=lambda: (),
            questline_by_id=lambda: None,
        )
        return SimpleNamespace(
            profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring", repository=repo, quest_enabled=True,
        )

    state.search_service = service("rag")
    state.detail_projection_service = service("detail")
    detail = state.detail_projection_service.repository
    detail.manifest.update({
        "rag_baseline": {"build_id": "rag", "database_sha256": "a" * 64},
        "options": {"detail_game_version": "1.17.1", "quest_enabled": True, "entry_content": {
            "version": "entry-content-build-v1", "enrichments": "d" * 64,
        }},
    })
    state.catalog_service = SimpleNamespace(
        repository=detail, build_id=detail.build_id, article_for_member=lambda eid: eid,
        member_ids={eid: (eid,) for eid in (*PART.entries, "er:goods:4")},
    )
    monkeypatch.setattr(topic_collections, "_editorial_order", lambda: (BOOK, OTHER))
    state.detail_diagnostics = {"status": "ready"}
    state.detail_enabled = True
    state.ui_config = SimpleNamespace(quest_player_enabled=True)
    calls = Counter()

    def offers(catalog, repo):
        calls["offers"] += 1
        return _material(1), _material(2)

    def choices(catalog, repo):
        calls["choices"] += 1
        return _fork(1), _fork(2)

    monkeypatch.setattr(topics, "read_remembrances", offers)
    monkeypatch.setattr(topics, "read_quest_choices", choices)
    # Table and evidence checks are exercised separately by the storage tests.
    monkeypatch.setattr(topics, "quest_choices_available", lambda repo: True)
    install_wiki_topics(app)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 4000)) as client:
        yield client, state, calls


def _get(client, path, status=200, **kwargs):
    result = client.get(path, **kwargs)
    assert result.status_code == status
    assert result.headers["cache-control"] == "private, no-store"
    data = result.json()
    if status != 200:
        assert data["build_id"] is None and "private" not in result.text
        assert set(data) == {"code", "schema_version", "build_id", "message"}
    return data


def _bind_acquisitions(state):
    source = {
        "source_id": "local_regulation", "kind": "fact", "license": "private",
        "usage_restrictions": "local", "game_version": "1.17.1",
    }
    first, second = PART.entries
    rows = {eid: [
        {"entity_id": eid, "build_id": "detail", "acquisition_id": f"er-ap:{index}:{eid}",
         "source_refs": [source], "acquisition_type": "pickup", "source_record_id": "private"}
        for index in (1, 2, 3)
    ] for eid in PART.entries}
    sections = {
        first: {"kind": "acquisition", "availability": "available", "context": {}, "source_refs": [source],
                "data": {"records": [
                    {"acquisition_id": rows[first][i]["acquisition_id"], "acquisition_type": "pickup",
                     "region": "North", "region_zh": "北方" if i else None, "location": "private",
                     "requirements": {"private": True}, "source_refs": [source]}
                    for i in (2, 0)
                ]}},
        second: {"kind": "acquisition", "availability": "no_data", "context": {}, "reason": "private"},
    }
    reads = []

    def lookup(request):
        reads.append(request)
        return EntryDetail.model_validate({
            "build_id": "detail", "profile": "local-full",
            "entry": {"entity_id": request.entity_id, "entity_type": "weapon", "subcategory": "sword",
                      "detail_kind": "weapon", "name_zh": "private"},
            "links": {"self": "private", "legacy_entity": "private"}, "sections": [sections[request.entity_id]],
        })

    state.catalog_service.repository.acquisitions_for_entities = lambda ids: {eid: rows[eid] for eid in ids}
    state.knowledge_facade = SimpleNamespace(get_entry_detail=lookup)
    return rows, sections, reads


def test_totals_use_article_identity_and_distinct_edges_without_private_content(local):
    client, state, calls = local
    overview = _get(client, ROOT)
    assert overview == {"dataset_id": "eldenring", "build_id": "detail", "items": [
        {"id": key, "availability": "available", "total": 2, "article_total": 1, "relation_total": 2}
        for key in ("remembrances", "quest-choices")
    ]}
    for path, header in zip((OFFERS, CHOICES), overview["items"], strict=True):
        page = _get(client, path)
        assert {k: page[k] for k in header} == header
        assert len(page["items"]) == 2
    assert _get(client, ROOT) == overview and calls == {"offers": 1, "choices": 1}
    state.catalog_service.repository.verified_database_identity = (1, 2, 4)
    assert _get(client, ROOT) == overview and calls == {"offers": 2, "choices": 2}
    state.catalog_service = SimpleNamespace(repository=state.catalog_service.repository, build_id="detail")
    assert _get(client, ROOT) == overview and calls == {"offers": 3, "choices": 3}


def test_per_topic_gates_are_rechecked_after_warmup(local):
    client, state, calls = local
    _get(client, ROOT)
    state.ui_config.quest_player_enabled = False
    unavailable = _get(client, CHOICES)
    assert unavailable == {"dataset_id": "eldenring", "build_id": "detail", "items": [],
                           "id": "quest-choices", "availability": "no_data",
                           "total": 0, "article_total": 0, "relation_total": 0}
    assert [row["availability"] for row in _get(client, ROOT)["items"]] == ["available", "no_data"]
    state.ui_config.quest_player_enabled = True
    state.catalog_service.repository.manifest["options"].pop("entry_content")
    assert [row["availability"] for row in _get(client, ROOT)["items"]] == ["no_data", "available"]
    assert _get(client, OFFERS)["items"] == [] and calls == {"offers": 1, "choices": 2}
    state.search_service.quest_enabled = False
    _get(client, ROOT, 404)


def test_revoked_local_use_suppresses_already_cached_offers(local):
    client, state, calls = local
    assert _get(client, OFFERS)["availability"] == "available"
    content = state.catalog_service.repository.manifest["options"]["entry_content"]
    content["uses"] = ["index"]
    assert _get(client, ROOT)["items"][0]["availability"] == "no_data"
    assert _get(client, OFFERS)["items"] == [] and calls["offers"] == 1
    content["uses"] = ["local"]
    assert _get(client, OFFERS)["availability"] == "available" and calls["offers"] == 2


def test_readers_do_not_accept_foreign_datasets_or_unknown_topic_keys(local):
    _client, state, calls = local
    reader = topics.TopicReader()
    catalog = state.catalog_service
    access = {"wiki_topics": True, "map_routes": True, "quest_rewards": True}
    with pytest.raises(topics.TopicUnavailable):
        reader.read(catalog, catalog.repository, dataset_id="other", access=access, topic=None)
    with pytest.raises(topics.TopicUnavailable):
        reader.read(catalog, catalog.repository, dataset_id="eldenring", access=access, topic="other")
    with pytest.raises(topics.TopicUnavailable):
        reader.read(catalog, catalog.repository, dataset_id="eldenring", access={}, topic="remembrances")
    assert not calls


@pytest.mark.parametrize("path", [ROOT, OFFERS, CHOICES, COLLECTIONS, ACQUISITIONS])
def test_private_and_same_build_only_including_errors(local, monkeypatch, path):
    client, state, calls = local
    if path == ACQUISITIONS:
        _bind_acquisitions(state)
    _get(client, path)
    warm = calls.copy()
    _get(client, path + "?dataset_id=eldenring", 422)
    for headers in ({"Forwarded": "for=localhost"}, {"X-Forwarded-Host": "localhost"},
                    {"Origin": "https://example.invalid"}, {"Host": "example.invalid"}, {"Sec-Fetch-Site": "cross-site"}):
        _get(client, path, 404, headers=headers)
    monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
    _get(client, path, 404)
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL")
    with TestClient(client.app, base_url="http://127.0.0.1", client=("192.0.2.1", 4000)) as remote:
        _get(remote, path, 404)
    detail = state.catalog_service.repository
    for obj, key, value in (
        (state, "dataset_id", "convergence"), (state.search_service, "serving_dataset_id", "the-hollow-throne"),
        (state.search_service.repository, "public_only", True), (detail, "is_mod_guide", True),
        (detail, "verified_database_identity", None), (state.catalog_service, "build_id", "wrong"),
        (state, "local_entry_pins", {}),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(obj, key, value)
            _get(client, path, 404)
    for obj, key, value in (
        (detail.manifest, "database_sha256", "c" * 64), (detail.manifest["rag_baseline"], "build_id", "stale"),
        (detail.manifest, "overlay_base", {}), (detail.manifest["options"], "detail_game_version", "stale"),
    ):
        with monkeypatch.context() as patch:
            patch.setitem(obj, key, value)
            _get(client, path, 404)
    state.detail_diagnostics["status"] = "unavailable"
    _get(client, path, 503)
    assert calls == warm


def test_empty_failed_and_recovered_projections_are_distinct(local, monkeypatch):
    client, _, _ = local

    def broken(*_args):
        raise sqlite3.OperationalError("private path")

    with monkeypatch.context() as patch:
        patch.setattr(topics, "read_remembrances", broken)
        patch.setattr(topics, "read_quest_choices", lambda *args: ())
        assert [row["availability"] for row in _get(client, ROOT)["items"]] == ["no_data", "empty"]
        _get(client, OFFERS, 503)
        assert _get(client, CHOICES)["availability"] == "empty"
    assert _get(client, OFFERS)["availability"] == "available"


def test_do_not_publish_when_snapshot_changes_during_read(local, monkeypatch):
    client, _, _ = local

    def changed(catalog, repo):
        repo.verified_database_identity = (0, 0, 0)
        return (_material(3),)

    with monkeypatch.context() as patch:
        patch.setattr(topics, "read_remembrances", changed)
        _get(client, ROOT, 503)
    assert _get(client, OFFERS)["total"] == 2


def test_collections_keep_editorial_order_and_exact_dataclass_fields_outside_the_topic_index(local):
    client, state, calls = local
    state.catalog_service.article_names = {"er:weapon:1": "private name"}
    result = _get(client, COLLECTIONS)
    assert result == {
        "dataset_id": "eldenring", "build_id": "detail",
        "items": json.loads(json.dumps([asdict(BOOK), asdict(OTHER)])),
    }
    assert result["items"][1]["target"] == 0
    assert not calls
    assert [row["id"] for row in _get(client, ROOT)["items"]] == ["remembrances", "quest-choices"]
    schema = client.app.openapi()["components"]["schemas"]
    assert set(schema["Collection"]["properties"]) == set(asdict(BOOK))
    assert set(schema["Chapter"]["properties"]) == set(asdict(PART))


def test_article_backlinks_only_read_their_own_collections(local):
    client, _, calls = local
    first = PART.entries[0]
    result = _get(client, COLLECTIONS, params={"article": first})
    assert result["items"] == [json.loads(json.dumps(asdict(BOOK)))]
    assert _get(client, COLLECTIONS, params={"article": "er:weapon:999"})["items"] == []
    for path in (ROOT, OFFERS, CHOICES, ACQUISITIONS):
        _get(client, path, 422, params={"article": first})
    for params in ({"article": "../bad"}, {"article": "er:weapon:1", "extra": ""},
                   [("article", first), ("article", first)]):
        _get(client, COLLECTIONS, 422, params=params)
    assert not calls


@pytest.mark.parametrize("invalid", [
    None, {"title": "private"}, replace(BOOK, slug="../private"), replace(BOOK, title=" "),
    replace(BOOK, slug="2-invalid"), replace(BOOK, slug="a" * 73), replace(BOOK, title="🪐" * 193),
    replace(BOOK, title_en=""), replace(BOOK, lead=""), replace(BOOK, lead_en="token=private"),
    replace(BOOK, target=True), replace(BOOK, target=-1), replace(BOOK, target=3),
    replace(BOOK, chapters=()), replace(BOOK, chapters=(None,)),
    *[replace(BOOK, chapters=(part,)) for part in (
        replace(PART, label=""), replace(PART, label_en=""), replace(PART, blurb=" "),
        replace(PART, blurb_en=""), replace(PART, entries=()),
        replace(PART, blurb="🪐" * 192 + "."), replace(PART, entries=(*PART.entries, PART.entries[0])),
        replace(PART, entries=("er:weapon:missing",)), replace(PART, entries=(None,)),
        replace(PART, entries=("er:weapon:1?token=private",)), replace(PART, entries=("demo:goods:1",)),
    )],
    replace(BOOK, chapters=(replace(PART, entries=("er:weapon:1", "er:weapon:1")),)),
    replace(BOOK, chapters=(PART, PART)), replace(OTHER, chapters=(PART, PART)),
])
def test_rejects_incomplete_or_unsafe_cards_individually(local, monkeypatch, invalid):
    client, _, _ = local
    monkeypatch.setattr(topic_collections, "_editorial_order", lambda: (invalid, OTHER))
    assert _get(client, COLLECTIONS)["items"] == [json.loads(json.dumps(asdict(OTHER)))]


def test_post_read_visibility_removal_and_alias_do_not_leave_partial_or_redirected_groups(local):
    client, state, calls = local
    catalog = state.catalog_service
    assert len(_get(client, COLLECTIONS)["items"]) == 2
    del catalog.member_ids["er:weapon:2"]
    assert [row["slug"] for row in _get(client, COLLECTIONS)["items"]] == [OTHER.slug]
    catalog.member_ids["er:weapon:2"] = ("er:weapon:2",)
    catalog.article_for_member = lambda eid: "er:weapon:1" if eid == "er:weapon:2" else None
    assert _get(client, COLLECTIONS)["items"] == []
    catalog.article_for_member = lambda eid: eid
    assert len(_get(client, COLLECTIONS)["items"]) == 2 and not calls


def test_acquisition_batch_keeps_chapter_then_detail_order_and_never_fills_no_data(local, monkeypatch):
    client, state, calls = local
    raw, _, reads = _bind_acquisitions(state)
    first, second = PART.entries
    card = replace(BOOK, chapters=tuple(replace(PART, entries=(eid,)) for eid in (second, first)))
    monkeypatch.setattr(topic_collections, "_editorial_order", lambda: (card, OTHER))
    result = _get(client, ACQUISITIONS)
    assert result == {
        "dataset_id": "eldenring", "build_id": "detail", "slug": BOOK.slug,
        "items": [{"entity_id": second, "records": []}, {"entity_id": first, "records": [
            {"acquisition_id": raw[first][i]["acquisition_id"], "acquisition_type": "pickup",
             "region": "North", "region_zh": "北方" if i else None} for i in (2, 0)
        ]}],
    }
    assert reads == [EntryDetailRequest(entity_id=eid, include=("acquisition",)) for eid in (second, first)]
    assert not calls


def test_acquisition_batch_requires_a_visible_target_and_map_permissions_before_lookup(local):
    client, state, _ = local
    _, _, reads = _bind_acquisitions(state)
    for slug in ("unlisted", "er:weapon:1", BOOK.slug.upper(), "a" * 73, OTHER.slug):
        _get(client, f"{COLLECTIONS}/{slug}/acquisitions", 404)
    _get(client, ACQUISITIONS + "?entity_id=er:weapon:2", 422)
    _get(client, ACQUISITIONS, 404, headers={"CF-Connecting-IP": "127.0.0.1"})
    state.detail_enabled = False
    _get(client, ACQUISITIONS, 404)
    state.detail_enabled = True
    catalog = state.catalog_service
    catalog.member_ids[PART.entries[0]] = ()
    _get(client, ACQUISITIONS, 404)
    catalog.member_ids[PART.entries[0]] = PART.entries[:1]
    content = catalog.repository.manifest["options"].pop("entry_content")
    assert _get(client, COLLECTIONS)["items"]
    _get(client, ACQUISITIONS, 404)
    catalog.repository.manifest["options"]["entry_content"] = {**content, "revoked": True}
    _get(client, ACQUISITIONS, 503)
    assert not reads


@pytest.mark.parametrize("issue", [
    "duplicate", "foreign", "wrong_method", "invalid_id", "unlinked", "private_region", "oversized", "empty_data",
    "withdrawn", "excluded", "wrong_row_owner", "wrong_row_build", "unavailable_proof", "raw_duplicate",
])
def test_acquisition_batch_rejects_unlinked_or_unapproved_rows(local, issue):
    client, state, _ = local
    raw, sections, _ = _bind_acquisitions(state)
    first, second = PART.entries
    repo = state.catalog_service.repository
    records = sections[first]["data"]["records"]
    row = records[0]
    proof = raw[first][2]
    if issue == "duplicate":
        records.append(row)
    elif issue == "foreign":
        row["acquisition_id"] = proof["acquisition_id"] = "er-ap:3:" + second
    elif issue == "wrong_method":
        row["acquisition_type"] = "chest"
    elif issue == "invalid_id":
        row["acquisition_id"] = proof["acquisition_id"] = "x" * 193 + ":" + first
    elif issue == "unlinked":
        row["acquisition_id"] = "er-ap:4:" + first
    elif issue == "private_region":
        row["region"] = "token=private"
    elif issue == "oversized":
        row["region_zh"] = "🪐" * 193
    elif issue == "empty_data":
        records.clear()
    elif issue == "withdrawn":
        proof["source_refs"][0]["withdrawn"] = True
    elif issue == "excluded":
        repo.excluded_acquisition_ids = {row["acquisition_id"]}
    elif issue == "wrong_row_owner":
        proof["entity_id"] = second
    elif issue == "wrong_row_build":
        proof["build_id"] = "private"
    elif issue == "unavailable_proof":
        raw.pop(second)
    elif issue == "raw_duplicate":
        raw[first].append(proof)
    _get(client, ACQUISITIONS, 503)


@pytest.mark.parametrize("issue", [
    "missing_section", "wrong_section", "wrong_entity", "wrong_build", "wrong_profile", "missing_detail",
    "interrupted", "snapshot", "article_removed", "changed_catalog", "changed_pin", "disabled", "revoked",
])
def test_acquisition_batch_never_masks_a_failed_read_as_empty_and_recovers(local, monkeypatch, issue):
    client, state, _ = local
    _bind_acquisitions(state)
    baseline = _get(client, ACQUISITIONS)
    first = PART.entries[0]
    repo = state.catalog_service.repository
    lookup = state.knowledge_facade.get_entry_detail

    def interrupted(request):
        detail = lookup(request)
        if request.entity_id == first:
            return detail
        if issue == "interrupted":
            raise sqlite3.OperationalError("private")
        if issue == "snapshot":
            patch.setattr(repo, "verified_database_identity", (2, 3, 4))
        elif issue == "article_removed":
            patch.setitem(state.catalog_service.member_ids, first, ())
        elif issue == "changed_catalog":
            patch.setattr(state, "catalog_service", SimpleNamespace(**vars(state.catalog_service)))
        elif issue == "changed_pin":
            patch.setattr(state, "local_entry_pins", {})
        elif issue == "disabled":
            patch.setattr(state, "detail_enabled", False)
        elif issue == "revoked":
            patch.setitem(repo.manifest["options"]["entry_content"], "revoked", True)
        overrides = {
            "wrong_entity": {"entry": detail.entry.model_copy(update={"entity_id": first})},
            "wrong_build": {"build_id": "private"}, "wrong_profile": {"profile": "private"},
            "missing_section": {"sections": ()},
            "wrong_section": {"sections": (detail.sections[0].model_copy(update={"kind": "overview"}),)},
        }
        return detail.model_copy(update=overrides.get(issue, {}))

    with monkeypatch.context() as patch:
        if issue == "missing_detail":
            patch.setattr(state, "knowledge_facade", None)
        else:
            patch.setattr(state.knowledge_facade, "get_entry_detail", interrupted)
        _get(client, ACQUISITIONS, 503)
    assert _get(client, ACQUISITIONS) == baseline


def test_collection_limits_match_the_reader_and_cross_card_reuse_is_allowed(local, monkeypatch):
    client, state, _ = local
    long_id = "er:skill:" + "1" * 183
    state.catalog_service.member_ids.update({long_id: (long_id,), long_id + "1": (long_id + "1",)})
    boundary = replace(BOOK, slug="a" * 72, lead="🪐" * 192,
                       chapters=(replace(PART, entries=(long_id, PART.entries[0])),))
    oversized = replace(BOOK, slug="oversized", chapters=(replace(PART, entries=(long_id + "1", PART.entries[1])),))
    monkeypatch.setattr(topic_collections, "_editorial_order", lambda: (BOOK, oversized, boundary, BOOK))
    assert [row["slug"] for row in _get(client, COLLECTIONS)["items"]] == [BOOK.slug, boundary.slug]


@pytest.mark.parametrize("path", [ROOT, OFFERS, CHOICES, COLLECTIONS])
@pytest.mark.parametrize("layer", ["search_service", "detail_projection_service"])
def test_topic_reads_recheck_both_manifests_after_loading_and_recover(local, monkeypatch, path, layer):
    client, state, _ = local
    expected = _get(client, path)
    manifest = getattr(state, layer).repository.manifest
    original = topics.TopicReader.read

    def withdraw(*args, **kwargs):
        value = original(*args, **kwargs)
        manifest["revoked"] = True
        return value

    with monkeypatch.context() as patch:
        patch.setattr(topics.TopicReader, "read", withdraw)
        _get(client, path, 503)
    assert manifest.pop("revoked") is True
    assert _get(client, path) == expected
    with monkeypatch.context() as patch:
        patch.setitem(manifest, "withdrawn", True)
        _get(client, path, 503)
        _get(client, path, 404, headers={"Forwarded": "for=localhost"})
    assert _get(client, path) == expected


def test_collections_use_a_private_error_when_catalogue_fails_or_snapshot_changes(local, monkeypatch):
    client, state, _ = local
    _get(client, COLLECTIONS, 404, headers={"CF-Connecting-IP": "127.0.0.1"})
    repo = state.catalog_service.repository
    with monkeypatch.context() as patch:
        patch.setitem(repo.manifest["options"], "withdrawn", True)
        _get(client, COLLECTIONS, 503)

    def broken(_eid):
        raise sqlite3.OperationalError("private path")

    def changed(eid):
        repo.verified_database_identity = (0, 0, 1)
        return eid

    for lookup in (broken, changed):
        with monkeypatch.context() as patch:
            patch.setattr(state.catalog_service, "article_for_member", lookup)
            _get(client, COLLECTIONS, 503)
    assert len(_get(client, COLLECTIONS)["items"]) == 2

"""Synthetic pinned mounts, with only the columns read by article mentions."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.application.reading_mentions import ReadingMentionsReader
from elden_rag.config import Profile
from elden_rag.interfaces.api import create_app


pytestmark = pytest.mark.synthetic_contract
FIRST, SECOND, THIRD = "er:goods:1", "er:goods:2", "er:goods:3"
TARGET, GUIDE, MEMBER = "er:place:4", "er:goods:5", "er:goods:6"
HIDDEN, NO_BODY, SKILL = "er:goods:7", "er:goods:8", "er:skill:9"
PATH = "/v1/entries/{}/mentions"


def _chunk(db, *, owner=FIRST, text="Cloud Key Ashes\n\n🌙 The mOOn LAKE.", source=1,
           method="explicit_entry_owner", build="detail", key="chunk", linked=None, evidence="e1"):
    db.execute("INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?)", (
        build, key, "en", "item_description", text,
        json.dumps([{"table": "GoodsCaption.fmg", "record_ids": [str(source)]}]),
        json.dumps([owner] if linked is None else linked), evidence,
    ))
    db.execute("INSERT INTO chunk_entities VALUES (?,?,?,?)", (build, key, owner, method))


@pytest.fixture
def mounted(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("ELDEN_RAG_DATASETS_CONFIG", raising=False)
    app = create_app(facade=KnowledgeFacade(), detail_enabled=True, mcp_enabled=False)
    state = app.state
    state.dataset_id = "eldenring"
    state.detail_diagnostics = {"status": "ready"}
    spec = {"detail": ["detail", "a" * 64], "rag": ["search", "b" * 64]}
    state.local_entry_pins = {ds: spec for ds in ("eldenring", "convergence", "the-hollow-throne")}
    state.local_entry_pins["baseline"] = {"detail": ["b1", "c" * 64], "rag": ["b2", "d" * 64]}
    for layer, name in (("detail", "detail_projection_service"), ("rag", "search_service")):
        build, digest = spec[layer]
        repo = SimpleNamespace(build_id=build, manifest={"database_sha256": digest}, public_only=False,
                               is_mod_guide=False, verified_database_identity=(1, 2, 3, 4))
        setattr(state, name, SimpleNamespace(
            repository=repo, profile=Profile.LOCAL_FULL, serving_dataset_id=state.dataset_id,
        ))
    repo = state.detail_projection_service.repository
    repo.manifest["rag_baseline"] = {"build_id": "search", "database_sha256": "b" * 64}
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.executescript("""
        CREATE TABLE acquisitions(build_id,entity_id,acquisition_type,requirements_json);
        CREATE TABLE chunk_entities(build_id,chunk_id,entity_id,method);
        CREATE TABLE chunks(build_id,chunk_id,language,content_type,text,sources_json,entity_ids_json,evidence_id);
    """)
    db.execute("INSERT INTO acquisitions VALUES (?,?,?,?)", (
        "detail", FIRST, "author_guide", json.dumps([{"summary_zh": "寻访晴空石"}]),
    ))
    repo._ro_conn = lambda: db
    catalog = state.catalog_service = object.__new__(CatalogService)
    catalog.build_id, catalog.repository = repo.build_id, repo
    catalog.article_names = {
        FIRST: "浮云钥匙", SECOND: "归乡地图", THIRD: "山顶之花", TARGET: "月光湖",
        GUIDE: "晴空石", HIDDEN: "未开放藏品", NO_BODY: "静谧之花", SKILL: "巡游星火",
    }
    catalog.article_names_en = {FIRST: "Cloud Key", TARGET: "Moon Lake", GUIDE: "Blue Stone"}
    catalog._all_entity_ids = frozenset(catalog.article_names) - {HIDDEN}
    catalog._canonical_by_member = {**{eid: eid for eid in catalog.article_names}, MEMBER: FIRST}
    catalog.member_ids = {eid: (eid,) for eid in catalog.article_names}
    catalog.member_ids[FIRST] = (FIRST, MEMBER)
    repo.article_member_ids = catalog.member_ids.__getitem__
    types = {TARGET: "location", SKILL: "skill"}
    catalog._sorted_rows = tuple(
        {"id": eid, "name": title, "type": types.get(eid, "item")}
        for eid, title in catalog.article_names.items()
    )
    descriptions = {
        FIRST: "  寻访晴空石\n🌙月光湖和月光湖；浮云钥匙、未开放藏品。额外文字不应返回。 ",
        SECOND: "前往月光湖。", THIRD: "再到月光湖。", SKILL: "月光湖", MEMBER: "晴空石",
        HIDDEN: "月光湖", GUIDE: r"X:\private\月光湖",
    }
    repo.rows = [
        {"entity_id": key, "entity_type": types.get(key, "item"), "subcategory": "other",
         "description": descriptions.get(key), "aliases": ["未经审核的别名"]}
        for key in catalog._canonical_by_member
    ]
    repo.reads = 0

    def rows():
        repo.reads += 1
        yield from repo.rows

    repo.iter_catalog_entities = rows
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 44000)) as client:
        yield client, state, repo, db
    db.close()


def _get(client, article=FIRST, **params):
    return client.get(PATH.format(article), params=params)


def test_bilingual_display_offsets_and_reverse_page_include_only_visible_main_articles(mounted):
    client, _, repo, db = mounted
    _chunk(db)
    response = _get(client)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json() == {
        "dataset_id": "eldenring", "entity_id": FIRST, "build_id": "detail", "availability": "available",
        "outgoing": [
            {"id": TARGET, "text": "月光湖", "language": "zh", "start": 2},
            {"id": TARGET, "text": "mOOn LAKE", "language": "en", "start": 7},
        ],
        "incoming": {"total": 0, "items": [], "next_cursor": None},
    }
    page = _get(client, TARGET, limit=2).json()["incoming"]
    assert page["total"] == 3
    assert page["items"] == [
        {"id": FIRST, "entity_type": "item", "name": "浮云钥匙", "name_en": "Cloud Key"},
        {"id": SECOND, "entity_type": "item", "name": "归乡地图", "name_en": None},
    ]
    final = _get(client, TARGET, limit=2, cursor=page["next_cursor"]).json()["incoming"]
    assert final == {"total": 3, "items": [
        {"id": THIRD, "entity_type": "item", "name": "山顶之花", "name_en": None},
    ], "next_cursor": None}
    assert _get(client, GUIDE).json()["availability"] == "empty"
    assert _get(client, MEMBER).json()["availability"] == "no_data"
    assert _get(client, HIDDEN).status_code == 404
    assert repo.reads == 1


@pytest.mark.parametrize("case", [
    "multiple", "indirect", "other_owner", "other_build", "unlinked", "no_evidence", "truncated", "non_english",
])
def test_english_text_must_be_unambiguous_linked_owned_and_in_this_detail(mounted, case):
    client, _, _, db = mounted
    _chunk(db, **{
        "indirect": {"method": "exact_name"}, "other_owner": {"source": 2},
        "other_build": {"build": "stale"}, "unlinked": {"linked": [SECOND]},
        "no_evidence": {"evidence": None}, "non_english": {"text": "前往 Moon Lake"},
    }.get(case, {}))
    if case == "multiple":
        _chunk(db, key="second", evidence="e2", text="Blue Stone.")
    if case == "truncated":
        db.executemany("INSERT INTO chunk_entities VALUES ('detail',?,?,'exact_name')",
                       [(str(index), FIRST) for index in range(100)])
    assert [link["language"] for link in _get(client).json()["outgoing"]] == ["zh"]


def test_english_equipment_nouns_need_a_second_literal_but_named_places_do_not(mounted):
    client, state, repo, db = mounted
    state.catalog_service.article_names_en.update({GUIDE: "Gauntlets", TARGET: "Moonlake"})
    _chunk(db, text="Gauntlets found near Moonlake.")
    next(row for row in repo.rows if row["entity_id"] == SECOND)["description"] = "山里有晴空石。"
    _chunk(db, owner=SECOND, key="two", evidence="e2", source=2, text="Gauntlets found near Moonlake.",
           method="reviewed_document_anchor")
    assert [m["text"] for m in _get(client).json()["outgoing"]] == ["月光湖", "Moonlake"]
    assert [m["text"] for m in _get(client, SECOND).json()["outgoing"]] == ["晴空石", "Gauntlets", "Moonlake"]


def test_rejected_cold_request_does_not_scan_and_permissions_are_rechecked(mounted):
    client, _, repo, _ = mounted
    rejected = client.get(PATH.format(FIRST), headers={"origin": "https://other.invalid"})
    assert rejected.json()["availability"] == "no_data" and repo.reads == 0
    assert _get(client, MEMBER).json()["availability"] == "no_data" and repo.reads == 0
    assert _get(client).json()["availability"] == "available" and repo.reads == 1


def test_only_linkable_displayed_literals_get_backlinks(mounted):
    client, state, repo, _ = mounted
    catalog = state.catalog_service
    names = {f"er:goods:{i}": f"幻光晶石【{i}】" for i in range(100, 140)}
    catalog.article_names.update(names)
    catalog._canonical_by_member.update({eid: eid for eid in names})
    catalog._all_entity_ids |= frozenset(names)
    catalog.member_ids.update({eid: (eid,) for eid in names})
    catalog._sorted_rows += tuple({"id": eid, "type": "item", "name": label} for eid, label in names.items())
    repo.rows.extend({"entity_id": eid, "entity_type": "item", "subcategory": "other"} for eid in names)
    next(row for row in repo.rows if row["entity_id"] == FIRST)["description"] = "、".join(names.values())
    links = _get(client).json()["outgoing"]
    assert [link["id"] for link in links] == list(names)[:32]
    assert _get(client, "er:goods:131").json()["incoming"]["total"] == 1
    assert _get(client, "er:goods:132").json()["incoming"]["total"] == 0


def test_detail_eligibility_is_checked_on_both_sides_and_again_on_visibility_change(mounted):
    client, state, repo, db = mounted
    _chunk(db, owner=NO_BODY, source=8)
    catalog = state.catalog_service
    next(row for row in repo.rows if row["entity_id"] == THIRD)["display_allowed"] = False
    next(row for row in catalog._sorted_rows if row["id"] == SECOND)["withdrawn"] = True
    assert _get(client, TARGET).json()["incoming"]["total"] == 1
    assert _get(client, THIRD).json()["availability"] == "no_data"
    catalog._all_entity_ids -= {TARGET}
    assert _get(client).json()["outgoing"] == []
    assert _get(client, TARGET).status_code == 404
    assert repo.reads == 2


def test_cached_results_recheck_both_directions_of_live_catalog_membership(mounted):
    client, state, repo, _ = mounted
    catalog = state.catalog_service
    assert _get(client, TARGET).json()["incoming"]["total"] == 3
    catalog.member_ids.pop(THIRD)
    assert _get(client, TARGET).json()["incoming"]["total"] == 2
    catalog.member_ids[TARGET] = ()
    assert _get(client).json()["outgoing"] == []
    assert _get(client, TARGET).json()["availability"] == "no_data"
    assert repo.reads == 1


@pytest.mark.parametrize("case", ["forwarded", "remote", "guide", "public", "wrong_pin", "closed",
                                  "rag_baseline", "unverified", "mismatched_catalog", "wrong_dataset"])
def test_unauthorised_read_never_uses_or_populates_the_index(mounted, monkeypatch, case):
    client, state, repo, _ = mounted
    assert _get(client).json()["outgoing"]
    if case == "public":
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
    elif case == "wrong_pin":
        repo.manifest["database_sha256"] = "f" * 64
    elif case == "guide":
        repo.is_mod_guide = True
    elif case == "closed":
        repo._closed = True
    elif case == "wrong_dataset":
        state.dataset_id = "elsewhere"
    elif case == "unverified":
        repo.verified_database_identity = None
    elif case == "mismatched_catalog":
        state.catalog_service.repository = object()
    elif case == "rag_baseline":
        repo.manifest["rag_baseline"]["build_id"] = "stale"
    if case == "remote":
        other = TestClient(client.app, base_url="http://localhost", client=("192.0.2.1", 1234))
        result = _get(other)
    else:
        headers = {"X-Forwarded-For": "127.0.0.1"} if case == "forwarded" else {}
        result = client.get(PATH.format(FIRST), headers=headers)
    assert result.status_code == 200
    assert result.json()["availability"] == "no_data"
    assert not result.json()["outgoing"] and not result.json()["incoming"]["total"]
    assert repo.reads == 1


def test_cursor_is_scoped_to_entry_mount_and_build_and_overlay_requires_two_pins(mounted):
    client, state, repo, _ = mounted
    token = _get(client, TARGET, limit=1).json()["incoming"]["next_cursor"]
    assert _get(client, FIRST, cursor=token).status_code == 409
    for params in ({"cursor": "bad"}, {"cursor": ""}, {"limit": 0}, {"limit": 101}):
        assert _get(client, TARGET, **params).status_code == 422
    for ds in ("convergence", "the-hollow-throne"):
        state.dataset_id = ds
        state.detail_projection_service.serving_dataset_id = state.search_service.serving_dataset_id = ds
        if ds == "the-hollow-throne":
            assert _get(client).json()["availability"] == "no_data"
            for key, service in (("rag", state.search_service), ("detail", state.detail_projection_service)):
                version, sha = state.local_entry_pins["baseline"][key]
                service.repository.manifest["overlay_base"] = {"build_id": version, "database_sha256": sha}
        assert _get(client, TARGET, cursor=token).status_code == 409
        token = _get(client, TARGET, limit=1).json()["incoming"]["next_cursor"]
    repo.manifest["database_sha256"] = state.local_entry_pins["the-hollow-throne"]["detail"][1] = "f" * 64
    assert _get(client, TARGET, cursor=token).status_code == 409
    repo.manifest["overlay_base"]["build_id"] = "stale"
    assert _get(client).json()["availability"] == "no_data"


def test_unavailable_projection_fails_closed_and_index_retry_is_possible(mounted):
    client, state, repo, _ = mounted
    state.detail_diagnostics["status"] = "unavailable"
    assert _get(client).status_code == 503
    state.detail_diagnostics["status"] = "ready"
    old = repo.iter_catalog_entities

    def broken():
        raise sqlite3.OperationalError("sensitive local material")

    repo.iter_catalog_entities = broken
    failure = _get(client)
    assert failure.status_code == 503 and "sensitive" not in failure.text
    repo.iter_catalog_entities = old
    assert _get(client).json()["outgoing"]


def test_concurrent_first_reads_build_once_and_a_replaced_mount_gets_fresh_prose(mounted):
    _, state, repo, _ = mounted
    reader = ReadingMentionsReader()

    def read(repository):
        return reader.read(state.catalog_service, repository, dataset_id="eldenring", entity_id=FIRST,
                           limit=20, cursor=None, permitted=True)

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(result.outgoing for result in pool.map(read, [repo] * 8))
    assert repo.reads == 1
    replacement = SimpleNamespace(**vars(repo))
    replacement.iter_catalog_entities = lambda: ({**row, "description": None} for row in repo.rows)
    state.catalog_service.repository = replacement
    assert read(replacement).availability == "empty"

"""Contract for local-only item and mechanic navigation."""
from __future__ import annotations

from contextlib import ExitStack, closing
from copy import deepcopy
from dataclasses import replace
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.application import mechanic_links as links
from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.application.search_service import SearchService
from elden_rag.config import Profile
from elden_rag.domain.entry_detail import EntryDetailRequest
from elden_rag.interfaces.seo_urls import PublicCatalog
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.overlay import file_identity


ITEM, RULE = "er:goods:900001", "er:mechanic:test-rule"
RAG, DETAIL = ("synthetic-search", "1" * 64), ("synthetic-detail", "2" * 64)
REVIEWED_PAIRS = (
    ("er:goods:2010000", "material", "er:mechanic:vanilla-scadutree-blessing"),
    ("er:goods:2010100", "material", "er:mechanic:vanilla-revered-spirit-ash"),
    ("er:goods:8185", "consumable", "er:mechanic:vanilla-remembrance-and-reinforcement"),
    ("er:goods:8500", "item", "er:mechanic:vanilla-crafting-and-containers"),
    ("er:goods:8158", "item", "er:mechanic:vanilla-spirit-summoning"),
    ("er:goods:190", "consumable", "er:mechanic:vanilla-great-runes"),
)


def _service(pin):
    build, digest = pin
    path = Path(__file__)
    repo = SimpleNamespace(
        build_id=build, database_path=path, verified_database_identity=file_identity(path),
        public_only=False, is_mod_guide=False,
        manifest={"active_build_id": build, "database_sha256": digest, "manifest_sha256": "3" * 64},
    )
    return SimpleNamespace(repository=repo, profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring")


def _state(catalog, search, detail, facade):
    return SimpleNamespace(
        dataset_id="eldenring", catalog_service=catalog, search_service=search,
        detail_projection_service=detail, knowledge_facade=facade, detail_enabled=True,
        detail_diagnostics={"status": "ready", "build_id": catalog.build_id},
        public_catalogs=(PublicCatalog("eldenring", release="1.17.1"),), dataset_publications={},
    )


@pytest.fixture
def sample(monkeypatch):
    monkeypatch.setattr(links, "_RAG", RAG)
    monkeypatch.setattr(links, "_DETAIL", DETAIL)
    search, detail = _service(RAG), _service(DETAIL)
    repo = detail.repository
    repo.manifest.update(options={"detail_game_version": "1.17.1"},
                         rag_baseline={"build_id": RAG[0], "database_sha256": RAG[1]})
    ref = {
        "source_id": "vanilla:TutorialBody:900001", "kind": "fact", "game_version": "1.17.1", "revision": "1.17.1",
        "license": "专有游戏与 Mod 内容（本地只读声明）", "usage_restrictions": "local-full", "url": "local://fixture",
    }
    rows = {}
    docs = {}
    for eid, kind, zh, en in ((ITEM, "item", "测试石", "Test Stone"), (RULE, "mechanic", "测试规则", "Test Rule")):
        row = rows[eid] = {
            "entity_id": eid, "entity_type": kind, "subcategory": "fixture", "game_id": None,
            "name_zh": zh, "name_en": en, "is_dlc": 0, "verification_status": "fixture",
            "source_refs": [{**ref, "dataset": "eldenring"}], "build_id": DETAIL[0],
        }
        docs[eid] = {
            "schema_version": "entry-detail-v1", "build_id": DETAIL[0], "status": "found",
            "data_version": "sha256:" + repo.manifest["manifest_sha256"], "profile": "local-full",
            "entry": {**{k: row[k] for k in links._IDENTITY}, "availability": "available", "subcategory": "fixture",
                      "detail_kind": kind, "description": "PRIVATE-TEXT", "aliases": ["PRIVATE-ALIAS"]},
            "sections": [],
        }
    rows[ITEM]["source_refs"] = [{"source_id": "local_game_zh_text:PRIVATE-SOURCE"}]
    rows[RULE]["source_refs"][0].update(
        path=ref["url"], file=ref["url"], table="game_text", record_ids=[], repository_url=None,
    )
    docs[ITEM]["sections"] = [{"kind": "overview", "availability": "restricted_by_profile", "data": None}]
    summary = "用测试石开启测试选单。"
    rows[RULE]["description"] = docs[RULE]["entry"]["description"] = summary
    for kind, data in (
        ("overview", {"description": summary}),
        ("mechanic", {"summary": summary, "dataset_id": "eldenring", "mode": "standard", "evidence_level": "game_text",
                      "rules": [{"title": "打开", "description": "开启选单须持有测试石。"}]}),
    ):
        docs[RULE]["sections"].append({
            "kind": kind, "availability": "available", "data": data, "source_refs": [ref.copy()],
            "context": {"game_version": "1.17.1", "context": "shared"},
        })
    digest = links._witness(docs[RULE], rows[ITEM], rows[RULE])
    assert digest
    pair = links._Pair(ITEM, RULE, digest)
    monkeypatch.setattr(links, "_BY_ID", dict.fromkeys((ITEM, RULE), pair))
    repo.get_entities_many = Mock(return_value=rows)
    catalog = SimpleNamespace(
        build_id=DETAIL[0], repository=repo, member_ids={i: (i,) for i in rows}, article_for_member=lambda i: i,
        article_names={i: row["name_zh"] for i, row in rows.items()},
        article_names_en={i: row["name_en"] for i, row in rows.items()},
    )
    result = SimpleNamespace(model_dump=lambda *, mode: deepcopy(docs[RULE]))
    state = _state(catalog, search, detail, SimpleNamespace(get_entry_detail=Mock(return_value=result)))
    return state, docs, rows


@pytest.mark.synthetic_contract
class TestMechanicLinks:
    def test_reviewed_pairs_are_indexed_in_both_directions(self):
        assert links.MECHANIC_LINK_IDS == {eid for item, _, rule in REVIEWED_PAIRS for eid in (item, rule)}
        for item, _, rule in REVIEWED_PAIRS:
            pair = links._BY_ID[item]
            assert (pair.item, pair.mechanic) == (item, rule)
            assert links._BY_ID[rule] is pair

    def test_only_explicit_local_access_can_read_either_side(self, sample, monkeypatch):
        state, docs, _ = sample
        snapshot = Mock(side_effect=AssertionError("denied requests must not touch the snapshot"))
        monkeypatch.setattr(links, "_snapshot", snapshot)
        for eid in (ITEM, RULE):
            assert links.mechanic_links(state, docs[eid], requested_id=eid) == ()
            for access in (False, None, 1, "true", "local-full"):
                assert links.mechanic_links(state, docs[eid], requested_id=eid, local_access=access) == ()
        snapshot.assert_not_called()
        state.catalog_service.repository.get_entities_many.assert_not_called()
        state.knowledge_facade.get_entry_detail.assert_not_called()

    def test_navigation_is_symmetric_and_never_serializes_proof_or_item_text(self, sample):
        state, docs, _ = sample
        before = deepcopy(docs)
        lookup = state.knowledge_facade.get_entry_detail
        batch = state.catalog_service.repository.get_entities_many
        assert links.mechanic_links(state, docs[ITEM], requested_id=ITEM, local_access=True) == ({
            "entity_id": RULE, "entity_type": "mechanic", "name_zh": "测试规则",
            "name_en": "Test Rule", "rule_language": "zh",
        },)
        lookup.assert_called_once_with(EntryDetailRequest(entity_id=RULE, include=("overview", "mechanic")))
        batch.assert_called_once_with((ITEM, RULE))
        batch.reset_mock()
        assert links.mechanic_links(state, docs[RULE], local_access=True) == ({
            "entity_id": ITEM, "entity_type": "item", "name_zh": "测试石",
            "name_en": "Test Stone", "rule_language": "zh",
        },)
        batch.assert_called_once_with((ITEM, RULE))
        assert lookup.call_count == 1 and docs == before

    def test_unrelated_same_name_and_member_requests_do_no_reads(self, sample):
        state, docs, _ = sample
        other = "er:goods:900002"
        state.catalog_service.member_ids[ITEM] += (other,)
        assert links.mechanic_links(state, docs[ITEM], requested_id=other, local_access=True) == ()
        docs[ITEM]["entry"]["entity_id"] = other
        assert links.mechanic_links(state, docs[ITEM], local_access=True) == ()
        state.catalog_service.repository.get_entities_many.assert_not_called()
        state.knowledge_facade.get_entry_detail.assert_not_called()

    @pytest.mark.parametrize("problem", ["foreign", "baseline", "file", "release", "publication", "closed"])
    def test_inactive_or_unreviewed_edition_stops_before_detail(self, sample, problem):
        state, docs, _ = sample
        repo = state.catalog_service.repository
        if problem == "foreign":
            state.dataset_id = "convergence"
        elif problem == "baseline":
            repo.manifest["rag_baseline"]["database_sha256"] = "0" * 64
        elif problem == "file":
            state.search_service.repository.verified_database_identity = None
        elif problem == "release":
            state.public_catalogs = (PublicCatalog("eldenring", release="other"),)
        elif problem == "publication":
            state.dataset_publications = {"eldenring": SimpleNamespace(
                identity=SimpleNamespace(dataset="eldenring", release="1.17.1"),
                rag_sha256=RAG[1], detail_sha256="0" * 64,
            )}
        else:
            repo._closed = True
        assert links.mechanic_links(state, docs[ITEM], local_access=True) == ()
        state.knowledge_facade.get_entry_detail.assert_not_called()

    @pytest.mark.parametrize("problem", [
        "overview", "rule", "local", "source", "foreign-proof", "restricted", "removed", "duplicate", "edition",
        "substitute", "duplicate-rule", "entry", "context", "unavailable", "data-withdrawn", "overview-revoked",
    ])
    def test_both_directions_require_the_same_local_words_and_provenance(self, sample, problem):
        state, docs, rows = sample
        mechanic = docs[RULE]
        overview, section = mechanic["sections"]
        if problem == "overview":
            overview["data"]["description"] = section["data"]["summary"] = "测试石已不再适用。"
            rows[RULE]["description"] = mechanic["entry"]["description"] = overview["data"]["description"]
        elif problem == "entry":
            mechanic["entry"]["description"] = "测试石已不再适用。"
        elif problem == "context":
            section["context"]["withdrawn"] = True
        elif problem == "unavailable":
            section["availability"] = "partial"
        elif problem == "data-withdrawn":
            overview["data"]["withdrawn"] = True
        elif problem == "overview-revoked":
            overview["revoked"] = True
        elif problem == "rule":
            section["data"]["rules"][0]["description"] = "测试石已不再适用。"
        elif problem == "local":
            overview["source_refs"][0]["source_id"] = "local_game_zh_text:private"
        elif problem == "source":
            section["source_refs"][0]["revision"] = "other"
        elif problem == "foreign-proof":
            rows[RULE]["source_refs"][0]["dataset"] = "convergence"
        elif problem == "restricted":
            section["data"]["rules"][0]["withdrawn"] = True
        elif problem == "removed":
            mechanic["sections"].remove(section)
        elif problem == "duplicate":
            mechanic["sections"].append(deepcopy(overview))
        elif problem == "duplicate-rule":
            mechanic["sections"].append(deepcopy(section))
        elif problem == "edition":
            mechanic["data_version"] = "other"
        else:
            mechanic["entry"]["entity_id"] = "er:mechanic:other"
        assert links.mechanic_links(state, docs[ITEM], local_access=True) == ()
        assert links.mechanic_links(state, mechanic, local_access=True) == ()

    @pytest.mark.parametrize("change", [
        {"license": "public"}, {"usage_restrictions": "public"}, {"source_id": "vanilla:TutorialBody:900002"},
        {"revoked": True}, {"captured_at": "2000-01-01"},
    ])
    def test_even_matching_sources_must_still_be_the_reviewed_local_sources(self, sample, change):
        state, docs, rows = sample
        for record in (rows[RULE], *docs[RULE]["sections"]):
            record["source_refs"][0].update(change)
        for eid in (ITEM, RULE):
            assert links.mechanic_links(state, docs[eid], local_access=True) == ()

    def test_entity_source_drift_is_rejected_even_when_both_chapters_are_unchanged(self, sample):
        state, docs, rows = sample
        rows[RULE]["source_refs"][0]["file"] = "local://other"
        for eid in (ITEM, RULE):
            assert links.mechanic_links(state, docs[eid], local_access=True) == ()

    @pytest.mark.parametrize("problem", ["missing", "hidden", "revoked", "private", "alias", "renamed", "stale"])
    def test_a_missing_or_changed_item_does_not_gain_a_link_from_the_mechanic(self, sample, problem):
        state, docs, rows = sample
        if problem == "missing":
            del rows[ITEM]
        elif problem == "hidden":
            state.public_catalogs = (PublicCatalog("eldenring", entry_visible=lambda i: i != ITEM),)
        elif problem == "revoked":
            rows[ITEM]["source_refs"][0]["revoked"] = True
        elif problem == "private":
            rows[ITEM]["source_refs"][0]["usage_restrictions"] = "private"
        elif problem == "alias":
            state.catalog_service.article_for_member = lambda _: RULE
        elif problem == "renamed":
            rows[ITEM]["name_en"] = state.catalog_service.article_names_en[ITEM] = "PRIVATE-LABEL"
        else:
            rows[ITEM]["build_id"] = "old"
        assert links.mechanic_links(state, docs[RULE], local_access=True) == ()

    def test_publication_replaced_during_lookup_or_service_failure(self, sample):
        state, docs, _ = sample
        lookup = state.knowledge_facade.get_entry_detail

        def replace_site(request):
            state.public_catalogs = (replace(state.public_catalogs[0], entry_visible=lambda _: True),)
            return lookup.return_value

        lookup.side_effect = replace_site
        assert links.mechanic_links(state, docs[ITEM], local_access=True) == ()
        lookup.side_effect = sqlite3.OperationalError("PRIVATE-ERROR")
        assert links.mechanic_links(state, docs[ITEM], local_access=True) == ()


@pytest.mark.private_current
def test_reviewed_vanilla_mechanics_link_their_items_only_for_local_access():
    directory = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not directory:
        pytest.skip("requires the current vanilla rag/detail pair")
    with ExitStack() as stack:
        def service(layer, cls):
            repo = stack.enter_context(cls.open_current(Path(directory) / layer))
            engine = stack.enter_context(closing(SearchService(repo, defer_retrieval=True, quest_enabled=True)))
            engine.serving_dataset_id = "eldenring"
            return engine

        search = service("rag", ReadOnlyRepository)
        detail = service("detail", DetailReadOnlyRepository)
        catalog = stack.enter_context(closing(CatalogService(detail.repository)))
        facade = KnowledgeFacade(search, entry_detail_service=EntryDetailService(detail))
        state = _state(catalog, search, detail, facade)
        for item, kind, rule in REVIEWED_PAIRS:
            for source, target, expected in ((item, rule, "mechanic"), (rule, item, kind)):
                raw = facade.get_entry_detail(source).model_dump(mode="json")
                assert links.mechanic_links(state, raw, requested_id=source) == ()
                assert links.mechanic_links(state, raw, requested_id=source, local_access=True) == ({
                    "entity_id": target, "entity_type": expected, "name_zh": catalog.article_names[target],
                    "name_en": catalog.article_names_en[target], "rule_language": "zh",
                },)
        member = "er:goods:2008033"
        assert catalog.article_for_member(member) == "er:goods:8185"
        raw = facade.get_entry_detail(member).model_dump(mode="json")
        assert links.mechanic_links(state, raw, local_access=True) == ()

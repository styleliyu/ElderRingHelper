"""Starting-class gear is a local reverse lookup against explicit slots, never a name match."""
from __future__ import annotations

from collections import Counter
from contextlib import ExitStack, closing
from copy import deepcopy
import os
from pathlib import Path
import sqlite3
from threading import RLock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.application import mechanic_links as edition
from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.application.search_service import SearchService
from elden_rag.application.starting_gear import (
    attach_starting_gear_names, is_starting_gear_candidate, starting_gear_links,
)
from elden_rag.domain.entry_detail import EntryDetail, EntryDetailRequest
from elden_rag.interfaces.seo_urls import PublicCatalog
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from tests.rag.application.test_mechanic_links import DETAIL, RAG, _service, _state


CLASS = "er:class:3000"
SWORD = "er:weapon:990001"
SPELL = "er:goods:990002"
COMMON = "er:goods:990003"


@pytest.fixture
def gear(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.setattr(edition, "_RAG", RAG)
    monkeypatch.setattr(edition, "_DETAIL", DETAIL)
    search, detail = _service(RAG), _service(DETAIL)
    repo = detail.repository
    repo.manifest.update(options={"detail_game_version": "1.17.1"},
                         rag_baseline={"build_id": RAG[0], "database_sha256": RAG[1]})
    source = {"source_id": "eldenring:CharaInitParam:3000", "kind": "fact", "revision": "sha256:" + "4" * 64,
              "game_version": "eldenring-2.7.1.0", "usage_restrictions": "local-full"}
    rows, docs = {}, {}
    for eid, kind, game_id, zh, en in (
        (CLASS, "class", "CharaInit:3000", "测试职业", "Test Class"),
        (SWORD, "weapon", "Weapon:990001", "测试剑", "Test Sword"),
        (SPELL, "sorcery", "Goods:990002", "测试法术", "Test Spell"),
    ):
        row = rows[eid] = {
            "entity_id": eid, "entity_type": kind, "subcategory": kind, "game_id": game_id,
            "name_zh": zh, "name_en": en, "is_dlc": 0, "verification_status": "verified_by_game_id",
            "source_refs": [source.copy() if eid == CLASS else {"source_id": "local_regulation:fixture"}],
            "build_id": DETAIL[0],
        }
        docs[eid] = {
            "schema_version": "entry-detail-v1", "build_id": DETAIL[0], "status": "found",
            "data_version": "sha256:" + repo.manifest["manifest_sha256"], "profile": "local-full",
            "entry": {**{k: row[k] for k in edition._IDENTITY}, "availability": "available",
                      "subcategory": kind, "detail_kind": kind, "description": "PRIVATE-TEXT"},
            "sections": [],
        }
    docs[CLASS]["sections"].append({
        "kind": "starting_class", "availability": "available", "context": {}, "source_refs": [source.copy()],
        "data": {
            "dataset_id": "eldenring",
            "starting_equipment": [
                {"entity_id": SWORD, "name": "测试剑", "slot": "right_hand"},
                {"entity_id": SWORD, "name": "测试剑", "slot": "left_hand"},
                {"entity_id": None, "name": "测试剑", "slot": "ammo"},
            ],
            "starting_spells": [{"entity_id": SPELL, "name": "测试法术", "slot": "spell_1"}],
            "starting_items": [{"entity_id": COMMON, "name": "携带品", "slot": "item_1"}],
        },
    })
    repo.enrichments_for_entity = Mock(side_effect=lambda cid: deepcopy(docs.get(cid, {}).get("sections", [])))
    repo.get_entities_many = Mock(return_value=rows)
    catalog = SimpleNamespace(
        build_id=DETAIL[0], repository=repo, member_ids={i: (i,) for i in rows}, article_for_member=lambda i: i,
        article_names={i: row["name_zh"] for i, row in rows.items()},
        article_names_en={i: row["name_en"] for i, row in rows.items()}, lock=RLock(),
    )
    lookup = Mock(return_value=SimpleNamespace(model_dump=lambda *, mode: deepcopy(docs[CLASS])))
    return _state(catalog, search, detail, SimpleNamespace(get_entry_detail=lookup)), rows, docs


@pytest.fixture
def class_page(gear):
    state, rows, docs = gear
    catalog = state.catalog_service
    rows[COMMON] = {**rows[SPELL], "entity_id": COMMON, "name_zh": "携带品", "name_en": "Keepsake",
                    "game_id": "Goods:990003", "entity_type": "item", "subcategory": "item"}
    catalog.member_ids[COMMON] = (COMMON,)
    catalog.article_names[COMMON] = rows[COMMON]["name_zh"]
    catalog.article_names_en[COMMON] = rows[COMMON]["name_en"]
    data = docs[CLASS]["sections"][0]["data"]
    data.update(level=1, stats={})
    for group in ("starting_equipment", "starting_spells", "starting_items"):
        for slot in data[group]:
            slot["slot_label"] = "已有槽位"
    data["starting_equipment"][-1]["quantity"] = 20
    page = EntryDetail.model_validate({**docs[CLASS], "links": {"self": "/class", "legacy_entity": "/legacy"}})
    docs[CLASS] = page.model_dump(mode="json")
    return state, rows, page


@pytest.mark.synthetic_contract
class TestStartingGear:
    def test_bilingual_names_use_one_batch_and_do_not_rewrite_slots_or_shared_details(self, class_page):
        state, _, page = class_page
        original = page.model_dump(mode="json")
        enriched = attach_starting_gear_names(state, page, requested_id=CLASS, local_access=True)
        repo = state.catalog_service.repository
        repo.enrichments_for_entity.assert_called_once_with(CLASS)
        repo.get_entities_many.assert_called_once_with((CLASS, SWORD, SPELL, COMMON))
        state.knowledge_facade.get_entry_detail.assert_not_called()
        assert original == page.model_dump(mode="json")
        result = enriched.model_dump(mode="json")
        data = result["sections"][0]["data"]
        assert [s.pop("name_en", None) for s in data["starting_equipment"]] == ["Test Sword", "Test Sword", None]
        assert data["starting_spells"][0].pop("name_en") == "Test Spell"
        assert data["starting_items"][0].pop("name_en") == "Keepsake"
        assert result == original
        assert not is_starting_gear_candidate(state, COMMON)

    @pytest.mark.parametrize("problem", ["missing", "hidden", "revoked", "unverified", "different_id", "no_title"])
    def test_unknown_or_withdrawn_gear_keeps_the_original_names_independently(self, class_page, problem):
        state, rows, page = class_page
        if problem == "missing":
            del rows[SWORD]
        elif problem == "hidden":
            state.public_catalogs = (PublicCatalog("eldenring", entry_visible=lambda eid: eid != SWORD),)
        elif problem == "revoked":
            rows[SWORD]["source_refs"][0]["revoked"] = True
        elif problem == "unverified":
            rows[SWORD]["verification_status"] = "unverified"
        elif problem == "different_id":
            rows[SWORD]["game_id"] = "Weapon:990099"
        else:
            rows[SWORD]["name_en"] = state.catalog_service.article_names_en[SWORD] = None
        data = attach_starting_gear_names(state, page, local_access=True).sections[0].data
        assert data.starting_equipment == page.sections[0].data.starting_equipment
        assert data.starting_spells[0].name_en == "Test Spell"

    def test_foreign_and_unauthorized_class_requests_do_no_reads(self, class_page, monkeypatch):
        state, _, page = class_page
        assert attach_starting_gear_names(state, page) is page
        assert attach_starting_gear_names(state, page, requested_id="er:class:3001", local_access=True) is page
        state.dataset_id = "convergence"
        assert attach_starting_gear_names(state, page, local_access=True) is page
        state.dataset_id = "eldenring"
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://site.invalid")
        assert attach_starting_gear_names(state, page, local_access=True) is page
        state.catalog_service.repository.enrichments_for_entity.assert_not_called()

    def test_a_stale_or_replaced_class_never_gets_names_from_another_edition(self, class_page):
        state, rows, page = class_page
        stale = page.model_copy(update={"data_version": "old"})
        assert attach_starting_gear_names(state, stale, local_access=True) is stale

        def switch(ids):
            state.public_catalogs = (PublicCatalog("eldenring", release="1.17.1"),)
            return rows

        state.catalog_service.repository.get_entities_many.side_effect = switch
        assert attach_starting_gear_names(state, page, local_access=True) is page

    def test_local_index_is_built_once_and_only_the_relevant_class_is_revalidated(self, gear):
        state, _, docs = gear
        before = deepcopy(docs)
        repo = state.catalog_service.repository
        assert not is_starting_gear_candidate(state, COMMON)
        assert not is_starting_gear_candidate(state, "er:weapon:990099")
        repo.get_entities_many.assert_not_called()
        for key, kind in ((SWORD, "starting_equipment"), (SPELL, "starting_spells")):
            assert is_starting_gear_candidate(state, key)
            assert starting_gear_links(state, docs[key], requested_id=key, local_access=True) == ({
                "entity_id": CLASS, "entity_type": "class", "name_zh": "测试职业",
                "name_en": "Test Class", "kind": kind,
            },)
            repo.get_entities_many.assert_called_with((key, CLASS))
        assert [call.args[0] for call in repo.enrichments_for_entity.call_args_list] == [
            f"er:class:{n}" for n in range(3000, 3010)
        ]
        lookup = state.knowledge_facade.get_entry_detail
        assert lookup.call_count == 2
        lookup.assert_called_with(EntryDetailRequest(entity_id=CLASS, include=("starting_class",)))
        assert docs == before

    @pytest.mark.parametrize("problem", [
        "default", "public", "other_dataset", "overlay", "stale", "foreign_build", "member", "closed",
    ])
    def test_ineligible_requests_do_not_even_build_the_index(self, gear, problem, monkeypatch):
        state, _, docs = gear
        repo = state.catalog_service.repository
        kwargs = {"local_access": True}
        if problem == "default":
            kwargs.clear()
        elif problem == "public":
            monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://site.invalid")
        elif problem == "other_dataset":
            state.dataset_id = "convergence"
        elif problem == "overlay":
            repo._overlay_mode = True
        elif problem == "stale":
            repo.verified_database_identity = None
        elif problem == "foreign_build":
            state.search_service.repository.manifest["database_sha256"] = "f" * 64
        elif problem == "member":
            kwargs["requested_id"] = "er:weapon:990099"
        else:
            state.catalog_service._closed = True
        assert starting_gear_links(state, docs[SWORD], **kwargs) == ()
        repo.enrichments_for_entity.assert_not_called()
        state.knowledge_facade.get_entry_detail.assert_not_called()

    @pytest.mark.parametrize("problem", [
        "context", "foreign", "withdrawn", "duplicate", "renamed", "wrong_slot", "wrong_source", "wrong_version",
        "game_id", "hidden", "revoked", "unverified", "wrong_kind", "wrong_class", "stale_item",
        "other_version", "conflicting_slot", "invalid_revision",
    ])
    def test_only_exact_slots_and_live_supported_identities_can_form_a_link(self, gear, problem):
        state, rows, docs = gear
        section = docs[CLASS]["sections"][0]
        slot = section["data"]["starting_equipment"][0]
        if problem == "context":
            section["context"]["withdrawn"] = True
        elif problem == "other_version":
            section["context"]["game_version"] = "other"
        elif problem == "conflicting_slot":
            section["data"]["starting_equipment"].append({**slot, "entity_id": "er:weapon:990099"})
        elif problem == "invalid_revision":
            section["source_refs"][0]["revision"] = rows[CLASS]["source_refs"][0]["revision"] = "unknown"
        elif problem == "foreign":
            section["data"]["dataset_id"] = "convergence"
        elif problem == "withdrawn":
            slot["withdrawn"] = True
        elif problem == "duplicate":
            docs[CLASS]["sections"].append(deepcopy(section))
        elif problem == "renamed":
            slot["name"] = "异名剑"
        elif problem == "wrong_slot":
            slot["slot"] = "helm"
        elif problem == "wrong_source":
            section["source_refs"][0]["source_id"] = "eldenring:CharaInitParam:3001"
        elif problem == "wrong_version":
            section["source_refs"][0]["game_version"] = "other"
        elif problem == "game_id":
            rows[SWORD]["game_id"] = docs[SWORD]["entry"]["game_id"] = "Weapon:990009"
        elif problem == "hidden":
            state.public_catalogs = (PublicCatalog("eldenring", entry_visible=lambda i: i != CLASS),)
        elif problem == "revoked":
            rows[CLASS]["source_refs"][0]["revoked"] = True
        elif problem == "unverified":
            rows[SWORD]["verification_status"] = docs[SWORD]["entry"]["verification_status"] = "unverified"
        elif problem == "wrong_kind":
            docs[SWORD]["entry"]["detail_kind"] = "ammo"
        elif problem == "wrong_class":
            docs[CLASS]["entry"]["entity_id"] = "er:class:3011"
        else:
            docs[SWORD]["data_version"] = "other"
        assert starting_gear_links(state, docs[SWORD], local_access=True) == ()

    def test_late_revisions_and_errors_cannot_be_hidden_by_the_candidate_cache(self, gear):
        state, _, docs = gear
        assert is_starting_gear_candidate(state, SWORD)
        docs[CLASS]["sections"][0]["data"]["starting_equipment"].pop()
        assert starting_gear_links(state, docs[SWORD], local_access=True) == ()
        state.knowledge_facade.get_entry_detail.side_effect = sqlite3.OperationalError("PRIVATE-ERROR")
        assert starting_gear_links(state, docs[SWORD], local_access=True) == ()


@pytest.mark.private_current
def test_current_vanilla_matches_every_explicit_starting_slot_in_the_ten_playable_classes(monkeypatch):
    directory = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not directory:
        pytest.skip("requires the current vanilla rag/detail pair")
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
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
        expected = set()
        named = []
        slots = Counter()
        for num in range(3000, 3012):
            cid = f"er:class:{num}"
            page = facade.get_entry_detail(cid)
            enriched = attach_starting_gear_names(state, page, requested_id=cid, local_access=True)
            data = next(s.data for s in page.sections if s.kind == "starting_class")
            names = next(s.data for s in enriched.sections if s.kind == "starting_class")
            for group in ("starting_equipment", "starting_spells", "starting_items"):
                for row, linked in zip(getattr(data, group), getattr(names, group), strict=True):
                    assert linked.model_copy(update={"name_en": None}) == row
                    if row.entity_id:
                        assert linked.name_en and linked.name_en == catalog.article_names_en[row.entity_id]
                        named.append(row.entity_id)
                    else:
                        assert linked == row
                    slots["total"] += 1
                    if num < 3010 and group != "starting_items" and row.entity_id:
                        slots["eligible"] += 1
                        expected.add((row.entity_id, cid, group))
        assert slots == {"total": 93, "eligible": 69}
        assert len(named) == 92 and len(set(named)) == 79
        ids = {eid for eid in catalog.article_names if is_starting_gear_candidate(state, eid)}
        assert ids == {eid for eid, _, _ in expected}
        assert len(ids) == 67 and len(expected) == 68
        actual = []
        for eid in ids:
            raw = facade.get_entry_detail(eid).model_dump(mode="json")
            assert starting_gear_links(state, raw) == ()
            links = starting_gear_links(state, raw, requested_id=eid, local_access=True)
            for link in links:
                cid = link["entity_id"]
                assert link["name_zh"] == catalog.article_names[cid]
                assert link["name_en"] == catalog.article_names_en[cid]
                actual.append((eid, cid, link["kind"]))
        assert Counter(actual) == Counter(expected)

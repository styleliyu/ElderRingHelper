"""The reading order is editorial. Concrete links must hold in the active vanilla release."""
from __future__ import annotations

from contextlib import closing
import os
from pathlib import Path
import re

import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.search_service import SearchService
from elden_rag.application.topic_collection_model import Chapter, Collection
from elden_rag.application.topic_collections import read_collections
from elden_rag.application.topic_motifs import MOTIFS
from elden_rag.evaluation.catalog_release import expectations
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.entry_images import EntryImageStore


def _entries(topic: Collection) -> tuple[str, ...]:
    return tuple(key for chapter in topic.chapters for key in chapter.entries)


@pytest.mark.synthetic_contract
def test_motifs_have_stable_slugs_and_distinct_bilingual_reading_paths():
    assert isinstance(MOTIFS, tuple)
    assert tuple(topic.slug for topic in MOTIFS) == (
        "ancient-dragon-lightning", "carian-glintblades", "godskin-black-flame", "gravity-and-stars",
        "frenzied-flame", "aspects-of-the-crucible", "saint-trinas-sleep", "warrior-jars",
    )
    for topic in MOTIFS:
        assert isinstance(topic, Collection) and topic.target == 0
        assert isinstance(topic.chapters, tuple) and 2 <= len(topic.chapters) <= 4
        ids = _entries(topic)
        assert len(ids) == len(set(ids))
        assert all(re.fullmatch(r"er:[a-z_]+:[0-9]+", key) for key in ids)
        pairs = [(topic.title, topic.title_en), (topic.lead, topic.lead_en)]
        for chapter in topic.chapters:
            assert isinstance(chapter, Chapter)
            assert isinstance(chapter.entries, tuple) and 2 <= len(chapter.entries) <= 6
            pairs.extend(((chapter.label, chapter.label_en), (chapter.blurb, chapter.blurb_en)))
        for zh, en in pairs:
            assert zh == zh.strip() and re.search(r"[\u3400-\u9fff]", zh)
            assert en == en.strip() and re.search(r"[a-zA-Z]", en)
            assert not re.search(r"https?://|er:|/v1/|1\.17\.1", zh + en)


def _check_weapon_skills(sections: dict[str, dict]) -> None:
    for weapon, skill, replaceable in (
        (16090000, 1049, False), (10010000, 221, True), (4070000, 1170, False),
        (3070000, 1040, False), (8010000, 1041, False), (4050000, 1032, False),
        (42000000, 1169, False), (32030000, 300, False), (2190000, 1023, False),
        (2510000, 5110, False), (21500000, 5210, False),
    ):
        slot = sections[f"er:weapon:{weapon}"]["skill"]["active_slot"]
        key = f"er:skill:{skill}"
        assert key in sections and slot["default_skill"]["entity_id"] == slot["active_skill"]["entity_id"] == key
        assert slot["is_replaceable"] is replaceable


def _check_costs(sections: dict[str, dict], rewards: dict[str, set[str]]) -> None:
    def requires(article: str, method: str, material: str) -> bool:
        return any(
            row["acquisition_type"] == method and requirement["entity_id"] == material
            for row in sections[article]["acquisition"]["records"]
            for requirement in row.get("requirements") or ()
        )

    for material, offered in (
        ("er:goods:2960", {"er:goods:6941", "er:goods:5040"}),
        ("er:goods:2951", {"er:weapon:4050000", "er:weapon:42000000"}),
        ("er:goods:2002908", {"er:goods:2007300", "er:weapon:3510000"}),
    ):
        assert rewards[material] == offered
        assert all(requires(reward, "remembrance_exchange", material) for reward in offered)
    assert requires("er:goods:640", "crafting", "er:goods:20651")
    assert requires("er:goods:2000740", "crafting", "er:goods:2020014")
    faith = [sections[f"er:goods:{spell}"]["spell"]["stats"][0]["requirements"]["faith"] for spell in (6941, 5040)]
    assert abs(faith[0] - faith[1]) == 1


def _check_places_and_characters(sections: dict[str, dict]) -> None:
    cave = "er:place:31220"
    for enemy in ("er:npc:903560000", "er:npc:903570000"):
        for origin, relation, destination in ((cave, "enemy", enemy), (enemy, "location", cave)):
            assert any(
                link["relation"] == relation and link["entity_id"] == destination
                for link in sections[origin]["geography"]["links"]
            )
    for key in ("er:npc:131010", "er:npc:141900", "er:npc:122000", "er:npc:122600", "er:npc:131400"):
        assert sections[key]["questline"]["stages"]
    for source, gift in (
        ("er:npc:131010", "er:weapon:34090000"),
        ("er:npc:122000", "er:goods:8222"),
        ("er:npc:122000", "er:accessory:1231"),
    ):
        assert any(
            row["acquisition_type"] == "quest_reward" and row.get("source_entity_id") == source
            for row in sections[gift]["acquisition"]["records"]
        )


@pytest.mark.private_current
def test_current_motifs_open_visible_main_articles_and_confirm_their_links():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    base = Path(root).resolve()
    pin = expectations("player-v5")["eldenring"]
    with DetailReadOnlyRepository.open_current(base / "detail") as repo, closing(
        CatalogService(repo)
    ) as catalog, closing(SearchService(repo, defer_retrieval=True, quest_enabled=True)) as search:
        assert [repo.build_id, repo.manifest["database_sha256"]] == pin["detail"]
        rag = repo.manifest["rag_baseline"]
        assert [rag["build_id"], rag["database_sha256"]] == pin["rag"]
        assert repo.manifest["options"]["detail_game_version"] == "1.17.1"
        visible = read_collections(catalog)
        assert all(topic in visible for topic in MOTIFS)
        reader = EntryDetailService(search)
        sections, rewards = {}, {}
        for topic in MOTIFS:
            identities, types = set(), set()
            for key in _entries(topic):
                assert catalog.article_for_member(key) == key
                detail = reader.get_detail(key)
                entry = detail.entry
                assert detail.build_id == repo.build_id and detail.status == "found"
                assert entry.entity_id == key and entry.availability == "available"
                assert entry.name_zh == catalog.article_names[key] and entry.name_zh
                assert entry.name_en == catalog.article_names_en[key] and entry.name_en
                assert entry.entity_type in catalog.article_types[key]
                types.add(entry.entity_type)
                identity = entry.identity_id or key
                assert identity not in identities
                identities.add(identity)
                sections[key] = {section.kind: section.model_dump(mode="json")["data"]
                                 for section in detail.sections if section.data is not None}
                rewards[key] = {reward.entity_id for reward in detail.remembrance_rewards}
            assert len(types) >= 3
        _check_weapon_skills(sections)
        _check_costs(sections, rewards)
        _check_places_and_characters(sections)
        images = base.parent.parent / "images" / "eldenring"
        if (images / "manifest.json").is_file():
            store = EntryImageStore(images, rag_build_id=rag["build_id"])
            for topic in MOTIFS:
                assert store.get(topic.chapters[0].entries[0], build_id=repo.build_id) is not None

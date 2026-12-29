"""The reading order is editorial. Concrete links must hold in the active vanilla release."""
from __future__ import annotations

from contextlib import closing
import os
from pathlib import Path
import re

import pytest

from elden_rag.application.catalog import CatalogQuery, CatalogService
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
        "mohgwyn-bloodboon", "messmer-fire-knights",
    )
    for topic in MOTIFS:
        assert isinstance(topic, Collection) and topic.target == 0
        assert isinstance(topic.chapters, tuple) and len(topic.chapters) >= 2
        ids = _entries(topic)
        assert len(ids) == len(set(ids))
        assert all(re.fullmatch(r"er:[a-z_]+:[0-9]+", key) for key in ids)
        pairs = [(topic.title, topic.title_en), (topic.lead, topic.lead_en)]
        for chapter in topic.chapters:
            assert isinstance(chapter, Chapter)
            assert isinstance(chapter.entries, tuple) and chapter.entries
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
        (11060000, 108, False), (17010000, 1034, False), (17500000, 5190, False),
    ):
        slot = sections[f"er:weapon:{weapon}"]["skill"]["active_slot"]
        key = f"er:skill:{skill}"
        assert key in sections and slot["default_skill"]["entity_id"] == slot["active_skill"]["entity_id"] == key
        assert slot["is_replaceable"] is replaceable


def _check_themed_equipment(catalog: CatalogService, sections: dict[str, dict]) -> None:
    # The index groups the two "Greatswords" separately. Check the same facets a reader sees.
    for weapon, name, category in (
        (11060000, "梵雷的花束", "21"), (17010000, "蒙格温圣矛", "28"),
        (6500000, "昆兰的大剑", "16"), (4520000, "火焰骑士大剑", "7"),
        (1510000, "火焰骑士短剑", "1"), (34510000, "火焰骑士圣印记", "61"),
        (17500000, "穿刺者矛", "28"),
    ):
        key = f"er:weapon:{weapon}"
        assert key in sections and catalog.article_names[key] == name
        facets = catalog.facets_for_query(CatalogQuery(), base_entity_ids=frozenset({key}))
        assert {row["value"] for row in facets["weapon_types"] if row["count"]} == {category}
        if weapon in (11060000, 17010000):
            assert any(row["value"] == "bleed" and row["count"] == 1 for row in facets["effects"])
            assert any(
                stat["upgrade_level"] == 0 and stat["affinity"] == "standard"
                and stat["status_buildup"]["bleed"] > 0 and stat["source_refs"]
                for stat in sections[key]["weapon"]["stats"]
            )

    for ash, skill in ((10800, 108), (414000, 4140), (417000, 4170)):
        item, move = f"er:gem:{ash}", f"er:skill:{skill}"
        assert item in sections and move in sections
        assert "ash_of_war" in catalog.article_types[item] and "skill" in catalog.article_types[move]
        assert catalog.article_names[item] == "战灰：" + catalog.article_names[move]
        assert catalog.article_names_en[item] == "Ash of War: " + catalog.article_names_en[move]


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
        ("er:goods:2955", {"er:goods:6310", "er:weapon:17010000"}),
        ("er:goods:2002901", {"er:goods:2007820", "er:weapon:17500000"}),
    ):
        assert rewards[material] == offered
        assert all(requires(reward, "remembrance_exchange", material) for reward in offered)
    assert requires("er:goods:640", "crafting", "er:goods:20651")
    assert requires("er:goods:2000740", "crafting", "er:goods:2020014")
    faith = [sections[f"er:goods:{spell}"]["spell"]["stats"][0]["requirements"]["faith"] for spell in (6941, 5040)]
    assert abs(faith[0] - faith[1]) == 1


def _check_places_and_characters(catalog: CatalogService, sections: dict[str, dict]) -> None:
    cave = "er:place:31220"
    for enemy in ("er:npc:903560000", "er:npc:903570000"):
        for origin, relation, destination in ((cave, "enemy", enemy), (enemy, "location", cave)):
            assert any(
                link["relation"] == relation and link["entity_id"] == destination
                for link in sections[origin]["geography"]["links"]
            )
    for key in ("er:npc:131010", "er:npc:141900", "er:npc:122000", "er:npc:122600", "er:npc:131400",
                "er:npc:130100", "er:npc:141300"):
        assert sections[key]["questline"]["stages"]
    knight, ashes = "er:npc:141300", "er:goods:2218000"
    assert "character" in catalog.article_types[knight] and "spirit_ash" in catalog.article_types[ashes]
    assert catalog.article_names[knight] == catalog.article_names[ashes]
    assert catalog.article_names_en[knight] == catalog.article_names_en[ashes]
    palace = sections["er:place:12050"]["geography"]["links"]
    assert {"er:place:120500", "er:place:120502", "er:place:120503"} <= {
        row["entity_id"] for row in palace if row["relation"] == "contains"
    }
    for key, region in (
        ("er:goods:8154", "Liurnia"), ("er:goods:2160", "Liurnia"),
        ("er:accessory:2160", "Leyndell"), ("er:gem:417000", "Shadow Keep"),
    ):
        assert any(
            row["region"] == region and row["source_refs"]
            for row in sections[key]["acquisition"]["records"]
        )
    # Flame Skewer is mentioned in Queelign's guide, without a verified drop condition.
    assert any(
        stage["display_order"] == 2 and stage["script_verification_status"] == "unverified"
        and "火焰穿刺" in (stage["next_zh"] or "") and "Flame Skewer" in (stage["next_en"] or "")
        and {"next_zh", "next_en"} <= {row["field_path"] for row in stage["field_evidence"]}
        for stage in sections["er:npc:141300"]["questline"]["stages"]
    )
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
        scope = {"mohgwyn-bloodboon": ("er:weapon:17010000", False),
                 "messmer-fire-knights": ("er:weapon:17500000", True)}
        for topic in MOTIFS:
            identities, types = set(), set()
            articles = _entries(topic)
            if topic.slug in scope:
                assert scope[topic.slug][0] in articles
            for key in articles:
                assert catalog.article_for_member(key) == key
                detail = reader.get_detail(key)
                entry = detail.entry
                assert detail.build_id == repo.build_id and detail.status == "found"
                assert entry.entity_id == key and entry.availability == "available"
                assert entry.name_zh == catalog.article_names[key] and entry.name_zh
                assert entry.name_en == catalog.article_names_en[key] and entry.name_en
                category = "ammo" if entry.subcategory in ("arrow", "bolt") else entry.entity_type
                assert category in catalog.article_types[key]
                if topic.slug in scope and key == scope[topic.slug][0]:
                    assert entry.is_dlc is scope[topic.slug][1]
                types.add(entry.entity_type)
                identity = entry.identity_id or key
                assert identity not in identities
                identities.add(identity)
                sections[key] = {section.kind: section.model_dump(mode="json")["data"]
                                 for section in detail.sections if section.data is not None}
                rewards[key] = {reward.entity_id for reward in detail.remembrance_rewards}
            assert len(types) >= 3
        _check_weapon_skills(sections)
        _check_themed_equipment(catalog, sections)
        _check_costs(sections, rewards)
        _check_places_and_characters(catalog, sections)
        images = base.parent.parent / "images" / "eldenring"
        if (images / "manifest.json").is_file():
            store = EntryImageStore(images, rag_build_id=rag["build_id"])
            for topic in MOTIFS:
                assert store.get(topic.chapters[0].entries[0], build_id=repo.build_id) is not None

"""Base-game checklists and optional bilingual verification against the pinned local catalogue."""

from collections import Counter
from contextlib import closing
import os
from pathlib import Path
import re

import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.search_service import SearchService
from elden_rag.application.topic_legendaries import LEGENDARIES
from elden_rag.evaluation.catalog_release import expectations
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository


# Unordered game IDs keep membership independent of the editorial groupings.
_CHECKLISTS = {
    "legendary-armaments": ("weapon", {
        2140000, 3090000, 3150000, 3170000, 4080000, 4100000, 7100000, 12200000, 16090000,
    }),
    "legendary-talismans": ("accessory", {1042, 1051, 1140, 1221, 3060, 3070, 3090, 4003}),
    "legendary-spells": ("goods", {4200, 4210, 4220, 4361, 6110, 6720, 7090}),
    "legendary-spirit-ashes": ("goods", {200000, 207000, 223000, 256000, 257000, 258000}),
}
_DESIGNATIONS = {
    "weapon": "传说中的武器",
    "talisman": "传说中的护符",
    "sorcery": "传说中的魔法",
    "incantation": "传说中的祷告",
    "spirit_ash": "传说中的骨灰",
}


def test_exact_base_game_membership_and_targets_are_independent_of_reading_order():
    assert tuple(card.slug for card in LEGENDARIES) == tuple(_CHECKLISTS)
    for card in LEGENDARIES:
        category, numbers = _CHECKLISTS[card.slug]
        entries = [eid for chapter in card.chapters for eid in chapter.entries]
        assert set(entries) == {f"er:{category}:{number}" for number in numbers}
        assert card.target == len(numbers) == len(entries)


def test_each_collection_has_a_single_sentence_lead_and_bilingual_reading_groups():
    for card in LEGENDARIES:
        assert 2 <= len(card.chapters) <= 4
        assert card.lead.count("。") == card.lead_en.count(".") == 1
        assert not re.search(r"\d", card.title + card.title_en + card.lead + card.lead_en)
        pairs = [(card.title, card.title_en), (card.lead, card.lead_en)]
        for chapter in card.chapters:
            assert 1 <= len(chapter.entries) <= 6
            pairs.extend(((chapter.label, chapter.label_en), (chapter.blurb, chapter.blurb_en)))
        for zh, en in pairs:
            assert re.search(r"[\u4e00-\u9fff]", zh)
            assert re.search("[a-zA-Z]", en) and not re.search(r"[\u4e00-\u9fff]", en)
            assert all(text == text.strip() and text.isprintable() for text in (zh, en))


@pytest.mark.private_current
def test_current_base_game_designations_agree_with_english_owners_and_visible_detail():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    pin = expectations("player-v5")["eldenring"]
    with (
        DetailReadOnlyRepository.open_current(Path(root) / "detail") as repo,
        ReadOnlyRepository.open_current(Path(root) / "rag") as rag,
        closing(CatalogService(repo, use_prepared=True)) as catalog,
        closing(SearchService(repo, defer_retrieval=True)) as search,
    ):
        assert repo.manifest["options"]["detail_game_version"] == "1.17.1"
        assert [repo.build_id, repo.manifest["database_sha256"]] == pin["detail"]
        baseline = repo.manifest["rag_baseline"]
        assert [baseline["build_id"], baseline["database_sha256"]] == pin["rag"]
        assert [rag.build_id, rag.manifest["database_sha256"]] == pin["rag"]

        # A legend in the backstory or another item's mention does not designate its owner.
        designated = {
            eid: kind
            for kind, marker in _DESIGNATIONS.items()
            for (eid,) in repo._ro_conn().execute("""
                SELECT entity_id FROM entities
                WHERE build_id=? AND is_dlc=0 AND entity_type=? AND instr(description,?)>0
            """, (repo.build_id, kind, marker))
        }
        owners = rag._ro_conn().execute("""
            SELECT ce.entity_id FROM chunks AS ch
            JOIN chunk_entities AS ce ON ch.build_id=ce.build_id AND ch.chunk_id=ce.chunk_id
            WHERE ch.build_id=? AND ch.evidence_kind='original_text' AND ch.content_type='item_description'
              AND ch.language='en' AND ch.is_dlc=0 AND ce.method='explicit_entry_owner'
              AND json_array_length(ch.entity_ids_json)=1 AND json_extract(ch.entity_ids_json,'$[0]')=ce.entity_id
              AND instr(lower(ch.text),'legendary')>0
        """, (rag.build_id,))
        listed = [eid for card in LEGENDARIES for chapter in card.chapters for eid in chapter.entries]
        assert Counter(listed) == Counter(designated.keys()) == Counter(eid for (eid,) in owners)
        assert Counter(designated.values()) == dict(weapon=9, talisman=8, sorcery=4, incantation=3, spirit_ash=6)

        service = EntryDetailService(search)
        for eid, kind in designated.items():
            assert catalog.article_for_member(eid) == eid and eid in catalog.member_ids[eid]
            assert catalog.article_types[eid] == [kind]
            detail = service.get_detail(dict(entity_id=eid))
            assert (detail.profile, detail.status, detail.build_id) == ("local-full", "found", repo.build_id)
            entry = detail.entry
            assert entry.entity_id == eid and entry.availability == "available" and entry.is_dlc is False
            assert entry.entity_type == entry.detail_kind == kind
            assert entry.game_id == eid.removeprefix("er:").capitalize()
            assert entry.verification_status == "verified_by_game_id"
            assert entry.name_zh and entry.name_zh == catalog.article_names[eid]
            assert entry.name_en and entry.name_en == catalog.article_names_en[eid]
            overview = next(section for section in detail.sections if section.kind == "overview")
            assert overview.availability == "available"
            if _DESIGNATIONS[kind] not in (overview.data.description or ""):
                pytest.fail(f"Missing category designation in the visible overview for {eid}")
            assert {"local_game_zh_text", "local_game_en_text", "local_regulation"} <= {
                ref.source_id for ref in overview.source_refs
            }

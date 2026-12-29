"""Editorial playstyles share articles across topics, never twice inside the same path."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import os
from pathlib import Path
import re

import pytest

from elden_rag.application import topic_playstyles as paths
from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.search_service import SearchService
from elden_rag.application.topic_collection_model import Chapter, Collection
from elden_rag.application.topic_collections import read_collections
from elden_rag.application.topic_legendaries import LEGENDARIES
from elden_rag.application.topic_motifs import MOTIFS
from elden_rag.evaluation.catalog_release import expectations
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.entry_images import EntryImageStore


_GROUPS = (
    (paths.MELEE, ("shield-offense", "whip-tricks", "sheathed-swords")),
    (paths.ARTS, ("storm-skills", "roars-and-cries", "kicks-and-fists")),
    (paths.AFFLICTION, ("scarlet-rot", "poison-in-bloom", "frostbite")),
    (paths.RANGED, ("bows-and-crossbows", "throwing-blades", "greatbows-and-ballistae")),
    (paths.AMMUNITION, ("arrow-fletching", "crossbow-bolts")),
    (paths.TOOLS, ("perfume-bottles", "spirit-summons", "explosive-pots")),
    (paths.CONSUMABLES, ("weapon-greases", "throwing-daggers", "status-boluses")),
    (paths.PROVISIONS, ("defensive-provisions", "pickled-fowl-feet")),
    (paths.SPELLS, ("finger-sorceries", "dragon-communion", "raining-magic")),
    (paths.SPELLCRAFT, ("bestial-incantations", "glintstone-sorceries", "crystalian-sorceries")),
    (paths.MAGIC_BUILDS, ("full-moon-sorceries", "healing-incantations", "golden-vow")),
    (paths.CATALYSTS, ("sorcery-staves", "sacred-seals")),
    (paths.FAITH_STYLES, ("frenzy-incantations", "black-flame-incantations")),
    (paths.FIRE_THORNS, ("giantsflame-incantations", "thorn-sorceries")),
    (paths.TECHNIQUES, ("parry-counters", "guard-counters", "jump-attacks")),
    (paths.CASTING, ("night-sorceries", "magma-sorceries", "golden-order")),
    (paths.KITS, ("crystal-tears", "whetblades", "smithing-bells")),
    (paths.CHALLENGES, ("lightning-ram", "self-damage", "backstep-attacks")),
    (paths.ELEMENTS, ("blood-loss", "holy-undead", "ghostflame")),
    (paths.ARMS, ("twinblades", "backhand-blades", "beast-claws")),
    (paths.BLADES, ("katanas", "great-katanas", "light-greatswords")),
    (paths.CLOSE_COMBAT, ("greatswords-lions-claw", "thrusting-swords", "charged-axes")),
    (paths.WEAPON_STYLES, ("spears-charge-forth", "hammers-prayerful-strike", "halberds-spinning-slash")),
    (paths.HEAVY_ARMS, (
        "colossal-swords-giant-hunt", "colossal-weapons-prelates-charge", "reapers-sword-dance", "flails-spinning-chain",
    )),
    (paths.SIDEARMS, ("straight-swords-square-off", "curved-swords-successive-hits", "daggers-critical-hits")),
    (paths.SURVIVAL, ("equip-load", "poise", "stamina")),
    (paths.PROTECTION, ("dragoncrest-talismans", "status-resistance-gear")),
    (paths.JOURNEY, ("gloveworts", "flask-upgrades", "memory-slots")),
    (paths.BLESSINGS, ("scadutree-blessing", "revered-spirit-ash")),
)

_MECHANICS = {
    "equip-load": ("er:mechanic:vanilla-equip-load",),
    "gloveworts": ("er:mechanic:vanilla-spirit-summoning", "er:mechanic:vanilla-revered-spirit-ash"),
    "flask-upgrades": ("er:mechanic:vanilla-wondrous-physick",),
    "scadutree-blessing": ("er:mechanic:vanilla-scadutree-blessing",),
    "revered-spirit-ash": ("er:mechanic:vanilla-revered-spirit-ash", "er:mechanic:vanilla-spirit-summoning"),
}

# These chapters open with a place, an actor, a starting class or a mechanic, not an item icon.
_TEXT_OPENERS = {
    "crossbow-bolts": ("er:place:22000",),
    "pickled-fowl-feet": ("er:place:120102", "er:npc:130200"),
    "crystalian-sorceries": ("er:place:32020",),
    "full-moon-sorceries": ("er:npc:110600", "er:place:62002"),
    "healing-incantations": ("er:place:110007",),
    "golden-vow": ("er:place:63001", "er:place:690009", "er:place:65000"),
    "black-flame-incantations": ("er:class:3005",),
    "giantsflame-incantations": ("er:class:3005", "er:npc:904760000"),
    "thorn-sorceries": ("er:class:3005", "er:class:3004", "er:npc:905200000", "er:place:11000"),
    "flails-spinning-chain": ("er:npc:132500",),
    "flask-upgrades": (
        "er:npc:904640000", "er:place:620004", "er:place:630011", "er:place:120204",
        "er:place:610003", "er:place:6200300", "er:place:6300301",
    ),
    "memory-slots": ("er:place:620052", "er:npc:904130600"),
    "scadutree-blessing": (
        "er:place:68000", "er:place:680001", "er:place:20000", "er:place:69000", "er:place:6904700",
        "er:place:21010", "er:place:692001", "er:place:68300", "er:place:694001", "er:place:20010",
    ),
    "revered-spirit-ash": (
        "er:place:68000", "er:place:20000", "er:place:690003", "er:place:21010", "er:place:694004",
        "er:place:28000", "er:place:20010", "er:mechanic:vanilla-spirit-summoning",
    ),
}


def _entries(topic: Collection) -> tuple[str, ...]:
    return tuple(key for chapter in topic.chapters for key in chapter.entries)


@pytest.mark.synthetic_contract
def test_playstyles_have_stable_groups_and_bilingual_reading_paths():
    assert paths.PLAYSTYLES == tuple(topic for group, _ in _GROUPS for topic in group)
    assert len(paths.PLAYSTYLES) == len({topic.slug for topic in paths.PLAYSTYLES}) == 81
    assert sum(len(topic.chapters) for topic in paths.PLAYSTYLES) == 1658
    articles = [key for topic in paths.PLAYSTYLES for key in _entries(topic)]
    assert (len(articles), len(set(articles))) == (8675, 2534)
    assert len({topic.title for topic in paths.PLAYSTYLES}) == len(paths.PLAYSTYLES)
    assert len({topic.title_en for topic in paths.PLAYSTYLES}) == len(paths.PLAYSTYLES)
    for group, slugs in _GROUPS:
        assert tuple(topic.slug for topic in group) == slugs
    for topic in paths.PLAYSTYLES:
        assert isinstance(topic, Collection) and topic.target == 0
        assert isinstance(topic.chapters, tuple) and len(topic.chapters) >= 3
        pairs = [(topic.title, topic.title_en), (topic.lead, topic.lead_en)]
        ids = _entries(topic)
        assert len(ids) == len(set(ids))
        mechanics = _MECHANICS.get(topic.slug, ())
        assert tuple(key for key in ids if key.startswith("er:mechanic:")) == mechanics
        assert all(key in mechanics or re.fullmatch(r"er:[a-z_]+:[0-9]+", key) for key in ids)
        for chapter in topic.chapters:
            assert isinstance(chapter, Chapter)
            assert isinstance(chapter.entries, tuple) and chapter.entries
            pairs.extend(((chapter.label, chapter.label_en), (chapter.blurb, chapter.blurb_en)))
        for zh, en in pairs:
            assert all(text == text.strip() and text.isprintable() for text in (zh, en))
            assert re.search(r"[\u3400-\u9fff]", zh) and re.search(r"[a-zA-Z]", en)
            assert not re.search(r"[\u3400-\u9fff]", en)
            assert not re.search(r"https?://|er:|/v1/|1\.17\.1|[←→↗⇒]|->", zh + en)


def _check_playstyle_links(repo: DetailReadOnlyRepository, catalog: CatalogService) -> None:
    articles = {topic.slug: set(_entries(topic)) for topic in paths.PLAYSTYLES}
    # Use every current main article in the class, including DLC, independently of the editorial list.
    for slug, types, expected_count in (
        ("shield-offense", (65, 67, 69), 78),
        ("guard-counters", (65, 67, 69, 90), 81),
        ("whip-tricks", (39,), 7),
        ("bows-and-crossbows", (50, 51, 55, 81, 85), 59),
        ("greatbows-and-ballistae", (53, 56, 83, 86), 11),
        ("kicks-and-fists", (35, 88), 16),
        ("perfume-bottles", (89,), 5),
        ("twinblades", (14,), 8),
        ("backhand-blades", (92,), 4),
        ("beast-claws", (37, 95), 7),
        ("arrow-fletching", (81, 83), 27),
        ("crossbow-bolts", (85, 86), 12),
        ("sorcery-staves", (57,), 20),
        ("sacred-seals", (61,), 12),
        ("katanas", (13,), 10),
        ("great-katanas", (94,), 4),
        ("light-greatswords", (93,), 4),
        ("thrusting-swords", (15, 16), 14),
        ("colossal-swords-giant-hunt", (7,), 16),
        ("colossal-weapons-prelates-charge", (41,), 20),
        ("reapers-sword-dance", (31,), 5),
        ("flails-spinning-chain", (24,), 7),
        ("straight-swords-square-off", (3,), 23),
        ("curved-swords-successive-hits", (9,), 19),
        ("daggers-critical-hits", (1,), 18),
    ):
        expected = {
            eid for kind in types for eid, in catalog.db.execute(
                "SELECT entity_id FROM facet WHERE kind = 'weapon_type' AND value = ?", (str(kind),)
            )
        }
        assert len(expected) == expected_count
        assert expected <= articles[slug], (slug, expected - articles[slug])
    summons = {key for key, in catalog.db.execute("SELECT id FROM entity WHERE type = 'spirit_ash'")}
    assert len(summons) == 84 and summons <= articles["spirit-summons"]
    ashes = {key for key, in catalog.db.execute("SELECT id FROM entity WHERE type = 'ash_of_war'")}
    assert len(ashes) == 116 and ashes <= articles["whetblades"]
    assert {"er:skill:5030", "er:goods:6530"} <= articles["sheathed-swords"]
    shield = read_collections(catalog, article="er:weapon:30510000")
    assert {"shield-offense", "throwing-blades"} <= {topic.slug for topic in shield}

    # The Nox sword and hammer have distinct default skills under one Flowing Form article.
    for slug, weapon, skill, main in (
        ("whip-tricks", 2080000, 1018, 1018), ("whip-tricks", 11120000, 1035, 1018),
        ("throwing-blades", 63500000, 4020, 4020), ("finger-sorceries", 23520000, 5390, 5390),
    ):
        key, move = f"er:weapon:{weapon}", f"er:skill:{skill}"
        assert {key, f"er:skill:{main}"} <= articles[slug]
        default, = (s for s in repo.skills_for_weapon(key) if s["is_default"])
        assert default["skill_entity_id"] == move and default["binding_kind"] == "built_in"
        assert default["resolution_status"] == "resolved" and default["source_refs"]
        assert catalog.article_for_member(move) == f"er:skill:{main}"

    assert {"er:skill:4030", "er:gem:403000"} <= articles["throwing-blades"]
    assert any(
        row["skill_entity_id"] == "er:skill:4030" and row["binding_kind"] == "ash_compatible"
        and not row["is_default"] and row["resolution_status"] == "resolved"
        and "er:gem:403000" in row["gem_entity_ids"]
        for row in repo.skills_for_weapon("er:weapon:63500000")
    )

    for slug, output, material in (
        ("storm-skills", "er:weapon:50190000", "er:goods:15430"),
        ("scarlet-rot", "er:goods:1490", "er:goods:20801"),
        ("scarlet-rot", "er:goods:670", "er:goods:20801"),
        ("explosive-pots", "er:goods:400", "er:goods:15400"),
    ):
        assert {output, material} <= articles[slug]
        recipe, = repo.recipes_for_output(output, game_version="1.17.1")
        assert any(
            edge["source_entity_id"] == material and edge["target_entity_id"] == output
            and edge["relation_type"] == "crafts_into" and edge["quantity"] == 1 and edge["source_refs"]
            for edge in recipe["ingredients"]
        )


def _check_topic_images(store: EntryImageStore, catalog: CatalogService, visible: tuple[Collection, ...]) -> None:
    missing = {}
    for topic in paths.PLAYSTYLES:
        openers = (chapter.entries[0] for chapter in topic.chapters)
        absent = tuple(key for key in openers if store.get(key, build_id=catalog.build_id) is None)
        if absent:
            missing[topic.slug] = absent
    assert missing == _TEXT_OPENERS
    types = Counter(kind for keys in missing.values() for key in keys for kind in catalog.article_types[key])
    assert types == {"location": 33, "class": 4, "character": 3, "boss": 2, "creature": 2, "mechanic": 1}

    source = Path(__file__).resolve().parents[3] / "web/src/topics/playstyles.ts"
    mapping = source.read_text(encoding="utf-8").split("export const covers:", 1)[1].split("};", 1)[0]
    pairs = re.findall(r'"([a-z0-9-]+)"\s*:\s*"(er:[^"]+)"', mapping)
    covers = dict(pairs)
    assert len(pairs) == len(covers) == len(visible) == 95
    assert covers.keys() == {topic.slug for topic in visible}
    for topic in visible:
        key = covers[topic.slug]
        assert key in _entries(topic), (topic.slug, key)
        assert store.get(key, build_id=catalog.build_id) is not None, (topic.slug, key)


@pytest.mark.private_current
def test_current_playstyles_open_canonical_articles_and_confirm_examples():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    base = Path(root).resolve()
    pin = expectations("player-v5")["eldenring"]
    with (
        DetailReadOnlyRepository.open_current(base / "detail") as repo,
        closing(CatalogService(repo)) as catalog,
        closing(SearchService(repo, defer_retrieval=True)) as search,
    ):
        assert [repo.build_id, repo.manifest["database_sha256"]] == pin["detail"]
        rag = repo.manifest["rag_baseline"]
        assert [rag["build_id"], rag["database_sha256"]] == pin["rag"]
        assert repo.manifest["options"]["detail_game_version"] == "1.17.1"
        visible = read_collections(catalog)
        assert visible == (*LEGENDARIES, *MOTIFS, *paths.PLAYSTYLES)
        reader = EntryDetailService(search)
        entries = {}
        for topic in paths.PLAYSTYLES:
            ids = _entries(topic)
            for key in ids:
                if key in entries:
                    continue
                assert catalog.article_for_member(key) == key and key in catalog.member_ids[key]
                detail = reader.get_detail({"entity_id": key, "include": ("overview",)})
                assert detail.build_id == repo.build_id and detail.status == "found"
                entry = detail.entry
                assert entry.entity_id == key and entry.availability == "available"
                assert entry.name_zh and entry.name_zh == catalog.article_names[key]
                assert entry.name_en and entry.name_en == catalog.article_names_en[key]
                category = entry.entity_type if entry.detail_kind == "unknown" else entry.detail_kind
                assert category in catalog.article_types[key]
                entries[key] = entry
            assert len({entries[key].identity_id or key for key in ids}) == len(ids)

        arrow = entries["er:weapon:50190000"]
        assert (arrow.entity_type, arrow.detail_kind) == ("weapon", "ammo")
        skill, prayer = entries["er:skill:5030"], entries["er:goods:6530"]
        assert (skill.name_zh, skill.name_en) == (prayer.name_zh, prayer.name_en)
        assert (skill.detail_kind, skill.is_dlc) == ("skill", True)
        assert (prayer.detail_kind, prayer.is_dlc) == ("incantation", False)
        _check_playstyle_links(repo, catalog)

        images = base.parent.parent / "images" / "eldenring"
        if (images / "manifest.json").is_file():
            store = EntryImageStore(images, rag_build_id=rag["build_id"])
            _check_topic_images(store, catalog, visible)

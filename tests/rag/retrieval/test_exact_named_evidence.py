"""A name match can retrieve an entry without borrowing a similarly named item's text."""
from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from elden_rag.retrieval import ExactRetriever, SearchRequest
from elden_rag.storage import ReadOnlyRepository


MANIFEST = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
WEAPON = "demo:weapon:ember-blade"
ENTITY = {"entity_id": WEAPON, "name_zh": "焰星短刃", "name_en": "Emberstar Blade",
          "entity_type": "weapon", "description": "可以照明。", "is_dlc": 0}


def chunk(key: str, title: str, content_type: str = "item_description", **extra: Any) -> dict[str, Any]:
    return {
        "evidence_id": key, "title": title, "content_type": content_type,
        "text": f"{title}\n\n附加说明。", "entity_ids": [WEAPON], "sources": [{"table": "items"}],
        **extra,
    }


@pytest.mark.parametrize("query", ["焰星短刃", "Emberstar Blade", "星刃"])
def test_named_rows_are_checked_before_limiting_evidence(monkeypatch, query):
    rows = (
        chunk("a", "焰星短刃的持有者", "character_profile"),
        chunk("b", "冰冻焰星短刃"),
        chunk("c", "Emberstar Blade Armor"),
        chunk("d", "焰星短刃的祭坛", "location"),
        chunk("e", "焰星短刃护符", "other"),
        chunk("f", "焰星短刃", text="焰星短刃：可以照明。"),
        chunk("g", "Emberstar Blade", text="Emberstar Blade: lights the way."),
    )
    with ReadOnlyRepository.open_manifest(MANIFEST) as repo:
        def matches(*args, **kwargs):
            return [{"alias_type": "alias", "alias": query, "entity_id": WEAPON, "entity": ENTITY}]

        monkeypatch.setattr(repo, "find_alias_matches", matches)
        monkeypatch.setattr(repo, "find_name_contains", lambda *args, **kwargs: ())
        monkeypatch.setattr(repo, "chunks_for_entities", lambda ids, **kwargs: {WEAPON: rows})
        hit, = ExactRetriever(repo, evidence_limit=2).retrieve(SearchRequest(query))
        assert hit.entity_id == WEAPON
        assert hit.evidence_ids == ("f", "g")


@pytest.mark.parametrize("foreign", [
    chunk("foreign", "焰星短刃护符"),
    chunk("foreign", "焰星短刃", entity_ids=["other"]),
    chunk("foreign", "焰星短刃", entity_ids=WEAPON),
    chunk("foreign", "焰星短刃护符", text="焰星短刃\n\n持有后可以照明。"),
    chunk("foreign", "焰星短刃＋１", text="焰星短刃＋１\n\n可以照明。", entity_ids=["other"]),
    chunk("foreign", "焰星短刃的守护者", "character_profile", entity_ids=[WEAPON, "other"],
          sources=[{"table": "biography"}]),
])
def test_no_direct_chunk_does_not_restore_a_foreign_title(foreign):
    with ReadOnlyRepository.open_manifest(MANIFEST) as repo:
        reader = ExactRetriever(repo)
        assert reader._evidence_ids(WEAPON, ENTITY, chunks=(foreign,)) == ()
        assert reader._evidence_ids(WEAPON, ENTITY, chunks=({"evidence_id": "only-id"},)) == ("only-id",)


def test_same_description_on_an_upgrade_and_a_bound_biography_keep_their_evidence():
    with ReadOnlyRepository.open_manifest(MANIFEST) as repo:
        reader = ExactRetriever(repo)
        level = chunk("level", "焰星短刃＋１", text="焰星短刃＋１\n\n可以照明。")
        assert reader._evidence_ids(WEAPON, ENTITY, chunks=(level,)) == ("level",)
        actor = {"name_zh": "星使", "entity_type": "character"}
        bio = chunk("bio", "星使 人物简介", "character_profile", text="星使在此居住。",
                    entity_ids=["actor"], sources=[{"table": "biography"}])
        assert reader._evidence_ids("actor", actor, chunks=(bio,)) == ("bio",)


@pytest.mark.parametrize("change", [
    {"entity_ids": ["other"]}, {"entity_ids": WEAPON}, {"publicly_releasable": 0},
    {"title": "焰星短刃护符"}, {"text": ""},
])
def test_direct_public_name_checks_the_same_boundaries_as_summary(change):
    with ReadOnlyRepository.open_manifest(MANIFEST, public_only=True) as repo:
        reader = ExactRetriever(repo)
        row = chunk("visible", "焰星短刃", publicly_releasable=1)
        assert reader._evidence_ids(WEAPON, ENTITY, chunks=(row,)) == ("visible",)
        assert reader._evidence_ids(WEAPON, ENTITY, chunks=({**row, **change},)) == ()


PLACE = "er:place:31821"


def place_entry(*, dlc=False, label="宁姆格福"):
    title = "薄雾小屋"
    document = "zhocn-dlc:place:31821" if dlc else "zhocn:place:31821"
    entity = {
        "entity_id": PLACE, "game_id": "Place:31821", "build_id": "local-index",
        "name_zh": f"{title}（{label}）", "name_en": "Mist Hut", "is_dlc": int(dlc),
        "entity_type": "location", "subcategory": "place_name", "verification_status": "verified_by_game_id",
    }
    row = {
        "evidence_id": "evidence:" + "a" * 32, "chunk_id": "chunk:" + "a" * 32,
        "title": title, "text": title, "language": "zh-CN", "content_type": "location",
        "build_id": "local-index", "entity_ids": [PLACE], "is_dlc": 1 if dlc else None,
        "evidence_kind": "original_text", "evidence_strength": "direct", "publicly_releasable": 0,
        "content_hash": "sha256:" + hashlib.sha256(title.encode()).hexdigest(),
        "document_ids": [document], "sequence_count": 1, "sequence_index": 0,
        "document_spans": [{"document_id": document, "document_sequence": 0, "start": 0, "end": len(title)}],
        "sources": [{
            "dataset": "eldenring-local-game" if dlc else "elden-ring-msg",
            "file": "zhocn/item_dlc02.msgbnd.dcx" if dlc else "zhocn/item.msgbnd.dcx.json",
            "table": "PlaceName.fmg", "record_ids": ["31821"], "revision": "b" * (64 if dlc else 40),
        }],
    }
    repo = SimpleNamespace(
        build_id="local-index", manifest={"active_build_id": "local-index"}, public_only=False,
        find_alias_matches=lambda *args, **kwargs: [
            {"alias_type": "alias", "alias": title, "entity_id": PLACE, "entity": entity},
        ],
        chunks_for_entities=lambda ids, **kwargs: {eid: (row,) for eid in ids},
    )
    return repo, entity, row


@pytest.mark.parametrize(("dlc", "label"), [
    (False, "宁姆格福"), (False, "地下区域·第12处"), (True, "幽影之地·第2处"), (True, "Mist Hut"),
])
def test_exact_place_uses_its_own_original_name_from_the_batch_only(dlc, label):
    repo, entity, row = place_entry(dlc=dlc, label=label)
    reader = ExactRetriever(repo)
    hit, = reader.retrieve("薄雾小屋")
    restricted, = reader.retrieve(SearchRequest("薄雾小屋", allow_local_descriptions=False))
    assert hit.evidence_ids == (row["evidence_id"],)
    assert hit.entity_id == restricted.entity_id == PLACE
    assert hit.diagnostics["name_zh"] == entity["name_zh"]
    assert hit.raw_score == restricted.raw_score
    assert not restricted.evidence_ids


@pytest.mark.parametrize(("target", "change"), [
    ("manifest", {"active_build_id": "foreign"}), ("manifest", {"profile": "public-demo"}),
    ("manifest", {"game_version": "1.16"}), ("manifest", {"options": {"detail_game_version": "1.16"}}),
    ("manifest", {"dataset_id": "mod"}), ("manifest", {"overlay_base": {}}),
    ("repo", {"public_only": True}), ("repo", {"is_mod_guide": True}), ("repo", {"_overlay_mode": True}),
    ("entity", {"entity_id": "er:place:31822"}), ("entity", {"game_id": "Place:31822"}),
    ("entity", {"verification_status": "unverified"}), ("entity", {"withdrawn": True}),
    ("entity", {"build_id": "foreign"}), ("entity", {"subcategory": "dungeon"}),
    ("entity", {"name_zh": "薄雾小屋（古老）"}), ("entity", {"name_zh": "薄雾小屋（Other Hut）"}),
    ("entity", {"name_zh": "薄雾小屋（幽影之地）"}), ("entity", {"name_zh": "薄雾小屋北（宁姆格福）"}),
    ("chunk", {"entity_ids": [PLACE, "er:place:31822"]}), ("chunk", {"owner_entity_id": "er:place:31822"}),
    ("chunk", {"build_id": "foreign"}), ("chunk", {"is_dlc": 1}), ("chunk", {"game_version": "1.16"}),
    ("chunk", {"evidence_strength": "indirect"}), ("chunk", {"evidence_kind": "fact"}),
    ("chunk", {"availability": "partial"}), ("chunk", {"evidence_id": None}),
    ("chunk", {"document_ids": ["zhocn:place:31822"]}), ("chunk", {"document_spans": []}),
    ("chunk", {"content_hash": "sha256:" + "0" * 64}), ("chunk", {"text": ""}),
    ("chunk", {"text": "薄雾小屋\n别处的说明"}), ("chunk", {"title": "薄雾小屋的守卫"}),
    ("chunk", {"sources": []}), ("chunk", {"sources": [None]}),
    ("source", {"table": "PlaceName.fmg+GoodsName.fmg"}), ("source", {"record_ids": ["31822"]}),
    ("source", {"record_ids": ["31821", "31822"]}), ("source", {"revision": ""}),
    ("source", {"is_dlc": 1}), ("source", {"game_version": "1.16"}),
    ("source", {"build_id": "foreign"}), ("source", {"member_id": "er:place:31822"}),
    ("source", {"dataset": "eldenring-local-game"}), ("source", {"file": "zhocn/item_dlc02.msgbnd.dcx"}),
    ("source", {"uses": ["public"]}), ("source", {"revoked": True}),
])
def test_place_suffix_does_not_relax_record_ownership_or_scope(target, change):
    repo, entity, row = place_entry()
    records = {"manifest": repo.manifest, "repo": vars(repo), "entity": entity, "chunk": row,
               "source": row["sources"][0]}
    records[target].update(change)
    assert ExactRetriever(repo)._evidence_ids(PLACE, entity, chunks=(row,)) == ()


def test_missing_or_ambiguous_place_text_never_borrows_from_another_scope():
    repo, entity, dlc = place_entry(dlc=True, label="幽影之地")
    _, _, base = place_entry()
    reader = ExactRetriever(repo)
    for rows in ((), ({"evidence_id": "only-id"},), (base,), (dlc, base), ({**dlc, "is_dlc": None},),
                 ({**dlc, "sources": dlc["sources"] + base["sources"]},)):
        assert reader._evidence_ids(PLACE, entity, chunks=rows) == ()

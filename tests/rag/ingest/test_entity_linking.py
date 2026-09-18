from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from elden_rag.domain.evidence import DocumentSpan, EvidenceChunk
from elden_rag.domain.p0 import DocumentSource, Entity, SourceRef
from elden_rag.ingest import P0Adapter
from elden_rag.ingest.chunking import ChunkBuilder, ChunkingConfig
from elden_rag.ingest.entity_linking import EntityLinker, write_link_build
from elden_rag.ingest.relation_candidates import (
    RelationCandidateReview,
    build_relation_candidates,
    write_relation_candidates,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_VERSION = "sha256:" + "a" * 64


def _source_ref() -> SourceRef:
    return SourceRef(
        source_id="fixture",
        kind="fact",
        path="fixture.jsonl",
        revision="fixture-v1",
        captured_at=date(2026, 9, 12),
        game_version="test",
        license="test-only",
        usage_restrictions="test-only",
    )


def _entity(
    entity_id: str,
    name: str,
    *,
    game_id: str | None = None,
    entity_type: str = "character",
    is_dlc: bool = False,
    aliases: tuple[str, ...] = (),
    evidence_aliases: tuple[str, ...] = (),
    evidence_document_ids: tuple[str, ...] = (),
    identity_primary: bool = False,
    identity_id: str | None = None,
    form_id: str | None = None,
) -> Entity:
    return Entity.model_validate(
        {
            "schema_version": 1,
            "entity_id": entity_id,
            "game_id": game_id,
            "entity_type": entity_type,
            "subcategory": "fixture",
            "name_zh": name,
            "name_en": None,
            "aliases": aliases,
            "identity_id": identity_id,
            "form_id": form_id,
            "identity_primary": identity_primary,
            "shared_aliases": aliases if identity_primary else (),
            "form_aliases": evidence_aliases if form_id else (),
            "evidence_aliases": evidence_aliases,
            "evidence_document_ids": evidence_document_ids,
            "is_dlc": is_dlc,
            "description": None,
            "verification_status": (
                "verified_by_game_id" if game_id else "verified_game_text_identity_without_standalone_npc_id"
            ),
            "source_refs": [_source_ref()],
        }
    )


def _chunk(
    text: str,
    *,
    document_id: str = "fixture:dialogue:1",
    table: str = "TalkMsg.fmg",
    record_id: str = "1",
    is_dlc: bool | None = False,
) -> EvidenceChunk:
    suffix = hashlib.sha256(f"{document_id}\0{text}".encode()).hexdigest()[:32]
    source = DocumentSource(
        dataset="fixture",
        file="fixture.json",
        license="test-only",
        record_ids=(record_id,),
        repository_url=None,
        revision="fixture-v1",
        table=table,
        url="",
    )
    return EvidenceChunk(
        evidence_id=f"evidence:{suffix}",
        chunk_id=f"chunk:{suffix}",
        content_type="dialogue",
        category="fixture",
        subcategory="fixture",
        title=text,
        text=text,
        language="zh-CN",
        document_ids=(document_id,),
        document_spans=(DocumentSpan(document_id=document_id, document_sequence=0, start=0, end=len(text)),),
        sequence_index=0,
        sequence_count=1,
        scene_id=None,
        speaker=None,
        sources=(source,),
        game_version="test",
        data_version=DATA_VERSION,
        rule_version="fixture-v1",
        content_hash="sha256:" + hashlib.sha256(text.encode()).hexdigest(),
        is_dlc=is_dlc,
        publicly_releasable=False,
    )


def test_stable_game_id_wins_without_same_name_merge() -> None:
    entities = (
        _entity("er:goods:100", "同名道具", game_id="Goods:100", entity_type="item"),
        _entity("er:goods:101", "同名道具", game_id="Goods:101", entity_type="item"),
    )
    chunk = _chunk(
        "同名道具的说明", document_id="zhocn:goods:100", table="GoodsName.fmg+GoodsCaption.fmg", record_id="100"
    )

    linked, diagnostic = EntityLinker(entities).link_chunk(chunk)

    assert linked.entity_ids == ("er:goods:100",)
    assert diagnostic.links[0].method == "stable_game_id"
    assert diagnostic.conflicts[0].reason == "ambiguous_exact_term"


def test_identity_form_and_dlc_terms_do_not_cross_link() -> None:
    entities = (
        _entity(
            "er:npc:1", "碎星拉塔恩", game_id="Npc:1", aliases=("拉塔恩",),
            evidence_aliases=("拉塔恩",), identity_primary=True, identity_id="er:identity:radahn", form_id="base"
        ),
        _entity(
            "er:npc:2", "约定之王拉塔恩", game_id="Npc:2", is_dlc=True,
            evidence_aliases=("约定之王拉塔恩",), identity_id="er:identity:radahn", form_id="consort"
        ),
    )
    linker = EntityLinker(entities)

    base, _ = linker.link_chunk(_chunk("拉塔恩", is_dlc=False))
    generic_dlc, diagnostic = linker.link_chunk(_chunk("拉塔恩", document_id="fixture:dlc:1", is_dlc=True))
    precise_dlc, _ = linker.link_chunk(_chunk("约定之王拉塔恩", document_id="fixture:dlc:2", is_dlc=True))

    assert base.entity_ids == ("er:npc:1",)
    assert not generic_dlc.entity_ids
    assert diagnostic.status == "conflict"
    assert diagnostic.conflicts[0].reason == "content_scope_mismatch"
    assert precise_dlc.entity_ids == ("er:npc:2",)


def test_reviewed_document_anchor_is_stronger_than_scope_filter() -> None:
    entity = _entity(
        "er:identity:miquella", "米凯拉", evidence_aliases=("米凯拉",),
        evidence_document_ids=("fixture:dlc:anchor",), identity_primary=True,
        identity_id="er:identity:miquella"
    )

    linked, diagnostic = EntityLinker((entity,)).link_chunk(
        _chunk("关于米凯拉", document_id="fixture:dlc:anchor", is_dlc=True)
    )

    assert linked.entity_ids == (entity.entity_id,)
    assert diagnostic.links[0].method == "reviewed_document_anchor"


def test_cooccurrence_candidates_are_isolated_and_non_people_are_ignored() -> None:
    entities = (
        _entity("er:npc:1", "人物甲", game_id="Npc:1"),
        _entity("er:npc:2", "人物乙", game_id="Npc:2", entity_type="boss"),
        _entity("er:weapon:3", "武器丙", game_id="Weapon:3", entity_type="weapon"),
    )
    linked = EntityLinker(entities).build((_chunk("人物甲与人物乙拿着武器丙"),))

    result = build_relation_candidates(linked.chunks, entities, (), linked.report)

    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.status == "unconfirmed"
    assert candidate.evidence_strength == "cooccurrence"
    assert candidate.proposed_relationship_type is None
    assert result.report.confirmed_relationships == 0


def test_manual_approval_requires_a_separately_validated_formal_proposal() -> None:
    with pytest.raises(ValidationError, match="separately validated proposal"):
        RelationCandidateReview(
            candidate_id="relation-candidate:" + "a" * 32,
            decision="approved_for_p0_review",
            reviewer="human",
            reviewed_at=datetime.now(UTC),
            note="需要进入 P0 人工审核",
        )


def test_writers_are_atomic_and_hashes_match(tmp_path: Path) -> None:
    entities = (_entity("er:npc:1", "人物甲", game_id="Npc:1"),)
    linked = EntityLinker(entities).build((_chunk("人物甲"),), build_id="p1-" + "a" * 16)
    relations = build_relation_candidates(linked.chunks, entities, (), linked.report)

    write_link_build(linked, tmp_path)
    write_relation_candidates(relations, tmp_path)

    assert hashlib.sha256((tmp_path / "linked-chunks.jsonl").read_bytes()).hexdigest() == linked.report.linked_chunks_sha256
    assert hashlib.sha256((tmp_path / "link-diagnostics.jsonl").read_bytes()).hexdigest() == linked.report.diagnostics_sha256
    assert hashlib.sha256((tmp_path / "relation-candidates.jsonl").read_bytes()).hexdigest() == relations.report.relation_candidates_sha256
    assert not list(tmp_path.rglob("*.tmp"))


def test_link_and_candidate_artifacts_match_json_schemas() -> None:
    entities = (
        _entity("er:npc:1", "人物甲", game_id="Npc:1"),
        _entity("er:npc:2", "人物乙", game_id="Npc:2"),
    )
    linked = EntityLinker(entities).build((_chunk("人物甲与人物乙"),))
    relations = build_relation_candidates(linked.chunks, entities, (), linked.report)
    diagnostic_schema = json.loads(
        (REPO_ROOT / "schemas" / "rag" / "link-diagnostic.schema.json").read_text(encoding="utf-8")
    )
    candidate_schema = json.loads(
        (REPO_ROOT / "schemas" / "rag" / "relation-candidate.schema.json").read_text(encoding="utf-8")
    )
    review_schema = json.loads(
        (REPO_ROOT / "schemas" / "rag" / "relation-candidate-review.schema.json").read_text(encoding="utf-8")
    )

    Draft202012Validator.check_schema(diagnostic_schema)
    Draft202012Validator.check_schema(candidate_schema)
    Draft202012Validator.check_schema(review_schema)
    Draft202012Validator(diagnostic_schema).validate(linked.diagnostics[0].model_dump(mode="json"))
    Draft202012Validator(candidate_schema).validate(relations.candidates[0].model_dump(mode="json"))


def test_full_corpus_is_deterministic_and_preserves_p0_inputs() -> None:
    snapshot = P0Adapter(
        p0_root=REPO_ROOT / "data" / "p0",
        documents_path=REPO_ROOT / "data" / "normalized" / "documents.jsonl",
        schema_path=REPO_ROOT / "schemas" / "p0.schema.json",
    ).load()
    before = {item.path: (item.sha256, item.mtime_ns) for item in snapshot.report.input_manifest.files}
    document_input = next(item for item in snapshot.report.input_manifest.files if item.role == "documents")
    chunks = ChunkBuilder(
        config=ChunkingConfig.from_toml(REPO_ROOT / "config" / "rag" / "chunking.toml"),
        data_version=f"sha256:{document_input.sha256}",
    ).build(snapshot.documents)
    linker = EntityLinker(snapshot.entities)

    first = linker.build(chunks.chunks, build_id=chunks.report.build_id)
    second = linker.build(chunks.chunks, build_id=chunks.report.build_id)
    relations = build_relation_candidates(first.chunks, snapshot.entities, snapshot.relationships, first.report)

    assert first.model_dump_json() == second.model_dump_json()
    assert first.report.chunks == 13988
    assert first.report.linked_chunks == 11491
    assert first.report.links == 17258
    assert first.report.conflict_chunks == 3875
    assert relations.report.candidate_relations == 383
    assert relations.report.confirmed_relationships == 22
    assert all(candidate.status == "unconfirmed" for candidate in relations.candidates)
    by_document = {
        document_id: chunk
        for chunk in first.chunks
        for document_id in chunk.document_ids
    }
    boundaries = {
        "zhocn:npc:904730000": ("er:npc:904730000", {"er:npc:905220000", "er:npc:905220001"}),
        "zhocn-dlc:npc:905220000": ("er:npc:905220000", {"er:npc:904730000"}),
        "zhocn-dlc:npc:905220001": ("er:npc:905220001", {"er:npc:904730000"}),
        "zhocn:npc:110600": ("er:npc:110600", {"er:npc:110610"}),
        "zhocn:npc:110610": ("er:npc:110610", {"er:npc:110600"}),
        "zhocn:weapon:1010000": ("er:weapon:1010000", {"er:npc:902100300"}),
    }
    for document_id, (required, forbidden) in boundaries.items():
        assert required in by_document[document_id].entity_ids
        assert forbidden.isdisjoint(by_document[document_id].entity_ids)
    after_snapshot = P0Adapter(
        p0_root=REPO_ROOT / "data" / "p0",
        documents_path=REPO_ROOT / "data" / "normalized" / "documents.jsonl",
        schema_path=REPO_ROOT / "schemas" / "p0.schema.json",
    ).load()
    after = {item.path: (item.sha256, item.mtime_ns) for item in after_snapshot.report.input_manifest.files}
    assert before == after

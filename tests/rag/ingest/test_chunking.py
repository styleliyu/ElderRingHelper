from __future__ import annotations

import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from elden_rag.domain.p0 import TextDocument
from elden_rag.ingest import P0Adapter
from elden_rag.ingest.chunking import (
    AtomicRules,
    ChunkBuilder,
    ChunkingConfig,
    DialogueRules,
    write_build,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_VERSION = "sha256:" + "a" * 64


def _config(
    *, atomic_max: int = 800, atomic_overlap: int = 80, messages: int = 8
) -> ChunkingConfig:
    return ChunkingConfig(
        schema_version=1,
        rule_version="test-rule-v1",
        publicly_releasable=False,
        atomic=AtomicRules(max_chars=atomic_max, overlap_chars=atomic_overlap),
        dialogue=DialogueRules(
            scene_suffix_digits=3,
            max_messages=messages,
            max_chars=320,
            overlap_messages=1,
        ),
    )


def _document(
    document_id: str,
    *,
    table: str,
    text: str = "测试文本",
    record_id: str = "1000",
    is_dlc: bool | None = False,
) -> TextDocument:
    metadata: dict[str, object] = {"game_text_id": record_id}
    if is_dlc is not None:
        metadata["is_dlc"] = is_dlc
    return TextDocument.model_validate(
        {
            "schema_version": 1,
            "id": document_id,
            "category": "测试分类",
            "subcategory": "测试子类",
            "language": "zh-CN",
            "title": f"标题 {document_id}",
            "text": text,
            "metadata": metadata,
            "source": {
                "dataset": "fixture",
                "file": "fixture.msgbnd.dcx",
                "license": "test-only",
                "record_ids": [record_id],
                "repository_url": None,
                "revision": "fixture-v1",
                "table": table,
                "url": "",
            },
        }
    )


def test_content_types_are_driven_by_source_semantics() -> None:
    documents = [
        _document("item", table="GoodsName.fmg+GoodsCaption.fmg"),
        _document("dialogue", table="TalkMsg.fmg"),
        _document("world", table="EventTextForTalk.fmg"),
        _document("cutscene", table="MovieSubtitle.fmg"),
        _document("tutorial", table="TutorialTitle.fmg+TutorialBody.fmg"),
        _document("loading", table="LoadingTitle.fmg+LoadingText.fmg"),
        _document("location", table="PlaceName.fmg"),
        _document("character", table="NpcName.fmg"),
        _document("other", table="classes"),
    ]

    build = ChunkBuilder(config=_config(), data_version=DATA_VERSION).build(documents)

    assert {chunk.content_type for chunk in build.chunks} == {
        "item_description",
        "dialogue",
        "world_text",
        "cutscene",
        "tutorial",
        "loading_text",
        "location",
        "character_profile",
        "other",
    }


def test_convergence_source_types_keep_names_and_bound_profiles_out_of_other() -> None:
    for table, category, expected in (
        ("NpcName", "法魂词条", "character_profile"),
        ("PlaceName", "法魂词条", "location"),
        ("NpcParam", "法魂人物参数", "character_profile"),
        ("EMEVD", "法魂人物参数", "character_profile"),
        ("WorldMapPointParam", "法魂地点参数", "location"),
        ("BonfireWarpParam", "法魂地点参数", "location"),
        ("UnrelatedParam", "法魂人物参数", "other"),
        ("EMEVD", "未核验脚本", "other"),
    ):
        doc = _document("mod-source", table=table).model_copy(update={
            "category": category, "metadata": {"dataset_id": "convergence"},
        })
        assert ChunkBuilder._content_type(doc) == expected
    foreign = doc.model_copy(update={"category": "法魂人物参数", "metadata": {"dataset_id": "other"}})
    assert ChunkBuilder._content_type(foreign) == "other"


def test_item_description_stays_atomic() -> None:
    text = "物品标题\n\n" + "一段完整描述。" * 50
    document = _document("item:atomic", table="GoodsName.fmg+GoodsCaption.fmg", text=text)

    build = ChunkBuilder(config=_config(), data_version=DATA_VERSION).build([document])

    assert len(build.chunks) == 1
    assert build.chunks[0].text == text
    assert build.chunks[0].document_spans[0].start == 0
    assert build.chunks[0].document_spans[0].end == len(text)
    assert not build.chunks[0].overlap_document_ids


def test_long_atomic_text_uses_sentence_boundary_and_bounded_overlap() -> None:
    text = "".join(f"第{i}句保留完整边界。" for i in range(60))
    document = _document("long:1", table="locations", text=text)

    build = ChunkBuilder(
        config=_config(atomic_max=200, atomic_overlap=20), data_version=DATA_VERSION
    ).build([document])

    assert len(build.chunks) > 1
    for index, chunk in enumerate(build.chunks):
        span = chunk.document_spans[0]
        assert chunk.text == text[span.start : span.end]
        assert len(chunk.text) <= 200
        assert chunk.text.endswith("。")
        assert bool(chunk.overlap_document_ids) is (index > 0)
    for previous, current in zip(build.chunks, build.chunks[1:]):
        assert current.document_spans[0].start < previous.document_spans[0].end
        assert previous.document_spans[0].end - current.document_spans[0].start <= 20


def test_dialogue_is_grouped_by_scene_with_order_and_one_message_overlap() -> None:
    documents = [
        _document(
            f"dialogue:{index}",
            table="TalkMsg.fmg",
            text=f"第{index}句",
            record_id=str(100100000 + index * 10),
        )
        for index in range(10)
    ]

    build = ChunkBuilder(config=_config(messages=4), data_version=DATA_VERSION).build(documents)

    assert len(build.chunks) == 3
    assert [span.document_sequence for span in build.chunks[0].document_spans] == [0, 1, 2, 3]
    assert [span.document_sequence for span in build.chunks[1].document_spans] == [3, 4, 5, 6]
    assert [span.document_sequence for span in build.chunks[2].document_spans] == [6, 7, 8, 9]
    assert build.chunks[1].overlap_document_ids == ("dialogue:3",)
    assert build.chunks[2].overlap_document_ids == ("dialogue:6",)
    assert build.chunks[0].speaker is None
    assert all(chunk.sequence_count == 3 for chunk in build.chunks)


def test_dialogue_scene_prefix_prevents_unrelated_merge() -> None:
    documents = [
        _document("scene:a", table="TalkMsg.fmg", record_id="100100000"),
        _document("scene:b", table="TalkMsg.fmg", record_id="100101000"),
    ]

    chunks = ChunkBuilder(config=_config(), data_version=DATA_VERSION).build(documents).chunks

    assert len(chunks) == 2
    assert chunks[0].scene_id != chunks[1].scene_id


def test_double_build_is_logically_identical_and_schema_valid() -> None:
    documents = [
        _document("stable:1", table="GoodsName.fmg", text="稳定内容"),
        _document("stable:2", table="EventTextForMap.fmg", text="地图内容"),
    ]
    builder = ChunkBuilder(config=_config(), data_version=DATA_VERSION)

    first = builder.build(documents)
    second = builder.build(documents)

    assert first.model_dump_json() == second.model_dump_json()
    schema = json.loads(
        (REPO_ROOT / "schemas" / "rag" / "chunk.schema.json").read_text(encoding="utf-8")
    )
    validator = Draft202012Validator(schema)
    for chunk in first.chunks:
        validator.validate(chunk.model_dump(mode="json"))


def test_only_exact_chunk_identity_is_deduplicated() -> None:
    document = _document("duplicate:1", table="GoodsName.fmg", text="同一来源同一内容")

    build = ChunkBuilder(config=_config(), data_version=DATA_VERSION).build(
        [document, document]
    )

    assert len(build.chunks) == 1
    assert build.report.deduplication_strategy == "exact_chunk_identity"
    assert build.report.deduplicated_chunks == 1


def test_artifact_writer_matches_report_hash(tmp_path: Path) -> None:
    build = ChunkBuilder(config=_config(), data_version=DATA_VERSION).build(
        [_document("write:1", table="GoodsName.fmg", text="写入内容")]
    )

    build_dir = write_build(build, tmp_path)
    chunks_path = build_dir / "chunks.jsonl"
    report_path = build_dir / "reports" / "chunk-quality.json"

    assert hashlib.sha256(chunks_path.read_bytes()).hexdigest() == build.report.chunks_sha256
    assert json.loads(report_path.read_text(encoding="utf-8"))["build_id"] == build.report.build_id
    assert not list(build_dir.rglob("*.tmp"))


def test_full_corpus_double_build_has_complete_provenance_and_no_anomalies() -> None:
    snapshot = P0Adapter(
        p0_root=REPO_ROOT / "data" / "p0",
        documents_path=REPO_ROOT / "data" / "normalized" / "documents.jsonl",
        schema_path=REPO_ROOT / "schemas" / "p0.schema.json",
    ).load()
    document_input = next(
        item for item in snapshot.report.input_manifest.files if item.role == "documents"
    )
    builder = ChunkBuilder(
        config=ChunkingConfig.from_toml(REPO_ROOT / "config" / "rag" / "chunking.toml"),
        data_version=f"sha256:{document_input.sha256}",
    )

    first = builder.build(snapshot.documents)
    second = builder.build(snapshot.documents)

    assert first.model_dump_json() == second.model_dump_json()
    assert first.report.source_documents == 19618
    assert first.report.chunks == 13988
    assert first.report.counts_by_type["dialogue"] == 2246
    assert first.report.counts_by_type["item_description"] == 8919
    assert first.report.counts_by_type["other"] == 10
    assert first.report.overlap_chunks == 119
    assert not first.report.anomalies
    assert all(chunk.document_ids and chunk.sources for chunk in first.chunks)
    assert all(not chunk.entity_ids for chunk in first.chunks)
    assert all(not chunk.publicly_releasable for chunk in first.chunks)

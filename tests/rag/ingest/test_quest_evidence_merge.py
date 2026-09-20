from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from elden_rag.domain.p0 import (
    QuestFieldEvidence,
    QuestStage,
    QuestTransition,
    Questline,
    SourceRef,
)
from elden_rag.ingest.quest_evidence_merge import (
    merge_quest_evidence,
    write_quest_evidence_merge,
)
from elden_rag.ingest.quest_script_evidence import extract_script_evidence


CAPTURED = date(2026, 9, 20)


def _source(path: str, source_id: str = "fixture-guide") -> SourceRef:
    return SourceRef(
        source_id=source_id,
        kind="fact",
        path=path,
        revision="a" * 40,
        captured_at=CAPTURED,
        game_version=None,
        license="MIT",
        usage_restrictions="fixture only",
    )


def _evidence(token: str, field_path: str, source: SourceRef, level: str = "guide") -> QuestFieldEvidence:
    return QuestFieldEvidence(
        evidence_id=f"er:quest-evidence:{token}-{field_path.replace('_', '-')}",
        field_path=field_path,
        level=level,
        source_refs=(source,),
    )


def _skeleton() -> tuple[Questline, tuple[QuestStage, ...], tuple[QuestTransition, ...]]:
    guide = _source("fixture/guide.json")
    quest_id = "er:quest:sample"
    stage_a = f"{quest_id}:stage:s1"
    stage_b = f"{quest_id}:stage:s2"
    questline = Questline(
        schema_version=1,
        quest_id=quest_id,
        name_en="Sample quest",
        character_names=("Sample NPC",),
        scope="base_game",
        source_refs=(guide,),
        field_evidence=(
            _evidence("quest", "name_en", guide),
            _evidence("quest", "character_names", guide),
            _evidence("quest", "scope", guide, "reviewed_derivation"),
        ),
    )
    stages = (
        QuestStage(
            schema_version=1,
            stage_id=stage_a,
            quest_id=quest_id,
            display_order=1,
            title_en="Start",
            script_verification_status="unverified",
            source_refs=(guide,),
            field_evidence=(
                _evidence("stage-a", "display_order", guide, "reviewed_derivation"),
                _evidence("stage-a", "title_en", guide),
                _evidence("stage-a", "script_verification_status", guide, "reviewed_derivation"),
            ),
        ),
        QuestStage(
            schema_version=1,
            stage_id=stage_b,
            quest_id=quest_id,
            display_order=2,
            title_en="Finish",
            script_verification_status="unverified",
            source_refs=(guide,),
            field_evidence=(
                _evidence("stage-b", "display_order", guide, "reviewed_derivation"),
                _evidence("stage-b", "title_en", guide),
                _evidence("stage-b", "script_verification_status", guide, "reviewed_derivation"),
            ),
        ),
    )
    transitions = (
        QuestTransition(
            schema_version=1,
            transition_id="er:quest-transition:sample.t01",
            quest_id=quest_id,
            from_stage_id=stage_a,
            to_stage_id=stage_b,
            transition_type="normal",
            source_refs=(guide,),
            field_evidence=(
                _evidence("transition", "from_stage_id", guide, "reviewed_derivation"),
                _evidence("transition", "to_stage_id", guide, "reviewed_derivation"),
                _evidence("transition", "transition_type", guide, "reviewed_derivation"),
            ),
        ),
    )
    return questline, stages, transitions


def _script_build():
    script = _source("map/m10/event.esd.xml", "fixture-script")
    evidence = extract_script_evidence(
        [
            {
                "operation_id": "read-1",
                "operation_kind": "condition_read",
                "script_path": script.path,
                "script_sha256": "b" * 64,
                "script_location": "event:1:instruction:1",
                "internal_ref": "flag:100",
                "operator": "is_true",
            },
            {
                "operation_id": "write-1",
                "operation_kind": "state_write",
                "script_path": script.path,
                "script_sha256": "b" * 64,
                "script_location": "event:1:instruction:2",
                "internal_ref": "flag:101",
                "operator": "set",
                "value": True,
            },
            {
                "operation_id": "dialogue-1",
                "operation_kind": "dialogue_ref",
                "script_path": script.path,
                "script_sha256": "b" * 64,
                "script_location": "event:1:instruction:3",
                "talk_msg_id": "100",
            },
        ],
        dialogue_documents={"100": "doc:talk:100"},
    )
    return evidence, script


def test_unavailable_script_input_preserves_full_skeleton_and_audits_graph() -> None:
    questline, stages, transitions = _skeleton()
    build = merge_quest_evidence((questline,), stages, transitions)

    assert build.report["status"] == "passed"
    assert build.report["coverage"]["stages_without_script_evidence"] == 2
    assert build.report["branches"]["endpoint_errors"] == 0
    assert build.report["boundaries"]["guide_fields_upgraded"] is False
    assert build.stages == stages
    assert build.dialogue_links == ()


def test_explicit_script_mapping_adds_facts_without_overwriting_guide_fields() -> None:
    questline, stages, transitions = _skeleton()
    script_build, script = _script_build()
    stage_id = stages[0].stage_id
    stage_map = {
        record.evidence_id: stage_id
        for record in script_build.records
    }

    build = merge_quest_evidence(
        (questline,),
        stages,
        transitions,
        script_build=script_build,
        stage_by_evidence_id=stage_map,
        script_source_refs={script.path: script},
    )

    merged = build.stages[0]
    assert merged.title_en == stages[0].title_en
    assert merged.script_verification_status == "partial"
    assert len(merged.conditions) == 1
    assert len(merged.state_changes) == 1
    assert len(build.dialogue_links) == 1
    assert build.dialogue_links[0].speaker_attribution == "unknown"
    assert build.report["counts"]["merged_script_records"] == 3
    assert build.report["evidence_levels"]["game_script"] > 0
    assert build.report["boundaries"]["guide_fields_upgraded"] is False


def test_unmapped_and_missing_source_records_are_isolated() -> None:
    questline, stages, transitions = _skeleton()
    script_build, _script = _script_build()
    build = merge_quest_evidence(
        (questline,),
        stages,
        transitions,
        script_build=script_build,
        stage_by_evidence_id={script_build.records[0].evidence_id: "er:quest:missing:stage:s1"},
    )

    assert all(not stage.conditions and not stage.state_changes for stage in build.stages)
    assert build.report["script_records"]["unmapped"] == 3
    assert {item.code for item in build.issues} >= {"stage_unmapped"}


def test_writer_is_deterministic(tmp_path: Path) -> None:
    questline, stages, transitions = _skeleton()
    build = merge_quest_evidence((questline,), stages, transitions)
    upstream = {"build_fingerprint": "sha256:upstream", "source_revisions": {"fixture": "a"}}
    first = write_quest_evidence_merge(
        build,
        output_root=tmp_path / "a",
        upstream_report=upstream,
    )
    second = write_quest_evidence_merge(
        build,
        output_root=tmp_path / "b",
        upstream_report=upstream,
    )

    assert first["build_fingerprint"] == second["build_fingerprint"]
    for filename in (
        "questlines.jsonl",
        "quest_stages.jsonl",
        "quest_transitions.jsonl",
        "quest_dialogue_links.jsonl",
        "quest_script_evidence.jsonl",
        "quest_evidence_issues.jsonl",
        "quality_report.json",
    ):
        assert (tmp_path / "a" / filename).read_bytes() == (tmp_path / "b" / filename).read_bytes()

    report = json.loads((tmp_path / "a" / "quality_report.json").read_text(encoding="utf-8"))
    assert not any("D:\\" in json.dumps(report, ensure_ascii=False) for _ in [0])

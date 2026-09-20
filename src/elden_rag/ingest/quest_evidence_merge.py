"""Merge optional script evidence into the P3 questline skeleton.

The P2 parser deliberately stops at parser-neutral records.  This module is
the next, still explicit, boundary: a script record can become a quest fact
only when a caller supplies both a stage mapping and a typed source reference.
Missing mappings, source metadata, and conflicts are retained as audit issues
and never guessed through.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

from elden_rag.domain.p0 import (
    QuestCondition,
    QuestDialogueLink,
    QuestFieldEvidence,
    QuestStage,
    QuestStateChange,
    QuestTransition,
    Questline,
    SourceRef,
)

from .quest_script_attribution import (
    DialogueAttributionBuild,
    QuestDialogueAttribution,
    attribute_dialogue_evidence,
)
from .quest_script_evidence import ScriptEvidenceBuild, ScriptEvidenceRecord


_EVIDENCE_LEVELS = ("guide", "game_script", "reviewed_derivation", "unknown")
_CONDITION_OPERATORS = {
    "is_true",
    "is_false",
    "equals",
    "not_equals",
    "greater_or_equal",
    "less_or_equal",
    "unknown",
}
_STATE_OPERATIONS = {"set", "clear", "increment", "decrement", "assign", "unknown"}


class QuestEvidenceMergeError(ValueError):
    """Raised when a merge input is structurally invalid."""


@dataclass(frozen=True)
class QuestEvidenceMergeIssue:
    code: str
    record_id: str
    quest_id: str | None
    stage_id: str | None
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "record_id": self.record_id,
            "quest_id": self.quest_id,
            "stage_id": self.stage_id,
            "message": self.message,
        }


@dataclass(frozen=True)
class QuestEvidenceMergeBuild:
    questlines: tuple[Questline, ...]
    stages: tuple[QuestStage, ...]
    transitions: tuple[QuestTransition, ...]
    dialogue_links: tuple[QuestDialogueLink, ...]
    script_records: tuple[ScriptEvidenceRecord, ...]
    issues: tuple[QuestEvidenceMergeIssue, ...]
    report: Mapping[str, Any]


def _digest(*values: object) -> str:
    material = json.dumps(values, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]


def _unique_refs(values: Iterable[SourceRef]) -> tuple[SourceRef, ...]:
    return tuple(
        sorted(
            {
                (item.source_id, item.path, item.revision): item
                for item in values
            }.values(),
            key=lambda item: (item.source_id, item.path, item.revision),
        )
    )


def _source_ref_for_record(
    record: ScriptEvidenceRecord,
    source_refs: Mapping[str, SourceRef],
) -> SourceRef | None:
    value = source_refs.get(record.script_path)
    if value is None:
        return None
    return SourceRef.model_validate(value)


def _evidence(
    token: str,
    field_path: str,
    source_ref: SourceRef,
) -> QuestFieldEvidence:
    return QuestFieldEvidence(
        evidence_id=f"er:quest-evidence:script-{token}-{field_path.replace('_', '-')}"[:128],
        field_path=field_path,
        level="game_script",
        source_refs=(source_ref,),
        note="由显式脚本记录合并；未推断阶段归属或用户可读解释。",
    )


def _condition_from_record(
    record: ScriptEvidenceRecord,
    source_ref: SourceRef,
) -> QuestCondition:
    token = _digest(record.evidence_id, record.operation_kind, record.internal_ref)
    operator = record.operator if record.operator in _CONDITION_OPERATORS else "unknown"
    values: dict[str, Any] = {
        "condition_id": f"er:quest-condition:script-{token}",
        "condition_type": "event_flag" if record.internal_ref else "unknown",
        "operator": operator,
        "internal_ref": record.internal_ref,
        "field_evidence": [
            _evidence(token, "condition_type", source_ref),
        ],
    }
    if record.internal_ref:
        values["field_evidence"].append(_evidence(token, "internal_ref", source_ref))
    if operator != "unknown":
        values["field_evidence"].append(_evidence(token, "operator", source_ref))
    if record.value is not None:
        values["expected_value"] = record.value
        values["field_evidence"].append(_evidence(token, "expected_value", source_ref))
    return QuestCondition.model_validate(values)


def _state_change_from_record(
    record: ScriptEvidenceRecord,
    source_ref: SourceRef,
) -> QuestStateChange:
    token = _digest(record.evidence_id, record.operation_kind, record.internal_ref)
    operation = record.operator if record.operator in _STATE_OPERATIONS else "unknown"
    values: dict[str, Any] = {
        "state_change_id": f"er:quest-state:script-{token}",
        "state_type": "event_flag" if record.internal_ref else "unknown",
        "operation": operation,
        "internal_ref": record.internal_ref,
        "field_evidence": [
            _evidence(token, "state_type", source_ref),
            _evidence(token, "operation", source_ref),
        ],
    }
    if record.internal_ref:
        values["field_evidence"].append(_evidence(token, "internal_ref", source_ref))
    if record.value is not None:
        values["resulting_value"] = record.value
        values["field_evidence"].append(_evidence(token, "resulting_value", source_ref))
    return QuestStateChange.model_validate(values)


def _dialogue_link(
    link: QuestDialogueAttribution,
    source_ref: SourceRef,
) -> QuestDialogueLink:
    token = _digest(link.evidence_id, link.stage_id, link.document_id)
    level = "reviewed_derivation" if link.evidence_level == "reviewed_derivation" else "game_script"
    evidence = [
        QuestFieldEvidence(
            evidence_id=f"er:quest-evidence:script-{token}-stage-id",
            field_path="stage_id",
            level=level,
            source_refs=(source_ref,),
            note="阶段归属来自显式脚本证据映射。",
        ),
        QuestFieldEvidence(
            evidence_id=f"er:quest-evidence:script-{token}-document-id",
            field_path="document_id",
            level=level,
            source_refs=(source_ref,),
            note="对话文档 ID 来自精确 TalkMsg 索引。",
        ),
        QuestFieldEvidence(
            evidence_id=f"er:quest-evidence:script-{token}-speaker-attribution",
            field_path="speaker_attribution",
            level=level,
            source_refs=(source_ref,),
            note="说话者归属状态保持脚本绑定结果；未知不会猜测角色。",
        ),
    ]
    if link.speaker_entity_id is not None:
        evidence.append(
            QuestFieldEvidence(
                evidence_id=f"er:quest-evidence:script-{token}-speaker-entity-id",
                field_path="speaker_entity_id",
                level=level,
                source_refs=(source_ref,),
                note="说话者来自显式脚本绑定或审阅覆盖。",
            )
        )
    return QuestDialogueLink(
        schema_version=1,
        dialogue_link_id=f"er:quest-dialogue:{token}",
        stage_id=link.stage_id,
        document_id=link.document_id,
        speaker_entity_id=link.speaker_entity_id,
        speaker_attribution=link.speaker_attribution,
        source_refs=(source_ref,),
        field_evidence=tuple(evidence),
    )


def _record_issue(
    issues: list[QuestEvidenceMergeIssue],
    *,
    code: str,
    record_id: str,
    stage_id: str | None = None,
    quest_id: str | None = None,
    message: str,
) -> None:
    issues.append(
        QuestEvidenceMergeIssue(
            code=code,
            record_id=record_id,
            quest_id=quest_id,
            stage_id=stage_id,
            message=message,
        )
    )


def _validate_graph(
    questlines: Mapping[str, Questline],
    stages: Mapping[str, QuestStage],
    transitions: Iterable[QuestTransition],
    issues: list[QuestEvidenceMergeIssue],
) -> None:
    stage_orders: dict[str, set[int]] = defaultdict(set)
    for stage in stages.values():
        if stage.quest_id not in questlines:
            _record_issue(
                issues,
                code="stage_quest_missing",
                record_id=stage.stage_id,
                quest_id=stage.quest_id,
                stage_id=stage.stage_id,
                message="阶段引用了不存在的流程",
            )
        if stage.display_order in stage_orders[stage.quest_id]:
            _record_issue(
                issues,
                code="duplicate_stage_order",
                record_id=stage.stage_id,
                quest_id=stage.quest_id,
                stage_id=stage.stage_id,
                message="同一流程内阶段显示顺序重复",
            )
        stage_orders[stage.quest_id].add(stage.display_order)

    adjacency: dict[str, list[str]] = defaultdict(list)
    for transition in transitions:
        if transition.quest_id not in questlines:
            _record_issue(
                issues,
                code="transition_quest_missing",
                record_id=transition.transition_id,
                quest_id=transition.quest_id,
                message="转移引用了不存在的流程",
            )
        source = stages.get(transition.from_stage_id)
        target = stages.get(transition.to_stage_id) if transition.to_stage_id else None
        if source is None:
            _record_issue(
                issues,
                code="transition_from_stage_missing",
                record_id=transition.transition_id,
                quest_id=transition.quest_id,
                stage_id=transition.from_stage_id,
                message="转移起点不存在",
            )
        elif source.quest_id != transition.quest_id:
            _record_issue(
                issues,
                code="transition_from_quest_mismatch",
                record_id=transition.transition_id,
                quest_id=transition.quest_id,
                stage_id=transition.from_stage_id,
                message="转移起点不属于转移声明的流程",
            )
        if transition.to_stage_id is not None and target is None:
            _record_issue(
                issues,
                code="transition_to_stage_missing",
                record_id=transition.transition_id,
                quest_id=transition.quest_id,
                stage_id=transition.to_stage_id,
                message="非终止转移的终点不存在",
            )
        elif target is not None and target.quest_id != transition.quest_id:
            _record_issue(
                issues,
                code="transition_to_quest_mismatch",
                record_id=transition.transition_id,
                quest_id=transition.quest_id,
                stage_id=transition.to_stage_id,
                message="转移终点不属于转移声明的流程",
            )
        if source is not None:
            condition_ids = {item.condition_id for item in source.conditions}
            for condition_id in transition.condition_ids:
                if condition_id not in condition_ids:
                    _record_issue(
                        issues,
                        code="transition_condition_missing",
                        record_id=transition.transition_id,
                        quest_id=transition.quest_id,
                        stage_id=source.stage_id,
                        message=f"转移引用了起始阶段不存在的条件 {condition_id}",
                    )
        if target is not None:
            adjacency[transition.from_stage_id].append(target.stage_id)

    # Cycles can be intentional in a game quest state machine.  Report them
    # explicitly instead of treating the existence of a cycle as a failure.
    visiting: set[str] = set()
    visited: set[str] = set()
    cycle_keys: set[tuple[str, ...]] = set()

    def visit(stage_id: str, path: tuple[str, ...]) -> None:
        if stage_id in visiting:
            start = path.index(stage_id) if stage_id in path else 0
            cycle = path[start:] + (stage_id,)
            cycle_keys.add(cycle)
            return
        if stage_id in visited:
            return
        visiting.add(stage_id)
        for next_stage in sorted(adjacency.get(stage_id, ())):
            visit(next_stage, path + (stage_id,))
        visiting.remove(stage_id)
        visited.add(stage_id)

    for stage_id in sorted(stages):
        visit(stage_id, ())
    for cycle in sorted(cycle_keys):
        _record_issue(
            issues,
            code="quest_graph_cycle_reported",
            record_id="|".join(cycle),
            quest_id=stages[cycle[0]].quest_id if cycle[0] in stages else None,
            stage_id=cycle[0] if cycle else None,
            message="流程图存在循环；保留为显式图结构并要求后续消费方处理",
        )


def _all_evidence(
    questlines: Iterable[Questline],
    stages: Iterable[QuestStage],
    transitions: Iterable[QuestTransition],
    dialogue_links: Iterable[QuestDialogueLink],
) -> tuple[QuestFieldEvidence, ...]:
    values: list[QuestFieldEvidence] = []
    for record in (*tuple(questlines), *tuple(stages), *tuple(transitions), *tuple(dialogue_links)):
        values.extend(record.field_evidence)
        if isinstance(record, QuestStage):
            for nested in (*record.conditions, *record.state_changes, *record.rewards):
                values.extend(nested.field_evidence)
    return tuple(values)


def _validate_unique_records(
    records: Iterable[Any],
    *,
    id_name: str,
    issues: list[QuestEvidenceMergeIssue],
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for record in records:
        record_id = str(getattr(record, id_name))
        if record_id in result:
            _record_issue(
                issues,
                code=f"duplicate_{id_name}",
                record_id=record_id,
                quest_id=getattr(record, "quest_id", None),
                stage_id=getattr(record, "stage_id", None),
                message=f"重复的 {id_name} 被隔离",
            )
            continue
        result[record_id] = record
    return result


def merge_quest_evidence(
    questlines: Iterable[Questline],
    stages: Iterable[QuestStage],
    transitions: Iterable[QuestTransition],
    dialogue_links: Iterable[QuestDialogueLink] = (),
    *,
    script_build: ScriptEvidenceBuild | None = None,
    stage_by_evidence_id: Mapping[str, str] | None = None,
    script_source_refs: Mapping[str, SourceRef] | None = None,
    dialogue_attribution: DialogueAttributionBuild | None = None,
) -> QuestEvidenceMergeBuild:
    """Merge only explicitly mapped, source-backed script facts.

    ``stage_by_evidence_id`` is intentionally required for every script fact;
    neither message IDs nor similar text are used to infer quest ownership.
    ``script_source_refs`` maps the logical script path to a complete,
    licence-aware :class:`SourceRef`.
    """

    stage_by_evidence_id = dict(stage_by_evidence_id or {})
    script_source_refs = {
        key: SourceRef.model_validate(value)
        for key, value in (script_source_refs or {}).items()
    }
    issues: list[QuestEvidenceMergeIssue] = []
    questline_by_id = _validate_unique_records(
        sorted(tuple(questlines), key=lambda item: item.quest_id),
        id_name="quest_id",
        issues=issues,
    )
    stage_by_id = _validate_unique_records(
        sorted(tuple(stages), key=lambda item: item.stage_id),
        id_name="stage_id",
        issues=issues,
    )
    transition_by_id = _validate_unique_records(
        sorted(tuple(transitions), key=lambda item: item.transition_id),
        id_name="transition_id",
        issues=issues,
    )
    existing_dialogue = _validate_unique_records(
        sorted(tuple(dialogue_links), key=lambda item: item.dialogue_link_id),
        id_name="dialogue_link_id",
        issues=issues,
    )
    script_records = tuple(
        sorted(
            (script_build.records if script_build is not None else ()),
            key=lambda item: (item.operation_id, item.evidence_id),
        )
    )
    seen_evidence_ids: set[str] = set()
    script_facts_by_stage: dict[str, list[QuestCondition | QuestStateChange]] = defaultdict(list)
    merged_evidence_ids: set[str] = set()
    if script_build is not None:
        for item in script_build.issues:
            _record_issue(
                issues,
                code=item.code,
                record_id=item.operation_id,
                message=item.message,
            )

    for record in script_records:
        if record.evidence_id in seen_evidence_ids:
            _record_issue(
                issues,
                code="duplicate_script_evidence",
                record_id=record.evidence_id,
                message="重复脚本证据被隔离",
            )
            continue
        seen_evidence_ids.add(record.evidence_id)
        stage_id = stage_by_evidence_id.get(record.evidence_id)
        stage = stage_by_id.get(stage_id) if stage_id else None
        if stage is None:
            _record_issue(
                issues,
                code="stage_unmapped",
                record_id=record.evidence_id,
                stage_id=stage_id,
                message="脚本证据没有显式映射到已知阶段",
            )
            continue
        source_ref = _source_ref_for_record(record, script_source_refs)
        if source_ref is None:
            _record_issue(
                issues,
                code="script_source_ref_missing",
                record_id=record.evidence_id,
                quest_id=stage.quest_id,
                stage_id=stage.stage_id,
                message="脚本证据缺少许可、修订版和捕获时间完整的来源引用",
            )
            continue
        if not record.user_fact:
            _record_issue(
                issues,
                code="script_operation_isolated",
                record_id=record.evidence_id,
                quest_id=stage.quest_id,
                stage_id=stage.stage_id,
                message="未知脚本操作只保留审计记录，不生成用户事实",
            )
            continue
        try:
            if record.operation_kind == "condition_read":
                fact = _condition_from_record(record, source_ref)
            elif record.operation_kind == "state_write":
                fact = _state_change_from_record(record, source_ref)
            else:
                continue
        except ValueError as exc:
            _record_issue(
                issues,
                code="script_fact_rejected",
                record_id=record.evidence_id,
                quest_id=stage.quest_id,
                stage_id=stage.stage_id,
                message=str(exc),
            )
            continue
        existing_ids = {
            *(item.condition_id for item in stage.conditions),
            *(item.state_change_id for item in stage.state_changes),
            *(item.condition_id for item in script_facts_by_stage[stage.stage_id] if isinstance(item, QuestCondition)),
            *(item.state_change_id for item in script_facts_by_stage[stage.stage_id] if isinstance(item, QuestStateChange)),
        }
        fact_id = fact.condition_id if isinstance(fact, QuestCondition) else fact.state_change_id
        if fact_id in existing_ids:
            _record_issue(
                issues,
                code="script_fact_collision",
                record_id=record.evidence_id,
                quest_id=stage.quest_id,
                stage_id=stage.stage_id,
                message=f"脚本事实 ID 与既有阶段事实冲突: {fact_id}",
            )
            continue
        script_facts_by_stage[stage.stage_id].append(fact)
        merged_evidence_ids.add(record.evidence_id)

    if dialogue_attribution is None and script_records:
        dialogue_attribution = attribute_dialogue_evidence(
            script_records,
            stage_by_evidence_id=stage_by_evidence_id,
        )
    if dialogue_attribution is not None:
        for item in dialogue_attribution.issues:
            _record_issue(
                issues,
                code=item.code,
                record_id=item.evidence_id,
                message=item.message,
            )

    dialogue_by_stage: dict[str, list[QuestDialogueLink]] = defaultdict(list)
    for attribution in (dialogue_attribution.links if dialogue_attribution else ()):
        stage = stage_by_id.get(attribution.stage_id)
        if stage is None:
            _record_issue(
                issues,
                code="dialogue_stage_missing",
                record_id=attribution.evidence_id,
                stage_id=attribution.stage_id,
                message="对话归属指向不存在的阶段",
            )
            continue
        source_ref = script_source_refs.get(attribution.source_ref)
        if source_ref is None:
            matching_record = next(
                (item for item in script_records if item.evidence_id == attribution.evidence_id),
                None,
            )
            if matching_record is not None:
                source_ref = script_source_refs.get(matching_record.script_path)
        if source_ref is None:
            _record_issue(
                issues,
                code="script_source_ref_missing",
                record_id=attribution.evidence_id,
                quest_id=stage.quest_id,
                stage_id=stage.stage_id,
                message="对话链接缺少脚本来源引用",
            )
            continue
        try:
            link = _dialogue_link(attribution, source_ref)
        except ValueError as exc:
            _record_issue(
                issues,
                code="dialogue_link_rejected",
                record_id=attribution.evidence_id,
                quest_id=stage.quest_id,
                stage_id=stage.stage_id,
                message=str(exc),
            )
            continue
        duplicate = next(
            (
                item
                for item in (*existing_dialogue.values(), *dialogue_by_stage[stage.stage_id])
                if item.stage_id == link.stage_id and item.document_id == link.document_id
            ),
            None,
        )
        if duplicate is not None:
            if duplicate == link:
                continue
            _record_issue(
                issues,
                code="dialogue_link_conflict",
                record_id=attribution.evidence_id,
                quest_id=stage.quest_id,
                stage_id=stage.stage_id,
                message="同一阶段和文档存在冲突对话归属，新增链接被隔离",
            )
            continue
        dialogue_by_stage[stage.stage_id].append(link)
        merged_evidence_ids.add(attribution.evidence_id)

    merged_stages: dict[str, QuestStage] = {}
    for stage_id, stage in stage_by_id.items():
        facts = script_facts_by_stage.get(stage_id, [])
        new_dialogues = dialogue_by_stage.get(stage_id, [])
        if not facts and not new_dialogues:
            merged_stages[stage_id] = stage
            continue
        source_refs = list(stage.source_refs)
        for fact in facts:
            for evidence in fact.field_evidence:
                source_refs.extend(evidence.source_refs)
        for dialogue in new_dialogues:
            source_refs.extend(dialogue.source_refs)
        status = stage.script_verification_status
        if status == "unverified":
            status = "partial"
        payload = stage.model_dump(mode="python")
        payload["conditions"] = tuple(
            (*stage.conditions, *(item for item in facts if isinstance(item, QuestCondition)))
        )
        payload["state_changes"] = tuple(
            (*stage.state_changes, *(item for item in facts if isinstance(item, QuestStateChange)))
        )
        payload["script_verification_status"] = status
        payload["source_refs"] = _unique_refs(source_refs)
        merged_stages[stage_id] = QuestStage.model_validate(payload)

    merged_dialogue = {
        **existing_dialogue,
        **{
            item.dialogue_link_id: item
            for links in dialogue_by_stage.values()
            for item in links
        },
    }
    final_questlines = tuple(sorted(questline_by_id.values(), key=lambda item: item.quest_id))
    final_stages = tuple(
        sorted(merged_stages.values(), key=lambda item: (item.quest_id, item.display_order, item.stage_id))
    )
    final_transitions = tuple(sorted(transition_by_id.values(), key=lambda item: item.transition_id))
    final_dialogue = tuple(sorted(merged_dialogue.values(), key=lambda item: item.dialogue_link_id))
    _validate_graph(
        {item.quest_id: item for item in final_questlines},
        {item.stage_id: item for item in final_stages},
        final_transitions,
        issues,
    )

    scope_by_stage = {
        stage.stage_id: questline_by_id[stage.quest_id].scope
        for stage in final_stages
        if stage.quest_id in questline_by_id
    }
    stage_statuses = Counter(stage.script_verification_status for stage in final_stages)
    scope_counts: dict[str, dict[str, int]] = {}
    for scope in ("base_game", "dlc"):
        scope_stages = [stage for stage in final_stages if scope_by_stage.get(stage.stage_id) == scope]
        scope_counts[scope] = {
            "questlines": sum(item.scope == scope for item in final_questlines),
            "stages": len(scope_stages),
            "stages_with_script_evidence": sum(
                stage.script_verification_status in {"partial", "verified", "conflicted"}
                for stage in scope_stages
            ),
        }
    transition_type_counts = Counter(item.transition_type for item in final_transitions)
    evidence_counts = Counter(
        item.level for item in _all_evidence(final_questlines, final_stages, final_transitions, final_dialogue)
    )
    issue_counts = Counter(item.code for item in issues)
    script_kind_counts = Counter(item.operation_kind for item in script_records)
    stages_with_script = {
        item.stage_id
        for item in final_dialogue
    } | set(script_facts_by_stage)
    report: dict[str, Any] = {
        "schema_version": 1,
        "status": "passed" if not any(
            item.code in {
                "stage_quest_missing",
                "transition_quest_missing",
                "transition_from_stage_missing",
                "transition_to_stage_missing",
                "transition_condition_missing",
                "duplicate_quest_id",
                "duplicate_stage_id",
                "duplicate_transition_id",
                "duplicate_dialogue_link_id",
            }
            for item in issues
        ) else "failed",
        "counts": {
            "questlines": len(final_questlines),
            "quest_stages": len(final_stages),
            "quest_transitions": len(final_transitions),
            "quest_dialogue_links": len(final_dialogue),
            "script_records": len(script_records),
            "merged_script_records": len(merged_evidence_ids),
        },
        "scope_counts": scope_counts,
        "stage_statuses": {
            key: stage_statuses[key]
            for key in ("unverified", "partial", "verified", "conflicted")
        },
        "evidence_levels": {level: evidence_counts[level] for level in _EVIDENCE_LEVELS},
        "coverage": {
            "questlines_total": len(final_questlines),
            "stages_total": len(final_stages),
            "stages_with_script_evidence": len(stages_with_script),
            "stages_without_script_evidence": len(set(stage.stage_id for stage in final_stages) - stages_with_script),
            "stage_coverage_rate": (
                len(stages_with_script) / len(final_stages) if final_stages else 0.0
            ),
            "script_input_status": "unavailable" if not script_records else "available",
        },
        "script_records": {
            "by_operation_kind": {
                key: script_kind_counts[key]
                for key in sorted(script_kind_counts)
            },
            "unmapped": issue_counts["stage_unmapped"],
            "isolated": sum(
                issue_counts[key]
                for key in ("script_operation_isolated", "conflicting_state_write", "conflicting_speaker")
            ),
        },
        "branches": {
            "transition_types": {
                key: transition_type_counts[key]
                for key in ("normal", "optional", "exclusive", "failure", "terminal")
            },
            "explicit_branch_transitions": sum(
                transition_type_counts[key] for key in ("optional", "exclusive", "failure")
            ),
            "terminal_transitions": transition_type_counts["terminal"],
            "endpoint_errors": sum(
                issue_counts[key]
                for key in (
                    "transition_from_stage_missing",
                    "transition_to_stage_missing",
                    "transition_from_quest_mismatch",
                    "transition_to_quest_mismatch",
                )
            ),
            "cycles_reported": issue_counts["quest_graph_cycle_reported"],
        },
        "issues": [item.as_dict() for item in sorted(issues, key=lambda item: (item.code, item.record_id, item.message))],
        "issue_counts": {key: issue_counts[key] for key in sorted(issue_counts)},
        "boundaries": {
            "game_script_evidence_available": bool(script_records),
            "speaker_attribution_available": bool(final_dialogue),
            "guide_fields_upgraded": False,
            "branch_semantics": "explicit_transition_endpoints_validated; guide_candidates_remain_audit_only",
            "unknown_and_unmapped_records": "retained_in_audit_report_and_not_promoted",
        },
        "determinism": {
            "ordering": "quest_id, display_order, stable IDs",
            "source_paths": "logical_relative_only",
        },
    }
    return QuestEvidenceMergeBuild(
        questlines=final_questlines,
        stages=final_stages,
        transitions=final_transitions,
        dialogue_links=final_dialogue,
        script_records=script_records,
        issues=tuple(sorted(issues, key=lambda item: (item.code, item.record_id, item.message))),
        report=report,
    )


def _write_jsonl(path: Path, records: Iterable[Any]) -> tuple[int, str]:
    lines: list[str] = []
    for record in records:
        payload = record.as_dict() if hasattr(record, "as_dict") else record.model_dump(mode="json")
        lines.append(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    rendered = "".join(f"{line}\n" for line in lines)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rendered, encoding="utf-8", newline="\n")
    return len(lines), hashlib.sha256(rendered.encode("utf-8")).hexdigest()


def write_quest_evidence_merge(
    build: QuestEvidenceMergeBuild,
    *,
    output_root: Path,
    upstream_report: Mapping[str, Any],
    copied_outputs: Mapping[str, bytes] | None = None,
) -> Mapping[str, Any]:
    """Write a deterministic P3-T3 artifact directory and quality report."""

    output_root.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, dict[str, Any]] = {}
    copied_outputs = copied_outputs or {}
    for filename, records in (
        ("questlines.jsonl", build.questlines),
        ("quest_stages.jsonl", build.stages),
        ("quest_transitions.jsonl", build.transitions),
        ("quest_dialogue_links.jsonl", build.dialogue_links),
        ("quest_script_evidence.jsonl", build.script_records),
        ("quest_evidence_issues.jsonl", build.issues),
    ):
        if filename in copied_outputs and not records:
            rendered = copied_outputs[filename]
            (output_root / filename).write_bytes(rendered)
            count = len([line for line in rendered.splitlines() if line.strip()])
            digest = hashlib.sha256(rendered).hexdigest()
        else:
            count, digest = _write_jsonl(output_root / filename, records)
        outputs[filename] = {"records": count, "sha256": digest}

    for filename, rendered in sorted(copied_outputs.items()):
        if filename in outputs:
            continue
        (output_root / filename).write_bytes(rendered)
        outputs[filename] = {
            "records": len([line for line in rendered.splitlines() if line.strip()]),
            "sha256": hashlib.sha256(rendered).hexdigest(),
        }

    report = dict(build.report)
    report["input"] = {
        "build_fingerprint": upstream_report.get("build_fingerprint"),
        "source_revisions": upstream_report.get("source_revisions", {}),
        "source_quality_report": "quality_report.json",
    }
    report["outputs"] = {key: outputs[key] for key in sorted(outputs)}
    fingerprint_material = json.dumps(
        {
            "input": report["input"],
            "outputs": report["outputs"],
            "report_schema_version": report["schema_version"],
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    report["build_fingerprint"] = "sha256:" + hashlib.sha256(
        fingerprint_material.encode("utf-8")
    ).hexdigest()
    (output_root / "quality_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return report


__all__ = [
    "QuestEvidenceMergeBuild",
    "QuestEvidenceMergeError",
    "QuestEvidenceMergeIssue",
    "merge_quest_evidence",
    "write_quest_evidence_merge",
]

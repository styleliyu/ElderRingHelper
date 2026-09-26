from __future__ import annotations

import ast
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

from elden_rag.domain.p0 import (
    Acquisition,
    QuestCondition,
    QuestDialogueLink,
    QuestFieldEvidence,
    QuestRewardRef,
    QuestStage,
    QuestStateChange,
    QuestTransition,
    Questline,
    SourceRef,
)
from elden_rag.ingest.quest_sources import (
    normalized_text_sha256,
    validate_quest_source_manifest,
)


class QuestSkeletonBuildError(ValueError):
    pass


@dataclass(frozen=True)
class QuestSkeletonBuild:
    questlines: tuple[Questline, ...]
    stages: tuple[QuestStage, ...]
    transitions: tuple[QuestTransition, ...]
    dialogue_links: tuple[QuestDialogueLink, ...]
    report: Mapping[str, Any]
    acquisitions: tuple[Acquisition, ...] = ()


def _json(path: Path) -> Mapping[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise QuestSkeletonBuildError(f"cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, Mapping):
        raise QuestSkeletonBuildError(f"JSON root must be an object: {path}")
    return value


def _source_ref(
    source_name: str,
    descriptor: Mapping[str, Any],
    relative_path: str,
    captured_at: str,
) -> SourceRef:
    license_info = descriptor["license"]
    return SourceRef(
        source_id=source_name,
        kind="fact",
        path=f"{descriptor['local_path']}/{relative_path}",
        revision=str(descriptor["revision"]),
        captured_at=captured_at,
        game_version=None,
        license=str(license_info["spdx"]),
        usage_restrictions=str(descriptor["usage_restrictions"]),
    )


def _config_ref(
    path: Path,
    repository_root: Path,
    captured_at: str,
    *,
    source_id: str = "p9_representative_mapping",
    usage_restrictions: str = "人工审阅的代表流程、实体映射和分支配置；不得提升为游戏脚本证据。",
) -> SourceRef:
    return SourceRef(
        source_id=source_id,
        kind="fact",
        path=path.resolve().relative_to(repository_root.resolve()).as_posix(),
        revision="sha256:" + normalized_text_sha256(path),
        captured_at=captured_at,
        game_version=None,
        license="project-authored",
        usage_restrictions=usage_restrictions,
    )


def _unique_refs(values: Iterable[SourceRef]) -> tuple[SourceRef, ...]:
    return tuple(
        sorted(
            {
                (value.source_id, value.path, value.revision): value
                for value in values
            }.values(),
            key=lambda value: (value.source_id, value.path, value.revision),
        )
    )


def _evidence(
    evidence_id: str,
    field_path: str,
    level: str,
    source_refs: Iterable[SourceRef] = (),
) -> dict[str, Any]:
    return QuestFieldEvidence(
        evidence_id=f"er:quest-evidence:{evidence_id}",
        field_path=field_path,
        level=level,
        source_refs=_unique_refs(source_refs),
        note=None,
    ).model_dump(mode="json")


def _source_text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _load_entity_catalog(path: Path) -> dict[str, Mapping[str, Any]]:
    if not path.is_file():
        raise QuestSkeletonBuildError(f"P0 entity catalog is required: {path}")
    result: dict[str, Mapping[str, Any]] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        for line_number, line in enumerate(lines, 1):
            if not line.strip():
                continue
            record = json.loads(line)
            if not isinstance(record, Mapping):
                raise ValueError("record must be an object")
            entity_id = str(record["entity_id"])
            if entity_id in result:
                raise ValueError(f"duplicate entity ID at line {line_number}: {entity_id}")
            result[entity_id] = record
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise QuestSkeletonBuildError(f"invalid P0 entity catalog: {exc}") from exc
    return result


def _quest_source_keys(english: Mapping[str, Any], chinese: Mapping[str, Any]) -> tuple[str, ...]:
    keys = {
        match.group(1)
        for key in english
        if (match := re.fullmatch(r"(q\d+)\.name", str(key)))
    }
    missing_character = sorted(
        source_key
        for source_key in keys
        if source_key + ".character" not in english
        or source_key + ".character" not in chinese
    )
    if missing_character:
        raise QuestSkeletonBuildError(
            "QuestPath source is missing character keys: " + ", ".join(missing_character)
        )
    return tuple(sorted(keys, key=lambda value: int(value[1:])))


def _quest_stage_numbers(english: Mapping[str, Any], source_key: str) -> tuple[int, ...]:
    numbers = sorted(
        {
            int(match.group(1))
            for key in english
            if (
                match := re.fullmatch(
                    rf"{re.escape(source_key)}\.s(\d+)\.title", str(key)
                )
            )
        }
    )
    if not numbers:
        raise QuestSkeletonBuildError(f"QuestPath source has no stage titles: {source_key}")
    return tuple(numbers)


def _quest_source_coverage(
    english: Mapping[str, Any], chinese: Mapping[str, Any]
) -> dict[str, int]:
    source_keys = _quest_source_keys(english, chinese)
    counts = {
        "questlines": len(source_keys),
        "stage_titles": 0,
        "stage_recaps": 0,
        "next_steps": 0,
        "hints": 0,
        "warnings": 0,
    }
    for source_key in source_keys:
        stage_numbers = _quest_stage_numbers(english, source_key)
        for stage_number in stage_numbers:
            prefix = f"{source_key}.s{stage_number}"
            counts["stage_titles"] += int(
                bool(_source_text(english.get(prefix + ".title")))
            )
            counts["stage_recaps"] += int(
                bool(_source_text(english.get(prefix + ".recap")))
            )
            counts["next_steps"] += int(
                bool(_source_text(english.get(prefix + ".next")))
            )
            counts["hints"] += int(
                bool(_source_text(english.get(prefix + ".hint")))
            )
            counts["warnings"] += int(
                bool(_source_text(english.get(prefix + ".warn")))
            )
    return counts


def _extract_array(text: str, key: str) -> str | None:
    match = re.search(rf"\b{re.escape(key)}\s*:\s*\[", text)
    if match is None:
        return None
    start = match.end() - 1
    depth = 0
    quote: str | None = None
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if quote is not None:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in {"'", '"'}:
            quote = char
        elif char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return text[start + 1 : index]
    raise QuestSkeletonBuildError(f"unterminated TypeScript array: {key}")


_STRING_LITERAL = re.compile(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"")


def _literal(value: str) -> str:
    parsed = ast.literal_eval(value)
    if not isinstance(parsed, str):
        raise QuestSkeletonBuildError("expected a string literal")
    return parsed


def _tracker_reward_records(path: Path) -> tuple[tuple[str, int | None], ...]:
    text = path.read_text(encoding="utf-8")
    rewards_block = _extract_array(text, "rewards") or ""
    records: list[tuple[str, int | None]] = []
    for object_match in re.finditer(r"\{(?P<body>[^{}]*)\}", rewards_block, re.DOTALL):
        body = object_match.group("body")
        name_match = re.search(rf"\bname\s*:\s*({_STRING_LITERAL.pattern})", body)
        if name_match is None:
            continue
        amount_match = re.search(r"\bamount\s*:\s*(\d+)", body)
        amount = int(amount_match.group(1)) if amount_match else None
        records.append((_literal(name_match.group(1)), amount))
    if not records:
        records = [
            (_literal(match.group(1)), None)
            for match in re.finditer(
                rf"\bname\s*:\s*({_STRING_LITERAL.pattern})", rewards_block
            )
        ]
    return tuple(records)


def _tracker_supplement(path: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    text = path.read_text(encoding="utf-8")
    reward_names = tuple(name for name, _ in _tracker_reward_records(path))
    failures_block = _extract_array(text, "failureConditions") or ""
    failures = tuple(_literal(match.group(0)) for match in _STRING_LITERAL.finditer(failures_block))
    return reward_names, failures


def _tracker_step_zones(path: Path) -> dict[int, str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise QuestSkeletonBuildError(f"cannot read tracker source {path}: {exc}") from exc
    steps_block = _extract_array(text, "steps")
    if not steps_block:
        raise QuestSkeletonBuildError(f"tracker source has no steps: {path.name}")
    result: dict[int, str] = {}
    for match in re.finditer(
        r"\bid\s*:\s*(\d+)\s*,.*?\bzone\s*:\s*Zone\.([A-Z0-9_]+)\s*,",
        steps_block,
        flags=re.DOTALL,
    ):
        step_id = int(match.group(1))
        zone = match.group(2)
        if step_id in result:
            raise QuestSkeletonBuildError(
                f"duplicate tracker step ID in {path.name}: {step_id}"
            )
        result[step_id] = zone
    if not result:
        raise QuestSkeletonBuildError(f"tracker source has no parseable step zones: {path.name}")
    return dict(sorted(result.items()))


_REWARD_ENTITY_TYPES = frozenset(
    {
        "weapon",
        "armor",
        "shield",
        "talisman",
        "sorcery",
        "incantation",
        "ash_of_war",
        "spirit_ash",
        "consumable",
        "material",
        "item",
    }
)


def _normalise_reward_name(value: Any) -> str:
    return " ".join(
        str(value or "")
        .replace("’", "'")
        .replace("“", '"')
        .replace("”", '"')
        .casefold()
        .split()
    )


def _entity_source_refs(entity: Mapping[str, Any]) -> tuple[SourceRef, ...]:
    raw_refs = entity.get("source_refs", ())
    if not isinstance(raw_refs, (list, tuple)):
        raise QuestSkeletonBuildError(
            f"reward entity has invalid source_refs: {entity.get('entity_id')}"
        )
    try:
        return _unique_refs(SourceRef.model_validate(item) for item in raw_refs)
    except (TypeError, ValueError) as exc:
        raise QuestSkeletonBuildError(
            f"reward entity has invalid source_refs: {entity.get('entity_id')}"
        ) from exc


def _resolve_reward_entity(
    *,
    reward_name: str,
    entity_catalog: Mapping[str, Mapping[str, Any]],
    override_entity_id: str | None,
) -> tuple[str, str | None, tuple[str, ...]]:
    if override_entity_id is not None:
        entity = entity_catalog.get(override_entity_id)
        if entity is None:
            raise QuestSkeletonBuildError(
                f"reward mapping references missing entity: {reward_name}={override_entity_id}"
            )
        if entity.get("entity_type") not in _REWARD_ENTITY_TYPES:
            raise QuestSkeletonBuildError(
                f"reward mapping references non-item entity: {reward_name}={override_entity_id}"
            )
        return "mapped", override_entity_id, (override_entity_id,)

    normalised = _normalise_reward_name(reward_name)
    candidates = tuple(
        sorted(
            entity_id
            for entity_id, entity in entity_catalog.items()
            if entity.get("entity_type") in _REWARD_ENTITY_TYPES
            and _normalise_reward_name(entity.get("name_en")) == normalised
        )
    )
    if len(candidates) == 1:
        return "mapped", candidates[0], candidates
    if candidates:
        return "ambiguous", None, candidates
    return "unmapped", None, ()


def _extend_stage_source_refs(
    payload: dict[str, Any], source_refs: Iterable[SourceRef]
) -> tuple[SourceRef, ...]:
    refs = _unique_refs(
        (
            *(SourceRef.model_validate(item) for item in payload["source_refs"]),
            *source_refs,
        )
    )
    payload["source_refs"] = [item.model_dump(mode="json") for item in refs]
    return refs


def _quest_reward_acquisition(
    *,
    reward: QuestRewardRef,
    stage_payload: Mapping[str, Any],
    questline: Questline,
    source_refs: tuple[SourceRef, ...],
) -> Acquisition:
    if reward.entity_id is None or reward.mapping_status != "mapped":
        raise QuestSkeletonBuildError(
            f"cannot generate acquisition for unmapped reward: {reward.reward_ref_id}"
        )
    token = reward.reward_ref_id.removeprefix("er:quest-reward:").replace(":", "-")
    location_names = tuple(str(value) for value in stage_payload.get("location_names", ()))
    return Acquisition(
        schema_version=1,
        acquisition_id=f"er:quest-acquisition:{token}",
        entity_id=reward.entity_id,
        region=location_names[0] if location_names else None,
        location=None,
        acquisition_type="quest_reward",
        source_entity=questline.character_entity_ids[0]
        if questline.character_entity_ids
        else None,
        requirements=None,
        prerequisites=None,
        earliest_stage=str(stage_payload["stage_id"]),
        is_repeatable=None,
        local_param_row_id=f"quest-reward-{token}",
        source_flag_id=None,
        source_record_id=reward.reward_ref_id,
        source_tags=("quest_reward", "guide"),
        verification_status="pending_region",
        source_refs=source_refs,
    )


def _add_full_tracker_rewards(
    *,
    supplement: Mapping[str, Any] | None,
    slug: str,
    questline: Questline,
    stage_payloads: Mapping[int, dict[str, Any]],
    tracker_root: Path,
    tracker_ref: SourceRef,
    english_ref: SourceRef,
    chinese_ref: SourceRef,
    config_ref: SourceRef,
    entity_catalog: Mapping[str, Mapping[str, Any]],
    issues: list[dict[str, Any]],
    reward_audit: list[dict[str, Any]],
    acquisitions: list[Acquisition],
) -> dict[str, int]:
    if not isinstance(supplement, Mapping):
        return {
            "source_rewards": 0,
            "staged_rewards": 0,
            "mapped_rewards": 0,
            "unmapped_rewards": 0,
            "ambiguous_rewards": 0,
            "acquisitions": 0,
        }

    tracker_file = str(supplement.get("file", ""))
    reward_records = _tracker_reward_records(tracker_root / tracker_file)
    reward_names = tuple(name for name, _ in reward_records)
    raw_stage_mapping = supplement.get("reward_stage_by_name", {})
    if not isinstance(raw_stage_mapping, Mapping):
        raise QuestSkeletonBuildError(
            f"reward_stage_by_name must be an object: {slug}"
        )
    unknown_mapping_names = sorted(set(raw_stage_mapping) - set(reward_names))
    if unknown_mapping_names:
        raise QuestSkeletonBuildError(
            f"tracker reward mapping has unknown names for {slug}: {unknown_mapping_names}"
        )
    raw_overrides = supplement.get("reward_entity_overrides", {})
    if not isinstance(raw_overrides, Mapping):
        raise QuestSkeletonBuildError(
            f"reward_entity_overrides must be an object: {slug}"
        )
    unknown_override_names = sorted(set(raw_overrides) - set(reward_names))
    if unknown_override_names:
        raise QuestSkeletonBuildError(
            f"tracker reward overrides have unknown names for {slug}: {unknown_override_names}"
        )

    source_refs = _unique_refs((tracker_ref, english_ref, chinese_ref, config_ref))
    counts = Counter[str]()
    for occurrence, (reward_name, amount) in enumerate(reward_records, 1):
        counts["source_rewards"] += 1
        raw_stage = raw_stage_mapping.get(reward_name)
        if raw_stage is None:
            issue_id = f"er:quest-issue:{slug}:reward:{occurrence:02d}:stage"
            issues.append(
                {
                    "issue_id": issue_id,
                    "code": "unmapped_reward",
                    "quest_id": questline.quest_id,
                    "path": f"tracker_supplement.reward_stage_by_name[{reward_name!r}]",
                    "message": "结构化奖励没有经过审阅的 QuestPath 阶段端点；不生成阶段奖励或 acquisition",
                }
            )
            reward_audit.append(
                {
                    "issue_id": issue_id,
                    "quest_id": questline.quest_id,
                    "reward_name": reward_name,
                    "stage_number": None,
                    "mapping_status": "unmapped",
                    "entity_id": None,
                    "candidate_entity_ids": [],
                    "amount": amount,
                }
            )
            counts["unmapped_rewards"] += 1
            continue

        try:
            stage_number = int(raw_stage)
        except (TypeError, ValueError) as exc:
            raise QuestSkeletonBuildError(
                f"invalid reward stage for {slug}: {reward_name}={raw_stage!r}"
            ) from exc
        stage_payload = stage_payloads.get(stage_number)
        if stage_payload is None:
            raise QuestSkeletonBuildError(
                f"reward maps to missing stage: {slug} {reward_name!r} s{stage_number}"
            )
        counts["staged_rewards"] += 1
        status, entity_id, candidates = _resolve_reward_entity(
            reward_name=reward_name,
            entity_catalog=entity_catalog,
            override_entity_id=(
                str(raw_overrides[reward_name])
                if reward_name in raw_overrides and raw_overrides[reward_name] is not None
                else None
            ),
        )
        entity = entity_catalog.get(entity_id) if entity_id else None
        entity_refs = _entity_source_refs(entity) if entity is not None else ()
        digest = hashlib.sha256(
            f"{slug}:s{stage_number}:{occurrence}:{reward_name}".encode("utf-8")
        ).hexdigest()[:12]
        reward_token = f"{slug}.s{stage_number}.{digest}"
        field_evidence = [
            QuestFieldEvidence.model_validate(
                _evidence(
                    f"{reward_token}.name-en",
                    "name_en",
                    "guide",
                    (tracker_ref,),
                )
            )
        ]
        reward_name_zh = None
        if entity is not None:
            reward_name_zh = _source_text(entity.get("name_zh"))
            if reward_name_zh:
                field_evidence.append(
                    QuestFieldEvidence.model_validate(
                        _evidence(
                            f"{reward_token}.name-zh",
                            "name_zh",
                            "reviewed_derivation",
                            (*entity_refs, config_ref),
                        )
                    )
                )
        mapping_sources = _unique_refs((tracker_ref, config_ref, *entity_refs))
        field_evidence.append(
            QuestFieldEvidence.model_validate(
                _evidence(
                    f"{reward_token}.mapping-status",
                    "mapping_status",
                    "reviewed_derivation",
                    mapping_sources,
                )
            )
        )
        if entity_id is not None:
            field_evidence.append(
                QuestFieldEvidence.model_validate(
                    _evidence(
                        f"{reward_token}.entity-id",
                        "entity_id",
                        "reviewed_derivation",
                        mapping_sources,
                    )
                )
            )
        reward = QuestRewardRef(
            reward_ref_id=f"er:quest-reward:{reward_token}",
            entity_id=entity_id,
            name_zh=reward_name_zh,
            name_en=reward_name,
            amount=amount,
            mapping_status=status,
            field_evidence=tuple(field_evidence),
        )
        stage_payload["rewards"].append(reward.model_dump(mode="json"))
        stage_refs = _extend_stage_source_refs(
            stage_payload,
            (*source_refs, *entity_refs),
        )
        if status == "mapped":
            counts["mapped_rewards"] += 1
            acquisitions.append(
                _quest_reward_acquisition(
                    reward=reward,
                    stage_payload=stage_payload,
                    questline=questline,
                    source_refs=stage_refs,
                )
            )
            counts["acquisitions"] += 1
        else:
            counts[f"{status}_rewards"] += 1
            code = "ambiguous_reward" if status == "ambiguous" else "unmapped_reward"
            issue_id = f"er:quest-issue:{slug}:stage:s{stage_number}:reward:{occurrence:02d}"
            issues.append(
                {
                    "issue_id": issue_id,
                    "code": code,
                    "quest_id": questline.quest_id,
                    "path": f"stage:s{stage_number}.rewards[{occurrence - 1}]",
                    "message": (
                        "奖励名称对应多个 P0 物品实体，保持隔离，不生成 acquisition"
                        if status == "ambiguous"
                        else "奖励名称没有唯一的 P0 物品实体，保持未映射，不生成 acquisition"
                    ),
                }
            )
        reward_audit.append(
            {
                "issue_id": None,
                "quest_id": questline.quest_id,
                "reward_name": reward_name,
                "stage_number": stage_number,
                "mapping_status": status,
                "entity_id": entity_id,
                "candidate_entity_ids": list(candidates),
                "amount": amount,
            }
        )
    return {
        key: counts[key]
        for key in (
            "source_rewards",
            "staged_rewards",
            "mapped_rewards",
            "unmapped_rewards",
            "ambiguous_rewards",
            "acquisitions",
        )
    }


def merge_quest_reward_acquisitions(
    existing: Iterable[Acquisition],
    quest_rewards: Iterable[Acquisition],
) -> tuple[Acquisition, ...]:
    """Append quest rewards without replacing unrelated P0 acquisition rows."""

    by_id = {record.acquisition_id: record for record in existing}
    for record in quest_rewards:
        previous = by_id.get(record.acquisition_id)
        if previous is None:
            by_id[record.acquisition_id] = record
        elif previous != record:
            raise QuestSkeletonBuildError(
                f"acquisition ID collision while merging quest rewards: {record.acquisition_id}"
            )
    return tuple(sorted(by_id.values(), key=lambda item: item.acquisition_id))


def _unique_texts(values: Iterable[str | None]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for value in values if value))


def _attach_stage_locations(
    payload: dict[str, Any],
    *,
    slug: str,
    stage_number: int,
    location_names: Iterable[str],
    location_entity_ids: Iterable[str],
    source_refs: tuple[SourceRef, ...],
    config_ref: SourceRef,
) -> None:
    names = _unique_texts(location_names)
    entity_ids = tuple(dict.fromkeys(str(value) for value in location_entity_ids))
    if not names and not entity_ids:
        return
    payload["location_names"] = list(names)
    payload["location_entity_ids"] = list(entity_ids)
    refs = _unique_refs((*source_refs, config_ref))
    payload["source_refs"] = [item.model_dump(mode="json") for item in _unique_refs((
        *(SourceRef.model_validate(item) for item in payload["source_refs"]),
        *refs,
    ))]
    evidence: list[dict[str, Any]] = []
    if names:
        evidence.append(
            _evidence(
                f"{slug}.s{stage_number}.location-names",
                "location_names",
                "guide",
                source_refs,
            )
        )
    if entity_ids:
        evidence.append(
            _evidence(
                f"{slug}.s{stage_number}.location-entity-ids",
                "location_entity_ids",
                "reviewed_derivation",
                refs,
            )
        )
    payload["field_evidence"].extend(evidence)


def _default_transition_values(stage_numbers: tuple[int, ...]) -> list[dict[str, Any]]:
    values: list[dict[str, Any]] = []
    for index, stage_number in enumerate(stage_numbers):
        if index + 1 < len(stage_numbers):
            values.append(
                {
                    "from": stage_number,
                    "to": stage_numbers[index + 1],
                    "type": "normal",
                }
            )
        else:
            values.append(
                {
                    "from": stage_number,
                    "to": None,
                    "type": "terminal",
                }
            )
    return values


_BRANCH_MARKERS = re.compile(
    r"\b(?:branch|choice|choose|optional|either|alternative|exclusive|summon signs?|red sign|gold sign)\b",
    flags=re.IGNORECASE,
)


def _stage_payload(
    *,
    source_key: str,
    slug: str,
    stage_number: int,
    display_order: int,
    english: Mapping[str, Any],
    chinese: Mapping[str, Any],
    english_ref: SourceRef,
    chinese_ref: SourceRef,
    config_ref: SourceRef,
) -> dict[str, Any]:
    prefix = f"{source_key}.s{stage_number}"
    stage_token = f"{slug}.s{stage_number}"
    fields = {
        "title_zh": _source_text(chinese.get(prefix + ".title")),
        "title_en": _source_text(english.get(prefix + ".title")),
        "recap_zh": _source_text(chinese.get(prefix + ".recap")),
        "recap_en": _source_text(english.get(prefix + ".recap")),
        "next_zh": _source_text(chinese.get(prefix + ".next")),
        "next_en": _source_text(english.get(prefix + ".next")),
        "hint_zh": _source_text(chinese.get(prefix + ".hint")),
        "hint_en": _source_text(english.get(prefix + ".hint")),
        "warning_zh": _source_text(chinese.get(prefix + ".warn")),
        "warning_en": _source_text(english.get(prefix + ".warn")),
    }
    if not fields["title_zh"] and not fields["title_en"]:
        raise QuestSkeletonBuildError(f"missing stage title: {prefix}")

    field_evidence = [
        _evidence(
            f"{stage_token}.display-order",
            "display_order",
            "reviewed_derivation",
            (english_ref, config_ref),
        ),
        _evidence(
            f"{stage_token}.script-status",
            "script_verification_status",
            "unknown",
        ),
    ]
    for field_name, value in fields.items():
        if value is None:
            continue
        ref = chinese_ref if field_name.endswith("_zh") else english_ref
        field_evidence.append(
            _evidence(f"{stage_token}.{field_name.replace('_', '-')}", field_name, "guide", (ref,))
        )

    conditions: list[dict[str, Any]] = []
    if fields["next_zh"] or fields["next_en"]:
        evidence = [
            _evidence(
                f"{stage_token}.condition.type",
                "condition_type",
                "reviewed_derivation",
                (english_ref, config_ref),
            )
        ]
        if fields["next_zh"]:
            evidence.append(
                _evidence(
                    f"{stage_token}.condition.summary-zh",
                    "summary_zh",
                    "guide",
                    (chinese_ref,),
                )
            )
        if fields["next_en"]:
            evidence.append(
                _evidence(
                    f"{stage_token}.condition.summary-en",
                    "summary_en",
                    "guide",
                    (english_ref,),
                )
            )
        conditions.append(
            QuestCondition(
                condition_id=f"er:quest-condition:{stage_token}.guide-next",
                condition_type="guide_instruction",
                summary_zh=fields["next_zh"],
                summary_en=fields["next_en"],
                operator="unknown",
                expected_value=None,
                internal_ref=None,
                field_evidence=tuple(
                    QuestFieldEvidence.model_validate(item) for item in evidence
                ),
            ).model_dump(mode="json")
        )

    state_changes: list[dict[str, Any]] = []
    if fields["recap_zh"] or fields["recap_en"]:
        evidence = [
            _evidence(
                f"{stage_token}.outcome.type",
                "state_type",
                "reviewed_derivation",
                (english_ref, config_ref),
            ),
            _evidence(
                f"{stage_token}.outcome.operation",
                "operation",
                "reviewed_derivation",
                (english_ref, config_ref),
            ),
        ]
        if fields["recap_zh"]:
            evidence.append(
                _evidence(
                    f"{stage_token}.outcome.summary-zh",
                    "summary_zh",
                    "guide",
                    (chinese_ref,),
                )
            )
        if fields["recap_en"]:
            evidence.append(
                _evidence(
                    f"{stage_token}.outcome.summary-en",
                    "summary_en",
                    "guide",
                    (english_ref,),
                )
            )
        state_changes.append(
            QuestStateChange(
                state_change_id=f"er:quest-state:{stage_token}.guide-outcome",
                state_type="guide_outcome",
                operation="unknown",
                summary_zh=fields["recap_zh"],
                summary_en=fields["recap_en"],
                resulting_value=None,
                internal_ref=None,
                field_evidence=tuple(
                    QuestFieldEvidence.model_validate(item) for item in evidence
                ),
            ).model_dump(mode="json")
        )

    return {
        "schema_version": 1,
        "stage_id": f"er:quest:{slug}:stage:s{stage_number}",
        "quest_id": f"er:quest:{slug}",
        "display_order": display_order,
        **fields,
        "conditions": conditions,
        "state_changes": state_changes,
        "location_names": [],
        "location_entity_ids": [],
        "rewards": [],
        "script_verification_status": "unverified",
        "source_refs": [
            item.model_dump(mode="json")
            for item in _unique_refs((english_ref, chinese_ref, config_ref))
        ],
        "field_evidence": field_evidence,
    }


def _add_tracker_supplement(
    *,
    representative: Mapping[str, Any],
    slug: str,
    stage_payloads: dict[int, dict[str, Any]],
    transitions: list[Mapping[str, Any]],
    tracker_root: Path,
    tracker_ref: SourceRef,
    config_ref: SourceRef,
) -> dict[str, int]:
    supplement = representative.get("tracker_supplement")
    if not isinstance(supplement, Mapping):
        return {"rewards": 0, "failure_conditions": 0}
    tracker_file = str(supplement.get("file") or "")
    reward_names, failures = _tracker_supplement(tracker_root / tracker_file)
    reward_records = _tracker_reward_records(tracker_root / tracker_file)
    reward_mapping = supplement.get("reward_stage_by_name")
    if not isinstance(reward_mapping, Mapping) or set(reward_mapping) != set(reward_names):
        raise QuestSkeletonBuildError(
            f"tracker reward mapping drift for {slug}: {sorted(reward_names)!r}"
        )
    for reward_name, amount in reward_records:
        stage_number = int(reward_mapping[reward_name])
        stage = stage_payloads.get(stage_number)
        if stage is None:
            raise QuestSkeletonBuildError(f"reward maps to missing stage: {slug} s{stage_number}")
        digest = hashlib.sha256(reward_name.encode("utf-8")).hexdigest()[:12]
        stage["rewards"].append(
            QuestRewardRef(
                reward_ref_id=f"er:quest-reward:{slug}.{digest}",
                entity_id=None,
                name_zh=None,
                name_en=reward_name,
                amount=amount,
                mapping_status="unmapped",
                field_evidence=(
                    QuestFieldEvidence.model_validate(
                        _evidence(
                            f"{slug}.reward-{digest}.name-en",
                            "name_en",
                            "guide",
                            (tracker_ref,),
                        )
                    ),
                    QuestFieldEvidence.model_validate(
                        _evidence(
                            f"{slug}.reward-{digest}.mapping-status",
                            "mapping_status",
                            "reviewed_derivation",
                            (tracker_ref, config_ref),
                        )
                    ),
                ),
            ).model_dump(mode="json")
        )
        stage["source_refs"] = [
            item.model_dump(mode="json")
            for item in _unique_refs(
                (
                    *(SourceRef.model_validate(item) for item in stage["source_refs"]),
                    tracker_ref,
                )
            )
        ]

    failure_specs = supplement.get("failure_transitions", [])
    if not isinstance(failure_specs, list):
        raise QuestSkeletonBuildError("failure_transitions must be an array")
    used_failures: set[int] = set()
    for spec in failure_specs:
        if not isinstance(spec, Mapping):
            raise QuestSkeletonBuildError("failure transition must be an object")
        failure_index = int(spec["failure_condition_index"])
        if failure_index >= len(failures):
            raise QuestSkeletonBuildError(f"failure condition index drift for {slug}")
        used_failures.add(failure_index)
        from_stage = int(spec["from"])
        condition_id = f"er:quest-condition:{slug}.tracker-failure-{failure_index}"
        stage = stage_payloads[from_stage]
        stage["conditions"].append(
            QuestCondition(
                condition_id=condition_id,
                condition_type="guide_instruction",
                summary_zh=None,
                summary_en=failures[failure_index],
                operator="unknown",
                expected_value=None,
                internal_ref=None,
                field_evidence=(
                    QuestFieldEvidence.model_validate(
                        _evidence(
                            f"{slug}.failure-{failure_index}.type",
                            "condition_type",
                            "reviewed_derivation",
                            (tracker_ref, config_ref),
                        )
                    ),
                    QuestFieldEvidence.model_validate(
                        _evidence(
                            f"{slug}.failure-{failure_index}.summary-en",
                            "summary_en",
                            "guide",
                            (tracker_ref,),
                        )
                    ),
                ),
            ).model_dump(mode="json")
        )
        stage["source_refs"] = [
            item.model_dump(mode="json")
            for item in _unique_refs(
                (
                    *(SourceRef.model_validate(item) for item in stage["source_refs"]),
                    tracker_ref,
                )
            )
        ]
        transitions.append(
            {
                "from": from_stage,
                "to": int(spec["to"]),
                "type": "failure",
                "condition_ids": [condition_id],
                "label_zh": spec.get("label_zh"),
                "label_en": spec.get("label_en"),
                "evidence_sources": (tracker_ref, config_ref),
            }
        )
    if used_failures != set(range(len(failures))):
        raise QuestSkeletonBuildError(f"unmapped tracker failure conditions for {slug}")
    return {"rewards": len(reward_names), "failure_conditions": len(failures)}


def _transition(
    *,
    slug: str,
    index: int,
    value: Mapping[str, Any],
    default_sources: tuple[SourceRef, ...],
) -> QuestTransition:
    from_stage = int(value["from"])
    to_value = value.get("to")
    to_stage = None if to_value is None else int(to_value)
    sources = _unique_refs(value.get("evidence_sources", default_sources))
    token = f"{slug}.t{index:02d}"
    required_fields: list[tuple[str, Any]] = [
        ("from_stage_id", from_stage),
        ("transition_type", value["type"]),
    ]
    if to_stage is not None:
        required_fields.append(("to_stage_id", to_stage))
    condition_ids = tuple(str(item) for item in value.get("condition_ids", ()))
    if condition_ids:
        required_fields.append(("condition_ids", condition_ids))
    branch_group = _source_text(value.get("branch_group"))
    if branch_group:
        required_fields.append(("branch_group", branch_group))
    label_zh = _source_text(value.get("label_zh"))
    label_en = _source_text(value.get("label_en"))
    if label_zh:
        required_fields.append(("label_zh", label_zh))
    if label_en:
        required_fields.append(("label_en", label_en))
    evidence = tuple(
        QuestFieldEvidence.model_validate(
            _evidence(
                f"{token}.{field.replace('_', '-')}",
                field,
                "reviewed_derivation",
                sources,
            )
        )
        for field, _ in required_fields
    )
    return QuestTransition(
        schema_version=1,
        transition_id=f"er:quest-transition:{token}",
        quest_id=f"er:quest:{slug}",
        from_stage_id=f"er:quest:{slug}:stage:s{from_stage}",
        to_stage_id=(
            None if to_stage is None else f"er:quest:{slug}:stage:s{to_stage}"
        ),
        transition_type=value["type"],
        condition_ids=condition_ids,
        branch_group=branch_group,
        label_zh=label_zh,
        label_en=label_en,
        source_refs=sources,
        field_evidence=evidence,
    )


def build_representative_quest_skeletons(
    *,
    repository_root: Path,
    source_manifest_path: Path,
    representative_config_path: Path,
) -> QuestSkeletonBuild:
    repository_root = repository_root.resolve()
    source_report = validate_quest_source_manifest(
        source_manifest_path,
        repository_root=repository_root,
        check_source_files=True,
        check_git=True,
    )
    if not source_report.ok:
        raise QuestSkeletonBuildError(
            "quest source gate rejected inputs: "
            + "; ".join(issue.message for issue in source_report.issues)
        )
    source_manifest = _json(source_manifest_path)
    config = _json(representative_config_path)
    if config.get("schema_version") != 1:
        raise QuestSkeletonBuildError("representative config must use schema_version=1")
    captured_at = str(source_manifest["captured_at"])
    import_sources = source_manifest["import_sources"]
    questpath = import_sources["questpath_lang"]
    tracker = import_sources["er_quest_tracker"]
    questpath_root = repository_root / str(questpath["local_path"])
    tracker_root = repository_root / str(tracker["local_path"])
    english = _json(questpath_root / "lang" / "english.json")
    chinese = _json(questpath_root / "lang" / "schinese.json")
    english_ref = _source_ref(
        "questpath_lang_en", questpath, "lang/english.json", captured_at
    )
    chinese_ref = _source_ref(
        "questpath_lang_zh_cn", questpath, "lang/schinese.json", captured_at
    )
    config_ref = _config_ref(
        representative_config_path, repository_root, captured_at
    )
    entity_catalog_path = repository_root / "data" / "p0" / "entities.jsonl"
    if not entity_catalog_path.is_file():
        raise QuestSkeletonBuildError("P0 entity catalog is required for representative mappings")
    entity_types: dict[str, str] = {}
    try:
        for line in entity_catalog_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            entity_types[str(record["entity_id"])] = str(record["entity_type"])
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise QuestSkeletonBuildError(f"invalid P0 entity catalog: {exc}") from exc

    questlines: list[Questline] = []
    stages: list[QuestStage] = []
    transitions: list[QuestTransition] = []
    case_counts: dict[str, dict[str, Any]] = {}
    supplement_counts = Counter()
    representatives = config.get("representatives")
    if not isinstance(representatives, list) or not representatives:
        raise QuestSkeletonBuildError("representative config has no representatives")
    seen_cases: set[str] = set()
    seen_slugs: set[str] = set()
    for representative in representatives:
        if not isinstance(representative, Mapping):
            raise QuestSkeletonBuildError("representative entries must be objects")
        case = str(representative["case"])
        source_key = str(representative["source_key"])
        slug = str(representative["slug"])
        if case in seen_cases or slug in seen_slugs:
            raise QuestSkeletonBuildError("duplicate representative case or slug")
        seen_cases.add(case)
        seen_slugs.add(slug)
        selected_stages = [int(value) for value in representative["selected_stages"]]
        if len(selected_stages) != len(set(selected_stages)):
            raise QuestSkeletonBuildError(f"duplicate selected stage for {slug}")

        name_zh = _source_text(chinese.get(source_key + ".name"))
        name_en = _source_text(english.get(source_key + ".name"))
        character_zh = _source_text(chinese.get(source_key + ".character"))
        character_en = _source_text(english.get(source_key + ".character"))
        character_names = tuple(
            dict.fromkeys(
                value for value in (character_zh, character_en) if value is not None
            )
        )
        character_ids = tuple(str(value) for value in representative["character_entity_ids"])
        invalid_character_ids = [
            entity_id
            for entity_id in character_ids
            if entity_types.get(entity_id) not in {"character", "boss"}
        ]
        if invalid_character_ids:
            raise QuestSkeletonBuildError(
                f"representative character mapping is missing or invalid: {invalid_character_ids}"
            )
        quest_evidence = [
            _evidence(f"{slug}.name-zh", "name_zh", "guide", (chinese_ref,)),
            _evidence(f"{slug}.name-en", "name_en", "guide", (english_ref,)),
            _evidence(
                f"{slug}.character-names",
                "character_names",
                "guide",
                (english_ref, chinese_ref),
            ),
            _evidence(
                f"{slug}.character-entity-ids",
                "character_entity_ids",
                "reviewed_derivation",
                (english_ref, config_ref),
            ),
            _evidence(
                f"{slug}.scope",
                "scope",
                "reviewed_derivation",
                (english_ref, config_ref),
            ),
        ]
        questline = Questline(
            schema_version=1,
            quest_id=f"er:quest:{slug}",
            name_zh=name_zh,
            name_en=name_en,
            character_names=character_names,
            character_entity_ids=character_ids,
            scope=representative["scope"],
            source_refs=_unique_refs((english_ref, chinese_ref, config_ref)),
            field_evidence=tuple(
                QuestFieldEvidence.model_validate(item) for item in quest_evidence
            ),
        )
        questlines.append(questline)

        stage_payloads = {
            stage_number: _stage_payload(
                source_key=source_key,
                slug=slug,
                stage_number=stage_number,
                display_order=display_order,
                english=english,
                chinese=chinese,
                english_ref=english_ref,
                chinese_ref=chinese_ref,
                config_ref=config_ref,
            )
            for display_order, stage_number in enumerate(selected_stages, 1)
        }
        transition_values = [dict(value) for value in representative["transitions"]]
        tracker_ref: SourceRef | None = None
        supplement = representative.get("tracker_supplement")
        if isinstance(supplement, Mapping):
            tracker_file = str(supplement["file"])
            tracker_ref = _source_ref(
                "er_quest_tracker", tracker, tracker_file, captured_at
            )
            counts = _add_tracker_supplement(
                representative=representative,
                slug=slug,
                stage_payloads=stage_payloads,
                transitions=transition_values,
                tracker_root=tracker_root,
                tracker_ref=tracker_ref,
                config_ref=config_ref,
            )
            supplement_counts.update(counts)
        built_stages = [
            QuestStage.model_validate(stage_payloads[number])
            for number in selected_stages
        ]
        stage_ids = {stage.stage_id for stage in built_stages}
        built_transitions = [
            _transition(
                slug=slug,
                index=index,
                value=value,
                default_sources=_unique_refs((english_ref, config_ref)),
            )
            for index, value in enumerate(transition_values, 1)
        ]
        for transition in built_transitions:
            if transition.from_stage_id not in stage_ids or (
                transition.to_stage_id is not None
                and transition.to_stage_id not in stage_ids
            ):
                raise QuestSkeletonBuildError(
                    f"transition references an unselected stage: {transition.transition_id}"
                )
        conditions_by_stage = {
            stage.stage_id: {condition.condition_id for condition in stage.conditions}
            for stage in built_stages
        }
        for transition in built_transitions:
            missing_conditions = set(transition.condition_ids) - conditions_by_stage.get(
                transition.from_stage_id, set()
            )
            if missing_conditions:
                raise QuestSkeletonBuildError(
                    f"transition references missing conditions: {sorted(missing_conditions)}"
                )
        stages.extend(built_stages)
        transitions.extend(built_transitions)
        case_counts[case] = {
            "quest_id": questline.quest_id,
            "scope": questline.scope,
            "stages": len(built_stages),
            "transitions": len(built_transitions),
            "tracker_supplement": tracker_ref is not None,
        }

    all_evidence = [
        evidence
        for record in (*questlines, *stages, *transitions)
        for evidence in record.field_evidence
    ]
    all_evidence.extend(
        evidence
        for stage in stages
        for record in (*stage.conditions, *stage.state_changes, *stage.rewards)
        for evidence in record.field_evidence
    )
    evidence_counts = Counter(item.level for item in all_evidence)
    report: dict[str, Any] = {
        "schema_version": 1,
        "captured_at": captured_at,
        "representative_cases": case_counts,
        "source_revisions": {
            "questpath_lang": questpath["revision"],
            "er_quest_tracker": tracker["revision"],
            "representative_config": config_ref.revision,
        },
        "counts": {
            "questlines": len(questlines),
            "quest_stages": len(stages),
            "quest_transitions": len(transitions),
            "quest_dialogue_links": 0,
            "tracker_rewards": supplement_counts["rewards"],
            "tracker_failure_conditions": supplement_counts["failure_conditions"],
        },
        "evidence_levels": {
            level: evidence_counts[level]
            for level in ("guide", "game_script", "reviewed_derivation", "unknown")
        },
        "conflicts": [],
        "unmapped": {
            "rewards": sum(
                reward.mapping_status == "unmapped"
                for stage in stages
                for reward in stage.rewards
            ),
            "locations": sum(not stage.location_entity_ids for stage in stages),
            "dialogue_links": 0,
        },
        "boundaries": {
            "game_script_evidence_available": False,
            "speaker_attribution_available": False,
            "ignored_tracker_fields": [
                "npc.link",
                "npc.image",
                "reward.link",
                "runtime_uuid",
            ],
            "coverage": "representative_only_not_full_41",
        },
    }
    return QuestSkeletonBuild(
        questlines=tuple(sorted(questlines, key=lambda item: item.quest_id)),
        stages=tuple(sorted(stages, key=lambda item: (item.quest_id, item.display_order))),
        transitions=tuple(
            sorted(transitions, key=lambda item: item.transition_id)
        ),
        dialogue_links=(),
        report=report,
    )


def build_quest_skeletons(
    *,
    repository_root: Path,
    source_manifest_path: Path,
    quest_config_path: Path,
) -> QuestSkeletonBuild:
    """Build the complete pinned QuestPath skeleton without guessing script facts."""

    repository_root = repository_root.resolve()
    source_report = validate_quest_source_manifest(
        source_manifest_path,
        repository_root=repository_root,
        check_source_files=True,
        check_git=True,
    )
    if not source_report.ok:
        raise QuestSkeletonBuildError(
            "quest source gate rejected inputs: "
            + "; ".join(issue.message for issue in source_report.issues)
        )
    source_manifest = _json(source_manifest_path)
    config = _json(quest_config_path)
    if config.get("schema_version") != 1 or config.get("mode") != "full":
        raise QuestSkeletonBuildError("full quest config must use schema_version=1 and mode=full")

    captured_at = str(source_manifest["captured_at"])
    import_sources = source_manifest["import_sources"]
    questpath = import_sources["questpath_lang"]
    tracker = import_sources["er_quest_tracker"]
    questpath_root = repository_root / str(questpath["local_path"])
    tracker_root = repository_root / str(tracker["local_path"])
    english = _json(questpath_root / "lang" / "english.json")
    chinese = _json(questpath_root / "lang" / "schinese.json")
    english_ref = _source_ref(
        "questpath_lang_en", questpath, "lang/english.json", captured_at
    )
    chinese_ref = _source_ref(
        "questpath_lang_zh_cn", questpath, "lang/schinese.json", captured_at
    )
    config_ref = _config_ref(
        quest_config_path,
        repository_root,
        captured_at,
        source_id="p9_full_mapping",
        usage_restrictions="人工审阅的全量角色、地点和流程映射；不得提升为游戏脚本证据。",
    )
    entity_catalog = _load_entity_catalog(repository_root / "data" / "p0" / "entities.jsonl")

    source_keys = _quest_source_keys(english, chinese)
    source_coverage = _quest_source_coverage(english, chinese)
    expected_source_coverage = config.get("expected_source_coverage")
    if not isinstance(expected_source_coverage, Mapping):
        raise QuestSkeletonBuildError("full quest config has no expected_source_coverage")
    for key, expected in expected_source_coverage.items():
        if key not in source_coverage or int(expected) != source_coverage[key]:
            raise QuestSkeletonBuildError(
                f"QuestPath coverage drift for {key}: expected {expected}, "
                f"actual {source_coverage.get(key)}"
            )
    declared_coverage = questpath.get("coverage")
    if not isinstance(declared_coverage, Mapping):
        raise QuestSkeletonBuildError("QuestPath source manifest has no coverage declaration")
    manifest_coverage_keys = {
        "questlines": "questlines",
        "stage_titles": "stage_titles",
        "stage_recaps": "stage_recaps",
        "next_steps": "next_steps",
        "hints": "hints",
        "warnings": "warnings",
    }
    coverage_drift = [
        f"{manifest_key}: declared {declared_coverage.get(manifest_key)}, actual {source_coverage[actual_key]}"
        for manifest_key, actual_key in manifest_coverage_keys.items()
        if int(declared_coverage.get(manifest_key, -1)) != source_coverage[actual_key]
    ]
    if coverage_drift:
        raise QuestSkeletonBuildError("QuestPath source manifest coverage drift: " + "; ".join(coverage_drift))

    entries = config.get("questlines")
    if not isinstance(entries, list) or not entries:
        raise QuestSkeletonBuildError("full quest config has no questlines")
    entries_by_source: dict[str, Mapping[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, Mapping):
            raise QuestSkeletonBuildError("full quest config entries must be objects")
        source_key = str(entry.get("source_key", ""))
        if source_key in entries_by_source:
            raise QuestSkeletonBuildError(f"duplicate full quest source key: {source_key}")
        entries_by_source[source_key] = entry
    missing_entries = sorted(set(source_keys) - set(entries_by_source))
    extra_entries = sorted(set(entries_by_source) - set(source_keys))
    if missing_entries or extra_entries:
        raise QuestSkeletonBuildError(
            "full quest config/source mismatch: "
            f"missing={missing_entries}, extra={extra_entries}"
        )

    zone_mappings = config.get("zone_mappings")
    if not isinstance(zone_mappings, Mapping):
        raise QuestSkeletonBuildError("full quest config has no zone_mappings")
    for zone, mapping in zone_mappings.items():
        if not isinstance(mapping, Mapping) or not _source_text(mapping.get("name_en")):
            raise QuestSkeletonBuildError(f"invalid zone mapping: {zone}")
        entity_id = mapping.get("entity_id")
        if entity_id is not None:
            entity = entity_catalog.get(str(entity_id))
            if entity is None or entity.get("entity_type") != "location":
                raise QuestSkeletonBuildError(
                    f"zone mapping is not a location entity: {zone}={entity_id}"
                )

    tracker_files = {
        str(file_entry.get("path"))
        for file_entry in tracker.get("files", [])
        if isinstance(file_entry, Mapping)
    }
    tracker_reward_inventory: list[dict[str, Any]] = []
    for tracker_file in sorted(
        path for path in tracker_files if path.startswith("data/") and path.endswith(".ts")
    ):
        reward_records = _tracker_reward_records(tracker_root / tracker_file)
        tracker_reward_inventory.append(
            {
                "path": tracker_file,
                "reward_count": len(reward_records),
                "reward_names": [name for name, _ in reward_records],
            }
        )
    selected_tracker_files: set[str] = set()
    questlines: list[Questline] = []
    stages: list[QuestStage] = []
    transitions: list[QuestTransition] = []
    acquisitions: list[Acquisition] = []
    issues: list[dict[str, Any]] = []
    branch_candidates: list[dict[str, Any]] = []
    review_values = config.get("branch_reviews", [])
    branch_reviews = {item["stage_id"]: item for item in review_values}
    if len(branch_reviews) != len(review_values):
        raise QuestSkeletonBuildError("duplicate branch review stage")

    reward_audit: list[dict[str, Any]] = []
    scope_counts: Counter[str] = Counter()
    tracker_counts: Counter[str] = Counter()
    reward_counts: Counter[str] = Counter()
    seen_slugs: set[str] = set()

    def add_issue(
        *,
        issue_id: str,
        code: str,
        quest_id: str,
        path: str,
        message: str,
    ) -> None:
        issues.append(
            {
                "issue_id": issue_id,
                "code": code,
                "quest_id": quest_id,
                "path": path,
                "message": message,
            }
        )

    for source_key in source_keys:
        entry = entries_by_source[source_key]
        slug = str(entry.get("slug", ""))
        scope = str(entry.get("scope", ""))
        if not slug or slug in seen_slugs:
            raise QuestSkeletonBuildError(f"duplicate or empty full quest slug: {slug!r}")
        if scope not in {"base_game", "dlc"}:
            raise QuestSkeletonBuildError(f"invalid full quest scope for {source_key}: {scope}")
        seen_slugs.add(slug)
        quest_id = f"er:quest:{slug}"
        scope_counts[scope] += 1

        name_zh = _source_text(chinese.get(source_key + ".name"))
        name_en = _source_text(english.get(source_key + ".name"))
        character_zh = _source_text(chinese.get(source_key + ".character"))
        character_en = _source_text(english.get(source_key + ".character"))
        character_names = _unique_texts((character_zh, character_en))
        character_ids = tuple(
            dict.fromkeys(str(value) for value in entry.get("character_entity_ids", ()))
        )
        invalid_character_ids = [
            entity_id
            for entity_id in character_ids
            if entity_catalog.get(entity_id, {}).get("entity_type") not in {"character", "boss"}
        ]
        if invalid_character_ids:
            raise QuestSkeletonBuildError(
                f"full character mapping is missing or invalid for {source_key}: {invalid_character_ids}"
            )
        if not character_ids:
            add_issue(
                issue_id=f"er:quest-issue:{slug}:character",
                code="unmapped_character",
                quest_id=quest_id,
                path="character_entity_ids",
                message="没有可由现有 P0 实体目录确认的角色端点",
            )
        quest_evidence = [
            _evidence(f"{slug}.name-zh", "name_zh", "guide", (chinese_ref,)),
            _evidence(f"{slug}.name-en", "name_en", "guide", (english_ref,)),
            _evidence(
                f"{slug}.character-names",
                "character_names",
                "guide",
                (english_ref, chinese_ref),
            ),
            _evidence(
                f"{slug}.scope",
                "scope",
                "reviewed_derivation",
                (english_ref, config_ref),
            ),
        ]
        if character_ids:
            quest_evidence.append(
                _evidence(
                    f"{slug}.character-entity-ids",
                    "character_entity_ids",
                    "reviewed_derivation",
                    (english_ref, config_ref),
                )
            )
        questline = Questline(
            schema_version=1,
            quest_id=quest_id,
            name_zh=name_zh,
            name_en=name_en,
            character_names=character_names,
            character_entity_ids=character_ids,
            scope=scope,
            source_refs=_unique_refs((english_ref, chinese_ref, config_ref)),
            field_evidence=tuple(
                QuestFieldEvidence.model_validate(item) for item in quest_evidence
            ),
        )
        questlines.append(questline)

        stage_numbers = _quest_stage_numbers(english, source_key)
        stage_payloads = {
            stage_number: _stage_payload(
                source_key=source_key,
                slug=slug,
                stage_number=stage_number,
                display_order=display_order,
                english=english,
                chinese=chinese,
                english_ref=english_ref,
                chinese_ref=chinese_ref,
                config_ref=config_ref,
            )
            for display_order, stage_number in enumerate(stage_numbers, 1)
        }

        tracker_spec = entry.get("tracker_supplement")
        if tracker_spec is not None:
            if not isinstance(tracker_spec, Mapping):
                raise QuestSkeletonBuildError(f"tracker_supplement must be an object: {source_key}")
            tracker_file = str(tracker_spec.get("file", ""))
            if tracker_file not in tracker_files:
                raise QuestSkeletonBuildError(
                    f"tracker file is not fixed in the source manifest: {tracker_file}"
                )
            tracker_path = tracker_root / tracker_file
            selected_tracker_files.add(tracker_file)
            tracker_ref = _source_ref(
                "er_quest_tracker", tracker, tracker_file, captured_at
            )
            step_zones = _tracker_step_zones(tracker_path)
            stage_map = tracker_spec.get("stage_location_map", {})
            if not isinstance(stage_map, Mapping):
                raise QuestSkeletonBuildError(
                    f"stage_location_map must be an object: {source_key}"
                )
            location_accumulator: dict[int, tuple[list[str], list[str]]] = {}
            mapped_steps: set[int] = set()
            for raw_step, raw_stage in stage_map.items():
                step_id = int(raw_step)
                stage_number = int(raw_stage)
                if step_id not in step_zones:
                    raise QuestSkeletonBuildError(
                        f"tracker stage map references missing step: {source_key} step {step_id}"
                    )
                if stage_number not in stage_payloads:
                    raise QuestSkeletonBuildError(
                        f"tracker stage map references missing quest stage: {source_key} s{stage_number}"
                    )
                zone = step_zones[step_id]
                zone_mapping = zone_mappings.get(zone)
                if not isinstance(zone_mapping, Mapping):
                    raise QuestSkeletonBuildError(
                        f"tracker zone has no stable mapping: {source_key} {zone}"
                    )
                location_names, location_entity_ids = location_accumulator.setdefault(
                    stage_number, ([], [])
                )
                location_names.extend(
                    _unique_texts(
                        (
                            _source_text(zone_mapping.get("name_zh")),
                            _source_text(zone_mapping.get("name_en")),
                        )
                    )
                )
                if zone_mapping.get("entity_id") is not None:
                    location_entity_ids.append(str(zone_mapping["entity_id"]))
                mapped_steps.add(step_id)
            for stage_number, (location_names, location_entity_ids) in sorted(
                location_accumulator.items()
            ):
                _attach_stage_locations(
                    stage_payloads[stage_number],
                    slug=slug,
                    stage_number=stage_number,
                    location_names=location_names,
                    location_entity_ids=location_entity_ids,
                    source_refs=(tracker_ref,),
                    config_ref=config_ref,
                )
            reward_counts.update(
                _add_full_tracker_rewards(
                    supplement=tracker_spec,
                    slug=slug,
                    questline=questline,
                    stage_payloads=stage_payloads,
                    tracker_root=tracker_root,
                    tracker_ref=tracker_ref,
                    english_ref=english_ref,
                    chinese_ref=chinese_ref,
                    config_ref=config_ref,
                    entity_catalog=entity_catalog,
                    issues=issues,
                    reward_audit=reward_audit,
                    acquisitions=acquisitions,
                )
            )
            tracker_counts["files"] += 1
            tracker_counts["steps"] += len(step_zones)
            tracker_counts["mapped_steps"] += len(mapped_steps)
            for step_id in sorted(set(step_zones) - mapped_steps):
                add_issue(
                    issue_id=f"er:quest-issue:{slug}:tracker-step:{step_id}",
                    code="unmapped_tracker_step",
                    quest_id=quest_id,
                    path=f"tracker_supplement.stage_location_map[{step_id}]",
                    message=f"固定 tracker 步骤 {step_id} 与 QuestPath 阶段没有安全的一对一映射",
                )

        for stage_number, payload in stage_payloads.items():
            source_text = " ".join(
                str(payload.get(field) or "")
                for field in (
                    "next_zh",
                    "next_en",
                    "hint_zh",
                    "hint_en",
                    "warning_zh",
                    "warning_en",
                )
            )
            marker = _BRANCH_MARKERS.search(source_text)
            if marker:
                candidate = {
                    "issue_id": f"er:quest-issue:{slug}:stage:s{stage_number}:branch",
                    "quest_id": quest_id,
                    "stage_id": f"{quest_id}:stage:s{stage_number}",
                    "source_field": "guide_text",
                    "marker": marker.group(0),
                }
                review = branch_reviews.get(candidate["stage_id"])
                if review is not None:
                    if review.get("decision") not in {"mapped", "not_branch"} or not review.get("note"):
                        raise QuestSkeletonBuildError("invalid branch review decision")
                    if review.get("guide_sha256") != hashlib.sha256(source_text.encode("utf-8")).hexdigest():
                        raise QuestSkeletonBuildError("branch review guide text drift: " + candidate["stage_id"])
                    candidate["review"] = review
                branch_candidates.append(candidate)
                add_issue(
                    issue_id=candidate["issue_id"],
                    code="reviewed_guide_branch" if review else "guide_branch_candidate",
                    quest_id=quest_id,
                    path=f"stage:s{stage_number}",
                    message=str(review["note"]) if review else "攻略文本包含可选/分支语义；未审阅，不升级为脚本事实",
                )
            if not payload["location_entity_ids"]:
                add_issue(
                    issue_id=f"er:quest-issue:{slug}:stage:s{stage_number}:location",
                    code="unmapped_location",
                    quest_id=quest_id,
                    path=f"stage:s{stage_number}.location_entity_ids",
                    message="该阶段没有可由结构化来源确认的 P0 地点实体端点",
                )

        built_stages = [
            QuestStage.model_validate(stage_payloads[stage_number])
            for stage_number in stage_numbers
        ]
        stage_ids = {stage.stage_id for stage in built_stages}
        transition_values = entry.get("transitions")
        if transition_values is None:
            transition_values = _default_transition_values(stage_numbers)
        if not isinstance(transition_values, list) or not transition_values:
            raise QuestSkeletonBuildError(f"full quest transitions are empty: {source_key}")
        built_transitions = [
            _transition(
                slug=slug,
                index=index,
                value=dict(value),
                default_sources=_unique_refs((english_ref, config_ref)),
            )
            for index, value in enumerate(transition_values, 1)
            if isinstance(value, Mapping)
        ]
        if len(built_transitions) != len(transition_values):
            raise QuestSkeletonBuildError(f"full quest transitions must be objects: {source_key}")
        for transition in built_transitions:
            if transition.from_stage_id not in stage_ids or (
                transition.to_stage_id is not None
                and transition.to_stage_id not in stage_ids
            ):
                raise QuestSkeletonBuildError(
                    f"full transition references a missing stage: {transition.transition_id}"
                )
        stages.extend(built_stages)
        transitions.extend(built_transitions)

    if branch_reviews and set(branch_reviews) != {item["stage_id"] for item in branch_candidates}:
        raise QuestSkeletonBuildError("branch review inventory differs from guide candidates")

    expected_scopes = config.get("expected_scope_counts")
    if not isinstance(expected_scopes, Mapping):
        raise QuestSkeletonBuildError("full quest config has no expected_scope_counts")
    for scope in ("base_game", "dlc"):
        if int(expected_scopes.get(scope, -1)) != scope_counts[scope]:
            raise QuestSkeletonBuildError(
                f"full quest scope drift for {scope}: expected {expected_scopes.get(scope)}, "
                f"actual {scope_counts[scope]}"
            )

    tracker_reward_inventory_count = sum(
        int(item["reward_count"]) for item in tracker_reward_inventory
    )
    selected_tracker_reward_count = sum(
        int(item["reward_count"])
        for item in tracker_reward_inventory
        if item["path"] in selected_tracker_files
    )
    unselected_tracker_reward_count = (
        tracker_reward_inventory_count - selected_tracker_reward_count
    )

    all_evidence = [
        evidence
        for record in (*questlines, *stages, *transitions)
        for evidence in record.field_evidence
    ]
    all_evidence.extend(
        evidence
        for stage in stages
        for record in (*stage.conditions, *stage.state_changes, *stage.rewards)
        for evidence in record.field_evidence
    )
    evidence_counts = Counter(item.level for item in all_evidence)
    unmapped_counts = Counter(
        issue["code"]
        for issue in issues
        if issue["code"] in {"unmapped_character", "unmapped_location", "unmapped_tracker_step"}
    )
    report: dict[str, Any] = {
        "schema_version": 1,
        "captured_at": captured_at,
        "source_revisions": {
            "questpath_lang": questpath["revision"],
            "er_quest_tracker": tracker["revision"],
            "full_mapping_config": config_ref.revision,
        },
        "source_coverage": source_coverage,
        "scope_counts": dict(sorted(scope_counts.items())),
        "counts": {
            "questlines": len(questlines),
            "quest_stages": len(stages),
            "quest_transitions": len(transitions),
            "quest_dialogue_links": 0,
            "mapped_stage_locations": sum(bool(stage.location_entity_ids) for stage in stages),
            "tracker_files": tracker_counts["files"],
            "tracker_steps": tracker_counts["steps"],
            "tracker_steps_mapped": tracker_counts["mapped_steps"],
            "tracker_reward_inventory": tracker_reward_inventory_count,
            "unselected_tracker_rewards": unselected_tracker_reward_count,
            "source_rewards": reward_counts["source_rewards"],
            "staged_rewards": reward_counts["staged_rewards"],
            "quest_rewards": sum(
                len(stage.rewards) for stage in stages
            ),
            "quest_reward_acquisitions": len(acquisitions),
        },
        "evidence_levels": {
            level: evidence_counts[level]
            for level in ("guide", "game_script", "reviewed_derivation", "unknown")
        },
        "conflicts": [],
        "unmapped": {
            "characters": unmapped_counts["unmapped_character"],
            "locations": unmapped_counts["unmapped_location"],
            "tracker_steps": unmapped_counts["unmapped_tracker_step"],
            "rewards": reward_counts["unmapped_rewards"],
            "ambiguous_rewards": reward_counts["ambiguous_rewards"],
            "unselected_tracker_rewards": unselected_tracker_reward_count,
            "branch_candidates": sum("review" not in item for item in branch_candidates),
            "dialogue_links": 0,
        },
        "reward_audit": sorted(
            reward_audit,
            key=lambda item: (
                str(item["quest_id"]),
                item["stage_number"] is None,
                int(item["stage_number"] or 0),
                str(item["reward_name"]),
            ),
        ),
        "reward_sources": {
            "questpath_stage_contexts": sum(
                item["stage_number"] is not None for item in reward_audit
            ),
            "er_quest_tracker_selected": selected_tracker_reward_count,
            "er_quest_tracker_inventory": tracker_reward_inventory_count,
            "er_quest_tracker_unselected": unselected_tracker_reward_count,
            "merged_stage_contexts": reward_counts["staged_rewards"],
        },
        "tracker_reward_inventory": tracker_reward_inventory,
        "branch_review_counts": dict(Counter(
            item.get("review", {}).get("decision", "unresolved") for item in branch_candidates
        )),
        "branch_candidates": sorted(branch_candidates, key=lambda item: item["issue_id"]),
        "issues": sorted(issues, key=lambda item: item["issue_id"]),
        "boundaries": {
            "game_script_evidence_available": False,
            "speaker_attribution_available": False,
            "coverage": "full_41",
            "source_records": "all_41_generated",
            "reward_coverage": "selected_tracker_supplements_only; unselected tracker reward entries remain audit-only",
            "branch_semantics": "explicit reviewed guide edges; no game-script claim; review text hashes pinned",
            "ignored_tracker_fields": [
                "npc.link",
                "npc.image",
                "reward.link",
                "runtime_uuid",
                "failureConditions",
            ],
        },
    }
    return QuestSkeletonBuild(
        questlines=tuple(sorted(questlines, key=lambda item: item.quest_id)),
        stages=tuple(sorted(stages, key=lambda item: (item.quest_id, item.display_order))),
        transitions=tuple(sorted(transitions, key=lambda item: item.transition_id)),
        dialogue_links=(),
        report=report,
        acquisitions=tuple(
            sorted(acquisitions, key=lambda item: item.acquisition_id)
        ),
    )


def _write_jsonl(path: Path, records: Iterable[Any]) -> tuple[int, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps(
            record.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        for record in records
    ]
    rendered = "".join(line + "\n" for line in lines)
    path.write_text(rendered, encoding="utf-8", newline="\n")
    return len(lines), hashlib.sha256(rendered.encode("utf-8")).hexdigest()


def write_quest_skeleton_build(
    build: QuestSkeletonBuild, output_root: Path
) -> Mapping[str, Any]:
    output_root.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, Any] = {}
    for filename, records in (
        ("questlines.jsonl", build.questlines),
        ("quest_stages.jsonl", build.stages),
        ("quest_transitions.jsonl", build.transitions),
        ("quest_dialogue_links.jsonl", build.dialogue_links),
    ):
        records_count, digest = _write_jsonl(output_root / filename, records)
        outputs[filename] = {"records": records_count, "sha256": digest}
    if build.acquisitions:
        records_count, digest = _write_jsonl(
            output_root / "quest_reward_acquisitions.jsonl", build.acquisitions
        )
        outputs["quest_reward_acquisitions.jsonl"] = {
            "records": records_count,
            "sha256": digest,
        }
    fingerprint_material = json.dumps(
        {
            "outputs": outputs,
            "source_revisions": build.report["source_revisions"],
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    report = dict(build.report)
    report["outputs"] = outputs
    report["build_fingerprint"] = "sha256:" + hashlib.sha256(
        fingerprint_material.encode("utf-8")
    ).hexdigest()
    (output_root / "quality_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return report


def write_representative_quest_build(
    build: QuestSkeletonBuild, output_root: Path
) -> Mapping[str, Any]:
    """Backward-compatible writer name for the P1 representative build."""

    return write_quest_skeleton_build(build, output_root)


__all__ = [
    "QuestSkeletonBuild",
    "QuestSkeletonBuildError",
    "build_quest_skeletons",
    "build_representative_quest_skeletons",
    "merge_quest_reward_acquisitions",
    "write_quest_skeleton_build",
    "write_representative_quest_build",
]

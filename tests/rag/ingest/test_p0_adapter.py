from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from elden_rag.domain.p0 import (
    P0DomainContract,
    QuestCondition,
    QuestDialogueLink,
    QuestRewardRef,
    QuestTransition,
    Questline,
)
from elden_rag.ingest import ImportValidationError, P0Adapter


REPO_ROOT = Path(__file__).resolve().parents[3]


def _source_ref() -> dict[str, object]:
    return {
        "source_id": "fixture",
        "kind": "fact",
        "path": "fixture/source.json",
        "revision": "fixture-v1",
        "captured_at": "2026-09-12",
        "game_version": "fixture-game-v1",
        "license": "test-only",
        "usage_restrictions": "test-only",
    }


def _quest_evidence(
    suffix: str,
    field_path: str,
    level: str = "guide",
) -> dict[str, object]:
    return {
        "evidence_id": f"er:quest-evidence:{suffix}",
        "field_path": field_path,
        "level": level,
        "source_refs": [] if level == "unknown" else [_source_ref()],
        "note": None,
    }


def _write_jsonl(path: Path, records: list[dict[str, object]]) -> None:
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )


def _build_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    p0_root = tmp_path / "data" / "p0"
    p0_root.mkdir(parents=True)
    documents_path = tmp_path / "data" / "normalized" / "documents.jsonl"
    documents_path.parent.mkdir(parents=True)
    schema_path = tmp_path / "schemas" / "p0.schema.json"
    schema_path.parent.mkdir()
    schema_path.write_text(
        json.dumps(
            {
                "$defs": {
                    "character_relationship": {
                        "properties": {"schema_version": {"const": 1}}
                    },
                    "questline": {"properties": {"schema_version": {"const": 1}}},
                    "quest_stage": {"properties": {"schema_version": {"const": 1}}},
                    "quest_transition": {"properties": {"schema_version": {"const": 1}}},
                    "quest_dialogue_link": {"properties": {"schema_version": {"const": 1}}},
                }
            }
        ),
        encoding="utf-8",
    )

    entities = [
        {
            "schema_version": 1,
            "entity_id": "er:npc:1",
            "game_id": "NpcName:1",
            "entity_type": "character",
            "subcategory": "NPC",
            "name_zh": "甲",
            "name_en": "A",
            "aliases": [],
            "identity_id": "identity:a",
            "form_id": "base",
            "identity_primary": True,
            "shared_aliases": ["甲"],
            "form_aliases": [],
            "evidence_aliases": [],
            "evidence_document_ids": ["fixture:doc:1"],
            "is_dlc": False,
            "description": "甲的描述",
            "verification_status": "verified_by_game_id_and_manual_mapping",
            "source_refs": [_source_ref()],
        },
        {
            "schema_version": 1,
            "entity_id": "er:npc:2",
            "game_id": "NpcName:2",
            "entity_type": "boss",
            "subcategory": "BOSS",
            "name_zh": "乙",
            "name_en": "B",
            "aliases": [],
            "identity_id": None,
            "form_id": None,
            "identity_primary": False,
            "shared_aliases": [],
            "form_aliases": [],
            "evidence_aliases": [],
            "evidence_document_ids": [],
            "is_dlc": True,
            "description": None,
            "verification_status": "verified_by_game_id_and_manual_mapping",
            "source_refs": [_source_ref()],
        },
    ]
    stats = [
        {
            "schema_version": 1,
            "entity_id": "er:npc:1",
            "game_version": "fixture-game-v1",
            "context": "shared",
            "damage_types": None,
            "requirements": None,
            "scaling": None,
            "weight": None,
            "fp_cost": 10,
            "stamina_cost": None,
            "status_buildup": None,
            "upgrade_level": None,
            "affinity": None,
            "source_refs": [_source_ref()],
        }
    ]
    acquisitions = [
        {
            "schema_version": 1,
            "acquisition_id": "fixture:acq:1",
            "entity_id": "er:npc:1",
            "region": "测试区域",
            "location": "测试地点",
            "acquisition_type": "pickup",
            "source_entity": None,
            "requirements": None,
            "prerequisites": None,
            "earliest_stage": None,
            "is_repeatable": False,
            "local_param_row_id": "1",
            "source_flag_id": None,
            "source_record_id": "1",
            "source_tags": ["fixture"],
            "verification_status": "verified_item_id_with_derived_region",
            "source_refs": [_source_ref()],
        }
    ]
    tags = [
        {
            "schema_version": 1,
            "tag_id": "fixture:tag:1",
            "entity_id": "er:npc:1",
            "theme": "fire",
            "subtype": "fire",
            "relation": "lore_or_appearance_only",
            "basis": "game_text",
            "evidence": "火焰",
            "include_in_build": False,
            "source_refs": [_source_ref()],
        }
    ]
    relationships = [
        {
            "schema_version": 1,
            "relationship_id": "fixture:rel:1",
            "source_entity_id": "er:npc:1",
            "source_entity_name": "甲",
            "relationship_type": "hostile_to",
            "relationship_category": "hostility",
            "target_entity_id": "er:npc:2",
            "target_entity_name": "乙",
            "directionality": "directed",
            "confidence": 1,
            "certainty": "confirmed",
            "assertion_type": "direct_fact",
            "inference_note": None,
            "event_name": None,
            "evidence": [
                {
                    "document_id": "fixture:doc:1",
                    "quote": "直接证据",
                    "source_url": None,
                    "source_table": "Fixture",
                    "source_record_ids": ["1"],
                    "source_ref": _source_ref(),
                }
            ],
            "source_refs": [_source_ref()],
        }
    ]
    documents = [
        {
            "schema_version": 1,
            "id": "fixture:doc:1",
            "category": "世界",
            "subcategory": "测试",
            "language": "zh-CN",
            "title": "测试文本",
            "text": "这是一条直接证据。",
            "metadata": {"is_dlc": False},
            "source": {
                "dataset": "fixture",
                "file": "fixture.json",
                "license": "test-only",
                "record_ids": ["1"],
                "repository_url": None,
                "revision": "fixture-v1",
                "table": "Fixture",
                "url": "",
            },
        }
    ]
    files = {
        "entities.jsonl": entities,
        "pve_stats.jsonl": stats,
        "acquisitions.jsonl": acquisitions,
        "theme_tags.jsonl": tags,
        "character_relationships.jsonl": relationships,
        "reviews.jsonl": [],
    }
    for name, records in files.items():
        _write_jsonl(p0_root / name, records)
    _write_jsonl(documents_path, documents)
    quality = {
        "schema_version": 1,
        "confirmed_gaps": ["fixture gap"],
        "counts": {
            "entities.jsonl": 2,
            "pve_stats.jsonl": 1,
            "acquisitions.jsonl": 1,
            "theme_tags.jsonl": 1,
            "character_relationships.jsonl": 1,
            "reviews.jsonl": 0,
        },
        "legacy_source_audit": {"legacy_documents": {"documents_total": 1}},
    }
    (p0_root / "quality_report.json").write_text(
        json.dumps(quality, ensure_ascii=False), encoding="utf-8"
    )
    return p0_root, documents_path, schema_path


def _add_quest_fixture(paths: tuple[Path, Path, Path]) -> None:
    p0_root, _, _ = paths
    questline = {
        "schema_version": 1,
        "quest_id": "er:quest:sample",
        "name_zh": "示例支线",
        "name_en": "Sample quest",
        "character_names": ["甲"],
        "character_entity_ids": ["er:npc:1"],
        "scope": "base_game",
        "source_refs": [_source_ref()],
        "field_evidence": [
            _quest_evidence("sample.name-zh", "name_zh"),
            _quest_evidence("sample.name-en", "name_en"),
            _quest_evidence("sample.characters", "character_names"),
            _quest_evidence(
                "sample.character-ids", "character_entity_ids", "reviewed_derivation"
            ),
            _quest_evidence("sample.scope", "scope"),
        ],
    }
    condition = {
        "condition_id": "er:quest-condition:sample.s1.talk",
        "condition_type": "guide_instruction",
        "summary_zh": "与甲交谈",
        "summary_en": "Talk to A",
        "operator": "unknown",
        "expected_value": None,
        "internal_ref": None,
        "field_evidence": [
            _quest_evidence("sample.s1.condition-type", "condition_type"),
            _quest_evidence("sample.s1.condition-zh", "summary_zh"),
            _quest_evidence("sample.s1.condition-en", "summary_en"),
        ],
    }
    stages = [
        {
            "schema_version": 1,
            "stage_id": "er:quest:sample:stage:s1",
            "quest_id": "er:quest:sample",
            "display_order": 1,
            "title_zh": "初次交谈",
            "title_en": "First meeting",
            "recap_zh": None,
            "recap_en": None,
            "next_zh": "与甲交谈。",
            "next_en": "Talk to A.",
            "hint_zh": None,
            "hint_en": None,
            "warning_zh": None,
            "warning_en": None,
            "conditions": [condition],
            "state_changes": [],
            "location_names": ["测试地点"],
            "location_entity_ids": [],
            "rewards": [],
            "script_verification_status": "unverified",
            "source_refs": [_source_ref()],
            "field_evidence": [
                _quest_evidence("sample.s1.order", "display_order"),
                _quest_evidence("sample.s1.title-zh", "title_zh"),
                _quest_evidence("sample.s1.title-en", "title_en"),
                _quest_evidence("sample.s1.next-zh", "next_zh"),
                _quest_evidence("sample.s1.next-en", "next_en"),
                _quest_evidence("sample.s1.locations", "location_names"),
                _quest_evidence(
                    "sample.s1.script-status",
                    "script_verification_status",
                    "unknown",
                ),
            ],
        },
        {
            "schema_version": 1,
            "stage_id": "er:quest:sample:stage:s2",
            "quest_id": "er:quest:sample",
            "display_order": 2,
            "title_zh": "完成",
            "title_en": "Complete",
            "recap_zh": "你完成了示例支线。",
            "recap_en": "You completed the sample quest.",
            "next_zh": None,
            "next_en": None,
            "hint_zh": None,
            "hint_en": None,
            "warning_zh": None,
            "warning_en": None,
            "conditions": [],
            "state_changes": [],
            "location_names": [],
            "location_entity_ids": [],
            "rewards": [],
            "script_verification_status": "unverified",
            "source_refs": [_source_ref()],
            "field_evidence": [
                _quest_evidence("sample.s2.order", "display_order"),
                _quest_evidence("sample.s2.title-zh", "title_zh"),
                _quest_evidence("sample.s2.title-en", "title_en"),
                _quest_evidence("sample.s2.recap-zh", "recap_zh"),
                _quest_evidence("sample.s2.recap-en", "recap_en"),
                _quest_evidence(
                    "sample.s2.script-status",
                    "script_verification_status",
                    "unknown",
                ),
            ],
        },
    ]
    transitions = [
        {
            "schema_version": 1,
            "transition_id": "er:quest-transition:sample.s1-s2",
            "quest_id": "er:quest:sample",
            "from_stage_id": "er:quest:sample:stage:s1",
            "to_stage_id": "er:quest:sample:stage:s2",
            "transition_type": "normal",
            "condition_ids": ["er:quest-condition:sample.s1.talk"],
            "branch_group": None,
            "label_zh": None,
            "label_en": None,
            "source_refs": [_source_ref()],
            "field_evidence": [
                _quest_evidence("sample.s1-s2.from", "from_stage_id"),
                _quest_evidence("sample.s1-s2.to", "to_stage_id"),
                _quest_evidence("sample.s1-s2.type", "transition_type"),
                _quest_evidence("sample.s1-s2.conditions", "condition_ids"),
            ],
        },
        {
            "schema_version": 1,
            "transition_id": "er:quest-transition:sample.s2-end",
            "quest_id": "er:quest:sample",
            "from_stage_id": "er:quest:sample:stage:s2",
            "to_stage_id": None,
            "transition_type": "terminal",
            "condition_ids": [],
            "branch_group": None,
            "label_zh": "任务结束",
            "label_en": "Quest complete",
            "source_refs": [_source_ref()],
            "field_evidence": [
                _quest_evidence("sample.s2-end.from", "from_stage_id"),
                _quest_evidence("sample.s2-end.type", "transition_type"),
                _quest_evidence("sample.s2-end.label-zh", "label_zh"),
                _quest_evidence("sample.s2-end.label-en", "label_en"),
            ],
        },
    ]
    dialogue_links = []
    for suffix, stage_id, attribution in (
        ("s1", "er:quest:sample:stage:s1", "script"),
        ("s2", "er:quest:sample:stage:s2", "unknown"),
    ):
        evidence = [
            _quest_evidence(
                f"sample.{suffix}.dialogue-stage",
                "stage_id",
                "game_script",
            ),
            _quest_evidence(
                f"sample.{suffix}.dialogue-document", "document_id", "game_script"
            ),
            _quest_evidence(
                f"sample.{suffix}.speaker-attribution",
                "speaker_attribution",
                "game_script",
            ),
        ]
        speaker_entity_id = "er:npc:1" if attribution == "script" else None
        if speaker_entity_id:
            evidence.append(
                _quest_evidence(
                    f"sample.{suffix}.speaker", "speaker_entity_id", "game_script"
                )
            )
        dialogue_links.append(
            {
                "schema_version": 1,
                "dialogue_link_id": f"er:quest-dialogue:sample.{suffix}.doc1",
                "stage_id": stage_id,
                "document_id": "fixture:doc:1",
                "speaker_entity_id": speaker_entity_id,
                "speaker_attribution": attribution,
                "source_refs": [_source_ref()],
                "field_evidence": evidence,
            }
        )

    for name, records in (
        ("questlines.jsonl", [questline]),
        ("quest_stages.jsonl", stages),
        ("quest_transitions.jsonl", transitions),
        ("quest_dialogue_links.jsonl", dialogue_links),
    ):
        _write_jsonl(p0_root / name, records)
    quality_path = p0_root / "quality_report.json"
    quality = json.loads(quality_path.read_text(encoding="utf-8"))
    quality["counts"].update(
        {
            "questlines.jsonl": 1,
            "quest_stages.jsonl": 2,
            "quest_transitions.jsonl": 2,
            "quest_dialogue_links.jsonl": 2,
        }
    )
    quality_path.write_text(json.dumps(quality, ensure_ascii=False), encoding="utf-8")


def _adapter(paths: tuple[Path, Path, Path], *, include_pvp: bool = False) -> P0Adapter:
    p0_root, documents_path, schema_path = paths
    return P0Adapter(
        p0_root=p0_root,
        documents_path=documents_path,
        schema_path=schema_path,
        include_pvp=include_pvp,
    )


def _file_state(path: Path) -> tuple[str, int]:
    return hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns


def test_fixture_import_preserves_boundaries_and_emits_valid_report(tmp_path: Path) -> None:
    paths = _build_fixture(tmp_path)
    snapshot = _adapter(paths).load()

    assert snapshot.report.status == "accepted"
    assert snapshot.report.counts == {
        "entities": 2,
        "numeric_stats": 1,
        "acquisitions": 1,
        "theme_tags": 1,
        "relationships": 1,
        "documents": 1,
        "reviews": 0,
    }
    assert snapshot.report.gaps == ("fixture gap",)
    assert snapshot.entities[0].identity_id == "identity:a"
    assert snapshot.entities[1].is_dlc is True
    assert snapshot.numeric_stats[0].context == "shared"
    assert snapshot.relationships[0].assertion_type == "direct_fact"

    schema = json.loads(
        (REPO_ROOT / "schemas" / "rag" / "p0-import.schema.json").read_text(encoding="utf-8")
    )
    Draft202012Validator(schema).validate(snapshot.report.model_dump(mode="json"))


def test_pydantic_contract_exports_all_record_schemas() -> None:
    definitions = P0DomainContract.model_json_schema()["$defs"]
    assert {
        "Entity",
        "NumericStat",
        "Acquisition",
        "ThemeTag",
        "CharacterRelationship",
        "TextDocument",
        "SourceRef",
        "QuestFieldEvidence",
        "QuestCondition",
        "QuestStateChange",
        "QuestRewardRef",
        "Questline",
        "QuestStage",
        "QuestTransition",
        "QuestDialogueLink",
    } <= definitions.keys()


def test_optional_quest_records_are_loaded_and_cross_linked(tmp_path: Path) -> None:
    paths = _build_fixture(tmp_path)
    _add_quest_fixture(paths)

    snapshot = _adapter(paths).load()

    assert snapshot.report.status == "accepted"
    assert snapshot.report.counts["questlines"] == 1
    assert snapshot.report.counts["quest_stages"] == 2
    assert snapshot.report.counts["quest_transitions"] == 2
    assert snapshot.report.counts["quest_dialogue_links"] == 2
    assert snapshot.questlines[0].character_entity_ids == ("er:npc:1",)
    assert snapshot.quest_transitions[-1].transition_type == "terminal"
    assert {
        link.stage_id for link in snapshot.quest_dialogue_links
    } == {"er:quest:sample:stage:s1", "er:quest:sample:stage:s2"}

    schema = json.loads((REPO_ROOT / "schemas" / "p0.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    for definition, records in (
        ("questline", snapshot.questlines),
        ("quest_stage", snapshot.quest_stages),
        ("quest_transition", snapshot.quest_transitions),
        ("quest_dialogue_link", snapshot.quest_dialogue_links),
    ):
        validator = Draft202012Validator(
            {"$ref": f"#/$defs/{definition}", "$defs": schema["$defs"]}
        )
        for record in records:
            validator.validate(record.model_dump(mode="json"))


def test_dlc_quest_and_all_branch_types_share_one_contract() -> None:
    quest = Questline.model_validate(
        {
            "schema_version": 1,
            "quest_id": "er:quest:dlc-sample",
            "name_zh": "DLC 示例",
            "name_en": "DLC sample",
            "character_names": ["DLC NPC"],
            "character_entity_ids": [],
            "scope": "dlc",
            "source_refs": [_source_ref()],
            "field_evidence": [
                _quest_evidence("dlc.name-zh", "name_zh"),
                _quest_evidence("dlc.name-en", "name_en"),
                _quest_evidence("dlc.characters", "character_names"),
                _quest_evidence("dlc.scope", "scope"),
            ],
        }
    )
    assert quest.scope == "dlc"

    base = {
        "schema_version": 1,
        "quest_id": "er:quest:sample",
        "from_stage_id": "er:quest:sample:stage:s1",
        "condition_ids": [],
        "label_zh": None,
        "label_en": None,
        "source_refs": [_source_ref()],
    }
    cases = (
        ("normal", "er:quest:sample:stage:s2", None),
        ("optional", "er:quest:sample:stage:s2", None),
        ("failure", "er:quest:sample:stage:s2", None),
        ("exclusive", "er:quest:sample:stage:s2", "ending"),
        ("terminal", None, None),
    )
    for index, (transition_type, target, branch_group) in enumerate(cases):
        transition = QuestTransition.model_validate(
            {
                **base,
                "transition_id": f"er:quest-transition:sample.case-{index}",
                "to_stage_id": target,
                "transition_type": transition_type,
                "branch_group": branch_group,
                "field_evidence": [
                    _quest_evidence(
                        f"sample.case-{index}.from", "from_stage_id"
                    ),
                    *(
                        [
                            _quest_evidence(
                                f"sample.case-{index}.to", "to_stage_id"
                            )
                        ]
                        if target
                        else []
                    ),
                    _quest_evidence(f"sample.case-{index}.type", "transition_type"),
                    *(
                        [
                            _quest_evidence(
                                f"sample.case-{index}.branch", "branch_group"
                            )
                        ]
                        if branch_group
                        else []
                    ),
                ],
            }
        )
        assert transition.transition_type == transition_type


def test_game_assertions_and_speaker_attribution_cannot_use_guide_evidence() -> None:
    with pytest.raises(ValidationError, match="game-script evidence"):
        QuestCondition.model_validate(
            {
                "condition_id": "er:quest-condition:sample.flag",
                "condition_type": "event_flag",
                "summary_zh": "旗标已开启",
                "summary_en": None,
                "operator": "is_true",
                "expected_value": True,
                "internal_ref": "event_flag:1",
                "field_evidence": [
                    _quest_evidence("sample.flag.type", "condition_type"),
                    _quest_evidence("sample.flag.summary", "summary_zh"),
                    _quest_evidence("sample.flag.internal", "internal_ref"),
                    _quest_evidence("sample.flag.operator", "operator"),
                    _quest_evidence("sample.flag.value", "expected_value"),
                ],
            }
        )

    with pytest.raises(ValidationError, match="script speaker attribution"):
        QuestDialogueLink.model_validate(
            {
                "schema_version": 1,
                "dialogue_link_id": "er:quest-dialogue:sample.invalid-speaker",
                "stage_id": "er:quest:sample:stage:s1",
                "document_id": "fixture:doc:1",
                "speaker_entity_id": "er:npc:1",
                "speaker_attribution": "script",
                "source_refs": [_source_ref()],
                "field_evidence": [
                    _quest_evidence(
                        "sample.invalid-speaker.stage",
                        "stage_id",
                        "game_script",
                    ),
                    _quest_evidence(
                        "sample.invalid-speaker.document",
                        "document_id",
                        "game_script",
                    ),
                    _quest_evidence(
                        "sample.invalid-speaker.mode",
                        "speaker_attribution",
                        "reviewed_derivation",
                    ),
                    _quest_evidence(
                        "sample.invalid-speaker.entity",
                        "speaker_entity_id",
                        "reviewed_derivation",
                    ),
                ],
            }
        )


def test_reward_mapping_and_field_provenance_fail_closed() -> None:
    with pytest.raises(ValidationError, match="mapped quest rewards require"):
        QuestRewardRef.model_validate(
            {
                "reward_ref_id": "er:quest-reward:sample.reward",
                "entity_id": None,
                "name_zh": "示例奖励",
                "name_en": None,
                "amount": 1,
                "mapping_status": "mapped",
                "field_evidence": [
                    _quest_evidence("sample.reward.name", "name_zh"),
                    _quest_evidence("sample.reward.amount", "amount"),
                    _quest_evidence("sample.reward.status", "mapping_status"),
                ],
            }
        )

    with pytest.raises(ValidationError, match="missing field evidence"):
        Questline.model_validate(
            {
                "schema_version": 1,
                "quest_id": "er:quest:missing-evidence",
                "name_zh": "缺证据",
                "name_en": None,
                "character_names": ["甲"],
                "character_entity_ids": [],
                "scope": "base_game",
                "source_refs": [_source_ref()],
                "field_evidence": [
                    _quest_evidence("missing.name", "name_zh"),
                    _quest_evidence("missing.characters", "character_names"),
                ],
            }
        )


@pytest.mark.parametrize(
    ("filename", "mutate", "expected_code"),
    [
        (
            "quest_transitions.jsonl",
            lambda records: records[0].update(
                to_stage_id="er:quest:sample:stage:missing"
            ),
            "dangling_stage",
        ),
        (
            "quest_transitions.jsonl",
            lambda records: records.append(dict(records[0])),
            "duplicate_id",
        ),
        (
            "quest_dialogue_links.jsonl",
            lambda records: records[0].update(document_id="missing:dialogue"),
            "dangling_source",
        ),
    ],
)
def test_invalid_quest_links_are_rejected(
    tmp_path: Path, filename: str, mutate, expected_code: str
) -> None:
    paths = _build_fixture(tmp_path)
    _add_quest_fixture(paths)
    path = paths[0] / filename
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    mutate(records)
    _write_jsonl(path, records)
    quality_path = paths[0] / "quality_report.json"
    quality = json.loads(quality_path.read_text(encoding="utf-8"))
    quality["counts"][filename] = len(records)
    quality_path.write_text(json.dumps(quality), encoding="utf-8")

    with pytest.raises(ImportValidationError) as caught:
        _adapter(paths).load()

    assert expected_code in {item.code for item in caught.value.report.rejected}


@pytest.mark.parametrize(
    ("role", "mutate", "expected_code"),
    [
        ("pve_stats.jsonl", lambda value: value.update(entity_id="er:npc:missing"), "dangling_entity"),
        ("pve_stats.jsonl", lambda value: value.update(context="pvp"), "pvp_requires_opt_in"),
        ("entities.jsonl", lambda value: value.update(schema_version=2), "invalid_record"),
        ("character_relationships.jsonl", lambda value: value.update(certainty="high"), "invalid_record"),
        (
            "character_relationships.jsonl",
            lambda value: value["evidence"][0].update(document_id="missing:doc"),
            "dangling_source",
        ),
    ],
)
def test_invalid_fact_inputs_are_rejected(
    tmp_path: Path, role: str, mutate, expected_code: str
) -> None:
    paths = _build_fixture(tmp_path)
    path = paths[0] / role
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    mutate(records[0])
    _write_jsonl(path, records)

    with pytest.raises(ImportValidationError) as caught:
        _adapter(paths).load()

    assert caught.value.report.status == "rejected"
    assert expected_code in {item.code for item in caught.value.report.rejected}


def test_reviews_are_not_silently_imported(tmp_path: Path) -> None:
    paths = _build_fixture(tmp_path)
    _write_jsonl(paths[0] / "reviews.jsonl", [{"schema_version": 1}])

    with pytest.raises(ImportValidationError) as caught:
        _adapter(paths).load()

    assert caught.value.report.rejected[0].code == "opinion_not_imported"


def test_explicit_pvp_opt_in_preserves_context(tmp_path: Path) -> None:
    paths = _build_fixture(tmp_path)
    path = paths[0] / "pve_stats.jsonl"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["context"] = "pvp"
    _write_jsonl(path, [record])

    snapshot = _adapter(paths, include_pvp=True).load()

    assert snapshot.numeric_stats[0].context == "pvp"


def test_full_p0_import_is_read_only_and_matches_declared_counts() -> None:
    input_paths = [
        *(REPO_ROOT / "data" / "p0").glob("*.jsonl"),
        REPO_ROOT / "data" / "p0" / "quality_report.json",
        REPO_ROOT / "data" / "normalized" / "documents.jsonl",
        REPO_ROOT / "schemas" / "p0.schema.json",
    ]
    before = {path: _file_state(path) for path in input_paths}

    snapshot = P0Adapter(
        p0_root=REPO_ROOT / "data" / "p0",
        documents_path=REPO_ROOT / "data" / "normalized" / "documents.jsonl",
        schema_path=REPO_ROOT / "schemas" / "p0.schema.json",
    ).load()

    after = {path: _file_state(path) for path in input_paths}
    assert before == after
    assert snapshot.report.counts == {
        "entities": 4514,
        "numeric_stats": 1587,
        "acquisitions": 4786,
        "theme_tags": 300,
        "relationships": 22,
        "weapon_skill_bindings": 9547,
        "skill_reference_values": 0,
        "creature_drop_relations": 15,
        "documents": 19618,
        "reviews": 0,
    }
    assert not snapshot.report.rejected
    assert len(snapshot.report.input_manifest.files) == 12
    default_relations = [
        relation
        for relation in snapshot.weapon_skill_bindings
        if relation.weapon_entity_id == "er:weapon:1000000"
        and relation.slot_role == "default_active"
    ]
    candidates = [
        relation
        for relation in snapshot.weapon_skill_bindings
        if relation.weapon_entity_id == "er:weapon:1000000"
        and relation.slot_role == "compatible_candidate"
    ]
    assert len(default_relations) == 1
    assert default_relations[0].skill_entity_id == "er:skill:800"
    assert default_relations[0].is_replaceable is True
    assert default_relations[0].compatibility_category == "dagger"
    assert candidates
    assert all(not relation.is_primary and not relation.is_default for relation in candidates)
    assert all(relation.gem_entity_ids for relation in candidates)

    fixed = next(
        relation
        for relation in snapshot.weapon_skill_bindings
        if relation.weapon_entity_id == "er:weapon:3550000"
        and relation.slot_role == "default_active"
    )
    assert fixed.skill_entity_id == "er:skill:5430"
    assert fixed.is_replaceable is False
    assert not any(
        relation.weapon_entity_id == fixed.weapon_entity_id
        and relation.slot_role == "compatible_candidate"
        for relation in snapshot.weapon_skill_bindings
    )
    no_skill = next(
        relation
        for relation in snapshot.weapon_skill_bindings
        if relation.weapon_entity_id == "er:weapon:33000000"
        and relation.slot_role == "default_active"
    )
    assert no_skill.skill_entity_id == "er:skill:10"
    assert no_skill.is_replaceable is False

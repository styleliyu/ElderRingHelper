from __future__ import annotations

import json
from pathlib import Path

import pytest

from elden_rag.ingest import quest_sources
from elden_rag.ingest.quest_skeletons import (
    QuestSkeletonBuildError,
    _tracker_reward_records,
    build_quest_skeletons,
    build_representative_quest_skeletons,
    merge_quest_reward_acquisitions,
    write_quest_skeleton_build,
    write_representative_quest_build,
)
from elden_rag.ingest.quest_sources import normalized_text_sha256


ROOT = Path(__file__).resolve().parents[3]


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _fixture(tmp_path: Path, monkeypatch) -> tuple[Path, Path]:
    questpath_root = tmp_path / "data" / "sources" / "questpath"
    tracker_root = tmp_path / "data" / "sources" / "tracker"
    _write(questpath_root / "LICENSE", "MIT License\n")
    _write(tracker_root / "LICENSE", "MIT License\n")
    english: dict[str, str] = {}
    chinese: dict[str, str] = {}
    cases = {
        "q27": ("Latenna's Quest", "Latenna", [1, 2, 3, 4, 99]),
        "q24": ("Millicent's Quest", "Millicent", list(range(1, 9))),
        "q41": (
            "A Dragon Whole",
            "Dragon Communion Priestess",
            list(range(1, 10)),
        ),
    }
    for source_key, (name, character, stage_numbers) in cases.items():
        english[source_key + ".name"] = name
        english[source_key + ".character"] = character
        chinese[source_key + ".name"] = "中文" + name
        chinese[source_key + ".character"] = "中文" + character
        for stage_number in stage_numbers:
            prefix = f"{source_key}.s{stage_number}"
            english[prefix + ".title"] = f"Stage {stage_number}"
            english[prefix + ".next"] = f"Do stage {stage_number}"
            english[prefix + ".recap"] = f"Finished stage {stage_number}"
            chinese[prefix + ".title"] = f"阶段 {stage_number}"
            chinese[prefix + ".next"] = f"执行阶段 {stage_number}"
            chinese[prefix + ".recap"] = f"已完成阶段 {stage_number}"
    _write(
        questpath_root / "lang" / "english.json",
        json.dumps(english, ensure_ascii=False, sort_keys=True) + "\n",
    )
    _write(
        questpath_root / "lang" / "schinese.json",
        json.dumps(chinese, ensure_ascii=False, sort_keys=True) + "\n",
    )
    tracker_text = """export const latenna = {
  rewards: [
    { id: uuid(), name: 'Latenna the Albinauric', link: 'ignored' },
    { id: uuid(), name: 'Somber Ancient Dragon Smithing Stone', link: 'ignored' },
  ],
  failureConditions: [
    'Obtaining both medallion pieces before meeting her.',
  ],
}
"""
    _write(tracker_root / "data" / "latenna.ts", tracker_text)
    entity_records = [
        {"entity_id": "er:npc:122800", "entity_type": "character"},
        {"entity_id": "er:npc:134800", "entity_type": "character"},
        {"entity_id": "er:npc:140600", "entity_type": "character"},
    ]
    _write(
        tmp_path / "data" / "p0" / "entities.jsonl",
        "".join(json.dumps(record) + "\n" for record in entity_records),
    )

    snapshot_a = tmp_path / "docs" / "licenses" / "questpath.txt"
    snapshot_b = tmp_path / "docs" / "licenses" / "tracker.txt"
    _write(snapshot_a, "MIT License\n")
    _write(snapshot_b, "MIT License\n")
    revision_a = "a" * 40
    revision_b = "b" * 40

    def source_descriptor(
        local_path: str,
        revision: str,
        snapshot: Path,
        files: list[Path],
    ) -> dict[str, object]:
        source_root = tmp_path / local_path
        return {
            "repository": "fixture/source",
            "repository_url": "https://example.invalid/source.git",
            "revision": revision,
            "revision_time": "2026-09-19T00:00:00+00:00",
            "local_path": local_path,
            "authority": "guide",
            "import_policy": "allow_transformed_fields",
            "license": {
                "spdx": "MIT",
                "attribution": "Fixture",
                "source_path": "LICENSE",
                "source_sha256": normalized_text_sha256(source_root / "LICENSE"),
                "snapshot_path": snapshot.relative_to(tmp_path).as_posix(),
                "snapshot_sha256": normalized_text_sha256(snapshot),
            },
            "files": [
                {
                    "path": path.relative_to(source_root).as_posix(),
                    "sha256": normalized_text_sha256(path),
                    "purpose": "fixture",
                }
                for path in files
            ],
            "field_permissions": {
                "allow": ["quest.name"],
                "deny": ["game_event_flag"],
            },
            "coverage": {"fixture": True},
            "usage_restrictions": "fixture guide only",
        }

    manifest = {
        "schema_version": 1,
        "captured_at": "2026-09-19",
        "hash_algorithm": "sha256",
        "hash_mode": "text_lf",
        "license_allowlist": ["MIT"],
        "license_denylist": ["GPL-3.0-only"],
        "import_sources": {
            "questpath_lang": source_descriptor(
                "data/sources/questpath",
                revision_a,
                snapshot_a,
                [
                    questpath_root / "LICENSE",
                    questpath_root / "lang" / "english.json",
                    questpath_root / "lang" / "schinese.json",
                ],
            ),
            "er_quest_tracker": source_descriptor(
                "data/sources/tracker",
                revision_b,
                snapshot_b,
                [tracker_root / "LICENSE", tracker_root / "data" / "latenna.ts"],
            ),
        },
        "reference_only_sources": {
            "blocked": {
                "repository": "fixture/blocked",
                "repository_url": "https://example.invalid/blocked.git",
                "revision": "c" * 40,
                "license": {
                    "spdx": "GPL-3.0-only",
                    "evidence_url": "https://example.invalid/" + "c" * 40 + "/LICENSE",
                    "sha256": "d" * 64,
                },
                "import_policy": "forbidden",
                "allowed_use": "manual_schema_and_sample_cross_check_only",
                "forbidden_targets": [
                    "source_code",
                    "fixtures",
                    "canonical_records",
                    "generated_outputs",
                ],
            }
        },
    }
    manifest_path = tmp_path / "config" / "quest_sources.json"
    _write(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    representatives_path = tmp_path / "config" / "quest_representatives.json"
    _write(
        representatives_path,
        (ROOT / "config" / "quest_representatives.json").read_text(encoding="utf-8"),
    )

    monkeypatch.setattr(
        quest_sources,
        "_git_head",
        lambda path: revision_a if path.name == "questpath" else revision_b,
    )
    return manifest_path, representatives_path


def test_representative_build_covers_straight_branch_and_dlc_deterministically(
    tmp_path: Path, monkeypatch
) -> None:
    manifest, representatives = _fixture(tmp_path, monkeypatch)
    first = build_representative_quest_skeletons(
        repository_root=tmp_path,
        source_manifest_path=manifest,
        representative_config_path=representatives,
    )
    second = build_representative_quest_skeletons(
        repository_root=tmp_path,
        source_manifest_path=manifest,
        representative_config_path=representatives,
    )
    first_report = write_representative_quest_build(first, tmp_path / "out-a")
    second_report = write_representative_quest_build(second, tmp_path / "out-b")

    assert first_report["counts"] == {
        "questlines": 3,
        "quest_stages": 22,
        "quest_transitions": 29,
        "quest_dialogue_links": 0,
        "tracker_rewards": 2,
        "tracker_failure_conditions": 1,
    }
    assert first_report["build_fingerprint"] == second_report["build_fingerprint"]
    for filename in (
        "questlines.jsonl",
        "quest_stages.jsonl",
        "quest_transitions.jsonl",
        "quest_dialogue_links.jsonl",
        "quality_report.json",
    ):
        assert (tmp_path / "out-a" / filename).read_bytes() == (
            tmp_path / "out-b" / filename
        ).read_bytes()

    assert {quest.scope for quest in first.questlines} == {"base_game", "dlc"}
    assert {transition.transition_type for transition in first.transitions} >= {
        "normal",
        "optional",
        "exclusive",
        "failure",
        "terminal",
    }
    assert sum(len(stage.rewards) for stage in first.stages) == 2
    assert first.report["evidence_levels"]["game_script"] == 0
    assert first.report["boundaries"]["coverage"] == "representative_only_not_full_41"
    assert first.report["unmapped"]["locations"] == 22


def test_source_drift_stops_representative_build(tmp_path: Path, monkeypatch) -> None:
    manifest, representatives = _fixture(tmp_path, monkeypatch)
    english = tmp_path / "data" / "sources" / "questpath" / "lang" / "english.json"
    english.write_text("{}\n", encoding="utf-8")

    with pytest.raises(QuestSkeletonBuildError, match="source gate rejected"):
        build_representative_quest_skeletons(
            repository_root=tmp_path,
            source_manifest_path=manifest,
            representative_config_path=representatives,
        )


def test_full_build_covers_pinned_source_deterministically(tmp_path: Path) -> None:
    first = build_quest_skeletons(
        repository_root=ROOT,
        source_manifest_path=ROOT / "config" / "quest_sources.json",
        quest_config_path=ROOT / "config" / "quest_full.json",
    )
    second = build_quest_skeletons(
        repository_root=ROOT,
        source_manifest_path=ROOT / "config" / "quest_sources.json",
        quest_config_path=ROOT / "config" / "quest_full.json",
    )
    first_report = write_quest_skeleton_build(first, tmp_path / "full-a")
    second_report = write_quest_skeleton_build(second, tmp_path / "full-b")

    assert first_report["counts"] == {
        "questlines": 41,
        "quest_stages": 404,
        "quest_transitions": 448,
        "quest_dialogue_links": 0,
        "mapped_stage_locations": 19,
        "tracker_files": 3,
        "tracker_steps": 19,
        "tracker_steps_mapped": 19,
        "tracker_reward_inventory": 42,
        "unselected_tracker_rewards": 31,
        "source_rewards": 11,
        "staged_rewards": 8,
        "quest_rewards": 8,
        "quest_reward_acquisitions": 8,
    }
    assert first_report["scope_counts"] == {"base_game": 30, "dlc": 11}
    assert first_report["source_coverage"] == {
        "questlines": 41,
        "stage_titles": 404,
        "stage_recaps": 404,
        "next_steps": 397,
        "hints": 363,
        "warnings": 131,
    }
    assert first_report["unmapped"] == {
        "characters": 0,
        "locations": 385,
        "tracker_steps": 0,
        "rewards": 3,
        "ambiguous_rewards": 0,
        "unselected_tracker_rewards": 31,
        "branch_candidates": 0,
        "dialogue_links": 0,
    }
    assert first_report["build_fingerprint"] == second_report["build_fingerprint"]
    for filename in (
        "questlines.jsonl",
        "quest_stages.jsonl",
        "quest_transitions.jsonl",
        "quest_dialogue_links.jsonl",
        "quest_reward_acquisitions.jsonl",
        "quality_report.json",
    ):
        assert (tmp_path / "full-a" / filename).read_bytes() == (
            tmp_path / "full-b" / filename
        ).read_bytes()

    assert {quest.scope for quest in first.questlines} == {"base_game", "dlc"}
    assert all(quest.character_entity_ids for quest in first.questlines)
    assert len(first.acquisitions) == 8
    assert all(item.acquisition_type == "quest_reward" for item in first.acquisitions)
    assert len({item.acquisition_id for item in first.acquisitions}) == 8
    assert all(item.entity_id.startswith("er:") for item in first.acquisitions)
    reward_names = {
        reward.name_en
        for stage in first.stages
        for reward in stage.rewards
        if reward.name_en
    }
    assert {
        "Latenna the Albinauric",
        "Somber Ancient Dragon Smithing Stone",
        "Shard of Alexander",
        "Alexander's Innards",
        "Boiled Prawn",
        "Boiled Crabs",
        "Blackguard's Iron Mask",
        "Iron Ball",
    } <= reward_names
    assert {
        item["reward_name"]
        for item in first.report["reward_audit"]
        if item["mapping_status"] == "unmapped"
    } == {"Gesture [Triumphant Delight]", "Jar [Helmet]", "Warrior Jar Shard"}
    assert first.report["reward_sources"] == {
        "questpath_stage_contexts": 8,
        "er_quest_tracker_selected": 11,
        "er_quest_tracker_inventory": 42,
        "er_quest_tracker_unselected": 31,
        "merged_stage_contexts": 8,
    }
    assert first.report["boundaries"]["reward_coverage"] == (
        "selected_tracker_supplements_only; unselected tracker reward entries remain audit-only"
    )
    assert len(first.report["tracker_reward_inventory"]) == 11
    assert {
        item["path"] for item in first.report["tracker_reward_inventory"]
    } >= {
        "data/boc.ts",
        "data/latenna.ts",
        "data/boggart.ts",
    }
    assert merge_quest_reward_acquisitions(first.acquisitions, first.acquisitions) == (
        first.acquisitions
    )
    with pytest.raises(QuestSkeletonBuildError, match="acquisition ID collision"):
        merge_quest_reward_acquisitions(
            first.acquisitions,
            (first.acquisitions[0].model_copy(update={"source_record_id": "different"}),),
        )
    assert all(transition.from_stage_id for transition in first.transitions)
    assert all(
        transition.to_stage_id is None
        if transition.transition_type == "terminal"
        else transition.to_stage_id
        for transition in first.transitions
    )
    assert first.report["evidence_levels"]["game_script"] == 0
    assert first.report["boundaries"]["coverage"] == "full_41"
    assert first.report["boundaries"]["source_records"] == "all_41_generated"
    assert first.report["branch_review_counts"] == {"mapped": 41, "not_branch": 30}
    assert "Warrior Jar Shard" not in reward_names
    assert not any(t.transition_type == "normal" and (t.to_stage_id or "").endswith(":s99")
                   for t in first.transitions)
    millicent = [t for t in first.transitions if "millicent" in t.quest_id]
    assert sum(t.transition_type == "exclusive" for t in millicent) == 2
    assert any(t.from_stage_id.endswith(":s7") for t in millicent)
    assert not any(t.from_stage_id.endswith(":s7") and t.to_stage_id for t in millicent)
    priestess = [t for t in first.transitions if "dragon-communion-priestess" in t.quest_id]
    assert sum(t.transition_type == "exclusive" for t in priestess) == 3


def test_branch_review_is_invalidated_by_changed_source_hash(monkeypatch) -> None:
    from elden_rag.ingest import quest_skeletons
    path = ROOT / "config/quest_full.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    config["branch_reviews"][0]["guide_sha256"] = "0" * 64
    original = quest_skeletons._json
    monkeypatch.setattr(quest_skeletons, "_json", lambda p: config if p == path else original(p))
    with pytest.raises(QuestSkeletonBuildError, match="branch review guide text drift"):
        build_quest_skeletons(repository_root=ROOT,
                             source_manifest_path=ROOT / "config/quest_sources.json",
                             quest_config_path=path)


def test_tracker_reward_amount_is_preserved_when_declared() -> None:
    records = _tracker_reward_records(
        ROOT / "data" / "sources" / "er-quest-tracker" / "data" / "boc.ts"
    )

    assert ("Mushroom", 10) in records
    assert all(amount is None for name, amount in records if name != "Mushroom")

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from elden_rag.ingest import quest_sources
from elden_rag.ingest.quest_sources import (
    normalized_text_sha256,
    validate_quest_source_manifest,
)


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "config" / "quest_sources.json"
SCHEMA = ROOT / "schemas" / "quest_source_manifest.schema.json"


def _write_manifest(root: Path) -> Path:
    source_root = root / "data" / "sources" / "allowed"
    source_root.mkdir(parents=True)
    (source_root / "LICENSE").write_text("MIT License\n", encoding="utf-8")
    (source_root / "quests.json").write_text('{"quest":"sample"}\n', encoding="utf-8")
    snapshot = root / "docs" / "licenses" / "allowed.LICENSE.txt"
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text("MIT License\n", encoding="utf-8")

    manifest = {
        "schema_version": 1,
        "captured_at": "2026-09-19",
        "hash_algorithm": "sha256",
        "hash_mode": "text_lf",
        "license_allowlist": ["MIT"],
        "license_denylist": ["GPL-3.0-only"],
        "import_sources": {
            "allowed": {
                "repository": "example/allowed",
                "repository_url": "https://example.invalid/allowed.git",
                "revision": "a" * 40,
                "revision_time": "2026-09-19T00:00:00+00:00",
                "local_path": "data/sources/allowed",
                "authority": "guide",
                "import_policy": "allow_transformed_fields",
                "license": {
                    "spdx": "MIT",
                    "attribution": "Example author",
                    "source_path": "LICENSE",
                    "source_sha256": normalized_text_sha256(source_root / "LICENSE"),
                    "snapshot_path": "docs/licenses/allowed.LICENSE.txt",
                    "snapshot_sha256": normalized_text_sha256(snapshot),
                },
                "files": [
                    {
                        "path": "LICENSE",
                        "sha256": normalized_text_sha256(source_root / "LICENSE"),
                        "purpose": "license_evidence",
                    },
                    {
                        "path": "quests.json",
                        "sha256": normalized_text_sha256(source_root / "quests.json"),
                        "purpose": "guide",
                    },
                ],
                "field_permissions": {
                    "allow": ["quest.name"],
                    "deny": ["game_event_flag"],
                },
                "coverage": {"questlines": 1},
                "usage_restrictions": "guide only",
            }
        },
        "reference_only_sources": {
            "blocked": {
                "repository": "example/blocked",
                "repository_url": "https://example.invalid/blocked.git",
                "revision": "b" * 40,
                "license": {
                    "spdx": "GPL-3.0-only",
                    "evidence_url": (
                        "https://example.invalid/blocked/"
                        + "b" * 40
                        + "/LICENSE"
                    ),
                    "sha256": "c" * 64,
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
    path = root / "config" / "quest_sources.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def _load(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, value: dict[str, object]) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_checked_in_manifest_matches_json_schema_and_metadata_policy() -> None:
    schema = _load(SCHEMA)
    manifest = _load(MANIFEST)
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(manifest)

    report = validate_quest_source_manifest(
        MANIFEST,
        repository_root=ROOT,
        check_source_files=False,
        check_git=False,
    )
    assert report.ok, report.as_dict()
    assert report.imported_sources == 2
    assert report.reference_only_sources == 2


def test_manifest_accepts_pinned_allowed_source(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)

    report = validate_quest_source_manifest(
        manifest,
        repository_root=tmp_path,
        check_source_files=True,
        check_git=False,
    )

    assert report.ok, report.as_dict()
    assert report.verified_files == 3


def test_source_edit_without_manifest_update_fails_hash_gate(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    (tmp_path / "data" / "sources" / "allowed" / "quests.json").write_text(
        '{"quest":"tampered"}\n', encoding="utf-8"
    )

    report = validate_quest_source_manifest(
        manifest,
        repository_root=tmp_path,
        check_source_files=True,
        check_git=False,
    )

    assert not report.ok
    assert any(issue.code == "hash_mismatch" for issue in report.issues)


def test_non_allowlisted_import_license_is_rejected(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    value = _load(manifest)
    changed = deepcopy(value)
    changed["import_sources"]["allowed"]["license"]["spdx"] = "GPL-3.0-only"  # type: ignore[index]
    _write(manifest, changed)

    report = validate_quest_source_manifest(
        manifest,
        repository_root=tmp_path,
        check_source_files=False,
        check_git=False,
    )

    assert not report.ok
    assert any(issue.code == "license_not_allowed" for issue in report.issues)


def test_reference_source_cannot_be_enabled_for_import(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    value = _load(manifest)
    changed = deepcopy(value)
    changed["reference_only_sources"]["blocked"]["import_policy"] = "allow_transformed_fields"  # type: ignore[index]
    _write(manifest, changed)

    report = validate_quest_source_manifest(
        manifest,
        repository_root=tmp_path,
        check_source_files=False,
        check_git=False,
    )

    assert not report.ok
    assert any(issue.code == "reference_import_enabled" for issue in report.issues)


def test_source_revision_drift_is_rejected(tmp_path: Path, monkeypatch) -> None:
    manifest = _write_manifest(tmp_path)
    monkeypatch.setattr(quest_sources, "_git_head", lambda _: "d" * 40)

    report = validate_quest_source_manifest(
        manifest,
        repository_root=tmp_path,
        check_source_files=True,
        check_git=True,
    )

    assert not report.ok
    assert any(issue.code == "revision_drift" for issue in report.issues)


def test_absolute_local_source_path_is_rejected(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    value = _load(manifest)
    changed = deepcopy(value)
    changed["import_sources"]["allowed"]["local_path"] = str(tmp_path.resolve())  # type: ignore[index]
    _write(manifest, changed)

    report = validate_quest_source_manifest(
        manifest,
        repository_root=tmp_path,
        check_source_files=False,
        check_git=False,
    )

    assert not report.ok
    assert any(issue.code == "unsafe_path" for issue in report.issues)

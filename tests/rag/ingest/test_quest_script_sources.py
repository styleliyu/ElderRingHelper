from __future__ import annotations

from pathlib import Path

import pytest

from elden_rag.ingest.quest_script_sources import (
    LocalQuestScriptSource,
    probe_quest_script_sources,
)


def _repository_support(root: Path) -> None:
    documents = root / "data" / "normalized" / "documents.jsonl"
    documents.parent.mkdir(parents=True)
    documents.write_text("{}\n", encoding="utf-8")
    defs = root / "tools" / "WitchyBND-3.0.1.0" / "Assets" / "Paramdex" / "ER" / "Defs"
    defs.mkdir(parents=True)
    (defs / "TalkParam.xml").write_text("<PARAMDEF />\n", encoding="utf-8")


def test_probe_reports_available_only_when_both_inputs_and_parsers_exist(tmp_path: Path) -> None:
    _repository_support(tmp_path)
    local = tmp_path / "authorized"
    local.mkdir()
    (local / "npc.talkesdbnd.dcx").write_bytes(b"talk")
    (local / "m10.emevd.dcx").write_bytes(b"event")

    report = probe_quest_script_sources(
        repository_root=tmp_path,
        profile="local-full",
        input_root=local,
        parser_formats=("talk_esd", "emevd"),
    )

    assert report.status == "available"
    assert report.capabilities["parse_talk_esd"] is True
    assert report.capabilities["parse_emevd"] is True
    assert all(str(tmp_path.resolve()) not in asset.logical_path for asset in report.assets)


def test_inputs_without_parser_are_partial_and_not_promoted(tmp_path: Path) -> None:
    local = tmp_path / "authorized"
    local.mkdir()
    (local / "npc.esd.xml").write_text("<esd />", encoding="utf-8")
    (local / "m10.emevd.xml").write_text("<emevd />", encoding="utf-8")

    report = probe_quest_script_sources(
        repository_root=tmp_path,
        profile="local-full",
        input_root=local,
    )

    assert report.status == "partial"
    assert report.capabilities["parse_talk_esd"] is False
    assert report.capabilities["parse_emevd"] is False
    assert report.gaps == ("talk_esd_parser_missing", "emevd_parser_missing")


def test_missing_local_inputs_produces_deterministic_degraded_report(tmp_path: Path) -> None:
    _repository_support(tmp_path)

    first = probe_quest_script_sources(repository_root=tmp_path, profile="local-full")
    second = probe_quest_script_sources(repository_root=tmp_path, profile="local-full")

    assert first.as_dict() == second.as_dict()
    assert first.status == "partial"
    assert first.gaps == (
        "talk_esd_input_missing",
        "talk_esd_parser_missing",
        "emevd_input_missing",
        "emevd_parser_missing",
    )


def test_public_demo_never_reads_explicit_proprietary_root(tmp_path: Path) -> None:
    local = tmp_path / "authorized"
    local.mkdir()
    (local / "npc.esd.xml").write_text("<secret />", encoding="utf-8")

    report = probe_quest_script_sources(
        repository_root=tmp_path,
        profile="public-demo",
        input_root=local,
        parser_formats=("talk_esd", "emevd"),
    )

    assert report.status == "unavailable"
    assert report.assets == ()
    assert report.gaps == ("public_demo_proprietary_inputs_disabled",)


def test_read_only_source_rejects_missing_root_and_unsafe_label(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="existing directory"):
        LocalQuestScriptSource(tmp_path / "missing")
    with pytest.raises(ValueError, match="path segment"):
        LocalQuestScriptSource(tmp_path, label="../escape")

"""Tests for The Hollow Throne (重回巅峰) standard-mode input audit."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path

import pytest

from elden_rag.ingest.tht_audit import (
    StandardModeContaminationError,
    audit_tht_source_tree,
    parse_me3_profile,
)


def _write(path: Path, data: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return sha256(data).hexdigest()


def _build_fake_tht_tree(tmp_path: Path) -> tuple[Path, Path]:
    mod_root = tmp_path / "tht-source"
    vanilla_root = tmp_path / "vanilla-baseline"

    van_reg = b"VANILLA_REG_BYTES"
    mod_reg = b"STANDARD_MOD_REG_BYTES"
    rand_reg = b"RANDOMIZER_REG_BYTES"

    _write(vanilla_root / "eldenring-local-params/regulation.bin", van_reg)
    _write(vanilla_root / "eldenring-local-game/zhocn/item_dlc02.msgbnd.dcx", b"VAN_ZH_ITEM")
    _write(vanilla_root / "eldenring-local-game/zhocn/menu_dlc02.msgbnd.dcx", b"VAN_ZH_MENU")
    _write(vanilla_root / "eldenring-local-game-en/engus/item_dlc02.msgbnd.dcx", b"VAN_EN_ITEM")
    _write(vanilla_root / "eldenring-local-game-en/engus/menu_dlc02.msgbnd.dcx", b"VAN_EN_MENU")

    _write(
        mod_root / "mod.me3",
        (
            'profileVersion = "v1"\n'
            'savefile = "ER0000.co2"\n'
            '[[packages]]\nid = "The Hollow Throne"\npath = \'mod\'\n'
            '[[packages]]\nid = "Randomizer"\npath = \'randomizer\'\n'
            '[[natives]]\npath = \'dll\\THT Tools\\THT_Tools.dll\'\n'
        ).encode("utf-8"),
    )
    _write(
        mod_root / "vanilla.me3",
        b'profileVersion = "v1"\n[[packages]]\nid = "Vanilla"\npath = \'mod\\bin\\vanilla\'\n',
    )
    _write(mod_root / "mod/regulation.bin", mod_reg)
    _write(mod_root / "mod/bin/mod/regulation.bin", mod_reg)
    _write(mod_root / "mod/bin/vanilla/regulation.bin", van_reg)
    _write(mod_root / "mod/bin/randomizer/regulation.bin", rand_reg)
    _write(mod_root / "mod/msg/zhocn/item_dlc02.msgbnd.dcx", b"MOD_ZH_ITEM")
    _write(mod_root / "mod/msg/zhocn/menu_dlc02.msgbnd.dcx", b"MOD_ZH_MENU")
    _write(mod_root / "mod/msg/zhotw/item_dlc02.msgbnd.dcx", b"MOD_TW_ITEM")
    _write(mod_root / "mod/msg/zhotw/menu_dlc02.msgbnd.dcx", b"MOD_TW_MENU")
    _write(mod_root / "mod/menu/hi/01_common.tpf.dcx", b"MOD_COMMON_TPF")
    _write(mod_root / "mod/menu/hi/01_common.sblytbnd.dcx", b"MOD_COMMON_LAYOUT")
    _write(mod_root / "mod/menu/deploy/projects/THT/solo/MENU_Knowledge_40001.tpf.dcx", b"MOD_SOLO_ICON")
    _write(mod_root / "mod/event/common.emevd.dcx", b"MOD_EVENT")
    _write(mod_root / "mod/script/talk/m10_00_00_00.talkesdbnd.dcx", b"MOD_TALK")
    _write(mod_root / "randomizer/EldenRingRandomizer.exe", b"RAND_EXE")
    _write(mod_root / "randomizer/diste/Vanilla/regulation.bin", van_reg)
    _write(mod_root / "randomizer/diste/Vanilla/msg/zhocn/item_dlc02.msgbnd.dcx", b"VAN_ZH_ITEM")
    _write(mod_root / "randomizer/diste/Vanilla/msg/zhocn/menu_dlc02.msgbnd.dcx", b"VAN_ZH_MENU")
    _write(mod_root / "randomizer/diste/Vanilla/msg/engus/item_dlc02.msgbnd.dcx", b"VAN_EN_ITEM")
    _write(mod_root / "randomizer/diste/Vanilla/msg/engus/menu_dlc02.msgbnd.dcx", b"VAN_EN_MENU")
    _write(mod_root / "dll/THT Tools/THT_Tools.log", b"runtime log")
    _write(mod_root / "dll/MapForGoblins/MapForGoblins.dll", b"goblin")
    return mod_root, vanilla_root


def test_parse_me3_profile_preserves_load_order(tmp_path: Path) -> None:
    mod_root, _ = _build_fake_tht_tree(tmp_path)
    profile = parse_me3_profile(mod_root / "mod.me3")
    assert [pkg["id"] for pkg in profile["packages"]] == ["The Hollow Throne", "Randomizer"]
    assert [pkg["path"] for pkg in profile["packages"]] == ["mod", "randomizer"]
    assert profile["natives"] == [r"dll\THT Tools\THT_Tools.dll"]


def test_audit_accepts_clean_standard_tree_and_flags_missing_engus(tmp_path: Path) -> None:
    mod_root, vanilla_root = _build_fake_tht_tree(tmp_path)
    report = audit_tht_source_tree(mod_root, vanilla_sources_root=vanilla_root)

    assert report["status"] == "passed"
    assert report["baseline"]["exact_match"] is True
    assert report["standard_mode"]["active_regulation_matches_backup"] is True
    assert report["standard_mode"]["active_regulation_matches_randomizer_backup"] is False
    assert report["randomizer_isolation"]["contaminated"] is False

    active_paths = {item["relative_path"] for item in report["active_files"]}
    assert "mod/regulation.bin" in active_paths
    assert "mod/msg/zhocn/item_dlc02.msgbnd.dcx" in active_paths
    assert "mod/bin/randomizer/regulation.bin" not in active_paths
    assert "randomizer/EldenRingRandomizer.exe" not in active_paths

    excluded_paths = {item["relative_path"] for item in report["excluded_files"]}
    assert "mod/bin/randomizer/regulation.bin" in excluded_paths
    assert "randomizer/EldenRingRandomizer.exe" in excluded_paths
    assert "dll/THT Tools/THT_Tools.log" in excluded_paths

    missing = {item["expected_path"] for item in report["missing_inputs"]}
    assert "mod/msg/engus/item_dlc02.msgbnd.dcx" in missing
    assert "mod/msg/engus/menu_dlc02.msgbnd.dcx" in missing
    # Ensure no machine absolute paths leak into manifest entries
    serialized = str(report)
    assert str(tmp_path) not in serialized


def test_audit_rejects_randomizer_regulation_copied_over_mod_regulation(tmp_path: Path) -> None:
    mod_root, vanilla_root = _build_fake_tht_tree(tmp_path)
    rand_bytes = (mod_root / "mod/bin/randomizer/regulation.bin").read_bytes()
    (mod_root / "mod/regulation.bin").write_bytes(rand_bytes)

    with pytest.raises(StandardModeContaminationError, match="randomizer"):
        audit_tht_source_tree(mod_root, vanilla_sources_root=vanilla_root)


def test_audit_rejects_randomizer_generated_outputs(tmp_path: Path) -> None:
    mod_root, vanilla_root = _build_fake_tht_tree(tmp_path)
    _write(mod_root / "randomizer/regulation.bin", b"GENERATED_SEED_REG")
    _write(mod_root / "randomizer/spoiler_logs/seed_123.txt", b"seed")

    with pytest.raises(StandardModeContaminationError, match="randomizer"):
        audit_tht_source_tree(mod_root, vanilla_sources_root=vanilla_root)


def test_audit_flags_baseline_mismatch_without_claiming_exact_match(tmp_path: Path) -> None:
    mod_root, vanilla_root = _build_fake_tht_tree(tmp_path)
    _write(mod_root / "mod/bin/vanilla/regulation.bin", b"DIFFERENT_VANILLA")

    report = audit_tht_source_tree(mod_root, vanilla_sources_root=vanilla_root)
    assert report["baseline"]["exact_match"] is False
    assert report["status"] == "baseline_mismatch"

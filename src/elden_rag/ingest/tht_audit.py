"""Read-only input audit for The Hollow Throne (重回巅峰) standard mode.

This module validates source layout, load order, exact vanilla baseline digests,
randomizer isolation, active vs excluded file classification, and missing inputs.
It never writes into source trees and never embeds absolute machine paths in reports.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from pathlib import Path
import tomllib
from typing import Any
import zipfile
import zlib


DATASET_ID = "the-hollow-throne"
MOD_NAME_ZH = "重回巅峰 MOD"
MOD_NAME_EN = "The Hollow Throne"
MOD_AUTHOR = "Transient Moon"
MOD_VERSION = "v1.17.1 (2026.9.28)"

EXPECTED_MISSING_OR_OPTIONAL = (
    (
        "mod/msg/engus/item_dlc02.msgbnd.dcx",
        "Mod 未提供英文物品消息包；新增或改名/替换词条无官方英文名与英文描述，已确认匹配的原版词条仅可在审核后按字段继承英文名。",
    ),
    (
        "mod/msg/engus/menu_dlc02.msgbnd.dcx",
        "Mod 未提供英文菜单消息包；新增系统词条、连战与赐福功能文本仅以中文为权威来源。",
    ),
    (
        "mod/menu/hi/00_solo.tpfbhd",
        "安装包未预打包 1.1GiB 级 00_solo 详情大图标归档（仅通过 Gideon 提供 14 个 MENU_Knowledge 增量 TPF）；详情高清图需结合原版同基线图标归档与 14 个 Mod 增量 TPF 分别核验归属与展示许可。",
    ),
    (
        "mod/menu/hi/00_solo.tpfbdt",
        "与 00_solo.tpfbhd 配对的大图标数据体，未随 Mod 直接分发。",
    ),
)

RANDOMIZER_GENERATED_MARKERS = (
    "randomizer/regulation.bin",
    "randomizer/msg",
    "randomizer/event",
    "randomizer/map",
    "randomizer/script",
    "randomizer/spoiler_logs",
)

CORE_HASH_PREFIXES = (
    "mod/regulation.bin",
    "mod/bin/",
    "mod/msg/",
    "mod/menu/hi/",
    "mod/menu/deploy/projects/THT/",
    "mod/menu/deploy/LICENSE",
    "mod/menu/deploy/README",
    "mod.me3",
    "vanilla.me3",
    "教程与说明.pdf",
)


class StandardModeContaminationError(ValueError):
    """Raised when randomizer artifacts or altered binaries contaminate standard mode."""


def file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_crc32(path: Path) -> int:
    crc = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            crc = zlib.crc32(chunk, crc)
    return crc & 0xFFFFFFFF


def parse_me3_profile(path: Path) -> dict[str, Any]:
    data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    packages = [
        {"id": str(pkg.get("id", "")), "path": str(pkg.get("path", ""))}
        for pkg in data.get("packages", [])
        if isinstance(pkg, dict)
    ]
    natives = [
        str(native.get("path", ""))
        for native in data.get("natives", [])
        if isinstance(native, dict)
    ]
    return {
        "profile_version": data.get("profileVersion"),
        "savefile": data.get("savefile"),
        "start_online": data.get("start_online"),
        "disable_arxan": data.get("disable_arxan"),
        "supports": data.get("supports", []),
        "packages": packages,
        "natives": natives,
    }


def _classify_path(rel: str) -> tuple[str, str, str]:
    """Return (bucket, role, reason)."""
    lower = rel.lower()
    if rel == "mod/regulation.bin":
        return ("active", "parameters", "标准模式生效参数文件（与 mod/bin/mod/regulation.bin 一致）")
    if rel.startswith("mod/bin/randomizer/"):
        return ("excluded", "randomizer_parameters", "随机模式专用合并参数（移除了敌人加成功能），禁止混入标准模式")
    if rel.startswith("mod/bin/mod/"):
        return ("reference", "standard_backup", "标准模式 regulation.bin 原始备份，仅用于一致性核验")
    if rel.startswith("mod/bin/vanilla/"):
        return ("reference", "vanilla_baseline", "随包附带的原版 regulation.bin，仅用于精确基线校验")
    if rel.startswith("mod/msg/zhocn/"):
        return ("active", "text_zh_cn", "标准模式简体中文消息覆盖包")
    if rel.startswith("mod/msg/zhotw/"):
        return ("active", "text_zh_tw", "标准模式繁体中文消息覆盖包")
    if rel.startswith("mod/msg/"):
        return ("active", "text_other", "标准模式其他语言消息覆盖包")
    if rel.startswith("mod/menu/deploy/projects/THT/solo/"):
        return ("active", "icon_detail_overlay", "标准模式 Gideon 增量详情大图标（MENU_Knowledge TPF）")
    if rel.startswith("mod/menu/hi/"):
        return ("active", "icon_common_atlas", "标准模式菜单与通用图标图集/布局覆盖")
    if rel.startswith("mod/menu/deploy/"):
        return ("reference", "icon_deployer_tool", "Gideon 纹理部署器及其许可说明（CC BY-NC-ND 4.0），离线不运行")
    if rel.startswith("mod/menu/"):
        return ("active", "ui_gfx", "标准模式界面 Scaleform GFX 资源（非实体数值来源）")
    if rel.startswith("mod/event/"):
        return ("active", "event_script", "标准模式 EMEVD 地图与通用事件脚本（需专门事件解析器方可核验运行时触发逻辑）")
    if rel.startswith("mod/script/talk/"):
        return ("active", "talk_script", "标准模式 TalkESD 对话与赐福菜单脚本（万能商人/再战强者/任务日志等）")
    if rel.startswith("mod/script/"):
        return ("active", "ai_script", "标准模式敌人 AI Lua 脚本")
    if rel.startswith("mod/map/"):
        return ("active", "map_data", "标准模式地图实例与配置数据")
    if rel.startswith("mod/param/"):
        return ("active", "draw_param", "标准模式渲染参数（非实体数值来源）")
    if rel.startswith(("mod/action/", "mod/chr/", "mod/cutscene/", "mod/parts/", "mod/sd/", "mod/sfx/")):
        return ("active", "binary_gameplay_asset", "标准模式动作/角色/过场/模型/音效/特效资源（不作为文本/参数表直接导入）")
    if rel.startswith("randomizer/diste/Vanilla/"):
        return ("excluded", "randomizer_vanilla_cache", "随机器内置原版只读缓存，不作为标准模式生效文件（仅用于交叉核对原版基线哈希）")
    if rel.startswith("randomizer/"):
        return ("excluded", "randomizer_package", "随机模式程序、规则表、预设种子与工具库，严格排除")
    if rel.startswith("dll/") and lower.endswith(".log"):
        return ("excluded", "runtime_log", "本机游玩产生的 DLL 运行时日志，非 Mod 发行资产")
    if rel.startswith("dll/"):
        return ("excluded", "native_dll_plugin", "ME3 原生 DLL 辅助插件（THT Tools/Online、哥布林地图、幻化、音效加载器、无缝联机），不作为标准知识参数导入")
    if rel.startswith("bin/"):
        return ("excluded", "loader_binary", "ModEngine3 启动宿主二进制，非游戏数据")
    if rel in ("mod.me3", "vanilla.me3"):
        return ("reference", "loader_profile", "ME3 加载配置文件，用于核实包顺序与覆盖边界")
    if rel == "教程与说明.pdf":
        return ("reference", "author_manual", "作者发布的安装教程、修改清单与非商业学习交流声明")
    return ("excluded", "launcher_or_misc", "启动器可执行文件或快捷方式，离线绝不运行")


def _compare_zip_mod_files(mod_root: Path, archive_zip: Path) -> dict[str, Any]:
    """Verify every file under mod/ matches the original distribution archive CRC32 and size."""
    mismatched: list[dict[str, Any]] = []
    missing_in_zip: list[str] = []
    extra_in_zip_mod: list[str] = []
    checked = 0
    with zipfile.ZipFile(archive_zip, "r") as zf:
        zip_mod: dict[str, tuple[int, int]] = {}
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            if name.startswith("mod/"):
                zip_mod[name] = (info.file_size, info.CRC)
        local_mod = sorted(
            p.relative_to(mod_root).as_posix()
            for p in (mod_root / "mod").rglob("*")
            if p.is_file()
        )
        local_set = set(local_mod)
        zip_set = set(zip_mod)
        missing_in_zip = sorted(local_set - zip_set)
        extra_in_zip_mod = sorted(zip_set - local_set)
        for rel in sorted(local_set & zip_set):
            local_path = mod_root / rel
            local_size = local_path.stat().st_size
            z_size, z_crc = zip_mod[rel]
            local_crc = file_crc32(local_path)
            checked += 1
            if local_size != z_size or local_crc != z_crc:
                mismatched.append({
                    "relative_path": rel,
                    "local_size": local_size,
                    "zip_size": z_size,
                    "local_crc32": f"{local_crc:08x}",
                    "zip_crc32": f"{z_crc:08x}",
                })
    return {
        "archive_name": archive_zip.name,
        "archive_bytes": archive_zip.stat().st_size,
        "archive_sha256": file_sha256(archive_zip),
        "mod_files_checked": checked,
        "exact_match": not (mismatched or missing_in_zip or extra_in_zip_mod),
        "mismatched": mismatched,
        "missing_in_zip": missing_in_zip,
        "extra_in_zip_mod": extra_in_zip_mod,
    }


def audit_tht_source_tree(
    mod_root: Path,
    *,
    vanilla_sources_root: Path,
    archive_zip: Path | None = None,
    hash_all_active: bool = False,
) -> dict[str, Any]:
    """Audit a local read-only The Hollow Throne directory for standard-mode ingestion."""
    mod_root = mod_root.resolve()
    vanilla_sources_root = vanilla_sources_root.resolve()

    active_reg = mod_root / "mod/regulation.bin"
    backup_mod_reg = mod_root / "mod/bin/mod/regulation.bin"
    backup_rand_reg = mod_root / "mod/bin/randomizer/regulation.bin"
    backup_van_reg = mod_root / "mod/bin/vanilla/regulation.bin"

    for required in (active_reg, backup_mod_reg, backup_van_reg, mod_root / "mod.me3"):
        if not required.is_file():
            raise FileNotFoundError(f"missing required standard-mode file: {required.relative_to(mod_root).as_posix()}")

    active_reg_sha = file_sha256(active_reg)
    backup_mod_sha = file_sha256(backup_mod_reg)
    backup_rand_sha = file_sha256(backup_rand_reg) if backup_rand_reg.is_file() else None
    backup_van_sha = file_sha256(backup_van_reg)

    if backup_rand_sha is not None and active_reg_sha == backup_rand_sha:
        raise StandardModeContaminationError(
            "mod/regulation.bin matches mod/bin/randomizer/regulation.bin (randomizer mode active)"
        )
    if active_reg_sha != backup_mod_sha:
        raise StandardModeContaminationError(
            "mod/regulation.bin does not match mod/bin/mod/regulation.bin (altered or randomizer-merged)"
        )

    contamination_hits: list[str] = []
    for marker in RANDOMIZER_GENERATED_MARKERS:
        candidate = mod_root / marker
        if candidate.exists():
            contamination_hits.append(marker)
    randomizer_dir = mod_root / "randomizer"
    if randomizer_dir.is_dir():
        for extra in sorted(randomizer_dir.iterdir()):
            if extra.is_file() and extra.suffix.lower() in {".seed", ".bin"}:
                rel = extra.relative_to(mod_root).as_posix()
                if rel not in contamination_hits:
                    contamination_hits.append(rel)
    if contamination_hits:
        raise StandardModeContaminationError(
            f"randomizer generated output detected under standard source tree: {', '.join(contamination_hits)}"
        )

    me3_mod = parse_me3_profile(mod_root / "mod.me3")
    me3_vanilla = parse_me3_profile(mod_root / "vanilla.me3") if (mod_root / "vanilla.me3").is_file() else None

    baseline_pairs = [
        ("regulation_vanilla_backup", mod_root / "mod/bin/vanilla/regulation.bin",
         vanilla_sources_root / "eldenring-local-params/regulation.bin"),
        ("regulation_randomizer_vanilla_cache", mod_root / "randomizer/diste/Vanilla/regulation.bin",
         vanilla_sources_root / "eldenring-local-params/regulation.bin"),
        ("msg_zhocn_item", mod_root / "randomizer/diste/Vanilla/msg/zhocn/item_dlc02.msgbnd.dcx",
         vanilla_sources_root / "eldenring-local-game/zhocn/item_dlc02.msgbnd.dcx"),
        ("msg_zhocn_menu", mod_root / "randomizer/diste/Vanilla/msg/zhocn/menu_dlc02.msgbnd.dcx",
         vanilla_sources_root / "eldenring-local-game/zhocn/menu_dlc02.msgbnd.dcx"),
        ("msg_engus_item", mod_root / "randomizer/diste/Vanilla/msg/engus/item_dlc02.msgbnd.dcx",
         vanilla_sources_root / "eldenring-local-game-en/engus/item_dlc02.msgbnd.dcx"),
        ("msg_engus_menu", mod_root / "randomizer/diste/Vanilla/msg/engus/menu_dlc02.msgbnd.dcx",
         vanilla_sources_root / "eldenring-local-game-en/engus/menu_dlc02.msgbnd.dcx"),
    ]
    baseline_checks: list[dict[str, Any]] = []
    baseline_all_match = True
    for check_id, mod_side, repo_side in baseline_pairs:
        mod_exists = mod_side.is_file()
        repo_exists = repo_side.is_file()
        mod_digest = file_sha256(mod_side) if mod_exists else None
        repo_digest = file_sha256(repo_side) if repo_exists else None
        matched = mod_exists and repo_exists and mod_digest == repo_digest
        if not matched:
            baseline_all_match = False
        baseline_checks.append({
            "check_id": check_id,
            "mod_relative_path": mod_side.relative_to(mod_root).as_posix(),
            "repo_relative_path": repo_side.relative_to(vanilla_sources_root).as_posix(),
            "mod_bytes": mod_side.stat().st_size if mod_exists else None,
            "repo_bytes": repo_side.stat().st_size if repo_exists else None,
            "mod_sha256": mod_digest,
            "repo_sha256": repo_digest,
            "exact_match": matched,
        })

    active_files: list[dict[str, Any]] = []
    reference_files: list[dict[str, Any]] = []
    excluded_files: list[dict[str, Any]] = []
    role_counts: Counter[str] = Counter()
    bucket_counts: Counter[str] = Counter()
    mod_topdir_counts: Counter[str] = Counter()

    for path in sorted(p for p in mod_root.rglob("*") if p.is_file()):
        rel = path.relative_to(mod_root).as_posix()
        bucket, role, reason = _classify_path(rel)
        bucket_counts[bucket] += 1
        role_counts[role] += 1
        if rel.startswith("mod/"):
            parts = rel.split("/")
            mod_topdir_counts[parts[1] if len(parts) > 2 else "(mod root)"] += 1
        should_hash = (
            any(rel.startswith(prefix) for prefix in CORE_HASH_PREFIXES)
            or (hash_all_active and bucket == "active")
        )
        entry: dict[str, Any] = {
            "relative_path": rel,
            "role": role,
            "bytes": path.stat().st_size,
            "reason": reason,
        }
        if should_hash:
            entry["sha256"] = file_sha256(path)
        if bucket == "active":
            active_files.append(entry)
        elif bucket == "reference":
            reference_files.append(entry)
        else:
            excluded_files.append(entry)

    missing_inputs: list[dict[str, str]] = []
    for expected_path, impact in EXPECTED_MISSING_OR_OPTIONAL:
        if not (mod_root / expected_path).is_file():
            missing_inputs.append({"expected_path": expected_path, "impact": impact})

    zip_verification = _compare_zip_mod_files(mod_root, archive_zip) if archive_zip and archive_zip.is_file() else None
    if zip_verification is not None and not zip_verification["exact_match"]:
        raise StandardModeContaminationError("mod/ files differ from original distribution ZIP")

    status = "passed" if baseline_all_match else "baseline_mismatch"
    return {
        "schema_version": 1,
        "status": status,
        "dataset_id": DATASET_ID,
        "mod": {
            "name_zh": MOD_NAME_ZH,
            "name_en": MOD_NAME_EN,
            "author": MOD_AUTHOR,
            "version": MOD_VERSION,
            "mode": "standard",
            "licensing": {
                "author_notice_zh": "此 MOD 仅用于学习交流，不作商业用途。一切版权均归 FROMSOFTWARE 所有。",
                "author_notice_source": "教程与说明.pdf 第18页（图28 游戏内登录提示）",
                "third_party_tools": [
                    {"name": "Gideon", "license": "CC BY-NC-ND 4.0", "path": "mod/menu/deploy/LICENSE.md"},
                    {"name": "MapForGoblins", "license": "see LICENSE.txt", "path": "dll/MapForGoblins/LICENSE.txt"},
                    {"name": "EldenRingRandomizer", "license": "see LICENSE.txt (excluded)", "path": "randomizer/LICENSE.txt"},
                ],
                "permitted_uses": ["local"],
                "display_public_redistribution": "not_authorized_local_only",
            },
        },
        "load_order": {
            "engine": "ModEngine3 (me3)",
            "mod_profile": me3_mod,
            "vanilla_profile": me3_vanilla,
            "effective_standard_package": "mod (id='The Hollow Throne')",
            "excluded_profile_package": "randomizer (id='Randomizer') — 仅在用户主动运行随机器并保留该段时覆盖，标准模式严格排除",
            "overlay_model": "me3 VFS 文件级覆盖：mod/ 下的 regulation.bin、zhocn/zhotw msgbnd、menu、event、script 等替换原版同名容器；未提供的容器（如 engus msgbnd）在游戏内回退原版。",
        },
        "standard_mode": {
            "active_regulation_path": "mod/regulation.bin",
            "active_regulation_bytes": active_reg.stat().st_size,
            "active_regulation_sha256": active_reg_sha,
            "backup_mod_regulation_sha256": backup_mod_sha,
            "backup_randomizer_regulation_sha256": backup_rand_sha,
            "backup_vanilla_regulation_sha256": backup_van_sha,
            "active_regulation_matches_backup": active_reg_sha == backup_mod_sha,
            "active_regulation_matches_randomizer_backup": active_reg_sha == backup_rand_sha,
            "languages_present_in_mod_msg": sorted(
                p.name for p in (mod_root / "mod/msg").iterdir() if p.is_dir()
            ) if (mod_root / "mod/msg").is_dir() else [],
        },
        "randomizer_isolation": {
            "contaminated": False,
            "checked_markers": list(RANDOMIZER_GENERATED_MARKERS),
            "randomizer_regulation_excluded": "mod/bin/randomizer/regulation.bin",
            "randomizer_package_excluded": "randomizer/",
        },
        "baseline": {
            "target_vanilla_release": {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
            "exact_match": baseline_all_match,
            "checks": baseline_checks,
        },
        "archive_verification": zip_verification,
        "summary": {
            "total_files": sum(bucket_counts.values()),
            "bucket_counts": dict(bucket_counts),
            "role_counts": dict(role_counts),
            "mod_topdir_counts": dict(mod_topdir_counts),
        },
        "active_files": active_files,
        "reference_files": reference_files,
        "excluded_files": excluded_files,
        "missing_inputs": missing_inputs,
    }

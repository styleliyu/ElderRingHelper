from __future__ import annotations

import hashlib
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_REVISION_RE = re.compile(r"^[0-9a-f]{40}$")
_FORBIDDEN_TARGETS = {
    "source_code",
    "fixtures",
    "canonical_records",
    "generated_outputs",
}


@dataclass(frozen=True)
class SourceValidationIssue:
    code: str
    source: str
    location: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "source": self.source,
            "location": self.location,
            "message": self.message,
        }


@dataclass(frozen=True)
class SourceValidationReport:
    manifest_path: str
    imported_sources: int
    reference_only_sources: int
    verified_files: int
    issues: tuple[SourceValidationIssue, ...]

    @property
    def ok(self) -> bool:
        return not self.issues

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "manifest_path": self.manifest_path,
            "imported_sources": self.imported_sources,
            "reference_only_sources": self.reference_only_sources,
            "verified_files": self.verified_files,
            "issues": [issue.as_dict() for issue in self.issues],
        }


def normalized_text_sha256(path: Path) -> str:
    """Hash UTF-8 source material after normalizing line endings to LF."""

    raw = path.read_bytes()
    normalized = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return hashlib.sha256(normalized).hexdigest()


def _issue(
    issues: list[SourceValidationIssue],
    code: str,
    source: str,
    location: str,
    message: str,
) -> None:
    issues.append(SourceValidationIssue(code, source, location, message))


def _mapping(
    value: object,
    *,
    issues: list[SourceValidationIssue],
    source: str,
    location: str,
) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    _issue(issues, "invalid_type", source, location, "必须是对象")
    return {}


def _relative_path(
    root: Path,
    value: object,
    *,
    issues: list[SourceValidationIssue],
    source: str,
    location: str,
) -> Path | None:
    if not isinstance(value, str) or not value or "\\" in value:
        _issue(issues, "unsafe_path", source, location, "必须是使用 / 的非空相对路径")
        return None
    candidate = Path(value)
    if candidate.is_absolute() or candidate.drive or ".." in candidate.parts:
        _issue(issues, "unsafe_path", source, location, "不得使用绝对路径或 ..")
        return None
    resolved_root = root.resolve()
    resolved = (resolved_root / candidate).resolve()
    try:
        resolved.relative_to(resolved_root)
    except ValueError:
        _issue(issues, "unsafe_path", source, location, "路径越过仓库根目录")
        return None
    return resolved


def _check_hash(
    path: Path | None,
    expected: object,
    *,
    issues: list[SourceValidationIssue],
    source: str,
    location: str,
) -> bool:
    if not isinstance(expected, str) or not _SHA256_RE.fullmatch(expected):
        _issue(issues, "invalid_sha256", source, location, "SHA-256 必须是 64 位小写十六进制")
        return False
    if path is None:
        return False
    if not path.is_file():
        _issue(issues, "missing_file", source, location, f"文件不存在：{path.name}")
        return False
    actual = normalized_text_sha256(path)
    if actual != expected:
        _issue(
            issues,
            "hash_mismatch",
            source,
            location,
            f"内容哈希漂移：期望 {expected}，实际 {actual}",
        )
        return False
    return True


def _git_head(path: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def _validate_import_source(
    name: str,
    source: Mapping[str, Any],
    *,
    repository_root: Path,
    allowlist: set[str],
    denylist: set[str],
    check_source_files: bool,
    check_git: bool,
    issues: list[SourceValidationIssue],
) -> int:
    verified_files = 0
    revision = source.get("revision")
    if not isinstance(revision, str) or not _REVISION_RE.fullmatch(revision):
        _issue(issues, "unpinned_revision", name, "revision", "必须固定为 40 位 Git 提交")

    if source.get("authority") != "guide":
        _issue(issues, "invalid_authority", name, "authority", "导入源只能形成 guide 证据")
    if source.get("import_policy") != "allow_transformed_fields":
        _issue(issues, "import_not_allowed", name, "import_policy", "导入源必须显式允许字段转换")

    license_info = _mapping(
        source.get("license"), issues=issues, source=name, location="license"
    )
    spdx = license_info.get("spdx")
    if spdx not in allowlist or spdx in denylist:
        _issue(issues, "license_not_allowed", name, "license.spdx", f"许可证不在允许列表：{spdx!r}")

    snapshot_path = _relative_path(
        repository_root,
        license_info.get("snapshot_path"),
        issues=issues,
        source=name,
        location="license.snapshot_path",
    )
    if _check_hash(
        snapshot_path,
        license_info.get("snapshot_sha256"),
        issues=issues,
        source=name,
        location="license.snapshot_sha256",
    ):
        verified_files += 1

    local_root = _relative_path(
        repository_root,
        source.get("local_path"),
        issues=issues,
        source=name,
        location="local_path",
    )
    if check_source_files and local_root is not None and not local_root.is_dir():
        _issue(issues, "source_unavailable", name, "local_path", "本地固定来源目录不存在")
        local_root = None

    if check_source_files and check_git and local_root is not None:
        actual_revision = _git_head(local_root)
        if actual_revision is None:
            _issue(issues, "git_unavailable", name, "revision", "无法读取本地来源 Git 提交")
        elif actual_revision != revision:
            _issue(
                issues,
                "revision_drift",
                name,
                "revision",
                f"来源提交漂移：期望 {revision}，实际 {actual_revision}",
            )

    permissions = _mapping(
        source.get("field_permissions"),
        issues=issues,
        source=name,
        location="field_permissions",
    )
    allowed_fields = permissions.get("allow")
    denied_fields = permissions.get("deny")
    if not isinstance(allowed_fields, list) or not allowed_fields:
        _issue(issues, "missing_field_allowlist", name, "field_permissions.allow", "至少声明一个允许字段")
        allowed_set: set[str] = set()
    else:
        allowed_set = {str(item) for item in allowed_fields}
    if not isinstance(denied_fields, list) or not denied_fields:
        _issue(issues, "missing_field_denylist", name, "field_permissions.deny", "至少声明一个禁止字段")
        denied_set: set[str] = set()
    else:
        denied_set = {str(item) for item in denied_fields}
    overlap = allowed_set & denied_set
    if overlap:
        _issue(
            issues,
            "field_policy_conflict",
            name,
            "field_permissions",
            f"允许与禁止字段重叠：{', '.join(sorted(overlap))}",
        )

    files = source.get("files")
    if not isinstance(files, list) or not files:
        _issue(issues, "missing_file_inventory", name, "files", "必须声明源文件清单")
        return verified_files
    declared_paths: set[str] = set()
    for index, entry_value in enumerate(files):
        entry = _mapping(
            entry_value,
            issues=issues,
            source=name,
            location=f"files[{index}]",
        )
        raw_path = entry.get("path")
        if isinstance(raw_path, str) and raw_path in declared_paths:
            _issue(issues, "duplicate_file", name, f"files[{index}].path", f"重复文件：{raw_path}")
        elif isinstance(raw_path, str):
            declared_paths.add(raw_path)
        if check_source_files and local_root is not None:
            file_path = _relative_path(
                local_root,
                raw_path,
                issues=issues,
                source=name,
                location=f"files[{index}].path",
            )
            if _check_hash(
                file_path,
                entry.get("sha256"),
                issues=issues,
                source=name,
                location=f"files[{index}].sha256",
            ):
                verified_files += 1
        elif not isinstance(entry.get("sha256"), str) or not _SHA256_RE.fullmatch(
            str(entry.get("sha256", ""))
        ):
            _issue(issues, "invalid_sha256", name, f"files[{index}].sha256", "无效的 SHA-256")

    license_source_path = license_info.get("source_path")
    if license_source_path not in declared_paths:
        _issue(issues, "license_not_in_inventory", name, "license.source_path", "许可证必须出现在源文件清单")
    source_license_hash = license_info.get("source_sha256")
    inventory_license = next(
        (
            entry.get("sha256")
            for entry in files
            if isinstance(entry, Mapping) and entry.get("path") == license_source_path
        ),
        None,
    )
    if source_license_hash != inventory_license:
        _issue(issues, "license_hash_conflict", name, "license.source_sha256", "许可证哈希与文件清单不一致")
    return verified_files


def _validate_reference_source(
    name: str,
    source: Mapping[str, Any],
    *,
    allowlist: set[str],
    denylist: set[str],
    issues: list[SourceValidationIssue],
) -> None:
    revision = source.get("revision")
    if not isinstance(revision, str) or not _REVISION_RE.fullmatch(revision):
        _issue(issues, "unpinned_revision", name, "revision", "必须固定为 40 位 Git 提交")
    license_info = _mapping(
        source.get("license"), issues=issues, source=name, location="license"
    )
    spdx = license_info.get("spdx")
    if spdx not in denylist or spdx in allowlist:
        _issue(issues, "reference_license_not_denied", name, "license.spdx", f"参考源许可证未进入禁止列表：{spdx!r}")
    if source.get("import_policy") != "forbidden":
        _issue(issues, "reference_import_enabled", name, "import_policy", "参考源必须禁止导入")
    if source.get("allowed_use") != "manual_schema_and_sample_cross_check_only":
        _issue(issues, "reference_use_too_broad", name, "allowed_use", "参考源只能人工交叉检查")
    targets = source.get("forbidden_targets")
    if not isinstance(targets, list) or set(targets) != _FORBIDDEN_TARGETS:
        _issue(issues, "incomplete_reference_denylist", name, "forbidden_targets", "禁止目标必须完整")
    evidence_url = license_info.get("evidence_url")
    if not isinstance(evidence_url, str) or revision not in evidence_url or not evidence_url.startswith("https://"):
        _issue(issues, "mutable_license_evidence", name, "license.evidence_url", "许可证证据必须是绑定修订版的 HTTPS 地址")
    sha256 = license_info.get("sha256")
    if not isinstance(sha256, str) or not _SHA256_RE.fullmatch(sha256):
        _issue(issues, "invalid_sha256", name, "license.sha256", "无效的许可证 SHA-256")


def validate_quest_source_manifest(
    manifest_path: Path,
    *,
    repository_root: Path | None = None,
    check_source_files: bool = True,
    check_git: bool = True,
) -> SourceValidationReport:
    manifest_path = manifest_path.resolve()
    root = repository_root.resolve() if repository_root else manifest_path.parents[1]
    issues: list[SourceValidationIssue] = []
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        _issue(issues, "invalid_manifest", "manifest", str(manifest_path), str(exc))
        return SourceValidationReport(str(manifest_path), 0, 0, 0, tuple(issues))
    if not isinstance(manifest, Mapping):
        _issue(issues, "invalid_type", "manifest", "$", "清单根必须是对象")
        return SourceValidationReport(str(manifest_path), 0, 0, 0, tuple(issues))

    if manifest.get("schema_version") != 1:
        _issue(issues, "unsupported_schema", "manifest", "schema_version", "只支持 schema_version=1")
    if manifest.get("hash_algorithm") != "sha256" or manifest.get("hash_mode") != "text_lf":
        _issue(issues, "unsupported_hash_mode", "manifest", "hash_mode", "只支持 text_lf SHA-256")

    allowlist = set(manifest.get("license_allowlist", []))
    denylist = set(manifest.get("license_denylist", []))
    if not allowlist or not denylist or allowlist & denylist:
        _issue(issues, "invalid_license_policy", "manifest", "license_*list", "许可证允许/禁止列表必须非空且不重叠")

    import_sources = _mapping(
        manifest.get("import_sources"),
        issues=issues,
        source="manifest",
        location="import_sources",
    )
    reference_sources = _mapping(
        manifest.get("reference_only_sources"),
        issues=issues,
        source="manifest",
        location="reference_only_sources",
    )
    verified_files = 0
    for name in sorted(import_sources):
        source = _mapping(
            import_sources[name],
            issues=issues,
            source=name,
            location=f"import_sources.{name}",
        )
        verified_files += _validate_import_source(
            name,
            source,
            repository_root=root,
            allowlist=allowlist,
            denylist=denylist,
            check_source_files=check_source_files,
            check_git=check_git,
            issues=issues,
        )
    for name in sorted(reference_sources):
        source = _mapping(
            reference_sources[name],
            issues=issues,
            source=name,
            location=f"reference_only_sources.{name}",
        )
        _validate_reference_source(
            name,
            source,
            allowlist=allowlist,
            denylist=denylist,
            issues=issues,
        )

    ordered_issues = tuple(
        sorted(issues, key=lambda issue: (issue.source, issue.location, issue.code, issue.message))
    )
    return SourceValidationReport(
        manifest_path=str(manifest_path),
        imported_sources=len(import_sources),
        reference_only_sources=len(reference_sources),
        verified_files=verified_files,
        issues=ordered_issues,
    )

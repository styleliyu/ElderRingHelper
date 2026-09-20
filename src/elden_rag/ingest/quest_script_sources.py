from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Literal


ProbeStatus = Literal["available", "partial", "unavailable"]
AssetKind = Literal["talk_esd", "emevd", "parameter_definition", "talk_msg"]

_SCRIPT_SUFFIXES: tuple[tuple[AssetKind, tuple[str, ...]], ...] = (
    ("talk_esd", (".talkesdbnd.dcx", ".talkesdbnd", ".esd.xml", ".esd")),
    ("emevd", (".emevd.dcx", ".emevd.xml", ".emevd")),
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True)
class QuestScriptAsset:
    kind: AssetKind
    logical_path: str
    size: int
    sha256: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "logical_path": self.logical_path,
            "size": self.size,
            "sha256": self.sha256,
        }


@dataclass(frozen=True)
class QuestScriptProbeReport:
    profile: str
    status: ProbeStatus
    assets: tuple[QuestScriptAsset, ...]
    capabilities: dict[str, bool]
    gaps: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        counts = {
            kind: sum(asset.kind == kind for asset in self.assets)
            for kind in ("talk_esd", "emevd", "parameter_definition", "talk_msg")
        }
        return {
            "schema_version": 1,
            "profile": self.profile,
            "status": self.status,
            "capabilities": dict(sorted(self.capabilities.items())),
            "counts": counts,
            "assets": [asset.as_dict() for asset in self.assets],
            "gaps": list(self.gaps),
        }


class LocalQuestScriptSource:
    """A bounded, read-only view over one explicitly authorized local root."""

    def __init__(self, root: Path, *, label: str = "local-input") -> None:
        resolved = root.resolve()
        if not resolved.is_dir():
            raise ValueError("quest script input root must be an existing directory")
        if not label or "/" in label or "\\" in label:
            raise ValueError("source label must be a non-empty path segment")
        self._root = resolved
        self._label = label

    def iter_script_assets(self) -> Iterable[QuestScriptAsset]:
        assets: list[QuestScriptAsset] = []
        for path in self._root.rglob("*"):
            if not path.is_file():
                continue
            resolved = path.resolve()
            try:
                relative = resolved.relative_to(self._root)
            except ValueError:
                continue
            kind = _script_kind(path.name)
            if kind is None:
                continue
            assets.append(
                QuestScriptAsset(
                    kind=kind,
                    logical_path=f"{self._label}/{relative.as_posix()}",
                    size=path.stat().st_size,
                    sha256=_sha256(path),
                )
            )
        return tuple(sorted(assets, key=lambda item: (item.kind, item.logical_path)))


def _script_kind(name: str) -> AssetKind | None:
    lowered = name.lower()
    for kind, suffixes in _SCRIPT_SUFFIXES:
        if lowered.endswith(suffixes):
            return kind
    return None


def _supporting_assets(repository_root: Path) -> tuple[QuestScriptAsset, ...]:
    candidates: list[tuple[AssetKind, Path, str]] = []
    documents = repository_root / "data" / "normalized" / "documents.jsonl"
    candidates.append(("talk_msg", documents, "repository/data/normalized/documents.jsonl"))

    paramdefs = (
        repository_root
        / "tools"
        / "WitchyBND-3.0.1.0"
        / "Assets"
        / "Paramdex"
        / "ER"
        / "Defs"
    )
    if paramdefs.is_dir():
        for name in ("EventFlagUsageParam.xml", "TalkParam.xml"):
            path = paramdefs / name
            candidates.append(
                (
                    "parameter_definition",
                    path,
                    f"repository/tools/paramdex/ER/Defs/{path.name}",
                )
            )

    return tuple(
        QuestScriptAsset(kind=kind, logical_path=logical, size=path.stat().st_size, sha256=_sha256(path))
        for kind, path, logical in candidates
        if path.is_file()
    )


def probe_quest_script_sources(
    *,
    repository_root: Path,
    profile: str,
    input_root: Path | None = None,
    parser_formats: Iterable[str] = (),
) -> QuestScriptProbeReport:
    """Probe only declared repository inputs and an optional explicit local root.

    The report uses logical paths so local absolute paths never enter logs or
    generated artifacts. Merely finding a binary tool does not claim ESD or
    EMEVD parsing support; a caller must name its implemented parser formats.
    """

    if profile not in {"local-full", "public-demo"}:
        raise ValueError(f"unsupported profile: {profile}")
    if profile == "public-demo":
        return QuestScriptProbeReport(
            profile=profile,
            status="unavailable",
            assets=(),
            capabilities={
                "parse_emevd": False,
                "parse_talk_esd": False,
                "read_parameter_definitions": False,
                "read_talk_msg": False,
            },
            gaps=("public_demo_proprietary_inputs_disabled",),
        )

    assets = list(_supporting_assets(repository_root.resolve()))
    if input_root is not None:
        assets.extend(LocalQuestScriptSource(input_root).iter_script_assets())
    assets.sort(key=lambda item: (item.kind, item.logical_path))

    formats = {value.strip().lower() for value in parser_formats}
    kinds = {asset.kind for asset in assets}
    capabilities = {
        "parse_emevd": "emevd" in formats and "emevd" in kinds,
        "parse_talk_esd": "talk_esd" in formats and "talk_esd" in kinds,
        "read_parameter_definitions": "parameter_definition" in kinds,
        "read_talk_msg": "talk_msg" in kinds,
    }
    gaps: list[str] = []
    if "talk_esd" not in kinds:
        gaps.append("talk_esd_input_missing")
    if "talk_esd" not in formats:
        gaps.append("talk_esd_parser_missing")
    if "emevd" not in kinds:
        gaps.append("emevd_input_missing")
    if "emevd" not in formats:
        gaps.append("emevd_parser_missing")

    if capabilities["parse_talk_esd"] and capabilities["parse_emevd"]:
        status: ProbeStatus = "available"
    elif assets:
        status = "partial"
    else:
        status = "unavailable"
    return QuestScriptProbeReport(
        profile=profile,
        status=status,
        assets=tuple(assets),
        capabilities=capabilities,
        gaps=tuple(gaps),
    )

"""Strict runtime configuration with explicit local/public data boundaries."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Mapping
import os
import tomllib


class Profile(str, Enum):
    LOCAL_FULL = "local-full"
    PUBLIC_DEMO = "public-demo"


class DataSource(str, Enum):
    ENVIRONMENT = "environment"
    RELEASE_MANIFEST = "release-manifest"


class ConfigurationError(ValueError):
    """Raised when a configuration file violates the runtime contract."""


@dataclass(frozen=True, slots=True)
class RuntimeConfig:
    schema_version: int
    profile: Profile
    data_scope: Profile
    allow_proprietary_text: bool
    data_source: DataSource
    root_env: str | None = None
    release_manifest: Path | None = None


@dataclass(frozen=True, slots=True)
class DataAccess:
    """Resolved source information without any implicit fallback."""

    profile: Profile
    data_root: Path | None
    release_manifest: Path | None


_ROOT_KEYS = {"schema_version", "profile", "content"}
_CONTENT_KEYS = {
    "scope",
    "allow_proprietary_text",
    "source",
    "root_env",
    "release_manifest",
}


def _error(path: Path, field: str, message: str) -> ConfigurationError:
    return ConfigurationError(f"{path}: {field}: {message}")


def _expect_keys(
    value: Mapping[str, object], allowed: set[str], path: Path, field: str
) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise _error(path, field, f"unknown key(s): {', '.join(unknown)}")


def _required_string(
    value: Mapping[str, object], key: str, path: Path, field: str
) -> str:
    result = value.get(key)
    if not isinstance(result, str) or not result.strip():
        raise _error(path, f"{field}.{key}", "must be a non-empty string")
    return result


def load_config(path: str | Path) -> RuntimeConfig:
    """Load and validate one profile; profiles never inherit from each other."""

    config_path = Path(path)
    try:
        with config_path.open("rb") as stream:
            raw = tomllib.load(stream)
    except FileNotFoundError as exc:
        raise _error(config_path, "file", "not found") from exc
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise _error(config_path, "file", str(exc)) from exc

    _expect_keys(raw, _ROOT_KEYS, config_path, "root")

    schema_version = raw.get("schema_version")
    if type(schema_version) is not int or schema_version != 1:
        raise _error(config_path, "schema_version", "must equal 1")

    profile_value = raw.get("profile")
    try:
        profile = Profile(profile_value)
    except (TypeError, ValueError) as exc:
        raise _error(
            config_path, "profile", "must be 'local-full' or 'public-demo'"
        ) from exc

    content = raw.get("content")
    if not isinstance(content, dict):
        raise _error(config_path, "content", "must be a TOML table")
    _expect_keys(content, _CONTENT_KEYS, config_path, "content")

    scope_value = _required_string(content, "scope", config_path, "content")
    try:
        scope = Profile(scope_value)
    except ValueError as exc:
        raise _error(
            config_path,
            "content.scope",
            "must be 'local-full' or 'public-demo'",
        ) from exc
    if scope is not profile:
        raise _error(config_path, "content.scope", "must match profile")

    allow_proprietary = content.get("allow_proprietary_text")
    if type(allow_proprietary) is not bool:
        raise _error(
            config_path, "content.allow_proprietary_text", "must be a boolean"
        )

    source_value = _required_string(content, "source", config_path, "content")
    try:
        source = DataSource(source_value)
    except ValueError as exc:
        raise _error(
            config_path,
            "content.source",
            "must be 'environment' or 'release-manifest'",
        ) from exc

    root_env = content.get("root_env")
    release_manifest_value = content.get("release_manifest")
    release_manifest: Path | None = None

    if profile is Profile.LOCAL_FULL:
        if not allow_proprietary:
            raise _error(
                config_path,
                "content.allow_proprietary_text",
                "local-full must explicitly allow local proprietary text",
            )
        if source is not DataSource.ENVIRONMENT:
            raise _error(
                config_path, "content.source", "local-full must use environment"
            )
        if not isinstance(root_env, str) or not root_env.strip():
            raise _error(
                config_path, "content.root_env", "must name an environment variable"
            )
        if release_manifest_value is not None:
            raise _error(
                config_path,
                "content.release_manifest",
                "is not allowed for local-full",
            )
    else:
        if allow_proprietary:
            raise _error(
                config_path,
                "content.allow_proprietary_text",
                "public-demo must forbid proprietary text",
            )
        if source is not DataSource.RELEASE_MANIFEST:
            raise _error(
                config_path,
                "content.source",
                "public-demo must use release-manifest",
            )
        if root_env is not None:
            raise _error(
                config_path, "content.root_env", "is not allowed for public-demo"
            )
        if not isinstance(release_manifest_value, str) or not release_manifest_value:
            raise _error(
                config_path,
                "content.release_manifest",
                "must be a repository-relative path",
            )
        release_manifest = Path(release_manifest_value)
        if release_manifest.is_absolute() or ".." in release_manifest.parts:
            raise _error(
                config_path,
                "content.release_manifest",
                "must stay within the repository",
            )

    return RuntimeConfig(
        schema_version=schema_version,
        profile=profile,
        data_scope=scope,
        allow_proprietary_text=allow_proprietary,
        data_source=source,
        root_env=root_env if isinstance(root_env, str) else None,
        release_manifest=release_manifest,
    )


def resolve_data_access(
    config: RuntimeConfig,
    *,
    project_root: str | Path,
    environ: Mapping[str, str] | None = None,
) -> DataAccess:
    """Resolve only the source declared by the selected profile."""

    environment = os.environ if environ is None else environ
    root = Path(project_root).resolve()

    if config.profile is Profile.LOCAL_FULL:
        assert config.root_env is not None
        raw_root = environment.get(config.root_env)
        if not raw_root:
            raise ConfigurationError(
                f"environment variable {config.root_env}: required by local-full; "
                "no public-demo fallback is permitted"
            )
        return DataAccess(
            profile=config.profile,
            data_root=Path(raw_root).expanduser().resolve(),
            release_manifest=None,
        )

    assert config.release_manifest is not None
    manifest = (root / config.release_manifest).resolve()
    if not manifest.is_relative_to(root):
        raise ConfigurationError(
            f"content.release_manifest: resolved path escapes project root: {manifest}"
        )
    return DataAccess(
        profile=config.profile,
        data_root=None,
        release_manifest=manifest,
    )


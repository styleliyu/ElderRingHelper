"""Strict runtime configuration with explicit local/public data boundaries."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import math
import ipaddress
from pathlib import Path
import re
from typing import Mapping
import os
import tomllib
from urllib.parse import urlsplit


class Profile(str, Enum):
    LOCAL_FULL = "local-full"
    PUBLIC_DEMO = "public-demo"


class DataSource(str, Enum):
    ENVIRONMENT = "environment"
    RELEASE_MANIFEST = "release-manifest"


class ProviderKind(str, Enum):
    """Provider implementations understood by the P3 configuration boundary."""

    DISABLED = "disabled"
    FAKE = "fake"
    REMOTE = "remote"


class ConfigurationError(ValueError):
    """Raised when a configuration file violates the runtime contract."""


@dataclass(frozen=True, slots=True)
class AnsweringConfig:
    """Provider selection without storing any credential value."""

    enabled: bool = False
    provider: ProviderKind = ProviderKind.DISABLED
    model: str | None = None
    base_url: str | None = None
    timeout_seconds: float = 30.0
    max_retries: int = 1
    retry_backoff_seconds: float = 0.0
    remote_enabled: bool = False
    allow_proprietary_text: bool = False
    api_key_env: str | None = None


@dataclass(frozen=True, slots=True)
class McpConfig:
    """Independent read-only MCP transport switches.

    The default keeps the additive P4 entry available for existing profiles;
    ``enabled`` is the rollback switch for both transports, while the two
    transport flags can disable HTTP or stdio independently.
    """

    enabled: bool = True
    http_enabled: bool = True
    stdio_enabled: bool = True

    @property
    def http_available(self) -> bool:
        return self.enabled and self.http_enabled

    @property
    def stdio_available(self) -> bool:
        return self.enabled and self.stdio_enabled


# Some integration code uses the protocol's all-caps spelling.
MCPConfig = McpConfig


@dataclass(frozen=True, slots=True)
class DetailConfig:
    """Additive schema-v2 REST surface rollback switch."""

    enabled: bool = True
    output_root: Path = Path("artifacts/detail-v2")


@dataclass(frozen=True, slots=True)
class SearchConfig:
    """Independent additive search projections and rollback switches."""

    quest_enabled: bool = False
    quest_search_enabled: bool | None = None
    player_results_enabled: bool = True
    hybrid_enabled: bool = False


@dataclass(frozen=True, slots=True)
class UiConfig:
    """Optional P6 static UI mount; disabled until the migration gate passes."""

    enabled: bool = False
    default_entry: bool = False
    random_entry_enabled: bool = True
    quest_player_enabled: bool = False


@dataclass(frozen=True, slots=True)
class FeedbackConfig:
    enabled: bool = False
    directory: Path = Path("artifacts/rag/p10/feedback")
    allowed_origins: tuple[str, ...] = ()
    trusted_proxies: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("feedback.enabled must be a boolean")
        if self.enabled and not self.allowed_origins:
            raise ValueError("enabled feedback requires explicit allowed_origins")
        for origin in self.allowed_origins:
            parsed = urlsplit(origin)
            if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                    or parsed.username or parsed.password or parsed.path
                    or parsed.query or parsed.fragment):
                raise ValueError("feedback origins must be exact HTTP(S) origins")
            _ = parsed.port
        for proxy in self.trusted_proxies:
            ipaddress.ip_network(proxy)


@dataclass(frozen=True, slots=True)
class RuntimeConfig:
    schema_version: int
    profile: Profile
    data_scope: Profile
    allow_proprietary_text: bool
    data_source: DataSource
    root_env: str | None = None
    release_manifest: Path | None = None
    answering: AnsweringConfig = field(default_factory=AnsweringConfig)
    mcp: McpConfig = field(default_factory=McpConfig)
    detail: DetailConfig = field(default_factory=DetailConfig)
    search: SearchConfig = field(default_factory=SearchConfig)
    ui: UiConfig = field(default_factory=UiConfig)
    feedback: FeedbackConfig = field(default_factory=FeedbackConfig)

    @property
    def provider_config(self) -> AnsweringConfig:
        """Compatibility name for callers that call the section provider config."""

        return self.answering


@dataclass(frozen=True, slots=True)
class DataAccess:
    """Resolved source information without any implicit fallback."""

    profile: Profile
    data_root: Path | None
    release_manifest: Path | None


_ROOT_KEYS = {
    "schema_version",
    "profile",
    "content",
    "answering",
    "mcp",
    "detail",
    "search",
    "ui",
    "feedback",
}
_CONTENT_KEYS = {
    "scope",
    "allow_proprietary_text",
    "source",
    "root_env",
    "release_manifest",
}
_ANSWERING_KEYS = {
    "enabled",
    "provider",
    "model",
    "base_url",
    "timeout_seconds",
    "max_retries",
    "retry_backoff_seconds",
    "remote_enabled",
    "allow_proprietary_text",
    "api_key_env",
}
_MCP_KEYS = {"enabled", "http_enabled", "stdio_enabled"}
_DETAIL_KEYS = {"enabled", "output_root"}
_SEARCH_KEYS = {"quest_enabled", "quest_search_enabled", "player_results_enabled", "hybrid_enabled"}
_UI_KEYS = {"enabled", "default_entry", "random_entry_enabled", "quest_player_enabled"}
_ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,127}$")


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


def _optional_string(
    value: Mapping[str, object], key: str, path: Path, field: str
) -> str | None:
    result = value.get(key)
    if result is None:
        return None
    if not isinstance(result, str) or not result.strip():
        raise _error(path, f"{field}.{key}", "must be a non-empty string when provided")
    return result.strip()


def _load_answering_config(
    raw: object, *, profile: Profile, config_path: Path
) -> AnsweringConfig:
    if raw is None:
        return AnsweringConfig()
    if not isinstance(raw, dict):
        raise _error(config_path, "answering", "must be a TOML table")
    _expect_keys(raw, _ANSWERING_KEYS, config_path, "answering")

    enabled = raw.get("enabled", False)
    if type(enabled) is not bool:
        raise _error(config_path, "answering.enabled", "must be a boolean")

    provider_value = raw.get("provider", ProviderKind.DISABLED.value)
    try:
        provider = ProviderKind(provider_value)
    except (TypeError, ValueError) as exc:
        raise _error(
            config_path,
            "answering.provider",
            "must be 'disabled', 'fake', or 'remote'",
        ) from exc

    model = _optional_string(raw, "model", config_path, "answering")
    base_url = _optional_string(raw, "base_url", config_path, "answering")
    if base_url is not None:
        parsed_url = urlsplit(base_url)
        if (
            parsed_url.scheme not in {"http", "https"}
            or not parsed_url.netloc
            or parsed_url.username is not None
            or parsed_url.password is not None
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise _error(
                config_path,
                "answering.base_url",
                "must be an http(s) base URL without credentials, query, or fragment",
            )
        base_url = base_url.rstrip("/")
    timeout = raw.get("timeout_seconds", 30.0)
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(float(timeout))
        or not 0 < float(timeout) <= 300
    ):
        raise _error(
            config_path,
            "answering.timeout_seconds",
            "must be a finite number greater than 0 and at most 300",
        )

    max_retries = raw.get("max_retries", 1)
    if type(max_retries) is not int or not 0 <= max_retries <= 3:
        raise _error(
            config_path,
            "answering.max_retries",
            "must be an integer between 0 and 3",
        )
    retry_backoff = raw.get("retry_backoff_seconds", 0.0)
    if (
        isinstance(retry_backoff, bool)
        or not isinstance(retry_backoff, (int, float))
        or not math.isfinite(float(retry_backoff))
        or not 0 <= float(retry_backoff) <= 5
    ):
        raise _error(
            config_path,
            "answering.retry_backoff_seconds",
            "must be a finite number between 0 and 5",
        )

    remote_enabled = raw.get("remote_enabled", False)
    if type(remote_enabled) is not bool:
        raise _error(config_path, "answering.remote_enabled", "must be a boolean")
    allow_proprietary = raw.get("allow_proprietary_text", False)
    if type(allow_proprietary) is not bool:
        raise _error(
            config_path,
            "answering.allow_proprietary_text",
            "must be a boolean",
        )
    api_key_env = _optional_string(raw, "api_key_env", config_path, "answering")
    if api_key_env is not None and not _ENV_NAME_RE.fullmatch(api_key_env):
        raise _error(
            config_path,
            "answering.api_key_env",
            "must be an uppercase environment variable name, not a secret",
        )

    if profile is Profile.PUBLIC_DEMO and allow_proprietary:
        raise _error(
            config_path,
            "answering.allow_proprietary_text",
            "public-demo must forbid proprietary text",
        )
    if provider is ProviderKind.DISABLED:
        if enabled:
            raise _error(
                config_path,
                "answering.enabled",
                "must be false when provider is disabled",
            )
        if model is not None or base_url is not None or remote_enabled or api_key_env is not None:
            raise _error(
                config_path,
                "answering",
                "disabled provider cannot declare a model, base URL, remote flag, or key environment",
            )
    elif provider is ProviderKind.FAKE:
        if enabled and model is None:
            raise _error(
                config_path,
                "answering.model",
                "is required when fake provider is enabled",
            )
        if base_url is not None or remote_enabled or api_key_env is not None:
            raise _error(
                config_path,
                "answering",
                "fake provider cannot use a remote base URL, remote inference, or an API key",
            )
    else:
        if enabled and not remote_enabled:
            raise _error(
                config_path,
                "answering.remote_enabled",
                "must be true when remote provider is enabled",
            )
        if enabled and model is None:
            raise _error(
                config_path,
                "answering.model",
                "is required when remote provider is enabled",
            )
        if enabled and api_key_env is None:
            raise _error(
                config_path,
                "answering.api_key_env",
                "must name the environment variable holding the remote key",
            )

    return AnsweringConfig(
        enabled=enabled,
        provider=provider,
        model=model,
        base_url=base_url,
        timeout_seconds=float(timeout),
        max_retries=max_retries,
        retry_backoff_seconds=float(retry_backoff),
        remote_enabled=remote_enabled,
        allow_proprietary_text=allow_proprietary,
        api_key_env=api_key_env,
    )


def _load_mcp_config(raw: object, *, config_path: Path) -> McpConfig:
    if raw is None:
        return McpConfig()
    if not isinstance(raw, dict):
        raise _error(config_path, "mcp", "must be a TOML table")
    _expect_keys(raw, _MCP_KEYS, config_path, "mcp")

    values: dict[str, bool] = {}
    for key in sorted(_MCP_KEYS):
        value = raw.get(key, True)
        if type(value) is not bool:
            raise _error(config_path, f"mcp.{key}", "must be a boolean")
        values[key] = value
    return McpConfig(**values)


def _load_detail_config(raw: object, *, config_path: Path) -> DetailConfig:
    if raw is None:
        return DetailConfig()
    if not isinstance(raw, dict):
        raise _error(config_path, "detail", "must be a TOML table")
    _expect_keys(raw, _DETAIL_KEYS, config_path, "detail")
    enabled = raw.get("enabled", True)
    if type(enabled) is not bool:
        raise _error(config_path, "detail.enabled", "must be a boolean")
    output_root_value = raw.get("output_root", "artifacts/detail-v2")
    if not isinstance(output_root_value, str) or not output_root_value.strip():
        raise _error(config_path, "detail.output_root", "must be a non-empty path")
    output_root = Path(output_root_value)
    if output_root.is_absolute() or ".." in output_root.parts:
        raise _error(
            config_path,
            "detail.output_root",
            "must stay within the project root",
        )
    return DetailConfig(enabled=enabled, output_root=output_root)


def _load_ui_config(raw: object, *, config_path: Path) -> UiConfig:
    if raw is None:
        return UiConfig()
    if not isinstance(raw, dict):
        raise _error(config_path, "ui", "must be a TOML table")
    _expect_keys(raw, _UI_KEYS, config_path, "ui")
    enabled = raw.get("enabled", False)
    if type(enabled) is not bool:
        raise _error(config_path, "ui.enabled", "must be a boolean")
    default_entry = raw.get("default_entry", False)
    if type(default_entry) is not bool:
        raise _error(config_path, "ui.default_entry", "must be a boolean")
    if default_entry and not enabled:
        raise _error(
            config_path,
            "ui.default_entry",
            "requires ui.enabled = true",
        )
    random_entry_enabled = raw.get("random_entry_enabled", True)
    if type(random_entry_enabled) is not bool:
        raise _error(config_path, "ui.random_entry_enabled", "must be a boolean")
    quest_player_enabled = raw.get("quest_player_enabled", False)
    if type(quest_player_enabled) is not bool:
        raise _error(config_path, "ui.quest_player_enabled", "must be a boolean")
    return UiConfig(enabled=enabled, default_entry=default_entry,
                    random_entry_enabled=random_entry_enabled,
                    quest_player_enabled=quest_player_enabled)


def _load_feedback_config(raw: object, *, config_path: Path) -> FeedbackConfig:
    if raw is None:
        return FeedbackConfig()
    if not isinstance(raw, dict):
        raise _error(config_path, "feedback", "must be a TOML table")
    _expect_keys(raw, {"enabled", "directory", "allowed_origins", "trusted_proxies"}, config_path, "feedback")
    directory = raw.get("directory", "artifacts/rag/p10/feedback")
    if not isinstance(directory, str) or not directory.strip():
        raise _error(config_path, "feedback.directory", "must be a path")
    for key in ("allowed_origins", "trusted_proxies"):
        values = raw.get(key, [])
        if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
            raise _error(config_path, f"feedback.{key}", "must be a string array")
    try:
        return FeedbackConfig(enabled=raw.get("enabled", False), directory=Path(directory),
                              allowed_origins=tuple(raw.get("allowed_origins", [])),
                              trusted_proxies=tuple(raw.get("trusted_proxies", [])))
    except ValueError as exc:
        raise _error(config_path, "feedback", str(exc)) from exc


def _load_search_config(raw: object, *, config_path: Path) -> SearchConfig:
    if raw is None:
        return SearchConfig()
    if not isinstance(raw, dict):
        raise _error(config_path, "search", "must be a TOML table")
    _expect_keys(raw, _SEARCH_KEYS, config_path, "search")
    value = raw.get("quest_search_enabled")
    if value is not None and type(value) is not bool:
        raise _error(config_path, "search.quest_search_enabled", "must be a boolean when provided")
    enabled = raw.get("quest_enabled", False)
    if type(enabled) is not bool:
        raise _error(config_path, "search.quest_enabled", "must be a boolean")
    player_results = raw.get("player_results_enabled", True)
    if type(player_results) is not bool:
        raise _error(config_path, "search.player_results_enabled", "must be a boolean")
    hybrid_enabled = raw.get("hybrid_enabled", False)
    if type(hybrid_enabled) is not bool:
        raise _error(config_path, "search.hybrid_enabled", "must be a boolean")
    return SearchConfig(
        quest_enabled=enabled, quest_search_enabled=value,
        player_results_enabled=player_results,
        hybrid_enabled=hybrid_enabled,
    )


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

    answering = _load_answering_config(
        raw.get("answering"), profile=profile, config_path=config_path
    )
    mcp = _load_mcp_config(raw.get("mcp"), config_path=config_path)
    detail = _load_detail_config(raw.get("detail"), config_path=config_path)
    search = _load_search_config(raw.get("search"), config_path=config_path)
    ui = _load_ui_config(raw.get("ui"), config_path=config_path)
    feedback = _load_feedback_config(raw.get("feedback"), config_path=config_path)

    return RuntimeConfig(
        schema_version=schema_version,
        profile=profile,
        data_scope=scope,
        allow_proprietary_text=allow_proprietary,
        data_source=source,
        root_env=root_env if isinstance(root_env, str) else None,
        release_manifest=release_manifest,
        answering=answering,
        mcp=mcp,
        detail=detail,
        search=search,
        ui=ui,
        feedback=feedback,
    )


def resolve_provider_secret(
    config: RuntimeConfig,
    *,
    environ: Mapping[str, str] | None = None,
) -> str | None:
    """Read a configured key only at the provider boundary.

    The value is intentionally not included in ``RuntimeConfig`` and this
    helper never logs, serializes, or embeds it in diagnostics.  P3-T1 does
    not implement a remote provider; this function only defines the safe
    lookup contract for a later optional adapter.
    """

    key_name = config.answering.api_key_env
    if key_name is None:
        return None
    environment = os.environ if environ is None else environ
    value = environment.get(key_name)
    if not value:
        raise ConfigurationError(
            f"answering.api_key_env {key_name}: configured environment variable is missing"
        )
    return value


# Short name used by integrations that treat the value as a provider secret.
resolve_provider_key = resolve_provider_secret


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

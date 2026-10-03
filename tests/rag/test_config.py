from pathlib import Path

import pytest

from elden_rag.config import (
    ConfigurationError,
    DataSource,
    Profile,
    load_config,
    resolve_data_access,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_ROOT = PROJECT_ROOT / "config" / "rag"


@pytest.mark.parametrize("setting", ["true", "false", '"false"'])
def test_random_entry_switch_requires_boolean(tmp_path: Path, setting: str) -> None:
    source = (CONFIG_ROOT / "local-full.toml").read_text(encoding="utf-8")
    config = tmp_path / "random.toml"
    config.write_text(source.replace("[ui]", f"[ui]\nrandom_entry_enabled = {setting}"), encoding="utf-8")
    if setting == '"false"':
        with pytest.raises(ConfigurationError, match="random_entry_enabled"):
            load_config(config)
    else:
        assert load_config(config).ui.random_entry_enabled is (setting == "true")


def test_tracked_profiles_are_distinct_and_valid() -> None:
    local = load_config(CONFIG_ROOT / "local-full.toml")
    public = load_config(CONFIG_ROOT / "public-demo.toml")

    assert local.profile is Profile.LOCAL_FULL
    assert local.data_source is DataSource.ENVIRONMENT
    assert local.allow_proprietary_text is True
    assert local.release_manifest is None
    assert local.mcp.http_available is True
    assert local.mcp.stdio_available is True
    assert local.detail.enabled is True
    assert local.search.quest_enabled is False
    assert local.search.quest_search_enabled is True
    assert local.ui.enabled is True
    assert local.ui.default_entry is True

    assert public.profile is Profile.PUBLIC_DEMO
    assert public.data_source is DataSource.RELEASE_MANIFEST
    assert public.allow_proprietary_text is False
    assert public.root_env is None
    assert public.mcp.http_available is True
    assert public.mcp.stdio_available is True
    assert public.detail.enabled is True
    assert public.search.quest_enabled is False
    assert public.search.quest_search_enabled is True
    assert public.ui.enabled is True
    assert public.ui.default_entry is True


def test_local_profile_requires_its_environment_source_without_fallback() -> None:
    config = load_config(CONFIG_ROOT / "local-full.toml")

    with pytest.raises(ConfigurationError, match="no public-demo fallback"):
        resolve_data_access(config, project_root=PROJECT_ROOT, environ={})


def test_public_profile_ignores_local_data_environment() -> None:
    config = load_config(CONFIG_ROOT / "public-demo.toml")

    access = resolve_data_access(
        config,
        project_root=PROJECT_ROOT,
        environ={"ELDEN_RAG_DATA_ROOT": "D:/private/full-data"},
    )

    assert access.data_root is None
    assert access.release_manifest == (
        PROJECT_ROOT / "demo" / "public_data" / "release-manifest.json"
    ).resolve()


@pytest.mark.parametrize(
    ("content", "field"),
    [
        (
            'scope = "public-demo"\n'
            "allow_proprietary_text = true\n"
            'source = "release-manifest"\n'
            'release_manifest = "demo/public_data/release-manifest.json"',
            "allow_proprietary_text",
        ),
        (
            'scope = "public-demo"\n'
            "allow_proprietary_text = false\n"
            'source = "environment"\n'
            'root_env = "ELDEN_RAG_DATA_ROOT"',
            "content.source",
        ),
        (
            'scope = "public-demo"\n'
            "allow_proprietary_text = false\n"
            'source = "release-manifest"\n'
            'release_manifest = "../private.json"',
            "content.release_manifest",
        ),
    ],
)
def test_public_profile_rejects_cross_boundary_configuration(
    tmp_path: Path, content: str, field: str
) -> None:
    path = tmp_path / "bad.toml"
    path.write_text(
        f'schema_version = 1\nprofile = "public-demo"\n\n[content]\n{content}\n',
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationError, match=field):
        load_config(path)


def test_configuration_errors_name_file_and_field(tmp_path: Path) -> None:
    path = tmp_path / "bad.toml"
    path.write_text(
        'schema_version = 1\nprofile = "public-demo"\n\n[content]\nunknown = true\n',
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationError) as error:
        load_config(path)

    assert str(path) in str(error.value)
    assert "content" in str(error.value)
    assert "unknown" in str(error.value)


def test_detail_rollback_switch_is_strictly_boolean(tmp_path: Path) -> None:
    path = tmp_path / "bad-detail.toml"
    path.write_text(
        'schema_version = 1\nprofile = "local-full"\n\n'
        '[content]\nscope = "local-full"\nallow_proprietary_text = true\n'
        'source = "environment"\nroot_env = "ELDEN_RAG_DATA_ROOT"\n\n'
        '[detail]\nenabled = "yes"\n',
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationError, match="detail.enabled"):
        load_config(path)


def test_detail_output_root_is_project_relative(tmp_path: Path) -> None:
    path = tmp_path / "detail-root.toml"
    path.write_text(
        'schema_version = 1\nprofile = "local-full"\n\n'
        '[content]\nscope = "local-full"\nallow_proprietary_text = true\n'
        'source = "environment"\nroot_env = "ELDEN_RAG_DATA_ROOT"\n\n'
        '[detail]\nenabled = true\noutput_root = "artifacts/custom-detail"\n',
        encoding="utf-8",
    )

    assert load_config(path).detail.output_root == Path("artifacts/custom-detail")

    path.write_text(path.read_text(encoding="utf-8").replace(
        '"artifacts/custom-detail"', '"../outside"'
    ), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="detail.output_root"):
        load_config(path)


def test_ui_rollback_switch_is_strictly_boolean_and_defaults_off(tmp_path: Path) -> None:
    path = tmp_path / "bad-ui.toml"
    path.write_text(
        'schema_version = 1\nprofile = "local-full"\n\n'
        '[content]\nscope = "local-full"\nallow_proprietary_text = true\n'
        'source = "environment"\nroot_env = "ELDEN_RAG_DATA_ROOT"\n\n'
        '[ui]\nenabled = "yes"\n',
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationError, match="ui.enabled"):
        load_config(path)


@pytest.mark.parametrize(
    "ui",
    (
        '[ui]\nenabled = true\ndefault_entry = "yes"\n',
        "[ui]\nenabled = false\ndefault_entry = true\n",
    ),
)
def test_ui_default_entry_is_strict_and_requires_the_ui_mount(
    tmp_path: Path, ui: str
) -> None:
    path = tmp_path / "bad-ui-default.toml"
    path.write_text(
        'schema_version = 1\nprofile = "local-full"\n\n'
        '[content]\nscope = "local-full"\nallow_proprietary_text = true\n'
        'source = "environment"\nroot_env = "ELDEN_RAG_DATA_ROOT"\n\n'
        + ui,
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationError, match="ui.default_entry"):
        load_config(path)


@pytest.mark.parametrize("value", ['"false"', "1", "[]"])
def test_quest_master_gate_rejects_non_boolean(tmp_path, value):
    source = (CONFIG_ROOT / "public-demo.toml").read_text(encoding="utf-8")
    target = tmp_path / "profile.toml"
    target.write_text(source.replace("quest_enabled = false", f"quest_enabled = {value}"), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="search.quest_enabled"):
        load_config(target)


def test_legacy_config_defaults_quest_master_gate_off(tmp_path):
    source = (CONFIG_ROOT / "public-demo.toml").read_text(encoding="utf-8")
    target = tmp_path / "profile.toml"
    target.write_text(source.replace("quest_enabled = false", ""), encoding="utf-8")
    assert load_config(target).search.quest_enabled is False

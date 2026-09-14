from pathlib import Path

from elden_rag.interfaces.cli import main


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_cli_without_command_shows_help(capsys) -> None:
    assert main([]) == 0
    output = capsys.readouterr().out
    assert "usage: elden-rag" in output
    assert "freeze-p2" in output


def test_cli_reports_locatable_configuration_error(tmp_path: Path, capsys) -> None:
    missing = tmp_path / "missing.toml"

    assert main(["config", str(missing)]) == 2

    error = capsys.readouterr().err
    assert str(missing) in error
    assert "file" in error


def test_cli_validates_public_profile_without_resolving_local_data(capsys) -> None:
    config = PROJECT_ROOT / "config" / "rag" / "public-demo.toml"

    assert main(["config", str(config)]) == 0
    assert "profile=public-demo" in capsys.readouterr().out

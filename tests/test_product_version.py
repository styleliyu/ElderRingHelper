import json
import re
import tomllib
from pathlib import Path

import elden_rag


ROOT = Path(__file__).resolve().parents[1]


def test_product_version_matches_project_metadata() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
    version = project["version"]
    assert re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version)
    lock = tomllib.loads((ROOT / "uv.lock").read_text("utf-8"))
    packages = [p for p in lock["package"] if p["name"] == project["name"]]
    assert [p["version"] for p in packages] == [version]
    assert elden_rag.__version__ == version

    web = ROOT / "web"
    package = json.loads((web / "package.json").read_text("utf-8"))
    npm_lock = json.loads((web / "package-lock.json").read_text("utf-8"))
    for entry in (package, npm_lock, npm_lock["packages"][""]):
        assert entry["name"] == package["name"]
        assert entry["version"] == version

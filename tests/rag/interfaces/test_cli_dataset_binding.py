from argparse import Namespace
from types import SimpleNamespace

import pytest

from elden_rag.interfaces.cli import _bind_default_search_dataset


@pytest.mark.parametrize("change", [
    "default", "declared", "selected", "other", "custom", "different_path",
    "guide", "overlay", "public", "stale", "conflict",
])
def test_cli_only_binds_cursors_for_the_default_game_index(tmp_path, change):
    root = tmp_path / "artifacts" / "rag"
    output = tmp_path / "alternative" if change == "custom" else root
    args = Namespace(project_root=tmp_path, output_root=output)
    manifest = {"active_build_id": "current"}
    if change in ("declared", "other"):
        manifest["dataset_id"] = "eldenring" if change == "declared" else "convergence"
    if change == "conflict":
        manifest["build_id"] = "different"
    reader = SimpleNamespace(
        manifest_path=output / ("alternative.json" if change == "different_path" else "current-manifest.json"),
        manifest=manifest, build_id="old" if change == "stale" else "current",
        public_only=change == "public", is_mod_guide=change == "guide", _overlay_mode=change == "overlay",
    )
    selected = "convergence" if change == "selected" else None
    service = SimpleNamespace(repository=reader, serving_dataset_id=selected)
    _bind_default_search_dataset(service, args)
    assert service.serving_dataset_id == ("eldenring" if change in ("default", "declared") else selected)

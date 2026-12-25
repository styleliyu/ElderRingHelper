"""Only externally pinned projections can supplement a matching equipment edition."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.evaluation.build import scaling_bundle as build
from elden_rag.storage import detail_repository as detail, scaling_bundle as bundle
from elden_rag.storage.repository import RepositoryVersionError
from elden_rag.storage.scaling_index import ScalingIndexError


SOURCE, PIN = "a" * 64, "b" * 64


@pytest.fixture
def repo():
    return SimpleNamespace(public_only=False, is_mod_guide=False, manifest={"database_sha256": SOURCE})


@pytest.mark.parametrize("indexes", [
    {}, [], [SOURCE], {SOURCE: 3}, {SOURCE: True}, {SOURCE: PIN.upper()},
    {"../" + SOURCE: PIN}, {SOURCE: PIN, "x": PIN}, {"2" * 64: PIN},
])
def test_invalid_or_other_edition_manifest_never_selects_a_file(tmp_path, repo, indexes, monkeypatch):
    opener = Mock()
    monkeypatch.setattr(bundle, "open_scaling_index", opener)
    path = tmp_path / "manifest.json"
    content = json.dumps({"format": bundle.BUNDLE_FORMAT, "indexes": indexes}).encode()
    path.write_bytes(content)
    with pytest.raises(ScalingIndexError):
        bundle.open_scaling_bundle(repo, path, hashlib.sha256(content).hexdigest())
    opener.assert_not_called()


@pytest.mark.parametrize("raw", [
    b"\xff", b"{}", b"{" * 80_000, b"[" * 3000, b'{"indexes": 1, "indexes": 2}',
    b'{"format": "unknown", "indexes": {}}', b'{"extra": 1}', b"0", b"1" * 10000,
], ids=["encoding", "empty", "oversize", "depth", "duplicate", "unknown", "extra", "scalar", "integer"])
def test_malformed_scaling_manifest_is_refused_even_with_matching_digest(tmp_path, repo, raw):
    path = tmp_path / "manifest.json"
    path.write_bytes(raw)
    with pytest.raises(ScalingIndexError):
        bundle.open_scaling_bundle(repo, path, hashlib.sha256(raw).hexdigest())


@pytest.mark.parametrize("scope", ["public_only", "is_mod_guide"])
def test_non_equipment_repositories_skip_manifest_io(tmp_path, repo, scope):
    setattr(repo, scope, True)
    assert bundle.open_scaling_bundle(repo, tmp_path / "absent", "invalid") is None


@pytest.mark.parametrize("change", ["close", "attach"])
def test_attachment_discards_an_index_if_owner_changed(tmp_path, monkeypatch, change):
    import threading

    repo = SimpleNamespace(_conn_lock=threading.Lock(), _closed=False, _scaling_index=None)
    index, winner = Mock(), Mock()

    def raced(owner, *args):
        assert not owner._conn_lock.locked()
        if change == "close":
            owner._closed = True
        else:
            owner._scaling_index = winner
        return index

    monkeypatch.setattr(detail, "open_scaling_bundle", raced)
    with pytest.raises(RepositoryVersionError):
        detail.DetailReadOnlyRepository.attach_scaling_bundle(repo, tmp_path / "manifest", PIN)
    index.close.assert_called_once_with()
    winner.close.assert_not_called()
    assert repo._scaling_index is (winner if change == "attach" else None)


def test_preparation_requires_independent_new_destination_and_pinned_inputs(tmp_path, monkeypatch):
    tree = tmp_path / "serving"
    tree.mkdir()
    for target in tree, tree / "out", tmp_path:
        with pytest.raises(ValueError, match="separate"):
            build.build_scaling_bundle(tree, target, "player-v5")
    target = tmp_path / "out"
    for spec in ({}, {"baseline": {}}, {"baseline": {}, "one": {"detail": ("x", SOURCE)},
                                         "two": {"detail": ("y", SOURCE)}}):
        monkeypatch.setattr(build, "expectations", lambda _: spec)
        with pytest.raises(ValueError):
            build.build_scaling_bundle(tree, target, "synthetic")
        assert not target.exists()


def test_prepare_cli_reports_pin_but_never_intermediate_paths(tmp_path, capsys, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from scripts import prepare_scaling_indexes as cli

    tree, target = tmp_path / "source", tmp_path / "target"
    args = ["--tree", str(tree), "--output", str(target), "--catalog-version", "player-v5"]
    prepare = Mock(side_effect=OSError(str(tree)))
    monkeypatch.setattr(cli, "build_scaling_bundle", prepare)
    assert cli.main(args) == 1
    messages = capsys.readouterr()
    assert not messages.out and "OSError" in messages.err and str(tree) not in messages.err
    prepare.assert_called_once_with(tree, target, "player-v5")
    prepare.side_effect, prepare.return_value = None, {"manifest_sha256": PIN}
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out) == {"manifest_sha256": PIN}

"""V02: real SQLite owners must be released even when startup or teardown fails."""

from __future__ import annotations

from collections.abc import Iterator
import sqlite3

from fastapi import FastAPI
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.interfaces import datasets, seo_urls
from elden_rag.storage.comparison_store import ComparisonStore
from tests.rag.release.test_wiki_recovery import MOD, ReleaseFixture, _mount, _release


pytestmark = pytest.mark.synthetic_contract


@pytest.fixture(scope="module")
def pack(tmp_path_factory: pytest.TempPathFactory) -> ReleaseFixture:
    return _release(tmp_path_factory.mktemp("shutdown"), "new")


@pytest.fixture
def connections() -> Iterator[dict[str, sqlite3.Connection]]:
    # Retain real handles. A failed test must still release the synthetic files on Windows.
    held: dict[str, sqlite3.Connection] = {}
    try:
        yield held
    finally:
        for db in held.values():
            db.close()


def _capture(app: FastAPI, held: dict[str, sqlite3.Connection]) -> None:
    child = app.state.dataset_apps[MOD]
    for name, state in (("base", app.state), ("child", child.state)):
        held[name + "_search"] = state.search_service.repository._connection
        held[name + "_detail"] = state.detail_projection_service.repository._connection
        held[name + "_catalog"] = state.catalog_service.db
    held["comparison"] = app.state.comparison_store._db
    assert len(set(held.values())) == 7
    for db in held.values():
        assert db.execute("SELECT 1").fetchone()[0] == 1


def _assert_released(held: dict[str, sqlite3.Connection]) -> None:
    assert held
    live = []
    for name, db in held.items():
        try:
            db.execute("SELECT 1")
        except sqlite3.ProgrammingError as exc:
            assert "closed database" in str(exc)
        else:
            live.append(name)
    assert not live, f"SQLite connections still usable after cleanup: {live}"


def _inject_close(monkeypatch: pytest.MonkeyPatch, target: str, held: dict[str, sqlite3.Connection]) -> list[str]:
    # Install before mounting so callbacks registered on entry also receive the fault.
    owner = ComparisonStore if target == "comparison" else CatalogService
    close = owner.close
    calls = []

    def fail_after_close(self):
        db = self._db if target == "comparison" else self.db
        close(self)
        if db is held.get(target):
            calls.append(target)
            raise OSError("synthetic shutdown failure")

    monkeypatch.setattr(owner, "close", fail_after_close)
    return calls


@pytest.mark.parametrize("target", ["comparison", "child_catalog", "base_catalog"])
def test_shutdown_releases_other_owners_after_close_error(pack, connections, monkeypatch, target):
    calls = _inject_close(monkeypatch, target, connections)
    with pytest.raises(OSError, match="synthetic shutdown failure"):
        with _mount(pack) as client:
            assert client.get("/v1/health").status_code == 200
            _capture(client.app, connections)
    assert calls == [target]
    _assert_released(connections)


@pytest.mark.parametrize("stage", ["_bind_indexed_icons", "mounted_catalogs", "install_comparisons"])
def test_interrupted_mount_releases_child_and_comparison(pack, connections, monkeypatch, stage):
    module = seo_urls if stage == "mounted_catalogs" else datasets
    original = getattr(module, stage)
    rollback_fault = stage == "install_comparisons"
    if rollback_fault:
        calls = _inject_close(monkeypatch, "child_catalog", connections)

    def interrupt(app, *args, **kwargs):
        original(app, *args, **kwargs)
        _capture(app, connections)
        raise OSError("synthetic mount failure")

    monkeypatch.setattr(module, stage, interrupt)
    with pytest.raises(OSError, match="synthetic mount failure") as error:
        with _mount(pack):
            pytest.fail("the interrupted application reached serving")
    if rollback_fault:
        assert calls == ["child_catalog"]
        assert isinstance(error.value.__cause__, OSError)
        assert str(error.value.__cause__) == "synthetic shutdown failure"
    _assert_released(connections)

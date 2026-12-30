"""Read the exact overlay files selected by the operator, including literal URI escapes."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3

import pytest

from elden_rag.storage import overlay

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[3] / "scripts"))
    import audit_tht_overlay as audit


pytestmark = pytest.mark.synthetic_contract


def _database(path: Path, mode: str, rows: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE ov_members (entity_id, storage_mode, diff_status, mapping_status, reuse_reason)"
        )
        db.executemany(
            "INSERT INTO ov_members VALUES (?, ?, 'unchanged', 'matched', 'fixture')",
            [(str(index), mode) for index in range(rows)],
        )


@pytest.fixture
def selected(tmp_path: Path) -> Path:
    folder = tmp_path / "审计%20目录" / "detail"
    path = folder / "词条%23 +.sqlite3"
    _database(path, "inherited_full", 2)
    _database(tmp_path / "审计 目录" / "detail" / "词条# +.sqlite3", "tombstone", 1)
    return path


def test_table_inventory_uses_literal_filename(selected: Path) -> None:
    report = audit._sqlite_table_breakdown(selected)
    assert report["rows_by_table"] == {"ov_members": 2}
    assert report["file_bytes"] == selected.stat().st_size


def test_missing_literal_file_does_not_read_decoded_sibling(tmp_path: Path) -> None:
    _database(tmp_path / "side file.sqlite3", "tombstone", 1)
    missing = tmp_path / "side%20file.sqlite3"
    with pytest.raises(sqlite3.OperationalError):
        audit._sqlite_table_breakdown(missing)
    assert not missing.exists()


def test_storage_modes_come_from_the_literal_file(selected: Path) -> None:
    modes, reasons, differences = audit._storage_modes(selected)
    assert modes == {"inherited_full": 2}
    assert reasons == {"inherited_full|fixture": 2}
    assert differences == {"inherited_full|unchanged": 2}


def test_example_reader_is_readonly_and_closes_on_interruption(
    selected: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = selected.parent.parent
    (folder / "rag").mkdir()
    audit.write(folder / "rag/current-manifest.json", {"database_path": "unused.sqlite3"})
    audit.write(folder / "detail/current-manifest.json", {"database_path": selected.name})
    audit.write(folder / "review-manifest.json", {"entities": {}})
    opened = []

    def interrupt(db: sqlite3.Connection) -> None:
        opened.append(db)
        assert Path(db.execute("PRAGMA database_list").fetchone()[2]).samefile(selected)
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            db.execute("DELETE FROM ov_members")
        raise OSError("synthetic interruption")

    monkeypatch.setattr(overlay, "load_overlay_field_defaults", interrupt)
    try:
        with pytest.raises(OSError, match="synthetic interruption"):
            audit._collect_real_examples(folder)
        assert len(opened) == 1
        with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
            opened[0].execute("SELECT 1")
    finally:
        for db in opened:
            db.close()

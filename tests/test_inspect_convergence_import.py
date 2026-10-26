from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from inspect_convergence_import import compare_parameters, parameter_rows, text_rows
import inspect_convergence_import as audit


def test_comparison_expands_independent_defaults_and_preserves_unknown_identity(tmp_path: Path) -> None:
    base = tmp_path / "base.xml"
    mod = tmp_path / "mod.xml"
    base.write_text('<param><fields><field name="attack" defaultValue="0"/></fields>'
                    '<rows><row id="1"/><row id="2"/></rows></param>', encoding="utf-8")
    mod.write_text('<param><fields><field name="attack" defaultValue="5"/></fields>'
                   '<rows><row id="1" attack="0.0"/><row id="2"/><row id="3"/></rows></param>', encoding="utf-8")
    result = compare_parameters(parameter_rows(base), parameter_rows(mod))
    assert result["equal_shared_ids"] == 1
    assert result["changed_samples"] == [{"row_id": "2", "fields": ["attack"]}]
    assert result["only_in_mod_ids"] == ["3"]
    assert result["identity_status"] == "unreviewed"


def test_raw_text_retains_empty_overrides_and_placeholders(tmp_path: Path) -> None:
    path = tmp_path / "text.xml"
    path.write_text('<fmg><entries><text id="1"/><text id="2">[ERROR]</text>'
                    '<text id="3">0</text><text id="4"> 测试 </text></entries></fmg>', encoding="utf-8")
    rows = text_rows(path)
    assert [row["status"] for row in rows] == ["empty", "placeholder", "candidate", "candidate"]
    assert rows[0]["text"] == ""
    assert rows[3]["text"] == " 测试 "


@pytest.mark.parametrize("document,reader", [
    ('<param><rows><row id="1"/><row id="1"/></rows></param>', parameter_rows),
    ('<fmg><entries><text id="1"/><text id="1"/></entries></fmg>', text_rows),
])
def test_duplicate_ids_fail_instead_of_silently_overwriting(tmp_path: Path, document, reader) -> None:
    path = tmp_path / "duplicate.xml"
    path.write_text(document, encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        reader(path)


def test_audit_quarantines_bad_table_and_keeps_other_language_layers(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(audit, "require_ignored", lambda *args: None)
    mod, snapshot, original, output = (tmp_path / name for name in ("mod", "snapshot", "original", "report"))
    mod.mkdir()
    (mod / "version.txt").write_text("3.0.2.0", encoding="utf-8")
    for root in (original, snapshot):
        (root / "regulation-bin").mkdir(parents=True)
        (root / "regulation-bin/_witchy-bnd4.xml").write_text('<bnd4><version>11711000</version></bnd4>', encoding="utf-8")
    (original / "regulation-bin/ItemLotParam_enemy.param.xml").write_text(
        '<param><rows><row id="1"/></rows></param>', encoding="utf-8")
    (snapshot / "regulation-bin/ItemLotParam_enemy.param.xml").write_text(
        '<param><rows><row id="1" value="1"/><row id="1" value="2"/></rows></param>', encoding="utf-8")
    for language in ("zhocn", "engus"):
        for kind in ("item", "menu"):
            source = mod / f"mod/msg/{language}/{kind}_dlc02.msgbnd.dcx"
            copy = snapshot / f"{language}/{kind}_dlc02.msgbnd.dcx"
            source.parent.mkdir(parents=True, exist_ok=True)
            copy.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(b"fixture")
            copy.write_bytes(b"fixture")
            extracted = copy.parent / f"{kind}_dlc02-msgbnd-dcx"
            extracted.mkdir()
            (extracted / "Name_dlc02.fmg.xml").write_text(
                '<fmg><entries><text id="7">test</text></entries></fmg>', encoding="utf-8")
    (mod / "mod/regulation.bin").write_bytes(b"fixture")
    (snapshot / "regulation.bin").write_bytes(b"fixture")
    result = audit.inspect(mod, snapshot, original, output)
    assert result["import_ready"] is False
    assert result["text_rows"] == 4
    assert all(table["layer"] == "dlc02" for table in result["text_tables"])
    assert result["parameter_comparison_candidates"]["ItemLotParam_enemy"]["status"] == "ambiguous_source"
    assert len(result["source_errors"]) == 1
    with pytest.raises(FileExistsError):
        audit.inspect(mod, snapshot, original, output)
    assert (mod / "mod/regulation.bin").read_bytes() == b"fixture"

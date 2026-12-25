"""Regression checks for THT's sparse, typed parameter table reader."""

from pathlib import Path
from xml.etree.ElementTree import ParseError

import pytest

from elden_rag.ingest.tht_diff import _load_param_optional


def test_sparse_params_keep_column_types_duplicate_exclusion_and_input_order(tmp_path: Path) -> None:
    source = tmp_path / "Equip.param.xml"
    source.write_text(
        """<param>
        <rows>
            <row id="z" name="not a parameter" speed="2" power="9.7" flags="[1|2]"/>
            <row id="duplicate" power="1"/>
            <row id="a" unknown="abc"><rows><row id="ignore"/></rows></row>
        </rows>
        <metadata><rows><row id="ignore"/></rows></metadata>
        <fields>
            <field name="speed" type="f32" defaultValue="1.5"/>
            <field name="power" type="u16" defaultValue="0"/>
        </fields>
        <rows><row id="duplicate"/><row id="duplicate"/><row id="b"/></rows>
        </param>""",
        encoding="utf8",
    )
    table = _load_param_optional(tmp_path, "Equip")
    assert table is not None
    assert list(table.rows) == ["z", "a", "b"]
    assert table.rows["z"].explicit == {"speed": 2.0, "power": 9, "flags": (1, 2)}
    assert type(table.rows["z"].get("speed")) is float
    assert table.rows["a"].values == {"speed": 1.5, "power": 0, "unknown": "abc"}
    assert table.rows["b"].defaults is table.defaults
    source.unlink()
    assert _load_param_optional(tmp_path, "Equip") is None


def test_incomplete_parameter_table_fails_and_releases_source(tmp_path: Path) -> None:
    source = tmp_path / "Broken.param.xml"
    source.write_text('<param><rows><row id="1"/></rows>', encoding="utf8")
    with pytest.raises(ParseError):
        _load_param_optional(tmp_path, "Broken")
    source.unlink()

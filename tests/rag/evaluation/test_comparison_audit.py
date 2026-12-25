from __future__ import annotations

from hashlib import sha256
from zipfile import ZipFile

import pytest

from elden_rag.evaluation.comparison_audit import audit_npc_candidate
from elden_rag.ingest.npc_table import read_npc_rows


def _table(rows):
    return (
        '<param><filename>NpcParam.param</filename><type>NPC_PARAM_ST</type>'
        '<fields><field name="nameId" defaultValue="-1"/></fields><rows>'
        + rows + '</rows></param>'
    ).encode()


def test_read_archived_table_without_extracting_other_inputs(tmp_path):
    table = _table('<row id="5" nameId="10"/><row id="6" nameId="10"/><row id="7"/>')
    archive = tmp_path / "source.zip"
    with ZipFile(archive, "w") as z:
        z.writestr("source/decoded/regulation-bin/NpcParam.param.xml", table)
        z.writestr("source/not-an-input", "ignore")
    rows = read_npc_rows(archive, sha256(table).hexdigest())
    assert rows == {"10": frozenset({"5", "6"})}
    assert list(tmp_path.iterdir()) == [archive]
    with pytest.raises(ValueError, match="digest"):
        read_npc_rows(archive, "0" * 64)
    with ZipFile(archive, "a") as z:
        z.writestr("other/decoded/regulation-bin/NpcParam.param.xml", table)
    with pytest.raises(ValueError, match="one"):
        read_npc_rows(archive, sha256(table).hexdigest())


def test_duplicate_parameter_ids_do_not_collapse(tmp_path):
    content = _table('<row id="5" nameId="10"/><row id="5" nameId="20"/>')
    source = tmp_path / "NpcParam.param.xml"
    source.write_bytes(content)
    with pytest.raises(ValueError, match="duplicate"):
        read_npc_rows(source, sha256(content).hexdigest())


@pytest.mark.parametrize("left, right, expected", [
    ([], [], "neither_bound"), ([], ["5"], "missing_base"), (["5"], [], "missing_mod"),
    (["5", "6"], ["5"], "multiple_instances"), (["5"], ["5", "6"], "multiple_instances"),
    (["5"], ["5"], "same_row_candidate"), (["5"], ["6"], "different_row_candidate"),
])
def test_name_ids_scope_instances_independently_and_never_approve_an_identity(left, right, expected):
    source = {"game_id": "Npc:100", "entity_id": "npc-left"}
    mod = {"entity_id": "npc-right", "source_refs": [
        {"source_id": "convergence:NpcName:200:0"},
        *({"source_id": "convergence:NpcParam:" + row} for row in right),
    ]}
    result = audit_npc_candidate(source, mod, {"100": frozenset(left)}, {"200": frozenset(right)})
    assert result["classification"] == expected
    assert result["base_name"] == "100" and result["mod_name"] == "200"
    assert result["status"] == "partial"
    assert not result["approved"]


def test_foreign_or_missing_row_evidence_aborts_the_audit():
    source = {"game_id": "Npc:100"}
    mod = {"source_refs": [{"source_id": "convergence:NpcName:200:0"}]}
    with pytest.raises(ValueError, match="ownership"):
        audit_npc_candidate(source, mod, {}, {"200": frozenset({"6"})})
    mod["source_refs"].append({"source_id": "convergence:NpcName:202:0"})
    with pytest.raises(ValueError, match="name"):
        audit_npc_candidate(source, mod, {}, {})

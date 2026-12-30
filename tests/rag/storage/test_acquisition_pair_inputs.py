"""One local load may share evidence, never a reader's plan or permission."""
from __future__ import annotations

from collections import Counter
from unittest.mock import Mock

import pytest

from elden_rag.storage import acquisition_methods as methods
from elden_rag.storage import acquisition_repairs as repairs
from elden_rag.storage import local_repairs as local
from tests.rag.storage.test_acquisition_repairs import readers


pytestmark = pytest.mark.synthetic_contract


def test_each_reader_keeps_both_pins_and_reads_each_distinct_input_once(readers):
    def seed(db, build):
        # Two different locations can point to the same registered region.
        db.execute("""
            INSERT INTO entities VALUES(?, 'other', 'Blue Hall', 'Blue Hall', 'blue hall',
                                        'location', NULL, NULL, 'verified_by_game_id')
        """, (build,))
        db.execute("""
            INSERT INTO entry_enrichments SELECT build_id,'other',kind,visibility,section_json
            FROM entry_enrichments WHERE entity_id='place'
        """)
        db.execute("UPDATE acquisitions SET location=replace(location,'Rose Hall','Blue Hall') "
                   "WHERE source_record_id='742'")

    rag, detail = readers(seed)
    statements = {reader.build_id: [] for reader in (rag, detail)}
    for reader in (rag, detail):
        reader._ro_conn().set_trace_callback(statements[reader.build_id].append)

    expected = repairs.acquisition_repairs(rag, detail), repairs.acquisition_repairs(detail, rag)
    baseline = {key: set(sql) for key, sql in statements.items()}
    for sql in statements.values():
        sql.clear()
    pair = local.LocalRepairPair(rag, detail)
    plans = pair.for_repository(rag), pair.for_repository(detail)
    assert all(plans) and plans == expected
    assert pair.revision == ".".join(local._revision(plan) for plan in expected)
    for reader, plan in zip((rag, detail), plans, strict=True):
        assert {row["build_id"] for row in plan.by_id.values()} == {reader.build_id}
        counts = Counter(statements[reader.build_id])
        assert set(counts) == baseline[reader.build_id]
        if reader is detail:
            assert sum("json_remove" in sql for sql in counts) == 2
            assert sum("SELECT name_en FROM main.entities" in sql for sql in counts) == 1
        pins = [sql for sql in counts if sql.startswith("PRAGMA") or "main.build_manifest" in sql]
        assert len(pins) == 3 and all(counts[sql] == 2 for sql in pins)
        assert all(count == 1 for sql, count in counts.items() if sql not in pins)


def test_proofs_and_grant_rows_are_local_to_one_pair_but_both_projections_run(readers, monkeypatch):
    def seed(db, build):
        for name in ("a", "b"):
            db.execute("""
                INSERT INTO acquisitions(build_id,acquisition_id,entity_id,local_param_row_id,source_flag_id,
                                         source_refs_json,source_tags_json)
                VALUES(?,?, 'synthetic', '1234','9','[]','[]')
            """, (build, name))

    rag, detail = readers(seed)
    monkeypatch.setattr(methods, "_registered", lambda *_: {methods._LOT_SOURCE, methods._AP_SOURCE, methods._SLOTS})
    proofs = [Mock(return_value=value) for value in (({}, {}), {"1234": ("synthetic", "9", "1", "7", "r", "t")}, {})]
    for name, mock in zip(("verified_chest_groups", "verified_dialogue_slots", "verified_npc_drops"), proofs, strict=True):
        monkeypatch.setattr(methods, name, mock)
    reads, project = Mock(wraps=methods._load), Mock(wraps=methods._project)
    monkeypatch.setattr(methods, "_load", reads)
    monkeypatch.setattr(methods, "_project", project)
    for n in (1, 2):
        pair = local.LocalRepairPair(rag, detail)
        for reader in (rag, detail):
            plan = pair.for_repository(reader)
            assert plan and not plan.method_updates  # Neither synthetic row proves a gift.
        assert [call.args[2]["build_id"] for call in project.call_args_list] == ["rag", "detail"] * n
        assert [mock.call_count for mock in proofs] == [n, n, n]
        assert Counter(call.args[0].build_id for call in reads.call_args_list) == {"rag": n, "detail": n}


@pytest.mark.parametrize("change", ["public", "query_only", "baseline", "file", "revoked"])
def test_a_second_pin_failure_cannot_reuse_the_first_projection(readers, monkeypatch, change):
    rag, detail = readers()
    check, checks = repairs._pair, []

    def validate(left, right):
        if checks:
            if change == "public":
                right.public_only = True
            elif change == "query_only":
                left._ro_conn().execute("PRAGMA query_only=OFF")
            elif change == "baseline":
                right.manifest["rag_baseline"]["database_sha256"] = "stale"
            elif change == "file":
                left.verified_database_identity = (1, 2, 3, 4)
            else:
                right.manifest["revoked"] = True
        checks.append(check(left, right))
        return checks[-1]

    monkeypatch.setattr(repairs, "_pair", validate)
    pair = local.LocalRepairPair(rag, detail)
    assert pair.for_repository(rag) is pair.for_repository(detail) is None
    assert checks == [True, False] and not pair.revision

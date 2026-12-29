"""Private, read-only checks for the two pinned AP collisions and their pickup children."""
from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage import acquisition_omissions as public
from elden_rag.storage import acquisition_repairs as repair
from elden_rag.storage.local_repairs import use_repairs

pytestmark = pytest.mark.private_current
BAD_AP = {"er-ap:7900245:1039530050:er:goods:4660", "er-ap:7773538:2049430500:er:goods:2003310"}
CHILD = "p10-event:pickup:2049430500:2049430501:1:er:goods:10106"
HIDDEN = BAD_AP | {CHILD}
KEPT = {
    "er-ap:7772748:1039530050:er:goods:4660", "p10-event:pickup:1039530050:1039530051:1:er:goods:4670",
    "er-ap:7771862:20010480:er:goods:2003310",
    "p10-event:chest:1039530050:1039530050:1:er:goods:4660",
    "p10-event:chest:1039530050:1039530051:1:er:goods:4670",
    "p10-event:chest:2049430500:2049430500:1:er:goods:2003310",
    "p10-event:chest:2049430500:2049430501:1:er:goods:10106",
}
FILTERS = {"acquisition_id", "entity_id", "region", "acquisition_type", "local_param_row_id",
           "source_flag_id", "source_record_id"}


@pytest.fixture(scope="module")
def readers():
    raw = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not raw:
        pytest.skip("requires local vanilla release pair")
    with (ReadOnlyRepository.open_current(Path(raw) / "rag") as rag,
          DetailReadOnlyRepository.open_current(Path(raw) / "detail") as detail):
        assert repair._pair(rag, detail)
        yield rag, detail


def test_private_and_public_exclusions_are_id_bound_and_reversible(readers, monkeypatch):
    rag, detail = readers
    private = repair._withdrawn_pickups(rag, detail, filters_only=False)
    assert set(private) == HIDDEN
    assert private[CHILD] == ("er:goods:10106", "")
    assert repair._withdrawn_pickups(detail, rag, filters_only=False) == private
    observed = set()

    def narrow(action, table, column, *_):
        if action == sqlite3.SQLITE_READ and table == "acquisitions":
            observed.add(column)
            if column not in FILTERS | {"build_id"}:
                return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    for repo in readers:
        repo._ro_conn().set_authorizer(narrow)
    try:
        mask = public.public_filter_omissions(rag, detail)
        assert mask is not None
        assert observed == FILTERS | {"build_id"}
        assert mask.excluded & mask.withheld_pickups.keys() == HIDDEN
        assert {k: mask.withheld_pickups[k] for k in HIDDEN} == private
        assert not (mask.by_id or mask.method_updates or mask.replacements or mask._originals)
        with monkeypatch.context() as patch:
            patch.setattr(repair, "_PICKUP_FILTERS", "0" * 64)
            fallback = public.public_filter_omissions(rag, detail)
            assert fallback and fallback.excluded == mask.excluded - HIDDEN
            assert fallback.withheld_pickups.keys() == mask.withheld_pickups.keys() - HIDDEN
    finally:
        for repo in readers:
            repo._ro_conn().set_authorizer(None)

    for repo in readers:
        original = repo.get_evidence_many(HIDDEN | KEPT)
        assert original.keys() == HIDDEN | KEPT
        parent = original[CHILD]["source_record_id"]
        assert parent in BAD_AP and original[parent]["source_record_id"] == "7773538"
        assert original[CHILD]["location"] == original[CHILD.replace("pickup", "chest")]["location"]
        with use_repairs((repo, mask)):
            assert repo.get_evidence_many(HIDDEN | KEPT) == {k: original[k] for k in KEPT}
            assert all(repo.get_evidence(k) is None for k in HIDDEN)
            by_member = repo.acquisitions_for_entities({v["entity_id"] for v in original.values()})
            ids = {r["acquisition_id"] for group in by_member.values() for r in group}
            assert KEPT <= ids and not HIDDEN & ids
        assert repo.get_evidence_many(HIDDEN | KEPT) == original


def _changed(reader, change):
    def execute(sql, args):
        rows = [dict(row) for row in reader._ro_conn().execute(sql, args)]
        change(rows)
        return rows

    return SimpleNamespace(build_id=reader.build_id, _ro_conn=lambda: SimpleNamespace(execute=execute))


@pytest.mark.parametrize("field", [*sorted(FILTERS), "source_refs_json", "location", "verification_status"])
def test_one_sided_or_identical_drift_preserves_original_sources(readers, field):
    rag, detail = readers

    def change(rows):
        child, = (r for r in rows if r["acquisition_id"] == CHILD)
        child[field] = "unreviewed"

    for narrow in (False, True) if field in FILTERS else (False,):
        for a, b in ((rag, _changed(detail, change)), (_changed(rag, change), _changed(detail, change))):
            assert not repair._withdrawn_pickups(a, b, filters_only=narrow)


@pytest.mark.parametrize("change", [
    lambda rows: rows.pop(),
    lambda rows: rows.append(rows[0].copy()),
    lambda rows: rows[0].update(source_record_id="7900245"),
    lambda rows: rows[0].update(entity_id="er:goods:4670"),
])
def test_missing_duplicate_or_reused_control_cannot_authorize_exclusion(readers, change):
    rag, detail = readers
    for narrow in (False, True):
        assert not repair._withdrawn_pickups(rag, _changed(detail, change), filters_only=narrow)


def test_wrong_version_or_reader_is_not_patched(readers):
    rag, detail = readers
    altered = SimpleNamespace(**{key: getattr(detail, key) for key in (
        "build_id", "database_path", "_closed", "public_only", "is_mod_guide",
        "_overlay_mode", "_ro_conn", "verified_database_identity",
    )}, manifest=deepcopy(detail.manifest))
    altered.manifest["options"]["detail_game_version"] = "different"
    for pair in ((rag, altered), (rag, rag), (detail, detail)):
        assert repair.acquisition_repairs(*pair) is None
        assert public.public_filter_omissions(*pair) is None


def test_equal_product_headers_are_not_a_withdrawal_key(readers):
    # Each pair has its own unrelated flag and its own source. No arithmetic on row IDs.
    other_pairs = {
        "er-ap:7773433:2047450010:er:goods:2001400": "p10-event:pickup:2047450010:2047450011:1:er:goods:10106",
        "er-ap:7774548:2047470050:er:goods:2001210": "p10-event:pickup:2047470050:2047470051:1:er:goods:10106",
        "er-ap:7773585:2050430040:er:goods:1130": "p10-event:pickup:2050430040:2050430041:1:er:goods:10106",
    }
    protected = set(other_pairs) | set(other_pairs.values())
    mask = public.public_filter_omissions(*readers)
    assert mask and protected.isdisjoint(mask.excluded | mask.withheld_pickups.keys())
    for repo in readers:
        baseline = repo.get_evidence_many(protected)
        assert baseline.keys() == protected
        parent = repo.get_evidence(repo.get_evidence(CHILD)["source_record_id"])
        title = parent["location"].partition(" :: ")[2].partition(" - ")[0]
        assert title
        for ap, event in other_pairs.items():
            assert baseline[ap]["location"].partition(" :: ")[2].partition(" - ")[0] == title
            assert baseline[ap]["source_flag_id"] != parent["source_flag_id"]
            assert baseline[event]["source_record_id"] == ap
            assert not baseline[event]["region"] and not baseline[event]["location"]
        with use_repairs((repo, mask)):
            assert repo.get_evidence_many(protected) == baseline

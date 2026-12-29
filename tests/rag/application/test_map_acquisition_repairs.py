"""Map corrections are scoped to a local read and carry no positional approval."""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
from dataclasses import replace
import os
from pathlib import Path

import pytest

from elden_rag.application import map_routes
from elden_rag.application.catalog import CatalogService
from elden_rag.application.map_points import PointIndex
from elden_rag.application.map_routes import MapQuery, MapReader
from elden_rag.retrieval.pagination import CursorError
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.acquisition_repairs import AcquisitionRepairs, acquisition_repairs
from tests.rag.storage.test_acquisition_quarantine import HIDDEN as WITHDRAWN_PICKUPS
from elden_rag.storage.local_repairs import use_repairs
from elden_rag.storage.map_graces import GraceEvidence
from tests.rag.interfaces.test_map_points import _bundle, _load, atlas
from tests.rag.interfaces.test_map_routes import ENEMY, ITEM, OTHER, VARIANT, _source, mounted
from tests.rag.storage.merchant_cases import MISPLACED_SHOPS


def _read(reader, catalog, *, limit=50, cursor=None, places=False, graces=False, permitted=True, **filters):
    return reader.read(
        catalog, catalog.repository, dataset_id="eldenring", permitted=permitted, query=MapQuery(**filters),
        places=places, graces=graces, limit=limit, cursor=cursor,
    )


def _repair(row, key, member, **fields):
    old = row["acquisition_id"]
    new = dict(row, acquisition_id=key, entity_id=member, acquisition_type="boss_reward", **fields)
    return AcquisitionRepairs({old: new}, frozenset({old}), {key: new}, {member: (new,)}, {old: deepcopy(row)})


@pytest.mark.synthetic_contract
def test_one_reader_separates_unbound_nested_and_unrelated_repair_scopes(mounted):
    client, _, rows = mounted
    catalog = client.app.state.catalog_service
    repo, reader = catalog.repository, MapReader()
    rows[0]["source_entity_id"] = ENEMY
    original = deepcopy(rows)
    first = _repair(rows[0], "fixed-a", OTHER, source_entity_id=None, location="West gate")
    second = _repair(rows[0], "fixed-b", VARIANT, source_entity_id=None, location="East gate")

    def providers():
        return {r.acquisition_id for r in reader.by_provider(catalog, repo, entity_id=ENEMY)}

    def selected(*routes):
        ids = frozenset(route.route_id for route in routes)
        return reader.select(catalog, repo, query=MapQuery(), route_ids=ids)

    before = _read(reader, catalog)
    old, = _read(reader, catalog, acquisition_id="row-1").items
    cursor = _read(reader, catalog, limit=1).next_cursor
    assert cursor and providers() == {"row-1", "row-2"}
    with use_repairs((object(), first)):
        assert _read(reader, catalog) == before
    with use_repairs((repo, first)):
        assert providers() == {"row-2"}
        assert _read(reader, catalog, permitted=False).availability == "no_data"
        assert not _read(reader, catalog, acquisition_id="row-1").items
        assert not _read(reader, catalog, route_id=old.route_id).items
        fixed, = _read(reader, catalog, location="West gate", method="boss_reward").items
        assert (fixed.acquisition_id, fixed.entity_id, fixed.member_id) == ("fixed-a", OTHER, OTHER)
        assert fixed.scope == "dlc" and fixed.route_id != old.route_id
        assert _read(reader, catalog, entity_id=OTHER, method="boss_reward").items == (fixed,)
        assert not _read(reader, catalog, entity_id=ITEM, method="boss_reward").items
        assert _read(reader, catalog).total == before.total
        with pytest.raises(CursorError):
            _read(reader, catalog, limit=1, cursor=cursor)
        repaired_cursor = _read(reader, catalog, limit=1).next_cursor
        assert repaired_cursor
        with use_repairs((repo, second)):
            assert not selected(old, fixed)
            assert not _read(reader, catalog, acquisition_id="fixed-a").items
            variant, = _read(reader, catalog, location="East gate", method="boss_reward").items
            assert (variant.acquisition_id, variant.member_id, variant.entity_id) == ("fixed-b", VARIANT, ITEM)
            assert variant.scope == "base"
            assert _read(reader, catalog, entity_id=VARIANT, method="boss_reward").items == (variant,)
            with pytest.raises(CursorError):
                _read(reader, catalog, limit=1, cursor=repaired_cursor)
        assert selected(old, fixed, variant) == (fixed,)
        assert _read(reader, catalog, route_id=fixed.route_id).items == (fixed,)
        assert _read(reader, catalog, limit=1, cursor=repaired_cursor).items
    assert selected(old, fixed, variant) == (old,)
    assert _read(reader, catalog) == before
    assert rows == original and providers() == {"row-1", "row-2"}
    with pytest.raises(CursorError):
        _read(reader, catalog, limit=1, cursor=repaired_cursor)


@pytest.mark.synthetic_contract
def test_same_id_withdrawal_invalidates_cached_routes_and_cursor(mounted):
    client, _, rows = mounted
    catalog = client.app.state.catalog_service
    repo, reader = catalog.repository, MapReader()
    original = _repair(rows[0], "fixed", OTHER)
    revoked = _repair(rows[0], "fixed", OTHER, source_refs=[_source(withdrawn=True)])
    mismatched = _repair(dict(rows[0], entity_id=VARIANT), "fixed", OTHER)
    with use_repairs((repo, original)):
        first = _read(reader, catalog, limit=1)
        assert first.next_cursor and _read(reader, catalog, acquisition_id="fixed").total == 1
        with use_repairs((repo, revoked)):
            with pytest.raises(CursorError):
                _read(reader, catalog, limit=1, cursor=first.next_cursor)
            assert not _read(reader, catalog, acquisition_id="fixed").items
        assert _read(reader, catalog, acquisition_id="fixed").total == 1
        with use_repairs((repo, mismatched)):
            assert not _read(reader, catalog, acquisition_id="fixed").items
            assert not _read(reader, catalog, acquisition_id="row-1").items
        assert _read(reader, catalog, limit=1) == first


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("reason", ["withdrawn", "wrong_member", "hidden", "wrong_build"])
def test_bad_replacement_cannot_resurrect_excluded_or_unrelated_rows(mounted, reason):
    client, _, rows = mounted
    catalog = client.app.state.catalog_service
    repo, reader = catalog.repository, MapReader()
    repo.excluded_acquisition_ids = frozenset({"row-3"})
    fields = {
        "withdrawn": {"source_refs": [_source(withdrawn=True)]},
        "wrong_build": {"build_id": "stale"},
    }.get(reason, {})
    plan = _repair(rows[0], "fixed", "er:weapon:999" if reason == "hidden" else OTHER, **fields)
    if reason == "wrong_member":
        rows[0]["entity_id"] = VARIANT
    with use_repairs((repo, plan)):
        assert {row.acquisition_id for row in _read(reader, catalog).items if row.acquisition_id} == {
            "row-2", "row-4", "row-5",
        }


@pytest.mark.synthetic_contract
def test_reassignment_cannot_inherit_an_old_point_or_a_measured_grace(atlas, monkeypatch):
    reader, catalog, repo = MapReader(), atlas.state.catalog_service, atlas.repo
    atlas.rows[0]["location"] = atlas.rows[-1]["location"] = "距赐福“高塔”约 13 米（直线位置参考）"
    plan = _repair(atlas.rows[0], "fixed", ITEM)

    def references(_repo, candidates, _visible):
        evidence = GraceEvidence(None, "高塔", "Tower", "recorded_location", (13,))
        return {row["acquisition_id"]: (evidence,) for row in candidates}

    monkeypatch.setattr(map_routes, "grace_evidence", references)
    points = _load(*_bundle())
    index = PointIndex(points, catalog, repo, reader)

    def markers():
        return {item.acquisition_id for sheet in index.read(MapQuery()).sheets for item in sheet.source.markers}

    assert markers() == {"a", "b", "c"}
    assert _read(reader, catalog, graces=True).route_total == 2
    with use_repairs((repo, plan)):
        assert markers() == {"b", "c"}
        assert index.read(MapQuery(acquisition_id="fixed")).availability == "empty"
        with pytest.raises(ValueError, match="missing or ambiguous acquisition"):
            PointIndex(points, catalog, repo, reader)
        route, = _read(reader, catalog, acquisition_id="fixed").items
        assert route.precision == "text" and not route.grace_refs and route.place_id is None
        assert _read(reader, catalog, graces=True).route_total == 1
        assert not _read(reader, catalog, graces=True, acquisition_id="fixed").items
        assert not _read(reader, catalog, places=True, acquisition_id="fixed").items
    assert markers() == {"a", "b", "c"}
    assert _read(reader, catalog, graces=True).route_total == 2


_SLOTS = (
    (7773802, 10821, "weapon:32050000", 10820, "weapon:3150000"),
    (7773810, 20104, "protector:570300", 20100, "weapon:3060000"),
    (7773799, 10733, "protector:520300", 10730, "protector:520000"),
    (7900124, 10733, "protector:520300", 10731, "protector:520100"),
    (7900125, 10733, "protector:520300", 10732, "protector:520200"),
    (7770691, 20701, "accessory:7000", 20700, "weapon:14510000"),
    (7770657, 10101, "weapon:10080000", 10100, "weapon:3190000"),
    (7773785, 10064, "protector:590300", 10060, "weapon:11110000"),
    (7900114, 10064, "protector:590300", 10061, "protector:590000"),
    (7900115, 10064, "protector:590300", 10062, "protector:590100"),
)
_INDEPENDENT = {
    *(f"er-ap:{key}:20104:er:protector:570300" for key in (7900129, 7900130, 7900131, 7900132)),
    "er-ap:7900128:10821:er:weapon:32050000", "er-ap:7900126:10733:er:protector:520300",
    "er-ap:7900143:20701:er:accessory:7000", "er-ap:7900118:10101:er:weapon:10080000",
    "er-ap:7900116:10064:er:protector:590300", "er-ap:7900117:10064:er:protector:590300",
}


@pytest.mark.private_current
def test_current_reward_slots_are_bidirectional_and_preserve_independent_awards():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    with (
        ReadOnlyRepository.open_current(Path(root) / "rag") as rag,
        DetailReadOnlyRepository.open_current(Path(root) / "detail") as repo,
        closing(CatalogService(repo)) as catalog,
    ):
        plan = acquisition_repairs(repo, rag)
        assert plan is not None
        expected = {
            f"er-ap:{record}:{old_lot}:er:{old_member}": f"er-ap:{record}:{lot}:er:{member}"
            for record, old_lot, old_member, lot, member in _SLOTS
        }
        assert {key: row["acquisition_id"] for key, row in plan.replacements.items()} == expected
        assert plan.excluded == expected.keys() | MISPLACED_SHOPS | WITHDRAWN_PICKUPS
        assert plan.by_id.keys() == set(expected.values())
        assert {row["source_record_id"] for row in plan.by_id.values() if row["location"]} == {
            "7773802", "7770691", "7773785", "7900114", "7900115",
        }
        reader = MapReader()

        def awards(**filters):
            page = _read(reader, catalog, method="boss_reward", limit=1000, **filters)
            assert page.next_cursor is None and page.marker_status == "no_verified_positions"
            assert len({row.acquisition_id for row in page.items}) == page.total
            return {row.acquisition_id: row for row in page.items}

        before = awards()
        assert (len(before), len({row.entity_id for row in before.values()})) == (283, 197)
        assert plan.excluded & before.keys() == expected.keys() and not plan.by_id.keys() & before.keys()
        sword = "er:weapon:3060000"
        place, = _read(reader, catalog, entity_id=sword).items
        assert (place.source_kind, place.region, place.acquisition_id) == ("place_link", "Capital Outskirts", None)
        assert place.place_id and place.method == "unknown"
        pickups = _read(reader, catalog, entity_id="er:protector:570300", method="pickup").items
        assert {row.acquisition_id for row in pickups} == {
            f"er-ap:{key}:12030303:er:protector:570300" for key in (7771274, 7900182, 7900183, 7900184)
        }
        old_routes = frozenset(before[key].route_id for key in expected)
        # Isolate the reward reassignment. The label audit compares every route with wording on and off.
        with use_repairs((repo, replace(plan, location_labels={}))):
            after = awards()
            assert (len(after), len({row.entity_id for row in after.values()})) == (283, 207)
            reward = after[f"er-ap:7773810:20100:{sword}"]
            assert (reward.region, reward.precision, reward.location) == ("Altus", "region", None)
            routes = _read(reader, catalog, entity_id=sword).items
            assert len(routes) == 2 and place in routes and reward in routes
            assert _read(reader, catalog, entity_id="er:protector:570300", method="pickup").items == pickups
            assert after.keys() == (before.keys() - plan.excluded) | plan.by_id.keys()
            assert all(after[key] == before[key] for key in before.keys() - plan.excluded)
            assert not reader.select(catalog, repo, query=MapQuery(), route_ids=old_routes)
            for old_id, record in plan.replacements.items():
                key, member = record["acquisition_id"], record["entity_id"]
                row = after[key]
                assert row.member_id == member and row.entity_id == catalog.article_for_member(member)
                assert row.source_kind == "acquisition" and row.evidence_scope == "member"
                assert row.region and row.region == before[old_id].region
                assert row.region_status == "derived" and row.source_entity_id is None
                assert row.precision == ("text" if record["location"] else "region")
                assert row.location == record["location"] and row.place_id is None and not row.grace_refs
                assert not _read(reader, catalog, acquisition_id=old_id).items
                assert _read(reader, catalog, acquisition_id=key).items == (row,)
                assert key in awards(entity_id=member)
                assert key in awards(region=record["region"])
                if record["location"]:
                    assert key in awards(location=record["location"])
                assert key not in awards(entity_id=before[old_id].member_id)
            for key in _INDEPENDENT:
                assert awards(entity_id=before[key].member_id)[key] == before[key]
        assert awards() == before
        assert _read(reader, catalog, entity_id=sword).items == (place,)

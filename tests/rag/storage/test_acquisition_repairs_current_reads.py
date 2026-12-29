"""Check reviewed vanilla reward bindings and pickup exclusions on both live read models."""
from __future__ import annotations

from contextlib import closing
import os
from pathlib import Path
from typing import Any

import pytest

from elden_rag.application.acquisition_search import RouteMatches
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.search_service import SearchService
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.route_query import RouteQuery
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.local_repairs import LocalRepairPair, active_repairs, use_repairs
from tests.rag.storage.merchant_cases import MISPLACED_SHOPS
from tests.rag.storage.test_acquisition_quarantine import HIDDEN as WITHDRAWN_PICKUPS, KEPT as PICKUP_CONTROLS


pytestmark = pytest.mark.private_current

# Each original clue must agree with this exact, independently stored P10 lot and slot.
_AWARDS = {
    "er-ap:7773802:10821:er:weapon:32050000": "p10-boss-reward:10820:1:er:weapon:3150000",
    "er-ap:7773810:20104:er:protector:570300": "p10-boss-reward:20100:1:er:weapon:3060000",
    "er-ap:7770657:10101:er:weapon:10080000": "p10-boss-reward:10100:1:er:weapon:3190000",
    "er-ap:7770691:20701:er:accessory:7000": "p10-boss-reward:20700:1:er:weapon:14510000",
    "er-ap:7773799:10733:er:protector:520300": "p10-boss-reward:10730:1:er:protector:520000",
    "er-ap:7900124:10733:er:protector:520300": "p10-event:boss_reward:10730:10731:1:er:protector:520100",
    "er-ap:7900125:10733:er:protector:520300": "p10-event:boss_reward:10730:10732:1:er:protector:520200",
    "er-ap:7773785:10064:er:protector:590300": "p10-boss-reward:10060:1:er:weapon:11110000",
    "er-ap:7900114:10064:er:protector:590300": "p10-event:boss_reward:10060:10061:1:er:protector:590000",
    "er-ap:7900115:10064:er:protector:590300": "p10-event:boss_reward:10060:10062:1:er:protector:590100",
}
_RETAINED = {
    *(f"er-ap:{key}:20104:er:protector:570300" for key in (7900129, 7900130, 7900131, 7900132)),
    "er-ap:7900128:10821:er:weapon:32050000",
    "er-ap:7900118:10101:er:weapon:10080000",
    "er-ap:7900143:20701:er:accessory:7000",
    "er-ap:7900126:10733:er:protector:520300",
    "er-ap:7900117:10064:er:protector:590300",
}
_PICKUPS = {f"er-ap:{key}:12030303:er:protector:570300" for key in (7771274, 7900182, 7900183, 7900184)}
_SWORD = "er:weapon:3060000"
_FALSE_EXCHANGE = f"p10-shop:9000004:{_SWORD}"
# This neighbouring clue is outside the approved set. Its ownership remains unresolved.
_UNREVIEWED = "er-ap:7900116:10064:er:protector:590300"
_WITH_LOCATION = {"7773802", "7770691", "7773785", "7900114", "7900115"}
_PICKUP_FLAGS = {
    "1039530050": "1039537050", "1039530051": "1039537050",
    "2049430500": "2049437500", "2049430501": "2049437500",
    "20010480": "20017480",
}
_Rows = dict[str, dict[str, Any]]


def _raw(repo: ReadOnlyRepository, members: set[str]) -> tuple[_Rows, _Rows]:
    rewards, pickups = {}, {}
    for row in repo.iter_acquisitions():
        if row["entity_id"] in members:
            rewards[row["acquisition_id"]] = row
        if (lot := row["local_param_row_id"]) in _PICKUP_FLAGS:
            assert row["source_flag_id"] == _PICKUP_FLAGS[lot]
            assert row["acquisition_id"] not in pickups
            pickups[row["acquisition_id"]] = row
    return rewards, pickups


def _check_pickups(repo: ReadOnlyRepository, raw: _Rows, *, repaired: bool) -> None:
    assert raw.keys() == WITHDRAWN_PICKUPS | PICKUP_CONTROLS
    # A child follows its recorded AP parent. A chest on the same slot has its own source.
    for parent, child in (
        ("er-ap:7772748:1039530050:er:goods:4660", "p10-event:pickup:1039530050:1039530051:1:er:goods:4670"),
        ("er-ap:7773538:2049430500:er:goods:2003310", "p10-event:pickup:2049430500:2049430501:1:er:goods:10106"),
    ):
        assert raw[child]["source_record_id"] == parent
        lot, member = raw[parent]["local_param_row_id"], raw[parent]["entity_id"]
        chest_origin = raw[f"p10-event:chest:{lot}:{lot}:1:{member}"]["source_record_id"]
        assert chest_origin != parent and chest_origin.endswith(":" + lot)
        assert raw[child.replace("pickup", "chest")]["source_record_id"] == chest_origin
    for key, row in raw.items():
        assert row["build_id"] == repo.build_id
        assert row["acquisition_type"] == ("chest" if key.startswith("p10-event:chest:") else "pickup")
        if key.startswith("er-ap:"):
            assert key == f"er-ap:{row['source_record_id']}:{row['local_param_row_id']}:{row['entity_id']}"
        else:
            assert key.endswith(f":{row['local_param_row_id']}:1:{row['entity_id']}")
    if repaired:
        plan = active_repairs(repo)
        assert plan is not None and plan.withheld_pickups == {
            key: (raw[key]["entity_id"], raw[key]["region"] or "") for key in WITHDRAWN_PICKUPS
        }
    visible = PICKUP_CONTROLS if repaired else raw.keys()
    batch = repo.get_evidence_many(sorted(raw))
    assert batch.keys() == visible
    for key in raw:
        assert repo.get_evidence(key) == batch.get(key)
        if key in visible:
            assert batch[key] == {"evidence_type": "acquisition", **raw[key]}
    grouped = repo.acquisitions_for_entities({row["entity_id"] for row in raw.values()})
    observed = [(member, row["acquisition_id"]) for member, rows in grouped.items()
                for row in rows if row["acquisition_id"] in raw]
    assert sorted(observed) == sorted((raw[key]["entity_id"], key) for key in visible)


def _corrected(repo: ReadOnlyRepository, raw: _Rows) -> _Rows:
    plan = active_repairs(repo)
    assert plan is not None and plan.excluded == _AWARDS.keys() | MISPLACED_SHOPS | WITHDRAWN_PICKUPS
    assert not raw.keys() & MISPLACED_SHOPS
    assert plan.replacements.keys() == _AWARDS.keys()
    assert len(plan.by_id) == len(plan.by_entity) == 10
    visible = raw.copy()
    for old_id, award_id in _AWARDS.items():
        old, award = visible.pop(old_id), raw[award_id]
        member, lot = award["entity_id"], award["local_param_row_id"]
        assert award_id.endswith(f":{lot}:1:{member}")
        assert old["source_flag_id"] == award["source_flag_id"]
        assert old["acquisition_type"] == award["acquisition_type"] == "boss_reward"
        record = old["source_record_id"]
        assert old_id == f"er-ap:{record}:{old['local_param_row_id']}:{old['entity_id']}"
        new_id = f"er-ap:{record}:{lot}:{member}"
        assert new_id not in raw
        location = old["location"].partition(" - ")[2] if record in _WITH_LOCATION else None
        replacement = plan.replacements[old_id]
        assert replacement["region"] and bool(replacement["location"]) == (record in _WITH_LOCATION)
        assert replacement == {
            **old, "acquisition_id": new_id, "entity_id": member, "local_param_row_id": lot,
            "location": location,
            "source_tags": [*old["source_tags"], f"ItemLotParam_map:{lot}:1"],
        }
        assert plan.by_id[new_id] == replacement
        assert plan.by_entity[member] == (replacement,)
        visible[new_id] = replacement
    return visible


def _check_reads(repo: ReadOnlyRepository, expected: _Rows, keys: set[str]) -> None:
    assert _FALSE_EXCHANGE in keys and _FALSE_EXCHANGE not in expected
    assert _FALSE_EXCHANGE in repo.excluded_acquisition_ids
    members = {r["entity_id"] for r in expected.values()}
    grouped = repo.acquisitions_for_entities(sorted(members))
    assert grouped.keys() == members
    for member in members:
        rows = tuple(expected[k] for k in sorted(expected) if expected[k]["entity_id"] == member)
        assert grouped[member] == rows
        assert repo.acquisitions_for_entities([member]) == {member: rows}
    batch = repo.get_evidence_many(sorted(keys))
    assert batch.keys() == expected.keys()
    for key in keys:
        one = repo.get_evidence(key)
        assert one == batch.get(key)
        if key in expected:
            assert one == {"evidence_type": "acquisition", **expected[key]}
            assert one["build_id"] == repo.build_id
        else:
            assert one is None


def _check_details(reader: EntryDetailService, expected: _Rows) -> None:
    for member in {r["entity_id"] for r in expected.values()}:
        article = reader.get_detail(member)
        assert article.entry.entity_id == member
        section, = (section for section in article.sections if section.kind == "acquisition")
        # P10 slots with no confirmed area stay available as evidence only.
        keys = sorted(k for k, row in expected.items() if row["entity_id"] == member and k.startswith("er-ap:"))
        if member == _SWORD and not keys:
            assert section.availability == "partial"
            clue, = section.data.records
            assert (clue.acquisition_type, clue.acquisition_id, clue.region) == ("unknown", None, None)
            assert "Auriza Hero's Grave" in clue.location and "亚雷萨英雄墓地" in clue.location_zh
            assert clue.source_entity_id is None and clue.requirements is None
            continue
        assert section.availability == ("available" if keys else "no_data")
        records = section.data.records if section.data else ()
        assert sorted(r.acquisition_id for r in records) == keys
        for record in records:
            row = expected[record.acquisition_id]
            method = "pickup" if record.acquisition_id in _PICKUPS else "boss_reward"
            assert record.acquisition_type == row["acquisition_type"] == method
            assert record.region == row["region"] and bool(record.location) == bool(row["location"])
            if member == _SWORD:
                assert (record.region, record.region_zh) == ("Altus", "亚坛高原")
                assert record.location is record.location_zh is record.source_entity_id is None


def _check_regional_search(channel: StructuredRetriever, expected: _Rows) -> None:
    members = frozenset(row["entity_id"] for row in expected.values())
    regions = {row["region"] for row in expected.values() if row["region"]}
    queries = [(region, "boss_reward") for region in sorted(regions)]
    queries.append(("Deeproot Depths", "pickup"))
    for region, method in queries:
        request = SearchRequest(
            region, allowed_entity_ids=members,
            filters=StructuredFilters(region=region, acquisition_type=method),
        )
        query = RouteQuery.from_request(request, {})
        assert query is not None
        routes = RouteMatches.find(query, request, channel)
        regional = {
            key: row for key, row in expected.items()
            if row["region"] == region and row["acquisition_type"] == method
        }
        if method == "pickup":
            assert regional.keys() == _PICKUPS
        assert _FALSE_EXCHANGE not in routes.all_acquisitions
        assert {(owner, key) for owner, keys in routes.by_owner.items() for key in keys} == {
            (row["entity_id"], key) for key, row in regional.items()
        }
        # RouteMatches retains at most three complete evidence rows per result.
        assert routes.evidence_rows_by_id == {
            key: {"evidence_type": "acquisition", **regional[key]}
            for keys in routes.by_owner.values() for key in keys[:3]
        }


def test_current_acquisition_reads_bind_only_reviewed_rewards_and_restore_both_repositories():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    with (
        ReadOnlyRepository.open_current(Path(root) / "rag") as repo,
        DetailReadOnlyRepository.open_current(Path(root) / "detail") as detail,
        closing(SearchService(detail, defer_retrieval=True)) as service,
    ):
        service.serving_dataset_id = "eldenring"
        reader = EntryDetailService(service)
        channel = StructuredRetriever(repo)
        pair = LocalRepairPair(repo, detail)
        members = {"er:" + k.rpartition(":er:")[2] for k in (*_RETAINED, *_AWARDS.values())}
        assert len(members) == 16
        raw, pickups = {}, {}
        for db in (repo, detail):
            raw[db], pickups[db] = _raw(db, members)
        assert pickups[detail].keys() == pickups[repo].keys()
        assert all(pickups[detail][k] == dict(row, build_id=detail.build_id) for k, row in pickups[repo].items())
        # The unregistered exchange is preserved only in audit rows, independently of reward corrections.
        baseline = {
            db: {key: row for key, row in rows.items() if key != _FALSE_EXCHANGE} for db, rows in raw.items()
        }
        for db in (repo, detail):
            assert raw[db].keys() == (
                _AWARDS.keys() | set(_AWARDS.values()) | _RETAINED | _PICKUPS | {_UNREVIEWED, _FALSE_EXCHANGE}
            )
            assert raw[db][_FALSE_EXCHANGE]["acquisition_type"] == "remembrance_exchange"
            assert active_repairs(db) is None
            _check_pickups(db, pickups[db], repaired=False)
            _check_reads(db, baseline[db], set(raw[db]))
        _check_details(reader, baseline[detail])
        _check_regional_search(channel, baseline[repo])
        with use_repairs((repo, pair), (detail, pair)):
            visible = {db: _corrected(db, baseline[db]) for db in (repo, detail)}
            assert visible[repo].keys() == visible[detail].keys()
            for db in (repo, detail):
                _check_reads(db, visible[db], raw[db].keys() | visible[db].keys())
                _check_pickups(db, pickups[db], repaired=True)
                assert _raw(db, members) == (raw[db], pickups[db])
            _check_details(reader, visible[detail])
            _check_regional_search(channel, visible[repo])
        for db in (repo, detail):
            assert active_repairs(db) is None
            _check_reads(db, baseline[db], raw[db].keys() | visible[db].keys())
            _check_pickups(db, pickups[db], repaired=False)
            assert _raw(db, members) == (raw[db], pickups[db])
        _check_details(reader, baseline[detail])
        _check_regional_search(channel, baseline[repo])

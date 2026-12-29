"""Only the reviewed AP seller attribution may disappear from a local read."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application.acquisition_search import RouteMatches
from elden_rag.application.catalog import CatalogQuery
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.ingest.player_acquisition import file_hash, read_param, read_tsv, verify_snapshot
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.route_query import RouteQuery
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import acquisition_repairs as repair
from tests.rag.storage.test_acquisition_quarantine import HIDDEN as WITHDRAWN_PICKUPS
from elden_rag.storage import local_repairs
from elden_rag.storage.local_repairs import active_repairs, use_repairs
from tests.rag.interfaces.test_map_routes_current import _get, current_vanilla
from tests.rag.storage.merchant_cases import MISPLACED_SHOPS as _WRONG


_MOUNTAIN = "Mountaintops of the Giants"
_FLAME, _ICE, _KIT = "er:goods:7001", "er:goods:7020", "er:goods:8500"
_HUB = "Roundtable Hold"
_CATHEDRAL = "from Cathedral of Dragon Communion"
_CHURCH = "from Church of Dragon Communion"
_DUAL = {
    "er:goods:7000": ("7770506", "101950", "101980"),
    "er:goods:7060": ("7770517", "101958", "101975"),
    "er:goods:7080": ("7770518", "101959", "101976"),
}
_PENDING = {
    "er:goods:7000": ("7770455", "190000", 900000),
    "er:goods:7010": ("7770457", "190020", 900002),
    "er:goods:7030": ("7770459", "190040", 900004),
}
_UNLOCATED = {
    f"er-ap:{source}:{base + 10 * i}:{member}"
    for member, (source, _, base) in _PENDING.items() for i in range(4)
}
_LOCATED = {
    f"er-ap:{source}:{slot}:{member}": site
    for member, (source, cathedral, church) in _DUAL.items()
    for slot, site in ((cathedral, ("Caelid", _CATHEDRAL)), (church, ("Limgrave", _CHURCH)))
}


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", ["none", "price", "missing", "new_offer", "source", "owner", "no_alternative"])
def test_shops_require_two_complete_reviewed_groups_and_a_remaining_offer(monkeypatch, change):
    member, record = "er:goods:1", "77"
    key = f"er-ap:{record}:20:{member}"
    source = dict(source_id="local_regulation", game_version="1.17.1", license="synthetic",
                  usage_restrictions="local", kind="fact")
    row = dict(acquisition_id=key, acquisition_type="merchant", entity_id=member, region="A", source_refs=[source])
    rows = [row, {**row, "acquisition_id": f"er-ap:78:21:{member}", "region": "B"},
            {**row, "acquisition_id": f"p10-shop:20:{member}", "region": None, "requirements": [{"quantity": 500}]}]
    if change == "no_alternative":
        rows.pop(1)
    left = SimpleNamespace(build_id="left", _ro_conn=lambda: None, rows=rows)
    right = SimpleNamespace(build_id="right", _ro_conn=lambda: None, rows=deepcopy(rows))
    monkeypatch.setattr(repair, "_SHOP_REVIEWS", [(member, record, ("20",), f"21:{member}", repair._digest(rows))])
    monkeypatch.setattr(repair, "_shop_group", lambda repo, *_: repo.rows)
    sources = {repair._REGULATION, repair._LOCATION, repair._SHOPS}
    monkeypatch.setattr(repair, "_registered", lambda db, build:
                        sources - {repair._SHOPS} if change == "source" and build == "right" else sources)
    if change == "price":
        right.rows[-1]["requirements"][0]["quantity"] = 300
    if change == "missing":
        right.rows.pop()
    if change == "new_offer":
        right.rows.append({**row, "acquisition_id": "extra"})
    for first, other in ((left, right), (right, left)):
        names = {} if change == "owner" else {member: "Kit"}
        hidden, regions = repair._misplaced_shops(first, other, names)
        assert hidden == ({key} if change == "none" else set())
        assert regions == ({(member, "A")} if change == "none" else set())


@pytest.mark.private_current
def test_current_merchant_menu_evidence(current_vanilla):
    root = Path("data/sources")
    snapshot = root / "p10-acquisition/archipelago-b8173e6-tables"
    params = root / "eldenring-local-params"
    if not (snapshot / "manifest.json").is_file() or not (params / "regulation.bin").is_file():
        pytest.skip("requires the private shop tables and matching regulation")
    files = ("shop_rows.tsv", "shop_open_ranges.tsv", "merchant_shops.tsv")
    manifest = verify_snapshot(snapshot, required=tuple(f"greenfield/{name}" for name in files))
    rows, ranges, vendors = (read_tsv(snapshot / "greenfield" / name) for name in files)
    source = {r["row_id"]: r for r in rows}
    menu = read_param(params / "regulation-bin/ShopLineupParam.param.xml")
    revision = "sha256:" + file_hash(params / "regulation.bin")
    sellers = defaultdict(set)
    for vendor in vendors:
        sellers[vendor["row_id"]].add((vendor["talk_id"], vendor["npc_name_id"], vendor["map_id"]))

    def openers(slot):
        return {talk for r in ranges if int(r["begin"]) <= int(slot) <= int(r["end"])
                for talk in r["talk_ids"].split(";")}

    repo = current_vanilla.app.state.catalog_service.repository
    groups = repo.acquisitions_for_entities([_FLAME, _ICE, _KIT, "er:goods:8000", "er:goods:920", *(_DUAL | _PENDING)])
    records = [row for group in groups.values() for row in group
               if row["acquisition_id"].startswith("er-ap:") and row["acquisition_type"] == "merchant"]
    for row in records:
        slot = row["local_param_row_id"]
        refs = {ref["source_id"]: ref["revision"] for ref in row["source_refs"]}
        assert refs["local_regulation"] == revision
        assert refs["er_archipelago_locations"] == refs["p10_archipelago_vanilla_tables"] == manifest["revision"]
        assert row["entity_id"] == "er:goods:" + menu[slot]["equipId"]
        assert row["source_flag_id"] == source[slot]["stock_flag"] == menu[slot]["eventFlag_forStock"]
        assert source[slot]["value"] == menu[slot]["value"]
        assert source[slot]["release_flag"] == menu[slot]["eventFlag_forRelease"]
    assert _WRONG <= {row["acquisition_id"] for row in records}
    for key in _WRONG:
        slot = key.split(":")[2]
        if slot == "101879":
            continue
        paired = "100901" if key.endswith(_FLAME) else "100903"
        assert menu[slot]["eventFlag_forStock"] == menu[paired]["eventFlag_forStock"]
        assert not openers(slot) and not sellers[slot]
        assert "t801266000" in openers(paired) and ("801266000", "180116", "m60_51_56") in sellers[paired]
    assert (_UNLOCATED | _LOCATED.keys()) <= {row["acquisition_id"] for row in records}
    for _, flag, base in _PENDING.values():
        slots = {str(base + i * 10) for i in range(4)}
        assert {s for s, item in menu.items() if item["eventFlag_forStock"] == flag} == slots
        assert {menu[s]["costType"] for s in slots} == {"1", "2", "3", "4"}
        assert all(not openers(s) and not sellers[s] and not source[s]["region"] for s in slots)
    for slot in ("101950", "101951", "101953", "101954", "101958", "101959", "101960"):
        assert openers(slot) == {"t601016000"} and sellers[slot] == {("601016000", "160500", "m60_48_36")}
    for slot in ("101975", "101976", "101980"):
        assert openers(slot) == {"t601006000"} and sellers[slot] == {("601006000", "160100", "m60_41_35")}
    for _, cathedral, church in _DUAL.values():
        assert menu[cathedral]["eventFlag_forStock"] == menu[church]["eventFlag_forStock"]
    assert menu["100501"]["eventFlag_forStock"] == menu["101879"]["eventFlag_forStock"]
    assert "t800006000" in openers("100501") and ("800006000", "180000", "m60_42_36") in sellers["100501"]
    assert openers("101879") == {"t600001110"} and sellers["101879"] == {("600001110", "160000", "m11_10")}
    assert menu["101879"]["eventFlag_forRelease"] == "11109775"


@pytest.mark.private_current
def test_current_merchant_reads_keep_bare_evidence_and_independent_menus(current_vanilla):
    state = current_vanilla.app.state
    rag, detail, pair = state.search_service.repository, state.catalog_service.repository, state.repair_pair
    members = frozenset({_FLAME, _ICE, _KIT, "er:goods:8000", "er:goods:920"})
    channel = StructuredRetriever(rag)

    def matches(region):
        request = SearchRequest(region, allowed_entity_ids=members,
                                filters=StructuredFilters(region=region, acquisition_type="merchant"))
        query = RouteQuery.from_request(request, {})
        assert query is not None
        return RouteMatches.find(query, request, channel).by_owner

    def offers(repo):
        return {row["acquisition_id"]: row for group in repo.acquisitions_for_entities(members).values()
                for row in group}

    before = {repo: offers(repo) for repo in (rag, detail)}
    original = matches(_MOUNTAIN)
    assert set(original) == members - {_KIT}
    with use_repairs((rag, pair), (detail, pair)):
        for repo, records in before.items():
            plan = active_repairs(repo)
            assert plan is not None
            assert plan.excluded - plan.replacements.keys() == _WRONG | WITHDRAWN_PICKUPS
            assert plan.removed_merchant_regions == {(_FLAME, _MOUNTAIN), (_ICE, _MOUNTAIN)} | {
                (member, _HUB) for member in _DUAL | _PENDING
            }
            expected = {k: v for k, v in records.items() if k not in _WRONG}
            # Two independent chest lots for the control item share this read context.
            chest_ids = {"er-ap:7772206:31190080:er:goods:8000", "er-ap:7773919:11000980:er:goods:8000"}
            assert plan.method_updates.keys() & records.keys() == chest_ids
            for key in chest_ids:
                revised = plan.method_updates[key]
                assert revised["acquisition_type"] == "chest"
                assert plan.original(revised) == records[key]
                expected[key] = revised
            assert offers(repo) == expected
            assert repo.get_evidence_many(records).keys() == expected.keys()
            for key in _WRONG:
                assert repo.get_evidence(key) is None
                assert "p10-shop:" + key.split(":", 2)[2] in expected
        assert set(matches(_MOUNTAIN)) == {"er:goods:8000", "er:goods:920"}
        assert matches("Limgrave")[_KIT] == (f"er-ap:7770013:100501:{_KIT}",)
        assert matches("Caelid")[_ICE] == (f"er-ap:7770507:101951:{_ICE}",)
        assert matches("Caelid")[_FLAME] == (f"er-ap:7770510:101954:{_FLAME}",)
    assert matches(_MOUNTAIN) == original
    assert all(offers(repo) == records for repo, records in before.items())


@pytest.mark.private_current
def test_current_map_and_detail_drop_only_the_wrong_sellers(current_vanilla):
    client = current_vanilla
    state = client.app.state
    catalog = state.catalog_service

    def merchants():
        rows = state.map_reader._candidates(catalog, catalog.repository, {})
        return {r.acquisition_id: r for r in rows if r.method == "merchant"}

    original = merchants()
    with use_repairs((catalog.repository, state.repair_pair)):
        visible = merchants()
        assert visible.keys() == original.keys() - _WRONG
        direct = {k for k, v in original.items() if v.location in (_CATHEDRAL, "from Grand Altar of Dragon Communion")}
        assert len(direct) == 13 and not direct.intersection(_LOCATED)
        for key in direct:
            old = original[key]
            assert old.location_zh is None
            label = "从龙飨大教堂处获得" if old.location == _CATHEDRAL else "从龙飨大祭坛处获得"
            assert visible[key] == old.model_copy(update={"location_zh": label})
        labels = active_repairs(catalog.repository).location_labels
        translated = labels.keys() & visible.keys()
        if labels:
            assert {int(k.split(":")[1]) for k in translated} == {7770486, *range(7770223, 7770235)}
        for key in translated:
            old = original[key]
            assert old.location_zh is None
            suffix = "（区域待确认）" if old.region_status == "unconfirmed" else ""
            assert visible[key] == old.model_copy(update={"location_zh": labels[key][1] + suffix})
        assert {k for k in visible if visible[k] != original[k]} == _UNLOCATED | _LOCATED.keys() | direct | translated
        for key in _UNLOCATED | _LOCATED.keys():
            row = visible[key]
            assert row.route_id == original[key].route_id
            assert row.place_id is row.source_entity_id is row.has_conditions is None and not row.grace_refs
            if key in _LOCATED:
                assert (row.region, row.location) == _LOCATED[key]
                assert row.location_zh == ("从龙飨大教堂处获得" if row.region == "Caelid" else "从龙飨教堂处获得")
                assert (row.precision, row.region_status) == ("text", "derived")
            else:
                assert row.region is row.region_zh is row.location is row.location_zh is None
                assert (row.precision, row.region_status) == ("unknown", "missing")
    assert _get(client, "routes", method="merchant")["total"] == len(original) - 9
    for key in _WRONG:
        assert not _get(client, "routes", acquisition_id=key)["total"]
        assert not _get(client, "routes", route_id=original[key].route_id)["total"]
    for member in (_FLAME, _ICE, _KIT, "er:goods:2007000"):
        response = client.get(f"/v1/entries/{member}/detail", params={"include": "acquisition"})
        assert response.status_code == 200
        section, = (s for s in response.json()["sections"] if s["kind"] == "acquisition")
        records = {r["acquisition_id"]: r for r in section["data"]["records"]}
        assert all("unconfirmed_merchant" not in row for row in records.values())
        routes = _get(client, "routes", entity_id=member)
        assert records.keys() == {r["acquisition_id"] for r in routes["items"]}
        assert not records.keys() & _WRONG
        if member == _KIT:
            assert records[f"er-ap:7770013:100501:{_KIT}"]["requirements"][0]["quantity"] == 300
            bare = records[f"p10-shop:101879:{_KIT}"]
            assert bare["requirements"][0]["quantity"] == 500 and not bare["location"] and not bare["region"]
        else:
            route, = routes["items"]
            altar = member == "er:goods:2007000"
            assert (route["region"], route["location"]) == (
                ("Jagged Peak", "from Grand Altar of Dragon Communion") if altar else ("Caelid", _CATHEDRAL)
            )
            assert records[route["acquisition_id"]]["location_zh"] == route["location_zh"] == (
                "从龙飨大祭坛处获得" if altar else "从龙飨大教堂处获得"
            )

    def totals(location):
        return _get(client, "routes", method="merchant", location=location, group_by="article")["article_route_totals"]

    assert not {_FLAME, _ICE} & totals("from Hermit Merchant").keys()
    assert totals("from Merchant Kalé")[_KIT] == 1
    cathedral = totals(_CATHEDRAL)
    church = totals("Church of Dragon Communion")
    assert cathedral[_FLAME] == cathedral[_ICE] == 1
    for member in _DUAL:
        assert church[member] == cathedral[member] == 1

    marked = set()
    for member in _DUAL | _PENDING:
        params = dict(method="merchant", entity_id=member)
        assert not _get(client, "routes", region=_HUB, **params)["total"]
        for region, place in (("Limgrave", _CHURCH), ("Caelid", _CATHEDRAL)):
            sites = _get(client, "routes", region=region, **params)["items"]
            assert [row["location"] for row in sites] == ([place] if member in _DUAL or region == "Caelid" else [])
        raw = _get(client, "routes", **params)["items"]
        assert _get(client, "routes", offers="distinct", **params)["items"] == raw
        assert {r["acquisition_id"] for r in raw} == {k for k, v in visible.items() if v.member_id == member}
        assert all("unconfirmed_merchant" not in r for r in raw)
        response = client.get(f"/v1/entries/{member}/detail", params={"include": "acquisition"})
        assert response.status_code == 200
        section, = (s for s in response.json()["sections"] if s["kind"] == "acquisition")
        records = {r["acquisition_id"]: r for r in section["data"]["records"]}
        assert records.keys() == {r["acquisition_id"] for r in raw}
        for key, record in records.items():
            if key in _UNLOCATED:
                assert record["unconfirmed_merchant"] is True and record["source_refs"]
                assert not any(record[field] for field in (
                    "region", "region_zh", "location", "location_zh", "source_entity_id",
                    "requirements", "prerequisites", "earliest_stage",
                ))
                marked.add(key)
            else:
                assert "unconfirmed_merchant" not in record
                assert record["location_zh"] == visible[key].location_zh
                if key in _LOCATED:
                    assert (record["region"], record["location"]) == _LOCATED[key]
    assert marked == _UNLOCATED

    for query, expected in (("龙飨大教堂", _CATHEDRAL), ("龙飨教堂", _CHURCH)):
        match, = _get(client, "routes", method="merchant", entity_id="er:goods:7060", q=query)["items"]
        assert match["location"] == expected
    key = "er-ap:7770457:900022:er:goods:7010"
    restored, = _get(client, "routes", route_id=original[key].route_id)["items"]
    assert restored["acquisition_id"] == key and restored["precision"] == "unknown"

    # Equal prices with different release flags are not proof of a single transaction.
    retained = _get(client, "routes", method="merchant", entity_id="er:weapon:2000000", offers="distinct")
    assert {r["acquisition_id"] for r in retained["items"] if r["precision"] == "unknown"} == {
        "p10-shop:600001:er:weapon:2000000", "p10-shop:1600102:er:weapon:2000000",
    }


@pytest.mark.private_current
def test_communion_requires_both_histories_registered_menus_and_geography(current_vanilla, monkeypatch):
    state = current_vanilla.app.state
    rag, detail = state.search_service.repository, state.catalog_service.repository
    names = dict(rag._ro_conn().execute("SELECT entity_id,name_en FROM entities WHERE build_id=?", (rag.build_id,)))

    def changes():
        return repair._communion_updates(rag, detail, detail, names)

    menu = changes()
    updates, removed = menu.updates, menu.removed
    assert len(menu.sellers) == 19
    assert menu.sellers["101960"] == ("er:goods:7010", "290770", "Cathedral of Dragon Communion")
    assert menu.sellers["102350"] == ("er:goods:2007000", "290650", "Grand Altar of Dragon Communion")
    assert updates.keys() == _UNLOCATED | _LOCATED.keys()
    assert removed == {(member, _HUB) for member in _DUAL | _PENDING}
    for key, (old, new) in updates.items():
        assert old["region"] == _HUB and old["verification_status"] == "pending_region"
        if key in _UNLOCATED:
            assert new == {**old, "region": None, "location": None}
        else:
            region, location = _LOCATED[key]
            assert new == {
                **old, "region": region, "location": location, "verification_status": "verified_item_id_with_derived_region",
            }

    history = repair._communion_history

    def incomplete(repo, members):
        rows = history(repo, members)
        return rows[:-1] if repo is detail else rows

    with monkeypatch.context() as patch:
        patch.setattr(repair, "_communion_history", incomplete)
        assert changes() == repair._MenuReview()
    with monkeypatch.context() as patch:
        patch.setattr(repair, "_registered", lambda db, build: {repair._REGULATION, repair._LOCATION, repair._SHOPS})
        assert changes() == repair._MenuReview()
    with monkeypatch.context() as patch:
        patch.setitem(repair._MENU_TABLES, "shop_open_ranges.tsv", "0" * 64)
        assert changes() == repair._MenuReview()
    with monkeypatch.context() as patch:
        patch.delitem(names, "er:npc:160500")
        assert changes() == repair._MenuReview()
    with monkeypatch.context() as patch:
        patch.setattr(repair, "_reference", lambda db, region, name: name if region == "Caelid" else None)
        partial = changes()
        unknown, lost = partial.updates, partial.removed
        assert unknown.keys() == _UNLOCATED
        assert lost == {("er:goods:7010", _HUB), ("er:goods:7030", _HUB)}


@pytest.mark.private_current
def test_communion_updates_propagate_to_evidence_catalog_and_structured_regions(current_vanilla):
    state = current_vanilla.app.state
    catalog, pair = state.catalog_service, state.repair_pair
    rag, detail = state.search_service.repository, catalog.repository
    members = frozenset(_DUAL | _PENDING)
    keys = _UNLOCATED | _LOCATED.keys()
    channel = StructuredRetriever(rag)

    def matches(region):
        request = SearchRequest(region, allowed_entity_ids=members,
                                filters=StructuredFilters(region=region, acquisition_type="merchant"))
        query = RouteQuery.from_request(request, {})
        assert query is not None
        return RouteMatches.find(query, request, channel).by_owner

    def browse(region):
        return catalog.browse(CatalogQuery(regions=[region], acquisition_types=["merchant"]))

    before = {db: db.get_evidence_many(keys) for db in (rag, detail)}
    assert set(matches(_HUB)) == members
    regions = {_HUB: (set(), -5), "Caelid": (members, 3), "Limgrave": (set(_DUAL), 3)}
    counts = {region: browse(region)["total"] for region in regions}
    with use_repairs((rag, pair), (detail, pair)):
        for db in (rag, detail):
            plan = active_repairs(db)
            assert plan.merchant_updates.keys() == keys
            assert not keys.intersection(plan.excluded | plan.by_id.keys() | plan.method_updates.keys())
            records = {r["acquisition_id"]: r for group in db.acquisitions_for_entities(members).values() for r in group}
            batch = db.get_evidence_many(keys)
            for key in keys:
                row = records[key]
                assert row == plan.merchant_updates[key]
                assert batch[key] == db.get_evidence(key) == dict(row, evidence_type="acquisition")
                assert before[db][key] == dict(plan.original(row), evidence_type="acquisition")
                assert row["source_refs"] == before[db][key]["source_refs"] and "unconfirmed_merchant" not in row

        pending = records["er-ap:7770457:900002:er:goods:7010"]
        service = EntryDetailService(SimpleNamespace(repository=detail, serving_dataset_id="eldenring"))
        offer = records["er-ap:7770519:101960:er:goods:7010"]
        assert plan.seller_for_label(offer) == "Cathedral of Dragon Communion"
        for field in ("source_record_id", "source_flag_id", "local_param_row_id", "entity_id", "acquisition_id",
                      "location", "acquisition_type"):
            assert plan.seller_for_label({**offer, field: "wrong"}) is None
        assert service.project_acquisition(pending).unconfirmed_merchant
        assert service.project_acquisition({**pending, "source_flag_id": "0"}) is None
        assert service.project_acquisition(records["p10-shop:900002:er:goods:7010"]) is None
        service.search_service.serving_dataset_id = "another"
        assert service.project_acquisition(pending) is None

        for region, (expected, delta) in regions.items():
            hits = matches(region)
            assert set(hits) == expected and all(len(ids) == 1 for ids in hits.values())
            assert members & catalog.eligible_entity_ids(CatalogQuery(regions=[region])) == expected
            page = browse(region)
            assert page["total"] == counts[region] + delta
            for dimension, value in (("regions", region), ("acquisition_types", "merchant")):
                facet, = (v for v in page["facets"][dimension] if v["value"] == value)
                assert facet["count"] == page["total"]
    assert set(matches(_HUB)) == members
    assert all(browse(region)["total"] == total for region, total in counts.items())
    assert all(db.get_evidence_many(keys) == old for db, old in before.items())


@pytest.mark.private_current
def test_warm_requests_recheck_all_three_shop_inputs(current_vanilla, monkeypatch, tmp_path):
    state = current_vanilla.app.state
    key = "er-ap:7770517:101975:er:goods:7060"
    paths = repair.merchant_inputs()
    stamps = dict(local_repairs._method_inputs())
    assert len(stamps) == 20 and len(paths) == 3 and all(stamps[p] for p in paths)

    def read():
        item, = _get(current_vanilla, "routes", acquisition_id=key)["items"]
        return item["region"]

    assert read() == "Limgrave"
    initial = state.repair_pair
    for path in paths:
        with monkeypatch.context() as patch:
            missing = tuple(tmp_path / p.name if p == path else p for p in paths)
            patch.setattr(repair, "merchant_inputs", lambda: missing)
            assert initial.for_request() is not initial
            if path.name == "merchant_shops.tsv":
                assert read() == _HUB
                fallback = state.repair_pair
                assert fallback.revision and fallback.revision != initial.revision
                plan = fallback.for_repository(fallback.search)
                assert not plan.merchant_updates and not plan.menu_sellers
                assert len(plan.method_updates) == 122 and _WRONG <= plan.excluded
    assert read() == "Limgrave"
    assert state.repair_pair.revision == initial.revision

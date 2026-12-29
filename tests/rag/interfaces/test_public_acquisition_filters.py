"""A shared index must neither revive stale filter claims nor disclose a local correction."""
from __future__ import annotations

from dataclasses import replace
from html import unescape
import re
from urllib.parse import quote, unquote_plus

import pytest

from elden_rag.storage import acquisition_omissions, local_repairs
from elden_rag.storage.local_repairs import active_repairs, repair_revision, use_repairs
from tests.rag.interfaces.test_map_routes_current import current_vanilla
from tests.rag.storage.test_acquisition_quarantine import HIDDEN as WITHDRAWN_PICKUPS


pytestmark = pytest.mark.private_current
_PUBLIC = {"Via": "proxy"}
_HOLD = "Roundtable Hold"
_PEAKS = "Mountaintops of the Giants"


def _catalog(client, headers, **options):
    result = client.post("/v1/catalog", json={"limit": 1, **options}, headers=headers)
    assert result.status_code == 200 and result.headers["cache-control"] == "private, no-store"
    return result.json()


def _search(client, query, **options):
    result = client.post("/v1/search?view=player", json={
        "query": query, "limit": 80, "include_facets": True, "retain_results": True, **options,
    }, headers=_PUBLIC)
    assert result.status_code == 200
    data = result.json()
    cards = [row for group in data["groups"] for row in group["results"]] + data["weak_results"]
    assert not any(row.get("intent_section") == "acquisition" for row in cards)
    assert "source_refs" not in result.text and "er-ap:" not in result.text
    return {row["entity_id"] for row in cards} | set(data.get("ordered_result_ids") or ())


def _counts(data, facet):
    return {option["value"]: option["count"] for option in data["facets"][facet]}


def test_picker_catalog_and_search_agree_without_loading_local_proofs(current_vanilla, monkeypatch):
    client = current_vanilla
    pair = client.app.state.repair_pair

    def no_proofs():
        pytest.fail("public filters consulted local corrections")

    def check_picker(headers, local):
        picker = client.get("/v1/datasets?include_unavailable=true", headers=headers)
        assert picker.status_code == 200 and picker.headers["cache-control"] == "private, no-store"
        vanilla, = (r for r in picker.json()["datasets"] if r["id"] == "eldenring")
        summary = vanilla["catalog_summary"]
        result = _catalog(client, headers)
        for facet in ("regions", "acquisition_types"):
            assert _counts(summary, facet) == _counts(result, facet)
        places = _counts(result, "regions")
        assert (places[_HOLD], places[_PEAKS], places["Caelid"], places["Limgrave"]) == (
            133, 101, 234 if local else 228, 184 if local else 181,
        )
        methods = _counts(result, "acquisition_types")
        assert (methods["pickup"], methods["merchant"]) == (1158, 393)
        shops = _counts(_catalog(client, headers, acquisition_types=["merchant"]), "regions")
        assert (shops[_HOLD], shops[_PEAKS], shops["Caelid"], shops["Limgrave"]) == (
            116, 8, 42 if local else 39, 53 if local else 50,
        )
        assert active_repairs(pair.search) is active_repairs(pair.detail) is None

    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    with monkeypatch.context() as patch:
        patch.setattr(local_repairs, "_method_inputs", no_proofs)
        check_picker(_PUBLIC, False)
        for name, method, region in (
            ("龙焰", "merchant", _HOLD), ("龙爪", "merchant", _HOLD), ("龙咬", "merchant", _HOLD),
            ("熔岩吐息", "merchant", _HOLD), ("腐败吐息", "merchant", _HOLD),
            ("亚基尔的火焰", "merchant", _PEAKS), ("龙冰", "merchant", _PEAKS),
            ("大壶众武护符", "pickup", "Caelid"), ("夜与火之剑", "pickup", "Liurnia"),
            ("咖列的铃珠", "pickup", "Limgrave"),
            ("龙爪", "merchant", "Limgrave"), ("龙爪", "merchant", "Caelid"),
            ("大壶众武护符", "quest_reward", "Caelid"), ("夜与火之剑", "chest", "Liurnia"),
        ):
            filters = {"regions": [region], "acquisition_types": [method]}
            result = _catalog(client, _PUBLIC, query=name, name_only=True, **filters)
            assert result["total"] == 0 and not result["items"]
            assert _counts(result, "regions").get(region, 0) == 0
            assert not _search(client, name, catalog_filters=filters)
        assert not _search(client, "龙爪", require_all_terms=True, catalog_filters={"regions": [_HOLD]})
        assert not _search(client, "圆桌厅堂商人卖的龙爪")
        assert not _search(client, "在利耶尼亚拾取的夜与火之剑")
        assert not _search(client, "在盖利德拾取的大壶众武护符")
        for name, member in (
            ("夜与火之剑", "er:weapon:2140000"), ("大壶众武护符", "er:accessory:1032"),
            ("仕女剑", "er:weapon:67500000"), ("咖列的铃珠", "er:goods:8920"),
        ):
            for method in ("unknown", "pickup"):
                assert member not in _search(client, name, filters={"acquisition_type": method})
        for name, code, region in (
            ("熔岩吐息", 7010, "Caelid"), ("腐败吐息", 7030, "Caelid"),
            ("亚基尔的火焰", 7001, "Caelid"), ("龙冰", 7020, "Caelid"),
            ("工具皮袋", 8500, "Limgrave"),
        ):
            filters = {"regions": [region], "acquisition_types": ["merchant"]}
            assert _catalog(client, _PUBLIC, query=name, name_only=True, **filters)["total"] == 1
            assert _search(client, name, catalog_filters=filters) == {f"er:goods:{code}"}
        for name, code in (("龙焰", 7000), ("龙爪", 7060), ("龙咬", 7080)):
            key = f"er:goods:{code}"
            assert key in _search(client, name)
            assert key in _search(client, name, filters={"acquisition_type": "merchant"})
            assert key not in _search(client, name, filters={"acquisition_type": "merchant", "region": _HOLD})
        old = _search(client, "龙冰", filters={"acquisition_type": "merchant", "region": _PEAKS})
        assert len(old) == 8 and not old.intersection({"er:goods:7001", "er:goods:7020"})
        assert not pair._loaded

    check_picker({}, True)
    check_picker({"Sec-Fetch-Site": "cross-site"}, False)
    check_picker({}, True)
    with monkeypatch.context() as patch:
        patch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "http://127.0.0.1")
        patch.setattr(local_repairs, "_method_inputs", no_proofs)
        check_picker({}, False)


def test_misattributed_pickups_lose_only_the_unsupported_filter_pair(current_vanilla):
    from elden_rag.application.catalog import REGION_ALIASES

    state = current_vanilla.app.state
    pair, catalog = state.repair_pair, state.catalog_service
    bad = "er-ap:7773538:2049430500:er:goods:2003310"
    control = "er-ap:7772748:1039530050:er:goods:4660"
    independent = "er-ap:7771862:20010480:er:goods:2003310"
    sources = pair.detail.get_evidence_many((bad, control, independent))

    def supported(key):
        region = sources[key]["region"]
        scope = REGION_ALIASES.get(region, region)
        article = catalog.article_for_member(sources[key]["entity_id"])
        return article in catalog._acquisition_matches((scope,), ("pickup",))

    assert supported(bad)
    for projection in (pair.public_omissions, pair):
        with use_repairs((pair.detail, projection), (pair.search, projection)):
            assert not supported(bad) and supported(control) and supported(independent)
    assert supported(bad)


def test_public_omissions_cover_exactly_the_superseded_columns(current_vanilla, monkeypatch):
    state = current_vanilla.app.state
    pair = state.repair_pair
    mask = pair.public_omissions
    assert mask and not (mask.replacements or mask.by_entity or mask.by_id or mask.menu_sellers)
    assert not (mask.method_updates or mask.merchant_updates or mask._originals)
    assert mask.excluded & mask.withheld_pickups.keys() == WITHDRAWN_PICKUPS
    assert len(mask.excluded - WITHDRAWN_PICKUPS) == 9 and len(mask.removed_merchant_regions) == 7
    assert len(mask.withheld_pickups.keys() - WITHDRAWN_PICKUPS) == 122
    assert len(mask.withheld_merchant_places) == 18
    for repo in (pair.search, pair.detail):
        local = pair.for_repository(repo)
        assert local and local.excluded - local.replacements.keys() == mask.excluded
        assert local.merchant_updates.keys() == mask.withheld_merchant_places
        assert local.withheld_pickups.keys() == WITHDRAWN_PICKUPS
        assert local.method_updates.keys() == mask.withheld_pickups.keys() - WITHDRAWN_PICKUPS
        assert local.removed_merchant_regions == mask.removed_merchant_regions
        ids = mask.withheld_merchant_places | mask.withheld_pickups.keys() | mask.excluded
        original = repo.get_evidence_many(ids)
        assert original.keys() == ids
        with use_repairs((repo, mask)):
            revision = repair_revision(repo)
            current = repo.get_evidence_many(ids)
            assert current.keys() == ids - mask.excluded
            for key, record in current.items():
                assert repo.get_evidence(key) == record
                if key in mask.withheld_pickups:
                    assert record == dict(original[key], acquisition_type=None)
                else:
                    assert record == dict(original[key], region=None, location=None)
            with use_repairs((repo, replace(mask, removed_merchant_regions=frozenset()))):
                assert repair_revision(repo) != revision
        assert repo.get_evidence_many(ids) == original
    with monkeypatch.context() as patch:
        patch.setattr(acquisition_omissions, "_ROWS", "0" * 64)
        assert acquisition_omissions.public_filter_omissions(pair.search, pair.detail) is None
    with monkeypatch.context() as patch:
        read = acquisition_omissions._filters
        patch.setattr(acquisition_omissions, "_filters", lambda repo: read(repo) if repo is pair.search else [])
        assert acquisition_omissions.public_filter_omissions(pair.search, pair.detail) is None


def test_private_graph_and_recipes_do_not_follow_the_same_links_in_public(current_vanilla):
    client = current_vanilla
    for member, kind in (("er:npc:110600", "relations"), ("er:goods:20680", "crafting")):
        path = "/v1/entries/" + quote(member, safe="") + "/detail"
        link = client.get(path).json()["links"][kind]
        local = client.get(link)
        assert local.status_code == 200 and local.headers["cache-control"] == "private, no-store"
        rows = local.json()["edges" if kind == "relations" else "links"]
        assert rows and ("quote" in local.text if kind == "relations" else "recipe_id" in local.text)
        visible = client.get(path, headers=_PUBLIC).json()["links"]
        assert {k for k, v in visible.items() if v} == {"self"}
        response = client.get(link, headers=_PUBLIC)
        if kind == "relations":
            assert response.status_code == 404
        else:
            assert response.status_code == 200 and response.json()["relationship_state"] == "restricted"
        assert not any(key in response.text for key in ("recipe_id", "unlock_event_flag", "quote", "source_table"))
        assert client.get(link).json() == local.json()


def test_public_navigation_and_bilingual_html_do_not_restore_withdrawn_links(current_vanilla, monkeypatch):
    client = current_vanilla
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.setattr(local_repairs, "_method_inputs", lambda: pytest.fail("unexpected local proof lookup"))
    for member, method, region in (
        ("er:goods:7060", "merchant", None), ("er:goods:7010", "merchant", "Caelid"),
        ("er:goods:7001", "merchant", "Caelid"), ("er:goods:8500", "merchant", "Limgrave"),
        ("er:weapon:2140000", "chest", "Liurnia"), ("er:accessory:1032", "quest_reward", "Caelid"),
    ):
        expected = {("acquisition_types", method)}
        if region:
            expected.add(("regions", region))
        entry = client.get(f"/v1/entries/{member}/detail", headers=_PUBLIC)
        assert entry.status_code == 200
        links = entry.json()["catalog_navigation"]["filters"]
        assert {(r["facet"], r["value"]) for r in links if r["facet"] in ("regions", "acquisition_types")} == expected
        for lang, headers in (("zh", {}), ("en", _PUBLIC)):
            page = client.get("/entries/" + quote(member, safe=""), params={"lang": lang}, headers=headers)
            assert page.status_code == 200
            tags = re.findall(r'(regions|acquisition_types)=([^" <&]+)', unescape(page.text))
            assert {(facet, unquote_plus(value)) for facet, value in tags} == expected
    assert not client.app.state.repair_pair._loaded

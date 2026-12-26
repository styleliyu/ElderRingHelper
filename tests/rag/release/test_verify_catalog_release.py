"""Exercise local release verification without opening a network connection."""
from __future__ import annotations

from base64 import b64decode
from copy import deepcopy
from email.message import Message
from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace
from urllib.parse import unquote

import pytest

from scripts import verify_catalog_release as audit
from tests.rag.application.test_guide_outfits import outfit as outfit_cards
from tests.rag.application.test_guide_smithing import items as smithing_cards
from tests.rag.application.test_merchant_ingredients import sample as merchant_cards

pytestmark = pytest.mark.synthetic_contract
GUIDE = "reforged-guide"
EXTRA = "age-of-night-guide"
BUILD = "p5-test"
# Synthetic two-pixel lossless WebPs with transparent, opaque and empty alpha planes.
ICON = b64decode("UklGRiAAAABXRUJQVlA4TBMAAAAvAQAAEA8wUPM3ePMf8KhARP8DAA==")
OPAQUE = b64decode("UklGRh4AAABXRUJQVlA4TBEAAAAvAQAAAAdQqP4Vr/+BiOh/AAA=")
EMPTY = b64decode("UklGRhoAAABXRUJQVlA4TA0AAAAvAQAAEAcQERGIiP4HAA==")
CHANGED = b64decode("UklGRiAAAABXRUJQVlA4TBMAAAAvAQAAEA8wUPM3ePMX8KhARP8DAA==")


def picture(dataset: str, eid: str) -> dict:
    signature = sha256(eid.encode() + sha256(ICON).digest() * 2).hexdigest()[:16]
    prefix = audit.prefix(dataset) + "/media/entry-images/ei-" + signature
    return {
        "detail": {"url": prefix + "/detail/00001.webp", "width": 2, "height": 1},
        "thumbnail": {"url": prefix + "/thumb/00001.webp", "width": 2, "height": 1},
        "alternatives": [],
    }


class Service:
    def kind(self, index):
        return "item" if index == 0 else "material"

    def __init__(self, key=GUIDE, *, count=2, pictured=False):
        self.key = key
        self.requests = []
        self.rows, self.summaries, self.details = {}, {}, {}
        self.merchant_stock = None
        self.weak, self.absent = set(), set()
        self.bytes = ICON
        self.guide = key.endswith("-guide")
        for index in range(count):
            kind = self.kind(index)
            eid = f"er:{kind}:{key}-part-{index}"
            zh = ["测试成品", "测试原料"][index] if index < 2 else f"材料{index}"
            en = ["Output", "Ingredient"][index] if index < 2 else f"Ingredient{index}"
            entry = dict(entity_id=eid, entity_type=kind, name_zh=zh, name_en=en,
                         subcategory="mod_guide" if self.guide else "goods")
            props = {}
            if pictured and not index:
                props["image"] = picture(key, eid)
            detail = dict(status="found", profile="local-full", build_id=BUILD, entry=entry, **props)
            if self.guide:
                props["mod_item"] = dict(summary_zh="私有中文原文", summary_en="Unpublished text", facts=[])
                detail["mod_item"] = dict(
                    **props["mod_item"], image_url="https://example.org/File:icon.png" if props.get("image") else None,
                    acquisition_types=[] if index else ["crafting"],
                    sources=[{"url": "https://example.org/topic", "revision": "1", "locator": "Section 1"}],
                )
            self.rows[eid] = dict(id=eid, name=zh, name_en=en, type=kind, types=[kind], **deepcopy(props))
            self.details[eid] = detail
            self.summaries[eid] = dict(**entry, **deepcopy(props))
        self.out, self.part = list(self.rows)[:2]
        self.filters = {}
        if self.guide:
            self.filters = {"guide_roles": {"craftable": [self.out], "ingredient": [self.part]},
                            "acquisition_types": {"crafting": [self.out]}}
            for eid, target, direction in ((self.out, self.part, "outgoing"), (self.part, self.out, "incoming")):
                entry = self.details[target]["entry"]
                self.details[eid]["guide_links"] = [dict(
                    entity_id=target, entity_type=entry["entity_type"], direction=direction,
                    name_zh=entry["name_zh"], name_en=entry["name_en"], kind="crafting_ingredient",
                    evidence_id=self.out, evidence_zh="测试成品 ×50 ← 测试原料 ×2",
                    evidence_en="Output ×50 ← Ingredient ×2", qualifier_zh="×2", qualifier_en="×2",
                    recipe=dict(output_quantity=50, ingredient_quantity=2),
                )]
        categories = dict.fromkeys(audit.CATEGORIES, 0)
        categories.update(items=count, all=count)
        self.meta = dict(total=count, illustrated=int(pictured), category_counts=categories,
                         type_counts=dict(item=1, material=count - 1),
                         facets={key: [dict(value=k, count=len(v)) for k, v in groups.items()]
                                 for key, groups in self.filters.items()})
        self.registration = dict(
            id=key, api_prefix=audit.prefix(key), available=True, catalog_summary=self.meta,
            version="v1" if self.guide else None,
            release=dict(game="eldenring", dataset=key, release="v1"),
        )
        if self.guide:
            self.registration.update(scope="excerpt", baseline=None)
            self.registration["mod_collection"] = dict(
                items=count, illustrated=int(pictured), with_facts=0, with_acquisition=1,
            )
        self.registrations = [self.registration]

    def included(self, row, filters):
        if filters.get("types") and row["type"] not in filters["types"]:
            return False
        return all(row["id"] in mapping[filters[field][0]]
                   for field, mapping in self.filters.items() if filters.get(field))

    def __call__(self, key, path, body=None):
        self.requests.append((key, path, body))
        if path == audit.REGISTRY:
            assert key == "eldenring" and body is None
            return {"default": "eldenring", "datasets": self.registrations}
        assert key == self.key
        if path == audit.MERCHANT_STOCK:
            assert key == GUIDE and body is None and self.merchant_stock is not None
            return deepcopy(self.merchant_stock)
        if path == audit.CATALOG:
            assert body["limit"] == 100
            rows = list(self.rows.values())
            if body.get("illustrated"):
                rows = [row for row in rows if row.get("image")]
            if names := body.get("exact_names"):
                probes = set(map(audit.normalized, names))
                rows = [row for row in rows if probes.intersection(map(audit.normalized, audit.name_pair(row)))]
            rows = [row for row in rows if self.included(row, body)]
            start = body["offset"]
            return {**deepcopy(self.meta), "build_id": BUILD, "total": len(rows), "offset": start,
                    "limit": 100, "items": deepcopy(rows[start:start + 100])}
        if path == audit.SUMMARIES:
            assert 0 < len(body["entity_ids"]) <= 100
            return dict(dataset_id=self.key, build_id=BUILD, missing_ids=[],
                        items=[self.summaries[eid] for eid in reversed(body["entity_ids"])])
        if path == audit.SEARCH:
            query = body["query"]
            filters = {**body.get("catalog_filters", {}), "types": body.get("entity_types", [])}
            hits = [{**row, "entity_id": eid} for eid, row in self.rows.items()
                    if query in audit.name_pair(row) and query not in self.absent and self.included(row, filters)]
            return dict(groups=[{"results": [] if query in self.weak else hits}], build_id="p1-test",
                        total=0 if query in self.weak else len(hits),
                        weak_results=hits if query in self.weak else [])
        if path.startswith("/v1/entries/"):
            return self.details[unquote(path.split("/")[-2])]
        assert audit.MEDIA.fullmatch(path)
        return self.bytes

    def check(self, *, deep=False):
        report = audit.verify(self, [self.key], deep)
        assert report["passed"] == report["datasets"][0]["passed"]
        return report["datasets"][0]


class TypedService(Service):
    def kind(self, index):
        return "weapon" if index < 4 else "armor"

    def __init__(self):
        super().__init__(count=5)
        a, b, c, d, e = self.rows
        self.filters = {
            "weapon_types": {"1": [b], "21": [a, c]},
            "armor_slots": {"body": [e]},
            "regions": {"Caelid": [a, b, c], "Limgrave": [a]},
            "acquisition_types": {"chest": [a, c], "merchant": [a, b]},
        }
        self.numbers = {a: 12.5, b: 3, c: 0, e: 6.5}
        self.routes = {("Caelid", "chest"): [a, c], ("Caelid", "merchant"): [b], ("Limgrave", "merchant"): [a]}
        self.coalesce = self.cross_join = self.leak = False
        self.meta.update(
            numeric_fields={"weapon": ["weight"], "armor": ["weight"]},
            type_counts={"weapon": 4, "armor": 1},
            category_counts={**dict.fromkeys(audit.CATEGORIES, 0), "weapons": 4, "armor": 1, "all": 5},
            facets={field: [dict(value=key, count=len(ids)) for key, ids in buckets.items()]
                    for field, buckets in self.filters.items()},
        )
        self.registration["mod_collection"].update(with_stats=4, with_facts=5, with_acquisition=3, with_routes=3)
        for eid, row in self.rows.items():
            detail = self.details[eid]
            detail.pop("guide_links", None)
            card = detail["mod_item"]
            card["acquisition_types"] = [
                method for method, ids in self.filters["acquisition_types"].items() if eid in ids
            ]
            if card["acquisition_types"]:
                detail["mod_routes"] = [dict(region=r, method=m) for (r, m), ids in self.routes.items() if eid in ids]
                proofs = []
                for route in detail["mod_routes"]:
                    region, method = route["region"], route["method"]
                    name = "盖利德" if region == "Caelid" else "宁姆格福"
                    zh = f"在{name}开宝箱。" if method == "chest" else f"在{name}购买。"
                    en = f"Open a chest in {region}." if method == "chest" else f"Buy in {region}."
                    proofs.append(dict(method=method, evidence_zh=zh, evidence_en=en))
                card["acquisition_evidence"] = proofs
                for language in ("zh", "en"):
                    summary = " ".join(proof["evidence_" + language] for proof in proofs)
                    for preview in (card, row["mod_item"], self.summaries[eid]["mod_item"]):
                        preview["summary_" + language] = summary
            if eid in self.numbers:
                detail["mod_stats"] = {"weight": self.numbers[eid]}
            value = str(self.numbers.get(eid, "unknown"))
            facts = [dict(label_zh="重量", label_en="Weight", value_zh=value, value_en=value)]
            if eid in (a, b, c):
                facts.append(dict(label_zh="武器类型", label_en="Type",
                                  value_zh="短剑" if eid == b else "锤", value_en="Dagger" if eid == b else "Hammer"))
            if eid == e:
                facts.append(dict(label_zh="装备部位", label_en="Slot", value_zh="身体", value_en="Chest"))
            card["facts"] = row["mod_item"]["facts"] = self.summaries[eid]["mod_item"]["facts"] = facts

    def included(self, row, filters):
        if not super().included(row, filters):
            return False
        if filters.get("regions") and filters.get("acquisition_types") and not self.cross_join:
            pair = (filters["regions"][0], filters["acquisition_types"][0])
            if row["id"] not in self.routes.get(pair, []):
                return False
        for condition in filters.get("numeric_conditions", []):
            assert condition["field"] == "weight"
            value = self.numbers.get(row["id"], 0 if self.coalesce else None)
            if value is None:
                return False
            if condition["operator"] == "gt" and value <= condition["value"]:
                return False
            if condition["operator"] == "eq" and value != condition["value"]:
                return False
        return True

    def __call__(self, key, path, body=None):
        reply = super().__call__(key, path, body)
        if path == audit.SEARCH and body.get("catalog_filters") and self.leak:
            reply["weak_results"].append({**self.rows[self.out], "entity_id": self.out})
        return reply


def test_deep_guide_numeric_coverage_route_pairs_and_bounded_scoped_probes():
    api = TypedService()
    result = api.check(deep=True)
    assert result["passed"], result
    assert result["with_stats"] == 4 and result["with_weapon_type"] == 3 and result["with_armor_slot"] == 1
    assert result["numeric_coverage"]["weapon"]["weight"] == {
        "known": 3, "missing": 1, "zero": 1, "coverage_pct": 75.0, "min": 0, "max": 12.5,
    }
    assert result["weapon_types"] == {"1": 1, "21": 2} and result["armor_slots"] == {"body": 1}
    assert (result["with_routes"], result["regions"], result["route_pairs"], result["routes"]) == (3, 2, 3, 4)
    assert result["cross_route_exclusions"] == 1
    samples = {item["probe"]: item for item in result["filter_probes"]}
    assert samples["zero"]["expected"] == samples["numeric"]["checked"] == 1
    assert samples["route_exclusion"]["search"] == "excluded"
    assert result["scoped_search"] == {"strong": 3, "weak": 0, "miss": 0, "excluded": 1, "ids_checked": 3}
    assert sum(path.endswith("/detail") for _, path, _ in api.requests) == len(api.rows)
    assert sum(path == audit.SEARCH and "catalog_filters" in body for _, path, body in api.requests) == 4
    assert len([body for _, path, body in api.requests if path == audit.CATALOG and
                {"numeric_conditions", "armor_slots", "weapon_types", "regions"} & body.keys()]) <= 6


@pytest.mark.parametrize("change, expected", [
    ("zero", "catalog.zero.wrong_total"),
    ("cross", "catalog.route_exclusion.wrong_total"),
    ("leak", "search.route_exclusion.out_of_scope_weak"),
    ("missing_as_zero", "traits.numbers_disagree_with_bilingual_facts"),
    ("bool", "traits.invalid_numeric_value"),
    ("fields", "traits.wrong_numeric_fields"),
    ("stats_count", "mod_collection.with_stats"),
    ("category", "weapon_types.wrong_facet_counts"),
    ("slot", "armor_slots.wrong_facet_counts"),
    ("method", "traits.invalid_route"),
    ("duplicate", "traits.duplicate_route"),
    ("lost_route", "traits.routes_disagree_with_bilingual_evidence"),
    ("unproven", "traits.routes_disagree_with_bilingual_evidence"),
])
def test_deep_rejects_numeric_and_scoped_identity_drift(change, expected):
    api = TypedService()
    detail = api.details[api.out]
    if change == "zero":
        api.coalesce = True
    elif change == "cross":
        api.cross_join = True
    elif change == "leak":
        api.leak = True
    elif change == "missing_as_zero":
        api.details[list(api.rows)[3]]["mod_stats"] = {"weight": 0}
    elif change == "bool":
        detail["mod_stats"]["weight"] = True
    elif change == "fields":
        api.meta["numeric_fields"]["weapon"].append("fp_cost")
    elif change == "stats_count":
        api.registration["mod_collection"]["with_stats"] = 5
    elif change in ("category", "slot"):
        key = "weapon_types" if change == "category" else "armor_slots"
        api.meta["facets"][key][0]["count"] += 1
    elif change == "method":
        detail["mod_routes"][0]["method"] = "crafting"
    elif change == "duplicate":
        detail["mod_routes"].append(detail["mod_routes"][0])
    elif change == "lost_route":
        del detail["mod_routes"]
    elif change == "unproven":
        detail["mod_routes"][0]["region"] = "Limgrave"
    assert expected in api.check(deep=True)["errors"]


def test_old_guides_without_numeric_or_route_metadata_need_no_extra_probes():
    api = Service()
    api.meta["numeric_fields"] = {"weapon": []}
    result = api.check(deep=True)
    assert result["passed"] and result["with_stats"] == result["routes"] == 0
    assert result["filter_probes"] == [] and result["numeric_coverage"] == {}


@pytest.mark.parametrize("foreign", [False, True])
def test_query_specific_preview_must_be_a_real_fact_from_the_same_card(foreign):
    api = TypedService()
    eid = api.out
    facts = api.details[eid]["mod_item"]["facts"]
    facts.append(dict(label_zh="备注", label_en="Note", value_zh="补充说明", value_en="More information"))
    match = dict(label_zh="别称", label_en="Alias", value_zh="成品的别称", value_en="Output")
    api.details[eid]["mod_item"]["facts"] = [*facts, match]

    def read(key, path, body):
        reply = api(key, path, body)
        if path == audit.SEARCH and body["query"] == "Output":
            for hit in reply["groups"][0]["results"]:
                hit["mod_item"] = {**hit["mod_item"], "facts": facts[:2],
                                   "matched_fact": {**match, "value_en": "Borrowed"} if foreign else match}
        return reply

    result = audit.verify(read, [GUIDE], True)["datasets"][0]
    assert result["passed"] is not foreign
    assert ("search.wrong_mod_item" in result["errors"]) is foreign


def test_full_paging_summary_batching_collisions_and_illustrated_filter():
    api = Service("eldenring", count=201, pictured=True)
    api.rows[api.part]["name"] = api.rows[api.out]["name"]
    result = api.check()
    assert result["passed"] and result["pages"] == 3
    assert result["summaries"] == 201 and result["filters"] == 3
    assert result["same_name_max"] == 2 and result["illustrated"] == 1
    assert [len(body["entity_ids"]) for _, path, body in api.requests if path == audit.SUMMARIES] == [100, 100, 1]
    assert not any(path.startswith("/media/") or path.endswith("/detail") for _, path, _ in api.requests)


def test_unavailable_and_unregistered_datasets_do_not_hide_healthy_ones():
    api = Service()
    api.registrations.insert(0, dict(id="clever-guide", available=False))
    report = audit.verify(api, [], False)
    by_id = {row["id"]: row for row in report["datasets"]}
    assert not report["passed"] and set(by_id) == set(audit.EXPECTED)
    assert by_id["clever-guide"]["errors"] == {"registration.unavailable": 1}
    assert by_id["eldenring"]["errors"] == {"registration.not_registered": 1}
    assert by_id[GUIDE]["passed"]
    assert api.check()["passed"]


class Registry:
    def __init__(self, *keys):
        self.services = {key: Service(key) for key in keys}
        self.rows = [api.registration for api in self.services.values()]

    def __call__(self, key, path, body):
        if path == audit.REGISTRY:
            assert key == audit.BASE and body is None
            return {"default": audit.BASE, "datasets": self.rows}
        return self.services[key](key, path, body)


def test_release_checks_original_seven_and_discovers_all_registered_guides():
    original = ("eldenring", "convergence", "the-hollow-throne", "reforged-guide",
                "graceborne-guide", "clever-guide", "onimusha-guide")
    assert audit.EXPECTED == original
    baseline = audit.verify(Registry(*original), [], False)
    assert baseline["passed"] and baseline["required_datasets"] == list(original)
    mounted = Registry("another-guide", *reversed(original), EXTRA)
    discovery = audit.verify(mounted, [], False)
    assert discovery["passed"] and discovery["datasets"][:7] == baseline["datasets"]
    assert [row["id"] for row in discovery["datasets"][7:]] == ["another-guide", EXTRA]
    required = audit.verify(mounted, [], False, extra_guides=[EXTRA])
    assert required["passed"] and required["scope"] == "release"
    assert required["required_datasets"] == [*original, EXTRA]
    assert [row["id"] for row in required["datasets"]] == [*original, EXTRA, "another-guide"]
    partial = audit.verify(mounted, [EXTRA], False)
    assert partial["passed"] and partial["scope"] == "selected"
    assert partial["datasets"] == [required["datasets"][7]]


def test_duplicate_registration_cannot_count_as_an_extra_guide():
    mounted = Registry(*audit.EXPECTED, EXTRA)
    mounted.rows.append(dict(mounted.services[EXTRA].registration))
    report = audit.verify(mounted, [], False, extra_guides=[EXTRA])
    assert not report["passed"] and report["error"] == "registry.duplicate_registration"
    assert report["datasets"] == []


@pytest.mark.parametrize("missing", [*audit.EXPECTED, EXTRA])
def test_extra_guide_never_replaces_a_required_release(missing):
    required = [*audit.EXPECTED, EXTRA]
    mounted = Registry(*(key for key in required if key != missing), "another-guide")
    result = audit.verify(mounted, [], False, extra_guides=[EXTRA])
    assert not result["passed"] and len(result["datasets"]) == 9
    failed = {row["id"]: row["errors"] for row in result["datasets"] if not row["passed"]}
    assert failed == {missing: {"registration.not_registered": 1}}


def test_deep_release_accepts_text_only_guides_and_checks_names_without_fetching_media():
    mounted = Registry(*audit.EXPECTED, EXTRA)
    for detail in mounted.services[EXTRA].details.values():
        detail["entry"]["aliases"] = ["Shared alias"]
    report = audit.verify(mounted, [], True, extra_guides=[EXTRA])
    assert report["passed"], report
    row = report["datasets"][-1]
    assert row["id"] == EXTRA and row["cards"] == row["total"] == row["details"] == row["summaries"] == 2
    assert row["aliases"] == 2 and "Shared alias" not in json.dumps(report)
    assert row["illustrated"] == row["unique_icons"] == row["webp_files"] == 0
    assert row["search"] == {"strong": 4, "weak": 0, "miss": 0}
    calls = mounted.services[EXTRA].requests
    assert not any(path.startswith("/media/") for _, path, _ in calls)
    assert any(body.get("illustrated") and body.get("exact_names") for _, path, body in calls
               if path == audit.CATALOG)


@pytest.mark.parametrize("aliases, error", [
    (["Output"], "duplicate_alias"),
    (["测试成品"], "duplicate_alias"),
    (["An Alias", "ａｎ   ALIAS"], "duplicate_alias"),
    ([" "], "invalid_alias"),
    ("not an array", "invalid_aliases"),
])
def test_guide_detail_aliases_cannot_repeat_the_name_or_each_other(aliases, error):
    api = Service(EXTRA)
    api.details[api.out]["entry"]["aliases"] = aliases
    assert "detail." + error in api.check(deep=True)["errors"]


def test_guide_search_cannot_relabel_a_foreign_result_as_its_own_article():
    api = Service(EXTRA)

    def read(key, path, body):
        reply = api(key, path, body)
        if path == audit.SEARCH and body["query"] == "Output":
            hit = reply["groups"][0]["results"][0]
            hit.update(entity_id=api.out.replace(EXTRA, GUIDE), article_entity_id=api.out)
        return reply

    result = audit.verify(read, [EXTRA], True)
    assert result["datasets"][0]["errors"] == {"search.wrong_guide_hit": 1}


@pytest.mark.parametrize("change, expected", [
    ("entity", "catalog.wrong_guide_id"), ("image", "catalog.wrong_image_owner"),
    ("summary", "summary.wrong_bilingual_identity"),
])
def test_foreign_guide_identity_or_image_fails_even_for_equal_local_names(change, expected):
    api = Service(EXTRA)
    if change == "entity":
        api.rows[api.out]["id"] = api.out.replace(EXTRA, GUIDE)
    elif change == "image":
        api.rows[api.out]["image"] = picture(GUIDE, api.out)
    else:
        api.summaries[api.out]["name_en"] = "Output alias"
    assert expected in api.check()["errors"]


@pytest.mark.parametrize("changes, expected", [
    ({"available": False}, "registration.unavailable"),
    ({"scope": "overlay"}, "registration.not_independent_guide"),
    ({"baseline": {"dataset": "eldenring"}}, "registration.not_independent_guide"),
    ({"version": "v0"}, "registration.wrong_edition"),
    ({"api_prefix": "/datasets/age-of-night"}, "registration.wrong_prefix"),
    ({"release": {"game": "eldenring", "dataset": GUIDE, "release": "v1"}}, "registration.wrong_release_owner"),
    ({"mod_collection": {"items": 1, "illustrated": 0, "with_facts": 0}}, "mod_collection.items"),
    ({"mod_collection": {"items": 2, "illustrated": False, "with_facts": 0}}, "mod_collection.illustrated"),
])
def test_extra_guide_requires_an_independent_release_and_recomputed_counts(changes, expected):
    mounted = Registry(*audit.EXPECTED, EXTRA)
    mounted.services[EXTRA].registration.update(changes)
    result = audit.verify(mounted, [], False, extra_guides=[EXTRA])
    assert not result["passed"] and all(row["passed"] for row in result["datasets"][:-1])
    assert result["datasets"][-1]["errors"] == {expected: 1}


@pytest.mark.parametrize("extras", [
    ["age-of-night"], ["Age-of-Night-guide"], ["age--of-night-guide"], ["../x-guide"],
    ["a" * 43 + "-guide"], [audit.BASE], [GUIDE], [EXTRA, EXTRA],
])
def test_invalid_or_duplicate_extra_fails_before_registry_read(extras):
    def unused(*args):
        pytest.fail("Invalid selections must fail before opening the registry")

    result = audit.verify(unused, [], False, extra_guides=extras)
    assert not result["passed"] and result["error"] in {
        "registry.invalid_extra_guide", "registry.duplicate_extra_guide",
    }
    assert not audit.verify(unused, [audit.BASE], False, extra_guides=[EXTRA])["passed"]


def test_cli_requires_all_requested_guides_and_rejects_partial_or_aliased_ids(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    mounted = Registry(*audit.EXPECTED, EXTRA)
    monkeypatch.setattr(audit.Loopback, "__call__", lambda self, *args: mounted(*args))
    args = ["--port", "8765", "--extra-guide", EXTRA]
    assert audit.main(args) == 0
    success = json.loads(capsys.readouterr().out)
    assert success["passed"] and success["required_datasets"] == [*audit.EXPECTED, EXTRA]
    assert audit.main([*args, "--extra-guide", "missing-guide"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["required_datasets"] == [*audit.EXPECTED, EXTRA, "missing-guide"]
    assert report["datasets"][-1]["errors"] == {"registration.not_registered": 1}
    for flag, value in (("--dataset", EXTRA), ("--extra-guide", "age-of-night"), ("--extra-guide", GUIDE)):
        with pytest.raises(SystemExit) as exc:
            audit.main([*args, flag, value])
        assert exc.value.code == 2
    assert len(list((tmp_path / "artifacts/rag").glob("*.json"))) == 2


@pytest.mark.parametrize("change, expected", [
    ("owner", "catalog.wrong_image_owner"),
    ("pair", "catalog.mismatched_image_pair"),
    ("external", "catalog.invalid_payload"),
    ("summary", "summary.wrong_image"),
    ("preview", "summary.wrong_mod_item"),
    ("categories", "catalog.recomputed_category_counts"),
    ("count", "catalog.recomputed_illustrated"),
    ("release", "registration.wrong_release_owner"),
    ("prefix", "registration.wrong_prefix"),
    ("version", "registration.missing_illustrated"),
    ("missing", "mod_collection.items"),
])
def test_reject_drift_without_requesting_untrusted_images(change, expected):
    api = Service(pictured=True)
    image = api.rows[api.out]["image"]
    if change == "owner":
        api.rows[api.out]["image"] = picture("clever-guide", api.out)
    elif change == "pair":
        image["thumbnail"]["url"] = image["thumbnail"]["url"].replace("00001", "00002")
    elif change == "external":
        image["detail"]["url"] = "https://example.org/private.jpg"
    elif change in ("summary", "preview"):
        del api.summaries[api.out]["image" if change == "summary" else "mod_item"]
    elif change == "categories":
        api.meta["category_counts"]["items"] -= 1
    elif change == "count":
        api.meta["illustrated"] = 0
    elif change == "release":
        api.registration["release"]["dataset"] = "convergence"
    elif change == "prefix":
        api.registration["api_prefix"] = "//example.org"
    elif change == "version":
        del api.meta["illustrated"]
    elif change == "missing":
        del api.registration["mod_collection"]
    result = api.check()
    assert expected in result["errors"]
    assert not any(path.startswith(("/media/", "http", "//")) for _, path, _ in api.requests)


def test_only_original_overlays_can_reference_base_media():
    icon = picture("eldenring", "er:item:1")
    for key in ("eldenring", "convergence", "the-hollow-throne"):
        assert audit.image_identity(key, icon).startswith("ei-")
    for key in audit.GUIDES:
        with pytest.raises(audit.CheckFailed, match="wrong_image_owner"):
            audit.image_identity(key, icon)


@pytest.mark.parametrize("change, expected", [
    ("short", "catalog.incomplete_page"), ("id", "catalog.duplicate_id"),
    ("stale", "catalog.changed_build"), ("summary_id", "summary.unexpected_or_duplicate_id"),
    ("images", "illustrated.wrong_total"), ("names", "exact_names.unexpected_or_duplicate_id"),
])
def test_detect_pagination_or_filter_corruption(change, expected):
    api = Service(count=101)

    def read(key, path, body):
        reply = api(key, path, body)
        if path == audit.CATALOG and body["offset"]:
            if change == "short":
                reply["items"] = []
            if change == "id":
                reply["items"][0]["id"] = api.out
            if change == "stale":
                reply["build_id"] = "p5-old"
        if path == audit.SUMMARIES and change == "summary_id" and len(reply["items"]) > 1:
            reply["items"][0] = reply["items"][1]
        if path == audit.CATALOG and body.get("illustrated") and change == "images":
            reply["total"] = 1
        if path == audit.CATALOG and body.get("exact_names") and change == "names" and reply["items"]:
            reply["items"][0]["id"] = api.part
        return reply

    report = audit.verify(read, [GUIDE], False)
    assert expected in report["datasets"][0]["errors"]


def test_deep_checks_reciprocal_recipe_roles_weak_search_and_no_private_text():
    api = Service()
    api.weak.add("Output")
    result = api.check(deep=True)
    assert result["passed"] and result["details"] == 2 and result["recipes"] == 1
    assert result["links"] == {"crafting_ingredient": 1}
    assert result["filters"] == 6 and result["with_acquisition"] == 1
    assert result["search"] == {"strong": 3, "weak": 1, "miss": 0}
    report = json.dumps(result, ensure_ascii=False)
    assert all(text not in report for text in ("测试成品", "Unpublished", "example.org", "Output", "私有"))


def _add_card(api, eid, card, topics=(), *, version=None, names=None):
    kind = eid.split(":")[1]
    display_type = "other_npc" if kind == "npc" else kind
    zh, en = names or (f"测试条目{len(api.rows)}", f"Test article {len(api.rows)}")
    entry = dict(entity_id=eid, entity_type=kind, name_zh=zh, name_en=en, subcategory="mod_guide")
    preview = card.preview().model_dump(mode="json")
    if version:
        preview["source_version"] = version
    api.rows[eid] = dict(id=eid, name=zh, name_en=en, type=display_type, types=[display_type], mod_item=preview)
    api.summaries[eid] = dict(**entry, mod_item=deepcopy(preview))
    api.details[eid] = dict(status="found", profile="local-full", build_id=BUILD, entry=entry,
                            mod_item=card.model_dump(mode="json"))
    if "shop_stock" in topics:
        if api.merchant_stock is None:
            api.merchant_stock = dict(dataset_id=api.key, build_id=BUILD, shops=[])
        api.merchant_stock["shops"].append({
            "status": "found", "entry": {k: v for k, v in entry.items() if k != "subcategory"},
            "mod_item": card.model_dump(mode="json", include={"facts", "sources"}),
        })
    api.meta["total"] += 1
    api.meta["category_counts"]["all"] += 1
    for name, kinds in audit.CATEGORIES.items():
        api.meta["category_counts"][name] += display_type in kinds
    counts = api.meta["type_counts"]
    counts[display_type] = counts.get(display_type, 0) + 1
    collection = api.registration["mod_collection"]
    collection["items"] += 1
    collection["with_facts"] += bool(card.facts)
    collection["with_acquisition"] += bool(card.acquisition_types)
    for key, values in (("guide_roles", topics), ("acquisition_types", card.acquisition_types)):
        for value in values:
            api.filters[key].setdefault(value, []).append(eid)
        api.meta["facets"][key] = [{"value": k, "count": len(v)} for k, v in api.filters[key].items()]


def _topic_card(*facts, revision="1"):
    return audit.ModItem.model_validate({
        "summary_zh": "私有摘要", "summary_en": "Private synopsis",
        "facts": [dict(label_zh=z, label_en=e, value_zh=zh, value_en=en) for z, e, zh, en in facts],
        "sources": [{"url": "https://example.org/topic", "revision": revision, "locator": "Section"}],
    })


def _versioned_api():
    api = Service(EXTRA)
    eid = f"er:boss:{EXTRA}-test"
    card = _topic_card(
        ("战场参照", "Encounter reference", "场地描述", "Arena description"),
        ("资料版本", "Source version", "黑夜时代 1.5.0 · 中文名暂译", "The Age of Night 1.5.0 · Unofficial Chinese name"),
        revision="The Age of Night · 1.5.0 · 2026-12-01",
    )
    version = dict(label_zh="资料依据", label_en="Source", value_zh="黑夜时代 1.5.0", value_en="The Age of Night 1.5.0")
    _add_card(api, eid, card, ["encounter_reference"], version=version)
    return api, eid


@pytest.mark.parametrize("change,error", [
    ("none", None), ("summary", "summary.wrong_mod_item"), ("omitted", "detail.wrong_preview"),
    ("source", "detail.wrong_preview"), ("search", "search.wrong_mod_item"),
    ("weak", "search.wrong_mod_item"), ("unrelated", "detail.wrong_preview"),
])
def test_derive_preview_source_version_from_the_actual_bilingual_card(change, error):
    api, eid = _versioned_api()
    if change == "summary":
        del api.summaries[eid]["mod_item"]["source_version"]
    elif change == "omitted":
        for obj in (api.summaries, api.rows):
            del obj[eid]["mod_item"]["source_version"]
    elif change == "source":
        api.details[eid]["mod_item"]["sources"][0]["revision"] = "The Age of Night · 1.0.0 · 2026-12-01"
    elif change == "weak":
        api.weak.add(api.rows[eid]["name"])
    elif change == "unrelated":
        for obj in (api.summaries, api.rows):
            obj[api.out]["mod_item"]["source_version"] = obj[eid]["mod_item"]["source_version"]

    def read(key, path, body):
        reply = api(key, path, body)
        if path == audit.SEARCH and change in ("search", "weak"):
            for hit in reply["weak_results"] if change == "weak" else reply["groups"][0]["results"]:
                if hit["entity_id"] == eid:
                    hit["mod_item"] = {**hit["mod_item"], "source_version": None}
        return reply

    result = audit.verify(read, [EXTRA], True)["datasets"][0]
    if error:
        assert error in result["errors"], result
    else:
        assert result["passed"] and result["with_source_version"] == 1
        assert result["guide_roles"]["encounter_reference"] == 1
        assert "The Age of Night" not in json.dumps(result)


@pytest.mark.parametrize("dataset,kind,facts,roles", [
    ("reforged-guide", "npc", [
        ("商店版本", "Inventory version", "重铸 2.3.4.1 商店清单。", "Reforged 2.3.4.1 shop inventory."),
        ("不限量商品", "Unlimited stock", "石头", "Stone"),
    ], ["shop_stock"]),
    ("onimusha-guide", "weapon", [
        ("攻击力 +5", "Attack +5", "物理 120", "Physical 120"),
        ("原版替换位置", "Replaces in base game", "长剑", "Longsword"),
    ], ["upgrade_attack", "replacement_slot"]),
    ("clever-guide", "weapon", [
        ("操作", "Input", "轻击", "Light attack"), ("切换方式", "Switch", "左手", "Left hand"),
    ], ["controls", "forms"]),
    ("golden-age-guide", "boss", [
        ("战斗提示", "Combat notes", "注意闪避", "Dodge"),
    ], ["combat_tips"]),
])
def test_recompute_all_guide_role_filters_from_fact_pairs(dataset, kind, facts, roles):
    api = Service(dataset)
    eid = f"er:{kind}:{dataset}-extra"
    _add_card(api, eid, _topic_card(*facts), roles)
    result = api.check(deep=True)
    assert result["passed"], result
    assert result["topic_cards"] == 1 and result["topic_assignments"] == len(roles)
    for role in roles:
        assert result["guide_roles"][role] == 1
        assert any(path == audit.CATALOG and body.get("guide_roles") == [role] for _, path, body in api.requests)
    # The advertised count is still right, but the endpoint has swapped in the wrong item.
    api.filters["guide_roles"][roles[0]] = [api.out]
    assert "guide_roles.unexpected_or_duplicate_id" in api.check(deep=True)["errors"]


def test_reject_a_missing_role_even_if_registry_and_catalog_agree():
    api, eid = _versioned_api()
    del api.filters["guide_roles"]["encounter_reference"]
    api.meta["facets"]["guide_roles"].pop()
    assert "guide_roles.wrong_facet_counts" in api.check(deep=True)["errors"]


def _merchant_api():
    api = Service()
    for n in range(2):
        eid = f"er:npc:{GUIDE}-merchant-{n}"
        price = (n + 1) * 150
        card = _topic_card(
            ("商店版本", "Inventory version", "重铸 2.3.4.1 商店清单。", "Reforged 2.3.4.1 shop inventory."),
            ("限量商品 1", "Limited stock 1", f"石头 ×1（单价 {price} 卢恩）", f"Stone ×1 ({price} runes each)"),
            ("不限量商品", "Unlimited stock", "木材", "Timber"),
            ("限量商品 2", "Limited stock 2", "珠子 ×3", "Bead ×3"),
            revision=f"release {n}",
        )
        _add_card(api, eid, card, ["shop_stock"])
    api.merchant_stock["shops"].reverse()
    return api


@pytest.mark.parametrize("search_build", [None, "p1-test"])
def test_stock_uses_one_bound_get_against_existing_details_without_leaking_content(search_build):
    api = _merchant_api()
    if search_build:
        api.merchant_stock["search_build_id"] = search_build
    report = api.check(deep=True)
    assert report["passed"], report
    assert report["merchant_stock"] == {"shops": 2, "facts": 8, "sources": 2}
    assert api.requests.count((GUIDE, audit.MERCHANT_STOCK, None)) == 1
    assert sum(path.endswith("/detail") for _, path, _ in api.requests) == len(api.rows)
    assert not any(text in json.dumps(report, ensure_ascii=False) for text in ("珠子", "Bead", "release 1", "example.org"))


def test_stock_is_only_mandatory_when_deep_review_finds_reforged_stock_cards():
    for api, deep in ((_merchant_api(), False), (Service(), True), (Service(EXTRA), True)):
        report = api.check(deep=deep)
        assert report["passed"] and "merchant_stock" not in report
        assert all(path != audit.MERCHANT_STOCK for _, path, _ in api.requests)
    api = _merchant_api()
    # Registry and catalog agree on an omission. Raw NPC details must still trigger the stock check.
    api.meta["facets"]["guide_roles"].pop()
    report = api.check(deep=True)
    assert "guide_roles.wrong_facet_counts" in report["errors"]
    assert report["merchant_stock"]["shops"] == 2


@pytest.mark.parametrize("change,error", [
    ("dataset", "wrong_dataset"), ("build", "wrong_detail_build"), ("rag_in_detail", "wrong_detail_build"),
    ("search", "wrong_search_build"), ("null_search", "wrong_search_build"), ("extra", "invalid_response"),
    ("not_list", "invalid_shops"), ("missing", "missing_shop"), ("duplicate", "duplicate_shop"),
    ("status", "invalid_shop"), ("shop_field", "invalid_shop"), ("entry_field", "invalid_entry"),
    ("other", "unexpected_shop"), ("foreign", "unexpected_shop"), ("type", "wrong_identity"),
    ("zh", "wrong_identity"), ("en", "wrong_identity"), ("summary", "invalid_card"),
    ("missing_fact", "wrong_facts"), ("price", "wrong_facts"), ("number", "wrong_facts"),
    ("order", "wrong_facts"), ("swap_card", "wrong_facts"), ("revision", "wrong_sources"),
    ("source_locator", "wrong_sources"), ("source_url", "wrong_sources"),
])
def test_stock_rejects_owner_identity_price_number_and_source_drift(change, error):
    api = _merchant_api()
    stock = api.merchant_stock
    row, other = stock["shops"]
    entry, item = row["entry"], row["mod_item"]
    changes = {
        "dataset": lambda: stock.update(dataset_id=EXTRA),
        "build": lambda: stock.update(build_id="p5-other"),
        "rag_in_detail": lambda: stock.update(build_id="p1-test"),
        "search": lambda: stock.update(search_build_id="p1-other"),
        "null_search": lambda: stock.update(search_build_id=None),
        "extra": lambda: stock.update(unrelated=True),
        "not_list": lambda: stock.update(shops={}),
        "missing": lambda: stock["shops"].pop(),
        "duplicate": lambda: stock["shops"].__setitem__(1, deepcopy(row)),
        "status": lambda: row.update(status="missing"),
        "shop_field": lambda: row.update(image={}),
        "entry_field": lambda: entry.update(aliases=["Private"]),
        "other": lambda: entry.update(entity_id=api.out),
        "foreign": lambda: entry.update(entity_id=f"er:npc:{EXTRA}-merchant-1"),
        "type": lambda: entry.update(entity_type="other_npc"),
        "zh": lambda: entry.update(name_zh=other["entry"]["name_zh"]),
        "en": lambda: entry.update(name_en=entry["name_en"].upper()),
        "summary": lambda: item.update(summary_en="Private"),
        "missing_fact": lambda: item["facts"].pop(),
        "price": lambda: item["facts"][1].update(value_en="Stone ×1 (90 runes each)"),
        "number": lambda: item["facts"][-1].update(label_zh="限量商品 1"),
        "order": lambda: item["facts"].reverse(),
        "swap_card": lambda: row.update(mod_item=other["mod_item"]),
        "revision": lambda: item["sources"][0].update(revision="stale"),
        "source_locator": lambda: item["sources"][0].update(locator="Other merchant"),
        "source_url": lambda: item["sources"][0].update(url="https://example.org/other"),
    }
    changes[change]()
    result = api.check(deep=True)
    assert not result["passed"] and "merchant_stock." + error in result["errors"], result


@pytest.mark.parametrize("change,error", [
    ("none", None), ("missing", "smithing.missing_table"), ("unrelated", "smithing.unexpected_table"),
    ("all_missing", "smithing.missing_table"), ("price", "smithing.wrong_table"),
    ("revision", "smithing.wrong_table"), ("stale", "smithing.unverified_source"),
    ("wrong_role", "guide_roles.unexpected_or_duplicate_id"), ("invalid", "smithing.invalid_payload"),
    ("guide_alias", "smithing.wrong_table"),
])
def test_rebuild_all_smithing_prices_from_one_detail_pass(smithing_cards, change, error):
    api = Service()
    table = audit.smithing_guide(GUIDE, smithing_cards)
    assert table is not None
    for eid, card in smithing_cards.items():
        _add_card(api, eid, card, ["smithing_budget"] if eid == audit.SMITHING_GUIDE else [])
        if change != "all_missing":
            api.details[eid]["guide_smithing"] = deepcopy(table)
    first = table["tiers"][0]["entity_id"]
    if change == "missing":
        del api.details[audit.SMITHING_SELLER]["guide_smithing"]
    elif change == "unrelated":
        api.details[api.out]["guide_smithing"] = table
    elif change == "price":
        for eid in smithing_cards:
            api.details[eid]["guide_smithing"]["tiers"][-1]["unit_runes"] += 1
    elif change == "revision":
        api.details[first]["guide_smithing"]["revision"] = "2025-01-02 · r18"
    elif change == "stale":
        api.details[first]["mod_item"]["sources"][0]["revision"] = "2025-01-02 · r18"
    elif change == "wrong_role":
        api.filters["guide_roles"]["smithing_budget"] = [first]
    elif change == "invalid":
        api.details[first]["guide_smithing"]["tiers"][1]["first_level"] += 1
    elif change == "guide_alias":
        api.details[first]["guide_smithing"]["guide_id"] = "er:mechanic:other-guide-test"
    result = api.check(deep=True)
    assert sum(path.endswith("/detail") for _, path, _ in api.requests) == len(api.rows)
    if error:
        assert error in result["errors"], result
    else:
        assert result["passed"], result
        assert result["guide_roles"]["smithing_budget"] == 1
        assert result["topic_cards"] == result["topic_assignments"] == 1
        assert result["smithing"] == {"cards": 21, "tiers": 19, "full_runes": {"regular": 37400, "somber": 32000}}
        assert "Armament_Upgrading" not in json.dumps(result)


@pytest.mark.parametrize("payload,issue", [
    ("detail", "smithing.unexpected_smithing"), ("summary", "summary.unexpected_smithing"),
    ("catalog", "catalog.unexpected_smithing"),
])
def test_foreign_card_or_list_response_cannot_publish_a_budget(payload, issue):
    api = Service(EXTRA)
    {"detail": api.details, "summary": api.summaries, "catalog": api.rows}[payload][api.out]["guide_smithing"] = {}
    assert issue in api.check(deep=payload == "detail")["errors"]


class LinkedCardService(Service):
    def __call__(self, key, path, body=None):
        reply = super().__call__(key, path, body)
        if path == audit.SEARCH:
            for hit in [*reply["groups"][0]["results"], *reply["weak_results"]]:
                card = audit.ModItem.model_validate(self.details[hit["entity_id"]]["mod_item"])
                hit["mod_item"] = card.preview(body["query"]).model_dump(mode="json")
        return reply

    def connect(self, edges):
        for edge in edges:
            a, b = edge.source_id, edge.target_id
            for eid, other, direction in ((a, b, "outgoing"), (b, a, "incoming")):
                entry = self.details[other]["entry"]
                self.details[eid].setdefault("guide_links", []).append(dict(
                    entity_id=other, entity_type=entry["entity_type"], direction=direction, kind=edge.kind,
                    name_zh=entry["name_zh"], name_en=entry["name_en"], evidence_id=edge.evidence_id,
                    evidence_zh=edge.evidence_zh, evidence_en=edge.evidence_en,
                    qualifier_zh=edge.qualifier_zh, qualifier_en=edge.qualifier_en,
                    recipe=edge.recipe.model_dump(mode="json") if edge.recipe else None,
                ))


def _ingredient_api(*, limited=True):
    api = LinkedCardService(GUIDE)
    cards, names, english, links = merchant_cards(limited=limited)
    product, ingredient, shop = links[0].source_id, links[0].target_id, links[1].target_id
    for eid, topic in ((ingredient, "ingredient"), (product, "craftable"), (shop, "shop_stock")):
        _add_card(api, eid, cards[eid], [topic], names=(names[eid], english[eid]))
    api.connect(links)
    api.registration["mod_collection"]["shop_ingredients"] = [ingredient]
    api.merchant_stock["ingredient_offers"] = [
        dict(entity_id=ingredient, name_zh=names[ingredient], name_en=english[ingredient], merchant_id=shop,
             price=150, limit=5 if limited else None, version="3.4", revision="2026-01-01 · r77"),
    ]
    return api


@pytest.mark.parametrize("limited", [True, False])
def test_verified_ingredient_prices_reuse_detail_receipts_and_the_single_stock_get(limited):
    api = _ingredient_api(limited=limited)
    result = api.check(deep=True)
    assert result["passed"], result
    assert result["merchant_stock"]["ingredient_offers"] == 1
    assert api.requests.count((GUIDE, audit.MERCHANT_STOCK, None)) == 1
    assert sum(path.endswith("/detail") for _, path, _ in api.requests) == len(api.rows)
    assert not any(s in json.dumps(result, ensure_ascii=False) for s in ("银羽", "Dawn", "Silver Arrow", "r77"))
    del api.registration["mod_collection"]["shop_ingredients"]
    del api.merchant_stock["ingredient_offers"]
    legacy = api.check(deep=True)
    assert legacy["passed"] and "ingredient_offers" not in legacy["merchant_stock"]


@pytest.mark.parametrize("key", [audit.BASE, "onimusha-guide", GUIDE])
def test_ingredient_ids_require_reforged_with_stock(key):
    api = Service(key)
    api.registration.setdefault("mod_collection", {})["shop_ingredients"] = [api.part]
    assert "merchant_stock.unexpected_ingredients" in api.check(deep=True)["errors"]
    assert all(path != audit.MERCHANT_STOCK for _, path, _ in api.requests)


@pytest.mark.parametrize("cap", [0, False, "", -1])
def test_unlimited_ingredient_stock_requires_explicit_null(cap):
    api = _ingredient_api(limited=False)
    api.merchant_stock["ingredient_offers"][0]["limit"] = cap
    assert "merchant_stock.wrong_ingredient_limit" in api.check(deep=True)["errors"]


@pytest.mark.parametrize("change,error", [
    ("registry_only", "incomplete_ingredients"), ("stock_only", "incomplete_ingredients"),
    ("empty", "invalid_ingredient_ids"), ("ids", "invalid_ingredient_ids"), ("duplicate", "invalid_ingredient_ids"),
    ("other_id", "wrong_ingredient_ids"), ("foreign", "wrong_ingredient_ids"), ("missing", "invalid_ingredient_offers"),
    ("extra", "invalid_ingredient_offers"), ("null", "invalid_ingredient_offers"), ("unknown", "invalid_ingredient_offer"),
    ("absent_limit", "invalid_ingredient_offer"), ("entity", "wrong_ingredient_identity"),
    ("zh", "wrong_ingredient_identity"), ("en", "wrong_ingredient_identity"), ("merchant", "wrong_ingredient_merchant"),
    ("wrong_owner", "wrong_ingredient_merchant"), ("revision", "wrong_ingredient_edition"),
    ("unverified_seller", "wrong_ingredient_merchant"),
    ("version", "wrong_ingredient_edition"), ("unit", "wrong_ingredient_price"), ("free", "wrong_ingredient_price"),
    ("float", "wrong_ingredient_price"), ("text", "wrong_ingredient_price"), ("limit", "wrong_ingredient_limit"),
    ("float_limit", "wrong_ingredient_limit"), ("zero_limit", "wrong_ingredient_limit"),
    ("unlimited", "wrong_ingredient_limit"), ("absent_edge", "wrong_ingredient_ids"),
    ("broken_sale", "wrong_ingredient_ids"), ("stale_material", "wrong_ingredient_ids"),
    ("wrong_acquisition", "wrong_ingredient_ids"), ("stale_recipe", "wrong_ingredient_ids"),
])
def test_ingredient_ids_and_offers_match_the_full_verified_projection(change, error):
    api = _ingredient_api()
    stock, collection = api.merchant_stock, api.registration["mod_collection"]
    offers = stock["ingredient_offers"]
    row = offers[0]
    material = api.details[row["entity_id"]]
    seller = api.details[row["merchant_id"]]
    changes = {
        "registry_only": lambda: stock.pop("ingredient_offers"),
        "stock_only": lambda: collection.pop("shop_ingredients"),
        "empty": lambda: collection.update(shop_ingredients=[]),
        "ids": lambda: collection.update(shop_ingredients=row["entity_id"]),
        "duplicate": lambda: collection["shop_ingredients"].append(row["entity_id"]),
        "other_id": lambda: collection.update(shop_ingredients=[api.part]),
        "foreign": lambda: collection.update(shop_ingredients=[row["entity_id"].replace(GUIDE, EXTRA)]),
        "missing": offers.clear,
        "extra": lambda: offers.append(dict(row)),
        "null": lambda: stock.update(ingredient_offers=None),
        "unknown": lambda: row.update(discount=40),
        "absent_limit": lambda: row.pop("limit"),
        "entity": lambda: row.update(entity_id=api.out),
        "zh": lambda: row.update(name_zh="其他材料"),
        "en": lambda: row.update(name_en=row["name_en"].upper()),
        "merchant": lambda: row.update(merchant_id=api.out),
        "wrong_owner": lambda: row.update(merchant_id=row["merchant_id"].replace(GUIDE, EXTRA)),
        "unverified_seller": lambda: stock["shops"][0]["mod_item"]["sources"][0].update(revision="wrong"),
        "revision": lambda: row.update(revision="2026-01-01 · r78"),
        "version": lambda: row.update(version="3.5"),
        "unit": lambda: row.update(price=row["price"] * row["limit"]),
        "free": lambda: row.update(price=0),
        "float": lambda: row.update(price=150.0),
        "text": lambda: row.update(price="150"),
        "limit": lambda: row.update(limit=2),
        "float_limit": lambda: row.update(limit=5.0),
        "zero_limit": lambda: row.update(limit=0),
        "unlimited": lambda: row.update(limit=None),
        "absent_edge": lambda: material["guide_links"].pop(0),
        "broken_sale": lambda: seller["guide_links"][0].update(evidence_zh="过期"),
        "stale_material": lambda: material["mod_item"]["sources"][-1].update(revision="2026-01-01 · r78"),
        "wrong_acquisition": lambda: material["mod_item"]["acquisition_evidence"][0].update(evidence_zh="过期"),
        "stale_recipe": lambda: api.details[material["guide_links"][0]["entity_id"]]["mod_item"]["facts"][0].update(
            value_en="Silver Arrow ×9 ← Silver Feather ×2"),
    }
    changes[change]()
    result = api.check(deep=True)
    assert "merchant_stock." + error in result["errors"], result


def _outfit_api(*, starter=True):
    api = LinkedCardService("onimusha-guide")
    cards, names, english, links = outfit_cards()
    ids = tuple(cards)
    table = {
        "members": [
            dict(entity_id=eid, name_zh=names[eid], name_en=english[eid], slot=slot, unit_runes=12000)
            for eid, slot in zip(ids, ("chest", "arms", "legs"), strict=True)
        ],
        "starting_class_zh": "驭风" if starter else None, "starting_class_en": "Yūki" if starter else None,
    }
    for eid in reversed(ids):
        card = cards[eid]
        if not starter:
            card = card.model_copy(update={"facts": card.facts[:-1]})
        _add_card(api, eid, card, ["armor_set"], names=(names[eid], english[eid]))
        api.details[eid]["guide_outfit"] = deepcopy(table)
    api.connect(links)
    return api, ids


@pytest.mark.parametrize("starter", [False, True])
def test_outfits_are_verified_once_per_set_and_probed_as_exact_role_members(starter):
    api, ids = _outfit_api(starter=starter)
    report = api.check(deep=True)
    assert report["passed"], report
    assert report["outfits"] == {"sets": 1, "cards": 3, "starting_sets": int(starter), "full_runes": 36000}
    assert report["topic_cards"] == report["topic_assignments"] == report["guide_roles"]["armor_set"] == len(ids)
    assert sum(path.endswith("/detail") for _, path, _ in api.requests) == len(api.rows)
    assert any(path == audit.CATALOG and body.get("guide_roles") == ["armor_set"] for _, path, body in api.requests)
    assert not any(s in json.dumps(report, ensure_ascii=False) for s in ("薄雾", "Mist", "Yūki", "eronimusha"))


@pytest.mark.parametrize("change,error", [
    ("one", "missing_outfit"), ("all", "missing_outfit"), ("invalid", "invalid_payload"),
    ("repeat", "invalid_payload"), ("order", "invalid_payload"), ("wrong_slot", "invalid_payload"),
    ("negative", "invalid_payload"), ("bool", "invalid_payload"), ("numeric_string", "invalid_payload"),
    ("type", "unexpected_outfit"), ("foreign", "wrong_identity"), ("orphan", "wrong_identity"),
    ("zh", "wrong_identity"), ("en", "wrong_identity"), ("price", "wrong_price"),
    ("sibling_price", "wrong_outfit"), ("all_prices", "wrong_price"), ("swapped", "wrong_slot"),
    ("one_class", "invalid_payload"), ("starter", "wrong_starting_class"), ("hidden_class", "wrong_outfit"),
    ("disagreement", "inconsistent_members"), ("shop_only", "unverified_source"),
    ("revision", "unverified_source"), ("version", "unverified_source"), ("broken_edge", "unverified_source"),
    ("bad_quote", "unverified_source"), ("extra_member_field", "invalid_payload"),
])
def test_outfits_reject_incomplete_triangles_wrong_prices_and_unbound_identities(change, error):
    api, (chest, arms, legs) = _outfit_api()
    tables = [api.details[e]["guide_outfit"] for e in (chest, arms, legs)]
    table = tables[0]
    pieces = table["members"]
    first = pieces[0]
    item = api.details[arms]["mod_item"]
    if change == "one":
        del api.details[legs]["guide_outfit"]
    elif change == "all":
        for eid in (chest, arms, legs):
            del api.details[eid]["guide_outfit"]
    elif change == "all_prices":
        for other in tables:
            for member in other["members"]:
                member["unit_runes"] += 1
    elif change == "broken_edge":
        for eid, other in ((arms, legs), (legs, arms)):
            api.details[eid]["guide_links"] = [e for e in api.details[eid]["guide_links"] if e["entity_id"] != other]
    elif change == "bad_quote":
        for eid, other in ((arms, legs), (legs, arms)):
            next(e for e in api.details[eid]["guide_links"] if e["entity_id"] == other)["evidence_en"] = "Mist Armor"
    elif change == "swapped":
        pieces[0], pieces[1] = pieces[1], pieces[0]
        pieces[0]["slot"], pieces[1]["slot"] = "chest", "arms"
    else:
        changes = {
            "invalid": lambda: pieces.pop(),
            "repeat": lambda: pieces[-1].update(entity_id=arms),
            "order": lambda: pieces.reverse(),
            "wrong_slot": lambda: first.update(slot="head"),
            "negative": lambda: first.update(unit_runes=-1),
            "bool": lambda: first.update(unit_runes=True),
            "numeric_string": lambda: first.update(unit_runes="12000"),
            "type": lambda: api.details[api.out].update(guide_outfit=table),
            "foreign": lambda: first.update(entity_id=chest.replace(api.key, EXTRA)),
            "orphan": lambda: first.update(entity_id=chest + "-other"),
            "zh": lambda: first.update(name_zh="别的装备"),
            "en": lambda: first.update(name_en=first["name_en"].lower()),
            "price": lambda: first.update(unit_runes=36000),
            "sibling_price": lambda: pieces[-1].update(unit_runes=11000),
            "one_class": lambda: table.update(starting_class_zh=None),
            "starter": lambda: table.update(starting_class_en="Yuki"),
            "hidden_class": lambda: table.update(starting_class_zh=None, starting_class_en=None),
            "disagreement": lambda: tables[-1].update(starting_class_zh=None, starting_class_en=None),
            "shop_only": lambda: item["sources"].pop(),
            "revision": lambda: item["sources"][-1].update(revision="Wiki 42 · 2026-01-01"),
            "version": lambda: item["facts"][3].update(value_en="Onimusha 9 · Wiki reference"),
            "extra_member_field": lambda: first.update(description="not public"),
        }
        changes[change]()
    report = api.check(deep=True)
    assert "outfits." + error in report["errors"], report
    assert not report["passed"]


def test_outfits_rebuild_expected_owners_even_when_every_projection_and_role_is_silently_removed():
    api, ids = _outfit_api()
    for eid in ids:
        del api.details[eid]["guide_outfit"]
    api.meta["facets"]["guide_roles"].pop()
    api.filters["guide_roles"]["armor_set"] = [*ids[1:], api.out]
    report = api.check(deep=True)
    assert report["errors"]["outfits.missing_outfit"] == len(ids)
    assert "guide_roles.wrong_facet_counts" in report["errors"]
    assert "guide_roles.unexpected_or_duplicate_id" in report["errors"]
    assert report["outfits"]["cards"] == report["outfits"]["sets"] == 0


def test_outfits_require_both_directions_of_every_matching_pair():
    api, ids = _outfit_api()
    links = api.details[ids[0]]["guide_links"]
    missing = next(link for link in links if link["direction"] == "incoming")
    links.remove(missing)
    result = api.check(deep=True)
    assert "detail.reverse_link_mismatch" in result["errors"]
    assert result["errors"]["outfits.unverified_source"] == len(ids)
    assert result["outfits"]["sets"] == 0


@pytest.mark.parametrize("dataset", [audit.BASE, GUIDE, EXTRA])
def test_outfits_cannot_advertise_the_armor_set_role_in_foreign_libraries(dataset):
    api = Service(dataset)
    api.meta["facets"].setdefault("guide_roles", []).append({"value": "armor_set", "count": 1})
    assert "catalog.unexpected_armor_set" in api.check()["errors"]


@pytest.mark.parametrize("payload", ["catalog", "summary", "strong", "weak", "detail"])
def test_outfits_are_detail_only_and_never_in_other_guides(payload):
    api = Service(EXTRA)
    if payload == "weak":
        api.weak.add("Output")

    def read(key, path, body):
        reply = api(key, path, body)
        if path == audit.SEARCH and payload in {"strong", "weak"}:
            hits = reply["weak_results"] if payload == "weak" else reply["groups"][0]["results"]
            for hit in hits:
                hit["guide_outfit"] = {}
        return reply

    for label, records in (("catalog", api.rows), ("summary", api.summaries), ("detail", api.details)):
        if payload == label:
            records[api.out]["guide_outfit"] = {}
    result = audit.verify(read, [EXTRA], True)["datasets"][0]
    stage = {"strong": "search", "weak": "search", "detail": "outfits"}.get(payload, payload)
    assert stage + ".unexpected_outfit" in result["errors"], result


@pytest.mark.parametrize("change, expected", [
    ("reciprocal", "detail.reverse_link_mismatch"), ("quantity", "detail.wrong_quantities"),
    ("missing_edge", "detail.invalid_recipe"), ("foreign", "detail.wrong_neighbor"),
    ("card", "detail.wrong_preview"), ("identity", "detail.wrong_identity"),
    ("image", "detail.wrong_image_attribution"), ("source", "detail.invalid_payload"),
    ("role", "guide_roles.wrong_facet_counts"), ("search", "search.en_id_missing"),
])
def test_deep_rejects_broken_links_and_cards(change, expected):
    api = Service()
    first = api.details[api.out]
    link = first["guide_links"][0]
    if change == "reciprocal":
        del api.details[api.part]["guide_links"]
    elif change == "quantity":
        link["recipe"]["output_quantity"] = 1
    elif change == "missing_edge":
        link["evidence_zh"] += " + 材料 ×2"
        link["evidence_en"] += " + Other ×2"
    elif change == "foreign":
        link["entity_id"] = "er:item:clever-guide-1"
    elif change == "card":
        first["mod_item"]["summary_en"] = "Wrong card"
    elif change == "identity":
        first["entry"]["name_zh"] = "错误名称"
    elif change == "image":
        first["mod_item"]["image_url"] = "https://example.org/File:icon.png"
    elif change == "source":
        first["mod_item"]["image_url"] = "https://i.ytimg.com/default.jpg"
    elif change == "role":
        api.meta["facets"]["guide_roles"][0]["count"] = 2
    elif change == "search":
        api.absent.add("Ingredient")
    assert expected in api.check(deep=True)["errors"]


@pytest.mark.parametrize("raw, issue", [
    (ICON, None), (OPAQUE, "webp_no_alpha"), (EMPTY, "webp_transparency"),
    (CHANGED, "asset_signature_mismatch"), (b"broken", "invalid_webp"),
])
def test_deep_actual_webp_signature_and_transparency(raw, issue):
    features = pytest.importorskip("PIL.features")
    if not features.check("webp"):
        pytest.skip("Pillow lacks WebP support")
    api = Service(pictured=True)
    api.bytes = raw
    result = api.check(deep=True)
    if issue:
        assert "images." + issue in result["errors"]
    else:
        assert result["passed"] and result["webp_files"] == 2
        with pytest.raises(audit.CheckFailed, match="webp_dimensions"):
            audit.verify_webp(ICON, dict(width=3, height=1), 320)


def test_loopback_enforces_target_method_header_and_no_redirect(monkeypatch):
    calls = []
    headers = Message()
    headers["Content-Type"] = "application/json"
    headers["Location"] = "https://example.org/redirect"

    def getresponse():
        response = BytesIO(b'{"message": "private"}')
        response.status = 302 if "Location" in headers else 200
        response.headers = headers
        response.getheader = headers.get
        return response

    def create(host, port, timeout):
        assert (host, port, timeout) == ("127.0.0.1", 8765, 30)
        return SimpleNamespace(request=lambda *args: calls.append(args), getresponse=getresponse,
                               close=lambda: None)

    monkeypatch.setattr(audit.http.client, "HTTPConnection", create)
    client = audit.Loopback(8765, 30)
    for key, path, body in [(GUIDE, "//example.org", None), (GUIDE, audit.CATALOG, None),
                            (EXTRA, audit.MERCHANT_STOCK, None), (GUIDE, audit.MERCHANT_STOCK, {}),
                            (GUIDE, audit.MERCHANT_STOCK + "?dataset=other", None),
                            (GUIDE, audit.REGISTRY, {}), ("../../x", audit.CATALOG, {}),
                            (GUIDE, "/v1/entries/a%2Fb/detail", None), (GUIDE, "/v1/feedback", {})]:
        with pytest.raises(audit.CheckFailed):
            client(key, path, body)
    assert calls == []
    with pytest.raises(audit.CheckFailed, match="http_302"):
        client(audit.BASE, audit.REGISTRY)
    assert len(calls) == 1 and calls[0][:2] == ("GET", audit.REGISTRY)
    del headers["Location"]
    headers["X-Elden-Dataset"] = "convergence"
    with pytest.raises(audit.CheckFailed, match="wrong_dataset_header"):
        client(GUIDE, audit.CATALOG, {"limit": 100})
    assert calls[-1][:2] == ("POST", "/datasets/reforged-guide/v1/catalog")
    headers.replace_header("X-Elden-Dataset", GUIDE)
    assert client(GUIDE, audit.CATALOG, {"limit": 100}) == {"message": "private"}
    assert client(GUIDE, audit.MERCHANT_STOCK) == {"message": "private"}
    assert calls[-1][:3] == ("GET", "/datasets/reforged-guide/v1/catalog/merchant-stock", None)


def test_cli_offline_failure_private_report_no_overwrite_or_escape(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(audit, "ROOT", tmp_path)

    def offline(*args):
        raise ConnectionRefusedError("Private local path")

    monkeypatch.setattr(audit.Loopback, "__call__", offline)
    path = tmp_path / "artifacts" / "rag" / "result.json"
    args = ["--port", "8000", "--report", str(path)]
    assert audit.main(args) == 1
    raw = path.read_text(encoding="utf-8")
    report = json.loads(capsys.readouterr().out)
    assert json.loads(raw) == report and report["error"] == "registry.ConnectionRefusedError"
    assert "Private local path" not in raw
    assert audit.main(args) == 2 and path.read_text(encoding="utf-8") == raw
    assert audit.main([*args[:-1], "../escape.json"]) == 2
    with pytest.raises(SystemExit):
        audit.main(["--port", "0"])
    with pytest.raises(SystemExit):
        audit.main(["--port", "9000", "--dataset", "//example.org"])


@pytest.mark.parametrize("change", ["missing", "extra"])
def test_player_v5_pins_exactly_the_seven_original_libraries(change):
    names = list(audit.EXPECTED)
    if change == "missing":
        names.pop()
    else:
        names.append(EXTRA)
    registry = {"default": audit.BASE, "datasets": [{"id": name} for name in names]}
    report = audit.verify(lambda *_: registry, [], True, player_v5=True)
    assert not report["passed"]
    assert report["error"] == "registry.wrong_player_v5_registry"

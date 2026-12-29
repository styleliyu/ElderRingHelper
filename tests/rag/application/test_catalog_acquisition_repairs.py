"""A local acquisition correction must follow the read, never the shared catalog."""
from __future__ import annotations

from collections import defaultdict
from contextlib import closing, contextmanager, nullcontext
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.storage.acquisition_repairs import AcquisitionRepairs
from elden_rag.storage.local_repairs import LocalRepairPair, active_repairs, use_repairs
from tests.rag.storage.test_acquisition_quarantine import HIDDEN as WITHDRAWN_PICKUPS
from tests.rag.storage.merchant_cases import MISPLACED_SHOPS


_OLD = "er:weapon:10"
_NEW = "er:weapon:20"
_VARIANT = "er:weapon:21"
_OTHER = "er:weapon:30"
_DLC = "er:protector:40"
_BOSS = "boss_reward"
_SOURCE = dict(source_id="local_regulation", kind="fact", license="synthetic",
               usage_restrictions="local", game_version="1.17.1")


def _row(key: str, owner: str, region: str | None, method: str = _BOSS) -> dict:
    return dict(acquisition_id=key, build_id="synthetic", entity_id=owner, region=region,
                acquisition_type=method, source_refs=[_SOURCE.copy()])


class _Repository:
    build_id = "synthetic"
    public_only = False
    exchange_offers = SimpleNamespace(excluded={"unlisted"}, offered={(_OLD, None)})

    def iter_entities(self):
        for eid, name in ((_OLD, "Old"), (_NEW, "New"), (_VARIANT, "Variant"), (_OTHER, "Other"), (_DLC, "DLC")):
            yield dict(entity_id=eid, entity_type="armor" if eid == _DLC else "weapon",
                       name_en=name, is_dlc=eid == _DLC, identity_primary=eid == _NEW,
                       identity_id="shared" if eid in {_NEW, _VARIANT} else None)

    def iter_acquisitions(self):
        yield _row("retained", _OLD, "Altus")
        yield _row("misassigned", _OLD, "Altus Plateau")
        yield _row("unlocated", _VARIANT, None)
        yield _row("pickup", _NEW, "Caelid", "pickup")
        yield _row("other", _OTHER, "Caelid")
        yield _row("chest", _OTHER, "Altus", "chest")
        yield _row("dlc", _DLC, "Gravesite")
        yield _row("listed", _OLD, None, "remembrance_exchange")
        yield _row("unlisted", _OTHER, None, "remembrance_exchange")


def _plan(owner: str = _VARIANT, **changes: object) -> AcquisitionRepairs:
    row = {**_row("corrected", owner, "Altus Plateau"), **changes}
    return AcquisitionRepairs(
        replacements={"misassigned": row}, excluded=frozenset({"misassigned"}),
        by_id={"corrected": row}, by_entity={owner: (row,)},
        _originals={"misassigned": _row("misassigned", _OLD, "Altus Plateau")},
    )


def _counts(facets: dict, dimension: str) -> dict[str, int]:
    return {option["value"]: option["count"] for option in facets[dimension]}


def _ids(result: dict) -> set[str]:
    return {item["id"] for item in result["items"]}


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("corrected_first", [False, True])
def test_repeated_local_reads_isolate_browse_facets_and_summary(corrected_first):
    query = CatalogQuery(regions=["Altus"], acquisition_types=[_BOSS])
    repo = _Repository()
    plan = _plan()
    with closing(CatalogService(repo)) as catalog:
        for enabled in (corrected_first, not corrected_first, corrected_first, not corrected_first):
            with use_repairs((repo if enabled else _Repository(), plan)):
                expected = {_OLD, _NEW} if enabled else {_OLD}
                summary = catalog.summary()
                assert summary["total"] == 4
                assert _counts(summary["facets"], "regions") == {
                    "Altus": 2 + int(enabled), "Caelid": 2, "Gravesite": 1,
                }
                assert _counts(summary["facets"], "acquisition_types") == {
                    _BOSS: 4, "chest": 1, "pickup": 1, "remembrance_exchange": 1,
                }
                result = catalog.browse(query)
                assert _ids(result) == expected
                assert result["total"] == len(expected)
                assert result["category_counts"]["weapons"] == 3
                assert _counts(result["facets"], "regions") == {
                    "Altus": len(expected), "Caelid": 1, "Gravesite": 1,
                }
                assert _counts(result["facets"], "acquisition_types") == {_BOSS: len(expected), "chest": 1}
                assert _counts(result["facets"], "types") == {"weapon": len(expected)}
                assert catalog.eligible_entity_ids(query) == (expected | {_VARIANT} if enabled else expected)
                assert _ids(catalog.browse(CatalogQuery(regions=["Altus"]))) == expected | {_OTHER}
                assert _ids(catalog.browse(CatalogQuery(acquisition_types=["remembrance_exchange"]))) == {_OLD}
        assert _ids(catalog.browse(query)) == {_OLD}
        assert _counts(catalog.summary()["facets"], "regions")["Altus"] == 2


@pytest.mark.synthetic_contract
def test_corrected_member_matches_search_paths_without_joining_unrelated_routes():
    repo = _Repository()
    query = CatalogQuery(regions=["Altus"], acquisition_types=[_BOSS], types=["weapon"], scope="base")
    with closing(CatalogService(repo)) as catalog:
        for enabled in (False, True, False):
            with use_repairs((repo, _plan())) if enabled else nullcontext():
                for options in ({"query": "New"}, {"query": "Variant", "name_only": True},
                                {"query": "Variant", "require_all_terms": True}, {"exact_names": ["New"]}):
                    result = catalog.browse(query.model_copy(update=options))
                    assert _ids(result) == ({_NEW} if enabled else set())
                    assert _counts(result["facets"], "regions") == {"Altus": int(enabled)}
                    assert _counts(result["facets"], "acquisition_types") == {_BOSS: int(enabled)}
                terms = query.model_copy(update={"query": "Variant", "require_all_terms": True})
                assert catalog.eligible_entity_ids(terms) == ({_VARIANT} if enabled else set())
                facets = catalog.facets_for_query(query, base_entity_ids=frozenset({_VARIANT, _NEW}))
                assert _counts(facets, "regions") == {"Altus": int(enabled)}
                assert _counts(facets, "acquisition_types") == {_BOSS: int(enabled)}
                assert not catalog.eligible_entity_ids(query.model_copy(update={"acquisition_types": ["pickup"]}))
                combined = query.model_copy(update={"regions": ["Altus", "Caelid"],
                                                     "acquisition_types": [_BOSS, "pickup"], "limit": 1})
                page = catalog.browse(combined)
                assert len(page["items"]) == 1 and page["total"] == 3
                assert _counts(page["facets"], "acquisition_types") == {
                    _BOSS: 2 + int(enabled), "pickup": 1, "chest": 1,
                }
                assert _counts(page["facets"], "regions") == {"Altus": 1 + int(enabled), "Caelid": 2}


@pytest.mark.synthetic_contract
def test_nested_reads_restore_scoped_members_and_never_enable_public_rows():
    repo = _Repository()
    query = CatalogQuery(regions=["Altus"], acquisition_types=[_BOSS])
    with closing(CatalogService(repo)) as catalog, use_repairs((repo, _plan())):
        for _ in range(2):
            outer = catalog.browse(query)
            assert _ids(outer) == {_OLD, _NEW}
            assert _counts(outer["facets"], "types") == {"weapon": 2}
            with use_repairs((repo, _plan(_DLC))):
                result = catalog.browse(query)
                assert _ids(result) == {_OLD, _DLC}
                assert _counts(result["facets"], "types") == {"weapon": 1, "armor": 1}
                assert catalog.eligible_entity_ids(query.model_copy(update={"scope": "dlc"})) == {_DLC}
                assert _ids(catalog.browse(query.model_copy(update={"scope": "base"}))) == {_OLD}
            assert catalog.browse(query) == outer
    public = _Repository()
    public.public_only = True
    with closing(CatalogService(public)) as catalog, use_repairs((public, _plan())):
        assert catalog.browse(query)["total"] == 0
        assert not catalog.eligible_entity_ids(query)
        assert not catalog.summary()["facets"]["regions"]


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("changes", [
    {"build_id": "other"}, {"acquisition_type": "merchant"}, {"acquisition_id": "mismatch"},
    {"entity_id": "er:weapon:missing"}, {"region": ""},
    {"dataset": "other"}, {"source_refs": []}, {"source_refs": [dict(_SOURCE, withdrawn=True)]},
])
def test_ineligible_repairs_do_not_add_catalog_members(changes):
    repo = _Repository()
    query = CatalogQuery(regions=["Altus"])
    with closing(CatalogService(repo)) as catalog:
        baseline = catalog.browse(query)
        with use_repairs((repo, _plan())):
            assert _ids(catalog.browse(query)) == {_OLD, _NEW, _OTHER}
        with use_repairs((repo, _plan(**changes))):
            assert catalog.browse(query) == baseline
            assert catalog.eligible_entity_ids(query) == {_OLD, _OTHER}


# Counts are article totals in the original, unmodified player-v5 projection.
_CURRENT = {
    "Altus": (207, 24, "er:weapon:32050000", {"er:weapon:3150000", "er:weapon:3060000"}),
    "Caelid": (228, 30, "er:protector:520300",
               {"er:protector:520000", "er:protector:520100", "er:protector:520200"}),
    "Gravesite": (114, 6, "er:accessory:7000", {"er:weapon:14510000"}),
    "Siofra River": (85, 5, "er:weapon:10080000", {"er:weapon:3190000"}),
    "Ashen Capital": (12, 3, "er:protector:590300",
                      {"er:weapon:11110000", "er:protector:590000", "er:protector:590100"}),
}


@contextmanager
def _current_catalog(detail, prepared, monkeypatch):
    if not prepared:
        with closing(CatalogService(detail, use_prepared=False)) as catalog:
            yield catalog
        return
    # The shipped projection uses older place rules. Never overwrite it while testing the new writer.
    root = Path("artifacts/rag")
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root, prefix="catalog-test-") as temp:
        path = Path(temp).resolve() / "catalog.sqlite3"
        monkeypatch.setattr(CatalogService, "_projection_path", lambda self: path)
        with closing(CatalogService(detail, use_prepared=False)) as writer:
            assert writer.write_projection() == path
        with closing(CatalogService(detail)) as catalog:
            yield catalog


@pytest.mark.private_current
@pytest.mark.parametrize("prepared", (False, True))
def test_current_prepared_catalog_matches_independent_region_sets_and_restores_baseline(prepared, monkeypatch):
    from elden_rag.evaluation.catalog_release import expectations
    from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository

    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    with (
        ReadOnlyRepository.open_current(Path(root) / "rag") as search,
        DetailReadOnlyRepository.open_current(Path(root) / "detail") as detail,
        _current_catalog(detail, prepared, monkeypatch) as catalog,
    ):
        assert catalog.prepared is prepared
        for repo, layer in ((search, "rag"), (detail, "detail")):
            assert [repo.build_id, repo.manifest["database_sha256"]] == expectations("player-v5")["eldenring"][layer]
        pair = LocalRepairPair(search, detail)
        boss = CatalogQuery(acquisition_types=[_BOSS], limit=100)
        original = catalog.browse(boss)
        assert original["total"] == 235
        summary = catalog.summary()
        region_ids = defaultdict(set)
        boss_ids = defaultdict(set)
        for owner, region, method in catalog.db.execute(
            "SELECT entity_id,region,method FROM acquisition WHERE region <> ''"
        ):
            region_ids[region].add(owner)
            if method == _BOSS:
                boss_ids[region].add(owner)
        for region, (total, count, old, added) in _CURRENT.items():
            assert len(region_ids[region]) == _counts(summary["facets"], "regions")[region] == total
            before = catalog.browse(boss.model_copy(update={"regions": [region]}))
            assert _ids(before) == boss_ids[region] and len(boss_ids[region]) == count
            assert old in boss_ids[region] and not region_ids[region] & added
        assert "er:protector:570300" in boss_ids["Altus"]
        exchange = CatalogQuery(acquisition_types=["remembrance_exchange"])
        assert "er:weapon:3060000" not in catalog.eligible_entity_ids(exchange)
        with use_repairs((detail, pair)):
            plan = active_repairs(detail)
            assert plan is not None and len(plan.by_id) == len(plan.replacements) == 10
            assert plan.excluded == plan.replacements.keys() | MISPLACED_SHOPS | WITHDRAWN_PICKUPS
            owners = dict(catalog.db.execute("SELECT id,canonical_id FROM member"))
            additions = defaultdict(set)
            for row in plan.by_id.values():
                additions[row["region"]].add(owners[row["entity_id"]])
            assert additions == {region: required for region, (_, _, _, required) in _CURRENT.items()}
            # The separate shop review adds three prayers to each church. None is a boss reward.
            prayers = {"er:goods:7000", "er:goods:7060", "er:goods:7080"}
            for region in ("Caelid", "Limgrave"):
                assert not prayers & region_ids[region]
                assert {owners[r["entity_id"]] for r in plan.merchant_updates.values() if r["region"] == region} == prayers
            corrected = catalog.browse(boss)
            assert corrected["total"] == 235 and corrected["items"] == original["items"]
            assert "er:weapon:3060000" not in catalog.eligible_entity_ids(exchange)
            current = catalog.summary()
            assert current["category_counts"] == summary["category_counts"]
            for region, added in additions.items():
                request = boss.model_copy(update={"regions": [region]})
                expected = boss_ids[region] | added
                result = catalog.browse(request)
                assert result["total"] == len(expected) and _ids(result) == expected
                assert _counts(result["facets"], "acquisition_types")[_BOSS] == len(expected)
                assert _counts(corrected["facets"], "regions")[region] == len(expected)
                combined = region_ids[region] | added
                if region == "Caelid":
                    combined |= prayers
                region_query = CatalogQuery(regions=[region])
                assert _counts(current["facets"], "regions")[region] == len(combined)
                assert catalog.browse(region_query)["total"] == len(combined)
                assert {catalog.article_for_member(k) for k in catalog.eligible_entity_ids(region_query)} == combined
                assert {catalog.article_for_member(k) for k in catalog.eligible_entity_ids(request)} == expected
                for eid in added:
                    named = request.model_copy(update={"query": catalog.article_names[eid]})
                    assert eid in _ids(catalog.browse(named))
        assert catalog.summary() == summary and catalog.browse(boss) == original
        for region in additions:
            assert _ids(catalog.browse(boss.model_copy(update={"regions": [region]}))) == boss_ids[region]

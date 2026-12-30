"""Public reading links retain their filters and roam through the full matching catalogue."""
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.domain.item_categories import ITEM_CATEGORY_LABELS
from elden_rag.interfaces.catalog_navigation import catalog_navigation


def _navigation(kind: str, *categories: str, **facets: list[str]):
    catalog = Mock(spec=CatalogService, build_id="demo", article_names={"source": "示例"}, article_names_en={})
    # These tests exercise approved category labels. Unbound projections
    # are limited to title and type and must not supply these facets.
    catalog.repository = SimpleNamespace(build_id="demo", public_only=True, verified_public_release=True)
    catalog.article_for_member.return_value = "source"
    catalog.member_ids = {"source": ("source",)}
    catalog.facets_for_query.return_value = {
        "types": [{"value": kind, "count": 1}],
        "subcategories": [
            {"value": value, "count": 1, "label": ITEM_CATEGORY_LABELS.get(value.removeprefix("items."), value)}
            for value in categories
        ],
        **{key: [{"value": value, "count": 1} for value in values] for key, values in facets.items()},
    }
    catalog.nearby_articles.return_value = iter(())
    navigation = catalog_navigation(catalog, "source", "demo")
    assert navigation is not None
    assert catalog.nearby_articles.call_args.args[0] == "source"
    return [(link.facet, link.value) for link in navigation.filters], catalog.nearby_articles.call_args.args[1]


def test_missing_repository_exposes_only_bound_titles_and_never_derived_filters():
    catalog = Mock(spec=CatalogService, build_id="demo", article_names={"source": "示例"}, article_names_en={})
    catalog.repository = None
    catalog.member_ids = {"source": ("source",)}
    catalog.article_for_member.return_value = "source"
    catalog.nearby_articles.return_value = iter(())
    assert catalog_navigation(catalog, "source", "demo") is None
    catalog.article_types = {"source": ("item",)}
    nav = catalog_navigation(catalog, "source", "demo")
    assert [(link.facet, link.value) for link in nav.filters] == [("types", "item")]
    catalog.facets_for_query.assert_not_called()


@pytest.mark.parametrize(("kind", "category"), [
    ("skill", "unresolved"),
    ("skill", "items.keys"),
    ("character", "unresolved_actor_name"),
    ("item", "keys"),
    ("item", "items.unresolved"),
    ("material", "items.unresolved"),
    ("consumable", "items.unresolved"),
])
def test_unverified_or_unsupported_category_never_groups_peers(kind, category):
    links, query = _navigation(kind, category)
    assert links == [("types", kind)]
    assert query == CatalogQuery(types=[kind])


@pytest.mark.parametrize(("kind", "category"), [
    ("item", "items.keys"),
    ("item", "items.gestures"),
    ("material", "items.crafting.plants"),
    ("consumable", "items.consumables.grease"),
])
def test_verified_item_categories_remain_clickable_and_group_peers(kind, category):
    links, query = _navigation(kind, "unresolved", "items.unresolved", category)
    assert links == [("types", kind), ("subcategories", category)]
    assert query == CatalogQuery(types=[kind], subcategories=[category])


def test_skip_unverified_category_before_selecting_a_single_peer_filter():
    links, query = _navigation(
        "item", "items.unresolved",
        acquisition_types=["unknown", "merchant", "pickup", "enemy_drop"], regions=["Caelid"],
    )
    assert links == [
        ("types", "item"), ("acquisition_types", "merchant"), ("acquisition_types", "pickup"),
        ("regions", "Caelid"),
    ]
    assert query == CatalogQuery(types=["item"], acquisition_types=["merchant"])


def test_unbound_navigation_uses_only_public_types_and_titles():
    catalog = Mock(spec=CatalogService, build_id="demo", article_names={"source": "示例"}, article_names_en={})
    catalog.article_for_member.return_value = "source"
    catalog.member_ids = {"source": ("source",)}
    catalog.article_types = {"source": ("item",)}
    catalog.nearby_articles.return_value = iter(())
    navigation = catalog_navigation(catalog, "source", "demo")
    assert [(link.facet, link.value) for link in navigation.filters] == [("types", "item")]
    catalog.facets_for_query.assert_not_called()


class _Repository:
    build_id = "demo"

    def iter_entities(self):
        for index in range(21):
            yield {"entity_id": str(index), "name_zh": f"示例 {index:02}", "entity_type": "skill"}
        yield {"entity_id": "other", "name_zh": "示例 11b", "entity_type": "weapon"}

    def iter_alias_records(self):
        return iter(())

    def iter_acquisitions(self):
        return iter(())

    def iter_stats(self):
        return iter(())


@pytest.mark.parametrize("all_terms", [False, True])
def test_eligibility_uses_visible_members_after_an_article_is_withdrawn(all_terms):
    with closing(CatalogService(_Repository())) as catalog:
        query = CatalogQuery(query="示例", types=["skill"], require_all_terms=all_terms)
        expected = frozenset(str(index) for index in range(21))
        assert catalog.eligible_entity_ids(query) == expected
        del catalog.member_ids["6"]
        assert catalog.eligible_entity_ids(query) == expected - {"6"}


@pytest.mark.parametrize("source", ["names_only", "guide", "game"])
def test_guide_navigation_never_reads_or_groups_by_local_attributes(source):
    repo = _Repository()
    if source == "guide":
        repo.is_mod_guide = True
        repo.guide_dataset_id = "example-guide"
    with closing(CatalogService(repo)) as catalog:
        catalog.public_names_only = source == "names_only"
        catalog.bind_guide_acquisitions({"11": ("pickup",)}, regions={"11": {"pickup": "Caelid"}})
        catalog.facets_for_query = Mock(wraps=catalog.facets_for_query)
        catalog.nearby_articles = Mock(wraps=catalog.nearby_articles)
        nav = catalog_navigation(catalog, "11", "demo")
        filters = [(tag.facet, tag.value) for tag in nav.filters]
        if source == "game":
            assert filters == [("types", "skill"), ("acquisition_types", "pickup"), ("regions", "Caelid")]
            assert not nav.peers
            catalog.nearby_articles.assert_called_once_with("11", CatalogQuery(types=["skill"], acquisition_types=["pickup"]))
        else:
            assert filters == [("types", "skill")]
            assert [p.id for p in nav.peers] == ["12", "10", "13", "9"]
            catalog.facets_for_query.assert_not_called()
            catalog.nearby_articles.assert_called_once_with("11", CatalogQuery(types=["skill"]))


@pytest.mark.parametrize("prepared", [False, True])
def test_neighbours_reach_past_the_first_page_in_both_directions(tmp_path, prepared):
    repo = _Repository()
    if prepared:
        repo.database_path = tmp_path / "knowledge.sqlite3"
        with closing(CatalogService(repo)) as builder:
            builder.write_projection()
    with closing(CatalogService(repo)) as catalog:
        assert catalog.prepared == prepared

        def peers(article):
            nav = catalog_navigation(catalog, article, "demo")
            return [peer.id for peer in nav.peers]

        assert peers("11") == ["12", "10", "13", "9"]
        assert peers("0") == ["1", "2", "3", "4"]
        assert peers("20") == ["19", "18", "17", "16"]
        catalog.bind_illustrations({"0", "13", "19"})
        assert peers("11") == ["12", "10", "13", "9"]
        for index in range(20):
            assert str(index + 1) in peers(str(index))
            assert str(index) in peers(str(index + 1))
        assert not list(catalog.nearby_articles("11", CatalogQuery(types=["weapon"])))
        assert catalog_navigation(catalog, "11", "old") is None
    assert catalog_navigation(catalog, "11", "demo") is None


def test_sparse_group_skips_closer_unrelated_entries_and_never_widens_a_singleton():
    class Methods(_Repository):
        def iter_acquisitions(self):
            for index in (1, 9, 10, 11, 12, 13):
                method = "pickup" if index == 1 else "merchant" if index % 2 == 0 else "chest"
                yield {"entity_id": str(index), "acquisition_type": method}

    with closing(CatalogService(Methods())) as catalog:
        nav = catalog_navigation(catalog, "11", "demo")
        assert [peer.id for peer in nav.peers] == ["13", "9"]
        assert catalog_navigation(catalog, "1", "demo").peers == ()


@pytest.mark.parametrize(("withdrawn", "expected", "labels", "attempts"), [
    ((), ["a"], ["a", "b"], ["a"]),
    (("a",), ["b"], ["b", "a"], ["a", "b"]),
    (("a", "b"), ["c"], ["c", "a"], ["a", "b", "c"]),
    (("a", "b", "c"), [], ["a", "b"], ["a", "b", "c"]),
])
def test_only_one_visible_faction_is_used_without_mixing_actor_types(withdrawn, expected, labels, attempts):
    class Members(_Repository):
        def iter_entities(self):
            for eid in ("source", "a", "b", "c", "boss", "unaffiliated"):
                yield {"entity_id": eid, "name_zh": eid, "entity_type": "boss" if eid == "boss" else "character"}

        def iter_character_factions(self):
            for faction in ("a", "b", "c", "unaffiliated"):
                for eid in ("source", faction, "boss"):
                    yield {"entity_id": eid, "faction_id": faction, "label": "阵营 " + faction}

    with closing(CatalogService(Members())) as catalog:
        for eid in withdrawn:
            del catalog.member_ids[eid]
        catalog.nearby_articles = Mock(wraps=catalog.nearby_articles)
        nav = catalog_navigation(catalog, "source", "demo")
        assert [peer.id for peer in nav.peers] == expected
        assert [f.value for f in nav.filters if f.facet == "factions"] == labels
        assert [call.args[1] for call in catalog.nearby_articles.call_args_list] == [
            CatalogQuery(types=["character"], factions=[key]) for key in attempts
        ]


def test_faction_probes_are_bounded_even_when_no_group_has_another_member():
    class ManyFactions(_Repository):
        def iter_entities(self):
            yield {"entity_id": "source", "name_zh": "示例", "entity_type": "character"}

        def iter_character_factions(self):
            for index in range(20):
                yield {"entity_id": "source", "faction_id": f"f{index:02}", "label": f"阵营 {index}"}

    with closing(CatalogService(ManyFactions())) as catalog:
        catalog.nearby_articles = Mock(wraps=catalog.nearby_articles)
        nav = catalog_navigation(catalog, "source", "demo")
        assert not nav.peers
        assert [f.value for f in nav.filters] == ["character", "f00", "f01"]
        assert catalog.nearby_articles.call_count == 7


def test_missing_names_withdrawals_and_repeat_ids_are_skipped_before_limiting_peers():
    with closing(CatalogService(_Repository())) as catalog:
        catalog.article_names_en["0"] = "Test Name"
        del catalog.member_ids["6"]

        def candidates(*_):
            yield {"id": "0", "name": "Redirect"}
            yield {"id": "1", "name": "示例 00"}
            yield {"id": "2", "name": "乙", "name_en": "test name"}
            yield {"id": "3", "name": "丙", "withdrawn": True}
            yield {"id": "4", "name": "丁", "name_en": "Sword"}
            yield {"id": "4", "name": "Repeated ID"}
            yield {"id": "5", "name": "戊", "name_en": " SWORD "}
            yield {"id": "6", "name": "Unlisted"}
            yield {"id": "7", "name": "庚", "name_en": " "}
            yield {"id": "8", "name": "辛", "name_en": " "}
            yield {"id": "9", "name": "壬"}
            pytest.fail("only four visible peers are needed")

        catalog.nearby_articles = candidates
        nav = catalog_navigation(catalog, "0", "demo")
        assert [peer.id for peer in nav.peers] == ["4", "7", "8", "9"]


def test_catalogue_changed_during_peer_lookup_is_discarded():
    with closing(CatalogService(_Repository())) as catalog:
        def changed(*_):
            catalog.build_id = "new"
            yield {"id": "1", "name": "示例 01"}

        catalog.nearby_articles = changed
        assert catalog_navigation(catalog, "0", "demo") is None

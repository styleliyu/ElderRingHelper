from __future__ import annotations

import pytest

from elden_rag.application.guide_title_search import matches_guide_title

ITEM = "er:item:autumn-guide-scroll-notes-on-the-orchard"
ZH = "卷轴：果园手记"
EN = "Scroll: Notes on the Orchard"


@pytest.mark.parametrize("query", [
    "卷轴 果园手记", "卷轴:果园手记", "果园手记卷轴", "果园手记 卷轴",
    "Scroll Notes on the Orchard", "Notes on the Orchard Scroll", "Ｓｃｒｏｌｌ： Notes on the Orchard",
    "卷轴 Notes on the Orchard", "Scroll 果园手记", "果园手记 Notes on the Orchard",
    "Notes on the Orchard / 果园手记", "卷轴：果园手记 Scroll: Notes on the Orchard",
    "《果园手记》", "手记：果园", "手记 果园",
])
def test_complete_titles_only(query: str) -> None:
    assert matches_guide_title(ITEM, ZH, EN, query)


@pytest.mark.parametrize("query", [
    "卷轴", "Scroll", "手记", "果园", "卷轴 果", "卷轴 果 园手记", "果园 Notes",
    "果园手记 Notes on the Orchard II", "果园手记 -- 附录", "手记 另一个果园",
    "果园手记\nNotes on the Orchard", "Notes  on the Orchard", "Scroll: Notes on the Pond",
    "果园手记 Notes on the Pond", "果园手记不是卷轴", "果园手记在哪", "卷轴 果园手记 1.5.0",
])
def test_no_token_soup_partial_title_negation_version_or_question(query: str) -> None:
    assert not matches_guide_title(ITEM, ZH, EN, query)


def test_member_aliases_never_supply_a_cross_entry_translation() -> None:
    def other_names(_entity_id: str):
        raise AssertionError("a titled scroll never requires an alias scan")

    assert matches_guide_title(ITEM, ZH, EN, "Scroll 果园手记", other_names)
    assert not matches_guide_title(ITEM, "卷轴：湖畔手记", EN, "果园手记 Notes on the Orchard", other_names)
    assert not matches_guide_title("er:item:other-guide-scroll-notes-on-the-pond", ZH,
                                  "Scroll: Notes on the Pond", "果园手记 Notes on the Orchard", other_names)
    for invalid in ("er:weapon:autumn-guide-scroll-test", "er:item:autumn-scroll-test", "er:item:scroll"):
        assert not matches_guide_title(invalid, ZH, EN, "卷轴 果园手记", other_names)
    assert not matches_guide_title(ITEM, ZH, None, "卷轴 果园手记", other_names)
    assert not matches_guide_title(ITEM, ZH, "Diary: Notes on the Orchard", "手记 果园", other_names)


def test_trailing_titles_and_punctuation_without_removing_arbitrary_possessives() -> None:
    eid = "er:item:autumn-guide-scroll-gardeners-scroll"
    assert matches_guide_title(eid, "园丁的卷轴", "Gardener's Scroll", "卷轴：园丁")
    assert matches_guide_title(eid, "园丁的卷轴", "Gardener's Scroll", "Gardener’s Scroll")
    assert matches_guide_title(eid, "园丁的终章", "Scroll: Gardener's Last Day", "Gardener’s Last Day Scroll")
    assert not matches_guide_title(eid, "园丁的终章", "Scroll: Gardener's Last Day", "Gardener Last Day")
    assert not matches_guide_title(eid, "园丁手记", "Scroll: The Gardener", "手记 园丁")


def test_unmarked_title_needs_a_direct_verified_name_on_the_same_entry() -> None:
    eid = "er:item:autumn-guide-scroll-orchard-map"
    args = (eid, "果园地图", "Orchard Map", "卷轴 Orchard Map")
    assert not matches_guide_title(*args)
    correct = {"entity_id": eid, "alias_type": "alias", "alias": "卷轴：果园地图"}
    assert matches_guide_title(*args, lambda current: [correct] if current == eid else [])
    for field in ({"entity_id": ITEM}, {"alias_type": "shared_alias"}, {"alias": "卷轴：另一个果园地图"}):
        assert not matches_guide_title(*args, lambda _: [{**correct, **field}])
    assert not matches_guide_title(*args, lambda _: [{"alias_type": "alias", "alias": "卷轴"},
                                                     {"alias_type": "alias", "alias": "果园地图"}])

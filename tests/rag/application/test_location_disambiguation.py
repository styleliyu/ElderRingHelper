"""Keep Elder's Hovel searchable without assigning a region from its place number."""
from contextlib import closing
import os
from pathlib import Path

import pytest

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.location_disambiguation import build_location_disambiguation
from elden_rag.application.place_variants import place_role_hint, verified_place_members
from elden_rag.application.search_service import SearchService
from elden_rag.evaluation.catalog_release import expectations
from elden_rag.interfaces.search_routes import _decorate
from elden_rag.retrieval.base import SearchRequest
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository


HOVEL = "er:place:6815901"
CROSS = "er:place:6810800"
PILLAR = "er:place:6815700"
PATH = {"zh": "墓地平原·通柱坡", "en": "Gravesite Plain (Pillar Path)"}


def _place(member: str, zh: str, en: str) -> dict[str, str]:
    return {"entity_id": member, "entity_type": "location", "name_zh": zh, "name_en": en}


@pytest.mark.synthetic_contract
def test_only_the_disputed_place_loses_its_numeric_region_fallback():
    places = [
        _place(HOVEL, "老者的破屋", "Elder's Hovel"),
        _place(CROSS, "米凯拉的十字记号", "Miquella's Cross"),
        _place(PILLAR, "镇抚石柱", "Suppressing Pillar"),
    ]
    for geography in ({}, {HOVEL: {"positions": [{"map_id": "m61_49_42_00", "role": "reference"}]}}):
        names, hints = build_location_disambiguation(places, geography)
        assert names == {}
        assert hints == {CROSS: PATH, PILLAR: PATH}


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("geography, expected", [
    ({"links": [{"entity_id": "er:place:10000", "relation": "region"}]},
     {"zh": "史东薇尔城", "en": "Stormveil Castle"}),
    ({"coverage_note": "传送分组：宁姆格福。"}, {"zh": "宁姆格福", "en": "Limgrave"}),
    ({"positions": [{"map_id": "m16_00_00_00"}]}, {"zh": "火山官邸", "en": "Volcano Manor"}),
])
def test_explicit_regions_warp_groups_and_dungeon_maps_still_take_precedence(geography, expected):
    places = [
        _place(HOVEL, "老者的破屋", "Elder's Hovel"),
        _place("er:place:10000", "史东薇尔城", "Stormveil Castle"),
    ]
    _, hints = build_location_disambiguation(places, {HOVEL: geography})
    assert hints[HOVEL] == expected


@pytest.mark.private_current
@pytest.mark.parametrize("dataset", ["eldenring", "convergence", "the-hollow-throne"])
def test_current_hovel_catalog_detail_and_bilingual_search_agree(dataset):
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the local game release containing rag and detail")
    base = Path(root).resolve()
    if dataset != "eldenring":
        base = base.parent / dataset
        if not base.is_dir():
            pytest.skip(f"requires the local {dataset} release")
    pin = expectations("player-v5")[dataset]
    with (
        DetailReadOnlyRepository.open_current(base / "detail") as repo,
        ReadOnlyRepository.open_current(base / "rag") as rag,
        closing(CatalogService(repo)) as catalog,
        closing(SearchService(repo, defer_retrieval=True)) as projection,
        closing(SearchService(rag, quest_projection_repository=repo)) as search,
    ):
        assert [repo.build_id, repo.manifest["database_sha256"]] == pin["detail"]
        assert [rag.build_id, rag.manifest["database_sha256"]] == pin["rag"]
        reader = EntryDetailService(projection)
        entry = reader.get_detail(HOVEL).entry
        assert entry.entity_id == HOVEL and entry.availability == "available"
        assert entry.disambiguation_hint is entry.disambiguation_hint_en is None
        assert HOVEL not in catalog.article_disambiguation
        for sibling in (CROSS, PILLAR):
            assert catalog.article_disambiguation[sibling] == PATH
            assert reader.get_detail(sibling).entry.disambiguation_hint == PATH["zh"]
        for query in (PATH["zh"], "Pillar Path"):
            ids = {row["id"] for row in catalog.browse(CatalogQuery(query=query))["items"]}
            assert HOVEL not in ids and {CROSS, PILLAR} <= ids
        for title in ("老者的破屋", "Elder's Hovel"):
            items = catalog.browse(CatalogQuery(exact_names=[title]))["items"]
            assert [item["id"] for item in items] == [HOVEL]
            assert not items[0].get("disambiguation_hint") and not items[0].get("disambiguation_hint_en")
            response = search.search(SearchRequest(title, entity_types=("location",)))
            shown = _decorate(response, catalog, None, dataset, full=False)
            rows = [result for group in shown.groups for result in group.results]
            assert [row.entity_id for row in rows] == [HOVEL]
            assert rows[0].disambiguation_hint is rows[0].disambiguation_hint_en is None
            if dataset == "eldenring":
                assert verified_place_members(catalog, title, "landmark") == (HOVEL,)
                hint = place_role_hint(catalog.article_disambiguation.get(HOVEL, {}), "landmark")
                assert hint == {"zh": "地图地标", "en": "Landmark"}

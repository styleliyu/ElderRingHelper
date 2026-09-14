from __future__ import annotations

from typing import Any

from elden_rag.retrieval import (
    BM25Retriever,
    ExactRetriever,
    SearchRequest,
    StructuredRetriever,
    collect_channel_results,
)


class FakeRepository:
    build_id = "p1-test-build"

    def __init__(self) -> None:
        self.entities = {
            "er:weapon:black-knife": {
                "entity_id": "er:weapon:black-knife",
                "entity_type": "weapon",
                "name_zh": "黑刀",
                "name_en": "Black Knife",
                "is_dlc": 0,
            },
            "er:item:flame": {
                "entity_id": "er:item:flame",
                "entity_type": "incantation",
                "name_zh": "火焰啊，赐予我力量！",
                "name_en": "Flame, Grant Me Strength",
                "is_dlc": 0,
            },
        }
        self.aliases = [
            {"entity_id": "er:weapon:black-knife", "alias": "黑刀", "alias_type": "name_zh"},
            {"entity_id": "er:weapon:black-knife", "alias": "Black Knife", "alias_type": "name_en"},
            {"entity_id": "er:item:flame", "alias": "火焰啊，赐予我力量！", "alias_type": "name_zh"},
        ]

    def find_alias_matches(self, alias: str, *, limit: int = 100) -> tuple[dict[str, Any], ...]:
        normalized = " ".join(alias.casefold().split())
        rows = []
        for item in self.aliases:
            if " ".join(item["alias"].casefold().split()) == normalized:
                rows.append({**item, "entity": self.entities[item["entity_id"]]})
        return tuple(rows[:limit])

    def chunks_for_entity(self, entity_id: str, *, limit: int = 100) -> tuple[dict[str, Any], ...]:
        return ({"evidence_id": f"evidence:{entity_id}"},)[:limit]

    def iter_entities(self, *, limit: int | None = None):
        values = tuple(self.entities.values())
        yield from values[:limit] if limit else values

    def iter_alias_records(self, *, limit: int | None = None):
        values = tuple({"alias_id": str(index), **item} for index, item in enumerate(self.aliases))
        yield from values[:limit] if limit else values

    def iter_aliases(self):
        yield from (item["alias"] for item in self.aliases)

    def iter_facts(self, *, limit: int | None = None):
        rows = (
            {
                "fact_id": "tag:flame",
                "fact_type": "theme_tag",
                "entity_id": "er:item:flame",
                "theme": "fire",
                "subtype": "fire",
                "relation": "fire_buff",
                "evidence": "提升火属性攻击力",
                "include_in_build": 1,
            },
        )
        yield from rows[:limit] if limit else rows

    def iter_acquisitions(self, *, limit: int | None = None):
        rows = (
            {
                "acquisition_id": "acq:flame",
                "entity_id": "er:item:flame",
                "region": "宁姆格福",
                "location": "宁姆格福 :: 教堂",
                "acquisition_type": "pickup",
            },
        )
        yield from rows[:limit] if limit else rows

    def iter_stats(self, *, limit: int | None = None):
        rows = (
            {
                "stat_id": "stat:flame:shared",
                "entity_id": "er:item:flame",
                "context": "shared",
                "weight": 1.0,
                "fp_cost": 28.0,
                "stamina_cost": None,
                "upgrade_level": None,
            },
            {
                "stat_id": "stat:flame:pvp",
                "entity_id": "er:item:flame",
                "context": "pvp",
                "weight": 99.0,
                "fp_cost": 99.0,
                "stamina_cost": None,
                "upgrade_level": None,
            },
        )
        yield from rows[:limit] if limit else rows

    def search_chunks_fts(self, match_query: str, *, limit: int = 200):
        return (
            {
                "chunk_id": "chunk:black-knife",
                "evidence_id": "evidence:black-knife",
                "title": "黑刀",
                "text": "黑刀的说明",
                "matched_entity_id": "er:weapon:black-knife",
                "matched_entity_type": "weapon",
                "matched_entity_is_dlc": 0,
                "matched_value": "黑刀",
                "bm25_score": -4.0,
            },
        )[:limit]


def test_exact_retriever_keeps_alias_provenance_and_type_filter() -> None:
    result = ExactRetriever(FakeRepository()).retrieve(SearchRequest("黑刀", entity_types=("weapon",)))

    assert len(result) == 1
    assert result[0].entity_id == "er:weapon:black-knife"
    assert result[0].channel == "exact"
    assert result[0].matched_fields == ("name_zh",)
    assert result[0].evidence_ids == ("evidence:er:weapon:black-knife",)
    assert result[0].diagnostics["matched_values"] == ("黑刀",)


def test_structured_retriever_is_context_safe_and_explains_theme() -> None:
    retriever = StructuredRetriever(FakeRepository())
    result = retriever.retrieve(
        SearchRequest("火焰啊赐予我力量默认数值", stat_context="default_pve")
    )
    assert result[0].entity_id == "er:item:flame"
    assert "theme" in result[0].matched_fields
    assert "stat.value" in result[0].matched_fields
    pvp = retriever.retrieve(
        SearchRequest("火焰啊赐予我力量PvP专用数值", stat_context="pvp")
    )
    assert pvp[0].evidence_ids == ("stat:flame:pvp",)


def test_bm25_and_channel_collection_preserve_channel_boundaries() -> None:
    repository = FakeRepository()
    bm25 = BM25Retriever(repository)
    result = bm25.retrieve("黑刀")
    assert result[0].entity_id == "er:weapon:black-knife"
    assert result[0].channel == "bm25"
    assert result[0].evidence_ids == ("evidence:black-knife",)
    grouped = collect_channel_results(
        SearchRequest("黑刀"),
        (ExactRetriever(repository), bm25),
    )
    assert set(grouped) == {"exact", "bm25"}
    assert grouped["exact"][0].channel == "exact"
    assert grouped["bm25"][0].channel == "bm25"

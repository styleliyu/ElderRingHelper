from __future__ import annotations

from typing import Any
from pathlib import Path
from elden_rag.storage import ReadOnlyRepository

from elden_rag.application import SearchService

from elden_rag.retrieval import (
    BM25Retriever,
    ExactRetriever,
    SearchRequest,
    StructuredRetriever,
    collect_channel_results,
)


def test_unknown_compound_name_does_not_suggest_unsupported_partial_text() -> None:
    repository = FakeRepository()
    repository.get_evidence = lambda evidence_id: None
    service = SearchService(repository)
    partial = service.search(SearchRequest("黑刀未知装置"))
    assert partial.status == "no_results"
    assert partial.total == 0
    assert partial.weak_total == 0
    assert partial.weak_results == []
    exact = service.search(SearchRequest("黑刀"))
    assert exact.ordered_result_ids == ["er:weapon:black-knife"]


def test_numeric_boundary_applies_to_exact_names_and_safe_contexts():
    repository = FakeRepository()
    retriever = StructuredRetriever(repository)
    request = SearchRequest("重量", filters={"stat_field": "weight", "stat_max": 2})
    assert retriever.eligible_numeric_entities(request) == frozenset({"er:item:flame"})
    assert not retriever.eligible_numeric_entities(SearchRequest("重量", stat_context="pvp", filters=request.filters))
    # An equality name hit cannot bypass a numeric condition it cannot prove.
    fixture = Path(__file__).resolve().parents[3] / "tests/fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(fixture) as real:
        service = SearchService(real)
        entity = next(real.iter_entities())
        name = entity.get("name_zh") or entity["name_en"]
        assert service.search(SearchRequest(name)).total > 0
        result = service.search(SearchRequest(name, filters={"stat_field": "weight", "stat_max": -1}))
        assert result.total == 0 and result.weak_total == 0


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

    def find_alias_matches(self, alias: str, *, limit: int = 100, entity_types=(), content_scope="all") -> tuple[dict[str, Any], ...]:
        normalized = " ".join(alias.casefold().split())
        rows = []
        for item in self.aliases:
            if " ".join(item["alias"].casefold().split()) == normalized:
                rows.append({**item, "entity": self.entities[item["entity_id"]]})
        return tuple(rows[:limit])

    def find_name_contains(self, query: str, *, limit: int = 100, entity_types=(), content_scope="all") -> tuple[dict[str, Any], ...]:
        normalized = "".join(query.casefold().split())
        rows = []
        for entity in self.entities.values():
            for alias_type in ("name_zh", "name_en"):
                value = str(entity.get(alias_type) or "")
                candidate = "".join(value.casefold().split())
                if normalized not in candidate:
                    continue
                rows.append(
                    {
                        "entity_id": entity["entity_id"],
                        "alias": value,
                        "alias_type": alias_type,
                        "match_kind": (
                            "exact"
                            if candidate == normalized
                            else "prefix"
                            if candidate.startswith(normalized)
                            else "contains"
                        ),
                        "entity": entity,
                    }
                )
        return tuple(rows[:limit])

    def chunks_for_entity(self, entity_id: str, *, limit: int = 100) -> tuple[dict[str, Any], ...]:
        return ({"evidence_id": f"evidence:{entity_id}"},)[:limit]

    def iter_entities(self, *, limit: int | None = None):
        values = tuple(self.entities.values())
        yield from values[:limit] if limit else values

    def iter_alias_records(self, *, limit: int | None = None):
        values = tuple({"alias_id": str(index), **item,
                        "entity_type": self.entities[item["entity_id"]]["entity_type"],
                        "is_dlc": self.entities[item["entity_id"]]["is_dlc"]}
                       for index, item in enumerate(self.aliases))
        yield from values[:limit] if limit else values

    def get_entity(self, entity_id: str):
        return self.entities.get(entity_id)

    def get_entities_many(self, entity_ids):
        return {
            entity_id: self.entities[entity_id]
            for entity_id in entity_ids
            if entity_id in self.entities
        }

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
                "damage_types": {"magic": 100},
                "status_buildup": {"frost": 55},
            },
            {
                "stat_id": "stat:flame:pvp",
                "entity_id": "er:item:flame",
                "context": "pvp",
                "weight": 99.0,
                "fp_cost": 99.0,
                "stamina_cost": None,
                "upgrade_level": None,
                "damage_types": None,
                "status_buildup": None,
            },
        )
        yield from rows[:limit] if limit else rows

    def search_chunks_fts(self, match_query: str, *, limit: int = 200,
                          entity_types=(), content_scope="all", entity_ids=()):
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


def test_exact_retriever_supports_bounded_single_cjk_name_contains() -> None:
    result = ExactRetriever(FakeRepository()).retrieve(SearchRequest("刀"))

    assert [item.entity_id for item in result] == ["er:weapon:black-knife"]
    assert result[0].matched_fields == ("name_zh",)
    assert result[0].diagnostics["name_match_kinds"] == ("contains",)
    assert result[0].reasons == ("名称包含命中 name_zh: 黑刀",)


def test_exact_retriever_uses_bounded_fuzzy_alias_fallback_without_changing_identity() -> None:
    repository = FakeRepository()
    result = ExactRetriever(repository).retrieve(SearchRequest("Black Kife", limit=5))

    assert [item.entity_id for item in result] == ["er:weapon:black-knife"]
    assert result[0].channel == "exact"
    assert result[0].diagnostics["hit_channel"] == "fuzzy"
    assert result[0].diagnostics["edit_distance"] == 1
    assert result[0].diagnostics["fuzzy_candidate_count"] <= 256
    assert result[0].diagnostics["admission_class"] == "competitive"


def test_out_of_scope_exact_name_does_not_disable_in_scope_typo_recall() -> None:
    repository = FakeRepository()
    repository.entities["noise"] = {"entity_id": "noise", "entity_type": "armor", "is_dlc": 1}
    repository.aliases.append({"entity_id": "noise", "alias": "Black Kife", "alias_type": "name_en"})
    result = ExactRetriever(repository).retrieve(SearchRequest("Black Kife", entity_types=("weapon",), content_scope="base"))
    assert [r.entity_id for r in result] == ["er:weapon:black-knife"]
    assert result[0].diagnostics["hit_channel"] == "fuzzy"
    assert result[0].diagnostics["edit_distance"] == 1
    assert result[0].diagnostics["fuzzy_candidate_count"] <= 256
    assert result[0].diagnostics["admission_class"] == "competitive"


def test_exact_retriever_keeps_precise_name_ahead_of_fuzzy_fallback() -> None:
    repository = FakeRepository()
    result = ExactRetriever(repository).retrieve(SearchRequest("Black Knife", limit=5))

    assert [item.entity_id for item in result] == ["er:weapon:black-knife"]
    assert result[0].diagnostics["hit_channel"] == "exact"
    assert result[0].diagnostics["edit_distance"] is None


def test_exact_retriever_hydrates_evidence_only_after_result_limit() -> None:
    repository = FakeRepository()
    repository.entities = {
        f"er:weapon:dragon-{index:03d}": {
            "entity_id": f"er:weapon:dragon-{index:03d}",
            "entity_type": "weapon",
            "name_zh": f"龙兵器{index:03d}",
            "name_en": f"Dragon Weapon {index:03d}",
            "is_dlc": 0,
        }
        for index in range(50)
    }
    repository.aliases = []
    hydrated: list[str] = []
    batch_calls: list[tuple[str, ...]] = []
    original = repository.chunks_for_entity

    def counted(entity_id: str, *, limit: int = 100) -> tuple[dict[str, Any], ...]:
        hydrated.append(entity_id)
        return original(entity_id, limit=limit)

    repository.chunks_for_entity = counted  # type: ignore[method-assign]

    def batch(entity_ids, *, limit: int = 100):
        ids = tuple(entity_ids)
        batch_calls.append(ids)
        return {entity_id: original(entity_id, limit=limit) for entity_id in ids}

    repository.chunks_for_entities = batch  # type: ignore[attr-defined]

    result = ExactRetriever(repository).retrieve(SearchRequest("龙", limit=3))

    assert len(result) == 3
    assert batch_calls == [tuple(item.entity_id for item in result)]
    assert hydrated == []


def test_multi_keyword_acquisition_requires_all_place_clues_in_one_record() -> None:
    repository = FakeRepository()
    rows = (
        {"acquisition_id": "correct", "entity_id": "er:weapon:black-knife",
         "region": "Liurnia", "location": "Black Knife - in the Smouldering Tower"},
        {"acquisition_id": "wrong-region", "entity_id": "er:item:flame",
         "region": "Caelid", "location": "Flame - in the Smouldering Tower"},
        {"acquisition_id": "item-name-only", "entity_id": "er:item:flame",
         "region": "Liurnia", "location": "Flame - inside the Tower"},
        {"acquisition_id": "separate-site", "entity_id": "er:item:flame",
         "region": "Liurnia", "location": "Flame - near the Smouldering River"},
    )
    repository.iter_acquisitions = lambda **kwargs: iter(rows)
    retriever = StructuredRetriever(repository)
    request = SearchRequest("利耶尼亚 火焰 塔")
    matches = retriever.acquisition_keyword_matches(request, ("利耶尼亚", "火焰", "塔"))
    assert [(match.entity_id, match.evidence_ids) for match in matches] == [
        ("er:weapon:black-knife", ("correct",)),
    ]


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


def test_structured_retriever_filters_nested_damage_and_status_fields() -> None:
    retriever = StructuredRetriever(FakeRepository())

    frost = retriever.retrieve(
        SearchRequest("冻伤", filters={"stat_field": "status_buildup.frost"})
    )
    assert [item.entity_id for item in frost] == ["er:item:flame"]
    assert frost[0].matched_fields == ("stat.value",)
    assert "status_buildup.frost" in frost[0].reasons[0]

    magic = retriever.retrieve(
        SearchRequest("魔力攻击力", filters={"stat_field": "damage_types.magic"})
    )
    assert [item.entity_id for item in magic] == ["er:item:flame"]


def test_structured_mechanism_filter_intersects_greatsword_selector() -> None:
    class GreatswordRepository(FakeRepository):
        def __init__(self) -> None:
            super().__init__()
            self.entities.update(
                {
                    "er:weapon:moon": {
                        "entity_id": "er:weapon:moon",
                        "entity_type": "weapon",
                        "name_zh": "暗月大剑",
                        "name_en": "Dark Moon Greatsword",
                        "is_dlc": 0,
                    },
                    "er:weapon:staff": {
                        "entity_id": "er:weapon:staff",
                        "entity_type": "weapon",
                        "name_zh": "魔力手杖",
                        "name_en": "Magic Staff",
                        "is_dlc": 0,
                    },
                }
            )

        def iter_stats(self, *, limit: int | None = None):
            rows = (
                *tuple(super().iter_stats()),
                {
                    "stat_id": "stat:moon",
                    "entity_id": "er:weapon:moon",
                    "context": "shared",
                    "damage_types": {"magic": 50},
                    "status_buildup": None,
                },
                {
                    "stat_id": "stat:staff",
                    "entity_id": "er:weapon:staff",
                    "context": "shared",
                    "damage_types": {"magic": 50},
                    "status_buildup": None,
                },
            )
            yield from rows[:limit] if limit else rows

    result = StructuredRetriever(GreatswordRepository()).retrieve(
        SearchRequest(
            "有魔力攻击力的大剑",
            entity_types=("weapon",),
            filters={"stat_field": "damage_types.magic"},
        )
    )

    assert [item.entity_id for item in result] == ["er:weapon:moon"]
    assert result[0].matched_fields == ("stat.value",)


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

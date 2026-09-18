from __future__ import annotations

from elden_rag.application.crafting_service import CraftingService
from elden_rag.domain.crafting import CraftingLinks


class _SchemaV1Repository:
    build_id = "fixture-v1"
    public_only = False
    manifest = {"profile": "local-full"}

    @staticmethod
    def get_entity(entity_id: str) -> dict[str, str]:
        return {"entity_id": entity_id, "name_zh": "测试物品"}

    @staticmethod
    def counts() -> dict[str, int]:
        return {"entities": 1}


def test_missing_crafting_projection_is_unavailable_not_empty() -> None:
    response = CraftingService(_SchemaV1Repository()).get_crafting_links(
        "er:goods:1"
    )

    assert response.status == "unavailable"
    assert response.relationship_state == "unavailable"
    assert response.total_links == 0
    assert "不是空制作关系" in response.note


def test_crafting_error_state_remains_distinct_in_the_wire_contract() -> None:
    response = CraftingLinks(
        build_id="fixture-v2",
        profile="local-full",
        entity_id="er:goods:1",
        direction="both",
        status="error",
        relationship_state="error",
        total_links=0,
        limit=50,
        note="制作关系计算失败",
    )

    assert response.model_dump(mode="json")["relationship_state"] == "error"

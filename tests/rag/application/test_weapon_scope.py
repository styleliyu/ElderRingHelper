from dataclasses import dataclass
from unittest.mock import Mock

from elden_rag.application.search_planning import _weapon_scope
from elden_rag.retrieval.base import SearchRequest


@dataclass(frozen=True)
class Plan:
    request: SearchRequest


def test_manual_and_detected_types_intersect_before_entity_lookup():
    request = SearchRequest("弓", manual_weapon_types=(50, 51), allowed_entity_ids=frozenset(("kept",)))
    detail = Mock()
    detail.eligible_weapon_types.return_value = frozenset(("kept", "out-of-scope"))
    conditions = {"weapon_types": [50, 53]}
    plan = _weapon_scope(Plan(request), conditions, request, detail)
    detail.eligible_weapon_types.assert_called_once_with([50])
    assert conditions == {"weapon_types": [50, 53]}
    assert plan.request.allowed_entity_ids == frozenset(("kept",))


def test_incompatible_manual_types_do_not_query_an_empty_selection():
    request = SearchRequest("匕首", manual_weapon_types=(50,))
    detail = Mock()
    conditions = {"weapon_types": [1]}
    _weapon_scope(Plan(request), conditions, request, detail)
    assert conditions["issues"]
    detail.eligible_weapon_types.assert_not_called()

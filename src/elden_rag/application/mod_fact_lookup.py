"""Resolve narrowly defined questions to a reviewed fact within one mounted catalog."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Literal

from elden_rag.application.guide_resources import resource_rule
from elden_rag.application.mod_skill_lookup import SkillLookup
from elden_rag.application.mod_upgrade import verified_level_question
from elden_rag.application.moveset_lookup import MovesetLookup
from elden_rag.application.replacement_lookup import ReplacementLookup
from elden_rag.application.smithing_lookup import SmithingLookup
from elden_rag.application.spirit_lookup import SpiritLookup, spirit_description
from elden_rag.domain.mod_items import GuideSmithing, ModItem, ModItemFact
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.planner import QueryPlan, QueryPlanner
from elden_rag.storage.guide_links import GuideLink


LookupKind = Literal[
    "attack_table", "skill_operation", "resource_rule", "replacement", "smithing", "moveset", "spirit_trait",
]


@dataclass(frozen=True, slots=True)
class ReviewedAnswer:
    entity_id: str
    title: str
    fact: ModItemFact
    kind: LookupKind

    def plan(self, request: SearchRequest, planner: QueryPlanner) -> QueryPlan:
        targets = frozenset({self.entity_id})
        if request.allowed_entity_ids is not None:
            targets &= request.allowed_entity_ids
        explicit = replace(request, query=self.title, allowed_entity_ids=targets, automatic_conditions=False)
        lookup = planner.plan(explicit)
        conditions = dict(lookup.diagnostics["query_conditions"])
        conditions["question"] = {"kind": "subject", "subjects": [self.title], "goals": ["detail"]}
        return replace(
            lookup, original_query=request.query, normalized_query=request.query,
            diagnostics={
                **lookup.diagnostics, "query_conditions": conditions,
                "reviewed_lookup": {"kind": self.kind, "entity_id": self.entity_id},
            },
        )


class ModFactLookup:
    def __init__(
        self, *, dataset: str, items: Mapping[str, ModItem], names: Mapping[str, str],
        english: Mapping[str, str | None], links: Iterable[GuideLink], aliases: Mapping[str, Iterable[str]],
        smithing: GuideSmithing | None = None,
    ) -> None:
        self.dataset = dataset
        self.items = items
        self.names = names
        self.english = english
        self.replacements = ReplacementLookup(dataset=dataset, items=items)
        self.smithing = SmithingLookup(items=items, schedule=smithing if dataset == "reforged-guide" else None)
        self.spirits = SpiritLookup(dataset, items, names, english) if dataset == "reforged-guide" else None
        if dataset == "clever-guide":
            aliases = {eid: (row,) if isinstance(row, str) else tuple(row) for eid, row in aliases.items()}
        self.moves = MovesetLookup(dataset, items, names, english, aliases)
        self.skills = SkillLookup(
            dataset=dataset, items=items, names_zh=names, names_en=english, links=links, aliases=aliases,
        )

    def resolve(self, request: SearchRequest) -> ReviewedAnswer | None:
        if (not request.automatic_conditions or request.require_all_terms or request.ignored_conditions
                or request.filters.values() or request.numeric_conditions or request.condition_branches
                or request.stat_context != "any" or request.content_scope != "all" or request.cursor):
            return None
        result = verified_level_question(
            request.query, names=self.names, english=self.english, cards=self.items,
        )
        kind: LookupKind = "attack_table"
        if not result and self.dataset == "clever-guide":
            kind = "moveset"
            result = self.moves.match(request.query)
        if not result:
            kind = "skill_operation"
            result = self.skills.match(request.query)
        if not result:
            kind = "replacement"
            result = self.replacements.match(request.query)
        if not result:
            kind = "smithing"
            result = self.smithing.match(request.query)
        if not result and self.dataset == "reforged-guide":
            kind = "resource_rule"
            result = resource_rule(request.query, self.items)
        if not result and self.spirits:
            kind = "spirit_trait"
            result = self.spirits.match(request.query)
        if not result:
            return None
        entity_id, fact = result
        if entity_id not in self.items:
            return None
        item = self.items[entity_id]
        if fact not in item.facts and not (kind == "spirit_trait" and fact == spirit_description(item)):
            return None
        if request.entity_types and entity_id.split(":")[1] not in request.entity_types:
            return None
        name = self.names[entity_id]
        if not any("\u3400" <= letter <= "\u9fff" for letter in request.query):
            name = self.english.get(entity_id) or name
        return ReviewedAnswer(entity_id, name, fact, kind)

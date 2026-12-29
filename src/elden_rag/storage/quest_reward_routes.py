"""Trace documented predecessors of a reward without guessing a route through a merge."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from elden_rag.domain.p0 import QuestStage, QuestTransition


@dataclass(frozen=True, slots=True)
class RouteCheck:
    stage: QuestStage
    alternatives: tuple[QuestTransition, ...]
    path: tuple[QuestTransition, ...] = ()


class RewardRoutes:
    def __init__(self, stages: dict[str, QuestStage], edges: list[QuestTransition]) -> None:
        self.stages = stages
        self.incoming: dict[str, list[QuestTransition]] = defaultdict(list)
        self.outgoing: dict[str, list[QuestTransition]] = defaultdict(list)
        for edge in edges:
            source = stages.get(edge.from_stage_id)
            target = edge.to_stage_id
            if not source or not target or target not in stages:
                continue
            if not set(edge.condition_ids).issubset(c.condition_id for c in source.conditions):
                continue
            self.incoming[target].append(edge)
            self.outgoing[source.stage_id].append(edge)

    def branches(self, stage_id: str) -> tuple[QuestTransition, ...]:
        return tuple(edge for edge in self.incoming[stage_id]
                     if edge.transition_type != "normal" and edge.from_stage_id != stage_id)

    def checks(self, stage_id: str) -> tuple[RouteCheck, ...]:
        result = []
        path = []
        seen = {stage_id}
        while len(self.incoming[stage_id]) == 1:
            edge = self.incoming[stage_id][0]
            if edge.transition_type != "normal" or edge.from_stage_id in seen:
                break
            path.append(edge)
            stage_id = edge.from_stage_id
            seen.add(stage_id)
            stage = self.stages[stage_id]
            alternatives = tuple(
                other for other in self.outgoing[stage_id]
                if other.transition_type in {"exclusive", "failure", "optional"}
                and other.to_stage_id not in {stage_id, edge.to_stage_id}
            )
            if stage.warning_zh or stage.warning_en or alternatives:
                result.append(RouteCheck(stage, alternatives, tuple(reversed(path))))
            # The choice is a place to review, never a claim that this item is lost.
            if len(self.outgoing[stage_id]) > 1:
                break
        return tuple(reversed(result))

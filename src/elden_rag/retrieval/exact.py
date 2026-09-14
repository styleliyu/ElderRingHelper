"""Exact name and alias retrieval for short, identity-sensitive queries."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from elden_rag.retrieval.base import (
    Candidate,
    SearchRequest,
    coerce_request,
    content_scope_allows,
)
from elden_rag.retrieval.ranking import RankingConfig, load_ranking_config
from elden_rag.storage.repository import ReadOnlyRepository


_ROOT = Path(__file__).resolve().parents[3]


class ExactRetriever:
    """Match one normalized name/alias without fuzzy merging or text fallback."""

    channel = "exact"

    _WEIGHT_BY_ALIAS_TYPE = {
        "name_zh": "exact_name_zh",
        "name_en": "exact_name_en",
        "alias": "exact_alias",
        "shared_alias": "exact_shared_alias",
        "form_alias": "exact_form_alias",
        "evidence_alias": "exact_evidence_alias",
        "entity_anchor": "exact_alias",
        "form_anchor": "exact_form_alias",
    }

    def __init__(
        self,
        repository: ReadOnlyRepository,
        *,
        ranking_config: RankingConfig | None = None,
        ranking_config_path: Path | str | None = None,
        evidence_limit: int = 5,
    ) -> None:
        if evidence_limit < 0 or evidence_limit > 10000:
            raise ValueError("evidence_limit must be between 0 and 10000")
        self.repository = repository
        self.ranking = ranking_config or load_ranking_config(
            ranking_config_path or _ROOT / "config" / "rag" / "ranking.toml"
        )
        self.evidence_limit = evidence_limit

    def retrieve(self, request: SearchRequest | str, **kwargs: Any) -> tuple[Candidate, ...]:
        # P2.2 may provide an entity boundary discovered inside a long query.
        # These are deliberately separate from SearchRequest so the public
        # request contract remains unchanged.
        anchor_entity_ids = tuple(
            dict.fromkeys(str(value) for value in kwargs.pop("anchor_entity_ids", ()) if str(value))
        )
        anchor_kind = str(kwargs.pop("anchor_kind", "entity"))
        anchor_reason = str(kwargs.pop("anchor_reason", "explicit mention anchor"))
        request = coerce_request(request, **kwargs)
        aliases = (
            self.repository.find_alias_matches(request.normalized_query, limit=10000)
            if not anchor_entity_ids
            else ()
        )
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for match in aliases:
            entity = match["entity"]
            if request.entity_types and entity["entity_type"] not in request.entity_types:
                continue
            if not content_scope_allows(entity.get("is_dlc"), request.content_scope):
                continue
            grouped[match["entity_id"]].append(match)

        if anchor_entity_ids:
            # Resolve metadata by stable ID only.  The resolver has already
            # decided that the mention is explicit; this path must not turn a
            # long sentence into a broad substring search.
            for entity_id in anchor_entity_ids:
                entity = self.repository.get_entity(entity_id)
                if entity is None:
                    continue
                if request.entity_types and entity.get("entity_type") not in request.entity_types:
                    continue
                if not content_scope_allows(entity.get("is_dlc"), request.content_scope):
                    continue
                grouped[entity_id].append(
                    {
                        "entity_id": entity_id,
                        "alias": str(entity.get("name_zh") or entity.get("name_en") or entity_id),
                        "alias_type": f"{anchor_kind}_anchor",
                        "entity": entity,
                    }
                )

        candidates: list[Candidate] = []
        for entity_id, matches in grouped.items():
            matches.sort(
                key=lambda item: (
                    -self.ranking.weight(self._WEIGHT_BY_ALIAS_TYPE.get(item["alias_type"], "exact_alias")),
                    item["alias_type"],
                    item["alias"],
                )
            )
            best = matches[0]
            entity = best["entity"]
            fields = tuple(dict.fromkeys(match["alias_type"] for match in matches))
            score = max(
                self.ranking.weight(self._WEIGHT_BY_ALIAS_TYPE.get(match["alias_type"], "exact_alias"))
                for match in matches
            )
            evidence_ids = self._evidence_ids(entity_id)
            matched_values = tuple(dict.fromkeys(str(match["alias"]) for match in matches))
            reasons = tuple(
                f"精确命中 {match['alias_type']}: {match['alias']}" for match in matches
            )
            candidates.append(
                Candidate(
                    entity_id=entity_id,
                    channel=self.channel,
                    matched_fields=fields,
                    raw_score=score,
                    evidence_ids=evidence_ids,
                    build_id=self.repository.build_id,
                    reasons=reasons,
                    diagnostics={
                        "query": request.normalized_query,
                        "matched_values": matched_values,
                        "alias_types": fields,
                        "entity_type": entity["entity_type"],
                        "name_zh": entity.get("name_zh"),
                        "name_en": entity.get("name_en"),
                        "game_id": entity.get("game_id"),
                        "identity_id": entity.get("identity_id"),
                        "form_id": entity.get("form_id"),
                        "identity_primary": entity.get("identity_primary"),
                        "is_dlc": bool(entity["is_dlc"]),
                        "ranking_config_version": self.ranking.config_version,
                        "ranking_config_sha256": self.ranking.sha256,
                        "evidence_count": len(evidence_ids),
                        "admission_class": "hard_anchor",
                        "admission_reason": (
                            anchor_reason if anchor_entity_ids else "explicit exact alias"
                        ),
                        "explicit_anchor": bool(anchor_entity_ids),
                    },
                )
            )
        candidates.sort(key=lambda item: (-item.raw_score, item.entity_id))
        return tuple(candidates[: request.limit])

    def _evidence_ids(self, entity_id: str) -> tuple[str, ...]:
        if self.evidence_limit == 0:
            return ()
        chunks = self.repository.chunks_for_entity(entity_id, limit=self.evidence_limit)
        return tuple(
            str(chunk["evidence_id"])
            for chunk in chunks
            if chunk.get("evidence_id")
        )


__all__ = ["ExactRetriever"]

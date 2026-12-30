"""SQLite FTS5/BM25 retrieval with per-chunk provenance diagnostics."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from elden_rag.retrieval.base import Candidate, SearchRequest, coerce_request, content_scope_allows
from elden_rag.retrieval.ranking import RankingConfig, load_ranking_config
from elden_rag.retrieval.tokenization import lexicon_from_aliases
from elden_rag.config.lexical import LexicalConfig, load_lexical_config
from elden_rag.retrieval.readers import BM25Reader


_ROOT = Path(__file__).resolve().parents[3]


class BM25Retriever:
    """Retrieve linked evidence chunks through the selected P1 FTS5 index."""

    channel = "bm25"

    def __init__(
        self,
        repository: BM25Reader,
        *,
        lexical_config: LexicalConfig | None = None,
        lexical_config_path: Path | str | None = None,
        ranking_config: RankingConfig | None = None,
        ranking_config_path: Path | str | None = None,
        max_scan_rows: int | None = None,
        evidence_limit: int = 12,
    ) -> None:
        if evidence_limit < 1 or evidence_limit > 10000:
            raise ValueError("evidence_limit must be between 1 and 10000")
        self.repository = repository
        self.lexical = lexical_config or load_lexical_config(
            lexical_config_path or _ROOT / "config" / "rag" / "lexical.toml"
        )
        self.ranking = ranking_config or load_ranking_config(
            ranking_config_path or _ROOT / "config" / "rag" / "ranking.toml"
        )
        self.max_scan_rows = (
            self.ranking.bm25_max_scan_rows
            if max_scan_rows is None
            else max_scan_rows
        )
        if self.max_scan_rows < 1 or self.max_scan_rows > 10000:
            raise ValueError("max_scan_rows must be between 1 and 10000")
        self.evidence_limit = evidence_limit
        self.candidate = self.lexical.selected_candidate
        # The frozen cjk-bigram candidate never consults word boundaries, so
        # materializing all aliases here was pure cold-start overhead.
        self.lexicon = (
            ()
            if self.candidate.strategy == "bigram"
            else lexicon_from_aliases(repository.iter_aliases())
        )

    def retrieve(self, request: SearchRequest | str, **kwargs: Any) -> tuple[Candidate, ...]:
        request = coerce_request(request, **kwargs)
        allowed = request.allowed_entity_ids
        if allowed is not None and not allowed:
            return ()
        scope_kwargs = {"allowed_entity_ids": allowed} if allowed is not None else {}
        terms = self.candidate.query_terms(request.normalized_query, lexicon=self.lexicon)
        if not terms:
            return ()
        # An exact identity anchor is a guardrail for BM25, not a second
        # ranking channel: when the complete query is a known name/alias, a
        # text chunk mentioning that name must not leak other linked forms.
        exact_anchor_ids = {
            str(match["entity_id"])
            for match in self.repository.find_alias_matches(
                request.normalized_query, limit=10000,
                entity_types=request.entity_types, content_scope=request.content_scope,
                **scope_kwargs,
            )
            if (not request.entity_types or match["entity"].get("entity_type") in request.entity_types)
            and content_scope_allows(match["entity"].get("is_dlc"), request.content_scope)
        }
        match_query = self._match_query(terms, require_all=request.require_all_terms)
        rows = self.repository.search_chunks_fts(
            match_query, limit=self.max_scan_rows,
            entity_types=request.entity_types, content_scope=request.content_scope,
            entity_ids=tuple(sorted(exact_anchor_ids)),
            **scope_kwargs,
        )
        surface_terms = tuple(
            self._normalize_for_match(term)
            for term in request.normalized_query.split()
            if self._normalize_for_match(term)
        )
        aggregates: dict[str, dict[str, Any]] = {}
        for row in rows:
            entity_id = row.get("matched_entity_id")
            if not entity_id:
                # An unlinked text hit remains a useful FTS diagnostic, but it
                # is not an entity candidate and cannot be shown as a fact.
                continue
            if allowed is not None and entity_id not in allowed:
                continue
            if exact_anchor_ids and str(entity_id) not in exact_anchor_ids:
                continue
            if request.entity_types and row.get("matched_entity_type") not in request.entity_types:
                continue
            if not content_scope_allows(row.get("matched_entity_is_dlc"), request.content_scope):
                continue
            title = str(row.get("title") or "")
            text = str(row.get("text") or "")
            normalized_title = self._normalize_for_match(title)
            normalized_text = self._normalize_for_match(text)
            matched_terms = tuple(
                term for term in terms if term in normalized_title or term in normalized_text
            )
            if request.require_all_terms and set(matched_terms) != set(terms):
                continue
            if not matched_terms:
                continue
            base_score = max(-float(row.get("bm25_score", 0.0)), 0.0)
            title_hit = any(term in normalized_title for term in matched_terms)
            text_hit = any(term in normalized_text for term in matched_terms)
            coverage = len(set(matched_terms)) / len(set(terms))
            surface_matched_terms = tuple(
                term
                for term in surface_terms
                if term in normalized_title or term in normalized_text
            )
            multiplier = self.ranking.weight("bm25_text", 1.0)
            fields: list[str] = []
            if title_hit:
                multiplier = max(multiplier, self.ranking.weight("bm25_title", 1.0))
                fields.append("title")
            if text_hit:
                fields.append("text")
            if row.get("matched_value"):
                fields.append("entity_link")
            if coverage == 1.0 and len(terms) > 1:
                multiplier += self.ranking.weight("bm25_all_terms", 0.0)
                fields.append("all_terms")
            score = (base_score or 1e-9) * multiplier
            current = aggregates.setdefault(
                str(entity_id),
                {
                    "score": 0.0,
                    "matched_fields": set(),
                    "evidence_ids": [],
                    "reasons": [],
                    "matched_terms": set(),
                    "surface_matched_terms": set(),
                    "rows": 0,
                    "best_bm25": float(row.get("bm25_score", 0.0)),
                    "entity_type": row.get("matched_entity_type") or "unknown",
                    "is_dlc": row.get("matched_entity_is_dlc"),
                },
            )
            current["rows"] += 1
            current["score"] = max(float(current["score"]), score)
            current["matched_fields"].update(fields)
            current["matched_terms"].update(matched_terms)
            current["surface_matched_terms"].update(surface_matched_terms)
            current["best_bm25"] = min(current["best_bm25"], float(row.get("bm25_score", 0.0)))
            evidence_id = str(row.get("evidence_id") or row.get("chunk_id"))
            if evidence_id and evidence_id not in current["evidence_ids"]:
                current["evidence_ids"].append(evidence_id)
            reason = f"BM25 命中 {', '.join(fields)}; terms={','.join(matched_terms)}"
            if reason not in current["reasons"]:
                current["reasons"].append(reason)

        candidates: list[Candidate] = []
        for entity_id, aggregate in aggregates.items():
            score = float(aggregate["score"])
            if aggregate["rows"] > 1:
                score += self.ranking.weight("bm25_multiple_chunks", 0.0) * (aggregate["rows"] - 1)
            evidence_ids = tuple(aggregate["evidence_ids"])[: self.evidence_limit]
            candidates.append(
                Candidate(
                    entity_id=entity_id,
                    channel=self.channel,
                    matched_fields=tuple(sorted(aggregate["matched_fields"])),
                    raw_score=score,
                    evidence_ids=evidence_ids,
                    build_id=self.repository.build_id,
                    reasons=tuple(aggregate["reasons"]),
                    diagnostics={
                        "query": request.normalized_query,
                        "entity_type": aggregate["entity_type"],
                        "is_dlc": None if aggregate["is_dlc"] is None else bool(aggregate["is_dlc"]),
                        "query_terms": terms,
                        "exact_anchor_ids": tuple(sorted(exact_anchor_ids)),
                        "matched_terms": tuple(sorted(aggregate["matched_terms"])),
                        "surface_query_terms": surface_terms,
                        "surface_matched_terms": tuple(sorted(aggregate["surface_matched_terms"])),
                        "surface_term_coverage": (
                            len(aggregate["surface_matched_terms"])
                            / len(set(surface_terms))
                            if surface_terms
                            else 0.0
                        ),
                        "row_count": aggregate["rows"],
                        "best_bm25": aggregate["best_bm25"],
                        "lexical_config_version": self.lexical.config_version,
                        "lexical_candidate": self.candidate.candidate_id,
                        "lexical_config_sha256": self.lexical.sha256,
                        "ranking_config_version": self.ranking.config_version,
                        "ranking_config_sha256": self.ranking.sha256,
                        "evidence_count": len(evidence_ids),
                    },
                )
            )
        candidates.sort(key=lambda item: (-item.raw_score, item.entity_id))
        return tuple(candidates[: request.limit])

    def _match_query(self, terms: tuple[str, ...], *, require_all: bool) -> str:
        quoted = tuple('"' + term.replace('"', '""') + '"' for term in terms)
        operator = " AND " if require_all else " OR "
        return operator.join(quoted)

    @staticmethod
    def _normalize_for_match(value: str) -> str:
        # FTS documents are pre-tokenized with whitespace; retaining spaces is
        # useful for Latin aliases while removing them is useful for CJK terms.
        return "".join(value.casefold().split())


__all__ = ["BM25Retriever"]

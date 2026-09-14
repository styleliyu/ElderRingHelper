"""Independent P1 retrieval channels and their stable contracts."""

from elden_rag.retrieval.base import (
    Candidate,
    Channel,
    ContentScope,
    Retriever,
    SearchRequest,
    StatContext,
    StructuredFilters,
    allowed_stat_contexts,
    collect_channel_results,
    content_scope_allows,
    normalize_query,
)
from elden_rag.retrieval.intent import (
    Intent,
    IntentClassifier,
    IntentDecision,
    IntentType,
    QueryIntent,
    QueryRules,
    QueryRulesError,
    classify_intent,
    load_query_rules,
)
from elden_rag.retrieval.mention import MentionMatch, MentionResolution, MentionResolver
from elden_rag.retrieval.planner import (
    CoveragePass,
    QueryPlan,
    QueryPlanner,
    parse_filters,
    parse_query,
    parse_structured_filters,
    plan_query,
)
from elden_rag.retrieval.query import (
    clean_relation_terms,
    contains_cjk,
    has_explicit_separator,
    looks_like_multi_keyword,
    meaningful_terms,
    normalize_user_query,
    split_query_terms,
)
from elden_rag.retrieval.fusion import (
    CandidateFeatures,
    CandidateFusion,
    CandidateMerger,
    FusedCandidate,
    FusionResult,
    RelationLayer,
    candidate_sort_key,
    fuse,
    fuse_candidates,
    merge_candidates,
    rank_candidates,
    relation_layer,
)
from elden_rag.retrieval.evidence_hydrator import (
    EvidenceContract,
    EvidenceHydrator,
    HydrationResult,
    evidence_contract_for_plan,
    evidence_contract_type,
)
from elden_rag.retrieval.folding import (
    DisplayGroup,
    FoldingResult,
    VariantDisplay,
    collapse_candidates,
    collapse_variants,
    fold,
    fold_candidates,
    fold_variants,
)
from elden_rag.retrieval.pagination import (
    Cursor,
    CursorCodec,
    CursorError,
    CursorMismatch,
    GroupedPage,
    Page,
    PageCursor,
    PAGINATION_SCHEMA,
    decode_cursor,
    encode_cursor,
    filter_fingerprint,
    filter_hash,
    paginate,
    paginate_grouped,
    paginate_groups,
    paginate_results,
)

__all__ = [
    "BM25Retriever",
    "Candidate",
    "CandidateFeatures",
    "CandidateFusion",
    "CandidateMerger",
    "Channel",
    "ContentScope",
    "CoveragePass",
    "Cursor",
    "CursorCodec",
    "CursorError",
    "CursorMismatch",
    "DisplayGroup",
    "EmbeddingCache",
    "EmbeddingCandidate",
    "EmbeddingDependencyError",
    "EmbeddingError",
    "EmbeddingModelUnavailable",
    "EmbeddingProtocol",
    "EncodedBatch",
    "ExactRetriever",
    "FoldingResult",
    "EvidenceContract",
    "EvidenceHydrator",
    "HydrationResult",
    "FusedCandidate",
    "FusionResult",
    "GroupedPage",
    "HybridConfig",
    "HybridConfigError",
    "HybridEngine",
    "HybridFusionResult",
    "HybridMode",
    "HybridAdmissionMode",
    "Intent",
    "IntentClassifier",
    "IntentDecision",
    "IntentType",
    "MentionMatch",
    "MentionResolution",
    "MentionResolver",
    "OnnxEmbeddingAdapter",
    "Page",
    "PageCursor",
    "PAGINATION_SCHEMA",
    "QueryIntent",
    "QueryPlan",
    "QueryPlanner",
    "QueryRules",
    "QueryRulesError",
    "RelationLayer",
    "RankingConfig",
    "RankingConfigError",
    "Retriever",
    "SearchRequest",
    "SentenceTransformerEmbeddingAdapter",
    "StatContext",
    "StructuredFilters",
    "StructuredRetriever",
    "VectorRetriever",
    "VariantDisplay",
    "allowed_stat_contexts",
    "candidate_sort_key",
    "collect_channel_results",
    "content_scope_allows",
    "collapse_candidates",
    "collapse_variants",
    "decode_cursor",
    "encode_cursor",
    "filter_fingerprint",
    "filter_hash",
    "fold",
    "fold_candidates",
    "fold_variants",
    "fuse",
    "fuse_candidates",
    "fuse_ranked_candidates",
    "fuse_hard_anchor_candidates",
    "fuse_protected_candidates",
    "candidate_admission_class",
    "classify_intent",
    "clean_relation_terms",
    "contains_cjk",
    "has_explicit_separator",
    "load_query_rules",
    "looks_like_multi_keyword",
    "load_ranking_config",
    "meaningful_terms",
    "merge_candidates",
    "normalize_query",
    "normalize_user_query",
    "paginate",
    "paginate_grouped",
    "paginate_groups",
    "paginate_results",
    "parse_query",
    "parse_filters",
    "parse_structured_filters",
    "plan_query",
    "rank_candidates",
    "relation_layer",
    "split_query_terms",
    "vector_route_allowed",
    "evidence_contract_for_plan",
    "evidence_contract_type",
]


def __getattr__(name: str):
    """Lazily expose channel classes to avoid storage/tokenizer import cycles."""

    if name == "BM25Retriever":
        from elden_rag.retrieval.bm25 import BM25Retriever

        return BM25Retriever
    if name in {
        "EmbeddingCache",
        "EmbeddingCandidate",
        "EmbeddingDependencyError",
        "EmbeddingError",
        "EmbeddingModelUnavailable",
        "EmbeddingProtocol",
        "EncodedBatch",
        "OnnxEmbeddingAdapter",
        "SentenceTransformerEmbeddingAdapter",
    }:
        from elden_rag.retrieval.embedding import (
            EmbeddingCache,
            EmbeddingCandidate,
            EmbeddingDependencyError,
            EmbeddingError,
            EmbeddingModelUnavailable,
            EmbeddingProtocol,
            EncodedBatch,
            OnnxEmbeddingAdapter,
            SentenceTransformerEmbeddingAdapter,
        )

        return {
            "EmbeddingCache": EmbeddingCache,
            "EmbeddingCandidate": EmbeddingCandidate,
            "EmbeddingDependencyError": EmbeddingDependencyError,
            "EmbeddingError": EmbeddingError,
            "EmbeddingModelUnavailable": EmbeddingModelUnavailable,
            "EmbeddingProtocol": EmbeddingProtocol,
            "EncodedBatch": EncodedBatch,
            "OnnxEmbeddingAdapter": OnnxEmbeddingAdapter,
            "SentenceTransformerEmbeddingAdapter": SentenceTransformerEmbeddingAdapter,
        }[name]
    if name == "ExactRetriever":
        from elden_rag.retrieval.exact import ExactRetriever

        return ExactRetriever
    if name in {"RankingConfig", "RankingConfigError", "load_ranking_config"}:
        from elden_rag.retrieval.ranking import RankingConfig, RankingConfigError, load_ranking_config

        return {"RankingConfig": RankingConfig, "RankingConfigError": RankingConfigError, "load_ranking_config": load_ranking_config}[name]
    if name == "StructuredRetriever":
        from elden_rag.retrieval.structured import StructuredRetriever

        return StructuredRetriever
    if name == "VectorRetriever":
        from elden_rag.retrieval.vector import VectorRetriever

        return VectorRetriever
    if name in {
        "HybridConfig",
        "HybridConfigError",
        "HybridEngine",
        "HybridFusionResult",
        "HybridMode",
        "HybridAdmissionMode",
        "fuse_ranked_candidates",
        "fuse_hard_anchor_candidates",
        "fuse_protected_candidates",
        "candidate_admission_class",
        "vector_route_allowed",
    }:
        from elden_rag.retrieval.hybrid import (
            HybridConfig,
            HybridConfigError,
            HybridEngine,
            HybridFusionResult,
            HybridMode,
            HybridAdmissionMode,
            fuse_ranked_candidates,
            fuse_hard_anchor_candidates,
            fuse_protected_candidates,
            candidate_admission_class,
            vector_route_allowed,
        )

        return {
            "HybridConfig": HybridConfig,
            "HybridConfigError": HybridConfigError,
            "HybridEngine": HybridEngine,
            "HybridFusionResult": HybridFusionResult,
            "HybridMode": HybridMode,
            "HybridAdmissionMode": HybridAdmissionMode,
            "fuse_ranked_candidates": fuse_ranked_candidates,
            "fuse_hard_anchor_candidates": fuse_hard_anchor_candidates,
            "fuse_protected_candidates": fuse_protected_candidates,
            "candidate_admission_class": candidate_admission_class,
            "vector_route_allowed": vector_route_allowed,
        }[name]
    raise AttributeError(name)

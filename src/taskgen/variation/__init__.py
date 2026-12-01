"""Variation engine: diversity scheduling, embedding/AST/diff deduplication, and matrix."""

from taskgen.variation.engine import (
    DedupeResult,
    VariationEngine,
    ast_and_diff_similarity,
    cosine_similarity,
    text_embedding_similarity,
)
from taskgen.variation.novelty import (
    NoveltyCheckResult,
    UpstreamContext,
    check_feature_novelty,
    load_upstream_context,
    normalize_track1_task_type,
)

__all__ = [
    "DedupeResult",
    "NoveltyCheckResult",
    "UpstreamContext",
    "VariationEngine",
    "ast_and_diff_similarity",
    "check_feature_novelty",
    "cosine_similarity",
    "load_upstream_context",
    "normalize_track1_task_type",
    "text_embedding_similarity",
]

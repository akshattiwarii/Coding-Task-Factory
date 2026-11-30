"""Variation engine: diversity scheduling, embedding/AST/diff deduplication, and matrix."""

from taskgen.variation.engine import (
    DedupeResult,
    VariationEngine,
    ast_and_diff_similarity,
    cosine_similarity,
    text_embedding_similarity,
)

__all__ = [
    "DedupeResult",
    "VariationEngine",
    "ast_and_diff_similarity",
    "cosine_similarity",
    "text_embedding_similarity",
]

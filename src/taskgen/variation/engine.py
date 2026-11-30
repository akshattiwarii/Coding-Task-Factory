"""Ensure task diversity across type/entity/difficulty and deduplicate similar tasks."""

from __future__ import annotations

import ast
import math
import random
import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from taskgen.schemas import (
    Difficulty,
    DiversityCell,
    RepoMap,
    SolutionPatch,
    TaskSpec,
    TaskType,
)

CONSTRAINT_POOL = [
    "Maintain full backwards compatibility with existing endpoints and tests.",
    "Reject invalid input types and negative values with HTTP 400.",
    "Avoid mutating global state outside the repository/store instance.",
    "Keep time complexity linear or better in collection size.",
    "Validate boundary conditions and empty payloads explicitly.",
]

LIBRARY_CONSTRAINT_POOL = [
    "Maintain full backwards compatibility with existing public APIs, defaults, and tests.",
    "Emit zero Python warnings (warnings are treated as errors in the test suite).",
    "Keep top-level imports lazy so startup import budgets remain unchanged.",
    "Handle boundary cases and invalid parameters with clear standard exceptions.",
    "Ensure new behavior integrates cleanly with existing formatting, parsing, or runner hooks.",
]

TRACK1_TASK_TYPES: list[TaskType] = [
    TaskType.ADD_FEATURE,
    TaskType.ADD_VALIDATION,
    TaskType.REFACTOR,
    TaskType.PERFORMANCE_FIX,
]


@dataclass
class DedupeResult:
    """Outcome of checking a candidate task against previously accepted tasks."""

    is_duplicate: bool
    matched_task_id: str | None
    embedding_similarity: float
    ast_diff_similarity: float


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length float vectors."""
    if not vec_a or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return round(dot / (norm_a * norm_b), 4)


def _token_ngram_similarity(text_a: str, text_b: str) -> float:
    tokens_a = re.findall(r"[a-z0-9_]+", text_a.lower())
    tokens_b = re.findall(r"[a-z0-9_]+", text_b.lower())
    if not tokens_a or not tokens_b:
        return 0.0
    counts_a = Counter(tokens_a)
    counts_b = Counter(tokens_b)
    vocab = sorted(set(counts_a) | set(counts_b))
    vec_a = [float(counts_a[w]) for w in vocab]
    vec_b = [float(counts_b[w]) for w in vocab]
    return cosine_similarity(vec_a, vec_b)


class _EmbeddingBackend:
    """Lazy sentence-transformers embedder with deterministic token-vector fallback."""

    def __init__(self, use_sentence_transformers: bool = True) -> None:
        self._model = None
        self._tried = False
        self._use_st = use_sentence_transformers

    def similarity(self, text_a: str, text_b: str) -> float:
        if self._use_st and not self._tried:
            self._tried = True
            try:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer("all-MiniLM-L6-v2")
            except Exception:
                self._model = None

        if self._model is not None:
            embs = self._model.encode([text_a, text_b], normalize_embeddings=True)
            return cosine_similarity(embs[0].tolist(), embs[1].tolist())
        return _token_ngram_similarity(text_a, text_b)


_EMBEDDER = _EmbeddingBackend(use_sentence_transformers=False)


def text_embedding_similarity(
    text_a: str,
    text_b: str,
    *,
    use_sentence_transformers: bool = False,
) -> float:
    """Compute semantic similarity between two task specs using embeddings or token cosine."""
    if use_sentence_transformers:
        backend = _EmbeddingBackend(use_sentence_transformers=True)
        return backend.similarity(text_a, text_b)
    return _EMBEDDER.similarity(text_a, text_b)


def _extract_added_code_from_diff(diff_text: str) -> str:
    added = []
    for line in diff_text.splitlines():
        if line.startswith("+") and not line.startswith("+++ "):
            added.append(line[1:])
    return "\n".join(added)


def _ast_node_signature(code: str) -> list[str]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return re.findall(r"[A-Za-z_][A-Za-z0-9_]*", code)
    return [type(node).__name__ for node in ast.walk(tree)]


def ast_and_diff_similarity(diff_a: str, diff_b: str) -> float:
    """Combine unified diff sequence similarity with AST structure similarity."""
    if not diff_a.strip() or not diff_b.strip():
        return 0.0
    diff_ratio = SequenceMatcher(None, diff_a, diff_b).ratio()

    added_a = _extract_added_code_from_diff(diff_a)
    added_b = _extract_added_code_from_diff(diff_b)
    ast_a = _ast_node_signature(added_a)
    ast_b = _ast_node_signature(added_b)
    ast_ratio = SequenceMatcher(None, ast_a, ast_b).ratio() if ast_a and ast_b else diff_ratio

    return round(0.6 * diff_ratio + 0.4 * ast_ratio, 4)


class VariationEngine:
    """Plans diverse (task_type, domain_entity, difficulty) combinations and filters duplicates."""

    def __init__(
        self,
        *,
        seed: int = 42,
        embedding_threshold: float = 0.85,
        ast_diff_threshold: float = 0.82,
        use_sentence_transformers: bool = False,
        exclude_bug_fixes: bool = False,
    ) -> None:
        self.rng = random.Random(seed)
        self.embedding_threshold = embedding_threshold
        self.ast_diff_threshold = ast_diff_threshold
        self.use_sentence_transformers = use_sentence_transformers
        self.exclude_bug_fixes = exclude_bug_fixes
        self._accepted: list[tuple[TaskSpec, SolutionPatch]] = []

    @staticmethod
    def _diverse_entities(repo_map: RepoMap) -> list[str]:
        """Order domain entities so consecutive slots cover distinct source modules first."""
        has_routes = any(m.routes for m in repo_map.modules if not m.is_test)
        if has_routes or len(repo_map.domain_entities) <= 8:
            return repo_map.domain_entities or ["core"]

        by_module: list[tuple[int, str, str]] = []
        for mod in repo_map.modules:
            if mod.is_test or Path(mod.path).name.startswith("_"):
                continue
            candidates = [
                c
                for c in mod.classes
                if c.name.lower() in repo_map.domain_entities
                and not c.name.endswith(("InfoDict", "Stdin"))
                and "Enum" not in " ".join(c.bases)
                and "TypedDict" not in " ".join(c.bases)
            ]
            if not candidates:
                candidates = [
                    c for c in mod.classes if c.name.lower() in repo_map.domain_entities
                ]
            if candidates:
                best = max(candidates, key=lambda c: (len(c.methods), c.end_lineno - c.lineno))
                by_module.append((mod.loc, mod.path, best.name.lower()))

        # Prefer rich core Click/library modules first, then vary one module per slot.
        by_module.sort(key=lambda item: (-item[0], item[1]))
        ordered: list[str] = []
        seen: set[str] = set()
        for _, _, ename in by_module:
            if ename not in seen:
                ordered.append(ename)
                seen.add(ename)
        for ename in repo_map.domain_entities:
            if ename not in seen:
                ordered.append(ename)
                seen.add(ename)
        return ordered or ["core"]

    def plan_slot(
        self,
        index: int,
        repo_map: RepoMap,
        task_types: list[TaskType] | None = None,
    ) -> tuple[TaskType, str, Difficulty, str]:
        """Select a varied (task_type, domain_entity, difficulty, constraint) tuple."""
        has_routes = any(m.routes for m in repo_map.modules if not m.is_test)
        if task_types is not None:
            types = list(task_types)
        elif self.exclude_bug_fixes:
            types = list(TRACK1_TASK_TYPES)
        elif not has_routes:
            types = [t for t in TaskType if t != TaskType.ADD_ENDPOINT]
        else:
            types = list(TaskType)
        if not has_routes and TaskType.ADD_ENDPOINT in types and len(types) > 1:
            types = [t for t in types if t != TaskType.ADD_ENDPOINT]

        entities = self._diverse_entities(repo_map)
        difficulties = [Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD]
        pool = CONSTRAINT_POOL if has_routes else LIBRARY_CONSTRAINT_POOL

        t_type = types[(index - 1) % len(types)]
        entity = entities[(index - 1) % len(entities)]
        difficulty = difficulties[(index - 1) % len(difficulties)]
        constraint = pool[(index - 1) % len(pool)]
        return t_type, entity, difficulty, constraint

    @staticmethod
    def _spec_to_text(spec: TaskSpec) -> str:
        reqs = " ".join(f"{r.description} {r.acceptance_criteria}" for r in spec.requirements)
        return f"{spec.title} {spec.task_type.value} {spec.domain_entity} {reqs}"

    def check_duplicate(self, spec: TaskSpec, solution: SolutionPatch) -> DedupeResult:
        """Check whether candidate (spec, solution) duplicates any already-accepted task."""
        cand_text = self._spec_to_text(spec)
        best_emb = 0.0
        best_ast = 0.0
        matched_id: str | None = None

        for prev_spec, prev_sol in self._accepted:
            emb_sim = text_embedding_similarity(
                cand_text,
                self._spec_to_text(prev_spec),
                use_sentence_transformers=self.use_sentence_transformers,
            )
            ast_sim = ast_and_diff_similarity(solution.diff, prev_sol.diff)
            if emb_sim > best_emb or ast_sim > best_ast:
                if emb_sim >= self.embedding_threshold or ast_sim >= self.ast_diff_threshold:
                    matched_id = prev_spec.id
            best_emb = max(best_emb, emb_sim)
            best_ast = max(best_ast, ast_sim)

        is_dup = matched_id is not None
        return DedupeResult(
            is_duplicate=is_dup,
            matched_task_id=matched_id,
            embedding_similarity=round(best_emb, 4),
            ast_diff_similarity=round(best_ast, 4),
        )

    def register_accepted(self, spec: TaskSpec, solution: SolutionPatch) -> None:
        """Record an accepted task in the variation history."""
        self._accepted.append((spec, solution))

    def build_diversity_matrix(self) -> list[DiversityCell]:
        """Compute counts grouped by (task_type, domain_entity, difficulty)."""
        counts: Counter[tuple[TaskType, str, Difficulty]] = Counter()
        for spec, _ in self._accepted:
            counts[(spec.task_type, spec.domain_entity, spec.difficulty)] += 1
        return [
            DiversityCell(
                task_type=k[0],
                domain_entity=k[1],
                difficulty=k[2],
                count=count,
            )
            for k, count in sorted(counts.items(), key=lambda item: (item[0][0].value, item[0][1]))
        ]

    def export_diversity_matrix(self, path: Path) -> list[DiversityCell]:
        """Write diversity_matrix.json and return cells."""
        cells = self.build_diversity_matrix()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "[\n" + ",\n".join(c.model_dump_json(indent=2) for c in cells) + "\n]\n",
            encoding="utf-8",
        )
        return cells

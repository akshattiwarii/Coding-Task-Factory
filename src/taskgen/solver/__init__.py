"""Solver module: generate reference solution diffs and apply unified patches."""

from taskgen.solver.generator import (
    PatchApplyError,
    SolutionGenerationError,
    SolutionSolver,
    apply_unified_diff,
    extract_touched_lines_by_file,
)

__all__ = [
    "PatchApplyError",
    "SolutionGenerationError",
    "SolutionSolver",
    "apply_unified_diff",
    "extract_touched_lines_by_file",
]

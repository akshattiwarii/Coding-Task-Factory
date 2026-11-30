"""Base sandbox runner interface and shared pytest / mutmut output parsers."""

from __future__ import annotations

import re
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Literal

from taskgen.schemas import MutationResult, PytestRunResult, SandboxMode


class SandboxError(RuntimeError):
    """Raised when sandbox execution fails unexpectedly."""


class SandboxUnavailableError(SandboxError):
    """Raised when the requested sandbox runtime (e.g. Docker) is not available."""


_NODE_LINE_RE = re.compile(r"^([^\s]+::[^\s]+)\s+(PASSED|FAILED|ERROR|SKIPPED)\b", re.MULTILINE)
_COUNT_RE = re.compile(r"(\d+)\s+(passed|failed|error|errors|skipped)")


def parse_pytest_output(
    stdout: str,
    stderr: str,
    exit_code: int,
    *,
    run_index: int,
    phase: Literal["base", "solution", "existing"],
    duration_seconds: float,
) -> PytestRunResult:
    """Parse pytest -v output into a structured PytestRunResult."""
    combined = f"{stdout}\n{stderr}"
    node_outcomes: dict[str, str] = {}
    for match in _NODE_LINE_RE.finditer(combined):
        node_outcomes[match.group(1)] = match.group(2)

    counts = {"passed": 0, "failed": 0, "errors": 0}
    lines = combined.splitlines()
    for line in reversed(lines):
        matches = list(_COUNT_RE.finditer(line))
        if matches:
            for match in matches:
                num = int(match.group(1))
                label = match.group(2)
                if label == "passed":
                    counts["passed"] = num
                elif label == "failed":
                    counts["failed"] = num
                elif label in {"error", "errors"}:
                    counts["errors"] = num
            break

    total = counts["passed"] + counts["failed"] + counts["errors"]
    return PytestRunResult(
        run_index=run_index,
        phase=phase,
        exit_code=exit_code,
        passed=counts["passed"],
        failed=counts["failed"],
        errors=counts["errors"],
        total=total,
        duration_seconds=round(duration_seconds, 4),
        stdout=stdout,
        stderr=stderr,
        node_outcomes=node_outcomes,
    )


def parse_mutmut_output(
    stdout: str,
    stderr: str,
    *,
    min_score: float = 0.60,
) -> MutationResult:
    """Parse mutmut run / results output into a MutationResult."""
    combined = f"{stdout}\n{stderr}"

    killed = 0
    survived = 0
    timeout = 0

    summary_match = re.search(
        r"MUTMUT_SUMMARY\s+killed=(\d+)\s+survived=(\d+)\s+timeout=(\d+)",
        combined,
    )
    if summary_match:
        killed = int(summary_match.group(1))
        survived = int(summary_match.group(2))
        timeout = int(summary_match.group(3))
    else:
        emoji_matches = list(
            re.finditer(r"🎉\s*(\d+)\s+⏰\s*(\d+)\s+🤔\s*\d+\s+🙁\s*(\d+)", combined)
        )
        if emoji_matches:
            last = emoji_matches[-1]
            killed = int(last.group(1))
            timeout = int(last.group(2))
            survived = int(last.group(3))
        else:
            killed_m = re.search(r"(?:killed|KILLED)\s*[:=]\s*(\d+)", combined)
            survived_m = re.search(r"(?:survived|SURVIVED)\s*[:=]\s*(\d+)", combined)
            timeout_m = re.search(r"(?:timeout|TIMEOUT)\s*[:=]\s*(\d+)", combined)
            if killed_m:
                killed = int(killed_m.group(1))
            if survived_m:
                survived = int(survived_m.group(1))
            if timeout_m:
                timeout = int(timeout_m.group(1))

    effective_killed = killed + timeout
    total = effective_killed + survived
    if total == 0:
        snippet = combined.strip()[-300:] if combined.strip() else "empty output"
        return MutationResult(
            ran=False,
            total_mutants=0,
            killed=0,
            survived=0,
            timeout=0,
            score=0.0,
            passed_threshold=False,
            summary=f"Failed to parse mutmut output (0 mutants recorded): {snippet}",
        )

    surv_match = re.search(r"SURVIVED_LINES:\s*([^\r\n]+)", combined)
    surv_hint = f" | survived_lines={surv_match.group(1).strip()}" if surv_match else ""
    score = round(effective_killed / total, 4)
    return MutationResult(
        ran=True,
        total_mutants=total,
        killed=killed,
        survived=survived,
        timeout=timeout,
        score=score,
        passed_threshold=score >= min_score,
        summary=(
            f"killed={killed}, timeout={timeout}, survived={survived}, "
            f"total={total}, score={score:.1%} (threshold={min_score:.0%}){surv_hint}"
        ),
    )


class SandboxRunner(ABC):
    """Abstract interface for executing pytest and mutation testing in isolation."""

    mode: SandboxMode

    @abstractmethod
    def check_available(self) -> None:
        """Verify the sandbox backend can run in this environment."""

    @abstractmethod
    def resolve_image_digest(self) -> str:
        """Return the pinned container image digest or local runtime identifier."""

    @abstractmethod
    def run_pytest(
        self,
        workspace_dir: Path,
        test_targets: list[str],
        *,
        run_index: int = 0,
        phase: Literal["base", "solution", "existing"] = "solution",
        timeout_seconds: int = 60,
    ) -> PytestRunResult:
        """Execute pytest against workspace_dir and return structured results."""

    @abstractmethod
    def run_mutation_testing(
        self,
        workspace_dir: Path,
        target_files: list[str],
        test_targets: list[str],
        *,
        touched_lines: dict[str, set[int]] | None = None,
        min_score: float = 0.60,
        timeout_seconds: int = 180,
    ) -> MutationResult:
        """Run mutmut on target_files using test_targets inside the sandbox."""

    @staticmethod
    def _timer() -> float:
        return time.perf_counter()

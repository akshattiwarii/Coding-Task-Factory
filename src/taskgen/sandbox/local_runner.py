"""Local isolated directory sandbox runner (fallback when Docker daemon is unavailable)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Literal

from taskgen.sandbox.base import (
    SandboxError,
    SandboxRunner,
    parse_mutmut_output,
    parse_pytest_output,
)
from taskgen.schemas import MutationResult, PytestRunResult, SandboxMode


class LocalSandboxRunner(SandboxRunner):
    """Runs pytest in a sanitized subprocess against an isolated temporary workspace copy."""

    mode = SandboxMode.LOCAL

    def check_available(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode != 0:
            raise SandboxError("pytest is not installed in the active Python environment.")

    def resolve_image_digest(self) -> str:
        ver = sys.version_info
        return f"local-python-{ver.major}.{ver.minor}.{ver.micro}"

    def run_pytest(
        self,
        workspace_dir: Path,
        test_targets: list[str],
        *,
        run_index: int = 0,
        phase: Literal["base", "solution", "existing"] = "solution",
        timeout_seconds: int = 60,
    ) -> PytestRunResult:
        self.check_available()
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONPATH"] = f"{workspace_dir / 'src'}{os.pathsep}{workspace_dir}"

        cmd = [
            sys.executable,
            "-m",
            "pytest",
            "-v",
            "--tb=short",
            "-o",
            "markers=req: requirement coverage marker",
            "-W",
            "ignore:Unknown pytest.mark:pytest.PytestUnknownMarkWarning",
            *test_targets,
        ]
        start = self._timer()
        try:
            proc = subprocess.run(
                cmd,
                cwd=workspace_dir,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise SandboxError(f"Local pytest timed out after {timeout_seconds}s") from exc

        elapsed = self._timer() - start
        return parse_pytest_output(
            proc.stdout,
            proc.stderr,
            proc.returncode,
            run_index=run_index,
            phase=phase,
            duration_seconds=elapsed,
        )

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
        """Run mutmut locally if POSIX/mutmut is available; otherwise report skipped."""
        if os.name == "nt" or shutil.which("mutmut") is None:
            reason = (
                "mutmut requires Linux/Docker (fork/signal not supported on Windows)"
                if os.name == "nt"
                else "mutmut is not installed locally (install .[full] or use Docker mode)"
            )
            return MutationResult(
                ran=False,
                total_mutants=0,
                score=0.0,
                passed_threshold=False,
                summary=reason,
            )
        paths_arg = ",".join(f for f in target_files if f.endswith(".py"))
        runner_arg = (
            f"{sys.executable} -m pytest -q --tb=no "
            + "-o 'markers=req: requirement coverage marker' "
            + " ".join(test_targets)
        )
        proc = subprocess.run(
            ["mutmut", "run", "--paths-to-mutate", paths_arg, "--runner", runner_arg, "--CI"],
            cwd=workspace_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
        )
        return parse_mutmut_output(proc.stdout, proc.stderr, min_score=min_score)

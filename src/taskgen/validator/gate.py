"""Execution-based verification gate for candidate tasks (Phase 1 & Phase 2)."""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from taskgen.llm import LLMError
from taskgen.sandbox.base import SandboxError, SandboxRunner
from taskgen.schemas import (
    GeneratedTestSuite,
    MutationResult,
    PytestRunResult,
    RejectionReason,
    RejectionRecord,
    RepoMap,
    SandboxMode,
    SolutionPatch,
    TaskSpec,
    ValidationResult,
)
from taskgen.solver import (
    PatchApplyError,
    SolutionGenerationError,
    SolutionSolver,
    apply_unified_diff,
    extract_touched_lines_by_file,
)
from taskgen.testgen import TestGenerationError, TestGenerator


def _copy_repo_to_temp(repo_dir: Path, dest_dir: Path) -> None:
    shutil.copytree(
        repo_dir,
        dest_dir,
        ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", ".pytest_cache", "output"),
    )


def append_rejection_record(rejections_path: Path, record: RejectionRecord) -> None:
    """Append a structured RejectionRecord to rejections.jsonl."""
    rejections_path.parent.mkdir(parents=True, exist_ok=True)
    with rejections_path.open("a", encoding="utf-8") as fh:
        fh.write(record.model_dump_json() + "\n")


def check_runs_consistent(runs: list[PytestRunResult]) -> bool:
    """Return True if all repeated runs succeeded with identical per-test outcomes."""
    if not runs:
        return False
    first = runs[0]
    if first.exit_code != 0 or first.passed == 0 or first.failed > 0 or first.errors > 0:
        return False
    for run in runs[1:]:
        if run.exit_code != first.exit_code:
            return False
        if run.passed != first.passed or run.failed != first.failed or run.errors != first.errors:
            return False
        if run.node_outcomes and first.node_outcomes and run.node_outcomes != first.node_outcomes:
            return False
    return True


class TaskValidator:
    """Verifies tasks by running generated, repeated, and mutation tests in sandboxes."""

    def __init__(self, sandbox: SandboxRunner) -> None:
        self.sandbox = sandbox

    def validate_once(
        self,
        repo_dir: Path,
        spec: TaskSpec,
        solution: SolutionPatch,
        test_suite: GeneratedTestSuite,
        *,
        existing_test_paths: list[str] | None = None,
        repeat_runs: int = 1,
        run_mutation: bool = False,
        min_mutation_score: float = 0.60,
        retries_used: int = 0,
    ) -> ValidationResult:
        """Run full sandbox verification once (base fail -> patch -> N repeat runs -> mutmut)."""
        digest = self.sandbox.resolve_image_digest()

        with tempfile.TemporaryDirectory(prefix=f"taskgen_val_{spec.id}_") as tmp:
            tmp_path = Path(tmp)
            base_dir = tmp_path / "base"
            sol_dir = tmp_path / "solution"
            _copy_repo_to_temp(repo_dir, base_dir)
            _copy_repo_to_temp(repo_dir, sol_dir)

            rel_test_path = Path("tests") / test_suite.test_file_name
            for workspace in (base_dir, sol_dir):
                target_test = workspace / rel_test_path
                target_test.parent.mkdir(parents=True, exist_ok=True)
                target_test.write_text(test_suite.code, encoding="utf-8")

            # 1. Generated tests MUST FAIL on base repo
            try:
                base_run = self.sandbox.run_pytest(
                    base_dir,
                    [rel_test_path.as_posix()],
                    run_index=0,
                    phase="base",
                )
            except SandboxError as exc:
                return ValidationResult(
                    task_id=spec.id,
                    accepted=False,
                    rejection_reason=RejectionReason.SANDBOX_ERROR,
                    rejection_detail=str(exc),
                    retries_used=retries_used,
                    sandbox_mode=self.sandbox.mode,
                    docker_image_digest=digest,
                )

            if base_run.exit_code == 0 or (base_run.failed == 0 and base_run.errors == 0):
                return ValidationResult(
                    task_id=spec.id,
                    accepted=False,
                    rejection_reason=RejectionReason.TESTS_PASSED_ON_BASE,
                    rejection_detail=(
                        f"Generated tests did not fail on base repo (exit={base_run.exit_code}, "
                        f"passed={base_run.passed}, failed={base_run.failed})"
                    ),
                    base_run=base_run,
                    retries_used=retries_used,
                    sandbox_mode=self.sandbox.mode,
                    docker_image_digest=digest,
                )

            if base_run.exit_code == 2 and base_run.failed == 0 and base_run.errors > 0:
                return ValidationResult(
                    task_id=spec.id,
                    accepted=False,
                    rejection_reason=RejectionReason.INVALID_TESTS,
                    rejection_detail=(
                        f"Generated tests failed pytest collection on base repo:\n"
                        f"{base_run.stdout[-1200:]}"
                    ),
                    base_run=base_run,
                    retries_used=retries_used,
                    sandbox_mode=self.sandbox.mode,
                    docker_image_digest=digest,
                )

            # 2. Apply solution.patch
            try:
                apply_unified_diff(sol_dir, solution.diff)
            except PatchApplyError as exc:
                return ValidationResult(
                    task_id=spec.id,
                    accepted=False,
                    rejection_reason=RejectionReason.PATCH_APPLY_FAILED,
                    rejection_detail=str(exc),
                    base_run=base_run,
                    retries_used=retries_used,
                    sandbox_mode=self.sandbox.mode,
                    docker_image_digest=digest,
                )

            # 3. Run generated tests N times (flakiness + pass check)
            sol_runs: list[PytestRunResult] = []
            for run_idx in range(repeat_runs):
                try:
                    run_res = self.sandbox.run_pytest(
                        sol_dir,
                        [rel_test_path.as_posix()],
                        run_index=run_idx,
                        phase="solution",
                    )
                except SandboxError as exc:
                    return ValidationResult(
                        task_id=spec.id,
                        accepted=False,
                        rejection_reason=RejectionReason.SANDBOX_ERROR,
                        rejection_detail=str(exc),
                        base_run=base_run,
                        solution_runs=sol_runs,
                        retries_used=retries_used,
                        sandbox_mode=self.sandbox.mode,
                        docker_image_digest=digest,
                    )
                sol_runs.append(run_res)

                if (
                    run_res.exit_code != 0
                    or run_res.passed == 0
                    or run_res.failed > 0
                    or run_res.errors > 0
                ):
                    return ValidationResult(
                        task_id=spec.id,
                        accepted=False,
                        rejection_reason=RejectionReason.TESTS_FAILED_WITH_SOLUTION,
                        rejection_detail=(
                            f"Run {run_idx + 1}/{repeat_runs} failed after solution patch "
                            f"(exit={run_res.exit_code}, passed={run_res.passed}, "
                            f"failed={run_res.failed}, errors={run_res.errors})\n"
                            f"{run_res.stdout[-1200:]}"
                        ),
                        base_run=base_run,
                        solution_runs=sol_runs,
                        retries_used=retries_used,
                        sandbox_mode=self.sandbox.mode,
                        docker_image_digest=digest,
                    )

            if not check_runs_consistent(sol_runs):
                return ValidationResult(
                    task_id=spec.id,
                    accepted=False,
                    rejection_reason=RejectionReason.FLAKY_TESTS,
                    rejection_detail=(
                        f"Inconsistent outcomes across {repeat_runs} repeated runs: "
                        f"{[r.node_outcomes for r in sol_runs]}"
                    ),
                    base_run=base_run,
                    solution_runs=sol_runs,
                    flaky=True,
                    retries_used=retries_used,
                    sandbox_mode=self.sandbox.mode,
                    docker_image_digest=digest,
                )

            # 4. Run existing baseline tests to ensure no regressions
            existing_run: PytestRunResult | None = None
            existing_files: list[str] = []
            if existing_test_paths:
                existing_files = sorted({p.split("::")[0] for p in existing_test_paths})
                existing_run = self.sandbox.run_pytest(
                    sol_dir,
                    existing_files,
                    run_index=0,
                    phase="existing",
                    timeout_seconds=120,
                )
                if existing_run.exit_code != 0:
                    return ValidationResult(
                        task_id=spec.id,
                        accepted=False,
                        rejection_reason=RejectionReason.EXISTING_TESTS_BROKEN,
                        rejection_detail=(
                            f"Existing tests regressed:\n{existing_run.stdout[-1200:]}"
                        ),
                        base_run=base_run,
                        existing_run=existing_run,
                        solution_runs=sol_runs,
                        retries_used=retries_used,
                        sandbox_mode=self.sandbox.mode,
                        docker_image_digest=digest,
                    )

            # 5. Mutation testing (mutmut) on solution-touched code
            mutation_res: MutationResult | None = None
            if run_mutation:
                touched_lines = extract_touched_lines_by_file(solution.diff)
                test_targets = [rel_test_path.as_posix()]
                try:
                    mutation_res = self.sandbox.run_mutation_testing(
                        sol_dir,
                        solution.files_modified,
                        test_targets,
                        touched_lines=touched_lines,
                        min_score=min_mutation_score,
                    )
                except SandboxError as exc:
                    return ValidationResult(
                        task_id=spec.id,
                        accepted=False,
                        rejection_reason=RejectionReason.MUTATION_RUN_FAILED,
                        rejection_detail=f"Mutation testing failed: {exc}",
                        base_run=base_run,
                        existing_run=existing_run,
                        solution_runs=sol_runs,
                        retries_used=retries_used,
                        sandbox_mode=self.sandbox.mode,
                        docker_image_digest=digest,
                    )
                if not mutation_res.ran and self.sandbox.mode == SandboxMode.DOCKER:
                    return ValidationResult(
                        task_id=spec.id,
                        accepted=False,
                        rejection_reason=RejectionReason.MUTATION_RUN_FAILED,
                        rejection_detail=(
                            "Mutation testing did not produce valid results in Docker mode: "
                            f"{mutation_res.summary}"
                        ),
                        base_run=base_run,
                        existing_run=existing_run,
                        solution_runs=sol_runs,
                        mutation=mutation_res,
                        retries_used=retries_used,
                        sandbox_mode=self.sandbox.mode,
                        docker_image_digest=digest,
                    )
                if mutation_res.ran and not mutation_res.passed_threshold:
                    return ValidationResult(
                        task_id=spec.id,
                        accepted=False,
                        rejection_reason=RejectionReason.LOW_MUTATION_SCORE,
                        rejection_detail=(
                            f"Mutation score {mutation_res.score:.1%} below threshold "
                            f"{min_mutation_score:.0%}: {mutation_res.summary}"
                        ),
                        base_run=base_run,
                        existing_run=existing_run,
                        solution_runs=sol_runs,
                        mutation=mutation_res,
                        retries_used=retries_used,
                        sandbox_mode=self.sandbox.mode,
                        docker_image_digest=digest,
                    )

            return ValidationResult(
                task_id=spec.id,
                accepted=True,
                base_run=base_run,
                existing_run=existing_run,
                solution_runs=sol_runs,
                flaky=False,
                mutation=mutation_res,
                retries_used=retries_used,
                sandbox_mode=self.sandbox.mode,
                docker_image_digest=digest,
            )

    def validate_phase1(
        self,
        repo_dir: Path,
        spec: TaskSpec,
        solution: SolutionPatch,
        test_suite: GeneratedTestSuite,
        existing_test_paths: list[str] | None = None,
    ) -> ValidationResult:
        """Phase 1 gate: single fail-before / pass-after check."""
        return self.validate_once(
            repo_dir,
            spec,
            solution,
            test_suite,
            existing_test_paths=existing_test_paths,
            repeat_runs=1,
            run_mutation=False,
        )

    def validate_with_retries(
        self,
        repo_dir: Path,
        repo_map: RepoMap,
        spec: TaskSpec,
        solver: SolutionSolver,
        testgen: TestGenerator,
        *,
        repeat_runs: int = 3,
        min_mutation_score: float = 0.60,
        max_retries: int = 2,
        rejections_path: Path | None = None,
    ) -> tuple[SolutionPatch | None, GeneratedTestSuite | None, ValidationResult]:
        """Full Phase 2 validation with retry loop and rejection logging."""
        digest = self.sandbox.resolve_image_digest()
        error_feedback: str | None = None
        last_result: ValidationResult | None = None
        last_solution: SolutionPatch | None = None
        last_tests: GeneratedTestSuite | None = None

        for attempt in range(1, max_retries + 2):
            retries_used = attempt - 1
            need_solver = last_solution is None
            need_tests = last_tests is None

            if attempt > 1 and last_result is not None:
                reason = last_result.rejection_reason
                if reason in {
                    RejectionReason.INVALID_PATCH,
                    RejectionReason.PATCH_APPLY_FAILED,
                    RejectionReason.EXISTING_TESTS_BROKEN,
                }:
                    need_solver = True
                elif reason in {
                    RejectionReason.TESTS_PASSED_ON_BASE,
                    RejectionReason.INVALID_TESTS,
                    RejectionReason.MISSING_REQUIREMENT_MARKERS,
                    RejectionReason.LOW_MUTATION_SCORE,
                }:
                    need_tests = True
                elif reason == RejectionReason.TESTS_FAILED_WITH_SOLUTION:
                    detail_txt = last_result.rejection_detail or ""
                    # Blame testgen for collection or fixture errors inside test files.
                    test_collect_err = (
                        ("ERROR collecting tests/" in detail_txt or "fixture '" in detail_txt)
                        and "app.py:" not in detail_txt
                        and "routes.py:" not in detail_txt
                        and "store.py:" not in detail_txt
                    )
                    test_harness_err = "tests/test_task_" in detail_txt and any(
                        tok in detail_txt
                        for tok in (
                            "object has no attribute 'getvalue'",
                            "result.return_value",
                            "result.exception",
                            "standalone_mode",
                        )
                    )
                    if test_collect_err or test_harness_err:
                        need_tests = True
                    else:
                        need_solver = True
                        if attempt >= 3:
                            need_tests = True
                else:
                    need_solver = True
                    need_tests = True

            if need_solver:
                try:
                    solution = solver.solve(
                        repo_dir,
                        repo_map,
                        spec,
                        error_feedback=error_feedback,
                        attempt=attempt,
                    )
                    last_solution = solution
                except (SolutionGenerationError, LLMError) as exc:
                    error_feedback = _normalize_feedback_for_prompt(str(exc))
                    last_result = ValidationResult(
                        task_id=spec.id,
                        accepted=False,
                        rejection_reason=RejectionReason.INVALID_PATCH,
                        rejection_detail=error_feedback,
                        retries_used=retries_used,
                        sandbox_mode=self.sandbox.mode,
                        docker_image_digest=digest,
                    )
                    continue
            else:
                solution = last_solution

            if need_tests:
                try:
                    test_suite = testgen.generate(
                        spec,
                        repo_map,
                        error_feedback=error_feedback,
                        previous_code=last_tests.code if last_tests is not None else None,
                        attempt=attempt,
                    )
                    last_tests = test_suite
                except (TestGenerationError, LLMError) as exc:
                    error_feedback = _normalize_feedback_for_prompt(str(exc))
                    reason = (
                        RejectionReason.MISSING_REQUIREMENT_MARKERS
                        if "req" in error_feedback.lower()
                        else RejectionReason.INVALID_TESTS
                    )
                    last_result = ValidationResult(
                        task_id=spec.id,
                        accepted=False,
                        rejection_reason=reason,
                        rejection_detail=error_feedback,
                        retries_used=retries_used,
                        sandbox_mode=self.sandbox.mode,
                        docker_image_digest=digest,
                    )
                    continue
            else:
                test_suite = last_tests

            assert solution is not None and test_suite is not None

            result = self.validate_once(
                repo_dir,
                spec,
                solution,
                test_suite,
                existing_test_paths=repo_map.existing_tests,
                repeat_runs=repeat_runs,
                run_mutation=True,
                min_mutation_score=min_mutation_score,
                retries_used=retries_used,
            )
            last_result = result
            if result.accepted:
                return solution, test_suite, result

            error_feedback = _normalize_feedback_for_prompt(
                f"Validation failed with {result.rejection_reason}: {result.rejection_detail}"
            )

        assert last_result is not None
        if rejections_path is not None and last_result.rejection_reason is not None:
            append_rejection_record(
                rejections_path,
                RejectionRecord(
                    task_id=spec.id,
                    title=spec.title,
                    task_type=spec.task_type,
                    domain_entity=spec.domain_entity,
                    difficulty=spec.difficulty,
                    reason_code=last_result.rejection_reason,
                    detail=last_result.rejection_detail or "Validation failed",
                    retries_used=last_result.retries_used,
                ),
            )
        return last_solution, last_tests, last_result


def _normalize_feedback_for_prompt(text: str) -> str:
    """Strip volatile pytest timing, temp-dir, and object-address noise for cache stability."""
    cleaned = re.sub(r"\bin\s+\d+\.\d+s\b", "in <TIME>", text)
    cleaned = re.sub(r"taskgen_val_[A-Za-z0-9_-]+", "taskgen_val_<TMP>", cleaned)
    cleaned = re.sub(r"pytest-\d+", "pytest-<N>", cleaned)
    cleaned = re.sub(r"0x[0-9a-fA-F]+", "0x<ADDR>", cleaned)
    cleaned = re.sub(
        r"[A-Za-z]:\\[^\s'\"]*taskgen_val_<TMP>|/tmp/[^\s'\"]*taskgen_val_<TMP>",
        "<TMP_WS>",
        cleaned,
    )
    return cleaned

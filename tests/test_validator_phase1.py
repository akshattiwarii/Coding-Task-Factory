"""End-to-end Phase 1 validator tests (fail-before / pass-after)."""

from __future__ import annotations

from pathlib import Path

from taskgen.analyzer import analyze_repo
from taskgen.llm import LLMClient
from taskgen.proposer import TaskProposer
from taskgen.sandbox import LocalSandboxRunner
from taskgen.schemas import RejectionReason
from taskgen.solver import SolutionSolver
from taskgen.testgen import TestGenerator
from taskgen.validator import TaskValidator

SHOP_APP = Path(__file__).resolve().parents[1] / "examples" / "shop_app"


def test_phase1_validator_accepts_valid_task(tmp_path: Path):
    repo_map = analyze_repo(SHOP_APP)
    llm = LLMClient(cache_dir=tmp_path / "cache", offline=True)

    spec = TaskProposer(llm).propose(repo_map, task_index=1)
    solution = SolutionSolver(llm).solve(SHOP_APP, repo_map, spec)
    suite = TestGenerator(llm).generate(spec, repo_map)

    validator = TaskValidator(LocalSandboxRunner())
    result = validator.validate_phase1(
        SHOP_APP,
        spec,
        solution,
        suite,
        existing_test_paths=repo_map.existing_tests,
    )

    assert result.accepted is True
    assert result.base_run is not None and result.base_run.exit_code != 0
    assert result.solution_runs[0].exit_code == 0
    assert result.existing_run is not None and result.existing_run.exit_code == 0


def test_phase1_validator_rejects_tests_passing_on_base(tmp_path: Path):
    repo_map = analyze_repo(SHOP_APP)
    llm = LLMClient(cache_dir=tmp_path / "cache", offline=True)
    spec = TaskProposer(llm).propose(repo_map, task_index=1)
    solution = SolutionSolver(llm).solve(SHOP_APP, repo_map, spec)

    trivial_llm = LLMClient(
        cache_dir=tmp_path / "trivial_cache",
        offline=True,
        offline_responder=lambda tag, prompt: (
            "import pytest\n\n"
            '@pytest.mark.req("R1")\n'
            "def test_r1():\n    assert True\n\n"
            '@pytest.mark.req("R2")\n'
            "def test_r2():\n    assert True\n"
        ),
    )
    suite = TestGenerator(trivial_llm).generate(spec, repo_map)

    validator = TaskValidator(LocalSandboxRunner())
    result = validator.validate_phase1(SHOP_APP, spec, solution, suite)

    assert result.accepted is False
    assert result.rejection_reason == RejectionReason.TESTS_PASSED_ON_BASE

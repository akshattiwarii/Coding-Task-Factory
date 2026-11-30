"""Unit tests for variation engine, AST/embedding dedupe, and bundle exporter."""

from __future__ import annotations

import json
from pathlib import Path

from taskgen.analyzer import analyze_repo
from taskgen.exporter import build_traceability_rows, export_harbor_task, export_task_bundle
from taskgen.llm import LLMClient
from taskgen.proposer import TaskProposer
from taskgen.schemas import (
    MutationResult,
    PytestRunResult,
    SandboxMode,
    SolutionPatch,
    TaskType,
    ValidationResult,
)
from taskgen.solver import SolutionSolver
from taskgen.testgen import TestGenerator
from taskgen.variation import VariationEngine, ast_and_diff_similarity, text_embedding_similarity

SHOP_APP = Path(__file__).resolve().parents[1] / "examples" / "shop_app"


def test_dedupe_detects_identical_and_near_duplicate_tasks(tmp_path: Path):
    repo_map = analyze_repo(SHOP_APP)
    llm = LLMClient(cache_dir=tmp_path / "cache", offline=True)
    spec1 = TaskProposer(llm).propose(repo_map, task_index=1)
    sol1 = SolutionSolver(llm).solve(SHOP_APP, repo_map, spec1)

    spec2 = TaskProposer(llm).propose(repo_map, task_index=2)
    sol2 = SolutionSolver(llm).solve(SHOP_APP, repo_map, spec2)

    engine = VariationEngine(seed=42)
    engine.register_accepted(spec1, sol1)

    dup_check = engine.check_duplicate(spec1, sol1)
    assert dup_check.is_duplicate is True
    assert dup_check.matched_task_id == spec1.id
    assert dup_check.embedding_similarity >= 0.99
    assert dup_check.ast_diff_similarity >= 0.99

    distinct_check = engine.check_duplicate(spec2, sol2)
    assert distinct_check.is_duplicate is False

    assert text_embedding_similarity("promo discount cart", "promo discount cart") == 1.0
    assert ast_and_diff_similarity(sol1.diff, sol1.diff) == 1.0


def test_variation_diversity_matrix_and_bundle_export(tmp_path: Path):
    repo_map = analyze_repo(SHOP_APP)
    llm = LLMClient(cache_dir=tmp_path / "cache", offline=True)
    spec = TaskProposer(llm).propose(repo_map, task_index=1)
    sol = SolutionSolver(llm).solve(SHOP_APP, repo_map, spec)
    suite = TestGenerator(llm).generate(spec, repo_map)

    engine = VariationEngine(seed=42)
    engine.register_accepted(spec, sol)
    cells = engine.export_diversity_matrix(tmp_path / "diversity_matrix.json")
    assert len(cells) == 1
    assert cells[0].count == 1
    assert (tmp_path / "diversity_matrix.json").exists()

    validation = ValidationResult(
        task_id=spec.id,
        accepted=True,
        base_run=PytestRunResult(run_index=0, phase="base", exit_code=1, failed=3, total=3),
        solution_runs=[
            PytestRunResult(run_index=i, phase="solution", exit_code=0, passed=3, total=3)
            for i in range(3)
        ],
        flaky=False,
        mutation=MutationResult(
            ran=True, total_mutants=10, killed=8, survived=2, score=0.8, passed_threshold=True
        ),
        sandbox_mode=SandboxMode.DOCKER,
        docker_image_digest="python:3.11.11-slim@sha256:example",
    )

    bundle_dir, meta = export_task_bundle(
        tmp_path / "bundles",
        repo_map=repo_map,
        spec=spec,
        solution=sol,
        test_suite=suite,
        validation=validation,
        seed=42,
        model_name=llm.model_name,
        docker_base_image="python:3.11.11-slim",
        baseline_solve_rate=0.5,
    )

    for fname in ("task.md", "base_commit", "solution.patch", "Dockerfile", "metadata.json"):
        assert (bundle_dir / fname).is_file()
    assert (bundle_dir / "tests" / suite.test_file_name).is_file()

    loaded_meta = json.loads((bundle_dir / "metadata.json").read_text(encoding="utf-8"))
    assert loaded_meta["seed"] == 42
    assert loaded_meta["mutation_score"] == 0.8
    assert loaded_meta["repeat_runs"] == 3
    assert len(build_traceability_rows(spec, suite)) == 2
    assert meta.baseline_solve_rate == 0.5
    assert isinstance(SolutionPatch.model_validate(sol.model_dump()), SolutionPatch)


def test_track1_harbor_export_and_feature_variation(tmp_path: Path):
    import tomllib

    from harbor.models.task.config import TaskConfig

    repo_map = analyze_repo(SHOP_APP)
    commit_40 = "a" * 40
    repo_map = repo_map.model_copy(
        update={
            "base_commit": commit_40,
            "repo_url": "https://github.com/pallets/click.git",
            "license_name": "BSD-3-Clause",
        }
    )

    engine = VariationEngine(seed=42, exclude_bug_fixes=True)
    planned_types = [engine.plan_slot(i, repo_map)[0] for i in range(1, 7)]
    assert TaskType.FIX_INJECTED_BUG not in planned_types

    llm = LLMClient(cache_dir=tmp_path / "cache", offline=True)
    spec = TaskProposer(llm).propose(repo_map, task_index=1)
    sol = SolutionSolver(llm).solve(SHOP_APP, repo_map, spec)
    suite = TestGenerator(llm).generate(spec, repo_map)
    validation = ValidationResult(
        task_id=spec.id,
        accepted=True,
        base_run=PytestRunResult(run_index=0, phase="base", exit_code=1, failed=3, total=3),
        solution_runs=[
            PytestRunResult(run_index=i, phase="solution", exit_code=0, passed=3, total=3)
            for i in range(3)
        ],
        mutation=MutationResult(
            ran=True, total_mutants=10, killed=8, survived=2, score=0.8, passed_threshold=True
        ),
        sandbox_mode=SandboxMode.DOCKER,
        docker_image_digest="python@sha256:081075da77b2b55c23c088251026fb69a7b2bf92471e491ff5fd75c192fd38e5",
    )

    harbor_dir = export_harbor_task(
        tmp_path / "harbor_tasks",
        repo_map=repo_map,
        spec=spec,
        solution=sol,
        test_suite=suite,
        validation=validation,
        nop_reward=0.0,
        oracle_reward=1.0,
    )

    assert (harbor_dir / "instruction.md").is_file()
    assert (harbor_dir / "environment" / "Dockerfile").is_file()
    assert (harbor_dir / "solution" / "fix.patch").is_file()
    assert (harbor_dir / "solution" / "solve.sh").is_file()
    assert (harbor_dir / "tests" / "test.sh").is_file()
    assert (harbor_dir / "tests" / "grade.py").is_file()
    assert (harbor_dir / "tests" / "fail_to_pass.json").is_file()
    assert (harbor_dir / "tests" / "pass_to_pass.json").is_file()
    assert b"\r\n" not in (harbor_dir / "solution" / "solve.sh").read_bytes()
    assert b"\r\n" not in (harbor_dir / "tests" / "test.sh").read_bytes()

    instruction = (harbor_dir / "instruction.md").read_text(encoding="utf-8")
    assert "solution.patch" not in instruction
    assert "Requirement-to-Test" not in instruction

    toml_text = (harbor_dir / "task.toml").read_text(encoding="utf-8")
    parsed_toml = tomllib.loads(toml_text)
    assert parsed_toml["metadata"]["base_commit"] == commit_40
    assert parsed_toml["metadata"]["baseline_nop_reward"] == 0.0
    assert parsed_toml["metadata"]["oracle_reward"] == 1.0
    cfg = TaskConfig.model_validate_toml(toml_text)
    assert cfg.metadata["base_commit"] == commit_40

    grade_text = (harbor_dir / "tests" / "grade.py").read_text(encoding="utf-8")
    assert "passed >= total and feat_proc.returncode == 0" in grade_text

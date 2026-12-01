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
    assert "round(passed / total, 4)" in grade_text
    assert "if p2p_failed:" in grade_text


def test_harbor_export_partitions_base_passed_tests_and_grades_fractionally(tmp_path: Path):
    import json
    from unittest.mock import patch

    from taskgen.analyzer import analyze_repo
    from taskgen.exporter import export_harbor_task
    from taskgen.proposer import TaskProposer
    from taskgen.schemas import (
        MutationResult,
        PytestRunResult,
        SandboxMode,
        SolutionPatch,
        ValidationResult,
    )
    from taskgen.testgen import TestGenerator

    repo = tmp_path / "mini_repo"
    repo.mkdir()
    (repo / "app.py").write_text("def greet(name='world'):\n    return name\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_app.py").write_text(
        "from app import greet\ndef test_greet():\n    assert greet() == 'world'\n",
        encoding="utf-8",
    )
    repo_map = analyze_repo(repo).model_copy(
        update={
            "base_commit": "b" * 40,
            "existing_tests": ["tests/test_app.py::test_greet"],
        }
    )
    llm = LLMClient(cache_dir=tmp_path / "c", offline=True)
    spec = TaskProposer(llm).propose(repo_map, task_index=1)
    suite = TestGenerator(llm).generate(spec, repo_map)
    feat_names = sorted(suite.test_requirement_map.keys())
    sol = SolutionPatch(
        task_id=spec.id,
        diff=(
            "--- a/app.py\n+++ b/app.py\n@@ -1,2 +1,2 @@\n"
            "-def greet(name='world'):\n"
            "+def greet(name='world', upper=False):\n"
            "     return name\n"
        ),
        files_modified=["app.py"],
        summary="Add upper flag",
        model_name="offline",
    )
    # Mark first test passed on base (backwards-compat) and remaining tests failed on base.
    node_outcomes = {f"tests/test_{spec.id}.py::{feat_names[0]}": "PASSED"}
    for extra in feat_names[1:]:
        node_outcomes[f"tests/test_{spec.id}.py::{extra}"] = "FAILED"

    val = ValidationResult(
        task_id=spec.id,
        accepted=True,
        base_run=PytestRunResult(
            run_index=0,
            phase="base",
            exit_code=1,
            passed=1,
            failed=max(1, len(feat_names) - 1),
            total=len(feat_names),
            node_outcomes=node_outcomes,
        ),
        solution_runs=[
            PytestRunResult(
                run_index=0,
                phase="solution",
                exit_code=0,
                passed=len(feat_names),
                total=len(feat_names),
            )
        ],
        mutation=MutationResult(
            ran=True, total_mutants=4, killed=4, survived=0, score=1.0, passed_threshold=True
        ),
        sandbox_mode=SandboxMode.DOCKER,
    )
    harbor_dir = export_harbor_task(
        tmp_path / "harbor_out",
        repo_map=repo_map,
        spec=spec,
        solution=sol,
        test_suite=suite,
        validation=val,
        nop_reward=0.0,
        oracle_reward=1.0,
    )
    f2p = json.loads((harbor_dir / "tests" / "fail_to_pass.json").read_text(encoding="utf-8"))
    p2p = json.loads((harbor_dir / "tests" / "pass_to_pass.json").read_text(encoding="utf-8"))
    if len(feat_names) > 1:
        assert f"tests/test_feature_{spec.id}.py::{feat_names[0]}" in p2p
        assert f"tests/test_feature_{spec.id}.py::{feat_names[0]}" not in f2p
        assert f"tests/test_feature_{spec.id}.py::{feat_names[1]}" in f2p

    # Exercise grade.py directly against synthetic XML outcomes (fractional, 0.0 on p2p failure).
    import importlib.util

    spec_mod = importlib.util.spec_from_file_location(
        "grade_mod", harbor_dir / "tests" / "grade.py"
    )
    assert spec_mod and spec_mod.loader
    grade_mod = importlib.util.module_from_spec(spec_mod)
    spec_mod.loader.exec_module(grade_mod)
    grade_mod.TESTS_DIR = harbor_dir / "tests"
    grade_mod.APP_DIR = repo
    grade_mod.VERIFIER_DIR = tmp_path / "verifier_logs"
    xml_out = tmp_path / "feature_junit.xml"
    xml_out.write_text(
        "<testsuite>"
        + f"<testcase name=\"{feat_names[0]}\"/>"
        + (f"<testcase name=\"{feat_names[1]}\"/>" if len(feat_names) > 1 else "")
        + "".join(
            f"<testcase name=\"{n}\"><failure message=\"fail\"/></testcase>"
            for n in feat_names[2:]
        )
        + "</testsuite>",
        encoding="utf-8",
    )

    class _Proc:
        def __init__(self, rc=0):
            self.returncode = rc
            self.stdout = ""
            self.stderr = ""

    with patch("subprocess.run", side_effect=[_Proc(0), _Proc(1)]), patch.object(
        grade_mod, "Path", wraps=Path
    ) as pat_cls:
        pat_cls.side_effect = lambda p: xml_out if p == "/tmp/feature_junit.xml" else Path(p)
        grade_mod.main()
    reward_data = json.loads((grade_mod.VERIFIER_DIR / "reward.json").read_text(encoding="utf-8"))
    assert all(
        isinstance(v, int | float) and not isinstance(v, bool)
        for v in reward_data.values()
    )
    if len(feat_names) > 2:
        assert reward_data["reward"] == round(1 / (len(feat_names) - 1), 4)
        assert 0.0 < reward_data["reward"] < 1.0


def test_feature_novelty_checker_rejects_base_upstream_and_private_tasks(tmp_path: Path):
    from taskgen.analyzer import analyze_repo
    from taskgen.schemas import Difficulty, Requirement, TaskSpec, TaskType
    from taskgen.variation import UpstreamContext, check_feature_novelty

    repo = tmp_path / "click_like"
    repo.mkdir()
    (repo / "core.py").write_text(
        "class Context:\n"
        "    _depth: int = 0\n"
        "    def get_parameter_source(self, name: str) -> str:\n"
        "        return 'DEFAULT'\n",
        encoding="utf-8",
    )
    (repo / "shell.py").write_text(
        "class BashComplete:\n"
        "    def source(self) -> str:\n"
        "        return 'ok'\n",
        encoding="utf-8",
    )
    repo_map = analyze_repo(repo)
    upstream = UpstreamContext(
        upstream_ref="origin/main",
        commit_subjects=["Add context_settings parameter to CliRunner.invoke (#3896)"],
        added_symbols_by_file={"core.py": {"spec"}, "testing.py": {"context_settings"}},
        added_all_symbols={"spec", "context_settings"},
    )

    base_dup = TaskSpec(
        id="task_001_dup_base",
        title="Add get_parameter_source method to Context",
        task_type=TaskType.ADD_FEATURE,
        domain_entity="context",
        difficulty=Difficulty.MEDIUM,
        requirements=[
            Requirement(
                id="R1",
                description="Add method get_parameter_source to Context",
                acceptance_criteria="returns source",
            )
        ],
        acceptance_criteria=["works"],
        files_likely_touched=["core.py"],
    )
    res_base = check_feature_novelty(base_dup, repo_map, repo_dir=repo, upstream=upstream)
    assert not res_base.is_novel
    assert res_base.reason_code == "FEATURE_ALREADY_EXISTS"

    up_dup = TaskSpec(
        id="task_002_dup_up",
        title="Add context_settings parameter to CliRunner.invoke",
        task_type=TaskType.ADD_FEATURE,
        domain_entity="clirunner",
        difficulty=Difficulty.MEDIUM,
        requirements=[
            Requirement(
                id="R1",
                description="Add context_settings parameter to CliRunner.invoke",
                acceptance_criteria="passes settings",
            )
        ],
        acceptance_criteria=["works"],
        files_likely_touched=["testing.py"],
    )
    res_up = check_feature_novelty(up_dup, repo_map, repo_dir=repo, upstream=upstream)
    assert not res_up.is_novel
    assert res_up.reason_code == "FEATURE_ALREADY_EXISTS"

    priv_only = TaskSpec(
        id="task_012_priv",
        title="Cache bash version check internally",
        task_type=TaskType.PERFORMANCE_FIX,
        domain_entity="bashcomplete",
        difficulty=Difficulty.HARD,
        requirements=[
            Requirement(
                id="R1",
                description=(
                    "Introduce a class-level boolean attribute _version_checked in BashComplete"
                ),
                acceptance_criteria="cached",
            )
        ],
        acceptance_criteria=["faster"],
        files_likely_touched=["shell.py"],
    )
    res_priv = check_feature_novelty(
        priv_only, repo_map, repo_dir=repo, upstream=upstream, exclude_private_internals=True
    )
    assert not res_priv.is_novel
    assert res_priv.reason_code == "NON_FEATURE_TASK"

    genuine = TaskSpec(
        id="task_003_depth",
        title="Add a public depth property to Context",
        task_type=TaskType.ADD_FEATURE,
        domain_entity="context",
        difficulty=Difficulty.EASY,
        requirements=[
            Requirement(
                id="R1",
                description="Add a public read-only property depth to Context",
                acceptance_criteria="0 for root",
            )
        ],
        acceptance_criteria=["0 for root"],
        files_likely_touched=["core.py"],
    )
    res_ok = check_feature_novelty(
        genuine, repo_map, repo_dir=repo, upstream=upstream, exclude_private_internals=True
    )
    assert res_ok.is_novel


def test_harbor_export_normalizes_local_and_ssh_repo_urls(tmp_path: Path):
    import tomllib

    from taskgen.analyzer.parser import normalize_repo_url
    from taskgen.exporter import export_harbor_task
    from taskgen.schemas import (
        Difficulty,
        GeneratedTestSuite,
        ModuleInfo,
        PytestRunResult,
        RepoMap,
        Requirement,
        SandboxMode,
        SolutionPatch,
        TaskSpec,
        TaskType,
        ValidationResult,
    )

    assert (
        normalize_repo_url("git@github.com:pallets/click.git")
        == "https://github.com/pallets/click.git"
    )
    assert (
        normalize_repo_url("ssh://git@github.com/colinhacks/zod.git")
        == "https://github.com/colinhacks/zod.git"
    )
    assert normalize_repo_url(r"C:/Users/Akshat/repos/click") is None
    assert normalize_repo_url("./repos/click") is None

    commit_40 = "c" * 40
    repo_map = RepoMap(
        repo_name="click",
        root_path=str(tmp_path / "click"),
        base_commit=commit_40,
        repo_url=r"C:/Users/Akshat/Hackathon/.\repos\click",
        python_files=1,
        total_loc=10,
        modules=[ModuleInfo(path="src/click/core.py", loc=10)],
        existing_tests=["tests/test_core.py::test_ok"],
    )
    spec = TaskSpec(
        id="task_999_url",
        title="Add depth property to Context",
        task_type=TaskType.ADD_FEATURE,
        domain_entity="context",
        difficulty=Difficulty.EASY,
        requirements=[
            Requirement(
                id="R1",
                description="Add depth property to Context",
                acceptance_criteria="Returns zero at root context",
            )
        ],
        acceptance_criteria=["Returns zero at root context"],
        files_likely_touched=["src/click/core.py"],
    )
    suite = GeneratedTestSuite(
        task_id=spec.id,
        test_file_name="test_feature_task_999_url.py",
        code="# Covers: R1\ndef test_depth():\n    assert 1 == 1\n",
        covered_requirement_ids=["R1"],
        test_requirement_map={"test_depth": ["R1"]},
        model_name="offline",
    )
    sol = SolutionPatch(
        task_id=spec.id,
        diff="--- a/src/click/core.py\n+++ b/src/click/core.py\n@@ -1 +1 @@\n-a\n+b\n",
        files_modified=["src/click/core.py"],
        summary="Update",
        model_name="offline",
    )
    val = ValidationResult(
        task_id=spec.id,
        accepted=True,
        base_run=PytestRunResult(
            run_index=0,
            phase="base",
            exit_code=1,
            passed=0,
            failed=1,
            total=1,
            node_outcomes={"tests/test_feature_task_999_url.py::test_depth": "FAILED"},
        ),
        solution_runs=[
            PytestRunResult(run_index=0, phase="solution", exit_code=0, passed=1, total=1)
        ],
        sandbox_mode=SandboxMode.DOCKER,
    )

    harbor_dir = export_harbor_task(
        tmp_path / "harbor",
        repo_map=repo_map,
        spec=spec,
        solution=sol,
        test_suite=suite,
        validation=val,
    )
    dockerfile = (harbor_dir / "environment" / "Dockerfile").read_text(encoding="utf-8")
    assert "git clone https://github.com/pallets/click.git /app" in dockerfile
    toml_data = tomllib.loads((harbor_dir / "task.toml").read_text(encoding="utf-8"))
    assert toml_data["metadata"]["repository"] == "https://github.com/pallets/click.git"


def test_novelty_rejects_private_cache_attrs_and_variation_caps_module_families():
    from taskgen.schemas import (
        Difficulty,
        ModuleInfo,
        RepoMap,
        Requirement,
        SolutionPatch,
        TaskSpec,
        TaskType,
    )
    from taskgen.variation import VariationEngine, check_feature_novelty

    repo_map = RepoMap(
        repo_name="click",
        root_path=".",
        base_commit="c" * 40,
        python_files=3,
        total_loc=3500,
        modules=[
            ModuleInfo(path="src/click/core.py", loc=3000),
            ModuleInfo(path="src/click/exceptions.py", loc=350),
            ModuleInfo(path="src/click/types.py", loc=150),
        ],
        domain_entities=["context", "argument", "clickexception", "badoptionusage", "choice"],
    )

    cached_spec = TaskSpec(
        id="task_008_argument_help_caching",
        title="Add memoization for Argument help records",
        task_type=TaskType.PERFORMANCE_FIX,
        domain_entity="argument",
        difficulty=Difficulty.MEDIUM,
        requirements=[
            Requirement(
                id="R1",
                description="Add a memoize_help_record boolean parameter to Argument.__init__",
                acceptance_criteria="Constructor accepts memoize_help_record",
            ),
            Requirement(
                id="R2",
                description=(
                    "Implement a caching mechanism in Argument.get_help_record that stores "
                    "the result in a private _cached_help_record attribute"
                ),
                acceptance_criteria="Cached value returned cleanly",
            ),
        ],
        acceptance_criteria=["Caching works cleanly"],
        files_likely_touched=["src/click/core.py"],
    )
    res_cache = check_feature_novelty(
        cached_spec, repo_map, exclude_private_internals=True
    )
    assert not res_cache.is_novel
    assert res_cache.reason_code == "NON_FEATURE_TASK"

    engine = VariationEngine(exclude_bug_fixes=True)
    exc_spec = TaskSpec(
        id="task_005_hint",
        title="Add optional hint support to ClickException",
        task_type=TaskType.ADD_FEATURE,
        domain_entity="clickexception",
        difficulty=Difficulty.MEDIUM,
        requirements=[
            Requirement(
                id="R1",
                description="Add optional hint parameter to ClickException.__init__",
                acceptance_criteria="Displays hint in show()",
            )
        ],
        acceptance_criteria=["Displays hint in show()"],
        files_likely_touched=["src/click/exceptions.py"],
    )
    exc_sol = SolutionPatch(
        task_id="task_005_hint",
        diff="--- a/src/click/exceptions.py\n+++ b/src/click/exceptions.py\n@@ -1 +1 @@\n-a\n+b\n",
        files_modified=["src/click/exceptions.py"],
        summary="Add hint",
        model_name="offline",
    )
    engine.register_accepted(exc_spec, exc_sol)

    dup_exc_spec = TaskSpec(
        id="task_010_suggestion",
        title="Add suggested_usage support to BadOptionUsage",
        task_type=TaskType.ADD_VALIDATION,
        domain_entity="badoptionusage",
        difficulty=Difficulty.EASY,
        requirements=[
            Requirement(
                id="R1",
                description="Add suggested_usage parameter to BadOptionUsage.__init__",
                acceptance_criteria="Renders suggested usage",
            )
        ],
        acceptance_criteria=["Renders suggested usage"],
        files_likely_touched=["src/click/exceptions.py"],
    )
    dup_exc_sol = SolutionPatch(
        task_id="task_010_suggestion",
        diff="--- a/src/click/exceptions.py\n+++ b/src/click/exceptions.py\n@@ -2 +2 @@\n-x\n+y\n",
        files_modified=["src/click/exceptions.py"],
        summary="Add suggestion",
        model_name="offline",
    )
    dedupe = engine.check_duplicate(dup_exc_spec, dup_exc_sol, repo_map=repo_map)
    assert dedupe.is_duplicate
    assert dedupe.matched_task_id == "task_005_hint"

    from taskgen.variation import normalize_track1_task_type

    mislabeled_feat = TaskSpec(
        id="task_024_argument_transform_hook",
        title="Add a transform hook to Argument for post-processing",
        task_type=TaskType.REFACTOR,
        domain_entity="argument",
        difficulty=Difficulty.HARD,
        requirements=[
            Requirement(
                id="R1",
                description="Add a transform parameter to Argument.__init__",
                acceptance_criteria="Accepts transform hook",
            )
        ],
        acceptance_criteria=["Accepts transform hook"],
        files_likely_touched=["src/click/core.py"],
    )
    relabeled = normalize_track1_task_type(mislabeled_feat)
    assert relabeled.task_type == TaskType.ADD_FEATURE


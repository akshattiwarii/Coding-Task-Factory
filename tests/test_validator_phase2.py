"""Phase 2 validator tests: flakiness check, mutmut parsing, retry loop, and rejections.jsonl."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from taskgen.analyzer import analyze_repo
from taskgen.llm import LLMClient
from taskgen.proposer import TaskProposer
from taskgen.sandbox import LocalSandboxRunner, SandboxRunner, parse_mutmut_output
from taskgen.schemas import MutationResult, PytestRunResult, RejectionReason, SandboxMode
from taskgen.solver import SolutionSolver
from taskgen.testgen import TestGenerator
from taskgen.validator import TaskValidator

SHOP_APP = Path(__file__).resolve().parents[1] / "examples" / "shop_app"


def test_parse_mutmut_output_emoji_and_ascii_formats():
    emoji_out = "10/12  🎉 8  ⏰ 1  🤔 0  🙁 3  🔇 0"
    res1 = parse_mutmut_output(emoji_out, "", min_score=0.60)
    assert res1.ran is True
    assert res1.killed == 8
    assert res1.timeout == 1
    assert res1.survived == 3
    assert res1.score == 0.75
    assert res1.passed_threshold is True

    ascii_out = "MUTMUT_SUMMARY killed=4 survived=6 timeout=0"
    res2 = parse_mutmut_output(ascii_out, "", min_score=0.60)
    assert res2.ran is True
    assert res2.score == 0.4
    assert res2.passed_threshold is False


class _FlakySandbox(SandboxRunner):
    """Test double that fails on base, passes run 0, and fails run 1."""

    mode = SandboxMode.LOCAL

    def check_available(self) -> None:
        return None

    def resolve_image_digest(self) -> str:
        return "mock-digest"

    def run_pytest(
        self,
        workspace_dir: Path,
        test_targets: list[str],
        *,
        run_index: int = 0,
        phase: Literal["base", "solution", "existing"] = "solution",
        timeout_seconds: int = 60,
    ) -> PytestRunResult:
        if phase == "base":
            return PytestRunResult(
                run_index=run_index,
                phase="base",
                exit_code=1,
                passed=0,
                failed=1,
                total=1,
                node_outcomes={"test::a": "FAILED"},
            )
        if phase == "solution" and run_index == 1:
            return PytestRunResult(
                run_index=run_index,
                phase="solution",
                exit_code=0,
                passed=1,
                failed=0,
                total=1,
                node_outcomes={"test::b": "PASSED"},
            )
        return PytestRunResult(
            run_index=run_index,
            phase=phase,
            exit_code=0,
            passed=1,
            failed=0,
            total=1,
            node_outcomes={"test::a": "PASSED"},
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
        return MutationResult(
            ran=True,
            total_mutants=10,
            killed=8,
            survived=2,
            score=0.8,
            passed_threshold=True,
        )


def test_validator_detects_flaky_outcomes_across_repeats(tmp_path: Path):
    repo_map = analyze_repo(SHOP_APP)
    llm = LLMClient(cache_dir=tmp_path / "cache", offline=True)
    spec = TaskProposer(llm).propose(repo_map, task_index=1)
    solution = SolutionSolver(llm).solve(SHOP_APP, repo_map, spec)
    suite = TestGenerator(llm).generate(spec, repo_map)

    validator = TaskValidator(_FlakySandbox())
    result = validator.validate_once(
        SHOP_APP,
        spec,
        solution,
        suite,
        repeat_runs=3,
        run_mutation=False,
    )
    assert result.accepted is False
    assert result.flaky is True
    assert result.rejection_reason == RejectionReason.FLAKY_TESTS


def test_validator_retry_loop_recovers_on_second_attempt(tmp_path: Path):
    repo_map = analyze_repo(SHOP_APP)
    llm = LLMClient(cache_dir=tmp_path / "cache", offline=True)
    spec = TaskProposer(llm).propose(repo_map, task_index=2)

    validator = TaskValidator(LocalSandboxRunner())
    solution, suite, result = validator.validate_with_retries(
        SHOP_APP,
        repo_map,
        spec,
        SolutionSolver(llm),
        TestGenerator(llm),
        repeat_runs=3,
        max_retries=2,
        rejections_path=tmp_path / "rejections.jsonl",
    )

    assert result.accepted is True
    assert result.retries_used == 1
    assert len(result.solution_runs) == 3
    assert solution is not None and suite is not None
    assert not (tmp_path / "rejections.jsonl").exists()


def test_validator_logs_rejection_after_exhausting_retries(tmp_path: Path):
    repo_map = analyze_repo(SHOP_APP)
    llm = LLMClient(cache_dir=tmp_path / "cache", offline=True)
    spec = TaskProposer(llm).propose(repo_map, task_index=4)
    rejections = tmp_path / "rejections.jsonl"

    validator = TaskValidator(LocalSandboxRunner())
    _, _, result = validator.validate_with_retries(
        SHOP_APP,
        repo_map,
        spec,
        SolutionSolver(llm),
        TestGenerator(llm),
        repeat_runs=3,
        max_retries=1,
        rejections_path=rejections,
    )

    assert result.accepted is False
    assert result.rejection_reason == RejectionReason.TESTS_PASSED_ON_BASE
    assert rejections.exists()
    record = json.loads(rejections.read_text(encoding="utf-8").strip())
    assert record["task_id"] == "task_004_weak_test_candidate"
    assert record["reason_code"] == "TESTS_PASSED_ON_BASE"


class _DockerFailedMutmutSandbox(_FlakySandbox):
    """Docker-mode sandbox double whose tests pass but mutmut produces ran=False."""

    mode = SandboxMode.DOCKER

    def run_pytest(
        self,
        workspace_dir: Path,
        test_targets: list[str],
        *,
        run_index: int = 0,
        phase: Literal["base", "solution", "existing"] = "solution",
        timeout_seconds: int = 60,
    ) -> PytestRunResult:
        return super().run_pytest(
            workspace_dir,
            test_targets,
            run_index=0,
            phase=phase,
            timeout_seconds=timeout_seconds,
        )

    def run_mutation_testing(
        self,
        workspace_dir: Path,
        target_files: list[str],
        test_targets: list[str],
        *,
        touched_lines: dict[str, set[int]] | None = None,
        min_score: float = 0.60,
        timeout_seconds: int = 240,
    ) -> MutationResult:
        return parse_mutmut_output("", "Unicode error or mutmut crash")


def test_docker_mode_rejects_when_mutation_run_fails(tmp_path: Path):
    repo_map = analyze_repo(SHOP_APP)
    llm = LLMClient(cache_dir=tmp_path / "cache", offline=True)
    spec = TaskProposer(llm).propose(repo_map, task_index=1)
    solution = SolutionSolver(llm).solve(SHOP_APP, repo_map, spec)
    suite = TestGenerator(llm).generate(spec, repo_map)

    validator = TaskValidator(_DockerFailedMutmutSandbox())
    result = validator.validate_once(
        SHOP_APP,
        spec,
        solution,
        suite,
        repeat_runs=3,
        run_mutation=True,
    )
    assert result.accepted is False
    assert result.rejection_reason == RejectionReason.MUTATION_RUN_FAILED
    assert "did not produce valid results" in (result.rejection_detail or "")


def test_docker_runner_uses_utf8_decoding_and_container_env(tmp_path: Path, monkeypatch):
    import subprocess

    from taskgen.sandbox.docker_runner import DockerSandboxRunner

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")

    captured: list[dict] = []

    class _FakeProc:
        def __init__(self, stdout: str, stderr: str = "", returncode: int = 0) -> None:
            self.stdout = stdout
            self.stderr = stderr
            self.returncode = returncode

    def _fake_run(cmd, **kwargs):
        captured.append({"cmd": cmd, **kwargs})
        return _FakeProc("MUTMUT_SUMMARY killed=8 survived=2 timeout=0\n🎉 8 🙁 2\ufffd\n")

    runner = DockerSandboxRunner()
    monkeypatch.setattr(runner, "_docker", lambda: "docker")
    monkeypatch.setattr(runner, "check_available", lambda: None)
    monkeypatch.setattr(runner, "_ensure_env_image", lambda _: "taskgen-env:test")
    monkeypatch.setattr(subprocess, "run", _fake_run)

    res = runner.run_mutation_testing(ws, ["app.py"], ["tests/test_app.py"], min_score=0.60)
    assert res.ran is True
    assert res.score == 0.8
    assert len(captured) == 1
    call = captured[0]
    assert call["encoding"] == "utf-8"
    assert call["errors"] == "replace"
    assert call["env"]["PYTHONUTF8"] == "1"
    assert call["env"]["PYTHONIOENCODING"] == "utf-8"
    assert "PYTHONUTF8=1" in call["cmd"]
    assert "PYTHONIOENCODING=utf-8" in call["cmd"]

    import base64
    import re

    m = re.search(r"base64\.b64decode\('([^']+)'\)", call["cmd"][-1])
    assert m is not None
    inner_script = base64.b64decode(m.group(1)).decode("utf-8")
    assert "_run_mutmut.py" in inner_script
    assert "tomllib.load" in inner_script
    assert "MUTMUT_NO_CACHE" in inner_script


def test_normalize_feedback_strips_timing_and_temp_paths():
    from taskgen.validator.gate import _normalize_feedback_for_prompt

    a = (
        "Run 1/3 failed in C:\\Temp\\taskgen_val_ab12cd\\base at 0x7f12ab:\n"
        "== 1 failed, 2 passed in 0.02s =="
    )
    b = (
        "Run 1/3 failed in C:\\Temp\\taskgen_val_zz99xx\\base at 0xdeadbeef:\n"
        "== 1 failed, 2 passed in 0.19s =="
    )
    assert _normalize_feedback_for_prompt(a) == _normalize_feedback_for_prompt(b)

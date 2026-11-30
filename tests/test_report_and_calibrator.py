"""Unit tests for BaselineCalibrator and static report.html generation."""

from __future__ import annotations

import json
from pathlib import Path

from taskgen.analyzer import analyze_repo
from taskgen.calibrator import BaselineCalibrator
from taskgen.llm import LLMClient
from taskgen.proposer import TaskProposer
from taskgen.report import generate_html_report
from taskgen.sandbox import LocalSandboxRunner
from taskgen.schemas import (
    Difficulty,
    DiversityCell,
    PipelineReport,
    RejectionReason,
    RejectionRecord,
    SandboxMode,
    TaskMetadata,
    TaskType,
    TraceabilityRow,
)
from taskgen.testgen import TestGenerator

SHOP_APP = Path(__file__).resolve().parents[1] / "examples" / "shop_app"


def test_calibrator_computes_baseline_solve_rate(tmp_path: Path):
    repo_map = analyze_repo(SHOP_APP)
    llm = LLMClient(cache_dir=tmp_path / "cache", offline=True)
    spec = TaskProposer(llm).propose(repo_map, task_index=1)
    suite = TestGenerator(llm).generate(spec, repo_map)

    # Empty baseline diff cannot pass tests -> solve_rate 0.0
    cal_llm = LLMClient(
        cache_dir=tmp_path / "cal_cache",
        offline=True,
        offline_responder=lambda tag, prompt: json.dumps({"diff": ""}),
    )
    calibrator = BaselineCalibrator(cal_llm, LocalSandboxRunner())
    rate = calibrator.calibrate(SHOP_APP, repo_map, spec, suite, attempts=1)
    assert rate == 0.0


def test_generate_html_report_renders_all_sections(tmp_path: Path):
    report = PipelineReport(
        repo_name="shop_app",
        seed=42,
        total_generated=2,
        total_accepted=1,
        acceptance_rate=0.5,
        rejection_counts={"TESTS_PASSED_ON_BASE": 1},
        diversity_matrix=[
            DiversityCell(
                task_type=TaskType.ADD_FEATURE,
                domain_entity="cart",
                difficulty=Difficulty.MEDIUM,
                count=1,
            )
        ],
        accepted_tasks=[
            TaskMetadata(
                task_id="task_001_cart_discount",
                title="Add promo code discount",
                task_type=TaskType.ADD_FEATURE,
                domain_entity="cart",
                difficulty=Difficulty.MEDIUM,
                seed=42,
                model_name="local-synthesizer",
                docker_image_digest="python:3.11.11-slim@sha256:abc",
                sandbox_mode=SandboxMode.DOCKER,
                base_commit="abc123",
                mutation_score=0.8,
                flakiness_passed=True,
                repeat_runs=3,
                baseline_solve_rate=0.0,
                traceability=[
                    TraceabilityRow(
                        requirement_id="R1",
                        description="Apply promo code",
                        test_ids=["test_apply_valid_promo_code"],
                        covered=True,
                    )
                ],
            )
        ],
        rejections=[
            RejectionRecord(
                task_id="task_004_weak_test_candidate",
                title="Weak test",
                task_type=TaskType.REFACTOR,
                domain_entity="product",
                difficulty=Difficulty.EASY,
                reason_code=RejectionReason.TESTS_PASSED_ON_BASE,
                detail="Tests passed on base",
                retries_used=2,
            )
        ],
    )

    out_html = generate_html_report(report, tmp_path / "report.html")
    content = out_html.read_text(encoding="utf-8")
    assert "taskgen Verification Report" in content
    assert "task_001_cart_discount" in content
    assert "TESTS_PASSED_ON_BASE" in content
    assert "80.0%" in content
    assert "COVERED" in content

"""Unit tests for spec-only pytest generation and requirement traceability."""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from taskgen.analyzer import analyze_repo
from taskgen.llm import LLMClient
from taskgen.proposer import TaskProposer
from taskgen.testgen import TestGenerationError, TestGenerator

SHOP_APP = Path(__file__).resolve().parents[1] / "examples" / "shop_app"


def test_testgen_signature_never_accepts_solution_patch():
    sig = inspect.signature(TestGenerator.generate)
    param_names = list(sig.parameters.keys())
    assert "solution" not in param_names
    assert "patch" not in param_names
    assert "diff" not in param_names


def test_testgen_enforces_requirement_markers(tmp_path: Path):
    repo_map = analyze_repo(SHOP_APP)
    llm = LLMClient(cache_dir=tmp_path / "cache", offline=True)
    spec = TaskProposer(llm).propose(repo_map, task_index=1)

    bad_llm = LLMClient(
        cache_dir=tmp_path / "bad_cache",
        offline=True,
        offline_responder=lambda tag, prompt: "def test_untagged():\n    assert True\n",
    )
    with pytest.raises(TestGenerationError, match="missing @pytest.mark.req"):
        TestGenerator(bad_llm).generate(spec, repo_map)


def test_testgen_offline_produces_valid_marked_suite(tmp_path: Path):
    repo_map = analyze_repo(SHOP_APP)
    llm = LLMClient(cache_dir=tmp_path / "cache", offline=True)
    spec = TaskProposer(llm).propose(repo_map, task_index=1)
    suite = TestGenerator(llm).generate(spec, repo_map)

    assert suite.covered_requirement_ids == ["R1", "R2"]
    assert len(suite.test_requirement_map) == 3

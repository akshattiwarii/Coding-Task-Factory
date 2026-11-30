"""Unit tests for proposer schema validation and retry behavior."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from taskgen.analyzer import analyze_repo
from taskgen.llm import LLMClient
from taskgen.proposer import SpecGenerationError, TaskProposer
from taskgen.schemas import TaskType

SHOP_APP = Path(__file__).resolve().parents[1] / "examples" / "shop_app"


def test_proposer_retries_on_malformed_json_then_succeeds(tmp_path: Path):
    repo_map = analyze_repo(SHOP_APP)
    calls = {"count": 0}

    def flaky_responder(tag: str, prompt: str) -> str:
        calls["count"] += 1
        if calls["count"] == 1:
            return "{not valid json"
        return json.dumps(
            {
                "id": "task_001_valid",
                "title": "Add product category count endpoint",
                "task_type": "add_feature",
                "domain_entity": "product",
                "difficulty": "easy",
                "requirements": [
                    {
                        "id": "R1",
                        "description": "Return category counts from /products/categories",
                        "acceptance_criteria": "GET /products/categories returns 200 with dict",
                    }
                ],
                "acceptance_criteria": ["Endpoint returns counts per category"],
                "files_likely_touched": ["routes.py"],
                "constraints": ["Read-only endpoint"],
            }
        )

    llm = LLMClient(cache_dir=tmp_path / "cache", offline=True, offline_responder=flaky_responder)
    proposer = TaskProposer(llm, max_schema_retries=3)
    spec = proposer.propose(repo_map, task_index=1, task_type=TaskType.ADD_FEATURE)

    assert calls["count"] == 2
    assert spec.id == "task_001_valid"


def test_proposer_raises_after_exhausting_retries(tmp_path: Path):
    repo_map = analyze_repo(SHOP_APP)
    llm = LLMClient(
        cache_dir=tmp_path / "cache",
        offline=True,
        offline_responder=lambda tag, prompt: "still broken",
    )
    proposer = TaskProposer(llm, max_schema_retries=2)
    with pytest.raises(SpecGenerationError):
        proposer.propose(repo_map, task_index=1)

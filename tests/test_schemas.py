"""Unit tests for Pydantic schemas."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from taskgen.schemas import Requirement, SolutionPatch, TaskSpec, TaskType


def test_task_spec_rejects_duplicate_requirement_ids():
    with pytest.raises(ValidationError):
        TaskSpec(
            id="task_001_dup",
            title="Duplicate req test",
            task_type=TaskType.ADD_FEATURE,
            domain_entity="cart",
            difficulty="easy",
            requirements=[
                Requirement(id="R1", description="First requirement", acceptance_criteria="Crit 1"),
                Requirement(id="R1", description="Duplicate id", acceptance_criteria="Crit 2"),
            ],
            acceptance_criteria=["Passes"],
            files_likely_touched=["store.py"],
        )


def test_task_spec_rejects_bad_requirement_id_pattern():
    with pytest.raises(ValidationError):
        Requirement(id="REQ1", description="Invalid prefix", acceptance_criteria="Crit 1")


def test_solution_patch_validates_unified_diff_headers():
    with pytest.raises(ValidationError):
        SolutionPatch(
            task_id="task_001",
            diff="not a unified diff at all",
            files_modified=["store.py"],
            summary="Invalid diff",
            model_name="claude-sonnet-4-20250514",
        )

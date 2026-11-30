"""Proposer module: generate Pydantic-validated TaskSpec objects using Claude."""

from taskgen.proposer.generator import SpecGenerationError, TaskProposer, extract_json_object

__all__ = ["SpecGenerationError", "TaskProposer", "extract_json_object"]

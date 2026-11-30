"""Configuration defaults and PipelineConfig model."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field

from taskgen.schemas import SandboxMode, TaskType

DEFAULT_MODEL_NAME = "claude-sonnet-4-20250514"
DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"
DEFAULT_DOCKER_IMAGE = "python:3.11.11-slim"


class PipelineConfig(BaseModel):
    """Runtime configuration for a taskgen pipeline execution."""

    repo_path: Path
    output_dir: Path = Path("output")
    n_tasks: int = Field(default=10, ge=1)
    seed: int = 42
    phase: int = Field(default=2, ge=1, le=4)
    model_name: str = DEFAULT_MODEL_NAME
    temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    sandbox_mode: SandboxMode = SandboxMode.DOCKER
    docker_image: str = DEFAULT_DOCKER_IMAGE
    cache_dir: Path = Path(".taskgen_cache")
    offline: bool = False
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    min_mutation_score: float = Field(default=0.60, ge=0.0, le=1.0)
    flakiness_runs: int = Field(default=3, ge=1)
    max_retries: int = Field(default=2, ge=0)
    task_types: list[TaskType] = Field(
        default_factory=lambda: list(TaskType)
    )

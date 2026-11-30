"""Pydantic data models for all stages of the taskgen pipeline."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class TaskType(str, Enum):
    """Supported software engineering task categories."""

    ADD_FEATURE = "add_feature"
    FIX_INJECTED_BUG = "fix_injected_bug"
    REFACTOR = "refactor"
    ADD_VALIDATION = "add_validation"
    ADD_ENDPOINT = "add_endpoint"
    PERFORMANCE_FIX = "performance_fix"


class Difficulty(str, Enum):
    """Task difficulty tiers."""

    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class SandboxMode(str, Enum):
    """Execution backend for sandbox verification."""

    DOCKER = "docker"
    LOCAL = "local"


class RejectionReason(str, Enum):
    """Structured rejection reason codes logged during validation."""

    MALFORMED_SPEC = "MALFORMED_SPEC"
    INVALID_PATCH = "INVALID_PATCH"
    PATCH_APPLY_FAILED = "PATCH_APPLY_FAILED"
    INVALID_TESTS = "INVALID_TESTS"
    MISSING_REQUIREMENT_MARKERS = "MISSING_REQUIREMENT_MARKERS"
    TESTS_PASSED_ON_BASE = "TESTS_PASSED_ON_BASE"
    TESTS_FAILED_WITH_SOLUTION = "TESTS_FAILED_WITH_SOLUTION"
    EXISTING_TESTS_BROKEN = "EXISTING_TESTS_BROKEN"
    FLAKY_TESTS = "FLAKY_TESTS"
    LOW_MUTATION_SCORE = "LOW_MUTATION_SCORE"
    MUTATION_RUN_FAILED = "MUTATION_RUN_FAILED"
    DUPLICATE_TASK = "DUPLICATE_TASK"
    FEATURE_ALREADY_EXISTS = "FEATURE_ALREADY_EXISTS"
    NON_FEATURE_TASK = "NON_FEATURE_TASK"
    HARBOR_VERIFICATION_FAILED = "HARBOR_VERIFICATION_FAILED"
    SANDBOX_ERROR = "SANDBOX_ERROR"


# ---------------------------------------------------------------------------
# 1. Analyzer Schemas (repo_map.json)
# ---------------------------------------------------------------------------


class FunctionInfo(BaseModel):
    """AST-extracted metadata for a function or method."""

    name: str
    qualname: str
    lineno: int = Field(ge=1)
    end_lineno: int = Field(ge=1)
    args: list[str] = Field(default_factory=list)
    returns: str | None = None
    decorators: list[str] = Field(default_factory=list)
    docstring: str | None = None


class ClassInfo(BaseModel):
    """AST-extracted metadata for a class definition."""

    name: str
    lineno: int = Field(ge=1)
    end_lineno: int = Field(ge=1)
    bases: list[str] = Field(default_factory=list)
    methods: list[FunctionInfo] = Field(default_factory=list)
    docstring: str | None = None


class RouteInfo(BaseModel):
    """HTTP route metadata extracted from decorators."""

    path: str
    methods: list[str] = Field(default_factory=lambda: ["GET"])
    handler: str
    file_path: str
    lineno: int = Field(ge=1)


class ModuleInfo(BaseModel):
    """Parsed Python module metadata."""

    path: str
    imports: list[str] = Field(default_factory=list)
    classes: list[ClassInfo] = Field(default_factory=list)
    functions: list[FunctionInfo] = Field(default_factory=list)
    routes: list[RouteInfo] = Field(default_factory=list)
    loc: int = Field(ge=0)
    is_test: bool = False


class RepoMap(BaseModel):
    """Complete structural map of an analyzed repository."""

    repo_name: str
    root_path: str
    base_commit: str
    repo_url: str | None = None
    license_name: str | None = None
    python_files: int = Field(ge=0)
    total_loc: int = Field(ge=0)
    dependencies: list[str] = Field(default_factory=list)
    modules: list[ModuleInfo] = Field(default_factory=list)
    domain_entities: list[str] = Field(default_factory=list)
    existing_tests: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 2. Proposer Schemas
# ---------------------------------------------------------------------------


class Requirement(BaseModel):
    """Single verifiable requirement inside a TaskSpec."""

    id: str = Field(pattern=r"^R\d+$", description="Requirement ID such as R1, R2")
    description: str = Field(min_length=5)
    acceptance_criteria: str = Field(min_length=5)


class TaskSpec(BaseModel):
    """Structured software-development task specification."""

    id: str = Field(min_length=3)
    title: str = Field(min_length=5)
    task_type: TaskType
    domain_entity: str = Field(min_length=2)
    difficulty: Difficulty
    requirements: list[Requirement] = Field(min_length=1)
    acceptance_criteria: list[str] = Field(min_length=1)
    files_likely_touched: list[str] = Field(min_length=1)
    constraints: list[str] = Field(default_factory=list)

    @field_validator("requirements")
    @classmethod
    def unique_requirement_ids(cls, value: list[Requirement]) -> list[Requirement]:
        ids = [req.id for req in value]
        if len(ids) != len(set(ids)):
            raise ValueError("Requirement IDs must be unique")
        return value


# ---------------------------------------------------------------------------
# 3. Solver & 4. Testgen Schemas
# ---------------------------------------------------------------------------


class SolutionPatch(BaseModel):
    """Reference solution unified diff for a TaskSpec."""

    task_id: str
    diff: str = Field(min_length=10)
    files_modified: list[str] = Field(min_length=1)
    summary: str = Field(min_length=5)
    model_name: str

    @field_validator("diff")
    @classmethod
    def must_look_like_unified_diff(cls, value: str) -> str:
        if "--- " not in value or "+++ " not in value or "@@ " not in value:
            raise ValueError("Solution diff must be a valid unified diff with ---/+++/@@ headers")
        return value


class GeneratedTestSuite(BaseModel):
    """Spec-derived pytest suite with requirement traceability markers."""

    task_id: str
    test_file_name: str = Field(pattern=r"^test_[a-zA-Z0-9_]+\.py$")
    code: str = Field(min_length=20)
    covered_requirement_ids: list[str] = Field(min_length=1)
    test_requirement_map: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Mapping from test function name to requirement IDs",
    )
    model_name: str


# ---------------------------------------------------------------------------
# 5. Sandbox & Validator Schemas
# ---------------------------------------------------------------------------


class PytestRunResult(BaseModel):
    """Outcome of a single pytest execution inside a sandbox."""

    run_index: int = Field(ge=0)
    phase: Literal["base", "solution", "existing"] = "solution"
    exit_code: int
    passed: int = Field(ge=0, default=0)
    failed: int = Field(ge=0, default=0)
    errors: int = Field(ge=0, default=0)
    total: int = Field(ge=0, default=0)
    duration_seconds: float = Field(ge=0.0, default=0.0)
    stdout: str = ""
    stderr: str = ""
    node_outcomes: dict[str, str] = Field(default_factory=dict)


class MutationResult(BaseModel):
    """Summary of mutmut mutation testing on solution-touched files."""

    ran: bool = False
    total_mutants: int = Field(ge=0, default=0)
    killed: int = Field(ge=0, default=0)
    survived: int = Field(ge=0, default=0)
    timeout: int = Field(ge=0, default=0)
    score: float = Field(ge=0.0, le=1.0, default=0.0)
    passed_threshold: bool = False
    summary: str = ""


class ValidationResult(BaseModel):
    """Complete verification outcome for a candidate task."""

    task_id: str
    accepted: bool
    rejection_reason: RejectionReason | None = None
    rejection_detail: str | None = None
    base_run: PytestRunResult | None = None
    existing_run: PytestRunResult | None = None
    solution_runs: list[PytestRunResult] = Field(default_factory=list)
    flaky: bool = False
    mutation: MutationResult | None = None
    retries_used: int = Field(ge=0, default=0)
    sandbox_mode: SandboxMode = SandboxMode.DOCKER
    docker_image_digest: str = "unknown"


class RejectionRecord(BaseModel):
    """Line-delimited audit entry written to rejections.jsonl."""

    task_id: str
    title: str
    task_type: TaskType
    domain_entity: str
    difficulty: Difficulty
    reason_code: RejectionReason
    detail: str
    retries_used: int = Field(ge=0, default=0)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


# ---------------------------------------------------------------------------
# 6-9. Variation, Exporter, Calibrator & Report Schemas
# ---------------------------------------------------------------------------


class TraceabilityRow(BaseModel):
    """Maps one requirement ID to the generated tests covering it."""

    requirement_id: str
    description: str
    test_ids: list[str] = Field(default_factory=list)
    covered: bool


class TaskMetadata(BaseModel):
    """Reproducibility and verification metadata exported per task bundle."""

    task_id: str
    title: str
    task_type: TaskType
    domain_entity: str
    difficulty: Difficulty
    seed: int
    model_name: str
    docker_image_digest: str
    sandbox_mode: SandboxMode
    base_commit: str
    mutation_score: float | None = None
    flakiness_passed: bool = True
    repeat_runs: int = Field(ge=1, default=1)
    baseline_solve_rate: float | None = None
    harbor_nop_reward: float | None = None
    harbor_oracle_reward: float | None = None
    harbor_task_dir: str | None = None
    traceability: list[TraceabilityRow] = Field(default_factory=list)


class DiversityCell(BaseModel):
    """Count cell for the diversity matrix (task_type x domain_entity x difficulty)."""

    task_type: TaskType
    domain_entity: str
    difficulty: Difficulty
    count: int = Field(ge=0)


class PipelineReport(BaseModel):
    """Aggregated run summary for report.html and CLI output."""

    repo_name: str
    seed: int
    total_generated: int = Field(ge=0)
    total_accepted: int = Field(ge=0)
    acceptance_rate: float = Field(ge=0.0, le=1.0)
    rejection_counts: dict[str, int] = Field(default_factory=dict)
    diversity_matrix: list[DiversityCell] = Field(default_factory=list)
    accepted_tasks: list[TaskMetadata] = Field(default_factory=list)
    rejections: list[RejectionRecord] = Field(default_factory=list)

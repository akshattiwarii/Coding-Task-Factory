"""Export accepted tasks into self-contained, reproducible bundle directories."""

from __future__ import annotations

from pathlib import Path

from taskgen.sandbox.docker_runner import render_task_dockerfile
from taskgen.schemas import (
    GeneratedTestSuite,
    RepoMap,
    SolutionPatch,
    TaskMetadata,
    TaskSpec,
    TraceabilityRow,
    ValidationResult,
)


def build_traceability_rows(
    spec: TaskSpec,
    test_suite: GeneratedTestSuite,
) -> list[TraceabilityRow]:
    """Map each requirement ID in spec to the generated test functions covering it."""
    req_to_tests: dict[str, list[str]] = {r.id: [] for r in spec.requirements}
    for test_name, req_ids in test_suite.test_requirement_map.items():
        for req_id in req_ids:
            if req_id in req_to_tests:
                req_to_tests[req_id].append(test_name)

    return [
        TraceabilityRow(
            requirement_id=req.id,
            description=req.description,
            test_ids=sorted(req_to_tests[req.id]),
            covered=len(req_to_tests[req.id]) > 0,
        )
        for req in spec.requirements
    ]


def _render_task_markdown(
    spec: TaskSpec,
    traceability: list[TraceabilityRow],
) -> str:
    req_lines = "\n".join(
        f"- **{req.id}**: {req.description}\n  - *Acceptance*: {req.acceptance_criteria}"
        for req in spec.requirements
    )
    ac_lines = "\n".join(f"- {item}" for item in spec.acceptance_criteria)
    files_lines = "\n".join(f"- `{path}`" for path in spec.files_likely_touched)
    constraints_lines = "\n".join(f"- {c}" for c in spec.constraints) or "- None"
    trace_lines = "\n".join(
        f"| {row.requirement_id} | {', '.join(row.test_ids) or 'NONE'} | "
        f"{'YES' if row.covered else 'NO'} |"
        for row in traceability
    )
    return (
        f"# {spec.title}\n\n"
        f"- **Task ID**: `{spec.id}`\n"
        f"- **Type**: `{spec.task_type.value}`\n"
        f"- **Domain Entity**: `{spec.domain_entity}`\n"
        f"- **Difficulty**: `{spec.difficulty.value}`\n\n"
        f"## Requirements\n\n{req_lines}\n\n"
        f"## Acceptance Criteria\n\n{ac_lines}\n\n"
        f"## Files Likely Touched\n\n{files_lines}\n\n"
        f"## Constraints\n\n{constraints_lines}\n\n"
        f"## Requirement-to-Test Traceability\n\n"
        f"| Requirement | Tests | Covered |\n"
        f"| --- | --- | --- |\n"
        f"{trace_lines}\n"
    )


def export_task_bundle(
    bundle_root: Path,
    *,
    repo_map: RepoMap,
    spec: TaskSpec,
    solution: SolutionPatch,
    test_suite: GeneratedTestSuite,
    validation: ValidationResult,
    seed: int,
    model_name: str,
    docker_base_image: str,
    baseline_solve_rate: float | None = None,
) -> tuple[Path, TaskMetadata]:
    """Write a complete task bundle folder and return its path and TaskMetadata."""
    bundle_dir = bundle_root / spec.id
    bundle_dir.mkdir(parents=True, exist_ok=True)

    traceability = build_traceability_rows(spec, test_suite)
    (bundle_dir / "task.md").write_text(
        _render_task_markdown(spec, traceability),
        encoding="utf-8",
    )
    (bundle_dir / "base_commit").write_text(repo_map.base_commit + "\n", encoding="utf-8")
    (bundle_dir / "solution.patch").write_text(solution.diff, encoding="utf-8")

    tests_dir = bundle_dir / "tests"
    tests_dir.mkdir(exist_ok=True)
    (tests_dir / test_suite.test_file_name).write_text(test_suite.code, encoding="utf-8")

    dockerfile_base = (
        validation.docker_image_digest
        if "@" in validation.docker_image_digest
        else docker_base_image
    )
    (bundle_dir / "Dockerfile").write_text(
        render_task_dockerfile(dockerfile_base),
        encoding="utf-8",
    )

    metadata = TaskMetadata(
        task_id=spec.id,
        title=spec.title,
        task_type=spec.task_type,
        domain_entity=spec.domain_entity,
        difficulty=spec.difficulty,
        seed=seed,
        model_name=model_name,
        docker_image_digest=validation.docker_image_digest,
        sandbox_mode=validation.sandbox_mode,
        base_commit=repo_map.base_commit,
        mutation_score=(
            validation.mutation.score
            if validation.mutation and validation.mutation.ran
            else None
        ),
        flakiness_passed=not validation.flaky,
        repeat_runs=max(1, len(validation.solution_runs)),
        baseline_solve_rate=baseline_solve_rate,
        traceability=traceability,
    )
    (bundle_dir / "metadata.json").write_text(metadata.model_dump_json(indent=2), encoding="utf-8")
    return bundle_dir, metadata

"""Typer CLI entrypoint for the taskgen pipeline."""

from __future__ import annotations

import json
import os
import shutil
from collections import Counter
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from taskgen.analyzer import analyze_repo
from taskgen.calibrator import BaselineCalibrator
from taskgen.config import DEFAULT_DOCKER_IMAGE, DEFAULT_MODEL_NAME, PipelineConfig
from taskgen.exporter import export_harbor_task, export_task_bundle
from taskgen.llm import LLMClient, LLMError
from taskgen.proposer import SpecGenerationError, TaskProposer
from taskgen.report import generate_html_report
from taskgen.sandbox import (
    DockerSandboxRunner,
    LocalSandboxRunner,
    SandboxRunner,
    SandboxUnavailableError,
    run_harbor_validation,
)
from taskgen.schemas import (
    PipelineReport,
    RejectionReason,
    RejectionRecord,
    SandboxMode,
    TaskMetadata,
    TaskType,
)
from taskgen.solver import SolutionSolver
from taskgen.testgen import TestGenerator
from taskgen.validator import TaskValidator
from taskgen.validator.gate import append_rejection_record
from taskgen.variation import (
    VariationEngine,
    check_feature_novelty,
    load_upstream_context,
    normalize_track1_task_type,
)

app = typer.Typer(
    add_completion=False,
    help="Generate execution-verified coding tasks from a repository.",
)
console = Console()


def _load_dotenv_if_present() -> None:
    """Load simple KEY=VALUE lines from local .env without overriding existing env vars."""
    env_file = Path(".env")
    if not env_file.is_file():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _build_sandbox(mode: SandboxMode, docker_image: str) -> SandboxRunner:
    if mode == SandboxMode.DOCKER:
        runner = DockerSandboxRunner(base_image=docker_image)
        runner.check_available()
        return runner
    local_runner = LocalSandboxRunner()
    local_runner.check_available()
    return local_runner


@app.command()
def run(
    repo: Annotated[
        Path,
        typer.Option("--repo", exists=True, file_okay=False, help="Path to target repository."),
    ],
    n: Annotated[int, typer.Option("--n", min=1, help="Number of candidate tasks.")] = 10,
    seed: Annotated[int, typer.Option("--seed", help="Random seed for reproducibility.")] = 42,
    output: Annotated[
        Path, typer.Option("--output", help="Output directory for artifacts.")
    ] = Path("output"),
    phase: Annotated[
        int, typer.Option("--phase", min=1, max=4, help="Pipeline phase to execute.")
    ] = 4,
    model: Annotated[
        str, typer.Option("--model", help="Model name (Anthropic or local OpenAI-compatible).")
    ] = DEFAULT_MODEL_NAME,
    sandbox_mode: Annotated[
        SandboxMode,
        typer.Option(
            "--sandbox-mode",
            help="Execution sandbox: 'docker' (default) or 'local' fallback.",
        ),
    ] = SandboxMode.DOCKER,
    docker_image: Annotated[
        str,
        typer.Option("--docker-image", help="Base Docker image or @sha256:digest."),
    ] = DEFAULT_DOCKER_IMAGE,
    offline: Annotated[
        bool,
        typer.Option(
            "--offline",
            help="Force built-in deterministic synthesizer (auto-enabled if no API key).",
        ),
    ] = False,
    llm_url: Annotated[
        str | None,
        typer.Option("--llm-url", help="OpenAI-compatible base URL (LM Studio, Ollama, vLLM)."),
    ] = None,
    llm_api_key: Annotated[
        str | None,
        typer.Option("--llm-api-key", help="Optional Bearer API key for OpenAI-compatible server."),
    ] = None,
    min_mutation_score: Annotated[
        float,
        typer.Option("--min-mutation-score", min=0.0, max=1.0, help="Minimum mutmut score."),
    ] = 0.60,
    flakiness_runs: Annotated[
        int,
        typer.Option("--flakiness-runs", min=1, help="Repeated test runs for flakiness check."),
    ] = 3,
    max_retries: Annotated[
        int,
        typer.Option("--max-retries", min=0, help="Max repair retries on validation failure."),
    ] = 2,
    calibrate: Annotated[
        bool,
        typer.Option("--calibrate/--no-calibrate", help="Run baseline difficulty calibration."),
    ] = True,
    use_embeddings: Annotated[
        bool,
        typer.Option("--embeddings/--no-embeddings", help="Use sentence-transformers for dedupe."),
    ] = False,
    cache_dir: Annotated[
        Path, typer.Option("--cache-dir", help="Disk cache directory.")
    ] = Path(".taskgen_cache"),
    track: Annotated[
        int,
        typer.Option("--track", min=0, max=1, help="Set --track 1 for Track 1 Harbor mode."),
    ] = 0,
    harbor: Annotated[
        bool,
        typer.Option("--harbor/--no-harbor", help="Export Harbor 0.25.x task directories."),
    ] = False,
    harbor_verify: Annotated[
        bool,
        typer.Option(
            "--harbor-verify/--no-harbor-verify",
            help="Grade exported tasks via `harbor run` (nop=0.0, oracle=1.0).",
        ),
    ] = False,
    exclude_bug_fixes: Annotated[
        bool,
        typer.Option(
            "--exclude-bug-fixes/--allow-bug-fixes",
            help="Exclude bug-fix tasks (Track 1 feature/behavior-change scope).",
        ),
    ] = False,
    target_accepted: Annotated[
        int | None,
        typer.Option(
            "--target-accepted",
            min=1,
            help="Stop once this many accepted tasks are exported (uses --n as max attempts).",
        ),
    ] = None,
    repo_url: Annotated[
        str | None,
        typer.Option("--repo-url", help="Override Git URL for Harbor Dockerfile/task.toml."),
    ] = None,
) -> None:
    """Run the taskgen pipeline on a repository."""
    _load_dotenv_if_present()
    if track == 1:
        harbor = True
        harbor_verify = True
        exclude_bug_fixes = True
    config = PipelineConfig(
        repo_path=repo.resolve(),
        output_dir=output.resolve(),
        n_tasks=n,
        seed=seed,
        phase=phase,
        model_name=model,
        sandbox_mode=sandbox_mode,
        docker_image=docker_image,
        offline=offline,
        llm_base_url=llm_url,
        llm_api_key=llm_api_key,
        min_mutation_score=min_mutation_score,
        flakiness_runs=flakiness_runs,
        max_retries=max_retries,
        cache_dir=cache_dir.resolve(),
    )
    config.output_dir.mkdir(parents=True, exist_ok=True)

    try:
        sandbox = _build_sandbox(config.sandbox_mode, config.docker_image)
    except SandboxUnavailableError as exc:
        console.print(f"[red]Sandbox unavailable:[/red] {exc}")
        raise typer.Exit(code=2) from exc

    repo_map_path = config.output_dir / "repo_map.json"
    repo_map = analyze_repo(config.repo_path, output_file=repo_map_path)
    digest = sandbox.resolve_image_digest()
    console.print(
        f"[bold cyan]1. Analyzed[/bold cyan] {repo_map.repo_name}: "
        f"{repo_map.python_files} files, {repo_map.total_loc} LOC, "
        f"entities={repo_map.domain_entities} -> [green]{repo_map_path}[/green]"
    )

    llm = LLMClient(
        model_name=config.model_name,
        temperature=config.temperature,
        cache_dir=config.cache_dir,
        seed=config.seed,
        offline=config.offline,
        base_url=config.llm_base_url,
        api_key=config.llm_api_key,
    )
    console.print(
        f"[bold cyan]2. Provider:[/bold cyan] {llm.provider_name} ({llm.model_name}) | "
        f"[bold cyan]Sandbox:[/bold cyan] {sandbox.mode.value} ({digest})"
    )

    proposer = TaskProposer(llm)
    solver = SolutionSolver(llm)
    testgen = TestGenerator(llm)
    validator = TaskValidator(sandbox)
    variation = VariationEngine(
        seed=config.seed,
        use_sentence_transformers=use_embeddings,
        exclude_bug_fixes=exclude_bug_fixes,
    )
    calibrator = BaselineCalibrator(llm, sandbox)

    upstream_ctx = load_upstream_context(config.repo_path)
    upstream_features = upstream_ctx.commit_subjects[:20]

    target_count = 1 if config.phase == 1 else config.n_tasks
    rejections_path = config.output_dir / "rejections.jsonl"
    if rejections_path.exists():
        rejections_path.unlink()

    accepted_meta: list[TaskMetadata] = []
    rejections_list: list[RejectionRecord] = []
    avoid_titles: list[str] = []
    avoid_patterns: list[str] = []
    attempted_count = 0

    summary_table = Table(
        title=f"taskgen Results — {repo_map.repo_name} ({config.sandbox_mode.value})"
    )
    summary_table.add_column("Task ID")
    summary_table.add_column("Type")
    summary_table.add_column("Entity")
    summary_table.add_column("Diff")
    summary_table.add_column("Repeat")
    summary_table.add_column("Mutmut")
    summary_table.add_column("Status")

    for idx in range(1, target_count + 1):
        if target_accepted is not None and len(accepted_meta) >= target_accepted:
            break
        attempted_count = idx
        t_type, entity, difficulty, _ = variation.plan_slot(idx, repo_map)
        if config.phase == 1:
            t_type = TaskType.ADD_FEATURE
        if variation.is_entity_saturated(entity, repo_map):
            console.print(
                f"[{idx}/{target_count}] Skipping saturated module/entity: {entity}"
            )
            continue
        try:
            spec = proposer.propose(
                repo_map,
                task_index=idx,
                task_type=t_type,
                domain_entity=entity,
                difficulty=difficulty,
                avoid_titles=avoid_titles,
                exclude_bug_fixes=exclude_bug_fixes,
                upstream_features=upstream_features or None,
                avoid_patterns=avoid_patterns or None,
            )
        except (SpecGenerationError, LLMError) as exc:
            rec = RejectionRecord(
                task_id=f"task_{idx:03d}_malformed",
                title="Malformed specification",
                task_type=t_type,
                domain_entity=entity,
                difficulty=difficulty,
                reason_code=RejectionReason.MALFORMED_SPEC,
                detail=str(exc),
                retries_used=proposer.max_schema_retries,
            )
            append_rejection_record(rejections_path, rec)
            rejections_list.append(rec)
            summary_table.add_row(
                rec.task_id, t_type.value, entity, difficulty.value, "-", "-",
                "[red]REJECTED (MALFORMED_SPEC)[/red]",
            )
            continue

        if spec.title not in avoid_titles:
            avoid_titles.append(spec.title)

        novelty = check_feature_novelty(
            spec,
            repo_map,
            repo_dir=config.repo_path,
            upstream=upstream_ctx,
            exclude_private_internals=exclude_bug_fixes,
        )
        if not novelty.is_novel:
            reason_enum = RejectionReason(
                novelty.reason_code or RejectionReason.FEATURE_ALREADY_EXISTS.value
            )
            rec = RejectionRecord(
                task_id=spec.id,
                title=spec.title,
                task_type=spec.task_type,
                domain_entity=spec.domain_entity,
                difficulty=spec.difficulty,
                reason_code=reason_enum,
                detail=novelty.detail,
                retries_used=0,
            )
            append_rejection_record(rejections_path, rec)
            rejections_list.append(rec)
            summary_table.add_row(
                spec.id,
                spec.task_type.value,
                spec.domain_entity,
                spec.difficulty.value,
                "-",
                "-",
                f"[red]REJECTED ({reason_enum.value})[/red]",
            )
            console.print(
                f"[{idx}/{target_count}] {spec.id} ({spec.task_type.value}/{spec.domain_entity}) "
                f"-> REJECTED ({reason_enum.value}) | {novelty.detail}"
            )
            if (
                reason_enum == RejectionReason.NON_FEATURE_TASK
                and "private _* attributes or internal memoization/caching" not in avoid_patterns
            ):
                avoid_patterns.append("private _* attributes or internal memoization/caching")
            continue

        if config.phase == 1:
            solution = solver.solve(config.repo_path, repo_map, spec)
            test_suite = testgen.generate(spec, repo_map)
            result = validator.validate_phase1(
                config.repo_path,
                spec,
                solution,
                test_suite,
                existing_test_paths=repo_map.existing_tests,
            )
        else:
            solution, test_suite, result = validator.validate_with_retries(
                config.repo_path,
                repo_map,
                spec,
                solver,
                testgen,
                repeat_runs=config.flakiness_runs,
                min_mutation_score=config.min_mutation_score,
                max_retries=config.max_retries,
                rejections_path=None,
            )

        # Normalize Track 1 labels after validation so export metadata reflects public feature scope
        # without altering solver/testgen prompt JSON cache keys.
        if exclude_bug_fixes:
            spec = normalize_track1_task_type(spec)

        final_accepted = result.accepted
        if final_accepted and solution is not None and config.phase >= 3:
            dedupe = variation.check_duplicate(spec, solution, repo_map=repo_map)
            if dedupe.is_duplicate:
                final_accepted = False
                result = result.model_copy(
                    update={
                        "accepted": False,
                        "rejection_reason": RejectionReason.DUPLICATE_TASK,
                        "rejection_detail": (
                            f"Duplicate of {dedupe.matched_task_id} "
                            f"(emb={dedupe.embedding_similarity:.2f}, "
                            f"ast_diff={dedupe.ast_diff_similarity:.2f})"
                        ),
                    }
                )

        if final_accepted and solution is not None and test_suite is not None:
            nop_reward: float | None = None
            oracle_reward: float | None = None
            harbor_dir_str: str | None = None
            if harbor:
                harbor_root = config.output_dir / "harbor_tasks"
                harbor_dir = export_harbor_task(
                    harbor_root,
                    repo_map=repo_map,
                    spec=spec,
                    solution=solution,
                    test_suite=test_suite,
                    validation=result,
                    repo_url=repo_url,
                )
                if harbor_verify:
                    jobs_root = config.output_dir / "harbor_jobs" / spec.id
                    nop_res = run_harbor_validation(
                        harbor_dir, agent="nop", output_dir=jobs_root / "nop"
                    )
                    oracle_res = run_harbor_validation(
                        harbor_dir, agent="oracle", output_dir=jobs_root / "oracle"
                    )
                    nop_reward = nop_res.reward
                    oracle_reward = oracle_res.reward
                    logs_dir = config.output_dir / "logs"
                    logs_dir.mkdir(parents=True, exist_ok=True)
                    for agent_res in (nop_res, oracle_res):
                        log_txt = (
                            f"$ harbor run -p {harbor_dir.name} -a {agent_res.agent} "
                            "-k 1 --no-delete -y\n"
                            f"exit_code={agent_res.exit_code}\n"
                            f"reward={agent_res.reward}\n\n"
                            f"--- STDOUT ---\n{agent_res.stdout}\n"
                            f"--- STDERR ---\n{agent_res.stderr}\n"
                        )
                        (logs_dir / f"{spec.id}_{agent_res.agent}.log").write_text(
                            log_txt, encoding="utf-8"
                        )
                        for rj in agent_res.output_dir.rglob("reward.json"):
                            (logs_dir / f"{spec.id}_{agent_res.agent}_reward.json").write_text(
                                rj.read_text(encoding="utf-8"), encoding="utf-8"
                            )
                            break
                        for vt in agent_res.output_dir.rglob("test-stdout.txt"):
                            (logs_dir / f"{spec.id}_{agent_res.agent}_verifier.log").write_text(
                                vt.read_text(encoding="utf-8", errors="replace"),
                                encoding="utf-8",
                            )
                            break
                    (logs_dir / f"{spec.id}_harbor_summary.json").write_text(
                        json.dumps(
                            {
                                "task_id": spec.id,
                                "nop_reward": nop_reward,
                                "oracle_reward": oracle_reward,
                            },
                            indent=2,
                        )
                        + "\n",
                        encoding="utf-8",
                    )
                    if nop_reward != 0.0 or oracle_reward != 1.0:
                        final_accepted = False
                        shutil.rmtree(harbor_dir, ignore_errors=True)
                        result = result.model_copy(
                            update={
                                "accepted": False,
                                "rejection_reason": RejectionReason.HARBOR_VERIFICATION_FAILED,
                                "rejection_detail": (
                                    f"Harbor grading mismatch: nop={nop_reward} "
                                    f"(expected 0.0), oracle={oracle_reward} (expected 1.0)"
                                ),
                            }
                        )
                if final_accepted:
                    export_harbor_task(
                        harbor_root,
                        repo_map=repo_map,
                        spec=spec,
                        solution=solution,
                        test_suite=test_suite,
                        validation=result,
                        repo_url=repo_url,
                        nop_reward=nop_reward,
                        oracle_reward=oracle_reward,
                    )
                    harbor_dir_str = str(harbor_dir)

        if final_accepted and solution is not None and test_suite is not None:
            variation.register_accepted(spec, solution)
            for mod_file in solution.files_modified:
                if not mod_file.endswith("core.py"):
                    note = f"features already covering module {mod_file} ({spec.domain_entity})"
                    if note not in avoid_patterns:
                        avoid_patterns.append(note)
            solve_rate: float | None = None
            if config.phase >= 4 and calibrate:
                solve_rate = calibrator.calibrate(
                    config.repo_path, repo_map, spec, test_suite, attempts=1
                )
            bundle_dir, meta = export_task_bundle(
                config.output_dir / "bundles",
                repo_map=repo_map,
                spec=spec,
                solution=solution,
                test_suite=test_suite,
                validation=result,
                seed=config.seed,
                model_name=llm.model_name,
                docker_base_image=config.docker_image,
                baseline_solve_rate=solve_rate,
            )
            if harbor_dir_str is not None:
                meta = meta.model_copy(
                    update={
                        "harbor_nop_reward": nop_reward,
                        "harbor_oracle_reward": oracle_reward,
                        "harbor_task_dir": harbor_dir_str,
                    }
                )
                (bundle_dir / "metadata.json").write_text(
                    meta.model_dump_json(indent=2), encoding="utf-8"
                )
            accepted_meta.append(meta)
        elif result.rejection_reason is not None:
            rec = RejectionRecord(
                task_id=spec.id,
                title=spec.title,
                task_type=spec.task_type,
                domain_entity=spec.domain_entity,
                difficulty=spec.difficulty,
                reason_code=result.rejection_reason,
                detail=result.rejection_detail or "Rejected",
                retries_used=result.retries_used,
            )
            append_rejection_record(rejections_path, rec)
            rejections_list.append(rec)

        repeat_str = (
            f"{len(result.solution_runs)}x PASS"
            if final_accepted or (result.solution_runs and not result.flaky)
            else "-"
        )
        if result.mutation and result.mutation.ran:
            killed_total = result.mutation.killed + result.mutation.timeout
            mut_str = (
                f"{result.mutation.score:.0%} "
                f"({killed_total}/{result.mutation.total_mutants})"
            )
        elif result.mutation and result.rejection_reason == RejectionReason.MUTATION_RUN_FAILED:
            mut_str = "failed"
        elif result.mutation:
            mut_str = "skipped"
        else:
            mut_str = "-"
        reason_label = result.rejection_reason.value if result.rejection_reason else "ERR"
        status_str = (
            "[green]ACCEPTED[/green]"
            if final_accepted
            else f"[red]REJECTED ({reason_label})[/red]"
        )
        summary_table.add_row(
            spec.id,
            spec.task_type.value,
            spec.domain_entity,
            spec.difficulty.value,
            repeat_str,
            mut_str,
            status_str,
        )
        console.print(
            f"[{idx}/{target_count}] {spec.id} ({spec.task_type.value}/{spec.domain_entity}) "
            f"-> {status_str} | repeat={repeat_str} | mutmut={mut_str}"
        )

    diversity_cells = variation.export_diversity_matrix(
        config.output_dir / "diversity_matrix.json"
    )
    rejection_counts = dict(Counter(r.reason_code.value for r in rejections_list))
    total_gen = attempted_count or target_count
    report = PipelineReport(
        repo_name=repo_map.repo_name,
        seed=config.seed,
        total_generated=total_gen,
        total_accepted=len(accepted_meta),
        acceptance_rate=round(len(accepted_meta) / max(1, total_gen), 4),
        rejection_counts=rejection_counts,
        diversity_matrix=diversity_cells,
        accepted_tasks=accepted_meta,
        rejections=rejections_list,
    )
    (config.output_dir / "report.json").write_text(
        report.model_dump_json(indent=2), encoding="utf-8"
    )
    report_html = generate_html_report(report, config.output_dir / "report.html")

    console.print(summary_table)
    console.print(
        f"Accepted {len(accepted_meta)}/{total_gen} "
        f"({report.acceptance_rate:.1%}). Bundles: {config.output_dir / 'bundles'} | "
        f"Report: [green]{report_html}[/green]"
    )


def main() -> None:
    """Console script entrypoint."""
    app()


if __name__ == "__main__":
    main()

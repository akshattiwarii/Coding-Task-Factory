"""Export verified tasks as Harbor 0.25.x Task Packages for Track 1 grading."""

from __future__ import annotations

import json
from pathlib import Path

import toml

from taskgen.analyzer.parser import KNOWN_REPO_URLS, normalize_repo_url
from taskgen.schemas import (
    GeneratedTestSuite,
    RepoMap,
    SolutionPatch,
    TaskSpec,
    ValidationResult,
)

PINNED_PYTHON_DIGEST_IMAGE = (
    "python@sha256:081075da77b2b55c23c088251026fb69a7b2bf92471e491ff5fd75c192fd38e5"
)


def _render_instruction_markdown(spec: TaskSpec, repo_map: RepoMap) -> str:
    """Render agent-facing instruction.md containing ONLY requirements and public scope."""
    req_lines = "\n".join(
        f"- **{req.id}**: {req.description}\n  - *Acceptance Criterion*: {req.acceptance_criteria}"
        for req in spec.requirements
    )
    ac_lines = "\n".join(f"- {item}" for item in spec.acceptance_criteria)
    files_lines = "\n".join(f"- `{path}`" for path in spec.files_likely_touched)
    constraints_lines = "\n".join(f"- {c}" for c in spec.constraints) or (
        "- Maintain full backwards compatibility with all existing tests and public APIs."
    )
    return (
        f"# {spec.title}\n\n"
        f"Implement the following feature/behavioral extension on `{repo_map.repo_name}` "
        f"(base commit `{repo_map.base_commit}`):\n\n"
        f"## Requirements\n\n{req_lines}\n\n"
        f"## Acceptance Criteria\n\n{ac_lines}\n\n"
        f"## Scope & Relevant Files\n\n{files_lines}\n\n"
        f"## Constraints\n\n{constraints_lines}\n"
    )


def _render_harbor_dockerfile(
    repo_url: str,
    base_commit: str,
    base_image: str = PINNED_PYTHON_DIGEST_IMAGE,
) -> str:
    """Render environment/Dockerfile cloning the repository at base_commit."""
    image = base_image if "@sha256:" in base_image else PINNED_PYTHON_DIGEST_IMAGE
    return (
        f"FROM {image}\n\n"
        "ENV PYTHONDONTWRITEBYTECODE=1 \\\n"
        "    PYTHONUNBUFFERED=1 \\\n"
        "    PIP_NO_CACHE_DIR=1 \\\n"
        "    PYTHONUTF8=1 \\\n"
        "    PYTHONIOENCODING=utf-8\n\n"
        "RUN apt-get update && apt-get install -y --no-install-recommends git less \\\n"
        "    && rm -rf /var/lib/apt/lists/*\n\n"
        "WORKDIR /app\n"
        f"RUN git clone {repo_url} /app \\\n"
        f"    && git checkout {base_commit} \\\n"
        "    && pip install --no-cache-dir pytest==8.3.5 flit_core==3.12.0 \\\n"
        "    && pip install --no-cache-dir --no-build-isolation -e .\n"
    )


def _render_grade_py(feature_test_filename: str) -> str:
    """Render deterministic Harbor verifier script implementing Track 1 reward rules."""
    return f'''"""Harbor verifier scorer checking pass_to_pass and fail_to_pass tests."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

VERIFIER_DIR = Path("/logs/verifier")
TESTS_DIR = Path("/tests")
APP_DIR = Path("/app")


def _write_reward(reward: float, summary: dict) -> None:
    VERIFIER_DIR.mkdir(parents=True, exist_ok=True)
    (VERIFIER_DIR / "reward.txt").write_text(f"{{reward}}\\n", encoding="utf-8")
    # Harbor 0.25.x Verifier._parse_reward_json rejects non-(int|float) values (e.g. lists).
    numeric_payload = {{
        "reward": float(reward),
        **{{
            k: (1 if v else 0) if isinstance(v, bool) else v
            for k, v in summary.items()
            if isinstance(v, (int, float))
        }},
    }}
    (VERIFIER_DIR / "reward.json").write_text(
        json.dumps(numeric_payload, indent=2),
        encoding="utf-8",
    )
    (VERIFIER_DIR / "details.json").write_text(
        json.dumps({{"reward": float(reward), **summary}}, indent=2),
        encoding="utf-8",
    )


def main() -> int:
    # 1. Existing regression tests must ALL pass (otherwise reward = 0.0)
    reg_proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--tb=short", "tests"],
        cwd=APP_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    print(reg_proc.stdout)
    if reg_proc.stderr:
        print(reg_proc.stderr, file=sys.stderr)

    if reg_proc.returncode != 0:
        _write_reward(
            0.0,
            {{"regression_passed": False, "regression_exit_code": reg_proc.returncode}},
        )
        return 0

    # 2. Run generated feature tests (fail_to_pass)
    xml_path = Path("/tmp/feature_junit.xml")
    feat_test = TESTS_DIR / {feature_test_filename!r}
    feat_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-v",
            "--tb=short",
            "-o",
            "markers=req: requirement coverage marker",
            "-W",
            "ignore:Unknown pytest.mark:pytest.PytestUnknownMarkWarning",
            f"--junitxml={{xml_path}}",
            str(feat_test),
        ],
        cwd=APP_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    print(feat_proc.stdout)
    if feat_proc.stderr:
        print(feat_proc.stderr, file=sys.stderr)

    f2p_list = json.loads((TESTS_DIR / "fail_to_pass.json").read_text(encoding="utf-8"))
    p2p_list = json.loads((TESTS_DIR / "pass_to_pass.json").read_text(encoding="utf-8"))
    f2p_names = [item.split("::")[-1].split("[")[0] for item in f2p_list]
    p2p_feature_names = [
        item.split("::")[-1].split("[")[0]
        for item in p2p_list
        if item.startswith("tests/{feature_test_filename}::")
    ]

    case_results: dict[str, list[bool]] = {{}}
    if xml_path.is_file():
        root = ET.fromstring(xml_path.read_text(encoding="utf-8"))
        for c in root.iter("testcase"):
            raw_name = (c.attrib.get("name") or "").strip()
            base_name = raw_name.split("[")[0]
            ok = (
                c.find("failure") is None
                and c.find("error") is None
                and c.find("skipped") is None
            )
            case_results.setdefault(base_name, []).append(ok)

    def _passed_all(fn_name: str) -> bool:
        outcomes = case_results.get(fn_name)
        return bool(outcomes) and all(outcomes)

    p2p_failed = [name for name in p2p_feature_names if not _passed_all(name)]
    passed = sum(1 for name in f2p_names if _passed_all(name))
    total = len(f2p_names)

    if p2p_failed:
        reward = 0.0
    elif total <= 0:
        reward = 0.0
    elif passed >= total:
        reward = 1.0
    else:
        reward = round(passed / total, 4)

    _write_reward(
        reward,
        {{
            "regression_passed": not p2p_failed,
            "pass_to_pass_failed_count": len(p2p_failed),
            "pass_to_pass_failed": p2p_failed,
            "feature_passed": passed,
            "feature_total": total,
            "feature_exit_code": feat_proc.returncode,
        }},
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def _write_lf(path: Path, content: str) -> None:
    """Write text strictly with LF newlines so Linux container scripts never fail on CRLF."""
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = content.replace("\r\n", "\n")
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(normalized)


def export_harbor_task(
    harbor_root: Path,
    *,
    repo_map: RepoMap,
    spec: TaskSpec,
    solution: SolutionPatch,
    test_suite: GeneratedTestSuite,
    validation: ValidationResult,
    repo_url: str | None = None,
    nop_reward: float | None = None,
    oracle_reward: float | None = None,
) -> Path:
    """Export one verified task as a complete Harbor 0.25.x task folder."""
    task_dir = harbor_root / spec.id
    task_dir.mkdir(parents=True, exist_ok=True)

    resolved_url = (
        normalize_repo_url(repo_url)
        or normalize_repo_url(repo_map.repo_url)
        or KNOWN_REPO_URLS.get(repo_map.repo_name.lower())
        or "https://github.com/pallets/click.git"
    )
    if len(repo_map.base_commit) != 40:
        raise ValueError(
            f"Harbor task requires a full 40-character git commit hash, got: "
            f"{repo_map.base_commit!r}"
        )

    # 1. instruction.md (only file visible to evaluated coding agents)
    _write_lf(task_dir / "instruction.md", _render_instruction_markdown(spec, repo_map))

    # 2. environment/Dockerfile
    env_dir = task_dir / "environment"
    env_dir.mkdir(exist_ok=True)
    _write_lf(
        env_dir / "Dockerfile",
        _render_harbor_dockerfile(resolved_url, repo_map.base_commit),
    )

    # 3. solution/ (fix.patch + solve.sh)
    sol_dir = task_dir / "solution"
    sol_dir.mkdir(exist_ok=True)
    diff_content = solution.diff if solution.diff.endswith("\n") else solution.diff + "\n"
    _write_lf(sol_dir / "fix.patch", diff_content)
    _write_lf(
        sol_dir / "solve.sh",
        "#!/bin/bash\nset -euo pipefail\ncd /app\ngit apply /solution/fix.patch\n",
    )

    # 4. tests/ (feature test + fail_to_pass.json + pass_to_pass.json + grade.py + test.sh)
    tests_dir = task_dir / "tests"
    tests_dir.mkdir(exist_ok=True)
    feature_test_name = f"test_feature_{spec.id}.py"
    _write_lf(tests_dir / feature_test_name, test_suite.code)

    base_passed_names = {
        node.split("::")[-1].split("[")[0]
        for node, outcome in (
            validation.base_run.node_outcomes.items() if validation.base_run else []
        )
        if outcome == "PASSED"
    }
    all_feature_names = sorted(test_suite.test_requirement_map.keys())
    fail_to_pass = [
        f"tests/{feature_test_name}::{name}"
        for name in all_feature_names
        if name not in base_passed_names
    ]
    extra_pass_to_pass = [
        f"tests/{feature_test_name}::{name}"
        for name in all_feature_names
        if name in base_passed_names
    ]
    # Fallback: if base_run had no per-node parse, preserve all feature tests in fail_to_pass.
    if not fail_to_pass and all_feature_names:
        fail_to_pass = [f"tests/{feature_test_name}::{name}" for name in all_feature_names]
        extra_pass_to_pass = []
    pass_to_pass = sorted(repo_map.existing_tests) + extra_pass_to_pass
    _write_lf(tests_dir / "fail_to_pass.json", json.dumps(fail_to_pass, indent=2) + "\n")
    _write_lf(tests_dir / "pass_to_pass.json", json.dumps(pass_to_pass, indent=2) + "\n")
    _write_lf(tests_dir / "grade.py", _render_grade_py(feature_test_name))
    _write_lf(
        tests_dir / "test.sh",
        "#!/bin/bash\nset -u\nmkdir -p /logs/verifier\npython /tests/grade.py\n",
    )

    # 5. task.toml (Harbor 0.25.x schema_version = "1.4")
    metadata: dict[str, object] = {
        "task_id": spec.id,
        "base_commit": repo_map.base_commit,
        "repository": resolved_url,
        "license": repo_map.license_name or "BSD-3-Clause",
        "difficulty": spec.difficulty.value,
        "category": "feature_development",
        "task_type": spec.task_type.value,
        "domain_entity": spec.domain_entity,
        "repeat_runs": max(1, len(validation.solution_runs)),
    }
    if validation.mutation and validation.mutation.ran:
        metadata["mutation_score"] = round(validation.mutation.score, 4)
    if nop_reward is not None:
        metadata["baseline_nop_reward"] = nop_reward
    if oracle_reward is not None:
        metadata["oracle_reward"] = oracle_reward

    config_dict = {
        "schema_version": "1.4",
        "metadata": metadata,
        "verifier": {"timeout_sec": 300.0},
        "agent": {"timeout_sec": 300.0},
        "environment": {"build_timeout_sec": 600.0},
    }
    _write_lf(task_dir / "task.toml", toml.dumps(config_dict))
    return task_dir

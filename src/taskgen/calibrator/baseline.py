"""Run a baseline solver without reference solution to estimate empirical difficulty."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path

from taskgen.llm import LLMClient
from taskgen.proposer.generator import extract_json_object
from taskgen.sandbox.base import SandboxRunner
from taskgen.schemas import GeneratedTestSuite, RepoMap, TaskSpec
from taskgen.solver.generator import (
    PatchApplyError,
    SolutionGenerationError,
    _extract_file_blocks,
    apply_unified_diff,
    build_unified_diff_from_files,
)

BASELINE_SYSTEM_PROMPT = """You are attempting to solve a coding task from its specification alone.
Output modified files using:
=== FILE: relative/path.py ===
```python
# complete updated file contents
```
"""


class BaselineCalibrator:
    """Estimates task difficulty by running baseline attempts against the generated tests."""

    def __init__(self, llm: LLMClient, sandbox: SandboxRunner) -> None:
        self.llm = llm
        self.sandbox = sandbox

    def calibrate(
        self,
        repo_dir: Path,
        repo_map: RepoMap,
        spec: TaskSpec,
        test_suite: GeneratedTestSuite,
        *,
        attempts: int = 1,
    ) -> float:
        """Return baseline solve rate in [0.0, 1.0] across `attempts` independent tries."""
        if attempts <= 0:
            return 0.0

        files_ctx: dict[str, str] = {}
        for rel in spec.files_likely_touched:
            p = repo_dir / rel
            if p.is_file():
                files_ctx[rel] = p.read_text(encoding="utf-8")
        rendered_files = "\n\n".join(
            f"=== FILE: {rel} ===\n{body}" for rel, body in files_ctx.items()
        )

        solved = 0
        for attempt_idx in range(1, attempts + 1):
            prompt = (
                f"Task specification:\n{spec.model_dump_json(indent=2)}\n\n"
                f"Repository files:\n{rendered_files}\n"
            )
            diff_text = ""
            try:
                raw = self.llm.complete(
                    BASELINE_SYSTEM_PROMPT,
                    prompt,
                    tag=f"baseline_{spec.id}_k{attempt_idx}",
                )
                cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
                blocks = _extract_file_blocks(cleaned)
                if blocks:
                    diff_text, _ = build_unified_diff_from_files(repo_dir, blocks)
                else:
                    payload = json.loads(extract_json_object(cleaned))
                    diff_text = str(payload.get("diff", ""))
            except (SolutionGenerationError, PatchApplyError, Exception):
                continue

            if not diff_text.strip():
                continue

            with tempfile.TemporaryDirectory(prefix=f"taskgen_cal_{spec.id}_") as tmp:
                workdir = Path(tmp) / "work"
                shutil.copytree(
                    repo_dir,
                    workdir,
                    ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", "output"),
                )
                rel_test = Path("tests") / test_suite.test_file_name
                (workdir / rel_test).parent.mkdir(parents=True, exist_ok=True)
                (workdir / rel_test).write_text(test_suite.code, encoding="utf-8")
                try:
                    apply_unified_diff(workdir, diff_text)
                except PatchApplyError:
                    continue

                run_res = self.sandbox.run_pytest(
                    workdir,
                    [rel_test.as_posix()],
                    run_index=0,
                    phase="solution",
                )
                if run_res.exit_code == 0 and run_res.passed > 0 and run_res.failed == 0:
                    solved += 1

        return round(solved / attempts, 4)

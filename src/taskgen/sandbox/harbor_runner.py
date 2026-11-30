"""Harbor 0.25.x CLI validation runner for Track 1 nop & oracle grading."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import sysconfig
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from taskgen.sandbox.docker_runner import find_docker_binary


@dataclass
class HarborRunResult:
    """Result from executing `harbor run -p <task_dir> -a <agent>`."""

    agent: Literal["nop", "oracle"]
    exit_code: int
    reward: float | None
    output_dir: Path
    stdout: str
    stderr: str


def find_harbor_binary() -> str | None:
    """Locate the `harbor` CLI binary on PATH or user Python Scripts directories."""
    on_path = shutil.which("harbor")
    if on_path:
        return on_path

    candidates: list[Path] = [
        Path(sys.executable).parent / "harbor.exe",
        Path(sys.executable).parent / "Scripts" / "harbor.exe",
        Path(sys.executable).parent / "harbor",
    ]
    scripts_dir = sysconfig.get_path("scripts")
    if scripts_dir:
        candidates.append(Path(scripts_dir) / "harbor.exe")
        candidates.append(Path(scripts_dir) / "harbor")
    user_scripts = sysconfig.get_path("scripts", f"{os.name}_user")
    if user_scripts:
        candidates.append(Path(user_scripts) / "harbor.exe")
        candidates.append(Path(user_scripts) / "harbor")

    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _harbor_env(harbor_bin: str) -> dict[str, str]:
    env = os.environ.copy()
    extra_dirs = [str(Path(harbor_bin).parent)]
    docker_bin = find_docker_binary()
    if docker_bin:
        extra_dirs.append(str(Path(docker_bin).parent))
    current = env.get("PATH", "")
    env["PATH"] = os.pathsep.join([*extra_dirs, current])
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _extract_reward_from_job_dir(job_dir: Path) -> float | None:
    """Locate Harbor reward output, rejecting errored trials (e.g. VerifierOutputParseError)."""
    for result_file in sorted(job_dir.rglob("result.json")):
        try:
            data = json.loads(result_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        stats = data.get("stats")
        if isinstance(stats, dict) and int(stats.get("n_errors") or 0) > 0:
            return None
        vr = data.get("verifier_result")
        if isinstance(vr, dict):
            rewards = vr.get("rewards") or {}
            if "reward" in rewards and rewards["reward"] is not None:
                return float(rewards["reward"])

    for reward_json in sorted(job_dir.rglob("reward.json")):
        try:
            data = json.loads(reward_json.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "reward" in data:
                return float(data["reward"])
        except Exception:
            pass

    for reward_txt in sorted(job_dir.rglob("reward.txt")):
        try:
            return float(reward_txt.read_text(encoding="utf-8").strip())
        except Exception:
            pass
    return None


def run_harbor_validation(
    task_dir: Path,
    *,
    agent: Literal["nop", "oracle"],
    output_dir: Path,
    timeout_seconds: int = 480,
) -> HarborRunResult:
    """Execute `harbor run -p <task_dir> -a <agent> -k 1 -o <output_dir> --no-delete -y`."""
    harbor_bin = find_harbor_binary()
    if harbor_bin is None:
        raise RuntimeError(
            "Harbor CLI is not installed. Install with `pip install \"harbor==0.25.*\"`."
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        harbor_bin,
        "run",
        "-p",
        str(task_dir.resolve()),
        "-a",
        agent,
        "-k",
        "1",
        "-o",
        str(output_dir.resolve()),
        "--no-delete",
        "-y",
    ]
    proc = subprocess.run(
        cmd,
        env=_harbor_env(harbor_bin),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
        check=False,
    )
    reward = _extract_reward_from_job_dir(output_dir)
    return HarborRunResult(
        agent=agent,
        exit_code=proc.returncode,
        reward=reward,
        output_dir=output_dir,
        stdout=proc.stdout,
        stderr=proc.stderr,
    )

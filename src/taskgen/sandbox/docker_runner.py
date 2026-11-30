"""Docker sandbox runner using pinned base image and isolated --network=none containers."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Literal

from taskgen.config import DEFAULT_DOCKER_IMAGE
from taskgen.sandbox.base import (
    SandboxError,
    SandboxRunner,
    SandboxUnavailableError,
    parse_mutmut_output,
    parse_pytest_output,
)
from taskgen.schemas import MutationResult, PytestRunResult, SandboxMode


def find_docker_binary() -> str | None:
    """Locate the docker CLI executable on PATH or standard Windows Desktop install paths."""
    on_path = shutil.which("docker")
    if on_path:
        return on_path

    candidates = [
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "Programs"
        / "DockerDesktop"
        / "resources"
        / "bin"
        / "docker.exe",
        Path(os.environ.get("ProgramFiles", ""))
        / "Docker"
        / "Docker"
        / "resources"
        / "bin"
        / "docker.exe",
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "Programs"
        / "Docker"
        / "Docker"
        / "resources"
        / "bin"
        / "docker.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def render_task_dockerfile(base_image: str = DEFAULT_DOCKER_IMAGE) -> str:
    """Render a deterministic Dockerfile for running repo tests in isolation."""
    return (
        f"FROM {base_image}\n"
        "ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 "
        "PYTHONUTF8=1 PYTHONIOENCODING=utf-8\n"
        "WORKDIR /workspace\n"
        "COPY . /workspace\n"
        "RUN if [ -f requirements.txt ]; then pip install --no-cache-dir -r requirements.txt; fi\n"
        "RUN pip install --no-cache-dir pytest==8.3.5 mutmut==2.5.1 flit_core==3.12.0\n"
        'CMD ["pytest", "-v", "--tb=short"]\n'
    )


def _render_base_env_dockerfile(base_image: str, has_requirements: bool) -> str:
    req_step = (
        "COPY requirements.txt /tmp/requirements.txt\n"
        "RUN pip install --no-cache-dir -r /tmp/requirements.txt\n"
        if has_requirements
        else ""
    )
    return (
        f"FROM {base_image}\n"
        "ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 "
        "PYTHONUTF8=1 PYTHONIOENCODING=utf-8\n"
        "RUN apt-get update && apt-get install -y --no-install-recommends less \\\n"
        "    && rm -rf /var/lib/apt/lists/*\n"
        "WORKDIR /work\n"
        f"{req_step}"
        "RUN pip install --no-cache-dir pytest==8.3.5 mutmut==2.5.1 flit_core==3.12.0\n"
    )


class DockerSandboxRunner(SandboxRunner):
    """Executes tests and mutmut inside a fresh Docker container with --network=none."""

    mode = SandboxMode.DOCKER

    def __init__(self, base_image: str = DEFAULT_DOCKER_IMAGE) -> None:
        self.base_image = base_image
        self._docker_bin: str | None = None
        self._resolved_digest: str | None = None
        self._built_env_images: dict[str, str] = {}

    def _docker(self) -> str:
        if self._docker_bin is None:
            self._docker_bin = find_docker_binary()
        if self._docker_bin is None:
            raise SandboxUnavailableError(
                "Docker CLI is not installed. Install Docker Desktop or pass --sandbox-mode local."
            )
        return self._docker_bin

    def _docker_env(self) -> dict[str, str]:
        """Ensure Docker Desktop bin dir and UTF-8 stdio encoding are set for subprocesses."""
        env = os.environ.copy()
        bin_dir = str(Path(self._docker()).parent)
        current_path = env.get("PATH", "")
        if bin_dir and bin_dir not in current_path:
            env["PATH"] = f"{bin_dir}{os.pathsep}{current_path}"
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        return env

    def check_available(self) -> None:
        docker_bin = self._docker()
        proc = subprocess.run(
            [docker_bin, "info"],
            env=self._docker_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
        if proc.returncode != 0:
            raise SandboxUnavailableError(
                "Docker daemon is not reachable. Start Docker Desktop and wait for it to become "
                f"ready. Details: {proc.stderr.strip() or proc.stdout.strip()}"
            )

    def resolve_image_digest(self) -> str:
        if self._resolved_digest is not None:
            return self._resolved_digest
        docker_bin = self._docker()
        self.check_available()

        env = self._docker_env()
        inspect_local = subprocess.run(
            [docker_bin, "inspect", "--format={{index .RepoDigests 0}}", self.base_image],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
        if inspect_local.returncode != 0 or not inspect_local.stdout.strip():
            subprocess.run(
                [docker_bin, "pull", self.base_image],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                check=False,
            )
            inspect_local = subprocess.run(
                [docker_bin, "inspect", "--format={{index .RepoDigests 0}}", self.base_image],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=False,
            )

        digest = inspect_local.stdout.strip()
        if inspect_local.returncode == 0 and digest:
            self._resolved_digest = digest
        else:
            self._resolved_digest = self.base_image
        return self._resolved_digest

    def _ensure_env_image(self, workspace_dir: Path) -> str:
        """Build or reuse a cached dependency image for the target repo."""
        req_file = workspace_dir / "requirements.txt"
        req_bytes = req_file.read_bytes() if req_file.is_file() else b""
        cache_key = hashlib.sha256(
            f"v2|{self.base_image}|{req_bytes.decode('utf-8', errors='ignore')}".encode()
        ).hexdigest()[:12]

        if cache_key in self._built_env_images:
            return self._built_env_images[cache_key]

        docker_bin = self._docker()
        image_tag = f"taskgen-env:{cache_key}"

        env = self._docker_env()
        # Reuse image if Docker already has it locally
        exists_proc = subprocess.run(
            [docker_bin, "image", "inspect", image_tag],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
        if exists_proc.returncode == 0:
            self._built_env_images[cache_key] = image_tag
            return image_tag

        with tempfile.TemporaryDirectory(prefix="taskgen_env_ctx_") as tmp:
            ctx_dir = Path(tmp)
            if req_file.is_file():
                (ctx_dir / "requirements.txt").write_bytes(req_bytes)
            dockerfile_path = ctx_dir / "Dockerfile.env"
            dockerfile_path.write_text(
                _render_base_env_dockerfile(self.base_image, req_file.is_file()),
                encoding="utf-8",
            )
            build_proc = subprocess.run(
                [
                    docker_bin,
                    "build",
                    "-f",
                    str(dockerfile_path),
                    "-t",
                    image_tag,
                    str(ctx_dir),
                ],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                check=False,
            )
            if build_proc.returncode != 0:
                raise SandboxError(
                    f"Docker environment build failed:\n{build_proc.stderr}\n{build_proc.stdout}"
                )

        self._built_env_images[cache_key] = image_tag
        return image_tag

    def run_pytest(
        self,
        workspace_dir: Path,
        test_targets: list[str],
        *,
        run_index: int = 0,
        phase: Literal["base", "solution", "existing"] = "solution",
        timeout_seconds: int = 60,
    ) -> PytestRunResult:
        self.check_available()
        docker_bin = self._docker()
        image_tag = self._ensure_env_image(workspace_dir)
        quoted_targets = " ".join(f'"{t}"' for t in test_targets)
        shell_cmd = (
            "cp -r /src /tmp/work && cd /tmp/work && PYTHONPATH=/tmp/work/src:/tmp/work "
            'pytest -v --tb=short -o "markers=req: requirement coverage marker" '
            f'-W "ignore:Unknown pytest.mark:pytest.PytestUnknownMarkWarning" {quoted_targets}'
        )
        cmd = [
            docker_bin,
            "run",
            "--rm",
            "--network=none",
            "--cpus=1.0",
            "--memory=1g",
            "-e",
            "PYTHONUTF8=1",
            "-e",
            "PYTHONIOENCODING=utf-8",
            "-v",
            f"{workspace_dir.resolve()}:/src:ro",
            image_tag,
            "sh",
            "-c",
            shell_cmd,
        ]
        start = self._timer()
        try:
            proc = subprocess.run(
                cmd,
                env=self._docker_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise SandboxError(f"Docker pytest timed out after {timeout_seconds}s") from exc

        elapsed = self._timer() - start
        return parse_pytest_output(
            proc.stdout,
            proc.stderr,
            proc.returncode,
            run_index=run_index,
            phase=phase,
            duration_seconds=elapsed,
        )

    def run_mutation_testing(
        self,
        workspace_dir: Path,
        target_files: list[str],
        test_targets: list[str],
        *,
        touched_lines: dict[str, set[int]] | None = None,
        min_score: float = 0.60,
        timeout_seconds: int = 240,
    ) -> MutationResult:
        self.check_available()
        docker_bin = self._docker()
        image_tag = self._ensure_env_image(workspace_dir)
        py_targets = [
            f for f in target_files if f.endswith(".py") and (workspace_dir / f).is_file()
        ]
        if not py_targets:
            return MutationResult(
                ran=False,
                summary="No Python source files modified to mutate",
            )

        paths_arg = ",".join(py_targets)
        runner_arg = (
            "env PYTHONPATH=/tmp/work/src:/tmp/work pytest -q --tb=no -o markers=req:req "
            "-W ignore::pytest.PytestUnknownMarkWarning "
            + " ".join(test_targets)
        )
        touched_json = json.dumps({k: sorted(v) for k, v in (touched_lines or {}).items()})
        mutmut_argv_json = json.dumps(
            [
                "mutmut",
                "run",
                "--paths-to-mutate",
                paths_arg,
                "--runner",
                runner_arg,
                "--CI",
                "--simple-output",
                "--no-progress",
            ]
        )
        # Run mutmut inside /tmp/work via _run_mutmut.py (shimming toml.load -> tomllib for modern
        # pyproject.toml files that break toml==0.10.2) and pre_mutation to scope to touched lines.
        py_script = f"""import json, pathlib, sqlite3, subprocess, sys
touched = json.loads({touched_json!r})
if touched:
    cfg = '''import json
TOUCHED = json.loads({touched_json!r})
def pre_mutation(context):
    fname = str(getattr(context, "filename", "") or "").replace("\\\\\\\\", "/")
    ln1 = int(getattr(context, "current_line_index", -1)) + 1
    for k, lines in TOUCHED.items():
        if fname.endswith(k) and (ln1 in set(lines) or (ln1 - 1) in set(lines)):
            return
    context.skip = True
'''
    pathlib.Path("mutmut_config.py").write_text(cfg, encoding="utf-8")
pathlib.Path("_mutmut_argv.json").write_text({mutmut_argv_json!r}, encoding="utf-8")
runner_code = '''import json, os, sys, tomllib, toml
def _toml_load(f, *a, **kw):
    if isinstance(f, (str, os.PathLike)):
        with open(f, "rb") as fp:
            return tomllib.load(fp)
    if isinstance(f, (list, tuple)):
        merged = {{}}
        for p in f:
            merged.update(_toml_load(p))
        return merged
    raw = f.read()
    return tomllib.loads(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw)
toml.load = _toml_load
toml.loads = lambda s, *a, **kw: tomllib.loads(s)
if __name__ == "__main__":
    with open("_mutmut_argv.json", "r", encoding="utf-8") as _fp:
        sys.argv = json.load(_fp)
    from mutmut.__main__ import climain
    climain()
'''
pathlib.Path("_run_mutmut.py").write_text(runner_code, encoding="utf-8")
p = subprocess.run(
    [sys.executable, "_run_mutmut.py"],
    capture_output=True,
    text=True,
    encoding="utf-8",
    errors="replace",
)
print(p.stdout)
print(p.stderr, file=sys.stderr)
if not pathlib.Path(".mutmut-cache").exists():
    print(f"MUTMUT_NO_CACHE rc={{p.returncode}}", file=sys.stderr)
    sys.exit(1)
con = sqlite3.connect(".mutmut-cache")
rows = con.execute(
    "SELECT s.filename, l.line_number, m.status "
    "FROM Mutant m JOIN Line l ON m.line = l.id JOIN SourceFile s ON l.sourcefile = s.id"
).fetchall()
filtered = [
    r for r in rows
    if any(
        r[0].replace("\\\\", "/").endswith(k) and ((r[1] + 1) in set(v) or r[1] in set(v))
        for k, v in touched.items()
    )
]
use_rows = filtered if filtered else rows
killed = sum(1 for _, _, st in use_rows if "killed" in str(st).lower())
survived_rows = [r for r in use_rows if "survived" in str(r[2]).lower()]
survived = len(survived_rows)
timeout = sum(1 for _, _, st in use_rows if "timeout" in str(st).lower())
surv_locs = sorted(set(str(r[0]).split("/")[-1] + ":" + str(r[1] + 1) for r in survived_rows))[:6]
print("SURVIVED_LINES:", ",".join(surv_locs))
print(f"MUTMUT_SUMMARY killed={{killed}} survived={{survived}} timeout={{timeout}}")
"""
        b64_script = base64.b64encode(py_script.encode("utf-8")).decode("ascii")
        shell_cmd = (
            "cp -r /src /tmp/work && cd /tmp/work && "
            f"python -c \"import base64; exec(base64.b64decode('{b64_script}'))\""
        )
        cmd = [
            docker_bin,
            "run",
            "--rm",
            "--network=none",
            "--cpus=1.0",
            "--memory=1g",
            "-e",
            "PYTHONUTF8=1",
            "-e",
            "PYTHONIOENCODING=utf-8",
            "-v",
            f"{workspace_dir.resolve()}:/src:ro",
            image_tag,
            "sh",
            "-c",
            shell_cmd,
        ]
        try:
            proc = subprocess.run(
                cmd,
                env=self._docker_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise SandboxError(f"Docker mutmut timed out after {timeout_seconds}s") from exc

        return parse_mutmut_output(proc.stdout, proc.stderr, min_score=min_score)

"""End-to-end demo script running taskgen in Docker on both example repositories."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    """Run taskgen Phase 4 on shop_app and todo_api inside Docker."""
    runs = [
        ("shop_app", ROOT / "examples" / "shop_app", 8, ROOT / "output" / "shop_app"),
        ("todo_api", ROOT / "examples" / "todo_api", 3, ROOT / "output" / "todo_api"),
    ]
    for name, repo_dir, n_tasks, out_dir in runs:
        print(f"\n=== Running taskgen on {name} (n={n_tasks}, seed=42, docker) ===")
        cmd = [
            sys.executable,
            "-m",
            "taskgen.cli",
            "--repo",
            str(repo_dir),
            "--n",
            str(n_tasks),
            "--seed",
            "42",
            "--phase",
            "4",
            "--sandbox-mode",
            "docker",
            "--output",
            str(out_dir),
        ]
        subprocess.run(cmd, check=True)
        print(f"Report generated: {out_dir / 'report.html'}")


if __name__ == "__main__":
    main()

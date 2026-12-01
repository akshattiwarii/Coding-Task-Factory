"""End-to-end demo script running taskgen in Track 1 mode on pallets/click."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    """Run taskgen Track 1 Phase 4 + Harbor verification on pallets/click inside Docker."""
    repo_dir = ROOT / "repos" / "click"
    out_dir = ROOT / "output" / "track1_click"
    print("\n=== Running taskgen Track 1 on pallets/click (n=25, target=5, seed=42, docker) ===")
    cmd = [
        sys.executable,
        "-m",
        "taskgen.cli",
        "--repo",
        str(repo_dir),
        "--track",
        "1",
        "--n",
        "25",
        "--target-accepted",
        "5",
        "--seed",
        "42",
        "--phase",
        "4",
        "--sandbox-mode",
        "docker",
        "--model",
        "gemini-3.1-flash-lite",
        "--no-calibrate",
        "--output",
        str(out_dir),
    ]
    subprocess.run(cmd, check=True)
    print(f"Report generated: {out_dir / 'report.html'}")


if __name__ == "__main__":
    main()

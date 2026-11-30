"""Harbor verifier scorer checking pass_to_pass and fail_to_pass tests."""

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
    (VERIFIER_DIR / "reward.txt").write_text(f"{reward}\n", encoding="utf-8")
    (VERIFIER_DIR / "reward.json").write_text(
        json.dumps({"reward": reward, **summary}, indent=2),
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
            {"regression_passed": False, "regression_exit_code": reg_proc.returncode},
        )
        return 0

    # 2. Run generated feature tests (fail_to_pass)
    xml_path = Path("/tmp/feature_junit.xml")
    feat_test = TESTS_DIR / 'test_feature_task_012_bash_completion_version_cache.py'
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
            f"--junitxml={xml_path}",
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
    passed = 0
    total = len(f2p_list)
    if xml_path.is_file():
        root = ET.fromstring(xml_path.read_text(encoding="utf-8"))
        cases = list(root.iter("testcase"))
        if cases:
            total = max(total, len(cases))
            passed = sum(
                1
                for c in cases
                if c.find("failure") is None
                and c.find("error") is None
                and c.find("skipped") is None
            )

    if total > 0 and passed >= total and feat_proc.returncode == 0:
        reward = 1.0
    else:
        reward = 0.0

    _write_reward(
        reward,
        {
            "regression_passed": True,
            "feature_passed": passed,
            "feature_total": total,
            "feature_exit_code": feat_proc.returncode,
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

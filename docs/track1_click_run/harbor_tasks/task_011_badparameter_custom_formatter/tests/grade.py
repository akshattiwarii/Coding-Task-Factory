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
    # Harbor 0.25.x Verifier._parse_reward_json rejects non-(int|float) values (e.g. lists).
    numeric_payload = {
        "reward": float(reward),
        **{
            k: (1 if v else 0) if isinstance(v, bool) else v
            for k, v in summary.items()
            if isinstance(v, (int, float))
        },
    }
    (VERIFIER_DIR / "reward.json").write_text(
        json.dumps(numeric_payload, indent=2),
        encoding="utf-8",
    )
    (VERIFIER_DIR / "details.json").write_text(
        json.dumps({"reward": float(reward), **summary}, indent=2),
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
    feat_test = TESTS_DIR / 'test_feature_task_011_badparameter_custom_formatter.py'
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
    p2p_list = json.loads((TESTS_DIR / "pass_to_pass.json").read_text(encoding="utf-8"))
    f2p_names = [item.split("::")[-1].split("[")[0] for item in f2p_list]
    p2p_feature_names = [
        item.split("::")[-1].split("[")[0]
        for item in p2p_list
        if item.startswith("tests/test_feature_task_011_badparameter_custom_formatter.py::")
    ]

    case_results: dict[str, list[bool]] = {}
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
        {
            "regression_passed": not p2p_failed,
            "pass_to_pass_failed_count": len(p2p_failed),
            "pass_to_pass_failed": p2p_failed,
            "feature_passed": passed,
            "feature_total": total,
            "feature_exit_code": feat_proc.returncode,
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

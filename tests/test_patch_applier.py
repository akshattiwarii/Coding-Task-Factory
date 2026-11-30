"""Unit tests for unified diff parsing and patching."""

from __future__ import annotations

from pathlib import Path

import pytest

from taskgen.solver import PatchApplyError, apply_unified_diff


def test_apply_unified_diff_modifies_and_creates_files(tmp_path: Path):
    src = tmp_path / "sample.py"
    src.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

    diff = """--- a/sample.py
+++ b/sample.py
@@ -1,2 +1,3 @@
 def add(a, b):
+    # add two numbers
     return a + b
--- /dev/null
+++ b/extra.txt
@@ -0,0 +1,1 @@
+hello world
"""
    modified = apply_unified_diff(tmp_path, diff)
    assert modified == ["sample.py", "extra.txt"]
    assert "# add two numbers" in src.read_text(encoding="utf-8")
    assert (tmp_path / "extra.txt").read_text(encoding="utf-8").strip() == "hello world"


def test_apply_unified_diff_rejects_path_traversal(tmp_path: Path):
    diff = """--- a/../../evil.py
+++ b/../../evil.py
@@ -1,1 +1,1 @@
-x = 1
+x = 2
"""
    with pytest.raises(PatchApplyError):
        apply_unified_diff(tmp_path, diff)


def test_apply_unified_diff_raises_on_context_mismatch(tmp_path: Path):
    (tmp_path / "sample.py").write_text("x = 1\n", encoding="utf-8")
    diff = """--- a/sample.py
+++ b/sample.py
@@ -1,1 +1,1 @@
-non_existent = 99
+x = 2
"""
    with pytest.raises(PatchApplyError):
        apply_unified_diff(tmp_path, diff)

"""Reference solution generator and unified diff patch applier."""

from __future__ import annotations

import ast
import difflib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from taskgen.llm import LLMClient
from taskgen.proposer.generator import extract_json_object
from taskgen.schemas import RepoMap, SolutionPatch, TaskSpec

SYSTEM_PROMPT = """You are a senior Python engineer implementing a reference solution for a task.
Output a concise SUMMARY line followed by updated Python file(s) using EITHER surgical EDIT blocks
(preferred for large files) OR complete FILE blocks:

Preferred for existing files (especially files >300 lines):
SUMMARY: Brief one-line description of the change
=== EDIT: relative/path.py ===
<<< SEARCH
# exact contiguous lines from the repository file
=== REPLACE
# updated replacement lines
>>> END

Or for files under 350 lines or new files:
=== FILE: relative/path.py ===
```python
# complete updated contents of relative/path.py
```

Rules:
- Only output files you modified or created, using exact relative paths
  (e.g. `src/click/formatting.py` or `store.py`).
- In `=== EDIT: ... ===`, every `<<< SEARCH` block MUST match exact verbatim lines from the
  shown file (including indentation). Multiple hunks under one `=== EDIT: ... ===` are supported.
- In `=== FILE: ... ===`, include the ENTIRE file content inside the fenced python block.
- Preserve existing module variables, public APIs, defaults, `to_info_dict()` schemas,
  and tests unless changed by the spec.
- Avoid adding unnecessary top-level stdlib imports in package modules imported at startup; import
  new helpers inside functions/methods when appropriate, and emit zero warnings.
"""

_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class PatchApplyError(RuntimeError):
    """Raised when a unified diff cannot be safely parsed or applied."""


class SolutionGenerationError(RuntimeError):
    """Raised when the solver fails to produce a valid SolutionPatch."""


@dataclass
class _Hunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[str]


@dataclass
class _FilePatch:
    old_path: str
    new_path: str
    hunks: list[_Hunk]


def _strip_diff_prefix(path_token: str) -> str:
    token = path_token.strip().split("\t")[0]
    if token == "/dev/null":
        return token
    if token.startswith("a/") or token.startswith("b/"):
        return token[2:]
    return token


def _validate_rel_path(repo_root: Path, rel_path: str) -> Path:
    candidate = Path(rel_path)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise PatchApplyError(f"Unsafe path in patch: {rel_path}")
    resolved = (repo_root / candidate).resolve()
    root_resolved = repo_root.resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise PatchApplyError(f"Path escapes repository root: {rel_path}")
    return resolved


def parse_unified_diff(diff_text: str) -> list[_FilePatch]:
    """Parse a multi-file unified diff string into structured file patches."""
    lines = diff_text.splitlines()
    file_patches: list[_FilePatch] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.startswith("--- "):
            i += 1
            continue
        if i + 1 >= len(lines) or not lines[i + 1].startswith("+++ "):
            raise PatchApplyError(f"Missing +++ header after {line!r}")

        old_path = _strip_diff_prefix(line[4:])
        new_path = _strip_diff_prefix(lines[i + 1][4:])
        i += 2

        hunks: list[_Hunk] = []
        while i < len(lines) and not lines[i].startswith("--- "):
            if lines[i].startswith("@@ "):
                m = _HUNK_HEADER_RE.match(lines[i])
                if not m:
                    raise PatchApplyError(f"Invalid hunk header: {lines[i]!r}")
                old_start = int(m.group(1))
                old_count = int(m.group(2) or "1")
                new_start = int(m.group(3))
                new_count = int(m.group(4) or "1")
                i += 1
                hunk_lines: list[str] = []
                while i < len(lines) and not lines[i].startswith(("@@ ", "--- ", "diff --git ")):
                    hline = lines[i]
                    if hline == r"\ No newline at end of file":
                        i += 1
                        continue
                    if not hline or hline[0] in {" ", "+", "-"}:
                        hunk_lines.append(hline if hline else " ")
                        i += 1
                    else:
                        break
                hunks.append(_Hunk(old_start, old_count, new_start, new_count, hunk_lines))
            else:
                i += 1

        if not hunks:
            raise PatchApplyError(f"No hunks found for file {new_path}")
        file_patches.append(_FilePatch(old_path=old_path, new_path=new_path, hunks=hunks))

    if not file_patches:
        raise PatchApplyError("No file headers found in unified diff")
    return file_patches


def _find_hunk_position(orig_lines: list[str], expected_old: list[str], hint_idx: int) -> int:
    if not expected_old:
        return max(0, min(hint_idx, len(orig_lines)))

    max_start = len(orig_lines) - len(expected_old)
    candidates = [hint_idx]
    for offset in range(1, len(orig_lines) + 1):
        if hint_idx - offset >= 0:
            candidates.append(hint_idx - offset)
        if hint_idx + offset <= max_start:
            candidates.append(hint_idx + offset)

    for pos in candidates:
        if 0 <= pos <= max_start and orig_lines[pos : pos + len(expected_old)] == expected_old:
            return pos

    # Fallback: tolerate trailing whitespace differences from LLM-generated diffs
    expected_stripped = [line.rstrip() for line in expected_old]
    for pos in candidates:
        if 0 <= pos <= max_start:
            window = [line.rstrip() for line in orig_lines[pos : pos + len(expected_old)]]
            if window == expected_stripped:
                return pos

    raise PatchApplyError(
        f"Hunk context mismatch near line {hint_idx + 1}; expected {expected_old[:3]!r}"
    )


def _resolve_patch_target(root: Path, rel_path: str, *, is_new: bool) -> tuple[str, Path]:
    target = _validate_rel_path(root, rel_path)
    if is_new or target.exists():
        return rel_path, target

    # Strip accidental repo directory prefix emitted by LLMs (e.g. examples/shop_app/routes.py)
    parts = Path(rel_path).parts
    for start in range(1, len(parts)):
        sub_rel = Path(*parts[start:]).as_posix()
        candidate = _validate_rel_path(root, sub_rel)
        if candidate.exists():
            return sub_rel, candidate
    return rel_path, target


def extract_touched_lines_by_file(diff_text: str) -> dict[str, set[int]]:
    """Return 1-based new-file line numbers added or modified by a unified diff."""
    patches = parse_unified_diff(diff_text)
    touched: dict[str, set[int]] = {}
    for fp in patches:
        if fp.new_path == "/dev/null":
            continue
        lines_set = touched.setdefault(fp.new_path, set())
        for hunk in fp.hunks:
            cur_new = hunk.new_start
            for hline in hunk.lines:
                tag = hline[0]
                if tag == " ":
                    cur_new += 1
                elif tag == "+":
                    lines_set.add(cur_new)
                    cur_new += 1
                # '-' lines do not advance new-file line cursor
    return touched


def apply_unified_diff(repo_dir: Path | str, diff_text: str) -> list[str]:
    """Apply a unified diff onto repo_dir and return list of modified relative paths."""
    root = Path(repo_dir).resolve()
    patches = parse_unified_diff(diff_text)
    modified: list[str] = []

    for fp in patches:
        is_new = fp.old_path == "/dev/null"
        is_delete = fp.new_path == "/dev/null"
        rel = fp.old_path if is_delete else fp.new_path
        rel, target = _resolve_patch_target(root, rel, is_new=is_new)

        if is_delete:
            if not target.exists():
                raise PatchApplyError(f"Cannot delete missing file: {rel}")
            target.unlink()
            modified.append(rel)
            continue

        if is_new:
            orig_lines: list[str] = []
        else:
            if not target.exists():
                raise PatchApplyError(f"Target file does not exist: {rel}")
            orig_lines = target.read_text(encoding="utf-8").splitlines()

        result_lines = list(orig_lines)
        delta = 0
        for hunk in fp.hunks:
            expected_old = [line[1:] for line in hunk.lines if line[0] in {" ", "-"}]
            replacement = [line[1:] for line in hunk.lines if line[0] in {" ", "+"}]
            hint = max(0, hunk.old_start - 1 + delta) if not is_new else 0
            pos = _find_hunk_position(result_lines, expected_old, hint)
            result_lines[pos : pos + len(expected_old)] = replacement
            delta += len(replacement) - len(expected_old)

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(result_lines) + "\n", encoding="utf-8")
        modified.append(rel)

    return modified


_FILE_HEADER_RE = re.compile(r"^=== FILE:\s*([^\r\n=]+?)\s*===\s*$", flags=re.MULTILINE)
_EDIT_HEADER_RE = re.compile(r"^=== EDIT:\s*([^\r\n=]+?)\s*===\s*$", flags=re.MULTILINE)
_SEARCH_REPLACE_RE = re.compile(
    r"<{3,7}\s*SEARCH[^\r\n]*\r?\n(.*?)\r?\n={3,7}(?:\s*REPLACE)?[^\r\n]*\r?\n"
    r"(.*?)\r?\n>{3,7}\s*END[^\r\n]*",
    flags=re.DOTALL,
)


def _extract_edit_blocks(repo_dir: Path, cleaned: str) -> dict[str, str]:
    """Apply === EDIT: path === (<<< SEARCH / === REPLACE / >>> END) hunks in memory."""
    matches = list(_EDIT_HEADER_RE.finditer(cleaned))
    if not matches:
        return {}
    updated: dict[str, str] = {}
    for idx, match in enumerate(matches):
        raw_rel = match.group(1).strip()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(cleaned)
        section = cleaned[start:end]
        # Stop before any trailing === FILE: header in the same response.
        file_next = _FILE_HEADER_RE.search(section)
        if file_next:
            section = section[: file_next.start()]

        rel, target = _resolve_patch_target(repo_dir, raw_rel, is_new=False)
        if not target.is_file():
            raise SolutionGenerationError(f"EDIT target file does not exist: {raw_rel}")
        text = updated.get(rel) or target.read_text(encoding="utf-8")

        hunks = list(_SEARCH_REPLACE_RE.finditer(section))
        if not hunks:
            # Retry after stripping optional wrapping markdown fences around the EDIT section.
            unwrapped = re.sub(r"^```[a-zA-Z0-9_-]*\s*\r?\n", "", section.strip())
            unwrapped = re.sub(r"\r?\n```\s*$", "", unwrapped)
            hunks = list(_SEARCH_REPLACE_RE.finditer(unwrapped))
        if not hunks:
            raise SolutionGenerationError(
                f"=== EDIT: {raw_rel} === contained no valid SEARCH/REPLACE blocks"
            )
        for hunk in hunks:
            search_block = hunk.group(1)
            replace_block = hunk.group(2)
            count = text.count(search_block)
            if count == 0:
                # Try matching with trailing spaces trimmed per line if exact match missed.
                stripped_search = "\n".join(ln.rstrip() for ln in search_block.splitlines())
                orig_lines = text.splitlines()
                s_lines = stripped_search.splitlines()
                matched_span: tuple[int, int] | None = None
                if s_lines:
                    matches_idx = [
                        i
                        for i in range(len(orig_lines) - len(s_lines) + 1)
                        if [ln.rstrip() for ln in orig_lines[i : i + len(s_lines)]] == s_lines
                    ]
                    if len(matches_idx) == 1:
                        pos_i = matches_idx[0]
                        matched_span = (pos_i, pos_i + len(s_lines))
                if matched_span is None:
                    # Fallback: line-strip unique match when block has >=2 non-empty lines.
                    non_empty = [ln.strip() for ln in s_lines if ln.strip()]
                    if len(non_empty) >= 2:
                        norm_s = [ln.strip() for ln in s_lines]
                        matches_strip = [
                            i
                            for i in range(len(orig_lines) - len(norm_s) + 1)
                            if [ln.strip() for ln in orig_lines[i : i + len(norm_s)]] == norm_s
                        ]
                        if len(matches_strip) == 1:
                            pos_i = matches_strip[0]
                            matched_span = (pos_i, pos_i + len(norm_s))
                            # Preserve original base indentation if uniform shift occurred.
                            orig_ind = next(
                                (
                                    len(ol) - len(ol.lstrip())
                                    for ol in orig_lines[pos_i : pos_i + len(norm_s)]
                                    if ol.strip()
                                ),
                                0,
                            )
                            search_ind = next(
                                (len(sl) - len(sl.lstrip()) for sl in s_lines if sl.strip()),
                                0,
                            )
                            shift = orig_ind - search_ind
                            if shift != 0:
                                rep_lines = replace_block.splitlines()
                                adjusted: list[str] = []
                                for rl in rep_lines:
                                    if not rl.strip():
                                        adjusted.append("")
                                    elif shift > 0:
                                        adjusted.append((" " * shift) + rl)
                                    elif rl.startswith(" " * (-shift)):
                                        adjusted.append(rl[-shift:])
                                    else:
                                        adjusted.append(rl)
                                replace_block = "\n".join(adjusted)
                if matched_span is not None:
                    orig_lines[matched_span[0] : matched_span[1]] = replace_block.splitlines()
                    text = "\n".join(orig_lines) + ("\n" if text.endswith("\n") else "")
                    continue

                hint_snippet = ""
                for sl in s_lines:
                    sig = sl.strip()
                    if sig.startswith(("def ", "class ")) or len(sig) >= 20:
                        needle = sig[:40].split("(")[0]
                        hit = next(
                            (idx for idx, ol in enumerate(orig_lines) if needle in ol),
                            None,
                        )
                        if hit is not None:
                            lo = max(0, hit - 4)
                            hi = min(len(orig_lines), hit + 30)
                            hint_snippet = (
                                f"\n\nActual verbatim lines in {rel} near `{needle}` "
                                "(copy SEARCH lines verbatim from here):\n```python\n"
                                + "\n".join(orig_lines[lo:hi])
                                + "\n```"
                            )
                            break
                raise SolutionGenerationError(
                    f"SEARCH block not found verbatim in {rel}:\n{search_block[:300]}"
                    f"{hint_snippet}"
                )
            if count > 1:
                raise SolutionGenerationError(
                    f"SEARCH block matched {count} locations in {rel}; include more context lines."
                )
            text = text.replace(search_block, replace_block, 1)

        if rel.endswith(".py"):
            try:
                ast.parse(text)
            except SyntaxError as exc:
                raise SolutionGenerationError(
                    f"Edited code for {rel} has invalid Python syntax: {exc}"
                ) from exc
        updated[rel] = text
    return updated


def _extract_file_blocks(cleaned: str) -> dict[str, str]:
    """Split multi-file LLM output on === FILE: path === headers without fence bleed."""
    matches = list(_FILE_HEADER_RE.finditer(cleaned))
    if not matches:
        return {}
    blocks: dict[str, str] = {}
    for idx, match in enumerate(matches):
        path = match.group(1).strip()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(cleaned)
        section = cleaned[start:end].strip()
        fence = re.search(r"```(?:python)?\s*\n(.*?)(?:```|$)", section, flags=re.DOTALL)
        if fence:
            code = fence.group(1)
        else:
            lines = section.splitlines()
            while lines and re.match(r"^\s*```[a-zA-Z0-9_-]*\s*$", lines[0]):
                lines.pop(0)
            while lines and re.match(r"^\s*```\s*$", lines[-1]):
                lines.pop()
            code = "\n".join(lines)
        if path.endswith(".py"):
            try:
                ast.parse(code)
            except SyntaxError as exc:
                raise SolutionGenerationError(
                    f"Generated code for {path} has invalid Python syntax: {exc}"
                ) from exc
        blocks[path] = code
    return blocks


def build_unified_diff_from_files(
    repo_dir: Path,
    updated_files: dict[str, str],
) -> tuple[str, list[str]]:
    """Compute an exact unified diff comparing repo_dir files against updated_files."""
    diff_chunks: list[str] = []
    modified_paths: list[str] = []

    for raw_rel, new_content in updated_files.items():
        rel = raw_rel.strip().replace("\\", "/")
        rel, target = _resolve_patch_target(repo_dir, rel, is_new=False)
        if not target.is_file():
            # Allow creating a new file safely inside repo_dir
            target = _validate_rel_path(repo_dir, rel)
            orig_lines: list[str] = []
            from_header = "/dev/null"
        else:
            rel = target.relative_to(repo_dir.resolve()).as_posix()
            orig_lines = target.read_text(encoding="utf-8").splitlines()
            from_header = f"a/{rel}"

        normalized_new = new_content.rstrip("\n")
        new_lines = normalized_new.splitlines() if normalized_new else []
        if orig_lines == new_lines:
            continue

        file_diff = list(
            difflib.unified_diff(
                orig_lines,
                new_lines,
                fromfile=from_header,
                tofile=f"b/{rel}",
                lineterm="",
            )
        )
        if file_diff:
            diff_chunks.append("\n".join(file_diff))
            modified_paths.append(rel)

    if not diff_chunks:
        raise SolutionGenerationError("LLM returned no file changes relative to base repository")

    return "\n".join(diff_chunks) + "\n", modified_paths


class SolutionSolver:
    """Generates a SolutionPatch (unified diff) for a given TaskSpec."""

    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    @staticmethod
    def _collect_context_files(repo_dir: Path, repo_map: RepoMap, spec: TaskSpec) -> dict[str, str]:
        selected: list[str] = []
        for path in spec.files_likely_touched:
            if path not in selected:
                selected.append(path)
        for mod in repo_map.modules:
            if not mod.is_test and mod.path not in selected and len(selected) < 4:
                selected.append(mod.path)

        mod_by_path = {m.path: m for m in repo_map.modules}
        spec_terms = {
            w.lower()
            for w in re.findall(
                r"[A-Za-z_][A-Za-z0-9_]{2,}",
                f"{spec.domain_entity} {spec.title} "
                + " ".join(r.description for r in spec.requirements),
            )
        }
        touched_set = set(spec.files_likely_touched)
        contents: dict[str, str] = {}
        for rel in selected:
            file_path = repo_dir / rel
            if not file_path.is_file():
                continue
            raw_text = file_path.read_text(encoding="utf-8")
            size_cap = 52000 if rel in touched_set else 18000
            if len(raw_text) <= size_cap:
                contents[rel] = raw_text
                continue

            # For very large files (e.g. src/click/core.py), extract header + matching
            # classes (including base classes and methods) and module-level functions.
            lines = raw_text.splitlines()
            chunks: list[str] = ["# lines 1-90 (module header/imports)\n" + "\n".join(lines[:90])]
            mod_info = mod_by_path.get(rel)
            budget = 45000 if rel in touched_set else 15000
            if mod_info:
                symbols: list[tuple[int, int, int, str]] = []
                ent_low = spec.domain_entity.lower()
                matched_bases: set[str] = set()
                for cls in mod_info.classes:
                    cname = cls.name.lower()
                    if ent_low in cname or any(
                        ent_low in m.name.lower() for m in cls.methods
                    ):
                        matched_bases.update(b.split("[")[0].strip().lower() for b in cls.bases)
                for cls in mod_info.classes:
                    cname = cls.name.lower()
                    method_hit = any(
                        ent_low in m.name.lower()
                        or any(t == m.name.lower() for t in spec_terms)
                        for m in cls.methods
                    )
                    if ent_low in cname or cname in matched_bases:
                        score = 3
                    elif method_hit:
                        score = 2
                    elif any(t in cname for t in spec_terms):
                        score = 1
                    else:
                        score = 0
                    symbols.append((score, cls.lineno, cls.end_lineno, f"class {cls.name}"))
                for fn in mod_info.functions:
                    fname = fn.name.lower()
                    score = 3 if ent_low in fname else (
                        1 if any(t in fname for t in spec_terms) else 0
                    )
                    symbols.append((score, fn.lineno, fn.end_lineno, f"def {fn.name}"))
                symbols.sort(key=lambda item: (-item[0], item[1]))
                for score, lineno, end_lineno, label in symbols:
                    if budget <= 0:
                        break
                    if score == 0 and len(chunks) > 1:
                        continue
                    s_idx = max(0, lineno - 1)
                    e_idx = min(len(lines), end_lineno)
                    snippet = f"# lines {s_idx + 1}-{e_idx} ({label})\n" + "\n".join(
                        lines[s_idx:e_idx]
                    )
                    snippet = snippet[:budget]
                    chunks.append(snippet)
                    budget -= len(snippet)
            contents[rel] = "\n\n# ... (omitted lines) ...\n\n".join(chunks)
        return contents

    def solve(
        self,
        repo_dir: Path,
        repo_map: RepoMap,
        spec: TaskSpec,
        *,
        error_feedback: str | None = None,
        attempt: int = 1,
    ) -> SolutionPatch:
        """Generate a validated SolutionPatch for spec against repo_dir."""
        files_ctx = self._collect_context_files(repo_dir, repo_map, spec)
        rendered_files = "\n\n".join(
            f"=== FILE: {rel} ===\n{body}" for rel, body in files_ctx.items()
        )
        feedback_section = (
            f"\n\nPrevious attempt failed validation with error:\n{error_feedback}\n"
            "Fix the implementation so all requirements and tests pass."
            if error_feedback
            else ""
        )

        prompt = (
            f"Task specification:\n{spec.model_dump_json(indent=2)}\n\n"
            f"Repository files:\n{rendered_files}"
            f"{feedback_section}"
        )
        raw = self.llm.complete(
            SYSTEM_PROMPT,
            prompt,
            tag=f"solver_{spec.id}_a{attempt}",
        )
        cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()

        # Primary path: surgical === EDIT: path === blocks and/or === FILE: path === blocks
        updated_files: dict[str, str] = {}
        try:
            updated_files.update(_extract_edit_blocks(repo_dir, cleaned))
            file_blocks = _extract_file_blocks(cleaned)
            for k, v in file_blocks.items():
                if k not in updated_files:
                    updated_files[k] = v
        except PatchApplyError as exc:
            raise SolutionGenerationError(str(exc)) from exc

        if updated_files:
            summary_match = re.search(r"^SUMMARY:\s*(.+)$", cleaned, flags=re.MULTILINE)
            summary = summary_match.group(1).strip() if summary_match else "Reference solution"
            try:
                diff_text, modified = build_unified_diff_from_files(repo_dir, updated_files)
                return SolutionPatch(
                    task_id=spec.id,
                    diff=diff_text,
                    files_modified=modified,
                    summary=summary,
                    model_name=self.llm.model_name,
                )
            except (PatchApplyError, ValidationError) as exc:
                raise SolutionGenerationError(
                    f"Failed to build diff from file blocks: {exc}"
                ) from exc

        # Fallback path: JSON payload with unified diff (offline fixtures or JSON-mode models)
        try:
            data = json.loads(extract_json_object(cleaned))
            return SolutionPatch.model_validate(
                {
                    "task_id": spec.id,
                    "diff": data["diff"],
                    "files_modified": data["files_modified"],
                    "summary": data.get("summary", "Reference solution"),
                    "model_name": self.llm.model_name,
                }
            )
        except (KeyError, json.JSONDecodeError, ValidationError) as exc:
            raise SolutionGenerationError(f"Invalid solution payload from LLM: {exc}") from exc

"""Generate pytest tests strictly from TaskSpec (never seeing SolutionPatch)."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from taskgen.llm import LLMClient
from taskgen.schemas import GeneratedTestSuite, RepoMap, TaskSpec

SYSTEM_PROMPT = """You are a senior QA engineer writing pytest tests strictly from a task spec.
You must NOT assume internal private helpers that are not part of the public API or spec.
Return ONLY valid Python pytest code (no markdown explanation outside code).

Example format:
```python
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app

@pytest.fixture()
def client():
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()

@pytest.mark.req("R1")
def test_example(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "ok"
```

Rules:
1. ALWAYS import `pytest` and decorate EVERY `def test_...` function with `@pytest.mark.req("R1")`
   (or the relevant requirement ID such as R1, R2).
2. Cover EVERY requirement ID listed in the spec.
3. NEVER assert exact full-dict equality like `assert data == {"x": 1}` or exact error message
   strings like `assert data["error"] == "Not found"`; assert specific fields (`data["x"] == 1`)
   and `"error" in data` (or case-insensitive substring) for errors.
4. NEVER invent HTTP methods/endpoints (e.g. PUT /users/<id> or POST /products) unless explicitly
   defined in the TaskSpec requirements or already present in base repo `routes`.
5. Keep tests deterministic: read dynamic IDs/values via GET or existing POST routes, remember
   `create_app()` starts with the default seeded data shown in `base_repo_code`, and follow
   prerequisite state setup shown in `existing_test_pattern`.
6. Include boundary/invalid-input checks (e.g. 400/404/409 + success values) so tests thoroughly
   exercise all branches of each requirement.
"""


class TestGenerationError(RuntimeError):
    """Raised when generated tests fail syntax or requirement-marker checks."""

    __test__ = False


def extract_python_code(raw_text: str) -> str:
    """Strip thinking tags and markdown python code fences if present."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
    match = re.search(r"```(?:python)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL)
    if match:
        return match.group(1).strip() + "\n"
    return cleaned + "\n"


def _extract_req_ids_from_decorator(dec: ast.AST) -> list[str]:
    if not isinstance(dec, ast.Call):
        return []
    func = dec.func
    # Match pytest.mark.req("R1") or mark.req("R1")
    if isinstance(func, ast.Attribute) and func.attr == "req":
        req_ids: list[str] = []
        for arg in dec.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                req_ids.append(arg.value)
        return req_ids
    return []


def extract_test_requirement_map(code: str) -> dict[str, list[str]]:
    """Parse Python test code via AST and map each test_* function to its @pytest.mark.req IDs."""
    tree = ast.parse(code)
    mapping: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            reqs: list[str] = []
            for dec in node.decorator_list:
                reqs.extend(_extract_req_ids_from_decorator(dec))
            mapping[node.name] = reqs
    return mapping


class TestGenerator:
    """Generates specification-based pytest suites without ever receiving the solution diff."""

    __test__ = False

    def __init__(self, llm: LLMClient, max_syntax_retries: int = 2) -> None:
        self.llm = llm
        self.max_syntax_retries = max_syntax_retries

    @staticmethod
    def _public_api_summary(repo_map: RepoMap) -> str:
        """Summarize ONLY base repo public APIs & existing tests (never solution code)."""
        summary = []
        base_test_sample = ""
        base_source_snippets: dict[str, str] = {}
        char_budget = 16000
        non_test_mods = [m for m in repo_map.modules if not m.is_test]
        per_file_cap = max(2500, char_budget // max(1, len(non_test_mods)))
        root = Path(repo_map.root_path)
        for mod in repo_map.modules:
            if mod.is_test:
                if not base_test_sample:
                    test_file = root / mod.path
                    if test_file.is_file():
                        lines = test_file.read_text(encoding="utf-8").splitlines()[:80]
                        base_test_sample = "\n".join(lines)
                continue
            mod_file = root / mod.path
            if mod_file.is_file() and char_budget > 0:
                txt = mod_file.read_text(encoding="utf-8")[: min(per_file_cap, char_budget)]
                base_source_snippets[mod.path] = txt
                char_budget -= len(txt)
            summary.append(
                {
                    "module": Path(mod.path).stem,
                    "path": mod.path,
                    "routes": [
                        {"methods": r.methods, "path": r.path, "handler": r.handler}
                        for r in mod.routes
                    ],
                    "functions": [
                        {"name": f.name, "args": f.args}
                        for f in mod.functions
                        if not f.name.startswith("_")
                    ],
                    "classes": [
                        {
                            "name": c.name,
                            "methods": [
                                {"name": m.name, "args": m.args}
                                for m in c.methods
                                if not m.name.startswith("_")
                            ],
                        }
                        for c in mod.classes
                    ],
                }
            )
        return json.dumps(
            {
                "repo_name": repo_map.repo_name,
                "modules": summary,
                "base_repo_code": base_source_snippets,
                "existing_test_pattern": base_test_sample,
            },
            indent=2,
        )

    def generate(
        self,
        spec: TaskSpec,
        repo_map: RepoMap,
        *,
        error_feedback: str | None = None,
        attempt: int = 1,
    ) -> GeneratedTestSuite:
        """Generate a pytest suite from spec + repo_map interface summary ONLY."""
        req_ids = [r.id for r in spec.requirements]
        feedback = (
            f"\n\nPrevious test suite failed with:\n{error_feedback}\n"
            "Fix the tests while strictly following the specification."
            if error_feedback
            else ""
        )
        base_prompt = (
            f"Task specification:\n{spec.model_dump_json(indent=2)}\n\n"
            f"Public repository interface:\n{self._public_api_summary(repo_map)}\n\n"
            f"Required requirement IDs to cover: {req_ids}\n"
            "Write a standalone pytest file inserting the repo root on sys.path "
            "(via `Path(__file__).resolve().parents[1]`) if importing app modules.\n"
            "IMPORTANT: Prefer testing via Flask `client` HTTP routes specified in the task, "
            "assert individual JSON fields (`data['k'] == v`, NOT `data == {...}`), and "
            "only import exact symbol names from the exact modules listed in `modules` above."
            f"{feedback}"
        )

        last_err: str = ""
        prompt = base_prompt
        for sub_attempt in range(1, self.max_syntax_retries + 1):
            raw = self.llm.complete(
                SYSTEM_PROMPT,
                prompt,
                tag=f"testgen_{spec.id}_a{attempt}_s{sub_attempt}",
            )
            code = extract_python_code(raw)
            has_pytest_import = re.search(
                r"^\s*(import\s+pytest|from\s+pytest\s+import)", code, re.MULTILINE
            )
            if "pytest" in code and not has_pytest_import:
                code = "import pytest\n" + code

            try:
                test_req_map = extract_test_requirement_map(code)
            except SyntaxError as exc:
                last_err = f"Generated test code has invalid Python syntax: {exc}"
                prompt = f"{base_prompt}\n\nFix this syntax error:\n{last_err}"
                continue

            if not test_req_map:
                last_err = "Generated test suite contains no test_* functions"
                prompt = f"{base_prompt}\n\n{last_err}. Add pytest test_* functions."
                continue

            untagged = [name for name, reqs in test_req_map.items() if not reqs]
            if untagged:
                last_err = (
                    f"Tests missing @pytest.mark.req(...) decorator: {', '.join(untagged)}"
                )
                prompt = (
                    f"{base_prompt}\n\n{last_err}\n"
                    f"Put @pytest.mark.req(\"R1\") (or relevant requirement ID) directly above "
                    f"EVERY `def test_...` function."
                )
                continue

            covered = sorted({req for reqs in test_req_map.values() for req in reqs})
            missing_reqs = [r for r in req_ids if r not in covered]
            if missing_reqs:
                last_err = (
                    f"Generated tests do not cover requirements: {', '.join(missing_reqs)}"
                )
                prompt = (
                    f"{base_prompt}\n\n{last_err}\n"
                    f"Add tests decorated with @pytest.mark.req(...) covering {missing_reqs}."
                )
                continue

            return GeneratedTestSuite(
                task_id=spec.id,
                test_file_name=f"test_{spec.id}.py",
                code=code,
                covered_requirement_ids=covered,
                test_requirement_map=test_req_map,
                model_name=self.llm.model_name,
            )

        raise TestGenerationError(last_err)

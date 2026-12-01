"""Generate structured JSON task specifications validated against TaskSpec."""

from __future__ import annotations

import json
import re

from pydantic import ValidationError

from taskgen.llm import LLMClient
from taskgen.schemas import Difficulty, RepoMap, TaskSpec, TaskType

SYSTEM_PROMPT = """You are a senior software engineering benchmark designer.
Given a repository map, propose ONE realistic, self-contained coding task specification.
Return ONLY valid JSON matching this exact schema (no markdown commentary outside JSON):
{
  "id": "task_001_short_slug",
  "title": "Concise task title",
  "task_type": (
    "add_feature | fix_injected_bug | refactor | "
    "add_validation | add_endpoint | performance_fix"
  ),
  "domain_entity": "cart | order | product | user | ...",
  "difficulty": "easy | medium | hard",
  "requirements": [
    {
      "id": "R1",
      "description": "Concrete requirement behavior",
      "acceptance_criteria": "Observable test criterion"
    }
  ],
  "acceptance_criteria": ["High-level verifiable outcome"],
  "files_likely_touched": ["relative/path.py"],
  "constraints": ["Backwards compatibility or technical constraint"]
}
"""


def extract_json_object(raw_text: str) -> str:
    """Extract a JSON object from raw LLM output, stripping thinking tags and markdown fences."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()

    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        return cleaned[first_brace : last_brace + 1]
    return cleaned


class SpecGenerationError(RuntimeError):
    """Raised when the proposer fails to produce a valid TaskSpec after retries."""


class TaskProposer:
    """Produces schema-validated TaskSpec instances from a RepoMap."""

    def __init__(self, llm: LLMClient, max_schema_retries: int = 3) -> None:
        self.llm = llm
        self.max_schema_retries = max_schema_retries

    @staticmethod
    def _summarize_repo(repo_map: RepoMap, focus_entity: str | None = None) -> str:
        from pathlib import Path

        root = Path(repo_map.root_path)
        modules_summary = []
        code_snippets: dict[str, str] = {}
        char_budget = 56000
        non_test_mods = [m for m in repo_map.modules if not m.is_test]
        # Order public modules first and prioritize modules matching focus_entity.
        entity_low = (focus_entity or "").lower()

        def _mod_rank(m):
            name = Path(m.path).stem
            entity_hit = (
                0
                if (
                    entity_low
                    and (
                        entity_low in m.path.lower()
                        or any(entity_low in c.name.lower() for c in m.classes)
                        or any(
                            entity_low in mt.name.lower()
                            for c in m.classes
                            for mt in c.methods
                        )
                        or any(entity_low in fn.name.lower() for fn in m.functions)
                    )
                )
                else 1
            )
            private_flag = 1 if name.startswith("_") and name != "__init__" else 0
            return (entity_hit, private_flag, m.path)

        ordered_mods = sorted(non_test_mods, key=_mod_rank)
        per_file_cap = max(2500, char_budget // max(1, min(8, len(ordered_mods))))
        for mod_idx, mod in enumerate(ordered_mods):
            modules_summary.append(
                {
                    "path": mod.path,
                    "classes": [
                        {
                            "name": c.name,
                            "methods": [
                                f"{m.name}({', '.join(m.args)})"
                                for m in c.methods
                                if not m.name.startswith("__") or m.name == "__init__"
                            ][:80],
                        }
                        for c in mod.classes
                        if not c.name.startswith("_")
                    ],
                    "functions": [
                        f"{f.name}({', '.join(f.args)})"
                        for f in mod.functions
                        if not f.name.startswith("_")
                    ][:80],
                    "routes": [f"{','.join(r.methods)} {r.path}" for r in mod.routes],
                }
            )
            mod_file = root / mod.path
            if mod_file.is_file() and char_budget > 0:
                raw_text = mod_file.read_text(encoding="utf-8")
                lines = raw_text.splitlines()
                matching_cls = [
                    c
                    for c in mod.classes
                    if entity_low
                    and (
                        entity_low in c.name.lower()
                        or any(entity_low in mt.name.lower() for mt in c.methods)
                    )
                ]
                matching_fns = [
                    f for f in mod.functions if entity_low and entity_low in f.name.lower()
                ]
                is_primary = mod_idx == 0 or (
                    entity_low
                    and (entity_low in mod.path.lower() or bool(matching_cls) or bool(matching_fns))
                )
                if is_primary and len(raw_text) <= 52000 and len(lines) <= 1500:
                    txt = raw_text[:char_budget]
                elif len(lines) > 300 and (matching_cls or matching_fns):
                    target_sym = matching_cls[0] if matching_cls else matching_fns[0]
                    start = max(0, target_sym.lineno - 1)
                    end = min(len(lines), target_sym.end_lineno)
                    txt = f"# lines {start + 1}-{end} of {mod.path}\n" + "\n".join(
                        lines[start:end]
                    )
                    slice_cap = 28000 if is_primary else per_file_cap * 2
                    txt = txt[: min(slice_cap, char_budget)]
                else:
                    file_cap = min(14000 if is_primary else per_file_cap, char_budget)
                    txt = raw_text[:file_cap]
                code_snippets[mod.path] = txt
                char_budget -= len(txt)
        return json.dumps(
            {
                "repo_name": repo_map.repo_name,
                "domain_entities": repo_map.domain_entities[:25],
                "dependencies": repo_map.dependencies,
                "modules": modules_summary,
                "current_source_overview": code_snippets,
            },
            indent=2,
        )

    def propose(
        self,
        repo_map: RepoMap,
        *,
        task_index: int = 1,
        task_type: TaskType = TaskType.ADD_FEATURE,
        domain_entity: str | None = None,
        difficulty: Difficulty | None = None,
        avoid_titles: list[str] | None = None,
        exclude_bug_fixes: bool = False,
        upstream_features: list[str] | None = None,
        avoid_patterns: list[str] | None = None,
    ) -> TaskSpec:
        """Propose a single validated TaskSpec, retrying if JSON or schema validation fails."""
        entity_hint = domain_entity or repo_map.domain_entities[
            (task_index - 1) % len(repo_map.domain_entities)
        ]
        diff_hint = difficulty or Difficulty.MEDIUM
        avoid_block = ""
        if avoid_titles:
            avoid_block += f"\nAvoid duplicating these existing task titles: {avoid_titles}\n"
        if avoid_patterns:
            avoid_block += (
                f"\nAvoid these saturated patterns or internal-only mechanisms: "
                f"{avoid_patterns}\n"
            )
        if upstream_features:
            avoid_block += (
                f"\nThese features already exist upstream — do NOT propose them: "
                f"{upstream_features}\n"
            )
        if exclude_bug_fixes:
            avoid_block += (
                "\nCRITICAL SCOPE RULE: Bug-fix tasks are strictly OUT OF SCOPE. "
                "Propose ONLY new feature-development or deliberate behavioral enhancements.\n"
            )

        existing_routes = [
            f"{','.join(r.methods)} {r.path}"
            for m in repo_map.modules
            if not m.is_test
            for r in m.routes
        ]
        has_routes = bool(existing_routes)

        if has_routes:
            type_guidance = {
                TaskType.ADD_FEATURE: (
                    "Propose a NEW feature (new endpoint or new option/field) clearly NOT in "
                    "current_source_overview."
                ),
                TaskType.ADD_ENDPOINT: (
                    "Propose a NEW HTTP route (GET/POST/PUT/DELETE) on an existing entity that "
                    "currently returns 404 on the base repo."
                ),
                TaskType.ADD_VALIDATION: (
                    "Propose a NEW input validation or duplicate/conflict guard returning HTTP 400 "
                    "or 409 that the base code does NOT currently reject."
                ),
                TaskType.FIX_INJECTED_BUG: (
                    "Do NOT claim an existing working function has a math bug. Instead specify a "
                    "concrete missing edge-case guard or missing update operation (e.g. "
                    "PUT /cart/<user_id>/items/<product_id> handling quantity=0 or negative inputs"
                    ", or rejecting invalid state transitions) that returns 404/wrong status."
                ),
                TaskType.REFACTOR: (
                    "Propose a testable behavior/API enhancement (e.g. sorting, summary fields in "
                    "JSON response, or normalized output formatting) not yet returned by base repo."
                ),
                TaskType.PERFORMANCE_FIX: (
                    "Propose adding query filtering, pagination (limit/offset + total_count), or "
                    "batch/summary lookup on an endpoint that currently returns all records."
                ),
            }.get(task_type, "Propose concrete NEW observable behavior.")
            route_line = (
                f"Already implemented routes (do NOT re-propose these existing behaviors): "
                f"{existing_routes}\n"
                "Keep the task focused (1-2 clear requirements R1, R2) with exact HTTP methods, "
                "URL paths, status codes, and JSON keys. Only reference routes in `routes` OR "
                "explicitly specify the exact new HTTP method and URL path in the requirement."
            )
        else:
            type_guidance = {
                TaskType.ADD_FEATURE: (
                    "Propose a genuinely useful NEW public parameter, option, method, or "
                    "observable feature cleanly absent from the base repo."
                ),
                TaskType.ADD_VALIDATION: (
                    "Propose a NEW public validation rule, conflict check, or strict mode "
                    "parameter on the target class/function raising a standard error on bad input."
                ),
                TaskType.REFACTOR: (
                    "Propose a new structured output mode, extensible hook/callback, or "
                    "behavior-changing API flag on the target class/function with distinct output."
                ),
                TaskType.PERFORMANCE_FIX: (
                    "Propose a user-visible option or behavior such as bounded/lazy evaluation, "
                    "filtering, max-limit, or early-exit with observable public CLI/return effects "
                    "(NEVER internal memoization or private _cached_* attributes)."
                ),
            }.get(task_type, "Propose concrete NEW observable library/CLI feature behavior.")
            route_line = (
                "Target ONE primary module and ONE primary class/function in "
                "`files_likely_touched` (avoid cross-file Command/Context hooks).\n"
                "Do NOT re-propose any method already shown in `modules` or source.\n"
                "Keep the task focused (1-2 clear, unambiguous requirements R1, R2) specifying "
                "exact public class/function names, new parameter names, defaults, return values, "
                "stdout/exit formatting, and exception types so spec-only tests align.\n"
                "NEVER alter existing `to_info_dict()` or legacy introspection dict schemas, "
                "and NEVER propose bug fixes or HTTP/Flask routes."
            )

        base_prompt = (
            f"Repository structure and current code:\n"
            f"{self._summarize_repo(repo_map, focus_entity=entity_hint)}\n\n"
            f"Design task #{task_index} with:\n"
            f"- task_type: {task_type.value}\n"
            f"- domain_entity: {entity_hint}\n"
            f"- difficulty: {diff_hint.value}\n"
            f"- id prefix: task_{task_index:03d}_\n"
            f"- guidance: {type_guidance}\n"
            f"{avoid_block}"
            f"{route_line}"
        )

        last_error = ""
        prompt = base_prompt
        for attempt in range(1, self.max_schema_retries + 1):
            raw = self.llm.complete(
                SYSTEM_PROMPT,
                prompt,
                tag=f"proposer_t{task_index}_a{attempt}",
            )
            json_str = extract_json_object(raw)
            try:
                data = json.loads(json_str)
                if isinstance(data, dict):
                    if isinstance(data.get("task_type"), str):
                        data["task_type"] = data["task_type"].strip().lower()
                    if isinstance(data.get("difficulty"), str):
                        data["difficulty"] = data["difficulty"].strip().lower()
                return TaskSpec.model_validate(data)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = str(exc)
                prompt = (
                    f"{base_prompt}\n\n"
                    f"Your previous output failed JSON/schema validation:\n{last_error}\n"
                    "Fix the JSON structure and return ONLY valid JSON."
                )

        raise SpecGenerationError(
            f"Failed to produce a valid TaskSpec after {self.max_schema_retries} attempts: "
            f"{last_error}"
        )

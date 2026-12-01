"""Novelty checks rejecting features already in base commit, upstream HEAD, or private-only."""

from __future__ import annotations

import ast
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from taskgen.schemas import RejectionReason, RepoMap, TaskSpec, TaskType
from taskgen.variation.engine import text_embedding_similarity

_GENERIC_TERMS = {
    "feature",
    "support",
    "mode",
    "option",
    "parameter",
    "argument",
    "method",
    "property",
    "attribute",
    "flag",
    "hook",
    "check",
    "cache",
    "caching",
    "validation",
    "value",
    "values",
    "output",
    "input",
    "error",
    "message",
    "default",
    "class",
    "function",
    "custom",
    "public",
    "private",
    "internal",
    "strict",
    "boolean",
    "bool",
    "str",
    "string",
    "int",
    "integer",
    "float",
    "list",
    "dict",
    "tuple",
    "set",
    "optional",
    "static",
    "readonly",
    "instance",
}

_ADD_KIND_RE = re.compile(
    r"\b(?:add|introduce|expose|provide)\s+"
    r"(?:(?:a|an|the|new|public|optional|read-only|boolean|class-level|class|instance)\s+){0,4}"
    r"(parameter|argument|option|flag|keyword|method|property|attribute|class|function)\s+"
    r"[`'\"]?([A-Za-z_][A-Za-z0-9_]*)[`'\"]?",
    re.IGNORECASE,
)

_ADD_NAME_KIND_RE = re.compile(
    r"\b(?:add|introduce|expose|provide|store)\s+"
    r"(?:(?:a|an|the|new|public|optional|read-only|class-level)\s+){0,3}"
    r"[`'\"]?([A-Za-z_][A-Za-z0-9_]{1,})[`'\"]?\s+"
    r"(?:(?:boolean|bool|string|str|integer|int|float|optional|keyword|read-only)\s+){0,2}"
    r"(parameter|argument|option|flag|keyword|method|property|attribute)\b",
    re.IGNORECASE,
)

_ADD_DOTTED_RE = re.compile(
    r"\b(?:add|introduce|expose|provide)\s+[^.;\n]{0,60}?"
    r"\b([A-Z][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\b",
    re.IGNORECASE,
)

_CLS_MENTION_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]{2,})\b")

_PRIVATE_IDENT_RE = re.compile(r"(?<![A-Za-z0-9_])(_(?!_)[a-z][a-z0-9_]{2,})\b")
_INTERNAL_CACHE_RE = re.compile(
    r"\b(?:memoiz\w*|caching\s+mechanism|private\s+[`'\"]?_[a-z][a-z0-9_]*)\b",
    re.IGNORECASE,
)


@dataclass
class UpstreamContext:
    """Upstream commit messages and AST-diff symbols introduced after base commit."""

    upstream_ref: str | None = None
    commit_subjects: list[str] = field(default_factory=list)
    added_symbols_by_file: dict[str, set[str]] = field(default_factory=dict)
    added_all_symbols: set[str] = field(default_factory=set)


@dataclass
class NoveltyCheckResult:
    """Decision returned by feature novelty / base+upstream verification."""

    is_novel: bool
    reason_code: str | None = None
    detail: str = ""
    matched_source: str | None = None


def _extract_diff_symbols(line: str) -> set[str]:
    """Extract defined function/class names, parameter names, and attributes from a diff line."""
    syms: set[str] = set()
    stripped = line.strip()
    def_m = re.match(r"^(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", stripped)
    if def_m:
        syms.add(def_m.group(1))
    cls_m = re.match(r"^class\s+([A-Za-z_][A-Za-z0-9_]*)\b", stripped)
    if cls_m:
        syms.add(cls_m.group(1))
    param_m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*[^=]+=", stripped)
    if param_m:
        syms.add(param_m.group(1))
    kw_m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=", stripped)
    if kw_m and not stripped.startswith(("self.", "cls.")):
        syms.add(kw_m.group(1))
    attr_m = re.match(r"^(?:self|cls)\.([A-Za-z_][A-Za-z0-9_]*)\s*(?::|=)", stripped)
    if attr_m:
        syms.add(attr_m.group(1))
    return syms


def load_upstream_context(repo_dir: Path, base_ref: str = "HEAD") -> UpstreamContext:
    """Inspect upstream commits and added symbols in `base_ref..<upstream>` if present."""
    upstream_ref: str | None = None
    for candidate in ("origin/main", "origin/master", "upstream/main", "origin/HEAD"):
        try:
            rev_proc = subprocess.run(
                ["git", "rev-parse", "--verify", "--quiet", candidate],
                cwd=repo_dir,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except OSError:
            return UpstreamContext()
        if rev_proc.returncode == 0 and rev_proc.stdout.strip():
            upstream_ref = candidate
            break

    if upstream_ref is None:
        return UpstreamContext()

    head_sha = subprocess.run(
        ["git", "rev-parse", base_ref],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    ).stdout.strip()
    up_sha = subprocess.run(
        ["git", "rev-parse", upstream_ref],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    ).stdout.strip()
    if not head_sha or not up_sha or head_sha == up_sha:
        return UpstreamContext(upstream_ref=upstream_ref)

    log_proc = subprocess.run(
        ["git", "log", f"{base_ref}..{upstream_ref}", "--format=%s"],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    subjects = [ln.strip() for ln in log_proc.stdout.splitlines() if ln.strip()]

    diff_proc = subprocess.run(
        ["git", "diff", f"{base_ref}..{upstream_ref}", "--", "*.py"],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    plus_by_file: dict[str, set[str]] = {}
    minus_by_file: dict[str, set[str]] = {}
    current_file: str | None = None
    for line in diff_proc.stdout.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:].strip()
            plus_by_file.setdefault(current_file, set())
            minus_by_file.setdefault(current_file, set())
        elif line.startswith("+") and not line.startswith("+++") and current_file:
            plus_by_file[current_file].update(_extract_diff_symbols(line[1:]))
        elif line.startswith("-") and not line.startswith("---") and current_file:
            minus_by_file[current_file].update(_extract_diff_symbols(line[1:]))

    added_by_file: dict[str, set[str]] = {}
    added_all: set[str] = set()
    for rel, syms in plus_by_file.items():
        net = syms - minus_by_file.get(rel, set())
        if net:
            added_by_file[rel] = net
            added_all.update(net)

    return UpstreamContext(
        upstream_ref=upstream_ref,
        commit_subjects=subjects,
        added_symbols_by_file=added_by_file,
        added_all_symbols=added_all,
    )


def _extract_proposed_additions(spec: TaskSpec) -> list[tuple[str | None, str | None, str]]:
    """Extract `(class_hint, kind_hint, symbol)` tuples explicitly proposed in TaskSpec."""
    texts = [spec.title, *(req.description for req in spec.requirements)]
    proposed: list[tuple[str | None, str | None, str]] = []
    seen: set[tuple[str | None, str | None, str]] = set()

    for text in texts:
        cls_hits = _CLS_MENTION_RE.findall(text)
        cls_hint = cls_hits[0] if cls_hits else None

        for m in _ADD_KIND_RE.finditer(text):
            kind = m.group(1).lower()
            sym = m.group(2)
            if sym.lower() in _GENERIC_TERMS:
                continue
            item = (cls_hint, kind, sym)
            if item not in seen:
                seen.add(item)
                proposed.append(item)

        for m in _ADD_NAME_KIND_RE.finditer(text):
            sym = m.group(1)
            kind = m.group(2).lower()
            if sym.lower() in _GENERIC_TERMS:
                continue
            item = (cls_hint, kind, sym)
            if item not in seen:
                seen.add(item)
                proposed.append(item)

        for clause in re.split(r"[.;]\s+", text):
            if re.search(r"\b(?:add|introduce|expose|provide)\b", clause, re.IGNORECASE):
                for m in _ADD_DOTTED_RE.finditer(clause):
                    owner, sym = m.group(1), m.group(2)
                    # Only treat Owner.sym as the added symbol if clause explicitly adds sym.
                    prefix = clause[max(0, m.start(1) - 40) : m.start(1)]
                    if re.search(r"\b(?:to|on|in|for)\s+(?:the\s+)?$", prefix, re.IGNORECASE):
                        continue
                    if sym.startswith("__") and sym.endswith("__"):
                        continue
                    if sym.lower() in _GENERIC_TERMS:
                        continue
                    item = (owner, None, sym)
                    if item not in seen:
                        seen.add(item)
                        proposed.append(item)

    return proposed


def _collect_base_symbols(
    repo_map: RepoMap,
    repo_dir: Path | None,
    spec: TaskSpec,
) -> tuple[dict[str, set[str]], dict[str, set[str]], dict[str, set[str]]]:
    """Return `(class_members, class_params, func_params)` present on the base repository."""
    class_members: dict[str, set[str]] = {}
    class_params: dict[str, set[str]] = {}
    func_params: dict[str, set[str]] = {}

    touched = set(spec.files_likely_touched)
    for mod in repo_map.modules:
        if mod.is_test:
            continue
        for cls in mod.classes:
            members = class_members.setdefault(cls.name.lower(), set())
            params = class_params.setdefault(cls.name.lower(), set())
            for m in cls.methods:
                members.add(m.name)
                for arg in m.args:
                    params.add(arg.lstrip("*"))
        for fn in mod.functions:
            fparams = func_params.setdefault(fn.name.lower(), set())
            fparams.update(arg.lstrip("*") for arg in fn.args)

        if repo_dir is not None and (not touched or mod.path in touched):
            fpath = repo_dir / mod.path
            if fpath.is_file():
                try:
                    tree = ast.parse(fpath.read_text(encoding="utf-8"))
                    for node in ast.walk(tree):
                        if isinstance(node, ast.ClassDef):
                            members = class_members.setdefault(node.name.lower(), set())
                            for stmt in node.body:
                                if isinstance(stmt, ast.AnnAssign) and isinstance(
                                    stmt.target, ast.Name
                                ):
                                    members.add(stmt.target.id)
                                elif isinstance(stmt, ast.Assign):
                                    for tgt in stmt.targets:
                                        if isinstance(tgt, ast.Name):
                                            members.add(tgt.id)
                            for sub in ast.walk(node):
                                if (
                                    isinstance(sub, ast.Attribute)
                                    and isinstance(sub.value, ast.Name)
                                    and sub.value.id in {"self", "cls"}
                                ):
                                    members.add(sub.attr)
                except SyntaxError:
                    pass
    return class_members, class_params, func_params


def _find_explicit_private_internals(spec: TaskSpec) -> tuple[list[str], bool]:
    """Return `(private_identifiers, has_internal_caching)` mentioned in public TaskSpec fields."""
    texts = [
        spec.title,
        *spec.acceptance_criteria,
        *(req.description for req in spec.requirements),
        *(req.acceptance_criteria for req in spec.requirements),
    ]
    priv_syms: list[str] = []
    has_cache_mechanism = False
    for text in texts:
        for match in _PRIVATE_IDENT_RE.finditer(text):
            ident = match.group(1)
            if ident not in priv_syms:
                priv_syms.append(ident)
        if _INTERNAL_CACHE_RE.search(text):
            has_cache_mechanism = True
    return priv_syms, has_cache_mechanism


def normalize_track1_task_type(spec: TaskSpec) -> TaskSpec:
    """Reclassify Track 1 specs that introduce a new public API hook/parameter as add_feature."""
    if spec.task_type != TaskType.REFACTOR:
        return spec
    proposed = _extract_proposed_additions(spec)
    introduces_public_api = any(not sym.startswith("_") for _, _, sym in proposed) or bool(
        re.match(
            r"^\s*(?:add|introduce|expose|provide|support)\b",
            spec.title,
            re.IGNORECASE,
        )
    )
    if introduces_public_api:
        return spec.model_copy(update={"task_type": TaskType.ADD_FEATURE})
    return spec


def check_feature_novelty(
    spec: TaskSpec,
    repo_map: RepoMap,
    *,
    repo_dir: Path | None = None,
    upstream: UpstreamContext | None = None,
    exclude_private_internals: bool = False,
) -> NoveltyCheckResult:
    """Reject specs proposing existing base features, upstream features, or private-only hooks."""
    proposed = _extract_proposed_additions(spec)
    class_members, class_params, func_params = _collect_base_symbols(repo_map, repo_dir, spec)
    all_base_members: set[str] = set()
    for members in class_members.values():
        all_base_members.update(members)

    if exclude_private_internals:
        explicit_priv, has_internal_cache = _find_explicit_private_internals(spec)
        new_priv_syms = [sym for sym in explicit_priv if sym not in all_base_members]
        if new_priv_syms or (
            proposed and all(sym.startswith("_") for _, _, sym in proposed)
        ):
            syms_list = new_priv_syms or [sym for _, _, sym in proposed if sym.startswith("_")]
            syms_str = ", ".join(syms_list)
            return NoveltyCheckResult(
                is_novel=False,
                reason_code=RejectionReason.NON_FEATURE_TASK.value,
                detail=(
                    f"Proposed spec relies on private/internal symbols ({syms_str}) "
                    "rather than a pure user-facing behavior or public API feature."
                ),
                matched_source="private_only",
            )
        if has_internal_cache:
            return NoveltyCheckResult(
                is_novel=False,
                reason_code=RejectionReason.NON_FEATURE_TASK.value,
                detail=(
                    "Proposed spec describes an internal memoization/caching optimization "
                    "rather than a user-facing feature or observable behavior change."
                ),
                matched_source="internal_caching",
            )

    ent_low = spec.domain_entity.lower()

    for cls_hint, kind_hint, sym in proposed:
        target_keys = {k for k in ((cls_hint or "").lower(), ent_low) if k}
        # Match direct class names as well as substring entity matches (e.g. Choice vs paramtype)
        matched_classes = [
            cname
            for cname in class_members
            if cname in target_keys or any(tk and tk in cname for tk in target_keys)
        ]

        is_param = kind_hint in {"parameter", "argument", "option", "flag", "keyword"}
        for cname in matched_classes:
            if is_param and sym in class_params.get(cname, set()):
                return NoveltyCheckResult(
                    is_novel=False,
                    reason_code=RejectionReason.FEATURE_ALREADY_EXISTS.value,
                    detail=f"Parameter `{sym}` already exists on `{cname}` in base commit.",
                    matched_source=f"base:{cname}.{sym}",
                )
            if not is_param and sym in class_members.get(cname, set()):
                return NoveltyCheckResult(
                    is_novel=False,
                    reason_code=RejectionReason.FEATURE_ALREADY_EXISTS.value,
                    detail=(
                        f"Member/property `{sym}` already exists on `{cname}` in base commit."
                    ),
                    matched_source=f"base:{cname}.{sym}",
                )

        if ent_low in func_params and is_param and sym in func_params[ent_low]:
            return NoveltyCheckResult(
                is_novel=False,
                reason_code=RejectionReason.FEATURE_ALREADY_EXISTS.value,
                detail=f"Parameter `{sym}` already exists on `{ent_low}()` in base commit.",
                matched_source=f"base:{ent_low}.{sym}",
            )

    if upstream is not None and (upstream.commit_subjects or upstream.added_all_symbols):
        touched = set(spec.files_likely_touched)
        file_added: set[str] = set()
        for rel in touched:
            file_added.update(upstream.added_symbols_by_file.get(rel, set()))
        candidate_added = file_added or upstream.added_all_symbols

        for _, _, sym in proposed:
            if sym in candidate_added and not sym.startswith("_"):
                return NoveltyCheckResult(
                    is_novel=False,
                    reason_code=RejectionReason.FEATURE_ALREADY_EXISTS.value,
                    detail=(
                        f"Proposed symbol `{sym}` already introduced in upstream "
                        f"({upstream.upstream_ref})."
                    ),
                    matched_source=f"upstream_diff:{sym}",
                )

        spec_text = f"{spec.title} " + " ".join(r.description for r in spec.requirements)
        spec_tokens = (
            set(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", spec_text.lower())) - _GENERIC_TERMS
        )
        for subj in upstream.commit_subjects:
            sim = text_embedding_similarity(spec_text, subj)
            subj_tokens = (
                set(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", subj.lower())) - _GENERIC_TERMS
            )
            shared_syms = {sym for _, _, sym in proposed if sym.lower() in subj_tokens}
            if sim >= 0.52 or (shared_syms and sim >= 0.30):
                return NoveltyCheckResult(
                    is_novel=False,
                    reason_code=RejectionReason.FEATURE_ALREADY_EXISTS.value,
                    detail=(
                        f"Proposed feature overlaps upstream commit {subj!r} "
                        f"(similarity={sim:.2f}, shared={sorted(shared_syms)})."
                    ),
                    matched_source=f"upstream_commit:{subj}",
                )
            if len(spec_tokens & subj_tokens) >= 4 and ent_low in subj.lower():
                return NoveltyCheckResult(
                    is_novel=False,
                    reason_code=RejectionReason.FEATURE_ALREADY_EXISTS.value,
                    detail=f"Proposed feature matches upstream commit {subj!r}.",
                    matched_source=f"upstream_commit:{subj}",
                )

    return NoveltyCheckResult(is_novel=True)

"""Parse an existing Python repository via stdlib AST and build a RepoMap."""

from __future__ import annotations

import ast
import hashlib
import re
import subprocess
from pathlib import Path

from taskgen.schemas import (
    ClassInfo,
    FunctionInfo,
    ModuleInfo,
    RepoMap,
    RouteInfo,
)

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".taskgen_cache",
    "node_modules",
    "dist",
    "build",
    "output",
}

HTTP_DECORATOR_METHODS = {"get", "post", "put", "patch", "delete", "route"}


def _safe_unparse(node: ast.AST | None) -> str | None:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return None


def _extract_function_info(
    node: ast.FunctionDef | ast.AsyncFunctionDef, qualname: str
) -> FunctionInfo:
    args = [arg.arg for arg in node.args.args]
    return FunctionInfo(
        name=node.name,
        qualname=qualname,
        lineno=node.lineno,
        end_lineno=node.end_lineno or node.lineno,
        args=args,
        returns=_safe_unparse(node.returns),
        decorators=[_safe_unparse(d) or "" for d in node.decorator_list],
        docstring=ast.get_docstring(node),
    )


def _extract_route_from_decorator(
    dec: ast.AST, handler_name: str, rel_path: str
) -> RouteInfo | None:
    if not isinstance(dec, ast.Call):
        return None
    func = dec.func
    if not isinstance(func, ast.Attribute):
        return None
    attr = func.attr.lower()
    if attr not in HTTP_DECORATOR_METHODS:
        return None
    if not dec.args or not isinstance(dec.args[0], ast.Constant):
        return None
    route_path = dec.args[0].value
    if not isinstance(route_path, str):
        return None

    methods = ["GET"] if attr == "route" else [attr.upper()]
    for kw in dec.keywords:
        if kw.arg == "methods" and isinstance(kw.value, ast.List | ast.Tuple):
            extracted = [
                str(elt.value).upper()
                for elt in kw.value.elts
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
            ]
            if extracted:
                methods = extracted
    return RouteInfo(
        path=route_path,
        methods=methods,
        handler=handler_name,
        file_path=rel_path,
        lineno=dec.lineno,
    )


def _parse_module(file_path: Path, repo_root: Path) -> ModuleInfo:
    source = file_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(file_path))
    rel_path = file_path.relative_to(repo_root).as_posix()

    imports: list[str] = []
    classes: list[ClassInfo] = []
    functions: list[FunctionInfo] = []
    routes: list[RouteInfo] = []

    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                imports.append(f"{mod}.{alias.name}" if mod else alias.name)
        elif isinstance(node, ast.ClassDef):
            methods = [
                _extract_function_info(child, f"{node.name}.{child.name}")
                for child in node.body
                if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef)
            ]
            classes.append(
                ClassInfo(
                    name=node.name,
                    lineno=node.lineno,
                    end_lineno=node.end_lineno or node.lineno,
                    bases=[_safe_unparse(b) or "" for b in node.bases],
                    methods=methods,
                    docstring=ast.get_docstring(node),
                )
            )
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            functions.append(_extract_function_info(node, node.name))
            for dec in node.decorator_list:
                route = _extract_route_from_decorator(dec, node.name, rel_path)
                if route is not None:
                    routes.append(route)

    loc = len(source.splitlines())
    is_test = file_path.name.startswith("test_") or "/tests/" in f"/{rel_path}"
    return ModuleInfo(
        path=rel_path,
        imports=sorted(set(imports)),
        classes=classes,
        functions=functions,
        routes=routes,
        loc=loc,
        is_test=is_test,
    )


def _parse_dependencies(repo_root: Path) -> list[str]:
    deps: list[str] = []
    req_file = repo_root / "requirements.txt"
    if req_file.exists():
        for raw_line in req_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if line and not line.startswith("#"):
                deps.append(line)

    pyproject = repo_root / "pyproject.toml"
    if pyproject.exists():
        import tomllib

        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        project_deps = data.get("project", {}).get("dependencies", [])
        deps.extend(str(d) for d in project_deps)

    return sorted(set(deps))


def _resolve_base_commit(repo_root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except OSError:
        pass

    # Deterministic content hash fallback if repo is not a git worktree yet
    hasher = hashlib.sha256()
    for py_file in sorted(repo_root.rglob("*.py")):
        if any(part in SKIP_DIRS for part in py_file.parts):
            continue
        hasher.update(py_file.relative_to(repo_root).as_posix().encode("utf-8"))
        hasher.update(py_file.read_bytes())
    return f"tree-{hasher.hexdigest()[:12]}"


KNOWN_REPO_URLS: dict[str, str] = {
    "click": "https://github.com/pallets/click.git",
    "zod": "https://github.com/colinhacks/zod.git",
    "jsoncpp": "https://github.com/open-source-parsers/jsoncpp.git",
}


def normalize_repo_url(url: str | None) -> str | None:
    """Return an HTTP(S) git URL suitable for isolated Docker clones, else None."""
    if not url:
        return None
    raw = url.strip()
    if raw.startswith(("https://", "http://")):
        return raw
    if raw.startswith("ssh://git@"):
        return "https://" + raw.removeprefix("ssh://git@")
    ssh_match = re.match(r"^git@([^:]+):(.+)$", raw)
    if ssh_match:
        host, path = ssh_match.groups()
        return f"https://{host}/{path.lstrip('/')}"
    return None


def _resolve_repo_url(repo_root: Path) -> str | None:
    for remote in ("origin", "upstream"):
        try:
            proc = subprocess.run(
                ["git", "remote", "get-url", remote],
                cwd=repo_root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if proc.returncode == 0:
                normalized = normalize_repo_url(proc.stdout)
                if normalized:
                    return normalized
        except OSError:
            continue
    return KNOWN_REPO_URLS.get(repo_root.name.lower())


def _resolve_license_name(repo_root: Path) -> str | None:
    pyproject = repo_root / "pyproject.toml"
    if not pyproject.exists():
        return None
    try:
        import tomllib

        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        lic = data.get("project", {}).get("license")
        if isinstance(lic, str) and lic.strip():
            return lic.strip()
        if isinstance(lic, dict) and lic.get("text"):
            return str(lic["text"]).strip()
    except Exception:
        pass
    return None


def _infer_domain_entities(modules: list[ModuleInfo]) -> list[str]:
    entities: set[str] = set()
    ignored = {"error", "store", "app", "health"}
    for mod in modules:
        if mod.is_test:
            continue
        for cls in mod.classes:
            name = cls.name.lower()
            if (
                not name.startswith("_")
                and not name.endswith("error")
                and not name.endswith("store")
                and not name.endswith("item")
                and not name.endswith("repository")
            ):
                entities.add(name)
        for route in mod.routes:
            parts = [
                p for p in route.path.split("/")
                if p and not p.startswith("<") and p not in ignored
            ]
            if parts:
                entities.add(re.sub(r"s$", "", parts[0].lower()))
    return sorted(entities) or ["core"]


def analyze_repo(repo_path: Path | str, output_file: Path | None = None) -> RepoMap:
    """Analyze a Python repository and optionally write repo_map.json."""
    root = Path(repo_path).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Repository path does not exist: {root}")

    has_src_layout = (root / "src").is_dir()
    modules: list[ModuleInfo] = []
    for py_file in sorted(root.rglob("*.py")):
        if any(part in SKIP_DIRS for part in py_file.parts):
            continue
        rel_parts = py_file.relative_to(root).parts
        if "tests" in rel_parts and "typing" in rel_parts:
            continue
        if has_src_layout and rel_parts and rel_parts[0] in {"examples", "docs", "scripts"}:
            continue
        modules.append(_parse_module(py_file, root))

    existing_tests: list[str] = []
    for mod in modules:
        if mod.is_test:
            for fn in mod.functions:
                if fn.name.startswith("test_"):
                    existing_tests.append(f"{mod.path}::{fn.name}")
            for cls in mod.classes:
                for m in cls.methods:
                    if m.name.startswith("test_"):
                        existing_tests.append(f"{mod.path}::{cls.name}::{m.name}")

    repo_map = RepoMap(
        repo_name=root.name,
        root_path=str(root),
        base_commit=_resolve_base_commit(root),
        repo_url=_resolve_repo_url(root),
        license_name=_resolve_license_name(root),
        python_files=len(modules),
        total_loc=sum(m.loc for m in modules),
        dependencies=_parse_dependencies(root),
        modules=modules,
        domain_entities=_infer_domain_entities(modules),
        existing_tests=existing_tests,
    )

    if output_file is not None:
        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(repo_map.model_dump_json(indent=2), encoding="utf-8")

    return repo_map

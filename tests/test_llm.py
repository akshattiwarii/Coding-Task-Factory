"""Unit tests for LLMClient OpenAI-compatible provider, caching, and think-tag stripping."""

from __future__ import annotations

from pathlib import Path

from taskgen.llm import LLMClient, _resolve_chat_completions_url
from taskgen.proposer import extract_json_object
from taskgen.testgen import extract_python_code


def test_resolve_chat_completions_url_variants():
    assert _resolve_chat_completions_url("http://localhost:1234") == (
        "http://localhost:1234/v1/chat/completions"
    )
    assert _resolve_chat_completions_url("http://localhost:11434/v1") == (
        "http://localhost:11434/v1/chat/completions"
    )
    assert _resolve_chat_completions_url("https://example.com/v1/chat/completions") == (
        "https://example.com/v1/chat/completions"
    )


def test_openai_compatible_client_sends_bearer_token_and_caches(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    calls: list[dict] = []

    class _FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"choices": [{"message": {"content": '{"ok": true}'}}]}

    def _fake_post(url: str, *, json: dict, headers: dict, timeout: float):
        calls.append({"url": url, "json": json, "headers": headers, "timeout": timeout})
        return _FakeResp()

    import httpx

    monkeypatch.setattr(httpx, "post", _fake_post)

    client = LLMClient(
        model_name="qwen2.5-coder:7b",
        cache_dir=tmp_path / "cache",
        seed=42,
        base_url="http://localhost:11434/v1",
        api_key="test-token",
    )
    assert client.provider_name == "openai-compatible"
    assert client.offline is False

    out1 = client.complete("sys", "usr", tag="unit")
    out2 = client.complete("sys", "usr", tag="unit")
    assert out1 == '{"ok": true}'
    assert out2 == '{"ok": true}'
    assert len(calls) == 1
    assert calls[0]["headers"]["Authorization"] == "Bearer test-token"
    assert calls[0]["json"]["model"] == "qwen2.5-coder:7b"
    assert calls[0]["json"]["seed"] == 42


def test_extractors_strip_think_blocks():
    raw_json = "<think>reasoning step</think>\n```json\n{\"a\": 1}\n```"
    assert extract_json_object(raw_json) == '{"a": 1}'

    raw_py = "<think>planning tests</think>\n```python\ndef test_ok():\n    assert True\n```"
    assert extract_python_code(raw_py) == "def test_ok():\n    assert True\n"


def test_solver_computes_unified_diff_from_file_blocks(tmp_path: Path):
    from taskgen.analyzer import analyze_repo
    from taskgen.proposer import TaskProposer
    from taskgen.solver import SolutionSolver, apply_unified_diff

    repo = tmp_path / "mini_repo"
    repo.mkdir()
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    repo_map = analyze_repo(repo)

    llm_propose = LLMClient(cache_dir=tmp_path / "c1", offline=True)
    spec = TaskProposer(llm_propose).propose(repo_map, task_index=1)

    llm_solve = LLMClient(
        cache_dir=tmp_path / "c2",
        offline=True,
        offline_responder=lambda tag, prompt: (
            "SUMMARY: Add multiply helper\n"
            "=== FILE: calc.py ===\n"
            "```python\n"
            "def add(a, b):\n    return a + b\n\n"
            "def mul(a, b):\n    return a * b\n"
            "```\n"
        ),
    )
    patch = SolutionSolver(llm_solve).solve(repo, repo_map, spec)
    assert patch.files_modified == ["calc.py"]
    assert "+def mul(a, b):" in patch.diff

    apply_unified_diff(repo, patch.diff)
    assert "def mul(a, b):" in (repo / "calc.py").read_text(encoding="utf-8")


def test_gemini_client_auto_detects_env_key_and_caches(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")

    calls: list[dict] = []

    class _FakeGeminiResp:
        def __init__(self, status_code: int, body: dict) -> None:
            self.status_code = status_code
            self._body = body

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._body

    def _fake_post(url: str, *, json: dict, headers: dict, timeout: float):
        calls.append({"url": url, "json": json, "headers": headers})
        if len(calls) == 1:
            return _FakeGeminiResp(503, {"error": {"code": 503}})
        return _FakeGeminiResp(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "internal thought", "thought": True},
                                {"text": '{"ok": true}'},
                            ]
                        }
                    }
                ]
            },
        )

    import httpx

    import taskgen.llm as llm_mod

    monkeypatch.setattr(httpx, "post", _fake_post)
    monkeypatch.setattr(llm_mod.time, "sleep", lambda _: None)

    client = LLMClient(cache_dir=tmp_path / "gem_cache", seed=42)
    assert client.provider_name == "gemini"
    assert client.model_name == "gemini-3.1-flash-lite"
    assert client.offline is False

    res1 = client.complete("sys", "usr", tag="gem")
    res2 = client.complete("sys", "usr", tag="gem")
    assert res1 == '{"ok": true}'
    assert res2 == '{"ok": true}'
    assert len(calls) == 2
    assert calls[0]["headers"]["x-goog-api-key"] == "fake-gemini-key"
    assert "gemini-3.1-flash-lite:generateContent" in calls[0]["url"]
    assert calls[0]["json"]["generationConfig"]["maxOutputTokens"] >= 16384
    assert calls[0]["json"]["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 1024}

    monkeypatch.setenv("LLM_MODEL", "gemini-4-hydrogen")
    explicit_client = LLMClient(model_name="gemini-3.1-flash-lite", cache_dir=tmp_path / "gem_c2")
    assert explicit_client.model_name == "gemini-3.1-flash-lite"
    env_default_client = LLMClient(cache_dir=tmp_path / "gem_c3")
    assert env_default_client.model_name == "gemini-4-hydrogen"


def test_gemini_daily_quota_fails_fast(tmp_path: Path, monkeypatch):
    import httpx
    import pytest

    from taskgen.llm import LLMError

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")

    class _QuotaResp:
        status_code = 429
        text = (
            '{"error":{"code":429,"details":[{"quotaId":'
            '"GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}}'
        )

        def raise_for_status(self) -> None:
            raise AssertionError("should fail fast before raise_for_status")

    calls = 0

    def _fake_post(*args, **kwargs):
        nonlocal calls
        calls += 1
        return _QuotaResp()

    monkeypatch.setattr(httpx, "post", _fake_post)
    client = LLMClient(model_name="gemini-4-hydrogen", cache_dir=tmp_path / "q_cache")
    with pytest.raises(LLMError, match="daily free-tier quota"):
        client.complete("sys", "usr", tag="quota")
    assert calls == 1


def test_gemini_replay_cache_without_api_key(tmp_path: Path, monkeypatch):
    import httpx

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")

    class _OkResp:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"candidates": [{"content": {"parts": [{"text": "CACHED_GEMINI_REPLY"}]}}]}

    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: _OkResp())
    cache_dir = tmp_path / "replay_cache"
    live_client = LLMClient(model_name="gemini-3.1-flash-lite", cache_dir=cache_dir, seed=42)
    assert live_client.complete("sys", "usr", tag="r1") == "CACHED_GEMINI_REPLY"

    # Without an API key (e.g. judge reproducing .taskgen_cache), replay hits Gemini cache.
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    replay_client = LLMClient(model_name="gemini-3.1-flash-lite", cache_dir=cache_dir, seed=42)
    assert replay_client.complete("sys", "usr", tag="r1") == "CACHED_GEMINI_REPLY"


def test_solver_strips_orphan_trailing_fence_without_opening_fence():
    from taskgen.solver.generator import _extract_file_blocks

    raw = (
        "SUMMARY: Fix order route\n"
        "=== FILE: routes.py ===\n"
        "def ping():\n"
        "    return 'ok'\n"
        "```\n"
    )
    blocks = _extract_file_blocks(raw)
    assert blocks == {"routes.py": "def ping():\n    return 'ok'"}


def test_solver_applies_search_replace_edit_blocks(tmp_path: Path):
    from taskgen.analyzer import analyze_repo
    from taskgen.proposer import TaskProposer
    from taskgen.solver import SolutionSolver, apply_unified_diff

    repo = tmp_path / "lib_repo"
    repo.mkdir()
    (repo / "formatter.py").write_text(
        "class Formatter:\n"
        "    def format_text(self, value: str) -> str:\n"
        "        return value.strip()\n",
        encoding="utf-8",
    )
    repo_map = analyze_repo(repo)
    spec = TaskProposer(LLMClient(cache_dir=tmp_path / "c1", offline=True)).propose(
        repo_map, task_index=1
    )
    solver = SolutionSolver(
        LLMClient(
            cache_dir=tmp_path / "c2",
            offline=True,
            offline_responder=lambda tag, prompt: (
                "SUMMARY: Support uppercase flag in format_text\n"
                "=== EDIT: formatter.py ===\n"
                "<<< SEARCH\n"
                "    def format_text(self, value: str) -> str:\n"
                "        return value.strip()\n"
                "=== REPLACE\n"
                "    def format_text(self, value: str, upper: bool = False) -> str:\n"
                "        text = value.strip()\n"
                "        return text.upper() if upper else text\n"
                ">>> END\n"
            ),
        )
    )
    patch = solver.solve(repo, repo_map, spec)
    assert patch.files_modified == ["formatter.py"]
    apply_unified_diff(repo, patch.diff)
    assert "upper: bool = False" in (repo / "formatter.py").read_text(encoding="utf-8")


def test_solver_tolerates_git_conflict_delimiters_and_function_slicing(tmp_path: Path):
    from taskgen.analyzer import analyze_repo
    from taskgen.proposer import TaskProposer
    from taskgen.solver.generator import SolutionSolver, _extract_edit_blocks

    repo = tmp_path / "big_repo"
    repo.mkdir()
    big_file = repo / "core.py"
    padding = "\n".join(f"_UNUSED_{i} = {i}" for i in range(950))
    big_file.write_text(
        f"{padding}\n\ndef abort_cmd(code: int = 1) -> None:\n    raise SystemExit(code)\n",
        encoding="utf-8",
    )
    repo_map = analyze_repo(repo)
    spec = TaskProposer(LLMClient(cache_dir=tmp_path / "c1", offline=True)).propose(
        repo_map, task_index=1, domain_entity="abort_cmd"
    )
    ctx = SolutionSolver._collect_context_files(repo, repo_map, spec)
    assert "def abort_cmd(" in ctx["core.py"]

    fenced_edit = (
        "=== EDIT: core.py ===\n"
        "```python\n"
        "<<<<<<< SEARCH\n"
        "def abort_cmd(code: int = 1) -> None:\n"
        "======= REPLACE\n"
        "def abort_cmd(code: int = 1, message: str | None = None) -> None:\n"
        ">>>>>>> END\n"
        "```\n"
    )
    updated = _extract_edit_blocks(repo, fenced_edit)
    assert "message: str | None = None" in updated["core.py"]

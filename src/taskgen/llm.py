"""LLM client with SHA-256 disk caching, Gemini/OpenAI-compat/Anthropic API, and offline mode."""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from taskgen.config import DEFAULT_GEMINI_MODEL, DEFAULT_MODEL_NAME
from taskgen.synthesizer import synthesize_offline_response


class LLMError(RuntimeError):
    """Raised when an LLM call fails or cannot be satisfied."""


def _resolve_chat_completions_url(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if clean.endswith("/chat/completions"):
        return clean
    if clean.endswith("/v1") or "/v1" in clean or clean.endswith("/openai"):
        return f"{clean}/chat/completions"
    return f"{clean}/v1/chat/completions"


class LLMClient:
    """Wrapper supporting Gemini API, OpenAI-compatible servers, Anthropic, or offline."""

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL_NAME,
        temperature: float = 0.0,
        cache_dir: Path | str = ".taskgen_cache",
        seed: int = 42,
        offline: bool = False,
        base_url: str | None = None,
        api_key: str | None = None,
        offline_responder: Callable[[str, str], str] | None = None,
    ) -> None:
        env_model = os.environ.get("LLM_MODEL")
        self.model_name = (
            env_model if (model_name == DEFAULT_MODEL_NAME and env_model) else model_name
        )
        self.temperature = temperature
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.seed = seed

        env_base_url = os.environ.get("LLM_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
        self.base_url = base_url or env_base_url
        self.gemini_api_key = (
            os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        )
        if not self.gemini_api_key and api_key and self.model_name.startswith("gemini"):
            self.gemini_api_key = api_key

        self.api_key = (
            api_key
            or os.environ.get("LLM_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
        )
        if (
            not self.base_url
            and not self.gemini_api_key
            and self.api_key
            and not os.environ.get("ANTHROPIC_API_KEY")
        ):
            self.base_url = "https://api.openai.com/v1"

        has_anthropic_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
        has_gemini = bool(self.gemini_api_key) and not self.base_url
        self._force_offline = offline
        self.offline = offline or (not has_anthropic_key and not self.base_url and not has_gemini)
        self._offline_responder = offline_responder
        self._client: Any = None

        if not self.offline and has_gemini and self.model_name == DEFAULT_MODEL_NAME:
            self.model_name = DEFAULT_GEMINI_MODEL
        elif not self.offline and self.base_url and self.model_name == DEFAULT_MODEL_NAME:
            detected = self._detect_openai_compat_model()
            if detected:
                self.model_name = detected

    def _detect_openai_compat_model(self) -> str | None:
        """Query /v1/models when base_url is configured without an explicit model override."""
        import httpx

        assert self.base_url is not None
        clean = self.base_url.rstrip("/")
        models_url = f"{clean}/models" if clean.endswith("/v1") else f"{clean}/v1/models"
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            resp = httpx.get(models_url, headers=headers, timeout=5.0)
            resp.raise_for_status()
            items = resp.json().get("data", [])
            for item in items:
                mid = str(item.get("id", ""))
                if mid and "embed" not in mid.lower():
                    return mid
        except Exception:
            return None
        return None

    @property
    def provider_name(self) -> str:
        if self.offline:
            return "local-synthesizer"
        if self.base_url:
            return "openai-compatible"
        if self.gemini_api_key:
            return "gemini"
        return "anthropic"

    def _cache_key_for_provider(
        self, provider: str, system_prompt: str, user_prompt: str, tag: str
    ) -> str:
        payload = json.dumps(
            {
                "provider": provider,
                "base_url": self.base_url or "",
                "model": self.model_name,
                "temperature": self.temperature,
                "seed": self.seed,
                "tag": tag,
                "system": system_prompt,
                "user": user_prompt,
            },
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def _cache_key(self, system_prompt: str, user_prompt: str, tag: str) -> str:
        return self._cache_key_for_provider(self.provider_name, system_prompt, user_prompt, tag)

    def _get_anthropic_client(self) -> Any:
        if self._client is None:
            api_key = os.environ.get("ANTHROPIC_API_KEY")
            if not api_key:
                raise LLMError(
                    "ANTHROPIC_API_KEY is not set. Set GEMINI_API_KEY, pass --llm-url, "
                    "or pass --offline."
                )
            import anthropic

            self._client = anthropic.Anthropic(api_key=api_key)
        return self._client

    def _complete_gemini(self, system_prompt: str, user_prompt: str, max_tokens: int) -> str:
        import re

        import httpx

        assert self.gemini_api_key is not None
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:generateContent"
        )
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.gemini_api_key,
        }
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": self.temperature,
                "maxOutputTokens": max(max_tokens, 16384),
                "thinkingConfig": {"thinkingBudget": 1024},
            },
        }
        resp: httpx.Response | None = None
        last_exc: Exception | None = None
        for attempt, delay in enumerate((2, 4, 8, 16, 0), start=1):
            try:
                resp = httpx.post(url, json=payload, headers=headers, timeout=180.0)
                if resp.status_code == 400 and "thinkingConfig" in payload["generationConfig"]:
                    # Retry cleanly without thinkingConfig on models that do not support it.
                    payload["generationConfig"].pop("thinkingConfig", None)
                    continue
                if resp.status_code == 429:
                    body_text = resp.text
                    if "PerDay" in body_text or "requests per day" in body_text.lower():
                        raise LLMError(
                            f"Gemini daily free-tier quota exhausted for {self.model_name}. "
                            "Pass `--model gemini-3.1-flash-lite` or wait for quota reset."
                        )
                    retry_match = re.search(r'"retryDelay":\s*"(\d+(?:\.\d+)?)s"', body_text)
                    wait_s = (
                        min(float(retry_match.group(1)) + 1.0, 65.0)
                        if retry_match
                        else float(delay)
                    )
                    if wait_s > 0 and delay > 0:
                        time.sleep(wait_s)
                        continue
                if resp.status_code in {500, 502, 503, 504} and delay > 0:
                    time.sleep(delay)
                    continue
                resp.raise_for_status()
                break
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt < 5 and delay > 0:
                    time.sleep(delay)
                    continue
                raise LLMError(
                    f"Gemini API request failed for model {self.model_name}: {exc}"
                ) from exc

        if resp is None:
            raise LLMError(f"Gemini API request failed for model {self.model_name}: {last_exc}")

        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMError(f"Gemini API returned no candidates: {data}")
        parts = candidates[0].get("content", {}).get("parts", [])
        text_parts = [
            str(p.get("text", ""))
            for p in parts
            if "text" in p and not p.get("thought", False)
        ]
        return "\n".join(text_parts).strip()

    def _complete_openai_compat(self, system_prompt: str, user_prompt: str, max_tokens: int) -> str:
        import httpx

        assert self.base_url is not None
        url = _resolve_chat_completions_url(self.base_url)
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload: dict[str, Any] = {
            "model": self.model_name,
            "temperature": self.temperature,
            "max_tokens": max_tokens,
            "seed": self.seed,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            resp = httpx.post(url, json=payload, headers=headers, timeout=180.0)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMError(f"OpenAI-compatible LLM request failed at {url}: {exc}") from exc

        data = resp.json()
        return str(data["choices"][0]["message"]["content"]).strip()

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        tag: str = "default",
        max_tokens: int = 4096,
        bypass_cache: bool = False,
    ) -> str:
        """Send a prompt and return the text response, using the disk cache when present."""
        key = self._cache_key(system_prompt, user_prompt, tag)
        cache_path = self.cache_dir / f"{key}.json"

        if not bypass_cache and cache_path.exists():
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            return str(cached["response"])

        if (
            not bypass_cache
            and not self._force_offline
            and self.offline
            and self.model_name.startswith("gemini")
        ):
            gem_key = self._cache_key_for_provider("gemini", system_prompt, user_prompt, tag)
            replay_path = self.cache_dir / f"{gem_key}.json"
            if replay_path.exists():
                replayed = json.loads(replay_path.read_text(encoding="utf-8"))
                return str(replayed["response"])

        if self.offline:
            responder = self._offline_responder or synthesize_offline_response
            response_text = responder(tag, user_prompt)
        elif self.base_url:
            response_text = self._complete_openai_compat(system_prompt, user_prompt, max_tokens)
        elif self.gemini_api_key:
            response_text = self._complete_gemini(system_prompt, user_prompt, max_tokens)
        else:
            client = self._get_anthropic_client()
            message = client.messages.create(
                model=self.model_name,
                max_tokens=max_tokens,
                temperature=self.temperature,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )
            text_parts = [
                block.text for block in message.content if getattr(block, "type", None) == "text"
            ]
            response_text = "\n".join(text_parts).strip()

        cache_path.write_text(
            json.dumps(
                {
                    "provider": self.provider_name,
                    "tag": tag,
                    "model": self.model_name,
                    "temperature": self.temperature,
                    "seed": self.seed,
                    "response": response_text,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return response_text

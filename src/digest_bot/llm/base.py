"""LLM and embedding provider interfaces + concrete implementations."""

from __future__ import annotations

import abc
import json
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from digest_bot.utils import get_logger

log = get_logger("llm")


# ----------------------------------------------------------------------
# Public dataclasses
# ----------------------------------------------------------------------
@dataclass(slots=True)
class ChatMessage:
    role: str  # "system" | "user" | "assistant"
    content: str


@dataclass(slots=True)
class LLMResponse:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


# ----------------------------------------------------------------------
# Abstract base classes
# ----------------------------------------------------------------------
class LLMProvider(abc.ABC):
    """Text-generation provider."""

    name: str = "abstract"

    @abc.abstractmethod
    async def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse: ...

    async def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        msgs: list[ChatMessage] = []
        if system:
            msgs.append(ChatMessage("system", system))
        msgs.append(ChatMessage("user", prompt))
        return await self.chat(msgs, temperature=temperature, max_tokens=max_tokens)


class EmbeddingProvider(abc.ABC):
    """Embedding provider — must produce a single vector per text."""

    name: str = "abstract"

    @abc.abstractmethod
    async def embed(self, texts: Iterable[str]) -> list[list[float]]: ...


# ----------------------------------------------------------------------
# Ollama (default — local)
# ----------------------------------------------------------------------
class OllamaLLM(LLMProvider):
    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._client = httpx.AsyncClient(timeout=timeout)

    async def aclose(self) -> None:
        await self._client.aclose()

    @retry(
        retry=retry_if_exception_type(httpx.HTTPError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    async def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        payload: dict = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            "options": {
                "temperature": temperature if temperature is not None else 0.2,
                "num_predict": max_tokens if max_tokens is not None else 1024,
            },
        }
        r = await self._client.post(f"{self.base_url}/api/chat", json=payload)
        r.raise_for_status()
        data = r.json()
        msg = data.get("message", {}) or {}
        text = (msg.get("content") or "").strip()
        return LLMResponse(
            text=text,
            model=data.get("model", self.model),
            prompt_tokens=data.get("prompt_eval_count", 0) or 0,
            completion_tokens=data.get("eval_count", 0) or 0,
        )


class OllamaEmbeddings(EmbeddingProvider):
    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout: float = 60.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._client = httpx.AsyncClient(timeout=timeout)

    async def aclose(self) -> None:
        await self._client.aclose()

    @retry(
        retry=retry_if_exception_type(httpx.HTTPError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    async def embed(self, texts: Iterable[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for text in texts:
            r = await self._client.post(
                f"{self.base_url}/api/embeddings",
                json={"model": self.model, "prompt": text},
            )
            r.raise_for_status()
            data = r.json()
            vec = data.get("embedding")
            if not vec:
                raise RuntimeError(
                    f"Ollama embeddings returned no vector for input of len={len(text)}"
                )
            out.append(vec)
        return out


# ----------------------------------------------------------------------
# MiniMax M3 Plus API — drop-in cloud alternative
# ----------------------------------------------------------------------
class MinimaxLLM(LLMProvider):
    """OpenAI-compatible client for MiniMax M3 Plus.

    Activated by setting ``DIGEST_LLM_PROVIDER=minimax`` and providing
    ``DIGEST_MINIMAX_API_KEY``. Uses the official ``/v1/chat/completions``
    endpoint, so it's trivial to swap if MiniMax ever changes auth.
    """

    name = "minimax"

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout: float = 60.0,
    ) -> None:
        if not api_key:
            raise ValueError("DIGEST_MINIMAX_API_KEY is required for the MiniMax provider")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._client = httpx.AsyncClient(
            timeout=timeout,
            headers={"Authorization": f"Bearer {api_key}"},
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    @retry(
        retry=retry_if_exception_type(httpx.HTTPError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    async def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        payload: dict = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature if temperature is not None else 0.2,
            "max_tokens": max_tokens if max_tokens is not None else 1024,
        }
        r = await self._client.post(
            f"{self.base_url}/chat/completions", json=payload
        )
        r.raise_for_status()
        data = r.json()
        choice = data["choices"][0]
        usage = data.get("usage", {}) or {}
        return LLMResponse(
            text=(choice["message"]["content"] or "").strip(),
            model=data.get("model", self.model),
            prompt_tokens=usage.get("prompt_tokens", 0) or 0,
            completion_tokens=usage.get("completion_tokens", 0) or 0,
        )


# ----------------------------------------------------------------------
# Mock providers — used by tests and for offline development
# ----------------------------------------------------------------------
class MockLLM(LLMProvider):
    name = "mock"

    async def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        # Echo back a tiny summary so the rest of the pipeline can be exercised.
        last_user = next((m.content for m in reversed(messages) if m.role == "user"), "")
        text = f"[mock] summary of: {last_user[:80]}"
        return LLMResponse(text=text, model="mock-0", prompt_tokens=len(last_user))


class MockEmbeddings(EmbeddingProvider):
    """Deterministic pseudo-embedding: bag-of-words hash -> normalised vector."""

    name = "mock"
    DIM = 128

    async def embed(self, texts: Iterable[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.DIM
            for token in text.lower().split():
                h = hash(token) % self.DIM
                vec[h] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / norm for v in vec])
        return out


# ----------------------------------------------------------------------
# Factory
# ----------------------------------------------------------------------
def make_llm() -> LLMProvider:
    """Build the configured LLM provider."""
    from digest_bot.config import get_settings

    s = get_settings()
    if s.llm_provider == "ollama":
        log.info("llm.using_ollama", model=s.llm_model, base_url=s.llm_base_url)
        return OllamaLLM(s.llm_base_url, s.llm_model)
    if s.llm_provider == "minimax":
        log.info("llm.using_minimax", model=s.llm_model, base_url=s.minimax_base_url)
        return MinimaxLLM(
            api_key=s.minimax_api_key or "",
            base_url=s.minimax_base_url or "",
            model=s.llm_model,
        )
    log.warning("llm.using_mock")
    return MockLLM()


def make_embeddings() -> EmbeddingProvider:
    """Build the configured embedding provider."""
    from digest_bot.config import get_settings

    s = get_settings()
    if s.embed_provider == "ollama":
        return OllamaEmbeddings(s.embed_base_url, s.embed_model)
    if s.embed_provider == "minimax":
        # When MiniMax ships an embeddings endpoint this can be wired up.
        log.warning("embed.minimax_not_implemented_falling_back_to_mock")
        return MockEmbeddings()
    return MockEmbeddings()


# ----------------------------------------------------------------------
# Helpers used by the pipeline
# ----------------------------------------------------------------------
def encode_embedding(vec: list[float]) -> str:
    """Serialise a vector to JSON for SQLite storage."""
    return json.dumps(vec)


def decode_embedding(s: str | None) -> list[float] | None:
    if not s:
        return None
    try:
        result = json.loads(s)
        return result if isinstance(result, list) else None
    except json.JSONDecodeError:
        return None


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)
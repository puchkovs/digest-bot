"""LLM provider abstraction.

The bot talks to ``LLMProvider`` — concrete implementations are
``OllamaProvider`` (local, default) and ``MinimaxProvider`` (cloud API).

Swapping providers is a one-line change in ``Settings.llm_provider``.
"""

from digest_bot.llm.base import (
    ChatMessage,
    EmbeddingProvider,
    LLMProvider,
    LLMResponse,
    MockEmbeddings,
    MockLLM,
    OllamaEmbeddings,
    OllamaLLM,
    cosine_similarity,
    decode_embedding,
    encode_embedding,
    make_embeddings,
    make_llm,
)

__all__ = [
    "ChatMessage",
    "EmbeddingProvider",
    "LLMProvider",
    "LLMResponse",
    "MockEmbeddings",
    "MockLLM",
    "OllamaEmbeddings",
    "OllamaLLM",
    "cosine_similarity",
    "decode_embedding",
    "encode_embedding",
    "make_embeddings",
    "make_llm",
]
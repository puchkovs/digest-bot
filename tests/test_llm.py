"""Unit tests for the LLM abstraction (no network)."""

import pytest

from digest_bot.llm import (
    MockEmbeddings,
    MockLLM,
    cosine_similarity,
    decode_embedding,
    encode_embedding,
    make_embeddings,
    make_llm,
)


@pytest.mark.asyncio
async def test_mock_llm_completes() -> None:
    llm = MockLLM()
    resp = await llm.complete("hello world", system="be terse")
    assert "summary of" in resp.text.lower()
    assert resp.model == "mock-0"


@pytest.mark.asyncio
async def test_mock_embeddings_are_normalised() -> None:
    emb = MockEmbeddings()
    vecs = await emb.embed(["alpha beta gamma", "alpha beta gamma", "completely different"])
    assert len(vecs) == 3
    for v in vecs:
        assert abs(sum(x * x for x in v) - 1.0) < 1e-6  # unit-length
    # identical texts -> identical vectors
    assert vecs[0] == vecs[1]
    # different text -> lower similarity
    assert cosine_similarity(vecs[0], vecs[2]) < 0.5


def test_embedding_roundtrip() -> None:
    raw = [0.1, 0.2, -0.3]
    assert decode_embedding(encode_embedding(raw)) == raw
    assert decode_embedding(None) is None
    assert decode_embedding("not json") is None


def test_make_llm_uses_settings() -> None:
    llm = make_llm()
    assert isinstance(llm, MockLLM)
    assert isinstance(make_embeddings(), MockEmbeddings)


def test_cosine_similarity_handles_bad_input() -> None:
    assert cosine_similarity([], [1.0]) == 0.0
    assert cosine_similarity([1.0, 0.0], [1.0]) == 0.0  # mismatched length
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == 0.0
    assert abs(cosine_similarity([1.0, 0.0], [1.0, 0.0]) - 1.0) < 1e-6
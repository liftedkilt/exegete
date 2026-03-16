"""
Tests for pipeline.verify — Tier 1 cosine similarity tripwire.

These tests do NOT call any LLM. They use pre-computed fixture verse pairs.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

FIXTURES_PATH = Path(__file__).parent / "fixtures" / "verse_pairs.json"


@pytest.fixture(scope="module")
def verse_pairs() -> list[dict]:
    return json.loads(FIXTURES_PATH.read_text())


# ---------------------------------------------------------------------------
# Unit tests for cosine_similarity
# ---------------------------------------------------------------------------

def test_cosine_similarity_identical():
    from pipeline.verify import cosine_similarity

    v = np.array([1.0, 0.0, 0.0])
    assert cosine_similarity(v, v) == pytest.approx(1.0)


def test_cosine_similarity_orthogonal():
    from pipeline.verify import cosine_similarity

    a = np.array([1.0, 0.0])
    b = np.array([0.0, 1.0])
    assert cosine_similarity(a, b) == pytest.approx(0.0)


def test_cosine_similarity_opposite():
    from pipeline.verify import cosine_similarity

    a = np.array([1.0, 0.0])
    b = np.array([-1.0, 0.0])
    assert cosine_similarity(a, b) == pytest.approx(-1.0)


# ---------------------------------------------------------------------------
# Unit tests for tier1_check (mocking the embedding model)
# ---------------------------------------------------------------------------

def _make_embed_fn(score: float):
    """
    Return an embed function that produces two unit vectors with the given
    cosine similarity, by construction.
    """
    import math

    def embed(text: str) -> np.ndarray:
        # First call returns [1, 0]; second call returns [score, sqrt(1-score²)]
        # We track call count via a mutable container.
        embed._calls += 1  # type: ignore[attr-defined]
        if embed._calls % 2 == 1:
            return np.array([1.0, 0.0])
        else:
            return np.array([score, math.sqrt(max(0.0, 1.0 - score**2))])

    embed._calls = 0  # type: ignore[attr-defined]
    return embed


def test_tier1_passes_above_threshold():
    with patch("pipeline.verify.embed", side_effect=_make_embed_fn(0.90)):
        from pipeline.verify import tier1_check

        score, passes = tier1_check("translation", "control")
        assert passes is True
        assert score == pytest.approx(0.90)


def test_tier1_fails_below_threshold():
    with patch("pipeline.verify.embed", side_effect=_make_embed_fn(0.70)):
        from pipeline.verify import tier1_check

        score, passes = tier1_check("translation", "control")
        assert passes is False
        assert score == pytest.approx(0.70)


def test_tier1_exactly_at_threshold():
    from pipeline.verify import SIMILARITY_THRESHOLD
    with patch("pipeline.verify.embed", side_effect=_make_embed_fn(SIMILARITY_THRESHOLD)):
        from pipeline.verify import tier1_check

        _, passes = tier1_check("translation", "control")
        assert passes is True  # >= threshold, so passes


def test_tier1_just_below_threshold():
    from pipeline.verify import SIMILARITY_THRESHOLD
    with patch("pipeline.verify.embed", side_effect=_make_embed_fn(SIMILARITY_THRESHOLD - 0.0001)):
        from pipeline.verify import tier1_check

        _, passes = tier1_check("translation", "control")
        assert passes is False


# ---------------------------------------------------------------------------
# Integration-style test: verify expected outcomes from fixture pairs
# (still mocked — no real model loaded)
# ---------------------------------------------------------------------------

def test_fixture_high_similarity_passes(verse_pairs):
    pair = next(p for p in verse_pairs if p["id"] == "high_similarity")
    assert pair["expected_passes"] is True

    # Simulate near-identical embeddings
    vec = np.array([1.0, 0.0])
    with patch("pipeline.verify.embed", return_value=vec):
        from pipeline.verify import tier1_check

        _, passes = tier1_check(pair["translation"], pair["control"])
    assert passes is True


def test_fixture_hallucination_fails(verse_pairs):
    pair = next(p for p in verse_pairs if p["id"] == "hallucination")
    assert pair["expected_passes"] is False

    # Simulate low-similarity embeddings
    a = np.array([1.0, 0.0])
    b = np.array([0.0, 1.0])  # orthogonal → similarity = 0
    calls = [0]

    def mock_embed(text):
        calls[0] += 1
        return a if calls[0] % 2 == 1 else b

    with patch("pipeline.verify.embed", side_effect=mock_embed):
        from pipeline.verify import tier1_check

        _, passes = tier1_check(pair["translation"], pair["control"])
    assert passes is False

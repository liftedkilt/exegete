"""
Tier 1 verification: semantic embedding cosine similarity.

Requires:
    pip install sentence-transformers
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

SIMILARITY_THRESHOLD = float(os.environ.get("SIMILARITY_THRESHOLD", "0.85"))
EMBED_MODEL_NAME = os.environ.get("EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")


@lru_cache(maxsize=1)
def _get_model() -> "SentenceTransformer":
    from sentence_transformers import SentenceTransformer  # noqa: PLC0415

    return SentenceTransformer(EMBED_MODEL_NAME)


def embed(text: str) -> np.ndarray:
    """Return a unit-normalized embedding vector for *text*."""
    model = _get_model()
    vec = model.encode(text, normalize_embeddings=True)
    return vec


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity between two unit-normalized vectors."""
    return float(np.dot(a, b))


def tier1_check(translation: str, control_text: str) -> tuple[float, bool]:
    """
    Run the Tier 1 tripwire.

    Returns:
        (similarity_score, passes)
        passes=True  → auto_verified
        passes=False → trigger Tier 2
    """
    score = cosine_similarity(embed(translation), embed(control_text))
    return score, score >= SIMILARITY_THRESHOLD

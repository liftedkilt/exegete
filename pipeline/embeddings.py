"""
Verse embedding utilities for RAG-based cross-corpus allusion detection.

Embeddings are stored as float32 little-endian byte arrays in the
verse_embeddings table and retrieved for cosine similarity search.

Environment variables:
    EMBED_MODEL — sentence-transformers model name
                  (default: sentence-transformers/all-MiniLM-L6-v2)
"""

from __future__ import annotations

import os
import sqlite3
from functools import lru_cache
from typing import Optional

import numpy as np

EMBED_MODEL = os.environ.get("EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")


@lru_cache(maxsize=1)
def _get_model(model_name: str):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(model_name)


def embed_text(text: str, model_name: str = EMBED_MODEL) -> bytes:
    """Embed a single text string and return float32 little-endian bytes."""
    model = _get_model(model_name)
    vec: np.ndarray = model.encode(text, normalize_embeddings=True)
    return vec.astype(np.float32).tobytes()


def bytes_to_vec(b: bytes) -> np.ndarray:
    """Deserialize float32 little-endian bytes back to a numpy array."""
    return np.frombuffer(b, dtype=np.float32)


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity between two unit-normalized vectors."""
    return float(np.dot(a, b))


def search_similar_verses(
    conn: sqlite3.Connection,
    query_text: str,
    model_name: str = EMBED_MODEL,
    limit: int = 10,
    language: Optional[str] = None,
    exclude_book: Optional[str] = None,
) -> list[dict]:
    """
    Find witness texts most semantically similar to query_text.

    Returns a list of dicts (sorted by similarity desc) with keys:
        witness_text_id, book, chapter, verse, siglum, language,
        source_text, similarity
    """
    query_vec = bytes_to_vec(embed_text(query_text, model_name))

    lang_clause = "AND m.language = :language" if language else ""
    book_clause = "AND wt.book != :exclude_book" if exclude_book else ""

    rows = conn.execute(
        f"""
        SELECT ve.witness_text_id, ve.embedding,
               wt.book, wt.chapter, wt.verse, wt.source_text,
               m.siglum, m.language
        FROM verse_embeddings ve
        JOIN witness_texts wt ON wt.id = ve.witness_text_id
        JOIN manuscripts m    ON m.id  = wt.manuscript_id
        WHERE ve.model = :model
        {lang_clause}
        {book_clause}
        """,
        {"model": model_name, "language": language, "exclude_book": exclude_book},
    ).fetchall()

    results = []
    for r in rows:
        candidate_vec = bytes_to_vec(bytes(r["embedding"]))
        sim = cosine_similarity(query_vec, candidate_vec)
        results.append(
            {
                "witness_text_id": r["witness_text_id"],
                "book":            r["book"],
                "chapter":         r["chapter"],
                "verse":           r["verse"],
                "siglum":          r["siglum"],
                "language":        r["language"],
                "source_text":     r["source_text"],
                "similarity":      sim,
            }
        )

    results.sort(key=lambda x: x["similarity"], reverse=True)
    return results[:limit]

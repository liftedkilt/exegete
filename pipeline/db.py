"""
Database helpers for the exegete pipeline.

Tables: manuscripts, witness_texts, variants, variant_witnesses,
        translations, lemma_glossary
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Generator, Optional


DEFAULT_DB = os.environ.get("DB_PATH", "exegete.db")


@contextmanager
def get_conn(db_path: str = DEFAULT_DB) -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Manuscripts
# ---------------------------------------------------------------------------

def get_manuscript_id(conn: sqlite3.Connection, siglum: str) -> int:
    row = conn.execute(
        "SELECT id FROM manuscripts WHERE siglum = ?", (siglum,)
    ).fetchone()
    if row is None:
        raise ValueError(
            f"Manuscript siglum '{siglum}' not found. Run: python scripts/seed_manuscripts.py"
        )
    return row["id"]


def list_manuscripts(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM manuscripts ORDER BY tradition, siglum"
    ).fetchall()


# ---------------------------------------------------------------------------
# Witness texts
# ---------------------------------------------------------------------------

def upsert_witness_text(
    conn: sqlite3.Connection,
    manuscript_id: int,
    book: str,
    chapter: int,
    verse: int,
    source_text: str,
    morphology_json: Optional[str] = None,
    is_lacuna: bool = False,
    lacuna_notes: Optional[str] = None,
) -> None:
    """Insert or update a witness text row."""
    conn.execute(
        """
        INSERT INTO witness_texts
            (manuscript_id, book, chapter, verse, source_text,
             morphology_json, is_lacuna, lacuna_notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(manuscript_id, book, chapter, verse) DO UPDATE SET
            source_text     = excluded.source_text,
            morphology_json = excluded.morphology_json,
            is_lacuna       = excluded.is_lacuna,
            lacuna_notes    = excluded.lacuna_notes
        """,
        (
            manuscript_id, book, chapter, verse, source_text,
            morphology_json, 1 if is_lacuna else 0, lacuna_notes,
        ),
    )


def get_witnesses_for_verse(
    conn: sqlite3.Connection, book: str, chapter: int, verse: int
) -> list[sqlite3.Row]:
    """Return all witness text rows for a given reference, joined with manuscript metadata."""
    return conn.execute(
        """
        SELECT wt.*, m.siglum, m.full_name, m.tradition, m.language
        FROM witness_texts wt
        JOIN manuscripts m ON m.id = wt.manuscript_id
        WHERE wt.book = ? AND wt.chapter = ? AND wt.verse = ?
        ORDER BY m.tradition, m.siglum
        """,
        (book, chapter, verse),
    ).fetchall()


def get_witness_text(
    conn: sqlite3.Connection, manuscript_id: int, book: str, chapter: int, verse: int
) -> Optional[sqlite3.Row]:
    return conn.execute(
        """
        SELECT wt.*, m.siglum, m.full_name, m.tradition, m.language
        FROM witness_texts wt
        JOIN manuscripts m ON m.id = wt.manuscript_id
        WHERE wt.manuscript_id=? AND wt.book=? AND wt.chapter=? AND wt.verse=?
        """,
        (manuscript_id, book, chapter, verse),
    ).fetchone()


# ---------------------------------------------------------------------------
# Variants
# ---------------------------------------------------------------------------

def upsert_variant(
    conn: sqlite3.Connection,
    book: str,
    chapter: int,
    verse: int,
    variant_type: str,
    description: str,
) -> int:
    """Insert or return existing variant. Returns variant id."""
    existing = conn.execute(
        "SELECT id FROM variants WHERE book=? AND chapter=? AND verse=? AND description=?",
        (book, chapter, verse, description),
    ).fetchone()
    if existing:
        return existing["id"]
    cur = conn.execute(
        "INSERT INTO variants (book, chapter, verse, variant_type, description) VALUES (?,?,?,?,?)",
        (book, chapter, verse, variant_type, description),
    )
    return cur.lastrowid


def add_variant_witness(
    conn: sqlite3.Connection,
    variant_id: int,
    manuscript_id: int,
    reading: Optional[str],
    notes: Optional[str] = None,
) -> None:
    conn.execute(
        """
        INSERT INTO variant_witnesses (variant_id, manuscript_id, reading, notes)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(variant_id, manuscript_id) DO UPDATE SET
            reading = excluded.reading,
            notes   = excluded.notes
        """,
        (variant_id, manuscript_id, reading, notes),
    )


def get_variants_for_verse(
    conn: sqlite3.Connection, book: str, chapter: int, verse: int
) -> list[dict[str, Any]]:
    """Return all variants at a reference, each with its list of witness readings."""
    variants = conn.execute(
        "SELECT * FROM variants WHERE book=? AND chapter=? AND verse=?",
        (book, chapter, verse),
    ).fetchall()

    result = []
    for v in variants:
        witnesses = conn.execute(
            """
            SELECT vw.reading, vw.notes, m.siglum, m.full_name
            FROM variant_witnesses vw
            JOIN manuscripts m ON m.id = vw.manuscript_id
            WHERE vw.variant_id = ?
            ORDER BY m.siglum
            """,
            (v["id"],),
        ).fetchall()
        result.append(
            {
                "id": v["id"],
                "variant_type": v["variant_type"],
                "description": v["description"],
                "witnesses": [dict(w) for w in witnesses],
            }
        )
    return result


# ---------------------------------------------------------------------------
# Translations
# ---------------------------------------------------------------------------

def upsert_translation_stub(
    conn: sqlite3.Connection,
    primary_manuscript_id: int,
    book: str,
    chapter: int,
    verse: int,
    control_text: Optional[str] = None,
) -> None:
    """Create a pending translation row if it doesn't exist yet."""
    conn.execute(
        """
        INSERT INTO translations
            (primary_manuscript_id, book, chapter, verse, control_text)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(primary_manuscript_id, book, chapter, verse) DO NOTHING
        """,
        (primary_manuscript_id, book, chapter, verse, control_text),
    )


def get_pending_translations(
    conn: sqlite3.Connection,
    manuscript_id: Optional[int] = None,
    book: Optional[str] = None,
) -> list[sqlite3.Row]:
    clauses = ["t.verification_status = 'pending'"]
    params: list[Any] = []
    if manuscript_id is not None:
        clauses.append("t.primary_manuscript_id = ?")
        params.append(manuscript_id)
    if book:
        clauses.append("t.book = ?")
        params.append(book)
    where = " AND ".join(clauses)
    return conn.execute(
        f"SELECT t.*, m.siglum, m.language "
        f"FROM translations t "
        f"JOIN manuscripts m ON m.id = t.primary_manuscript_id "
        f"WHERE {where} ORDER BY t.book, t.chapter, t.verse",
        params,
    ).fetchall()


def set_translation(conn: sqlite3.Connection, translation_id: int, translation: str) -> None:
    conn.execute(
        "UPDATE translations SET translation = ? WHERE id = ?",
        (translation, translation_id),
    )


def set_auto_verified(
    conn: sqlite3.Connection, translation_id: int, similarity_score: float
) -> None:
    conn.execute(
        "UPDATE translations SET verification_status='auto_verified', similarity_score=? WHERE id=?",
        (similarity_score, translation_id),
    )


def set_flagged(
    conn: sqlite3.Connection,
    translation_id: int,
    similarity_score: float,
    review_notes: dict[str, Any],
    needs_manual_review: bool,
) -> None:
    conn.execute(
        "UPDATE translations SET verification_status='flagged', similarity_score=?, "
        "needs_manual_review=?, review_notes=? WHERE id=?",
        (
            similarity_score,
            1 if needs_manual_review else 0,
            json.dumps(review_notes),
            translation_id,
        ),
    )


def set_approved(
    conn: sqlite3.Connection,
    translation_id: int,
    new_translation: Optional[str] = None,
) -> None:
    if new_translation:
        conn.execute(
            "UPDATE translations SET verification_status='approved', translation=?, "
            "needs_manual_review=0 WHERE id=?",
            (new_translation, translation_id),
        )
    else:
        conn.execute(
            "UPDATE translations SET verification_status='approved', needs_manual_review=0 "
            "WHERE id=?",
            (translation_id,),
        )


def reset_translations_to_pending(
    conn: sqlite3.Connection,
    manuscript_id: Optional[int] = None,
    book: Optional[str] = None,
    chapter_start: Optional[int] = None,
    verse_start: Optional[int] = None,
    chapter_end: Optional[int] = None,
    verse_end: Optional[int] = None,
    override_approved: bool = False,
) -> int:
    status_filter = "" if override_approved else "AND verification_status != 'approved'"
    reset_cols = (
        "verification_status='pending', translation=NULL, "
        "similarity_score=NULL, needs_manual_review=0, review_notes=NULL"
    )
    params: list[Any] = []
    clauses: list[str] = []
    if manuscript_id is not None:
        clauses.append("primary_manuscript_id = ?")
        params.append(manuscript_id)
    if book:
        clauses.append("book = ?")
        params.append(book)
    if book and chapter_start is not None and verse_start is not None:
        clauses.append(
            "(chapter > ? OR (chapter = ? AND verse >= ?)) "
            "AND (chapter < ? OR (chapter = ? AND verse <= ?))"
        )
        params += [
            chapter_start, chapter_start, verse_start,
            chapter_end or chapter_start, chapter_end or chapter_start, verse_end or verse_start,
        ]
    where = (" WHERE " + " AND ".join(clauses) + " " + status_filter) if clauses else (
        f" WHERE 1=1 {status_filter}"
    )
    result = conn.execute(f"UPDATE translations SET {reset_cols}{where}", params)
    return result.rowcount


def get_review_queue(
    conn: sqlite3.Connection, manuscript_id: Optional[int] = None
) -> list[sqlite3.Row]:
    if manuscript_id is not None:
        return conn.execute(
            "SELECT t.*, m.siglum FROM translations t "
            "JOIN manuscripts m ON m.id = t.primary_manuscript_id "
            "WHERE t.needs_manual_review=1 AND t.primary_manuscript_id=? "
            "ORDER BY t.book, t.chapter, t.verse",
            (manuscript_id,),
        ).fetchall()
    return conn.execute(
        "SELECT t.*, m.siglum FROM translations t "
        "JOIN manuscripts m ON m.id = t.primary_manuscript_id "
        "WHERE t.needs_manual_review=1 "
        "ORDER BY t.book, t.chapter, t.verse"
    ).fetchall()


def get_status_summary(
    conn: sqlite3.Connection, manuscript_id: Optional[int] = None
) -> dict[str, int]:
    if manuscript_id is not None:
        rows = conn.execute(
            "SELECT verification_status, COUNT(*) AS cnt FROM translations "
            "WHERE primary_manuscript_id=? GROUP BY verification_status",
            (manuscript_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT verification_status, COUNT(*) AS cnt FROM translations "
            "GROUP BY verification_status"
        ).fetchall()
    return {r["verification_status"]: r["cnt"] for r in rows}


# ---------------------------------------------------------------------------
# Lemma glossary
# ---------------------------------------------------------------------------

def upsert_lemma_gloss(
    conn: sqlite3.Connection,
    lemma: str,
    source_lang: str,
    preferred_gloss: str,
    strongs_number: Optional[str] = None,
    alt_glosses: Optional[list[str]] = None,
    notes: Optional[str] = None,
) -> None:
    conn.execute(
        """
        INSERT INTO lemma_glossary
            (lemma, source_lang, strongs_number, preferred_gloss, alt_glosses, notes)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(lemma, source_lang) DO UPDATE SET
            strongs_number  = COALESCE(excluded.strongs_number, strongs_number),
            preferred_gloss = excluded.preferred_gloss,
            alt_glosses     = excluded.alt_glosses,
            notes           = excluded.notes
        """,
        (lemma, source_lang, strongs_number, preferred_gloss, json.dumps(alt_glosses or []), notes),
    )


def get_glossary(conn: sqlite3.Connection, source_lang: str) -> dict[str, str]:
    rows = conn.execute(
        "SELECT lemma, preferred_gloss FROM lemma_glossary WHERE source_lang = ?",
        (source_lang,),
    ).fetchall()
    return {r["lemma"]: r["preferred_gloss"] for r in rows}


# ---------------------------------------------------------------------------
# Strong's number translation log
# ---------------------------------------------------------------------------

def log_strongs_translation(
    conn: sqlite3.Connection,
    strongs_number: str,
    english_rendering: str,
    ref: str,
    translation_id: Optional[int] = None,
) -> None:
    """Record one English rendering for a Strong's number at a given reference."""
    conn.execute(
        """
        INSERT INTO strongs_translation_log
            (strongs_number, english_rendering, ref, translation_id)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(strongs_number, ref) DO UPDATE SET
            english_rendering = excluded.english_rendering,
            translation_id    = excluded.translation_id
        """,
        (strongs_number, english_rendering, ref, translation_id),
    )


def get_strongs_prior_usage(
    conn: sqlite3.Connection,
    strongs_numbers: list[str],
) -> dict[str, list[tuple[str, int]]]:
    """
    For each Strong's number in the list, return a frequency-sorted list of
    (english_rendering, count) tuples — most frequent first.

    Returns {} for any number with no log entries yet.
    """
    if not strongs_numbers:
        return {}
    placeholders = ",".join("?" * len(strongs_numbers))
    rows = conn.execute(
        f"""
        SELECT strongs_number, english_rendering, COUNT(*) AS cnt
        FROM strongs_translation_log
        WHERE strongs_number IN ({placeholders})
        GROUP BY strongs_number, english_rendering
        ORDER BY strongs_number, cnt DESC
        """,
        strongs_numbers,
    ).fetchall()

    result: dict[str, list[tuple[str, int]]] = {}
    for r in rows:
        result.setdefault(r["strongs_number"], []).append(
            (r["english_rendering"], r["cnt"])
        )
    return result


# ---------------------------------------------------------------------------
# Cross-references
# ---------------------------------------------------------------------------

def upsert_cross_reference(
    conn: sqlite3.Connection,
    from_book: str,
    from_chapter: int,
    from_verse: int,
    to_book: str,
    to_chapter: int,
    to_verse: int,
    ref_type: str = "allusion",
    source: Optional[str] = None,
    similarity: Optional[float] = None,
    notes: Optional[str] = None,
) -> int:
    """Insert or update a cross-reference. Returns the row id."""
    cur = conn.execute(
        """
        INSERT INTO cross_references
            (from_book, from_chapter, from_verse,
             to_book, to_chapter, to_verse,
             ref_type, source, similarity, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(from_book, from_chapter, from_verse,
                    to_book,   to_chapter,   to_verse, source) DO UPDATE SET
            ref_type   = excluded.ref_type,
            similarity = excluded.similarity,
            notes      = excluded.notes
        """,
        (from_book, from_chapter, from_verse,
         to_book, to_chapter, to_verse,
         ref_type, source, similarity, notes),
    )
    return cur.lastrowid


def get_cross_references_for_verse(
    conn: sqlite3.Connection,
    book: str,
    chapter: int,
    verse: int,
) -> list[sqlite3.Row]:
    """Return all cross-references where this verse is the source."""
    return conn.execute(
        """
        SELECT * FROM cross_references
        WHERE from_book=? AND from_chapter=? AND from_verse=?
        ORDER BY ref_type, source
        """,
        (book, chapter, verse),
    ).fetchall()


def get_cross_references_to_verse(
    conn: sqlite3.Connection,
    book: str,
    chapter: int,
    verse: int,
) -> list[sqlite3.Row]:
    """Return all cross-references where this verse is the target."""
    return conn.execute(
        """
        SELECT * FROM cross_references
        WHERE to_book=? AND to_chapter=? AND to_verse=?
        ORDER BY ref_type, source
        """,
        (book, chapter, verse),
    ).fetchall()


# ---------------------------------------------------------------------------
# Verse embeddings
# ---------------------------------------------------------------------------

def upsert_verse_embedding(
    conn: sqlite3.Connection,
    witness_text_id: int,
    model: str,
    embedding: bytes,
) -> None:
    """Store or replace the embedding for a witness text row."""
    conn.execute(
        """
        INSERT INTO verse_embeddings (witness_text_id, model, embedding)
        VALUES (?, ?, ?)
        ON CONFLICT(witness_text_id, model) DO UPDATE SET
            embedding = excluded.embedding
        """,
        (witness_text_id, model, embedding),
    )


def get_verse_embedding(
    conn: sqlite3.Connection,
    witness_text_id: int,
    model: str,
) -> Optional[bytes]:
    """Return the raw embedding bytes for a witness text, or None if not yet embedded."""
    row = conn.execute(
        "SELECT embedding FROM verse_embeddings WHERE witness_text_id=? AND model=?",
        (witness_text_id, model),
    ).fetchone()
    return row["embedding"] if row else None


def get_unembedded_witness_texts(
    conn: sqlite3.Connection,
    model: str,
    language: Optional[str] = None,
) -> list[sqlite3.Row]:
    """Return all witness_texts rows that have no embedding for the given model."""
    lang_clause = "AND m.language = ?" if language else ""
    params: list[Any] = [model]
    if language:
        params.append(language)
    return conn.execute(
        f"""
        SELECT wt.id, wt.source_text, m.language, m.siglum
        FROM witness_texts wt
        JOIN manuscripts m ON m.id = wt.manuscript_id
        WHERE NOT EXISTS (
            SELECT 1 FROM verse_embeddings ve
            WHERE ve.witness_text_id = wt.id AND ve.model = ?
        )
        {lang_clause}
        ORDER BY wt.id
        """,
        params,
    ).fetchall()

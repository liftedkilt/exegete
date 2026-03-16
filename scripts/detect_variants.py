#!/usr/bin/env python3
"""
Detect textual variants by comparing witness texts for the same verse reference.

Algorithm:
  1. For each (book, chapter, verse) that has >= 2 witnesses:
  2. Normalize the texts (strip vowel points and cantillation for Hebrew comparisons,
     remove accents/diacritics for Greek).
  3. If the normalized texts differ, classify the variant type (heuristic) and record it
     in the variants + variant_witnesses tables.

This produces a computed variant apparatus. Run after importing all source texts.

Usage:
    python scripts/detect_variants.py [--db PATH] [--book GEN] [--overwrite]

Note:
  The classification heuristics are coarse — use this as a starting point. Manual
  curation by a text critic will improve the apparatus significantly.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from pipeline.db import (
    get_conn,
    upsert_variant,
    add_variant_witness,
)

DEFAULT_DB = os.environ.get("DB_PATH", "exegete.db")

# Hebrew vowel points (niqqud) + cantillation marks Unicode ranges
_HEB_POINTS = re.compile(r"[\u0591-\u05C7]")
# Greek combining diacritics
_GREEK_DIACRITICS = re.compile(r"[\u0300-\u036F\u1DC0-\u1DFF\u20D0-\u20FF]")


def normalize_hebrew(text: str) -> str:
    """Strip niqqud and cantillation from Hebrew text."""
    return _HEB_POINTS.sub("", text).strip()


def normalize_greek(text: str) -> str:
    """Decompose and strip Greek diacritics (case-insensitive comparison)."""
    decomposed = unicodedata.normalize("NFD", text)
    stripped = _GREEK_DIACRITICS.sub("", decomposed)
    return unicodedata.normalize("NFC", stripped).lower().strip()


def normalize(text: str, language: str) -> str:
    if language == "hebrew" or language == "aramaic":
        return normalize_hebrew(text)
    if language in ("greek", "syriac", "latin"):
        return normalize_greek(text)
    return text.strip()


def classify_variant(a: str, b: str) -> str:
    """
    Heuristic variant type classification between two normalized strings.
    Returns one of: 'addition' | 'omission' | 'substitution' | 'transposition' | 'orthographic'
    """
    words_a = a.split()
    words_b = b.split()
    set_a = set(words_a)
    set_b = set(words_b)

    len_diff = abs(len(words_a) - len(words_b))
    overlap = len(set_a & set_b)

    if len_diff == 0 and set_a == set_b and words_a != words_b:
        return "transposition"
    if len(words_a) > len(words_b) and overlap >= len(words_b) * 0.7:
        return "addition"  # A is longer — A has an addition relative to B
    if len(words_b) > len(words_a) and overlap >= len(words_a) * 0.7:
        return "omission"  # A has an omission relative to B
    # Check orthographic: same word count, high character similarity
    if len(words_a) == len(words_b):
        char_sim = len(set(a) & set(b)) / max(len(set(a) | set(b)), 1)
        if char_sim > 0.85:
            return "orthographic"
    return "substitution"


def describe_variant(ref: str, ms_pairs: list[tuple[str, str, str]]) -> str:
    """Build a short human-readable description."""
    sigla = " / ".join(f"{s}='{t[:30]}'" for s, t, _ in ms_pairs[:3])
    return f"{ref}: {sigla}"


def run_detection(
    conn,
    book_filter: str | None,
    overwrite: bool,
) -> int:
    """Compare witness texts and insert variants. Returns count of variants created."""

    # Load all witness texts grouped by reference
    if book_filter:
        rows = conn.execute(
            """
            SELECT wt.book, wt.chapter, wt.verse,
                   wt.source_text, wt.manuscript_id, wt.is_lacuna,
                   m.siglum, m.language
            FROM witness_texts wt
            JOIN manuscripts m ON m.id = wt.manuscript_id
            WHERE wt.book = ?
            ORDER BY wt.book, wt.chapter, wt.verse, m.siglum
            """,
            (book_filter,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT wt.book, wt.chapter, wt.verse,
                   wt.source_text, wt.manuscript_id, wt.is_lacuna,
                   m.siglum, m.language
            FROM witness_texts wt
            JOIN manuscripts m ON m.id = wt.manuscript_id
            ORDER BY wt.book, wt.chapter, wt.verse, m.siglum
            """
        ).fetchall()

    # Group by reference
    from collections import defaultdict
    ref_map: dict[tuple, list] = defaultdict(list)
    for r in rows:
        ref_map[(r["book"], r["chapter"], r["verse"])].append(r)

    variants_created = 0

    for (book, chapter, verse), witnesses in ref_map.items():
        if len(witnesses) < 2:
            continue

        ref = f"{book} {chapter}:{verse}"

        # Skip if variants already exist at this reference (unless overwrite)
        if not overwrite:
            existing = conn.execute(
                "SELECT COUNT(*) FROM variants WHERE book=? AND chapter=? AND verse=?",
                (book, chapter, verse),
            ).fetchone()[0]
            if existing:
                continue

        # Pick the first non-lacuna as pivot, compare all others against it
        non_lacuna = [w for w in witnesses if not w["is_lacuna"]]
        if len(non_lacuna) < 2:
            continue

        pivot = non_lacuna[0]
        pivot_norm = normalize(pivot["source_text"], pivot["language"])

        for other in non_lacuna[1:]:
            # Only compare within same language family for meaningful results
            if other["language"] != pivot["language"]:
                continue
            other_norm = normalize(other["source_text"], other["language"])
            if pivot_norm == other_norm:
                continue

            # Texts differ — record variant
            vtype = classify_variant(pivot_norm, other_norm)
            description = describe_variant(
                ref,
                [(pivot["siglum"], pivot["source_text"], pivot["language"]),
                 (other["siglum"], other["source_text"], other["language"])],
            )

            if overwrite:
                conn.execute(
                    "DELETE FROM variants WHERE book=? AND chapter=? AND verse=? AND description=?",
                    (book, chapter, verse, description),
                )

            variant_id = upsert_variant(conn, book, chapter, verse, vtype, description)

            # Add all witnesses' readings to this variant
            for w in witnesses:
                reading = None if w["is_lacuna"] else w["source_text"]
                add_variant_witness(conn, variant_id, w["manuscript_id"], reading)

            variants_created += 1

    return variants_created


def main() -> None:
    parser = argparse.ArgumentParser(description="Detect textual variants across witness texts.")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--book", default=None, help="Restrict to one book (e.g. GEN)")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Recompute variants even where they already exist",
    )
    args = parser.parse_args()

    with get_conn(args.db) as conn:
        n = run_detection(conn, args.book, args.overwrite)

    print(f"Variants detected and recorded: {n}")


if __name__ == "__main__":
    main()

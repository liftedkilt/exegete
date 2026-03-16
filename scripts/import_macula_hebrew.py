#!/usr/bin/env python3
"""
Import MACULA Hebrew morphological data into witness_texts.

Prerequisites:
    # Inside the container (data/ is bind-mounted):
    git clone https://github.com/Clear-Bible/macula-hebrew /app/data/macula-hebrew
    python scripts/seed_manuscripts.py

MACULA Hebrew TSV — single combined file at WLC/tsv/macula-hebrew.tsv
Actual columns (detected from header row):
    xml:id  ref  class  text  transliteration  after  strongnumberx  stronglemma
    sensenumber  greek  greekstrong  gloss  english  mandarin  stem  morph  lang
    lemma  pos  person  gender  number  state  type  lexdomain ...

Key mappings:
    strongnumberx → Strong's number (numeric, prefixed with 'H' on output)
    gloss         → single-word English gloss for this word token
    lemma         → Hebrew lexical form

Usage:
    python scripts/import_macula_hebrew.py [--db PATH] [--books GEN,EXO] [--max-chapter 6]
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from init_db import init_db
from pipeline.db import get_conn, get_manuscript_id, upsert_witness_text, upsert_lemma_gloss

DEFAULT_DB = os.environ.get("DB_PATH", "exegete.db")
DEFAULT_TSV = Path("data/macula-hebrew/WLC/tsv/macula-hebrew.tsv")
SIGLUM = "MT-MACULA"


def parse_ref(ref: str) -> tuple[str, int, int] | None:
    """Parse 'GEN 1:1!1' → ('GEN', 1, 1). Word-position suffix is ignored."""
    m = re.match(r"^(\w+)\s+(\d+):(\d+)", ref)
    if not m:
        return None
    return m.group(1).upper(), int(m.group(2)), int(m.group(3))


def strongs_id(raw: str) -> str | None:
    """Convert '7225' → 'H7225'. Returns None for empty/zero values."""
    raw = raw.strip()
    if not raw or raw in ("0", ""):
        return None
    # Already prefixed (e.g. 'H7225') — pass through
    if raw[0].isalpha():
        return raw
    return f"H{raw}"


def build_morphology_json(word_rows: list[dict]) -> str:
    return json.dumps(
        [
            {
                "id":     w.get("xml:id", ""),
                "text":   w.get("text", ""),
                "lemma":  w.get("lemma", ""),
                "morph":  w.get("morph", ""),
                "gloss":  w.get("gloss", ""),
                "strong": strongs_id(w.get("strongnumberx", "")) or "",
                "class":  w.get("class", ""),
                "pos":    w.get("pos", ""),
            }
            for w in word_rows
        ],
        ensure_ascii=False,
    )


def group_by_verse(
    rows: list[dict],
    book_filter: set[str],
    chapter_max: dict[str, int],
) -> dict[tuple[str, int, int], list[dict]]:
    verses: dict[tuple[str, int, int], list[dict]] = {}
    for row in rows:
        parsed = parse_ref(row.get("ref", ""))
        if not parsed:
            continue
        book, chapter, verse = parsed
        if book not in book_filter:
            continue
        if book in chapter_max and chapter > chapter_max[book]:
            continue
        verses.setdefault((book, chapter, verse), []).append(row)
    return verses


def main() -> None:
    parser = argparse.ArgumentParser(description="Import MACULA Hebrew into witness_texts.")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument(
        "--tsv", default=str(DEFAULT_TSV),
        help=f"Path to combined MACULA Hebrew TSV (default: {DEFAULT_TSV})"
    )
    parser.add_argument("--books", default="GEN")
    parser.add_argument("--max-chapter", type=int, default=6)
    args = parser.parse_args()

    tsv_path = Path(args.tsv)
    if not tsv_path.exists():
        print(
            f"ERROR: {tsv_path} not found.\n"
            "Run inside the container:\n"
            "  docker compose run --rm pipeline \\\n"
            "    git clone https://github.com/Clear-Bible/macula-hebrew /app/data/macula-hebrew",
            file=sys.stderr,
        )
        sys.exit(1)

    init_db(args.db)

    with get_conn(args.db) as conn:
        ms_id = get_manuscript_id(conn, SIGLUM)

    books = [b.strip().upper() for b in args.books.split(",")]
    chapter_max = {b: args.max_chapter for b in books}

    print(f"Reading {tsv_path} ...")
    with tsv_path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    print(f"  {len(rows):,} word-token rows loaded")

    verse_groups = group_by_verse(rows, set(books), chapter_max)
    print(f"  {len(verse_groups):,} verse groups for books={books} max-chapter={args.max_chapter}")

    total = 0
    with get_conn(args.db) as conn:
        for (book, chapter, verse), word_rows in sorted(verse_groups.items()):
            source_text = " ".join(
                w.get("text", "") for w in word_rows if w.get("text")
            )
            morphology_json = build_morphology_json(word_rows)
            upsert_witness_text(
                conn,
                manuscript_id=ms_id,
                book=book,
                chapter=chapter,
                verse=verse,
                source_text=source_text,
                morphology_json=morphology_json,
            )
            total += 1

            # Seed lemma glossary from MACULA English gloss + Strong's number
            for w in word_rows:
                lemma = w.get("lemma", "").strip()
                gloss = w.get("gloss", "").strip()
                strong = strongs_id(w.get("strongnumberx", ""))
                if lemma and gloss:
                    upsert_lemma_gloss(conn, lemma, "hebrew", gloss, strongs_number=strong)

    print(f"\nTotal: {total} verses imported for {SIGLUM}")


if __name__ == "__main__":
    main()

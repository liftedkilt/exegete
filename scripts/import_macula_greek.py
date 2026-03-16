#!/usr/bin/env python3
"""
Import MACULA Greek morphological data into witness_texts.

Prerequisites:
    git clone https://github.com/Clear-Bible/macula-greek data/macula-greek
    python scripts/seed_manuscripts.py

MACULA Greek TSV columns are the same schema as MACULA Hebrew:
    xml:id  ref  class  text  after  gloss  gloss2  morph  lemma  strong  lang

References use book abbreviations matching OSIS/SBL NT conventions.

Usage:
    python scripts/import_macula_greek.py [--db PATH] [--books MAT,MRK] [--all-nt]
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
DEFAULT_DATA_DIR = Path("data/macula-greek/Nestle1904/tsv")
SIGLUM = "GNT-MACULA"

NT_BOOKS = [
    "MAT", "MRK", "LUK", "JHN", "ACT",
    "ROM", "1CO", "2CO", "GAL", "EPH", "PHP", "COL",
    "1TH", "2TH", "1TI", "2TI", "TIT", "PHM",
    "HEB", "JAS", "1PE", "2PE", "1JN", "2JN", "3JN", "JUD", "REV",
]


def parse_ref(ref: str) -> tuple[str, int, int] | None:
    m = re.match(r"^(\w+)\s+(\d+):(\d+)", ref)
    if not m:
        return None
    return m.group(1).upper(), int(m.group(2)), int(m.group(3))


def build_morphology_json(word_rows: list[dict]) -> str:
    return json.dumps(
        [
            {
                "id":     w.get("xml:id", ""),
                "text":   w.get("text", ""),
                "lemma":  w.get("lemma", ""),
                "morph":  w.get("morph", ""),
                "gloss":  w.get("gloss", ""),
                "strong": w.get("strong", ""),
                "class":  w.get("class", ""),
            }
            for w in word_rows
        ],
        ensure_ascii=False,
    )


def import_tsv(conn, ms_id: int, tsv_path: Path, book_code: str) -> int:
    with tsv_path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))

    verses: dict[tuple[str, int, int], list[dict]] = {}
    for row in rows:
        parsed = parse_ref(row.get("ref", ""))
        if not parsed:
            continue
        book, chapter, verse = parsed
        if book != book_code:
            continue
        verses.setdefault((book, chapter, verse), []).append(row)

    count = 0
    for (book, chapter, verse), word_rows in sorted(verses.items()):
        source_text = " ".join(w.get("text", "") for w in word_rows if w.get("text"))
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
        count += 1
        for w in word_rows:
            lemma = w.get("lemma", "").strip()
            gloss = w.get("gloss", "").strip()
            strongs = w.get("strong", "").strip() or None
            if lemma and gloss:
                upsert_lemma_gloss(conn, lemma, "greek", gloss, strongs_number=strongs)

    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Import MACULA Greek into witness_texts.")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    parser.add_argument("--books", default=None, help="Comma-separated book codes")
    parser.add_argument("--all-nt", action="store_true", help="Import all 27 NT books")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    if not data_dir.exists():
        print(
            f"ERROR: {data_dir} not found.\n"
            "Run: git clone https://github.com/Clear-Bible/macula-greek data/macula-greek",
            file=sys.stderr,
        )
        sys.exit(1)

    init_db(args.db)

    with get_conn(args.db) as conn:
        ms_id = get_manuscript_id(conn, SIGLUM)

    if args.all_nt:
        books = NT_BOOKS
    elif args.books:
        books = [b.strip().upper() for b in args.books.split(",")]
    else:
        print("Specify --books or --all-nt", file=sys.stderr)
        sys.exit(1)

    total = 0
    for book_code in books:
        candidates = list(data_dir.glob(f"{book_code}.tsv")) + list(
            data_dir.glob(f"{book_code.capitalize()}.tsv")
        )
        if not candidates:
            print(f"WARNING: No TSV for {book_code} in {data_dir}", file=sys.stderr)
            continue
        print(f"Importing {book_code}...")
        with get_conn(args.db) as conn:
            n = import_tsv(conn, ms_id, candidates[0], book_code)
        print(f"  → {n} verses")
        total += n

    print(f"\nTotal: {total} verses imported for {SIGLUM}")


if __name__ == "__main__":
    main()

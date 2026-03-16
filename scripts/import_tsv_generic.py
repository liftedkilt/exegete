#!/usr/bin/env python3
"""
Generic TSV importer for any manuscript source.

Accepts a TSV with columns:
    book  chapter  verse  text  [morphology_json]  [is_lacuna]  [lacuna_notes]

This is the import path for sources that do not have a dedicated structured importer:
  - DSS transcriptions (manually normalized to TSV)
  - Tischendorf/Rahlfs LXX (when converted to TSV)
  - Samaritan Pentateuch (when available)
  - Any other source

Usage:
    python scripts/import_tsv_generic.py \\
        --manuscript DSS-1QIsa-a \\
        --tsv data/dss/1QIsa-a.tsv \\
        [--db PATH]

TSV format (tab-separated, header row required):
    book    chapter    verse    text    [morphology_json]    [is_lacuna]    [lacuna_notes]

    book         : OSIS/SBL 3-letter code (GEN, EXO, ISA, etc.)
    chapter      : integer
    verse        : integer
    text         : original-language text (space-separated words)
    morphology_json : optional JSON array (per-word morpheme objects)
    is_lacuna    : optional 0/1 (default 0)
    lacuna_notes : optional string
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from init_db import init_db
from pipeline.db import get_conn, get_manuscript_id, upsert_witness_text

DEFAULT_DB = os.environ.get("DB_PATH", "exegete.db")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generic TSV → witness_texts importer.")
    parser.add_argument("--manuscript", required=True, help="Manuscript siglum (e.g. DSS-1QIsa-a)")
    parser.add_argument("--tsv", required=True, help="Path to the input TSV file")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument(
        "--max-chapter",
        type=int,
        default=None,
        help="Only import chapters up to and including this number",
    )
    parser.add_argument(
        "--book-filter",
        default=None,
        help="Only import this book code (e.g. GEN)",
    )
    args = parser.parse_args()

    tsv_path = Path(args.tsv)
    if not tsv_path.exists():
        print(f"ERROR: TSV not found: {tsv_path}", file=sys.stderr)
        sys.exit(1)

    init_db(args.db)

    with get_conn(args.db) as conn:
        ms_id = get_manuscript_id(conn, args.manuscript)

    count = 0
    skipped = 0
    with tsv_path.open(encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        with get_conn(args.db) as conn:
            for row in reader:
                book = row.get("book", "").strip().upper()
                if args.book_filter and book != args.book_filter.upper():
                    continue
                try:
                    chapter = int(row["chapter"])
                    verse = int(row["verse"])
                except (KeyError, ValueError):
                    print(f"WARNING: Skipping malformed row: {row}", file=sys.stderr)
                    skipped += 1
                    continue
                if args.max_chapter is not None and chapter > args.max_chapter:
                    continue
                text = row.get("text", "").strip()
                if not text and not int(row.get("is_lacuna", "0") or 0):
                    skipped += 1
                    continue
                upsert_witness_text(
                    conn,
                    manuscript_id=ms_id,
                    book=book,
                    chapter=chapter,
                    verse=verse,
                    source_text=text,
                    morphology_json=row.get("morphology_json") or None,
                    is_lacuna=bool(int(row.get("is_lacuna", "0") or 0)),
                    lacuna_notes=row.get("lacuna_notes") or None,
                )
                count += 1

    print(f"Imported {count} witness text rows for {args.manuscript} (skipped {skipped})")


if __name__ == "__main__":
    main()

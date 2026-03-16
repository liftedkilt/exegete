#!/usr/bin/env python3
"""
Import the World English Bible (WEB) control text into translations rows.

The WEB is public domain. Obtain a TSV export with columns:
    book  chapter  verse  text
and save it to data/web/web.tsv.

This script upserts rows into the translations table, setting only control_text.
Run it before or after import_macula_hebrew.py — the upsert is safe either way.

Usage:
    python scripts/import_control_text.py \\
        --manuscript MT-MACULA \\
        [--db PATH] [--tsv PATH] [--books GEN] [--max-chapter 6]
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from init_db import init_db
from pipeline.db import get_conn, get_manuscript_id, upsert_translation_stub

DEFAULT_DB = os.environ.get("DB_PATH", "exegete.db")
DEFAULT_TSV = Path("data/web/web.tsv")


def main() -> None:
    parser = argparse.ArgumentParser(description="Import WEB control text into translations.")
    parser.add_argument("--manuscript", default="MT-MACULA",
                        help="Primary manuscript siglum these translations are based on")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--tsv", default=str(DEFAULT_TSV))
    parser.add_argument("--books", default="GEN")
    parser.add_argument("--max-chapter", type=int, default=6)
    args = parser.parse_args()

    tsv_path = Path(args.tsv)
    if not tsv_path.exists():
        print(
            f"ERROR: WEB TSV not found at {tsv_path}\n"
            "Obtain the WEB from eBible.org (public domain) and convert to TSV format:\n"
            "  columns: book  chapter  verse  text",
            file=sys.stderr,
        )
        sys.exit(1)

    books = {b.strip().upper() for b in args.books.split(",")}
    init_db(args.db)

    with get_conn(args.db) as conn:
        ms_id = get_manuscript_id(conn, args.manuscript)

    count = 0
    with tsv_path.open(encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        with get_conn(args.db) as conn:
            for row in reader:
                book = row.get("book", "").strip().upper()
                if book not in books:
                    continue
                try:
                    chapter = int(row["chapter"])
                    verse = int(row["verse"])
                except (KeyError, ValueError):
                    continue
                if chapter > args.max_chapter:
                    continue
                text = row.get("text", "").strip()
                if not text:
                    continue
                upsert_translation_stub(conn, ms_id, book, chapter, verse, control_text=text)
                count += 1

    print(f"Control text rows upserted: {count}")


if __name__ == "__main__":
    main()

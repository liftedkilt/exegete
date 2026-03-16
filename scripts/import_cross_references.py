#!/usr/bin/env python3
"""
Import cross-references from a TSV file into the cross_references table.

Expected TSV format (tab-separated, with header row):
    from_book  from_chapter  from_verse  to_book  to_chapter  to_verse  ref_type  source  notes

Where:
    ref_type  — 'quotation' | 'allusion' | 'echo' | 'thematic'  (default: 'allusion')
    source    — e.g. 'TSK', 'NA28-apparatus', 'manual'

Treasury of Scripture Knowledge (TSK):
    The TSK is public domain and contains ~340,000 cross-references.
    Acquire it as a structured TSV and convert to the format above.

    A pre-formatted version suitable for this importer is available at:
        https://github.com/scrollmapper/bible_databases
    (tsv/cross_references.tsv — columns: from_book, from_chapter, from_verse,
     to_book, to_chapter, to_verse)

Usage:
    python scripts/import_cross_references.py --input data/tsk_cross_refs.tsv [--source TSK]
    python scripts/import_cross_references.py --input data/na28_apparatus.tsv --source NA28-apparatus
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from pipeline.db import get_conn, upsert_cross_reference

DEFAULT_DB = os.environ.get("DB_PATH", "exegete.db")

VALID_REF_TYPES = {"quotation", "allusion", "echo", "thematic"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Import cross-references into the DB.")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--input", required=True, help="Path to input TSV file")
    parser.add_argument(
        "--source", default="TSK",
        help="Source identifier stored in the source column (default: TSK)"
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"ERROR: Input file not found: {input_path}", file=sys.stderr)
        sys.exit(1)

    if not Path(args.db).exists():
        print(f"ERROR: Database not found at {args.db}. Run: python init_db.py", file=sys.stderr)
        sys.exit(1)

    total = 0
    skipped = 0

    with input_path.open(encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        rows = list(reader)

    print(f"Importing {len(rows)} cross-references from {input_path} (source={args.source})...")

    BATCH = 500
    for i in range(0, len(rows), BATCH):
        batch = rows[i : i + BATCH]
        with get_conn(args.db) as conn:
            for row in batch:
                try:
                    ref_type = row.get("ref_type", "allusion").strip() or "allusion"
                    if ref_type not in VALID_REF_TYPES:
                        ref_type = "allusion"

                    sim_raw = row.get("similarity", "").strip()
                    similarity = float(sim_raw) if sim_raw else None

                    upsert_cross_reference(
                        conn,
                        from_book=row["from_book"].strip().upper(),
                        from_chapter=int(row["from_chapter"]),
                        from_verse=int(row["from_verse"]),
                        to_book=row["to_book"].strip().upper(),
                        to_chapter=int(row["to_chapter"]),
                        to_verse=int(row["to_verse"]),
                        ref_type=ref_type,
                        source=args.source,
                        similarity=similarity,
                        notes=row.get("notes", "").strip() or None,
                    )
                    total += 1
                except (KeyError, ValueError) as exc:
                    skipped += 1
                    if skipped <= 5:
                        print(f"  WARNING: Skipping malformed row {i}: {exc}", file=sys.stderr)

        if (i + BATCH) % 5000 < BATCH:
            print(f"  {total} imported...")

    print(f"\nDone. {total} cross-references imported, {skipped} skipped.")


if __name__ == "__main__":
    main()

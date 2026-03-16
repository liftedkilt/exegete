#!/usr/bin/env python3
"""
Fetch the Berean Standard Bible (BSB) from scrollmapper/bible_databases
and convert it to the tab-separated format expected by import_control_text.py.

The BSB is used as the control text (high-quality public English Bible).
License: free for personal/ministry use; see https://bereanbible.com/license.htm

Output: data/web/web.tsv  (columns: book  chapter  verse  text)
Book codes use SBL/OSIS abbreviations (GEN, EXO, LEV, ...).

Usage (run inside the container):
    python scripts/fetch_web.py
    python scripts/fetch_web.py --output data/web/web.tsv
"""

from __future__ import annotations

import argparse
import csv
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCROLLMAPPER_URL = "https://github.com/scrollmapper/bible_databases"
BSB_RELATIVE_PATH = "formats/csv/BSB.csv"

# Full English book name → SBL/OSIS code
BOOK_NAMES: dict[str, str] = {
    "Genesis": "GEN", "Exodus": "EXO", "Leviticus": "LEV",
    "Numbers": "NUM", "Deuteronomy": "DEU", "Joshua": "JOS",
    "Judges": "JDG", "Ruth": "RUT", "1 Samuel": "1SA", "2 Samuel": "2SA",
    "1 Kings": "1KI", "2 Kings": "2KI", "1 Chronicles": "1CH",
    "2 Chronicles": "2CH", "Ezra": "EZR", "Nehemiah": "NEH",
    "Esther": "EST", "Job": "JOB", "Psalms": "PSA", "Proverbs": "PRO",
    "Ecclesiastes": "ECC", "Song of Solomon": "SNG", "Isaiah": "ISA",
    "Jeremiah": "JER", "Lamentations": "LAM", "Ezekiel": "EZK",
    "Daniel": "DAN", "Hosea": "HOS", "Joel": "JOL", "Amos": "AMO",
    "Obadiah": "OBA", "Jonah": "JON", "Micah": "MIC", "Nahum": "NAM",
    "Habakkuk": "HAB", "Zephaniah": "ZEP", "Haggai": "HAG",
    "Zechariah": "ZEC", "Malachi": "MAL",
    "Matthew": "MAT", "Mark": "MRK", "Luke": "LUK", "John": "JHN",
    "Acts": "ACT", "Romans": "ROM", "1 Corinthians": "1CO",
    "2 Corinthians": "2CO", "Galatians": "GAL", "Ephesians": "EPH",
    "Philippians": "PHP", "Colossians": "COL", "1 Thessalonians": "1TH",
    "2 Thessalonians": "2TH", "1 Timothy": "1TI", "2 Timothy": "2TI",
    "Titus": "TIT", "Philemon": "PHM", "Hebrews": "HEB", "James": "JAS",
    "1 Peter": "1PE", "2 Peter": "2PE", "1 John": "1JN", "2 John": "2JN",
    "3 John": "3JN", "Jude": "JUD", "Revelation": "REV",
}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fetch BSB control text from scrollmapper/bible_databases."
    )
    parser.add_argument("--output", default="data/web/web.tsv")
    args = parser.parse_args()

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        print(f"Cloning {SCROLLMAPPER_URL} (shallow) ...")
        result = subprocess.run(
            ["git", "clone", "--depth=1", SCROLLMAPPER_URL, tmp],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            print(f"ERROR: git clone failed:\n{result.stderr}", file=sys.stderr)
            sys.exit(1)

        bsb_path = Path(tmp) / BSB_RELATIVE_PATH
        if not bsb_path.exists():
            print(
                f"ERROR: {BSB_RELATIVE_PATH} not found in cloned repo.\n"
                f"Files in formats/csv/: {list((Path(tmp) / 'formats/csv').iterdir())[:10]}",
                file=sys.stderr,
            )
            sys.exit(1)

        print(f"Converting {bsb_path} → {out_path} ...")
        rows_written = 0
        skipped = 0

        with bsb_path.open(encoding="utf-8") as f_in, \
             out_path.open("w", encoding="utf-8", newline="") as f_out:

            reader = csv.DictReader(f_in)
            writer = csv.writer(f_out, delimiter="\t", lineterminator="\n")
            writer.writerow(["book", "chapter", "verse", "text"])

            for row in reader:
                book_name = row.get("Book", "").strip()
                book = BOOK_NAMES.get(book_name)
                if not book:
                    skipped += 1
                    continue
                try:
                    chapter = int(row["Chapter"])
                    verse   = int(row["Verse"])
                    text    = row["Text"].strip()
                except (KeyError, ValueError):
                    skipped += 1
                    continue
                if not text:
                    continue
                writer.writerow([book, chapter, verse, text])
                rows_written += 1

    print(f"Written: {rows_written} verses → {out_path}")
    if skipped:
        print(f"Skipped: {skipped} unrecognised book names")


if __name__ == "__main__":
    main()

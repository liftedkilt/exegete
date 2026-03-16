#!/usr/bin/env python3
"""
Interactive human review CLI for flagged translations.

Usage:
    python review.py [--db PATH] [--manuscript SIGLUM] [--book BOOK]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from pipeline.db import (
    get_conn,
    get_manuscript_id,
    get_review_queue,
    get_witnesses_for_verse,
    get_variants_for_verse,
    set_approved,
)

DEFAULT_DB = os.environ.get("DB_PATH", "exegete.db")
DEFAULT_MANUSCRIPT = os.environ.get("PRIMARY_MANUSCRIPT", "MT-MACULA")
DIVIDER = "─" * 72


def display_verse(row, conn) -> None:
    ref = f"{row['book']} {row['chapter']}:{row['verse']}"
    siglum = row["siglum"] if "siglum" in row.keys() else "?"
    print(f"\n{DIVIDER}")
    print(f"  Reference  : {ref}  [{siglum}]")
    score = row["similarity_score"]
    print(f"  Similarity : {score:.4f}" if score else "  Similarity : —")

    # Show all witnesses
    witnesses = get_witnesses_for_verse(conn, row["book"], row["chapter"], row["verse"])
    if witnesses:
        print(f"\n  MANUSCRIPT WITNESSES ({len(witnesses)}):")
        for w in witnesses:
            if w["is_lacuna"]:
                print(f"    [{w['siglum']}] (lacuna)")
            else:
                print(f"    [{w['siglum']}] {w['source_text'][:120]}")

    # Show variants
    variants = get_variants_for_verse(conn, row["book"], row["chapter"], row["verse"])
    if variants:
        print(f"\n  TEXTUAL VARIANTS ({len(variants)}):")
        for v in variants:
            print(f"    [{v['variant_type']}] {v['description'][:100]}")

    print(f"\n  AI TRANSLATION:")
    print(f"    {row['translation'] or '(none)'}")
    print(f"\n  CONTROL TEXT (WEB):")
    print(f"    {row['control_text'] or '(none)'}")

    if row["review_notes"]:
        try:
            notes = json.loads(row["review_notes"])
            print(f"\n  JUDGE:")
            print(f"    deviation  : {notes.get('deviation_type', '?')}")
            print(f"    reasoning  : {notes.get('evaluation_reason', '?')}")
        except (json.JSONDecodeError, TypeError):
            print(f"\n  REVIEW NOTES: {row['review_notes']}")
    print(DIVIDER)


def prompt_action() -> tuple[str, str | None]:
    while True:
        raw = input("  [a]ccept / [r]eject / [e]dit / [s]kip / [q]uit: ").strip().lower()
        if raw in ("a", "accept"):
            return "accept", None
        if raw in ("r", "reject"):
            return "reject", None
        if raw in ("e", "edit"):
            print("  Enter corrected translation (blank line twice to finish):")
            lines: list[str] = []
            while True:
                line = input()
                if line == "" and lines and lines[-1] == "":
                    break
                lines.append(line)
            new_translation = "\n".join(lines).strip()
            return ("edit", new_translation) if new_translation else ("skip", None)
        if raw in ("s", "skip"):
            return "skip", None
        if raw in ("q", "quit"):
            return "quit", None
        print("  Unrecognized — try a, r, e, s, or q.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Interactive review CLI.")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--manuscript", default=DEFAULT_MANUSCRIPT)
    parser.add_argument("--book", default=None)
    args = parser.parse_args()

    if not Path(args.db).exists():
        print(f"ERROR: Database not found at {args.db}", file=sys.stderr)
        sys.exit(1)

    with get_conn(args.db) as conn:
        ms_id = get_manuscript_id(conn, args.manuscript)
        queue = get_review_queue(conn, manuscript_id=ms_id)
        if args.book:
            queue = [r for r in queue if r["book"] == args.book.upper()]

        total = len(queue)
        if total == 0:
            print("No translations pending manual review.")
            return

        print(f"\nReview queue: {total} verse(s) | manuscript: {args.manuscript}")
        counts = {"accept": 0, "reject": 0, "edit": 0, "skip": 0}

        for i, row in enumerate(queue, 1):
            print(f"\n[{i}/{total}]", end="")
            display_verse(row, conn)

            action, new_translation = prompt_action()
            if action == "quit":
                print(f"\nExiting. Reviewed {i - 1}/{total}.")
                break

            if action == "accept":
                set_approved(conn, row["id"])
                counts["accept"] += 1
                print("  → Accepted.")
            elif action == "reject":
                print("  → Rejected (remains in queue).")
                counts["reject"] += 1
            elif action == "edit":
                set_approved(conn, row["id"], new_translation=new_translation)
                counts["edit"] += 1
                print("  → Saved edit and approved.")
            elif action == "skip":
                counts["skip"] += 1
                print("  → Skipped.")

    print(f"\nSession complete: accepted={counts['accept']} edited={counts['edit']} "
          f"rejected={counts['reject']} skipped={counts['skip']}")


if __name__ == "__main__":
    main()

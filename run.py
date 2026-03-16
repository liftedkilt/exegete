#!/usr/bin/env python3
"""
Main orchestration entry point for the exegete translation pipeline.

Two-pass architecture to minimise model load/unload overhead:

  Pass 1 — Translation (TRANSLATE_MODEL stays loaded for all verses)
    1. Load pending translations from the DB (translation IS NULL).
    2. Fetch primary witness text + all additional witnesses.
    3. Fetch textual variants.
    4. Translate via Ollama (with full witness context in prompt).
    5. Write translation + Strong's log to DB (per-verse commit, crash-safe).

  Pass 2 — Verification (Tier 1 is embedding-only; Tier 2 loads JUDGE_MODEL once)
    1. Load all translated-but-unverified rows from DB.
    2. Run Tier 1 cosine similarity check.
    3. If Tier 1 fails, run Tier 2 LLM judge.
    4. Write verification result to DB (per-verse commit).

Usage:
    python run.py [options]

Options:
    --db PATH                 SQLite database path
    --manuscript SIGLUM       Primary manuscript to translate from (default: MT-MACULA)
    --book BOOK               Process only this book (e.g. GEN)
    --force-book BOOK         Reset non-approved translations for BOOK, then run
    --force-range BOOK CH1 V1 CH2 V2
    --override-approved       Allow resetting approved translations
    --dry-run                 Print what would be done without calling opencode
    --limit N                 Process at most N verses
    --translate-only          Run Phase 1 only (skip verification)
    --verify-only             Run Phase 2 only (skip translation)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from pipeline.db import (
    get_conn,
    get_manuscript_id,
    get_pending_translations,
    get_witnesses_for_verse,
    get_variants_for_verse,
    get_glossary,
    set_translation,
    set_auto_verified,
    set_flagged,
    reset_translations_to_pending,
    get_status_summary,
    get_witness_text,
    get_strongs_prior_usage,
    log_strongs_translation,
)
from pipeline.translate import translate_verse
from pipeline.verify import tier1_check
from pipeline.judge import judge_verse

DEFAULT_DB = os.environ.get("DB_PATH", "exegete.db")
DEFAULT_MANUSCRIPT = os.environ.get("PRIMARY_MANUSCRIPT", "MT-MACULA")


def _log_strongs_for_verse(
    conn,
    strongs_numbers: list[str],
    morphology_json: str,
    ref: str,
    translation_id: int,
) -> None:
    """
    Log each Strong's number in this verse using its MACULA gloss as the
    established rendering. This builds the consistency baseline over time.
    Exact word-level alignment would require an alignment model; the MACULA
    gloss is the most precise proxy available without one.
    """
    try:
        words = json.loads(morphology_json)
    except (json.JSONDecodeError, TypeError):
        return
    for w in words:
        strongs = (w.get("strong") or "").strip()
        gloss = (w.get("gloss") or "").strip()
        if strongs and gloss:
            log_strongs_translation(conn, strongs, gloss, ref, translation_id)


# ---------------------------------------------------------------------------
# Phase 1: Translation
# ---------------------------------------------------------------------------

def translate_verse_row(
    conn,
    t_row,
    primary_ms_id: int,
    glossary: dict,
    dry_run: bool,
) -> str:
    """
    Translate one verse and persist the result. Does NOT run verification.
    Returns an outcome label string.
    """
    ref = f"{t_row['book']} {t_row['chapter']}:{t_row['verse']}"

    if dry_run:
        print(f"  [dry-run] {ref}")
        return "skipped"

    # Fetch the primary witness text for this verse
    primary_witness = get_witness_text(
        conn, primary_ms_id, t_row["book"], t_row["chapter"], t_row["verse"]
    )
    if primary_witness is None:
        print(f"  WARNING: No witness text for {ref} in {t_row['siglum']} — skipping")
        return "no_witness"

    # Fetch all other witnesses (for context in the prompt)
    all_witnesses = get_witnesses_for_verse(conn, t_row["book"], t_row["chapter"], t_row["verse"])
    other_witnesses = [w for w in all_witnesses if w["manuscript_id"] != primary_ms_id]

    # Fetch textual variants
    variants = get_variants_for_verse(conn, t_row["book"], t_row["chapter"], t_row["verse"])

    # Extract Strong's numbers from morphology and fetch prior usage
    strongs_in_verse: list[str] = []
    morph_json = primary_witness["morphology_json"] or "[]"
    try:
        words = json.loads(morph_json)
        strongs_in_verse = [
            w["strong"] for w in words if w.get("strong", "").strip()
        ]
    except (json.JSONDecodeError, TypeError):
        pass

    strongs_usage = get_strongs_prior_usage(conn, strongs_in_verse) if strongs_in_verse else {}

    # Translate
    translation = translate_verse(
        t_row, primary_witness, other_witnesses, variants, glossary, strongs_usage
    )
    set_translation(conn, t_row["id"], translation)

    # Log Strong's renderings using MACULA gloss as proxy
    _log_strongs_for_verse(conn, strongs_in_verse, morph_json, ref, t_row["id"])

    print(f"  {ref}  → translated  (witnesses: {len(all_witnesses)})")
    return "translated"


# ---------------------------------------------------------------------------
# Phase 2: Verification
# ---------------------------------------------------------------------------

def verify_verse_row(
    conn,
    t_row,
    primary_ms_id: int,
) -> str:
    """
    Run Tier 1 + (if needed) Tier 2 on an already-translated row.
    Returns an outcome label string.
    """
    ref = f"{t_row['book']} {t_row['chapter']}:{t_row['verse']}"
    translation = t_row["translation"] or ""

    if not translation:
        print(f"  WARNING: No translation for {ref} — skipping verification")
        return "no_translation"

    control_text = t_row["control_text"] or ""
    if not control_text:
        print(f"  WARNING: No control text for {ref} — skipping verification")
        return "pending_no_control"

    # Tier 1
    score, passes = tier1_check(translation, control_text)
    if passes:
        set_auto_verified(conn, t_row["id"], score)
        print(f"  {ref}  score={score:.4f}  → auto_verified")
        return "auto_verified"

    # Tier 2
    print(f"  {ref}  score={score:.4f}  → Tier 2 judge...")
    primary_witness = get_witness_text(
        conn, primary_ms_id, t_row["book"], t_row["chapter"], t_row["verse"]
    )
    morph_json = (primary_witness["morphology_json"] if primary_witness else None) or "[]"
    try:
        judgment = judge_verse(morph_json, translation, control_text, score)
    except Exception as exc:
        print(f"    Judge ERROR: {exc} — flagging for manual review")
        judgment = {
            "requires_human_review": True,
            "evaluation_reason": f"Judge call failed: {exc}",
            "deviation_type": "hallucination",
        }

    needs_review = judgment.get("requires_human_review", True)
    set_flagged(conn, t_row["id"], score, judgment, needs_review)
    label = "flagged (needs_manual_review)" if needs_review else "flagged (auto_resolved)"
    print(f"    → {label}  [{judgment.get('deviation_type', '?')}]")
    return "flagged"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def _run_phase(
    label: str,
    items: list,
    handler,
    db_path: str,
    handler_kwargs: dict,
) -> dict[str, int]:
    """Generic timed loop for one phase. Returns outcome counts."""
    counts: dict[str, int] = {}
    n = len(items)
    phase_start = time.monotonic()
    print(f"\n=== {label} ({n} verses) ===")
    for i, row in enumerate(items, 1):
        print(f"[{i}/{n}]", end="  ", flush=True)
        t0 = time.monotonic()
        with get_conn(db_path) as conn:
            outcome = handler(conn, row, **handler_kwargs)
        elapsed = time.monotonic() - t0
        print(f"  ({elapsed:.1f}s)", flush=True)
        counts[outcome] = counts.get(outcome, 0) + 1
    phase_elapsed = time.monotonic() - phase_start
    avg = phase_elapsed / max(n, 1)
    print(f"\n{label} complete: {phase_elapsed:.1f}s total  ({avg:.1f}s/verse avg)")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the exegete translation pipeline.")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--manuscript", default=DEFAULT_MANUSCRIPT,
                        help="Primary manuscript siglum (default: MT-MACULA)")
    parser.add_argument("--book", default=None)
    parser.add_argument("--force-book", default=None, metavar="BOOK")
    parser.add_argument(
        "--force-range", nargs=5, metavar=("BOOK", "CH1", "V1", "CH2", "V2"), default=None
    )
    parser.add_argument("--override-approved", action="store_true", default=False)
    parser.add_argument("--dry-run", action="store_true", default=False)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--translate-only", action="store_true", default=False,
                        help="Run Phase 1 (translation) only")
    parser.add_argument("--verify-only", action="store_true", default=False,
                        help="Run Phase 2 (verification) only")
    args = parser.parse_args()

    db_path = args.db
    if not Path(db_path).exists():
        print(f"ERROR: Database not found at {db_path}. Run: python init_db.py", file=sys.stderr)
        sys.exit(1)

    with get_conn(db_path) as conn:
        ms_id = get_manuscript_id(conn, args.manuscript)

        if args.force_book:
            n = reset_translations_to_pending(
                conn, manuscript_id=ms_id, book=args.force_book,
                override_approved=args.override_approved
            )
            print(f"Reset {n} translations in {args.force_book} to pending.")

        if args.force_range:
            book, ch1, v1, ch2, v2 = args.force_range
            n = reset_translations_to_pending(
                conn, manuscript_id=ms_id, book=book,
                chapter_start=int(ch1), verse_start=int(v1),
                chapter_end=int(ch2), verse_end=int(v2),
                override_approved=args.override_approved,
            )
            print(f"Reset {n} translations in {book} {ch1}:{v1}-{ch2}:{v2} to pending.")

        pending = get_pending_translations(
            conn, manuscript_id=ms_id, book=args.book or args.force_book
        )
        if args.limit:
            pending = pending[: args.limit]

        print(f"\nManuscript : {args.manuscript}")
        print(f"Pending    : {len(pending)} verses")
        if not pending:
            print("Nothing to do.")
            print("Status:", json.dumps(get_status_summary(conn, ms_id), indent=2))
            return

        glossary = get_glossary(conn, "hebrew")
        print(f"Glossary   : {len(glossary)} lemma entries")

    # Split pending into untranslated (Phase 1) and already-translated (Phase 2)
    untranslated = [r for r in pending if not r["translation"]]
    already_translated = [r for r in pending if r["translation"]]

    print(f"To translate : {len(untranslated)} verses")
    print(f"To verify    : {len(already_translated)} verses (already translated, awaiting verification)")

    all_counts: dict[str, int] = {}
    run_start = time.monotonic()

    # --- Phase 1: Translation ---
    if not args.verify_only and untranslated:
        counts = _run_phase(
            "Phase 1: Translation",
            untranslated,
            translate_verse_row,
            db_path,
            {"primary_ms_id": ms_id, "glossary": glossary, "dry_run": args.dry_run},
        )
        for k, v in counts.items():
            all_counts[k] = all_counts.get(k, 0) + v

    # After Phase 1, re-fetch to get all translated-but-unverified rows
    if not args.translate_only:
        with get_conn(db_path) as conn:
            to_verify = get_pending_translations(
                conn, manuscript_id=ms_id, book=args.book or args.force_book
            )
        # Only rows that now have a translation
        to_verify = [r for r in to_verify if r["translation"]]
        if args.limit:
            to_verify = to_verify[: args.limit]

        if to_verify:
            counts = _run_phase(
                "Phase 2: Verification",
                to_verify,
                verify_verse_row,
                db_path,
                {"primary_ms_id": ms_id},
            )
            for k, v in counts.items():
                all_counts[k] = all_counts.get(k, 0) + v
        else:
            print("\n=== Phase 2: Verification (0 verses — nothing to verify) ===")

    total_elapsed = time.monotonic() - run_start
    print(f"\nTotal time : {total_elapsed:.1f}s")
    print("\nRun complete. Outcomes:", json.dumps(all_counts, indent=2))
    with get_conn(db_path) as conn:
        print("DB status:", json.dumps(get_status_summary(conn, ms_id), indent=2))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Embed all un-embedded witness texts and store results in verse_embeddings.

Run this after importing manuscript data. Embeddings are used for:
  1. Tier 1 cosine similarity verification (already handled by pipeline/verify.py
     against the WEB control text — this is a separate, source-text embedding).
  2. RAG-based cross-corpus allusion detection (Phase 2+).

This script is idempotent: it skips texts that already have an embedding
for the requested model.

Usage:
    python scripts/embed_witness_texts.py [--db PATH] [--language hebrew] [--batch 64]
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from pipeline.db import get_conn, get_unembedded_witness_texts, upsert_verse_embedding
from pipeline.embeddings import EMBED_MODEL, embed_text

DEFAULT_DB = os.environ.get("DB_PATH", "exegete.db")


def main() -> None:
    parser = argparse.ArgumentParser(description="Embed witness texts for RAG.")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument(
        "--language", default=None,
        help="Only embed texts in this language (e.g. 'hebrew', 'greek')"
    )
    parser.add_argument(
        "--model", default=EMBED_MODEL,
        help=f"Sentence-transformers model name (default: {EMBED_MODEL})"
    )
    parser.add_argument(
        "--batch", type=int, default=64,
        help="DB write batch size (default: 64)"
    )
    args = parser.parse_args()

    if not Path(args.db).exists():
        print(f"ERROR: Database not found at {args.db}. Run: python init_db.py", file=sys.stderr)
        sys.exit(1)

    with get_conn(args.db) as conn:
        pending = get_unembedded_witness_texts(conn, model=args.model, language=args.language)

    if not pending:
        print("All witness texts already embedded. Nothing to do.")
        return

    lang_label = args.language or "all languages"
    print(f"Embedding {len(pending)} witness texts ({lang_label}) with model: {args.model}")
    print("Loading model...")

    # Trigger model load once before the loop (hits the lru_cache)
    from pipeline.embeddings import _get_model
    _get_model(args.model)

    done = 0
    batch: list[tuple[int, bytes]] = []

    for row in pending:
        text = row["source_text"]
        if not text or not text.strip():
            continue
        embedding_bytes = embed_text(text, args.model)
        batch.append((row["id"], embedding_bytes))

        if len(batch) >= args.batch:
            with get_conn(args.db) as conn:
                for wt_id, emb in batch:
                    upsert_verse_embedding(conn, wt_id, args.model, emb)
            done += len(batch)
            print(f"  {done}/{len(pending)} embedded...")
            batch.clear()

    if batch:
        with get_conn(args.db) as conn:
            for wt_id, emb in batch:
                upsert_verse_embedding(conn, wt_id, args.model, emb)
        done += len(batch)

    print(f"\nDone. {done} embeddings written.")


if __name__ == "__main__":
    main()

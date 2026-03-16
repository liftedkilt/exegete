#!/usr/bin/env python3
"""
Initialize (or migrate) the exegete SQLite database.

Usage:
    python init_db.py [--db PATH]

The database path defaults to DB_PATH env var, then 'exegete.db'.
"""

import argparse
import os
import sqlite3
import sys
from pathlib import Path


DEFAULT_DB = os.environ.get("DB_PATH", "exegete.db")
SCHEMA_FILE = Path(__file__).parent / "schema.sql"


def init_db(db_path: str) -> None:
    schema = SCHEMA_FILE.read_text()
    with sqlite3.connect(db_path) as conn:
        conn.executescript(schema)
        _run_migrations(conn)
    print(f"Database initialized: {db_path}")


def _run_migrations(conn: sqlite3.Connection) -> None:
    """Apply additive schema migrations that cannot be expressed as CREATE TABLE IF NOT EXISTS."""
    # Add strongs_number to lemma_glossary if the column was absent in older DBs.
    existing = {row[1] for row in conn.execute("PRAGMA table_info(lemma_glossary)")}
    if "strongs_number" not in existing:
        conn.execute("ALTER TABLE lemma_glossary ADD COLUMN strongs_number TEXT")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_lemma_glossary_strongs ON lemma_glossary(strongs_number)"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize the exegete database.")
    parser.add_argument("--db", default=DEFAULT_DB, help="Path to SQLite database file")
    args = parser.parse_args()

    db_path = args.db
    existed = Path(db_path).exists()
    init_db(db_path)
    if existed:
        print("(Schema applied to existing database — idempotent via IF NOT EXISTS.)")


if __name__ == "__main__":
    main()

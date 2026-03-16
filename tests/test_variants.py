"""
Tests for the variant detection pipeline (scripts/detect_variants.py).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))


@pytest.fixture
def db_path(tmp_path) -> str:
    from init_db import init_db
    from scripts.seed_manuscripts import seed
    path = str(tmp_path / "test_variants.db")
    init_db(path)
    seed(path)
    return path


def _add_witness(conn, siglum: str, book: str, chapter: int, verse: int, text: str):
    from pipeline.db import get_manuscript_id, upsert_witness_text
    ms_id = get_manuscript_id(conn, siglum)
    upsert_witness_text(conn, ms_id, book, chapter, verse, text)


# ---------------------------------------------------------------------------
# Normalization helpers
# ---------------------------------------------------------------------------

def test_normalize_hebrew_strips_niqqud():
    from scripts.detect_variants import normalize_hebrew
    # בְּרֵאשִׁית with niqqud → bare consonants
    result = normalize_hebrew("בְּרֵאשִׁית")
    assert result == "בראשית"


def test_normalize_greek_strips_accents():
    from scripts.detect_variants import normalize_greek
    # ἐν ἀρχῇ without accents
    result = normalize_greek("ἐν ἀρχῇ")
    assert result == "εν αρχη"


# ---------------------------------------------------------------------------
# Variant type classification
# ---------------------------------------------------------------------------

def test_classify_identical_texts_are_not_compared():
    """Detection should not produce a variant when texts are identical."""
    from scripts.detect_variants import normalize, classify_variant
    a = normalize("In the beginning God created", "hebrew")
    b = normalize("In the beginning God created", "hebrew")
    # Same string → no variant; test the classifier doesn't crash on equal input
    result = classify_variant(a, b)
    # Any classification is fine for identical strings; the caller guards against no-diff
    assert isinstance(result, str)


def test_classify_addition():
    from scripts.detect_variants import classify_variant
    a = "word1 word2 word3 extra_word"
    b = "word1 word2 word3"
    assert classify_variant(a, b) == "addition"


def test_classify_omission():
    from scripts.detect_variants import classify_variant
    a = "word1 word2"
    b = "word1 word2 word3 word4"
    assert classify_variant(a, b) == "omission"


def test_classify_transposition():
    from scripts.detect_variants import classify_variant
    a = "alpha beta gamma"
    b = "gamma beta alpha"
    assert classify_variant(a, b) == "transposition"


# ---------------------------------------------------------------------------
# Integration: detect_variants inserts rows correctly
# ---------------------------------------------------------------------------

def test_detection_creates_variant_for_differing_witnesses(db_path):
    from pipeline.db import get_conn, get_variants_for_verse
    from scripts.detect_variants import run_detection

    with get_conn(db_path) as conn:
        _add_witness(conn, "MT-MACULA", "GEN", 1, 1, "אֱלֹהִים בָּרָא")
        _add_witness(conn, "DSS-4QGen-a", "GEN", 1, 1, "אֱלֹהִים")  # shorter = omission

        n = run_detection(conn, book_filter="GEN", overwrite=False)
        variants = get_variants_for_verse(conn, "GEN", 1, 1)

    assert n >= 1
    assert len(variants) >= 1


def test_detection_skips_identical_witnesses(db_path):
    from pipeline.db import get_conn, get_variants_for_verse
    from scripts.detect_variants import run_detection

    # Both witnesses have the same consonantal text
    with get_conn(db_path) as conn:
        _add_witness(conn, "MT-MACULA", "GEN", 2, 1, "אֱלֹהִים")
        _add_witness(conn, "DSS-4QGen-a", "GEN", 2, 1, "אֱלֹהִים")
        n = run_detection(conn, book_filter="GEN", overwrite=False)
        variants = get_variants_for_verse(conn, "GEN", 2, 1)

    assert len(variants) == 0


def test_detection_skips_cross_language_comparison(db_path):
    """Hebrew MT vs Greek LXX should not be naively compared."""
    from pipeline.db import get_conn, get_variants_for_verse
    from scripts.detect_variants import run_detection

    with get_conn(db_path) as conn:
        _add_witness(conn, "MT-MACULA", "GEN", 3, 1, "בְּרֵאשִׁית")
        _add_witness(conn, "LXX-TISCH", "GEN", 3, 1, "ἐν ἀρχῇ")  # different language
        n = run_detection(conn, book_filter="GEN", overwrite=False)
        variants = get_variants_for_verse(conn, "GEN", 3, 1)

    # Cross-language pairs are skipped
    assert len(variants) == 0


def test_detection_overwrite_replaces_existing(db_path):
    from pipeline.db import get_conn, get_variants_for_verse
    from scripts.detect_variants import run_detection

    with get_conn(db_path) as conn:
        _add_witness(conn, "MT-MACULA", "GEN", 4, 1, "text alpha beta")
        _add_witness(conn, "DSS-4QGen-a", "GEN", 4, 1, "text alpha")

        run_detection(conn, book_filter="GEN", overwrite=False)
        run_detection(conn, book_filter="GEN", overwrite=True)
        variants = get_variants_for_verse(conn, "GEN", 4, 1)

    # Should still have exactly 1 variant (not doubled by overwrite)
    assert len(variants) == 1

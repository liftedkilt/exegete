"""
Tests for pipeline.db — database helpers (multi-source schema).
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))


@pytest.fixture
def db_path(tmp_path) -> str:
    from init_db import init_db
    path = str(tmp_path / "test_exegete.db")
    init_db(path)
    return path


@pytest.fixture
def seeded_db(db_path) -> str:
    """DB with manuscript catalog seeded."""
    from scripts.seed_manuscripts import seed
    seed(db_path)
    return db_path


# ---------------------------------------------------------------------------
# Manuscript catalog
# ---------------------------------------------------------------------------

def test_seed_manuscripts(seeded_db):
    from pipeline.db import get_conn
    with get_conn(seeded_db) as conn:
        rows = conn.execute("SELECT COUNT(*) FROM manuscripts").fetchone()[0]
    assert rows > 10  # at minimum the catalog has many entries


def test_get_manuscript_id(seeded_db):
    from pipeline.db import get_conn, get_manuscript_id
    with get_conn(seeded_db) as conn:
        ms_id = get_manuscript_id(conn, "MT-MACULA")
    assert isinstance(ms_id, int)
    assert ms_id > 0


def test_get_manuscript_id_unknown_raises(seeded_db):
    from pipeline.db import get_conn, get_manuscript_id
    with get_conn(seeded_db) as conn:
        with pytest.raises(ValueError, match="not found"):
            get_manuscript_id(conn, "NONEXISTENT-SIGLUM")


# ---------------------------------------------------------------------------
# Witness texts
# ---------------------------------------------------------------------------

def test_upsert_witness_text(seeded_db):
    from pipeline.db import get_conn, get_manuscript_id, upsert_witness_text

    with get_conn(seeded_db) as conn:
        ms_id = get_manuscript_id(conn, "MT-MACULA")
        upsert_witness_text(conn, ms_id, "GEN", 1, 1, "בְּרֵאשִׁית בָּרָא")

    with sqlite3.connect(seeded_db) as c:
        row = c.execute("SELECT * FROM witness_texts WHERE book='GEN'").fetchone()
    assert row is not None
    assert "בְּרֵאשִׁית" in row[5]  # source_text column


def test_upsert_witness_text_updates_on_conflict(seeded_db):
    from pipeline.db import get_conn, get_manuscript_id, upsert_witness_text

    with get_conn(seeded_db) as conn:
        ms_id = get_manuscript_id(conn, "MT-MACULA")
        upsert_witness_text(conn, ms_id, "GEN", 1, 1, "first version")
        upsert_witness_text(conn, ms_id, "GEN", 1, 1, "second version")

    with sqlite3.connect(seeded_db) as c:
        rows = c.execute("SELECT source_text FROM witness_texts WHERE book='GEN'").fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "second version"


def test_get_witnesses_for_verse(seeded_db):
    from pipeline.db import get_conn, get_manuscript_id, upsert_witness_text, get_witnesses_for_verse

    with get_conn(seeded_db) as conn:
        mt_id = get_manuscript_id(conn, "MT-MACULA")
        dss_id = get_manuscript_id(conn, "DSS-1QIsa-a")
        upsert_witness_text(conn, mt_id, "ISA", 1, 1, "MT text")
        upsert_witness_text(conn, dss_id, "ISA", 1, 1, "DSS text")
        witnesses = get_witnesses_for_verse(conn, "ISA", 1, 1)

    sigla = {w["siglum"] for w in witnesses}
    assert "MT-MACULA" in sigla
    assert "DSS-1QIsa-a" in sigla


def test_lacuna_witness(seeded_db):
    from pipeline.db import get_conn, get_manuscript_id, upsert_witness_text

    with get_conn(seeded_db) as conn:
        dss_id = get_manuscript_id(conn, "DSS-4QGen-a")
        upsert_witness_text(
            conn, dss_id, "GEN", 2, 1, "",
            is_lacuna=True, lacuna_notes="Fragment ends at Gen 1:28"
        )

    with sqlite3.connect(seeded_db) as c:
        row = c.execute("SELECT is_lacuna, lacuna_notes FROM witness_texts").fetchone()
    assert row[0] == 1
    assert "Fragment" in row[1]


# ---------------------------------------------------------------------------
# Variants
# ---------------------------------------------------------------------------

def test_upsert_and_get_variant(seeded_db):
    from pipeline.db import get_conn, get_manuscript_id, upsert_witness_text, upsert_variant, add_variant_witness, get_variants_for_verse

    with get_conn(seeded_db) as conn:
        mt_id = get_manuscript_id(conn, "MT-MACULA")
        dss_id = get_manuscript_id(conn, "DSS-1QIsa-a")
        upsert_witness_text(conn, mt_id, "ISA", 40, 3, "MT reading")
        upsert_witness_text(conn, dss_id, "ISA", 40, 3, "DSS reading (shorter)")

        v_id = upsert_variant(conn, "ISA", 40, 3, "omission", "DSS omits a phrase found in MT")
        add_variant_witness(conn, v_id, mt_id, "MT reading")
        add_variant_witness(conn, v_id, dss_id, "DSS reading (shorter)")

        variants = get_variants_for_verse(conn, "ISA", 40, 3)

    assert len(variants) == 1
    assert variants[0]["variant_type"] == "omission"
    sigla = {w["siglum"] for w in variants[0]["witnesses"]}
    assert "MT-MACULA" in sigla
    assert "DSS-1QIsa-a" in sigla


# ---------------------------------------------------------------------------
# Translations (formerly 'verses')
# ---------------------------------------------------------------------------

def test_upsert_translation_stub(seeded_db):
    from pipeline.db import get_conn, get_manuscript_id, upsert_translation_stub

    with get_conn(seeded_db) as conn:
        ms_id = get_manuscript_id(conn, "MT-MACULA")
        upsert_translation_stub(conn, ms_id, "GEN", 1, 1, control_text="In the beginning...")

    with sqlite3.connect(seeded_db) as c:
        c.row_factory = sqlite3.Row
        row = c.execute("SELECT * FROM translations WHERE book='GEN'").fetchone()
    assert row is not None
    assert row["control_text"] == "In the beginning..."


def test_translation_stub_idempotent(seeded_db):
    from pipeline.db import get_conn, get_manuscript_id, upsert_translation_stub

    with get_conn(seeded_db) as conn:
        ms_id = get_manuscript_id(conn, "MT-MACULA")
        upsert_translation_stub(conn, ms_id, "GEN", 1, 1)
        upsert_translation_stub(conn, ms_id, "GEN", 1, 1)  # should not raise

    with sqlite3.connect(seeded_db) as c:
        count = c.execute("SELECT COUNT(*) FROM translations").fetchone()[0]
    assert count == 1


def test_set_translation_and_auto_verify(seeded_db):
    from pipeline.db import get_conn, get_manuscript_id, upsert_translation_stub, set_translation, set_auto_verified, get_status_summary

    with get_conn(seeded_db) as conn:
        ms_id = get_manuscript_id(conn, "MT-MACULA")
        upsert_translation_stub(conn, ms_id, "GEN", 1, 1)
        row = conn.execute("SELECT id FROM translations WHERE book='GEN'").fetchone()
        set_translation(conn, row["id"], "In the beginning God created")
        set_auto_verified(conn, row["id"], 0.91)
        summary = get_status_summary(conn, ms_id)

    assert summary.get("auto_verified") == 1


def test_set_flagged_and_review_queue(seeded_db):
    from pipeline.db import get_conn, get_manuscript_id, upsert_translation_stub, set_translation, set_flagged, get_review_queue

    notes = {
        "requires_human_review": True,
        "evaluation_reason": "Hallucinated content.",
        "deviation_type": "hallucination",
    }

    with get_conn(seeded_db) as conn:
        ms_id = get_manuscript_id(conn, "MT-MACULA")
        upsert_translation_stub(conn, ms_id, "GEN", 1, 1)
        row = conn.execute("SELECT id FROM translations").fetchone()
        set_translation(conn, row["id"], "bad translation")
        set_flagged(conn, row["id"], 0.55, notes, needs_manual_review=True)
        queue = get_review_queue(conn, manuscript_id=ms_id)

    assert len(queue) == 1
    parsed = json.loads(queue[0]["review_notes"])
    assert parsed["deviation_type"] == "hallucination"


def test_set_approved_with_edit(seeded_db):
    from pipeline.db import get_conn, get_manuscript_id, upsert_translation_stub, set_translation, set_flagged, set_approved

    notes = {"requires_human_review": True, "evaluation_reason": "x", "deviation_type": "meaning_loss"}
    with get_conn(seeded_db) as conn:
        ms_id = get_manuscript_id(conn, "MT-MACULA")
        upsert_translation_stub(conn, ms_id, "GEN", 1, 1)
        row = conn.execute("SELECT id FROM translations").fetchone()
        set_translation(conn, row["id"], "old translation")
        set_flagged(conn, row["id"], 0.70, notes, True)
        set_approved(conn, row["id"], new_translation="corrected translation")

    with sqlite3.connect(seeded_db) as c:
        row = c.execute("SELECT verification_status, translation, needs_manual_review FROM translations").fetchone()
    assert row[0] == "approved"
    assert row[1] == "corrected translation"
    assert row[2] == 0


def test_reset_translations_skips_approved(seeded_db):
    from pipeline.db import get_conn, get_manuscript_id, upsert_translation_stub, set_translation, set_auto_verified, set_approved, reset_translations_to_pending

    with get_conn(seeded_db) as conn:
        ms_id = get_manuscript_id(conn, "MT-MACULA")
        upsert_translation_stub(conn, ms_id, "GEN", 1, 1)
        upsert_translation_stub(conn, ms_id, "GEN", 1, 2)
        r1 = conn.execute("SELECT id FROM translations WHERE verse=1").fetchone()
        r2 = conn.execute("SELECT id FROM translations WHERE verse=2").fetchone()
        set_translation(conn, r1["id"], "t1")
        set_translation(conn, r2["id"], "t2")
        set_auto_verified(conn, r1["id"], 0.90)
        set_approved(conn, r2["id"])
        n = reset_translations_to_pending(conn, manuscript_id=ms_id, book="GEN", override_approved=False)

    assert n == 1  # only r1 reset; r2 (approved) untouched


# ---------------------------------------------------------------------------
# Lemma glossary
# ---------------------------------------------------------------------------

def test_upsert_and_get_glossary(seeded_db):
    from pipeline.db import get_conn, upsert_lemma_gloss, get_glossary

    with get_conn(seeded_db) as conn:
        upsert_lemma_gloss(conn, "בְּרֵאשִׁית", "hebrew", "beginning")
        upsert_lemma_gloss(conn, "אֱלֹהִים", "hebrew", "God")
        glossary = get_glossary(conn, "hebrew")

    assert glossary["בְּרֵאשִׁית"] == "beginning"
    assert glossary["אֱלֹהִים"] == "God"


def test_upsert_lemma_gloss_with_strongs(seeded_db):
    from pipeline.db import get_conn, upsert_lemma_gloss

    with get_conn(seeded_db) as conn:
        upsert_lemma_gloss(conn, "בָּרָא", "hebrew", "create", strongs_number="H1254")

    with sqlite3.connect(seeded_db) as c:
        c.row_factory = sqlite3.Row
        row = c.execute(
            "SELECT strongs_number, preferred_gloss FROM lemma_glossary WHERE lemma='בָּרָא'"
        ).fetchone()
    assert row["strongs_number"] == "H1254"
    assert row["preferred_gloss"] == "create"


def test_strongs_number_preserved_on_update(seeded_db):
    """COALESCE ensures strongs_number is not overwritten with NULL on re-import."""
    from pipeline.db import get_conn, upsert_lemma_gloss

    with get_conn(seeded_db) as conn:
        upsert_lemma_gloss(conn, "בָּרָא", "hebrew", "create", strongs_number="H1254")
        # Re-upsert without strongs_number — should not erase it
        upsert_lemma_gloss(conn, "בָּרָא", "hebrew", "create", strongs_number=None)

    with sqlite3.connect(seeded_db) as c:
        c.row_factory = sqlite3.Row
        row = c.execute(
            "SELECT strongs_number FROM lemma_glossary WHERE lemma='בָּרָא'"
        ).fetchone()
    assert row["strongs_number"] == "H1254"


# ---------------------------------------------------------------------------
# Strong's translation log
# ---------------------------------------------------------------------------

def test_log_and_retrieve_strongs_usage(seeded_db):
    from pipeline.db import get_conn, log_strongs_translation, get_strongs_prior_usage

    with get_conn(seeded_db) as conn:
        log_strongs_translation(conn, "H7225", "beginning", "GEN 1:1")
        log_strongs_translation(conn, "H7225", "beginning", "GEN 1:2")
        log_strongs_translation(conn, "H7225", "first", "GEN 2:3")
        log_strongs_translation(conn, "H1254", "created", "GEN 1:1")
        usage = get_strongs_prior_usage(conn, ["H7225", "H1254"])

    assert "H7225" in usage
    assert "H1254" in usage
    # "beginning" should appear first (2 occurrences)
    assert usage["H7225"][0] == ("beginning", 2)
    assert usage["H7225"][1] == ("first", 1)
    assert usage["H1254"][0] == ("created", 1)


def test_strongs_usage_empty_for_unknown_number(seeded_db):
    from pipeline.db import get_conn, get_strongs_prior_usage

    with get_conn(seeded_db) as conn:
        usage = get_strongs_prior_usage(conn, ["H9999"])

    assert usage == {}


def test_strongs_log_idempotent_on_same_ref(seeded_db):
    """Same (strongs_number, ref) should upsert, not duplicate."""
    from pipeline.db import get_conn, log_strongs_translation, get_strongs_prior_usage

    with get_conn(seeded_db) as conn:
        log_strongs_translation(conn, "H1254", "created", "GEN 1:1")
        log_strongs_translation(conn, "H1254", "made", "GEN 1:1")  # update same ref
        usage = get_strongs_prior_usage(conn, ["H1254"])

    # Should have exactly one entry (the latest upsert wins)
    total = sum(cnt for _, cnt in usage["H1254"])
    assert total == 1
    assert usage["H1254"][0][0] == "made"


# ---------------------------------------------------------------------------
# Cross-references
# ---------------------------------------------------------------------------

def test_upsert_and_get_cross_reference(seeded_db):
    from pipeline.db import get_conn, upsert_cross_reference, get_cross_references_for_verse

    with get_conn(seeded_db) as conn:
        upsert_cross_reference(
            conn, "ISA", 7, 14, "MAT", 1, 23,
            ref_type="quotation", source="NA28-apparatus",
            notes="Virgin birth prophecy"
        )
        refs = get_cross_references_for_verse(conn, "ISA", 7, 14)

    assert len(refs) == 1
    assert refs[0]["to_book"] == "MAT"
    assert refs[0]["ref_type"] == "quotation"
    assert refs[0]["source"] == "NA28-apparatus"


def test_cross_reference_to_verse(seeded_db):
    from pipeline.db import get_conn, upsert_cross_reference, get_cross_references_to_verse

    with get_conn(seeded_db) as conn:
        upsert_cross_reference(conn, "PSA", 22, 1, "MAT", 27, 46, ref_type="quotation", source="TSK")
        upsert_cross_reference(conn, "PSA", 22, 18, "JHN", 19, 24, ref_type="quotation", source="TSK")
        refs_to_mat = get_cross_references_to_verse(conn, "MAT", 27, 46)

    assert len(refs_to_mat) == 1
    assert refs_to_mat[0]["from_book"] == "PSA"
    assert refs_to_mat[0]["from_verse"] == 1


def test_cross_reference_idempotent(seeded_db):
    """Same (from, to, source) should upsert cleanly."""
    from pipeline.db import get_conn, upsert_cross_reference, get_cross_references_for_verse

    with get_conn(seeded_db) as conn:
        upsert_cross_reference(conn, "GEN", 1, 1, "JHN", 1, 1, source="manual", ref_type="allusion")
        upsert_cross_reference(conn, "GEN", 1, 1, "JHN", 1, 1, source="manual", ref_type="echo")
        refs = get_cross_references_for_verse(conn, "GEN", 1, 1)

    assert len(refs) == 1
    assert refs[0]["ref_type"] == "echo"


# ---------------------------------------------------------------------------
# Verse embeddings
# ---------------------------------------------------------------------------

def test_upsert_and_get_verse_embedding(seeded_db):
    from pipeline.db import (
        get_conn, get_manuscript_id, upsert_witness_text,
        upsert_verse_embedding, get_verse_embedding,
    )
    import numpy as np

    fake_embedding = np.ones(384, dtype=np.float32).tobytes()

    with get_conn(seeded_db) as conn:
        ms_id = get_manuscript_id(conn, "MT-MACULA")
        upsert_witness_text(conn, ms_id, "GEN", 1, 1, "בְּרֵאשִׁית בָּרָא")
        wt_id = conn.execute(
            "SELECT id FROM witness_texts WHERE book='GEN' AND chapter=1 AND verse=1"
        ).fetchone()["id"]
        upsert_verse_embedding(conn, wt_id, "all-MiniLM-L6-v2", fake_embedding)
        result = get_verse_embedding(conn, wt_id, "all-MiniLM-L6-v2")

    assert result == fake_embedding


def test_get_unembedded_witness_texts(seeded_db):
    from pipeline.db import (
        get_conn, get_manuscript_id, upsert_witness_text,
        upsert_verse_embedding, get_unembedded_witness_texts,
    )
    import numpy as np

    with get_conn(seeded_db) as conn:
        ms_id = get_manuscript_id(conn, "MT-MACULA")
        upsert_witness_text(conn, ms_id, "GEN", 1, 1, "verse one")
        upsert_witness_text(conn, ms_id, "GEN", 1, 2, "verse two")
        wt_id = conn.execute(
            "SELECT id FROM witness_texts WHERE verse=1"
        ).fetchone()["id"]
        upsert_verse_embedding(conn, wt_id, "test-model", np.zeros(384, dtype=np.float32).tobytes())
        unembedded = get_unembedded_witness_texts(conn, model="test-model")

    # Only verse 2 should be unembedded
    assert len(unembedded) == 1
    assert unembedded[0]["id"] != wt_id

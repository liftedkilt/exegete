-- exegete database schema
-- Run via: python init_db.py
-- Multi-source manuscript architecture.

PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- ---------------------------------------------------------------------------
-- Manuscript / edition catalog
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS manuscripts (
    id               INTEGER PRIMARY KEY,
    siglum           TEXT    NOT NULL UNIQUE, -- short identifier, e.g. 'MT-WLC', 'LXX-CATSS', '1QIsa-a'
    full_name        TEXT    NOT NULL,
    tradition        TEXT    NOT NULL,        -- 'MT' | 'LXX' | 'DSS' | 'NT-Greek' | 'Syriac' | 'Latin' | 'SP'
    language         TEXT    NOT NULL,        -- 'hebrew' | 'greek' | 'aramaic' | 'syriac' | 'latin'
    date_description TEXT,                   -- human-readable date range, e.g. '10th c. CE (Leningrad)'
    provenance       TEXT,                   -- physical location or origin
    license          TEXT,                   -- SPDX or description
    source_url       TEXT,
    notes            TEXT,
    created_at       TEXT    NOT NULL DEFAULT (datetime('now')),

    CHECK(language IN ('hebrew', 'greek', 'aramaic', 'syriac', 'latin'))
);

-- ---------------------------------------------------------------------------
-- Witness texts — one row per verse per manuscript
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS witness_texts (
    id              INTEGER PRIMARY KEY,
    manuscript_id   INTEGER NOT NULL REFERENCES manuscripts(id) ON DELETE CASCADE,
    book            TEXT    NOT NULL,  -- OSIS/SBL 3-letter code, e.g. 'GEN'
    chapter         INTEGER NOT NULL,
    verse           INTEGER NOT NULL,
    source_text     TEXT    NOT NULL,  -- original-language words (space-separated)
    morphology_json TEXT,              -- JSON array of per-word morpheme objects
    is_lacuna       INTEGER NOT NULL DEFAULT 0,   -- 1 = manuscript has a gap here
    lacuna_notes    TEXT,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),

    UNIQUE(manuscript_id, book, chapter, verse),
    CHECK(is_lacuna IN (0, 1))
);

-- ---------------------------------------------------------------------------
-- Textual variants (locations where witnesses diverge)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS variants (
    id           INTEGER PRIMARY KEY,
    book         TEXT    NOT NULL,
    chapter      INTEGER NOT NULL,
    verse        INTEGER NOT NULL,
    variant_type TEXT    NOT NULL,  -- 'addition'|'omission'|'substitution'|'transposition'|'orthographic'
    description  TEXT,              -- human-readable summary
    created_at   TEXT    NOT NULL DEFAULT (datetime('now')),

    CHECK(variant_type IN ('addition','omission','substitution','transposition','orthographic'))
);

-- Each witness's specific reading at a variant location
CREATE TABLE IF NOT EXISTS variant_witnesses (
    id            INTEGER PRIMARY KEY,
    variant_id    INTEGER NOT NULL REFERENCES variants(id) ON DELETE CASCADE,
    manuscript_id INTEGER NOT NULL REFERENCES manuscripts(id),
    reading       TEXT,   -- NULL means the MS is absent / lacuna at this location
    notes         TEXT,

    UNIQUE(variant_id, manuscript_id)
);

-- ---------------------------------------------------------------------------
-- Translation output — one row per (primary manuscript × verse)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS translations (
    id                    INTEGER PRIMARY KEY,
    primary_manuscript_id INTEGER NOT NULL REFERENCES manuscripts(id),
    book                  TEXT    NOT NULL,
    chapter               INTEGER NOT NULL,
    verse                 INTEGER NOT NULL,
    translation           TEXT,
    control_text          TEXT,   -- WEB verse stored at import time
    similarity_score      REAL,
    verification_status   TEXT    NOT NULL DEFAULT 'pending',
                                  -- 'pending'|'auto_verified'|'flagged'|'approved'
    needs_manual_review   INTEGER NOT NULL DEFAULT 0,
    review_notes          TEXT,   -- JSON from LLM judge
    created_at            TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at            TEXT    NOT NULL DEFAULT (datetime('now')),

    UNIQUE(primary_manuscript_id, book, chapter, verse),
    CHECK(verification_status IN ('pending','auto_verified','flagged','approved')),
    CHECK(needs_manual_review IN (0, 1))
);

CREATE TRIGGER IF NOT EXISTS translations_updated_at
    AFTER UPDATE ON translations
    FOR EACH ROW
    BEGIN
        UPDATE translations SET updated_at = datetime('now') WHERE id = OLD.id;
    END;

-- ---------------------------------------------------------------------------
-- Lemma consistency glossary
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS lemma_glossary (
    id              INTEGER PRIMARY KEY,
    lemma           TEXT    NOT NULL,
    source_lang     TEXT    NOT NULL,  -- 'hebrew' | 'greek' | 'aramaic'
    strongs_number  TEXT,              -- e.g. 'H7225' or 'G3056'
    preferred_gloss TEXT    NOT NULL,
    alt_glosses     TEXT,              -- JSON array of strings
    notes           TEXT,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT    NOT NULL DEFAULT (datetime('now')),

    UNIQUE(lemma, source_lang)
);

CREATE TRIGGER IF NOT EXISTS lemma_glossary_updated_at
    AFTER UPDATE ON lemma_glossary
    FOR EACH ROW
    BEGIN
        UPDATE lemma_glossary SET updated_at = datetime('now') WHERE id = OLD.id;
    END;

-- ---------------------------------------------------------------------------
-- Strong's number translation history
-- Tracks every English rendering produced for each Strong's number,
-- building a usage baseline for cross-corpus consistency enforcement.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS strongs_translation_log (
    id                INTEGER PRIMARY KEY,
    strongs_number    TEXT    NOT NULL,  -- e.g. 'H7225' or 'G3056'
    english_rendering TEXT    NOT NULL,
    ref               TEXT    NOT NULL,  -- e.g. 'GEN 1:1'
    translation_id    INTEGER REFERENCES translations(id) ON DELETE SET NULL,
    created_at        TEXT    NOT NULL DEFAULT (datetime('now')),

    UNIQUE(strongs_number, ref)
);

-- ---------------------------------------------------------------------------
-- Cross-reference catalog
-- Stores OT↔NT quotations, allusions, and echoes.
-- Populated initially from Treasury of Scripture Knowledge (TSK, public domain).
-- Augmented by computed similarity results (RAG phase).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS cross_references (
    id           INTEGER PRIMARY KEY,
    from_book    TEXT    NOT NULL,
    from_chapter INTEGER NOT NULL,
    from_verse   INTEGER NOT NULL,
    to_book      TEXT    NOT NULL,
    to_chapter   INTEGER NOT NULL,
    to_verse     INTEGER NOT NULL,
    ref_type     TEXT    NOT NULL DEFAULT 'allusion',
                          -- 'quotation' | 'allusion' | 'echo' | 'thematic'
    source       TEXT,    -- 'TSK' | 'NA28-apparatus' | 'computed' | 'manual'
    similarity   REAL,    -- cosine similarity score when source='computed'
    notes        TEXT,
    created_at   TEXT    NOT NULL DEFAULT (datetime('now')),

    UNIQUE(from_book, from_chapter, from_verse, to_book, to_chapter, to_verse, source),
    CHECK(ref_type IN ('quotation','allusion','echo','thematic'))
);

-- ---------------------------------------------------------------------------
-- Verse embeddings — for RAG-based cross-corpus allusion detection
-- Embedding is a float32 little-endian byte array produced by the
-- sentence-transformers model named in the 'model' column.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS verse_embeddings (
    id              INTEGER PRIMARY KEY,
    witness_text_id INTEGER NOT NULL REFERENCES witness_texts(id) ON DELETE CASCADE,
    model           TEXT    NOT NULL,  -- e.g. 'sentence-transformers/all-MiniLM-L6-v2'
    embedding       BLOB    NOT NULL,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),

    UNIQUE(witness_text_id, model)
);

-- ---------------------------------------------------------------------------
-- Indexes
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_witness_texts_ref      ON witness_texts(book, chapter, verse);
CREATE INDEX IF NOT EXISTS idx_witness_texts_ms       ON witness_texts(manuscript_id);
CREATE INDEX IF NOT EXISTS idx_variants_ref           ON variants(book, chapter, verse);
CREATE INDEX IF NOT EXISTS idx_translations_ref       ON translations(book, chapter, verse);
CREATE INDEX IF NOT EXISTS idx_translations_status    ON translations(verification_status);
CREATE INDEX IF NOT EXISTS idx_translations_review    ON translations(needs_manual_review);
CREATE INDEX IF NOT EXISTS idx_translations_ms        ON translations(primary_manuscript_id);
CREATE INDEX IF NOT EXISTS idx_lemma_glossary_lang    ON lemma_glossary(source_lang);
CREATE INDEX IF NOT EXISTS idx_lemma_glossary_strongs ON lemma_glossary(strongs_number);
CREATE INDEX IF NOT EXISTS idx_strongs_log_number     ON strongs_translation_log(strongs_number);
CREATE INDEX IF NOT EXISTS idx_strongs_log_ref        ON strongs_translation_log(ref);
CREATE INDEX IF NOT EXISTS idx_cross_refs_from        ON cross_references(from_book, from_chapter, from_verse);
CREATE INDEX IF NOT EXISTS idx_cross_refs_to          ON cross_references(to_book, to_chapter, to_verse);
CREATE INDEX IF NOT EXISTS idx_verse_embeddings_wt    ON verse_embeddings(witness_text_id);

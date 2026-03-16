# Exegete — Architecture & Roadmap

## Overview

Exegete is an automated pipeline for generating a scholarly English translation of the
Bible from original-language morphological datasets. It is designed around a single
guiding principle: **every translation decision must be traceable back to a primary
source manuscript, evaluated against a known control text, and reproducibly stored.**

The system is local-first, LLM-agnostic, and built to scale from a 150-verse calibration
corpus (Genesis 1–6) to the full biblical canon across multiple manuscript traditions.

---

## Repository Layout

```
exegete/
├── schema.sql                   # Authoritative database schema
├── init_db.py                   # DB initializer (idempotent)
├── run.py                       # Main pipeline entry point
├── review.py                    # Interactive human review CLI
│
├── pipeline/                    # Core processing modules
│   ├── db.py                    # All database helpers
│   ├── translate.py             # Prompt builder + Ollama API call (single-turn)
│   ├── verify.py                # Tier 1 cosine similarity (sentence-transformers)
│   └── judge.py                 # Tier 2 LLM-as-a-judge (Ollama / OpenAI-compat API)
│
├── prompts/
│   ├── translate_verse.txt      # Translation prompt template
│   └── judge_verse.txt          # Judge prompt template
│
├── scripts/
│   ├── seed_manuscripts.py      # Seeds the manuscript catalog (28 sources)
│   ├── import_macula_hebrew.py  # Imports MACULA Hebrew TSV → witness_texts
│   ├── import_macula_greek.py   # Imports MACULA Greek TSV → witness_texts
│   ├── import_tsv_generic.py    # Generic importer for any normalized TSV
│   ├── import_control_text.py   # Imports WEB control text → translations
│   └── detect_variants.py       # Compares witnesses → variants table
│
├── tests/
│   ├── fixtures/verse_pairs.json
│   ├── test_db.py
│   ├── test_judge.py
│   ├── test_variants.py
│   └── test_verify.py
│
├── data/                        # Git-ignored; populated by import scripts
│   ├── macula-hebrew/           # git clone Clear-Bible/macula-hebrew
│   ├── macula-greek/            # git clone Clear-Bible/macula-greek
│   └── web/web.tsv              # WEB control text (public domain)
│
├── CLAUDE.md                    # Project directives and translation philosophy
├── SOURCES.md                   # Acquisition guide for all manuscript datasets
└── ARCHITECTURE.md              # This file
```

---

## Database Schema

The database is SQLite with WAL mode and foreign keys enforced. There are six tables.

### `manuscripts`
The catalog of all source editions. Seeded once by `seed_manuscripts.py`. Each record
has a `siglum` (e.g., `MT-MACULA`, `DSS-1QIsa-a`, `LXX-TISCH`) that is the primary key
for all downstream references.

### `witness_texts`
One row per manuscript per verse. This is the **source data layer** — the raw
original-language text and word-level morphology for every loaded manuscript. Multiple
witnesses can exist for the same reference (book/chapter/verse).

### `variants`
Locations where witnesses diverge. Populated by `detect_variants.py`. Each variant has
a type (`addition`, `omission`, `substitution`, `transposition`, `orthographic`) and a
human-readable description.

### `variant_witnesses`
Each manuscript's specific reading at a variant location. Linked to `variants` and
`manuscripts`. A `NULL` reading means the manuscript is absent (lacuna) at that location.

### `translations`
The **output layer**. One row per primary manuscript per verse. Holds the AI-generated
English translation, the WEB control text, the Tier 1 similarity score, verification
status, and any judge output. Status transitions:

```
pending → auto_verified   (Tier 1 passes: similarity ≥ threshold)
pending → flagged         (Tier 1 fails → Tier 2 judge runs)
flagged → approved        (human reviewer accepts or edits)
```

### `lemma_glossary`
Tracks the preferred English rendering per lemma per language. Seeded automatically
from source dataset glosses (MACULA's `gloss` field) during import. The translation
prompt receives the full glossary so the LLM renders the same lemma consistently
across the corpus.

### Entity Relationships

```
manuscripts
    │
    ├──< witness_texts (manuscript_id)        one MS → many verse texts
    │
    ├──< translations (primary_manuscript_id) one MS → many output rows
    │
    └──< variant_witnesses (manuscript_id)    one MS → many variant readings

variants
    └──< variant_witnesses (variant_id)       one variant → one reading per MS
```

---

## Data Flow

### Setup (run once)

```
seed_manuscripts.py
    └─ writes 28 rows to manuscripts

import_macula_hebrew.py
    └─ reads data/macula-hebrew/WLC/tsv/Gen.tsv
    └─ writes rows to witness_texts (MT-MACULA)
    └─ seeds lemma_glossary from MACULA gloss field

import_control_text.py
    └─ reads data/web/web.tsv
    └─ writes/upserts translations rows with control_text set

detect_variants.py
    └─ reads all witness_texts for each reference
    └─ normalizes (strips niqqud / Greek diacritics)
    └─ writes divergences to variants + variant_witnesses
```

### Per-run (run.py)

```
for each pending translation row:
    │
    ├── get_witness_text(primary_manuscript_id, book, chapter, verse)
    │       → primary_witness (source_text + morphology_json)
    │
    ├── get_witnesses_for_verse(book, chapter, verse)
    │       → all other loaded witnesses (for prompt context)
    │
    ├── get_variants_for_verse(book, chapter, verse)
    │       → detected textual variants (for prompt context)
    │
    ├── build_translate_prompt(...)
    │       → fills prompts/translate_verse.txt template with:
    │           - primary source text + morphology
    │           - all other witnesses
    │           - variant apparatus
    │           - lemma glossary
    │
    ├── translate_verse(...)  [Ollama OpenAI-compat API, same pattern as judge]
    │       → POST /v1/chat/completions, temperature=0.2
    │       → returns English translation string
    │
    ├── [Tier 1] tier1_check(translation, control_text)
    │       → sentence-transformers all-MiniLM-L6-v2
    │       → cosine similarity
    │       ├── score ≥ 0.85  →  set_auto_verified()
    │       └── score < 0.85  →  Tier 2
    │
    └── [Tier 2] judge_verse(morphology, translation, control, score)
            → Ollama OpenAI-compat API
            → JSON: {requires_human_review, evaluation_reason, deviation_type}
            ├── requires_human_review=false  →  set_flagged(needs_manual_review=0)
            └── requires_human_review=true   →  set_flagged(needs_manual_review=1)
```

### Review (review.py)

```
query translations WHERE needs_manual_review = 1
for each row:
    display: reference, all witnesses, variants, AI translation, control text, judge notes
    prompt:  [a]ccept / [r]eject / [e]dit / [s]kip / [q]uit
    on accept/edit → set_approved()
```

---

## Key Design Decisions

### Why SQLite?
The corpus is bounded (31,102 verses in the full Protestant canon × N manuscripts).
Even with 10 source manuscripts fully imported, `witness_texts` stays well under 1M
rows. SQLite with WAL mode handles this without ceremony and produces a single
portable file that can be inspected with any SQL tool.

### Why one translation per primary manuscript per verse?
A translation is grounded in a specific textual tradition. Linking `translations` to
`primary_manuscript_id` preserves that traceability: you always know which witness
was the basis of the English rendering. A Genesis 1:1 translated from MT-MACULA is a
different artifact from one translated from LXX-CATSS, and both should be stored and
compared independently.

### Why `detect_variants.py` instead of importing a pre-existing apparatus?
Critical apparatus data (BHS/BHQ apparatus, Göttingen LXX critical notes) is copyrighted
and not machine-readable in bulk. The computed variant detection gives a practical,
automated starting point. Manual curation by a text critic should follow for any variant
that influences translation decisions; the `variant_witnesses.notes` field is the place
for those annotations.

### Why `all-MiniLM-L6-v2` for embeddings?
It runs fully locally (no API call), is fast (< 50ms per embedding on CPU), and
produces good semantic similarity for English prose. It is not the most powerful model,
but the Tier 1 check is a *tripwire*, not a judgment — its job is to catch obvious
failures quickly and route the hard cases to Tier 2. The 0.85 threshold is a starting
point that must be calibrated against a hand-checked sample before the full run.

### Why call Ollama directly rather than through a framework?
The translation task is a single-turn completion: prompt in, translation out. There is
no tool use, no multi-step reasoning, no file editing — nothing that warrants an agentic
framework. Calling the Ollama OpenAI-compatible API directly via the `openai` Python
client (the same pattern already used by the judge) is simpler, faster, has no
subprocess overhead, and has no stdin/TTY quirks. The model is swappable via the
`TRANSLATE_MODEL` env var without touching code.

### Why a separate Tier 2 judge instead of just human review?
Genesis 1–6 is ~150 verses. At a calibrated 0.85 threshold, perhaps 20–40 will
fall below it. Many of those will be legitimate translation choices (variant word order,
different but valid rendering of an aspectually ambiguous verb). The judge filters those
out, routing only genuine hallucinations and meaning losses to the human reviewer. This
keeps the human review queue to a manageable size as the corpus scales.

---

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `DB_PATH` | `exegete.db` | SQLite database file path |
| `PRIMARY_MANUSCRIPT` | `MT-MACULA` | Default primary source for run.py / review.py |
| `SIMILARITY_THRESHOLD` | `0.85` | Tier 1 cosine similarity cutoff |
| `EMBED_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Embedding model |
| `JUDGE_MODEL` | `llama3` | Ollama model for Tier 2 judge |
| `JUDGE_API_BASE` | `http://localhost:11434/v1` | Ollama API base URL |
| `JUDGE_API_KEY` | `ollama` | API key (Ollama ignores this; used for OpenAI-compat) |
| `TRANSLATE_MODEL` | `llama3` | Ollama model for translation |
| `TRANSLATE_API_BASE` | `http://localhost:11434/v1` | Ollama API base URL for translation |
| `TRANSLATE_API_KEY` | `ollama` | API key (Ollama ignores this) |

---

## Manuscript Traditions Supported

The `manuscripts` table is seeded with 28 entries across six traditions. See
`SOURCES.md` for acquisition details on each.

| Tradition | Key Sources | Language | Status |
|---|---|---|---|
| **MT** | MACULA Hebrew (MIT), BHSA (ETCBC), WLC/UXLC | Hebrew | Importable now |
| **DSS** | 1QIsa-a, 4QGen-a, 4QExod-a, 11QPs-a, others | Hebrew/Aramaic | Generic TSV importer ready; data requires manual acquisition |
| **LXX** | CATSS (Rahlfs), Tischendorf, Codex Vaticanus, Codex Sinaiticus | Greek | Generic TSV importer ready; CATSS license review required |
| **SP** | Samaritan Pentateuch | Hebrew | Generic TSV importer ready; no structured digital edition |
| **NT Greek** | MACULA Greek, SBLGNT, Nestle 1904, Byzantine Majority | Greek | Importable now |
| **Syriac** | Peshitta OT + NT (ETCBC Text-Fabric) | Syriac | Importer not yet written |
| **Latin** | Vulgate | Latin | Importer not yet written |

---

## Container Setup

The project is fully containerised. `compose.yaml` defines one service:

| Service | Image | Purpose |
|---|---|---|
| `pipeline` | built from `Dockerfile` | Python app + pre-baked embedding model |

Translation and judge calls go to a **remote Ollama instance** over the local network.
The `all-MiniLM-L6-v2` embedding model runs locally inside the container (CPU, ~90 MB).

### First-time setup

```bash
# 1. Configure your remote Ollama host
cp .env.example .env
$EDITOR .env          # set OLLAMA_HOST to your Ollama box's IP or hostname

# 2. Ensure the models are pulled on the remote Ollama box
ssh your-ollama-box "ollama pull llama3"

# 3. Build the pipeline image
#    Layers are ordered so sentence-transformers + model bake are cached;
#    subsequent rebuilds after code changes complete in seconds.
docker compose build

# 4. Initialise the database and seed the manuscript catalog
docker compose run pipeline python init_db.py
docker compose run pipeline python scripts/seed_manuscripts.py
```

### Daily use

```bash
# Run the pipeline (dry-run first)
docker compose run pipeline python run.py --book GEN --dry-run
docker compose run pipeline python run.py --book GEN

# Interactive review (needs a TTY)
docker compose run -it pipeline python review.py --book GEN

# Run tests
docker compose run pipeline python -m pytest tests/ -v

# Detect variants after importing new witnesses
docker compose run pipeline python scripts/detect_variants.py --book GEN
```

### Volumes

| Volume | Contents | Notes |
|---|---|---|
| `ollama-models` | Ollama model weights | Persisted across rebuilds |
| `db` | `exegete.db` | Persisted across rebuilds; mounted at `/app/db/` |
| `./data` (bind) | Manuscript source files | Host-managed; see `SOURCES.md` |

### Environment overrides

Pass overrides via `docker compose run -e VAR=value` or a `.env` file in the project root:

```bash
# Use a different model
TRANSLATE_MODEL=mistral docker compose run pipeline python run.py --book GEN

# Lower the similarity threshold for calibration
SIMILARITY_THRESHOLD=0.75 docker compose run pipeline python run.py --book GEN --limit 20
```

---

## Testing

```bash
# In container (recommended — matches CI environment)
docker compose run pipeline python -m pytest tests/ -v
docker compose run pipeline python -m pytest tests/ --cov=pipeline --cov-report=term-missing

# On host (requires local Python env with requirements.txt installed)
python -m pytest tests/ -v
```

**Test coverage scope:**
- `test_db.py` — all database helpers including the full translation lifecycle
- `test_judge.py` — JSON parsing, validation, and mocked LLM call
- `test_variants.py` — normalization, variant classification, detection integration
- `test_verify.py` — cosine similarity math and Tier 1 threshold logic

No test makes a live LLM call. All external calls are mocked.

**Invariant:** `pytest tests/` must pass after every change before committing.

---

## Roadmap

### Phase 1 — Genesis 1–6 (current)
**Goal:** Prove the pipeline end-to-end; calibrate Tier 1 threshold; produce ~150
reviewed verses as the first output artifact.

| Step | Command | Status |
|---|---|---|
| Initialize DB | `python init_db.py` | Done |
| Seed manuscript catalog | `python scripts/seed_manuscripts.py` | Done |
| Import MT source | `python scripts/import_macula_hebrew.py` | Ready (needs data clone) |
| Import WEB control text | `python scripts/import_control_text.py` | Ready (needs data file) |
| Detect variants | `python scripts/detect_variants.py --book GEN` | Ready |
| Dry-run translation | `python run.py --limit 5 --dry-run` | Ready |
| Calibrate threshold | Translate Gen 1:1–1:20; sweep thresholds 0.70–0.90 | Pending |
| Full Genesis 1–6 run | `python run.py --book GEN` | Pending |
| Human review | `python review.py --book GEN` | Pending |
| Done signal | `SELECT verification_status, COUNT(*) FROM translations GROUP BY 1` → 0 pending | Pending |

**Exit criteria:** 0 `pending` rows in Genesis 1–6; spot-check of 10 `auto_verified`
+ 5 `flagged` verses confirms translation quality.

---

### Phase 2 — Full Torah (Genesis–Deuteronomy)
**Goals:**
- Scale MT translation to the first five books (~5,850 verses).
- Import the Samaritan Pentateuch as a cross-tradition witness.
- Import DSS fragments relevant to the Torah (4QGen, 4QExod, 4QDeut, etc.).
- Validate variant detection at scale; manually curate the most theologically
  significant variants (textual criticism pass).
- Refine the lemma glossary based on Phase 1 observations.

**New work required:**
- `scripts/import_sp.py` — Samaritan Pentateuch importer (once a structured source
  is identified; see `SOURCES.md`).
- DSS fragment normalization for Pentateuch scrolls.
- Threshold re-calibration on narrative prose vs. legal text (Leviticus/Numbers may
  exhibit higher divergence from the WEB control text due to technical vocabulary).
- Glossary review pass: flag any lemma rendered inconsistently across Phase 1 output.

---

### Phase 3 — Prophets and Writings (OT)
**Goals:**
- Complete the Hebrew Bible (~23,100 verses total OT).
- Load Isaiah witnesses: MT-MACULA + DSS-1QIsa-a (the most significant single DSS
  biblical manuscript). Isaiah is the highest-value DSS target.
- Load Psalms witnesses: MT-MACULA + DSS-11QPs-a (which diverges significantly in
  ordering and content from MT).
- Load LXX witnesses for books where the LXX reflects a meaningfully different Vorlage
  (Jeremiah is ~15% shorter in LXX; Ezekiel has notable variants).

**New work required:**
- LXX importer (resolve licensing on CATSS or use Tischendorf 1887 as public-domain
  baseline).
- Cross-language variant detection logic (Hebrew MT vs. Greek LXX) — currently skipped
  because direct string comparison is meaningless across languages. This requires a
  semantic/semantic-alignment approach or a human-curated apparatus.
- Significantly expanded lemma glossary (Prophets and Wisdom literature introduce
  vocabulary not present in the Torah).

---

### Phase 4 — New Testament
**Goals:**
- Translate all 27 NT books from MACULA Greek (~7,900 verses).
- Load secondary Greek witnesses: SBLGNT, Nestle 1904, Byzantine Majority Text.
- Cross-tradition comparison: Alexandrian (SBLGNT/NA28) vs. Byzantine (GNT-BYZ)
  variant detection will surface the most significant textual critical debates in NT
  scholarship (e.g., Mark 16:9–20, John 7:53–8:11, 1 John 5:7–8).

**New work required:**
- `run.py` language detection: switch embedding model and glossary lookup to `greek`
  when the primary manuscript language is Greek.
- Byzantine Majority Text importer (`scripts/import_byzantine.py`) — CSV format,
  public domain, straightforward.
- Adjust the WEB control text imports to cover NT books.
- Recalibrate Tier 1 threshold on Greek prose (the semantic distance between
  Alexandrian and Byzantine readings may shift the optimal threshold).

---

### Phase 5 — Apparatus and Scholarly Output
**Goals:**
- Produce a complete Bible translation with a machine-generated critical apparatus.
- Export formats: plain text, USFM (for integration with Paratext/publishing tools),
  HTML with inline footnotes, SQLite (the existing DB).
- The apparatus should document, for each verse: the primary source used, any
  significant variants loaded, the similarity score, and whether human review occurred.

**New work required:**
- `export.py` — USFM and plain-text exporters.
- Apparatus rendering: for verses with `variant_witnesses` records, generate a
  footnote string in the export.
- Decide on a citation and attribution format that satisfies all source licenses.

---

### Phase 6 — Continuous Improvement
**Goals:**
- Re-translation pass for low-confidence verses (those that barely passed Tier 1
  near the threshold boundary).
- Systematic glossary review: for each lemma with >10 occurrences, verify that the
  preferred gloss is consistent with scholarly consensus and contextually justified.
- Peer review integration: expose the DB as a read API so external reviewers can
  comment on translations without needing local setup.
- Investigate replacing `all-MiniLM-L6-v2` with a model fine-tuned on biblical
  English for better Tier 1 precision.

---

## Known Limitations and Open Questions

**1. Cross-language variant detection is unsolved.**
`detect_variants.py` currently skips comparisons between witnesses in different languages
(Hebrew MT vs. Greek LXX). A proper solution requires either a human-curated apparatus
or a semantic alignment model trained on biblical text. This is Phase 3 work.

**2. The 0.85 threshold is uncalibrated.**
It was chosen as a reasonable starting point. The calibration plan (CLAUDE.md §10)
must be executed against 20 manually verified Genesis verses before the full Phase 1
run. The threshold may need to be lower for poetry/Psalms and higher for narrative prose.

**3. Ollama must be running before the pipeline starts.**
Both the translator and the judge call `http://localhost:11434/v1`. If Ollama is not
running, both will fail immediately with a connection error. The pipeline does not
retry or wait for Ollama to start. Run `ollama serve` (or the container equivalent)
before invoking `run.py`.

**4. DSS coverage is limited by data availability.**
No freely licensed, bulk machine-readable DSS transcription corpus exists. The pipeline
is designed to ingest normalized TSV files, but creating those files requires either
manually normalizing scholarly transcriptions or negotiating data access with the
relevant institutions (IAAAH / Leon Levy DSS Digital Library).

**5. LXX licensing.**
The CATSS Rahlfs LXX (the only morphologically tagged LXX available at scale) has
restrictive licensing. The Tischendorf 1887 LXX is definitively public domain but
untagged. Phase 3 work will need to resolve which LXX source to commit to.

**6. The judge model influences translation outcomes.**
If the Tier 2 judge model has theological priors (common in models trained on internet
text), it may systematically accept certain translation choices and reject others for
non-linguistic reasons. Judge outputs should be audited for systematic bias as the
corpus grows.

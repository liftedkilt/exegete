# Custom Translation Project: Core Directives

## 1. Project Overview
This project entails building an automated pipeline to generate a fresh, highly accurate
English translation of the Bible from original Greek and Hebrew morphological datasets.
The primary objective is to produce a scholarly, transparent translation derived strictly
from the linguistic data of the source manuscripts.

---

## 2. Translation Philosophy & Rules
- **Linguistic Fidelity:** Prioritize the grammatical, syntactical, and historical realities
  of the original languages. Evaluate words based on their immediate literary context rather
  than defaulting to traditional ecclesiastical vocabulary.
- **Optimal Equivalence:** Strive for a rigorous balance between formal equivalence
  (word-for-word accuracy) and dynamic equivalence (thought-for-thought readability). The
  English syntax must flow naturally without sacrificing the precision of the underlying
  morphology.
- **Contextual Consistency:** Maintain a consistent English rendering for underlying lemmas,
  deviating only when the immediate grammatical or historical context explicitly demands a
  different linguistic choice.

---

## 3. Source Datasets (Decided)

### Hebrew Old Testament
- **Dataset:** [MACULA Hebrew Linguistic Datasets](https://github.com/Clear-Bible/macula-hebrew)
- **License:** MIT
- **Format:** TSV files, one row per word token
- **Key fields:** `xml:id`, `ref`, `class`, `lemma`, `morph`, `text`, `gloss`, `English`
- **Local path:** `data/macula-hebrew/` (clone the repo there)

### Greek New Testament
- **Dataset:** [MACULA Greek](https://github.com/Clear-Bible/macula-greek)
- **License:** MIT
- **Format:** TSV files, same schema as MACULA Hebrew
- **Local path:** `data/macula-greek/` (clone the repo there — Phase 2 only)

### Setup Commands
```bash
git clone https://github.com/Clear-Bible/macula-hebrew data/macula-hebrew
# Phase 2 only:
git clone https://github.com/Clear-Bible/macula-greek data/macula-greek
```

---

## 4. Control Text

- **Text:** World English Bible (WEB)
- **License:** Public domain — no restrictions
- **Format:** Plain-text, downloaded per-verse from a local USFM export or the
  `scripts/fetch_web.py` helper which reads a local WEB TSV.
- **Local path:** `data/web/web.tsv` — columns: `book`, `chapter`, `verse`, `text`
- The control text is loaded into `verses.control_text` at **import time**, not at
  verification time, keeping verification deterministic and fully offline.

---

## 5. System Architecture & Tooling

- **Translation Engine:** Single-turn completion calls to Ollama via its OpenAI-compatible
  API (`http://localhost:11434/v1`). Default model: `llama3` (configurable via
  `TRANSLATE_MODEL` env var). No agentic framework — the task is prompt-in,
  translation-out. Prompt template: `prompts/translate_verse.txt`.
- **Orchestration (Claude Code):** `claude` writes orchestration scripts, manages the SQLite
  schema, and builds the verification pipeline.
- **Embedding Model:** `sentence-transformers/all-MiniLM-L6-v2` — runs fully local via the
  `sentence-transformers` Python library.
- **Judge Model:** Local LLM via Ollama OpenAI-compatible API at `http://localhost:11434/v1`.
  Default model: `llama3` (configurable via `JUDGE_MODEL` env var).

---

## 6. Database Schema

See `schema.sql` for the authoritative schema. Key tables:
- `verses` — one row per verse; holds source, translation, control text, and verification state.
- `lemma_glossary` — tracks the preferred English rendering per Hebrew/Greek lemma, enforcing
  the Contextual Consistency rule across the full corpus.

### Verification Status Enum
`pending` → `auto_verified` (Tier 1 pass) or `flagged` → `approved` (human review pass)

---

## 7. The Verification & Flagging Pipeline

Every AI-generated verse must pass through the verification script before being finalized.

### Tier 1: Semantic Embedding Tripwire
- Embed both the AI-translated verse and the control text using `all-MiniLM-L6-v2`.
- Compute cosine similarity.
- `similarity >= SIMILARITY_THRESHOLD` → mark `auto_verified`.
- `similarity < SIMILARITY_THRESHOLD` → trigger Tier 2.
- **Default threshold: 0.85** — must be calibrated against a hand-checked sample before the
  full Genesis 1-6 run (see §10).

### Tier 2: LLM-as-a-Judge
- Prompt template: `prompts/judge_verse.txt`
- Inputs: source morphology JSON, AI translation, control text, and deviation score.
- The Judge response **MUST** be valid JSON matching exactly:

```json
{
  "requires_human_review": true,
  "evaluation_reason": "<string>",
  "deviation_type": "legitimate_translation_choice | hallucination | meaning_loss | style_only"
}
```

- `requires_human_review: false` → mark `auto_verified`.
- `requires_human_review: true` → set `needs_manual_review = 1`, append JSON to `review_notes`.

---

## 8. Idempotency & Re-run Policy

- The orchestration script skips verses where `verification_status != 'pending'` by default.
- `--force-book GEN` re-translates all verses in a book, resetting status to `pending` first.
- `--force-range GEN 1 1 GEN 1 10` re-translates a specific range.
- Rows with `verification_status = 'approved'` are **never** overwritten without explicit
  `--override-approved` flag.

---

## 9. Human Review Workflow

Run `python review.py` to enter the interactive review CLI. It queries all
`needs_manual_review = 1` rows and for each presents:
1. Book / chapter / verse reference
2. Original Hebrew (interlinear)
3. AI translation
4. Control text (WEB)
5. Similarity score
6. Judge reasoning

Reviewer choices: `[a]ccept` / `[r]eject` / `[e]dit` / `[s]kip`

---

## 10. Calibration Plan

Before the full Genesis 1-6 run:
1. Translate Genesis 1:1–1:20 (20 verses) manually as ground truth.
2. Run Tier 1 against that sample at thresholds 0.70, 0.75, 0.80, 0.85, 0.90.
3. Record false-positive (bad translation passes) and false-negative (good translation
   flagged) rates at each threshold.
4. Set `SIMILARITY_THRESHOLD` to the value that minimizes false positives while keeping
   false negatives < 10%.

---

## 11. Phase 1 Scope

- **Target:** Genesis 1–6 (~150 verses, Hebrew)
- **Goal:** Validate schema, calibrate threshold, produce first 150 reviewed verses.
- **Test coverage required:** `pytest tests/` must pass after every step.
- **Done signal:**
  ```sql
  SELECT verification_status, COUNT(*) FROM verses GROUP BY verification_status;
  -- Must show 0 'pending' rows.
  ```
- **Spot-check:** 10 `auto_verified` + 5 `flagged` verses reviewed for translation quality.

---

## 12. Testing Strategy

- Unit tests in `tests/` using `pytest` + `pytest-cov`.
- Fixture: `tests/fixtures/verse_pairs.json` — 5 pre-computed pairs (known similar, known
  divergent) for Tier 1 without hitting an LLM.
- Mock judge response for DB write logic tests.
- No live LLM calls in unit tests — use `unittest.mock`.

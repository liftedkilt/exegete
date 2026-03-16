# Manuscript Sources

This document catalogues every source dataset known to this project, their
acquisition procedure, format details, and import commands.

---

## Tier 1: Ready to Import (open license + structured format)

### MT-MACULA — MACULA Hebrew Linguistic Datasets
| Field | Value |
|---|---|
| Siglum | `MT-MACULA` |
| License | MIT |
| Format | TSV (word-level) |
| Coverage | Complete Hebrew Bible |
| Repo | https://github.com/Clear-Bible/macula-hebrew |

**Acquire:**
```bash
git clone https://github.com/Clear-Bible/macula-hebrew data/macula-hebrew
```

**TSV columns:** `xml:id  ref  class  text  after  gloss  gloss2  morph  lemma  strong  lang`

**Import:**
```bash
python scripts/import_macula_hebrew.py --books GEN --max-chapter 6
```

---

### GNT-MACULA — MACULA Greek Linguistic Datasets
| Field | Value |
|---|---|
| Siglum | `GNT-MACULA` |
| License | CC BY 4.0 |
| Format | TSV (word-level, same schema as MACULA Hebrew) |
| Coverage | Complete Greek New Testament |
| Repo | https://github.com/Clear-Bible/macula-greek |

**Acquire:**
```bash
git clone https://github.com/Clear-Bible/macula-greek data/macula-greek
```

**Import:**
```bash
python scripts/import_macula_greek.py --all-nt
```

---

### GNT-BYZ — Robinson-Pierpont Byzantine Majority Text (2018)
| Field | Value |
|---|---|
| Siglum | `GNT-BYZ` |
| License | Public Domain |
| Format | CSV (`csv-unicode/` folder) |
| Coverage | Complete Greek NT |
| Repo | https://github.com/byztxt/byzantine-majority-text |

**Acquire:**
```bash
git clone https://github.com/byztxt/byzantine-majority-text data/byzantine-majority-text
```

**Import:** Convert `csv-unicode/*.csv` to the generic TSV format (columns: book chapter verse text),
then:
```bash
python scripts/import_tsv_generic.py --manuscript GNT-BYZ --tsv data/byzantine-majority-text/gen.tsv
```

---

### GNT-N1904 — Nestle 1904 Greek New Testament
| Field | Value |
|---|---|
| Siglum | `GNT-N1904` |
| License | Public Domain |
| Format | CSV, XML, Python API |
| Coverage | Complete Greek NT |
| Repo | https://github.com/biblicalhumanities/Nestle1904 |

**Acquire via pip:**
```bash
pip install py-nestle1904
```

**Acquire raw files:**
```bash
git clone https://github.com/biblicalhumanities/Nestle1904 data/nestle1904
```

**Import:** Write a normalizer for the CSV format, then use import_tsv_generic.py.

---

## Tier 2: Requires Format Conversion or Manual Acquisition

### LXX-CATSS — CATSS Septuagint (Morphologically Tagged)
| Field | Value |
|---|---|
| Siglum | `LXX-CATSS` |
| License | **Restrictive** — request from UPenn CCAT before bulk use |
| Format | Plain text (betacode/Unicode), Text-Fabric |
| Repo | http://ccat.sas.upenn.edu/rak/catss.html |
| TF conversion | https://github.com/codykingham/catss_lxx |

**Notes:** The morphologically tagged Rahlfs LXX from CATSS is the best open LXX with
tagging. Licensing requires contacting UPenn for bulk use. The Text-Fabric conversion
by codykingham makes it usable with `text-fabric` Python.

**After acquiring files, normalize to TSV and import:**
```bash
python scripts/import_tsv_generic.py --manuscript LXX-CATSS --tsv data/lxx/catss_gen.tsv
```

---

### LXX-TISCH — Tischendorf Septuagint (1887)
| Field | Value |
|---|---|
| Siglum | `LXX-TISCH` |
| License | Public Domain |
| Format | Scanned/digitized text; various plain-text conversions available |
| Source | https://archive.org/search?query=Tischendorf+Septuagint |

**Notes:** Public domain, but no canonical structured digital version exists. Several
digitization projects have produced plain text; quality varies. Normalize to TSV manually.

```bash
python scripts/import_tsv_generic.py --manuscript LXX-TISCH --tsv data/lxx/tischendorf_gen.tsv
```

---

### SP — Samaritan Pentateuch
| Field | Value |
|---|---|
| Siglum | `SP` |
| License | CC BY (Open Book Publishers parallel text) |
| Format | Parallel Hebrew/English text (PDF/ebook); no structured digital edition |
| Source | https://www.openbookpublishers.com/books/10.11647/obp.0415 |

**Notes:** Covers Pentateuch only. The OBP edition provides a parallel text that can
be normalized to TSV. Samaritan orthography differs from MT (uses Paleo-Hebrew script
in oldest MSS; later MSS use Samaritan Hebrew script).

```bash
python scripts/import_tsv_generic.py --manuscript SP --tsv data/sp/sp_gen.tsv
```

---

### MT-BHSA — ETCBC Biblia Hebraica Stuttgartensia Amstelodamensis
| Field | Value |
|---|---|
| Siglum | `MT-BHSA` |
| License | CC BY-NC 4.0 (non-commercial only) |
| Format | Text-Fabric |
| Repo | https://github.com/ETCBC/bhsa |

**Notes:** Richest morphological + syntactic dataset for the Hebrew Bible. Non-commercial
license. Requires Text-Fabric Python library.

**Acquire:**
```bash
pip install text-fabric
python -c "from tf.app import use; A = use('etcbc/bhsa', hoist=globals())"
```

**Import:** Write an ETCBC Text-Fabric → TSV exporter, then use import_tsv_generic.py.

---

### SYR-PESHITTA-OT / SYR-PESHITTA-NT — Peshitta (Syriac)
| Field | Value |
|---|---|
| Sigla | `SYR-PESHITTA-OT`, `SYR-PESHITTA-NT` |
| License | ETCBC Text-Fabric version: research use |
| Format | Text-Fabric |
| Repos | https://github.com/ETCBC/peshitta (OT), https://github.com/ETCBC/syrnt (NT) |

**Acquire:**
```bash
pip install text-fabric
python -c "from tf.app import use; use('etcbc/peshitta', hoist=globals())"
python -c "from tf.app import use; use('etcbc/syrnt', hoist=globals())"
```

---

## Tier 3: Image-Based or Heavily Restricted Access

### DSS — Dead Sea Scrolls (individual scrolls)

The DSS have no centralized machine-readable corpus with a permissive license. The
situation by scroll:

| Siglum | Scroll | Practical Access |
|---|---|---|
| `DSS-1QIsa-a` | Great Isaiah Scroll | Leon Levy images publicly accessible; multiple scholarly transcriptions exist (not freely redistributable in bulk) |
| `DSS-4QGen-a` | 4QGen-a (fragmentary) | Clarendon DJD volumes (print); transcriptions scattered |
| `DSS-4QExod-a` | 4QExod-a | DJD Vol. XII |
| `DSS-11QPs-a` | Great Psalms Scroll | Leon Levy images + Sander's 1965 edition |

**Recommended workflow:**
1. Use scholarly critical editions (DJD volumes) to transcribe relevant fragments.
2. Normalize to TSV (book, chapter, verse, text; use `is_lacuna=1` for gaps).
3. Import via:
```bash
python scripts/import_tsv_generic.py --manuscript DSS-1QIsa-a --tsv data/dss/1QIsa-a.tsv
```

**Phase 1 note:** Genesis 1-6 from 4QGen fragments mostly agrees with MT. The DSS
contribution to Genesis is minor compared to its importance for Isaiah and Psalms.

---

### MS-SINAITICUS — Codex Sinaiticus
| Field | Value |
|---|---|
| Siglum | `MS-SINAITICUS` |
| License | CC BY 4.0 (Codex Sinaiticus Project transcription) |
| Format | XML (TEI); downloadable from codexsinaiticus.org |
| Source | https://www.codexsinaiticus.org/en/manuscript.aspx |

**Notes:** Contains complete NT + most of LXX. The XML transcription is downloadable.
Write a TEI XML → TSV parser and import using import_tsv_generic.py.

---

### MS-VATICANUS — Codex Vaticanus
| Field | Value |
|---|---|
| Siglum | `MS-VATICANUS` |
| License | Vatican Library terms for images; text is public domain |
| Format | High-resolution images (digi.vatlib.it); transcription varies |
| Source | https://digi.vatlib.it/mss/Vat.gr.1209 |

**Notes:** Best pre-critical NT witness. No freely downloadable machine-readable
transcription with a clear license. Use NA28/SBLGNT as proxies for the Alexandrian text.

---

## Adding a New Source

1. Add an entry to `scripts/seed_manuscripts.py` → `MANUSCRIPTS` list
2. Run `python scripts/seed_manuscripts.py` to update the catalog
3. Acquire data and normalize to TSV (columns: `book chapter verse text [morphology_json]`)
4. Import:
   ```bash
   python scripts/import_tsv_generic.py --manuscript YOUR-SIGLUM --tsv your_data.tsv
   ```
5. Run variant detection:
   ```bash
   python scripts/detect_variants.py --book GEN
   ```
6. Run tests: `python -m pytest tests/`

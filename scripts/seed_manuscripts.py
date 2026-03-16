#!/usr/bin/env python3
"""
Seed the manuscripts table with all known source traditions.

This is idempotent — run it after any schema migration to ensure the catalog
is current. New entries are inserted; existing sigla are updated in place.

Usage:
    python scripts/seed_manuscripts.py [--db PATH]
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from init_db import init_db
from pipeline.db import get_conn

DEFAULT_DB = os.environ.get("DB_PATH", "exegete.db")

# fmt: off
MANUSCRIPTS: list[dict] = [

    # -----------------------------------------------------------------------
    # Masoretic Text (MT) traditions
    # -----------------------------------------------------------------------
    {
        "siglum":           "MT-WLC",
        "full_name":        "Westminster Leningrad Codex",
        "tradition":        "MT",
        "language":         "hebrew",
        "date_description": "Leningrad Codex, 1008/9 CE (oldest complete MT manuscript)",
        "provenance":       "Russian National Library, St. Petersburg",
        "license":          "CC BY-NC-ND 4.0 (Groves Center); UXLC version open",
        "source_url":       "https://tanach.us / https://grovescenter.org/file-downloads/",
        "notes":            "The base text for BHS and BHQ critical editions. "
                            "UXLC XML version (tanach.us) is the most machine-readable form. "
                            "MACULA Hebrew (MIT) is built on WLC.",
    },
    {
        "siglum":           "MT-MACULA",
        "full_name":        "MACULA Hebrew Linguistic Datasets (WLC base)",
        "tradition":        "MT",
        "language":         "hebrew",
        "date_description": "Based on Westminster Leningrad Codex (1008/9 CE)",
        "provenance":       "Clear Bible / GitHub",
        "license":          "MIT",
        "source_url":       "https://github.com/Clear-Bible/macula-hebrew",
        "notes":            "Word-level morphology, lemma, gloss, syntax trees. "
                            "PRIMARY IMPORT SOURCE for MT. "
                            "Clone to: data/macula-hebrew/",
    },
    {
        "siglum":           "MT-BHSA",
        "full_name":        "Biblia Hebraica Stuttgartensia Amstelodamensis (ETCBC)",
        "tradition":        "MT",
        "language":         "hebrew",
        "date_description": "Based on BHS / Leningrad Codex",
        "provenance":       "ETCBC, Amsterdam / GitHub",
        "license":          "CC BY-NC 4.0 (non-commercial)",
        "source_url":       "https://github.com/ETCBC/bhsa",
        "notes":            "Richest morphological + syntactic annotation. Requires "
                            "text-fabric Python library. Non-commercial only. "
                            "Import via: pip install text-fabric; tf etcbc/bhsa",
    },
    {
        "siglum":           "MT-ALEPPO",
        "full_name":        "Aleppo Codex",
        "tradition":        "MT",
        "language":         "hebrew",
        "date_description": "~10th c. CE (oldest surviving MS with Masoretic vocalization)",
        "provenance":       "Ben-Zvi Institute, Jerusalem",
        "license":          "Restricted (high-resolution images; digitized text varies)",
        "source_url":       "https://www.aleppocodex.org/",
        "notes":            "Missing portions (Deuteronomy, some other books). "
                            "The WLC is preferred for complete coverage.",
    },

    # -----------------------------------------------------------------------
    # Septuagint (LXX) traditions
    # -----------------------------------------------------------------------
    {
        "siglum":           "LXX-CATSS",
        "full_name":        "CATSS Septuagint (Rahlfs edition, morphologically tagged)",
        "tradition":        "LXX",
        "language":         "greek",
        "date_description": "Rahlfs critical edition 1935; morphological tagging 1980s-present",
        "provenance":       "University of Pennsylvania (CCAT/CATSS)",
        "license":          "Restrictive proprietary — research use requires permission from UPenn",
        "source_url":       "http://ccat.sas.upenn.edu/rak/catss.html",
        "notes":            "Most complete morphologically tagged LXX. "
                            "Text-Fabric conversion: github.com/codykingham/catss_lxx. "
                            "License restrictions mean automated bulk use requires clarification.",
    },
    {
        "siglum":           "LXX-TISCH",
        "full_name":        "Tischendorf Septuagint (1887)",
        "tradition":        "LXX",
        "language":         "greek",
        "date_description": "Published 1887; reflects eclectic 19th c. scholarship",
        "provenance":       "Public domain (published >140 years ago)",
        "license":          "Public Domain",
        "source_url":       "https://archive.org/search?query=Tischendorf+Septuagint",
        "notes":            "Older critical edition. Public domain in all jurisdictions. "
                            "Available in plain text from various digitization projects.",
    },
    {
        "siglum":           "LXX-RAHLFS",
        "full_name":        "Rahlfs Septuaginta (1935 / Rahlfs-Hanhart 2006)",
        "tradition":        "LXX",
        "language":         "greek",
        "date_description": "1935 (Rahlfs); revised 2006 (Rahlfs-Hanhart)",
        "provenance":       "Deutsche Bibelgesellschaft / Württemberg Bible Society",
        "license":          "Copyright held by DBG; 1935 text disputed in some jurisdictions",
        "source_url":       "https://www.academic-bible.com/en/online-bibles/septuagint-lxx/",
        "notes":            "The standard scholarly LXX. The 1935 text may be public domain "
                            "in some jurisdictions (>90 years). "
                            "Morphologically tagged version available via CATSS (see LXX-CATSS).",
    },
    {
        "siglum":           "LXX-VAT",
        "full_name":        "Codex Vaticanus (B) — LXX portions",
        "tradition":        "LXX",
        "language":         "greek",
        "date_description": "4th century CE",
        "provenance":       "Vatican Apostolic Library",
        "license":          "Digitized images: Vatican permission required; text: public domain",
        "source_url":       "https://digi.vatlib.it/mss/Vat.gr.1209",
        "notes":            "Best single LXX witness for OT. Missing some books/sections. "
                            "Used as base by Rahlfs for many books.",
    },
    {
        "siglum":           "LXX-SIN",
        "full_name":        "Codex Sinaiticus (א) — LXX portions",
        "tradition":        "LXX",
        "language":         "greek",
        "date_description": "4th century CE",
        "provenance":       "British Library, London (primary); fragments elsewhere",
        "license":          "Public domain (digitized by British Library et al.)",
        "source_url":       "https://www.codexsinaiticus.org/",
        "notes":            "Complete NT + most of OT (LXX). Transcription freely downloadable "
                            "from codexsinaiticus.org in XML format.",
    },

    # -----------------------------------------------------------------------
    # Dead Sea Scrolls (DSS) — biblical manuscripts
    # -----------------------------------------------------------------------
    {
        "siglum":           "DSS-1QIsa-a",
        "full_name":        "Great Isaiah Scroll (1QIsa^a)",
        "tradition":        "DSS",
        "language":         "hebrew",
        "date_description": "~125 BCE (Carbon-14 dated)",
        "provenance":       "Qumran Cave 1; Israel Museum (Shrine of the Book), Jerusalem",
        "license":          "Leon Levy Digital Library: images publicly accessible; "
                            "transcription licensing varies by source",
        "source_url":       "https://www.deadseascrolls.org.il/explore-the-archive/manuscript/1QIsa-a",
        "notes":            "Only ancient MS to survive nearly complete for any biblical book. "
                            "Differs from MT in ~2,600 places (mostly orthographic). "
                            "Multiple scholarly transcriptions exist; use a normalized TSV. "
                            "Import via: scripts/import_tsv_generic.py --manuscript DSS-1QIsa-a",
    },
    {
        "siglum":           "DSS-1QIsa-b",
        "full_name":        "Isaiah Scroll B (1QIsa^b)",
        "tradition":        "DSS",
        "language":         "hebrew",
        "date_description": "~50 BCE",
        "provenance":       "Qumran Cave 1; Israel Antiquities Authority",
        "license":          "Scholarly editions — varies; images via Leon Levy Library",
        "source_url":       "https://www.deadseascrolls.org.il/explore-the-archive/manuscript/1QIsa-b",
        "notes":            "Fragmentary (surviving portions align more closely with MT than 1QIsa-a).",
    },
    {
        "siglum":           "DSS-4QGen-a",
        "full_name":        "Genesis Scroll a (4QGen-a)",
        "tradition":        "DSS",
        "language":         "hebrew",
        "date_description": "~1st c. BCE",
        "provenance":       "Qumran Cave 4",
        "license":          "DJD (Discoveries in the Judaean Desert) volumes — Clarendon/Oxford",
        "source_url":       "https://www.deadseascrolls.org.il/",
        "notes":            "Fragmentary Genesis witness from Qumran. Multiple 4QGen fragments "
                            "(a through n) exist; coverage is incomplete. "
                            "Text largely agrees with MT for Genesis 1-6.",
    },
    {
        "siglum":           "DSS-4QExod-a",
        "full_name":        "Exodus Scroll a (4QExod-a)",
        "tradition":        "DSS",
        "language":         "hebrew",
        "date_description": "~250-150 BCE (among the oldest DSS biblical fragments)",
        "provenance":       "Qumran Cave 4",
        "license":          "DJD volumes — Clarendon/Oxford",
        "source_url":       "https://www.deadseascrolls.org.il/",
        "notes":            "Sometimes agrees with LXX against MT. Key textual witness for Exodus.",
    },
    {
        "siglum":           "DSS-4QDeut-n",
        "full_name":        "Deuteronomy Scroll n (4QDeut-n)",
        "tradition":        "DSS",
        "language":         "hebrew",
        "date_description": "~50 BCE",
        "provenance":       "Qumran Cave 4",
        "license":          "DJD volumes",
        "source_url":       "https://www.deadseascrolls.org.il/",
        "notes":            "A Deuteronomy manuscript with non-MT readings; important for text-critical work.",
    },
    {
        "siglum":           "DSS-11QPs-a",
        "full_name":        "Great Psalms Scroll (11QPs^a)",
        "tradition":        "DSS",
        "language":         "hebrew",
        "date_description": "~1st c. CE",
        "provenance":       "Qumran Cave 11",
        "license":          "DJD volumes / Leon Levy images publicly accessible",
        "source_url":       "https://www.deadseascrolls.org.il/explore-the-archive/manuscript/11QPs-a",
        "notes":            "Contains 41 canonical Psalms (some in different order than MT) plus "
                            "apocryphal compositions. Major divergence from MT in ordering.",
    },

    # -----------------------------------------------------------------------
    # Greek New Testament
    # -----------------------------------------------------------------------
    {
        "siglum":           "GNT-MACULA",
        "full_name":        "MACULA Greek Linguistic Datasets (Nestle 1904 base)",
        "tradition":        "NT-Greek",
        "language":         "greek",
        "date_description": "Based on Nestle 1904 text; morphology from SBLGNT/Clear Bible",
        "provenance":       "Clear Bible / GitHub",
        "license":          "CC BY 4.0",
        "source_url":       "https://github.com/Clear-Bible/macula-greek",
        "notes":            "PRIMARY IMPORT SOURCE for NT Greek. Same TSV schema as MACULA Hebrew. "
                            "Clone to: data/macula-greek/",
    },
    {
        "siglum":           "GNT-SBLGNT",
        "full_name":        "SBL Greek New Testament",
        "tradition":        "NT-Greek",
        "language":         "greek",
        "date_description": "Published 2010 (Holmes); eclectic critical text",
        "provenance":       "Society of Biblical Literature / Logos Bible Software",
        "license":          "CC BY 4.0",
        "source_url":       "https://github.com/LogosBible/SBLGNT",
        "notes":            "XML + plaintext formats. Includes apparatus. "
                            "TEI transcription: github.com/jjmccollum/sblgnt-tei",
    },
    {
        "siglum":           "GNT-NA28",
        "full_name":        "Nestle-Aland 28th Edition",
        "tradition":        "NT-Greek",
        "language":         "greek",
        "date_description": "28th ed. 2012; standard critical text",
        "provenance":       "Deutsche Bibelgesellschaft",
        "license":          "Copyright — cannot be redistributed; API access via academic-bible.com",
        "source_url":       "https://www.academic-bible.com/",
        "notes":            "The standard scholarly critical NT. Copyright prevents bulk import "
                            "without license. Use GNT-SBLGNT or GNT-N1904 instead.",
    },
    {
        "siglum":           "GNT-N1904",
        "full_name":        "Nestle 1904 Greek New Testament",
        "tradition":        "NT-Greek",
        "language":         "greek",
        "date_description": "1904 edition; public domain",
        "provenance":       "Eberhard Nestle; digitized by biblicalhumanities.org",
        "license":          "Public Domain",
        "source_url":       "https://github.com/biblicalhumanities/Nestle1904",
        "notes":            "pip install py-nestle1904 for Python API. "
                            "CSV format. Morphology by Ulrik Sandborg-Petersen.",
    },
    {
        "siglum":           "GNT-BYZ",
        "full_name":        "Robinson-Pierpont Byzantine Majority Text (2018)",
        "tradition":        "NT-Greek",
        "language":         "greek",
        "date_description": "2018 edition; reflects Byzantine text tradition",
        "provenance":       "Maurice Robinson & William Pierpont / byztxt GitHub",
        "license":          "Public Domain",
        "source_url":       "https://github.com/byztxt/byzantine-majority-text",
        "notes":            "CSV (csv-unicode/) + TEI-XML. Important for comparing Alexandrian "
                            "vs Byzantine text traditions. Key witness for Eastern Church text.",
    },
    {
        "siglum":           "GNT-TREGELLES",
        "full_name":        "Tregelles Greek New Testament (1857-1879)",
        "tradition":        "NT-Greek",
        "language":         "greek",
        "date_description": "Published 1857-1879; public domain",
        "provenance":       "Samuel Prideaux Tregelles; digitized by Tyndale House",
        "license":          "Public Domain (CC BY-NC-SA 3.0 for some digital editions)",
        "source_url":       "https://academic.tyndalehouse.com/research/the-greek-new-testament/digitising-tregelles/",
        "notes":            "Early critical edition emphasizing oldest MSS (pre-NA approach). "
                            "Good control against Alexandrian text tradition.",
    },
    {
        "siglum":           "GNT-OPENGNT",
        "full_name":        "OpenGNT (Open Greek New Testament Project)",
        "tradition":        "NT-Greek",
        "language":         "greek",
        "date_description": "Based on Berean Greek Bible (NA28-equivalent)",
        "provenance":       "Eliran Wong / GitHub",
        "license":          "CC BY-SA 4.0",
        "source_url":       "https://github.com/eliranwong/OpenGNT",
        "notes":            "CSV format with comprehensive morphology, Mounce/Louw-Nida/BDAG mappings, "
                            "Levinsohn discourse features. Rich feature set for NLP/pipeline use.",
    },

    # -----------------------------------------------------------------------
    # Codex-level Greek NT witnesses
    # -----------------------------------------------------------------------
    {
        "siglum":           "MS-SINAITICUS",
        "full_name":        "Codex Sinaiticus (Aleph/א)",
        "tradition":        "NT-Greek",
        "language":         "greek",
        "date_description": "4th century CE (~330-360 CE)",
        "provenance":       "British Library, London; St. Catherine's Monastery; Leipzig; Vatican",
        "license":          "Public domain; transcription CC BY 4.0 (Codex Sinaiticus Project)",
        "source_url":       "https://www.codexsinaiticus.org/en/manuscript.aspx",
        "notes":            "Contains complete NT + most of LXX OT. Alexandrian text type. "
                            "Downloadable XML transcription from codexsinaiticus.org.",
    },
    {
        "siglum":           "MS-VATICANUS",
        "full_name":        "Codex Vaticanus (B/03)",
        "tradition":        "NT-Greek",
        "language":         "greek",
        "date_description": "4th century CE",
        "provenance":       "Vatican Apostolic Library (Vat.gr.1209)",
        "license":          "Digitized images: Vatican Library terms; text: public domain",
        "source_url":       "https://digi.vatlib.it/mss/Vat.gr.1209",
        "notes":            "Oldest nearly-complete NT manuscript. Missing Heb 9:14-13:25, "
                            "Pastorals, Philemon, Revelation. Top Alexandrian witness.",
    },

    # -----------------------------------------------------------------------
    # Samaritan Pentateuch (SP)
    # -----------------------------------------------------------------------
    {
        "siglum":           "SP",
        "full_name":        "Samaritan Pentateuch",
        "tradition":        "SP",
        "language":         "hebrew",
        "date_description": "Tradition preserved since 4th c. BCE; manuscripts medieval",
        "provenance":       "Samaritan community; key MSS at Cambridge, Dublin, Manchester",
        "license":          "Open Book Publishers parallel text: CC BY; "
                            "manuscript images: university terms",
        "source_url":       "https://www.openbookpublishers.com/books/10.11647/obp.0415",
        "notes":            "Covers Pentateuch only (~6,000 variants from MT; many agree with LXX). "
                            "Critical for understanding the textual history of the Torah. "
                            "Samaritan orthography differs significantly from MT.",
    },

    # -----------------------------------------------------------------------
    # Syriac
    # -----------------------------------------------------------------------
    {
        "siglum":           "SYR-PESHITTA-OT",
        "full_name":        "Peshitta (Syriac OT)",
        "tradition":        "Syriac",
        "language":         "syriac",
        "date_description": "Translations compiled ~1st-3rd c. CE; manuscripts medieval",
        "provenance":       "ETCBC, Amsterdam / Peshitta Institute Leiden",
        "license":          "VTS (Vetus Testamentum Syriace) — Peshitta Institute/Brill; "
                            "ETCBC Text-Fabric version: research use",
        "source_url":       "https://github.com/ETCBC/peshitta",
        "notes":            "Text-Fabric format. pip install text-fabric; tf etcbc/peshitta. "
                            "Important for tracing LXX vs MT influence in translation history.",
    },
    {
        "siglum":           "SYR-PESHITTA-NT",
        "full_name":        "Peshitta (Syriac NT)",
        "tradition":        "Syriac",
        "language":         "syriac",
        "date_description": "~2nd-4th c. CE",
        "provenance":       "ETCBC, Amsterdam",
        "license":          "ETCBC Text-Fabric version: research use",
        "source_url":       "https://github.com/ETCBC/syrnt",
        "notes":            "Text-Fabric format. Important Eastern text tradition. "
                            "Does not contain 2 Peter, 2-3 John, Jude, Revelation in traditional Peshitta.",
    },

    # -----------------------------------------------------------------------
    # Latin
    # -----------------------------------------------------------------------
    {
        "siglum":           "LAT-VULGATE",
        "full_name":        "Latin Vulgate (Jerome, ~382-405 CE)",
        "tradition":        "Latin",
        "language":         "latin",
        "date_description": "~382-405 CE (Jerome's translation); Clementine revision 1592",
        "provenance":       "Various manuscript traditions; Latin Vulgate Project",
        "license":          "Public domain",
        "source_url":       "https://github.com/christos-c/bible-corpus (XML)",
        "notes":            "Available in multiple digital formats. Useful as a secondary "
                            "control for checking patristic interpretation patterns.",
    },
]
# fmt: on


def seed(db_path: str) -> None:
    with get_conn(db_path) as conn:
        for ms in MANUSCRIPTS:
            conn.execute(
                """
                INSERT INTO manuscripts
                    (siglum, full_name, tradition, language, date_description,
                     provenance, license, source_url, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(siglum) DO UPDATE SET
                    full_name        = excluded.full_name,
                    tradition        = excluded.tradition,
                    language         = excluded.language,
                    date_description = excluded.date_description,
                    provenance       = excluded.provenance,
                    license          = excluded.license,
                    source_url       = excluded.source_url,
                    notes            = excluded.notes
                """,
                (
                    ms["siglum"],
                    ms["full_name"],
                    ms["tradition"],
                    ms["language"],
                    ms.get("date_description"),
                    ms.get("provenance"),
                    ms.get("license"),
                    ms.get("source_url"),
                    ms.get("notes"),
                ),
            )
    print(f"Seeded {len(MANUSCRIPTS)} manuscript records into {db_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the manuscripts catalog.")
    parser.add_argument("--db", default=DEFAULT_DB)
    args = parser.parse_args()
    init_db(args.db)
    seed(args.db)


if __name__ == "__main__":
    main()

"""
Translation: calls a local LLM via the Ollama OpenAI-compatible API.

Reads the prompt template from prompts/translate_verse.txt.

Environment variables:
    TRANSLATE_MODEL    — model name (default: llama3)
    TRANSLATE_API_BASE — API base URL (default: http://localhost:11434/v1)
    TRANSLATE_API_KEY  — API key (default: 'ollama')

Requires:
    pip install openai
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from openai import OpenAI

TRANSLATE_MODEL = os.environ.get("TRANSLATE_MODEL", "llama3")
TRANSLATE_API_BASE = os.environ.get("TRANSLATE_API_BASE", "http://localhost:11434/v1")
TRANSLATE_API_KEY = os.environ.get("TRANSLATE_API_KEY", "ollama")

PROMPT_FILE = Path(__file__).parent.parent / "prompts" / "translate_verse.txt"

# Reuse a single client across all verses — avoids reconnecting on every call.
_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(base_url=TRANSLATE_API_BASE, api_key=TRANSLATE_API_KEY)
    return _client


def _format_witnesses_block(witnesses: list[sqlite3.Row]) -> str:
    if not witnesses:
        return "(No additional manuscript witnesses loaded for this verse.)"
    lines = []
    for w in witnesses:
        if w["is_lacuna"]:
            status = f"[LACUNA — {w['lacuna_notes'] or 'gap in manuscript'}]"
            lines.append(f"  • {w['siglum']} ({w['full_name']}): {status}")
        else:
            lines.append(
                f"  • {w['siglum']} ({w['full_name']}, {w['language']}): {w['source_text']}"
            )
    return "\n".join(lines)


def _format_variants_block(variants: list[dict[str, Any]]) -> str:
    if not variants:
        return "(No textual variants detected at this verse.)"
    lines = []
    for v in variants:
        lines.append(f"  Variant [{v['variant_type']}]: {v['description']}")
        for w in v["witnesses"]:
            reading = w["reading"] or "[lacuna]"
            lines.append(f"    {w['siglum']}: {reading[:120]}")
    return "\n".join(lines)


def _format_strongs_usage_block(
    strongs_usage: dict[str, list[tuple[str, int]]],
    morphology_json: str,
) -> str:
    """
    Build a readable block showing prior translation history for each
    Strong's number present in the current verse's morphology.

    strongs_usage: {strongs_number: [(rendering, count), ...]}  — from db.get_strongs_prior_usage
    morphology_json: the primary witness morphology JSON for lemma labels
    """
    if not strongs_usage:
        return "(No Strong's number usage history yet — this is the first pass.)"

    # Build a quick lemma lookup from morphology for human-readable labels
    lemma_for_strongs: dict[str, str] = {}
    try:
        words = json.loads(morphology_json or "[]")
        for w in words:
            s = (w.get("strong") or "").strip()
            l = (w.get("lemma") or "").strip()
            if s and l and s not in lemma_for_strongs:
                lemma_for_strongs[s] = l
    except (json.JSONDecodeError, TypeError):
        pass

    lines = []
    for strongs_num, usages in sorted(strongs_usage.items()):
        lemma_label = lemma_for_strongs.get(strongs_num, "")
        label = f"{strongs_num} ({lemma_label})" if lemma_label else strongs_num
        usage_str = ", ".join(f'"{r}" ({n}×)' for r, n in usages)
        preferred = usages[0][0] if usages else ""
        lines.append(f"  {label}: {usage_str}  ← preferred: \"{preferred}\"")

    return "\n".join(lines)


def _filter_glossary(glossary: dict[str, str], morphology_json: str) -> dict[str, str]:
    """Return only the glossary entries for lemmas present in this verse's morphology."""
    try:
        words = json.loads(morphology_json or "[]")
        lemmas = {w.get("lemma", "").strip() for w in words if w.get("lemma", "").strip()}
    except (json.JSONDecodeError, TypeError):
        return glossary  # fall back to full glossary on parse error
    return {lemma: gloss for lemma, gloss in glossary.items() if lemma in lemmas}


def _strip_morph_noise(morphology_json: str) -> str:
    """Remove fields the LLM doesn't need (internal IDs) to reduce token count."""
    try:
        words = json.loads(morphology_json or "[]")
        for w in words:
            w.pop("id", None)   # MACULA internal identifier, e.g. 'o010010010030'
            w.pop("class", None)  # syntactic class tag, redundant with pos
        return json.dumps(words, ensure_ascii=False)
    except (json.JSONDecodeError, TypeError):
        return morphology_json


def build_translate_prompt(
    translation_row: sqlite3.Row,
    primary_witness: sqlite3.Row,
    other_witnesses: list[sqlite3.Row],
    variants: list[dict[str, Any]],
    glossary: dict[str, str],
    strongs_usage: dict[str, list[tuple[str, int]]] | None = None,
) -> str:
    morph_json = primary_witness["morphology_json"] if primary_witness else "[]"
    trimmed_morph = _strip_morph_noise(morph_json)
    verse_glossary = _filter_glossary(glossary, morph_json)
    template = PROMPT_FILE.read_text()
    return template.format(
        book=translation_row["book"],
        chapter=translation_row["chapter"],
        verse=translation_row["verse"],
        primary_siglum=primary_witness["siglum"] if primary_witness else "unknown",
        primary_full_name=primary_witness["full_name"] if primary_witness else "unknown",
        source_text=primary_witness["source_text"] if primary_witness else "(not available)",
        morphology_json=trimmed_morph,
        witnesses_block=_format_witnesses_block(other_witnesses),
        variants_block=_format_variants_block(variants),
        glossary_json=json.dumps(verse_glossary, ensure_ascii=False, indent=2),
        strongs_usage_block=_format_strongs_usage_block(strongs_usage or {}, morph_json),
    )


def translate_verse(
    translation_row: sqlite3.Row,
    primary_witness: sqlite3.Row,
    other_witnesses: list[sqlite3.Row],
    variants: list[dict[str, Any]],
    glossary: dict[str, str],
    strongs_usage: dict[str, list[tuple[str, int]]] | None = None,
) -> str:
    """
    Translate one verse by calling the local LLM directly via Ollama API.
    Returns the raw translation string.

    Streaming is used so progress is visible in the container logs.
    /no_think is prepended to disable Qwen3.5 thinking mode — we want
    the direct translation output, not chain-of-thought reasoning.
    """
    prompt = build_translate_prompt(
        translation_row, primary_witness, other_witnesses, variants, glossary, strongs_usage
    )

    stream = _get_client().chat.completions.create(
        model=TRANSLATE_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
        stream=True,
        # Disable Qwen3.5 thinking mode via Ollama's model options.
        # Without this the model generates a full chain-of-thought before the
        # translation, adding minutes of generation time per verse.
        # Harmless no-op for non-Qwen3.5 models.
        extra_body={"options": {"think": False}},
    )

    chunks: list[str] = []
    print("    ", end="", flush=True)
    for chunk in stream:
        token = chunk.choices[0].delta.content or ""
        print(token, end="", flush=True)
        chunks.append(token)
    print()  # newline after streamed output

    return "".join(chunks).strip()

"""
Tier 2: LLM-as-a-Judge.

Calls a local LLM via the OpenAI-compatible API (Ollama default).
Reads the prompt template from prompts/judge_verse.txt.

Environment variables:
    JUDGE_MODEL       — model name (default: llama3)
    JUDGE_API_BASE    — API base URL (default: http://localhost:11434/v1)
    JUDGE_API_KEY     — API key (default: 'ollama')

Requires:
    pip install openai
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from openai import OpenAI  # noqa: E402

JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "llama3")
JUDGE_API_BASE = os.environ.get("JUDGE_API_BASE", "http://localhost:11434/v1")
JUDGE_API_KEY = os.environ.get("JUDGE_API_KEY", "ollama")

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(base_url=JUDGE_API_BASE, api_key=JUDGE_API_KEY)
    return _client

PROMPT_FILE = Path(__file__).parent.parent / "prompts" / "judge_verse.txt"

REQUIRED_KEYS = {"requires_human_review", "evaluation_reason", "deviation_type"}
VALID_DEVIATION_TYPES = {
    "legitimate_translation_choice",
    "hallucination",
    "meaning_loss",
    "style_only",
}


def _build_prompt(
    source_morphology: str,
    translation: str,
    control_text: str,
    similarity_score: float,
) -> str:
    template = PROMPT_FILE.read_text()
    return template.format(
        source_morphology=source_morphology,
        translation=translation,
        control_text=control_text,
        similarity_score=f"{similarity_score:.4f}",
    )


def _parse_judge_response(raw: str) -> dict[str, Any]:
    """Extract and validate the JSON object from the judge's response."""
    import re as _re

    text = raw.strip()

    # Strip DeepSeek R1 / reasoning model <think>...</think> blocks
    text = _re.sub(r"<think>.*?</think>", "", text, flags=_re.DOTALL).strip()

    # Strip markdown code fences if present
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(
            line for line in lines if not line.startswith("```")
        ).strip()

    result = json.loads(text)

    missing = REQUIRED_KEYS - result.keys()
    if missing:
        raise ValueError(f"Judge response missing required keys: {missing}")

    if not isinstance(result["requires_human_review"], bool):
        raise ValueError("requires_human_review must be a boolean")

    if result["deviation_type"] not in VALID_DEVIATION_TYPES:
        raise ValueError(
            f"deviation_type '{result['deviation_type']}' not in {VALID_DEVIATION_TYPES}"
        )

    return result


def judge_verse(
    source_morphology: str,
    translation: str,
    control_text: str,
    similarity_score: float,
) -> dict[str, Any]:
    """
    Call the LLM judge and return a validated response dict.

    Returns a dict with keys:
        requires_human_review: bool
        evaluation_reason: str
        deviation_type: str
    """
    prompt = _build_prompt(source_morphology, translation, control_text, similarity_score)

    response = _get_client().chat.completions.create(
        model=JUDGE_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0,
    )

    raw = response.choices[0].message.content or ""
    return _parse_judge_response(raw)

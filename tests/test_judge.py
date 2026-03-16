"""
Tests for pipeline.judge — Tier 2 LLM-as-a-Judge.

No live LLM calls — all OpenAI client calls are mocked.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from pipeline.judge import _parse_judge_response, judge_verse


# ---------------------------------------------------------------------------
# Tests for _parse_judge_response
# ---------------------------------------------------------------------------

VALID_RESPONSE = json.dumps(
    {
        "requires_human_review": True,
        "evaluation_reason": "The AI translation omitted the divine subject.",
        "deviation_type": "meaning_loss",
    }
)

VALID_RESPONSE_NO_REVIEW = json.dumps(
    {
        "requires_human_review": False,
        "evaluation_reason": "Minor stylistic word-order difference only.",
        "deviation_type": "style_only",
    }
)


def test_parse_valid_response():
    result = _parse_judge_response(VALID_RESPONSE)
    assert result["requires_human_review"] is True
    assert result["deviation_type"] == "meaning_loss"
    assert "evaluation_reason" in result


def test_parse_valid_no_review():
    result = _parse_judge_response(VALID_RESPONSE_NO_REVIEW)
    assert result["requires_human_review"] is False


def test_parse_strips_deepseek_think_block():
    wrapped = f"<think>\nLet me reason about this...\n</think>\n{VALID_RESPONSE}"
    result = _parse_judge_response(wrapped)
    assert result["requires_human_review"] is True
    assert result["deviation_type"] == "meaning_loss"


def test_parse_strips_markdown_fences():
    wrapped = f"```json\n{VALID_RESPONSE}\n```"
    result = _parse_judge_response(wrapped)
    assert result["requires_human_review"] is True


def test_parse_missing_key_raises():
    bad = json.dumps({"requires_human_review": True, "evaluation_reason": "ok"})
    with pytest.raises(ValueError, match="missing required keys"):
        _parse_judge_response(bad)


def test_parse_invalid_deviation_type_raises():
    bad = json.dumps(
        {
            "requires_human_review": False,
            "evaluation_reason": "ok",
            "deviation_type": "unknown_type",
        }
    )
    with pytest.raises(ValueError, match="deviation_type"):
        _parse_judge_response(bad)


def test_parse_requires_review_must_be_bool():
    bad = json.dumps(
        {
            "requires_human_review": "yes",
            "evaluation_reason": "ok",
            "deviation_type": "style_only",
        }
    )
    with pytest.raises(ValueError, match="boolean"):
        _parse_judge_response(bad)


def test_parse_invalid_json_raises():
    with pytest.raises(json.JSONDecodeError):
        _parse_judge_response("not json at all")


# ---------------------------------------------------------------------------
# Tests for judge_verse (mocked OpenAI client)
# ---------------------------------------------------------------------------

def _make_mock_openai(response_content: str):
    mock_client = MagicMock()
    mock_choice = MagicMock()
    mock_choice.message.content = response_content
    mock_client.chat.completions.create.return_value = MagicMock(
        choices=[mock_choice]
    )
    return mock_client


def test_judge_verse_happy_path(tmp_path, monkeypatch):
    # Ensure the prompt file exists
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    prompt_file = prompts_dir / "judge_verse.txt"
    prompt_file.write_text(
        "judge prompt: {source_morphology} {translation} {control_text} {similarity_score}"
    )
    monkeypatch.setattr("pipeline.judge.PROMPT_FILE", prompt_file)

    mock_client = _make_mock_openai(VALID_RESPONSE)

    with patch("pipeline.judge.OpenAI", return_value=mock_client), \
         patch("pipeline.judge._client", None):
        result = judge_verse(
            source_morphology='[{"lemma": "בְּרֵאשִׁית"}]',
            translation="In the beginning God created",
            control_text="In the beginning God created the heavens and the earth.",
            similarity_score=0.72,
        )

    assert result["requires_human_review"] is True
    assert result["deviation_type"] == "meaning_loss"
    mock_client.chat.completions.create.assert_called_once()


def test_judge_verse_no_review_needed(tmp_path, monkeypatch):
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    prompt_file = prompts_dir / "judge_verse.txt"
    prompt_file.write_text("judge: {source_morphology} {translation} {control_text} {similarity_score}")
    monkeypatch.setattr("pipeline.judge.PROMPT_FILE", prompt_file)

    mock_client = _make_mock_openai(VALID_RESPONSE_NO_REVIEW)

    with patch("pipeline.judge.OpenAI", return_value=mock_client), \
         patch("pipeline.judge._client", None):
        result = judge_verse("[]", "The sky and ground", "The heavens and earth", 0.80)

    assert result["requires_human_review"] is False
    assert result["deviation_type"] == "style_only"

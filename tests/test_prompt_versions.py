from __future__ import annotations

import json
from pathlib import Path

import pytest

from intransient_distill.cli import run_distillation
from intransient_distill.prompt import (
    PromptVersionError,
    build_provider_input,
    canonical_document_locators,
    prompt_path,
)
from intransient_distill.schema import load_output_schema
from intransient_distill.validation import ValidationError


def _transcript(headings: str = "# Document 1\nContent") -> str:
    return f"""---
id: discussion-version-test
---
{headings}
"""


def test_v1_and_v2_can_both_be_selected() -> None:
    schema = load_output_schema()

    v1 = build_provider_input(_transcript(), schema, "distillation-v1")
    v2 = build_provider_input(_transcript(), schema, "distillation-v2")

    assert "version 1" in v1[0]["content"]
    assert "version 2" in v2[0]["content"]
    assert prompt_path().name == "distillation-v1.md"


def test_unknown_prompt_version_fails_clearly() -> None:
    with pytest.raises(PromptVersionError, match="unknown prompt version.*distillation-v9"):
        build_provider_input(_transcript(), {}, "distillation-v9")


def test_unknown_run_prompt_fails_before_credentials_or_provider_call(tmp_path: Path) -> None:
    transcript_path = tmp_path / "transcript.md"
    transcript_path.write_text(_transcript(), encoding="utf-8")

    with pytest.raises(PromptVersionError, match="unknown prompt version.*distillation-v9"):
        run_distillation(
            transcript_path,
            tmp_path / "runs",
            prompt_version="distillation-v9",
        )


def test_canonical_document_locators_are_deterministic_for_multiple_documents() -> None:
    transcript = _transcript("# Document 2\nSecond\n# Document 7\nSeventh")

    first = canonical_document_locators(transcript, "discussion-version-test")
    second = canonical_document_locators(transcript, "discussion-version-test")

    assert (
        first
        == second
        == {
            2: "intransient://discussion-version-test/document/2",
            7: "intransient://discussion-version-test/document/7",
        }
    )


@pytest.mark.parametrize("heading", ["# Document two", "# Document 0", "# Document"])
def test_malformed_document_numbers_are_rejected(heading: str) -> None:
    with pytest.raises(ValidationError, match="malformed document heading"):
        canonical_document_locators(_transcript(f"{heading}\nContent"), "discussion-test")


def test_duplicate_document_numbers_are_rejected() -> None:
    transcript = _transcript("# Document 1\nFirst\n# Document 1\nAgain")
    with pytest.raises(ValidationError, match="duplicate document number: 1"):
        canonical_document_locators(transcript, "discussion-test")


def test_provider_payload_has_locators_without_ground_truth_or_local_paths(tmp_path: Path) -> None:
    local_path = tmp_path / "private/conversation.md"
    transcript = _transcript("# Document 1\nOne\n# Document 3\nThree")

    payload = json.dumps(build_provider_input(transcript, load_output_schema()))

    assert "intransient://discussion-version-test/document/1" in payload
    assert "intransient://discussion-version-test/document/3" in payload
    assert "ground_truth" not in payload
    assert "expected_nodes" not in payload
    assert str(local_path) not in payload


def test_v2_contains_required_precision_and_artifact_rules() -> None:
    prompt = prompt_path("distillation-v2").read_text(encoding="utf-8")

    assert "Assistant recommendations, instructions, imperatives" in prompt
    assert "never user decisions unless the user explicitly accepts them" in prompt
    assert "Grammatical commands such as" in prompt
    assert "must not be used as a catch-all conversation summary" in prompt
    assert "Use that URL as `artifact_details.durable_locator`" in prompt
    assert "may be proposed as an artifact even when embedded" in prompt
    assert "canonical document locator" in prompt
    assert "Do not invent a supersession target identifier" in prompt
    assert "Every state must be `proposed`" in prompt

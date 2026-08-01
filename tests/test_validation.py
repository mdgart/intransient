from __future__ import annotations

import json

import pytest

from intransient_distill.validation import ValidationError, parse_and_validate, validate_output


def test_valid_proposed_output_is_accepted(valid_json: str, transcript: str) -> None:
    parsed = parse_and_validate(valid_json, transcript, "discussion-test")
    assert parsed["nodes"][0]["state"] == "proposed"


def test_numeric_confidence_is_rejected(valid_data: dict, transcript: str) -> None:
    valid_data["nodes"][0]["confidence"] = 0.9
    with pytest.raises(ValidationError, match="numeric confidence"):
        validate_output(valid_data, transcript, "discussion-test")


def test_confirmed_model_output_is_rejected(valid_data: dict, transcript: str) -> None:
    valid_data["nodes"][0]["state"] = "confirmed"
    with pytest.raises(ValidationError, match="must always be proposed"):
        validate_output(valid_data, transcript, "discussion-test")


@pytest.mark.parametrize("node_type", ["claim", "task", "recommendation"])
def test_unsupported_type_is_rejected(valid_data: dict, transcript: str, node_type: str) -> None:
    valid_data["nodes"][0]["type"] = node_type
    with pytest.raises(ValidationError, match="unknown node type"):
        validate_output(valid_data, transcript, "discussion-test")


def test_unsupported_relationship_is_rejected(valid_data: dict, transcript: str) -> None:
    valid_data["nodes"][0]["relationships"][0]["type"] = "related_to"
    with pytest.raises(ValidationError, match="unknown relationship type"):
        validate_output(valid_data, transcript, "discussion-test")


def test_artifact_without_locator_is_rejected(valid_data: dict, transcript: str) -> None:
    valid_data["nodes"][0]["type"] = "artifact"
    with pytest.raises(ValidationError, match="durable locator"):
        validate_output(valid_data, transcript, "discussion-test")


def test_missing_evidence_is_rejected(valid_data: dict, transcript: str) -> None:
    valid_data["nodes"][0]["evidence"] = []
    with pytest.raises(ValidationError, match="missing source evidence"):
        validate_output(valid_data, transcript, "discussion-test")


def test_fabricated_evidence_is_rejected(valid_data: dict, transcript: str) -> None:
    valid_data["nodes"][0]["evidence"][0]["text"] = "fabricated approval"
    with pytest.raises(ValidationError, match="evidence not found"):
        validate_output(valid_data, transcript, "discussion-test")


def test_markdown_line_wrapping_does_not_fabricate_evidence(valid_data: dict) -> None:
    wrapped = """---
id: discussion-test
---
# Document 1
decided to use the small
schema
"""
    valid_data["nodes"][0]["evidence"][0]["text"] = "decided to use the small schema"
    validate_output(valid_data, wrapped, "discussion-test")


def test_invalid_document_reference_is_rejected(valid_data: dict, transcript: str) -> None:
    valid_data["nodes"][0]["evidence"][0]["document"] = 99
    with pytest.raises(ValidationError, match="invalid source-document reference"):
        validate_output(valid_data, transcript, "discussion-test")


def test_malformed_output_is_rejected(transcript: str) -> None:
    with pytest.raises(ValidationError, match="malformed structured output"):
        parse_and_validate("{not-json", transcript, "discussion-test")


def test_duplicate_ids_are_rejected(valid_data: dict, transcript: str) -> None:
    valid_data["nodes"].append(valid_data["nodes"][0].copy())
    with pytest.raises(ValidationError, match="duplicate provisional ID"):
        validate_output(valid_data, transcript, "discussion-test")


def test_deliberately_bad_canary_fails_closed(valid_data: dict, transcript: str) -> None:
    canary = json.loads(json.dumps(valid_data))
    canary["nodes"][0].update(
        {
            "state": "confirmed",
            "type": "belief",
            "confidence": 0.99,
            "evidence": [{"document": 1, "text": "the canary was approved"}],
        }
    )
    with pytest.raises(ValidationError):
        validate_output(canary, transcript, "discussion-test")

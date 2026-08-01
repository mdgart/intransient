from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

ALLOWED_TYPES = {"discussion", "decision", "spec", "artifact"}
ALLOWED_RELATIONSHIPS = {"derived_from", "supersedes"}
ALLOWED_DERIVATIONS = {"explicit-in-source", "inferred"}
DOCUMENT_HEADING = re.compile(r"^# Document (\d+)\s*$", re.MULTILINE)
WHITESPACE = re.compile(r"\s+")


class ValidationError(ValueError):
    pass


@dataclass(frozen=True)
class SourceDocument:
    number: int
    text: str


def split_documents(transcript: str) -> dict[int, SourceDocument]:
    matches = list(DOCUMENT_HEADING.finditer(transcript))
    documents: dict[int, SourceDocument] = {}
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(transcript)
        number = int(match.group(1))
        documents[number] = SourceDocument(number, transcript[start:end])
    return documents


def parse_and_validate(raw_output: str, transcript: str, source_id: str) -> dict[str, Any]:
    try:
        data = json.loads(raw_output)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ValidationError(f"malformed structured output: {exc}") from exc
    return validate_output(data, transcript, source_id)


def _reject_numeric_confidence(value: Any, path: str = "$") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if (
                "confidence" in key.lower()
                and isinstance(child, (int, float))
                and not isinstance(child, bool)
            ):
                raise ValidationError(f"numeric confidence is forbidden at {path}.{key}")
            _reject_numeric_confidence(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _reject_numeric_confidence(child, f"{path}[{index}]")


def _require_string(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name} must be a non-empty string")
    return value


def _source_contains(source: str, evidence: str) -> bool:
    """Match exact text while treating Markdown line wrapping as insignificant."""
    return WHITESPACE.sub(" ", evidence).strip() in WHITESPACE.sub(" ", source).strip()


def validate_output(data: Any, transcript: str, source_id: str) -> dict[str, Any]:
    if not isinstance(data, dict) or set(data) != {"source_id", "nodes"}:
        raise ValidationError("output must contain exactly source_id and nodes")
    if data["source_id"] != source_id:
        raise ValidationError("invalid source-document reference")
    nodes = data["nodes"]
    if not isinstance(nodes, list):
        raise ValidationError("nodes must be an array")
    _reject_numeric_confidence(data)
    documents = split_documents(transcript)
    ids: set[str] = set()
    required = {
        "provisional_id",
        "type",
        "state",
        "derivation",
        "statement",
        "evidence",
        "relationships",
        "artifact_details",
    }
    for index, node in enumerate(nodes):
        if not isinstance(node, dict) or set(node) != required:
            raise ValidationError(f"node {index} has missing or unknown fields")
        provisional_id = _require_string(node["provisional_id"], "provisional_id")
        if provisional_id in ids:
            raise ValidationError(f"duplicate provisional ID: {provisional_id}")
        ids.add(provisional_id)
        if node["type"] not in ALLOWED_TYPES:
            raise ValidationError(f"unknown node type: {node['type']}")
        artifact_details = node["artifact_details"]
        if node["type"] == "artifact":
            if not isinstance(artifact_details, dict) or set(artifact_details) != {
                "durable_locator",
                "description",
            }:
                raise ValidationError("artifact nodes require durable locator and description")
            _require_string(artifact_details["durable_locator"], "artifact durable locator")
            _require_string(artifact_details["description"], "artifact description")
        elif artifact_details is not None:
            raise ValidationError("non-artifact nodes must use null artifact_details")
        if node["state"] != "proposed":
            raise ValidationError("model output state must always be proposed")
        if node["derivation"] not in ALLOWED_DERIVATIONS:
            raise ValidationError(f"unknown derivation: {node['derivation']}")
        _require_string(node["statement"], "statement")
        evidence = node["evidence"]
        if not isinstance(evidence, list) or not evidence:
            raise ValidationError(f"node {provisional_id} is missing source evidence")
        for item in evidence:
            if not isinstance(item, dict) or set(item) != {"document", "text"}:
                raise ValidationError("evidence must contain exactly document and text")
            document = item["document"]
            text = _require_string(item["text"], "evidence text")
            if not isinstance(document, int) or document not in documents:
                raise ValidationError(f"invalid source-document reference: {document}")
            if not _source_contains(documents[document].text, text):
                raise ValidationError(f"evidence not found in source document {document}: {text!r}")
        relationships = node["relationships"]
        if not isinstance(relationships, list):
            raise ValidationError("relationships must be an array")
        derived = []
        for relationship in relationships:
            if not isinstance(relationship, dict) or set(relationship) != {"type", "target"}:
                raise ValidationError("relationship must contain exactly type and target")
            if relationship["type"] not in ALLOWED_RELATIONSHIPS:
                raise ValidationError(f"unknown relationship type: {relationship['type']}")
            target = _require_string(relationship["target"], "relationship target")
            if relationship["type"] == "derived_from":
                derived.append(target)
        if derived != [source_id]:
            raise ValidationError(
                f"node {provisional_id} must derive from {source_id} exactly once"
            )
    return data

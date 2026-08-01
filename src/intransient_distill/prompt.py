from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import DEFAULT_PROMPT_VERSION, PROMPT_VERSIONS
from .validation import ValidationError

SOURCE_ID = re.compile(r"^id:\s*(\S+)\s*$", re.MULTILINE)
DOCUMENT_HEADING = re.compile(r"^# Document(?:\s+(.*?))?\s*$", re.MULTILINE)


class PromptVersionError(ValidationError):
    pass


def validate_prompt_version(prompt_version: str) -> str:
    if prompt_version not in PROMPT_VERSIONS:
        supported = ", ".join(sorted(PROMPT_VERSIONS))
        raise PromptVersionError(
            f"unknown prompt version {prompt_version!r}; supported versions: {supported}"
        )
    return prompt_version


def prompt_path(prompt_version: str = DEFAULT_PROMPT_VERSION) -> Path:
    version = validate_prompt_version(prompt_version)
    return Path(__file__).resolve().parents[2] / f"eval/prompts/{version}.md"


def source_id_from_transcript(transcript: str) -> str:
    match = SOURCE_ID.search(transcript)
    if not match:
        raise ValidationError("transcript frontmatter is missing an id")
    return match.group(1)


def canonical_document_locators(transcript: str, source_id: str) -> dict[int, str]:
    headings = list(DOCUMENT_HEADING.finditer(transcript))
    if not headings:
        raise ValidationError("transcript must contain at least one '# Document N' heading")
    locators: dict[int, str] = {}
    for heading in headings:
        token = (heading.group(1) or "").strip()
        if not token.isdigit() or int(token) < 1:
            raise ValidationError(f"malformed document heading: {heading.group(0)!r}")
        number = int(token)
        if number in locators:
            raise ValidationError(f"duplicate document number: {number}")
        locators[number] = f"intransient://{source_id}/document/{number}"
    return locators


def build_provider_input(
    transcript: str,
    schema: dict[str, Any],
    prompt_version: str = DEFAULT_PROMPT_VERSION,
) -> list[dict[str, str]]:
    """Build the complete provider input. Ground truth is intentionally not accepted."""
    source_id = source_id_from_transcript(transcript)
    locators = canonical_document_locators(transcript, source_id)
    instructions = prompt_path(prompt_version).read_text(encoding="utf-8")
    locator_lines = "\n".join(
        f"Document {number}: {locator}" for number, locator in locators.items()
    )
    return [
        {"role": "developer", "content": instructions},
        {
            "role": "user",
            "content": (
                f"SOURCE ID\n{source_id}\n"
                "---\n"
                "CANONICAL DOCUMENT LOCATORS\n"
                f"{locator_lines}\n"
                "---\n"
                "SOURCE TRANSCRIPT\n"
                "---\n"
                f"{transcript}\n"
                "---\n"
                "OUTPUT SCHEMA\n"
                f"{json.dumps(schema, ensure_ascii=False, separators=(',', ':'))}"
            ),
        },
    ]

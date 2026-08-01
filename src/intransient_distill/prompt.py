from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import PROMPT_VERSION


def prompt_path() -> Path:
    return Path(__file__).resolve().parents[2] / f"eval/prompts/{PROMPT_VERSION}.md"


def build_provider_input(
    transcript: str, schema: dict[str, Any], instructions_path: Path | None = None
) -> list[dict[str, str]]:
    """Build the complete provider input. Ground truth is intentionally not accepted."""
    instructions = (instructions_path or prompt_path()).read_text(encoding="utf-8")
    return [
        {"role": "developer", "content": instructions},
        {
            "role": "user",
            "content": (
                "SOURCE TRANSCRIPT\n"
                "---\n"
                f"{transcript}\n"
                "---\n"
                "OUTPUT SCHEMA\n"
                f"{json.dumps(schema, ensure_ascii=False, separators=(',', ':'))}"
            ),
        },
    ]

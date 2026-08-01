from __future__ import annotations

import hashlib
from pathlib import Path

PROMPT_SHA256 = "653be2cdf6ed9d1e74d1e523ae8d91502263074e081c2719bb2598af9045b032"
SCHEMA_SHA256 = "c46959cf80a5d6ce5261930d4e90a8bf5e8d4285f94082c0c390d403da4f8d01"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_prompt_version_1_is_byte_for_byte_frozen() -> None:
    assert _sha256(Path("eval/prompts/distillation-v1.md")) == PROMPT_SHA256


def test_schema_version_1_is_byte_for_byte_frozen() -> None:
    assert _sha256(Path("eval/schema/proposed-knowledge-v1.json")) == SCHEMA_SHA256

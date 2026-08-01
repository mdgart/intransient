from __future__ import annotations

import hashlib
from pathlib import Path

PROMPT_V1_SHA256 = "653be2cdf6ed9d1e74d1e523ae8d91502263074e081c2719bb2598af9045b032"
PROMPT_V2_SHA256 = "e82f2a3d10f042e695f29c80bf55ffa0de048c250764a12c6d9f25e35d16c141"
SCHEMA_SHA256 = "c46959cf80a5d6ce5261930d4e90a8bf5e8d4285f94082c0c390d403da4f8d01"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_prompt_version_1_is_byte_for_byte_frozen() -> None:
    assert _sha256(Path("eval/prompts/distillation-v1.md")) == PROMPT_V1_SHA256


def test_prompt_version_2_is_byte_for_byte_frozen() -> None:
    assert _sha256(Path("eval/prompts/distillation-v2.md")) == PROMPT_V2_SHA256


def test_schema_version_1_is_byte_for_byte_frozen() -> None:
    assert _sha256(Path("eval/schema/proposed-knowledge-v1.json")) == SCHEMA_SHA256

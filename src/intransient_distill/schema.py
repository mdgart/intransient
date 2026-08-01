from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def schema_path() -> Path:
    return Path(__file__).resolve().parents[2] / "eval/schema/proposed-knowledge-v1.json"


def load_output_schema(path: Path | None = None) -> dict[str, Any]:
    with (path or schema_path()).open(encoding="utf-8") as handle:
        return json.load(handle)

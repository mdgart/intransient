from __future__ import annotations

import json
from pathlib import Path

from intransient_distill.authoritative_state import evaluate_statebench

ROOT = Path(__file__).resolve().parents[2]


if __name__ == "__main__":
    report = evaluate_statebench(
        ROOT / "eval/statebench/corpus.yaml",
        ROOT / "eval/statebench/ground-truth.yaml",
    )
    print(json.dumps(report, indent=2, sort_keys=True))

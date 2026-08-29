from __future__ import annotations

import json
import tempfile
from pathlib import Path

from intransient_distill.real_history_eval import run_real_history_evaluation

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / "eval/private/real-history-governance"

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        report = run_real_history_evaluation(
            PRIVATE / "candidate-packet.yaml",
            PRIVATE / "human-reviews.jsonl",
            PRIVATE / "questions.yaml",
            Path(directory) / "workspace",
        )
    output = PRIVATE / "evaluation-report.json"
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["summaries"], indent=2, sort_keys=True))

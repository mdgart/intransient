from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from . import DEFAULT_PROMPT_VERSION
from .cli import DEFAULT_MODEL, run_distillation
from .model import Provider
from .prompt import source_id_from_transcript, validate_prompt_version
from .report import ERROR_CATEGORIES, generate_report
from .validation import ValidationError


class BatchError(ValidationError):
    pass


@dataclass(frozen=True)
class CorpusCase:
    corpus_id: str
    stem: str
    transcript_path: Path
    ground_truth_path: Path


@dataclass(frozen=True)
class BatchItemResult:
    case: CorpusCase
    run_dir: Path
    report_path: Path


@dataclass(frozen=True)
class BatchResult:
    batch_dir: Path
    index_path: Path
    items: tuple[BatchItemResult, ...]


def _load_ground_truth(path: Path) -> dict[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(value.get("corpus_id"), str):
        raise BatchError(f"ground truth is missing corpus_id: {path}")
    return value


def discover_cases(
    corpus_dir: Path,
    ground_truth_dir: Path,
    corpus_ids: Iterable[str] | None = None,
) -> list[CorpusCase]:
    transcript_paths = {path.stem: path for path in sorted(corpus_dir.glob("*.md"))}
    truth_paths = {path.stem: path for path in sorted(ground_truth_dir.glob("*.yaml"))}
    if not transcript_paths:
        raise BatchError(f"no corpus transcripts found in {corpus_dir}")
    if transcript_paths.keys() != truth_paths.keys():
        missing_truth = sorted(transcript_paths.keys() - truth_paths.keys())
        missing_corpus = sorted(truth_paths.keys() - transcript_paths.keys())
        raise BatchError(
            f"corpus/ground-truth filename mismatch; missing truth={missing_truth}, "
            f"missing corpus={missing_corpus}"
        )

    cases = []
    for stem, transcript_path in transcript_paths.items():
        ground_truth_path = truth_paths[stem]
        ground_truth = _load_ground_truth(ground_truth_path)
        corpus_id = ground_truth["corpus_id"]
        transcript_id = source_id_from_transcript(transcript_path.read_text(encoding="utf-8"))
        if transcript_id != corpus_id:
            raise BatchError(
                f"corpus ID mismatch for {stem}: transcript={transcript_id}, truth={corpus_id}"
            )
        cases.append(CorpusCase(corpus_id, stem, transcript_path, ground_truth_path))

    selected = list(corpus_ids or [])
    if not selected:
        return cases
    by_id = {case.corpus_id: case for case in cases}
    unknown = [corpus_id for corpus_id in selected if corpus_id not in by_id]
    if unknown:
        raise BatchError(f"unknown corpus IDs: {unknown}")
    return [by_id[corpus_id] for corpus_id in selected]


def _aggregate_index(items: list[BatchItemResult], batch_dir: Path) -> str:
    lines = [
        "# Qualitative distillation batch index",
        "",
        "> This index contains no precision, recall, confidence, or pass percentage. Review each",
        "> corpus report semantically and record manual correction effort.",
        "",
        "## Corpus reports",
        "",
        "| Corpus ID | Report | Human review status | Manual correction effort |",
        "| --- | --- | --- | --- |",
    ]
    for item in items:
        relative = item.report_path.relative_to(batch_dir)
        lines.append(
            f"| `{item.case.corpus_id}` | [{relative}]({relative}) | Pending | Not recorded |"
        )
    lines.extend(["", "## Questions for human review", ""])
    lines.extend(
        [
            "- Were any believable false decisions produced?",
            "- Were decisions missed?",
            "- Were nodes assigned the wrong type?",
            "- Were distinct decisions combined?",
            "- Were duplicates created?",
            "- Was supersession correct?",
            "- Was provenance sufficient?",
            "- Were excluded candidates promoted?",
            "- How much manual correction was required?",
            "",
            "## Observed issues by error taxonomy",
            "",
            "The harness does not automatically declare semantic errors. During human review,",
            "replace each pending observation with findings and links to the relevant reports:",
            "",
        ]
    )
    for category in ERROR_CATEGORIES:
        lines.append(f"### {category}")
        lines.append("")
        lines.append("- Observations: _Pending human classification._")
        lines.append("- Reports to review:")
        for item in items:
            relative = item.report_path.relative_to(batch_dir)
            lines.append(f"  - [ ] `{item.case.corpus_id}` — [{relative}]({relative})")
        lines.append("")
    return "\n".join(lines)


def evaluate_batch(
    cases: list[CorpusCase],
    output_dir: Path,
    model: str = DEFAULT_MODEL,
    provider: Provider | None = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
) -> BatchResult:
    selected_prompt_version = validate_prompt_version(prompt_version)
    if not cases:
        raise BatchError("at least one corpus case is required")
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    batch_dir = output_dir / f"batch-{timestamp}"
    batch_dir.mkdir(parents=True, exist_ok=False)
    items = []
    for case in cases:
        # run_distillation constructs a fresh provider request from this transcript only.
        run_dir = run_distillation(
            case.transcript_path,
            batch_dir,
            model,
            provider,
            prompt_version=selected_prompt_version,
        )
        ground_truth = _load_ground_truth(case.ground_truth_path)
        proposed = json.loads((run_dir / "validated-output.json").read_text(encoding="utf-8"))
        report_path = run_dir / "comparison.md"
        report_path.write_text(generate_report(ground_truth, proposed), encoding="utf-8")
        items.append(BatchItemResult(case, run_dir, report_path))
    index_path = batch_dir / "index.md"
    index_path.write_text(_aggregate_index(items, batch_dir), encoding="utf-8")
    return BatchResult(batch_dir, index_path, tuple(items))

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml

from . import DEFAULT_PROMPT_VERSION
from .model import OpenAIProvider, Provider
from .prompt import build_provider_input, source_id_from_transcript, validate_prompt_version
from .report import generate_report
from .schema import load_output_schema
from .validation import ValidationError, parse_and_validate

DEFAULT_MODEL = "gpt-5.6"


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run_distillation(
    transcript_path: Path,
    output_dir: Path,
    model: str = DEFAULT_MODEL,
    provider: Provider | None = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
) -> Path:
    selected_prompt_version = validate_prompt_version(prompt_version)
    if not os.environ.get("OPENAI_API_KEY") and provider is None:
        raise RuntimeError("OPENAI_API_KEY is required")
    transcript = transcript_path.read_text(encoding="utf-8")
    source_id = source_id_from_transcript(transcript)
    schema = load_output_schema()
    provider_input = build_provider_input(transcript, schema, selected_prompt_version)
    selected = provider or OpenAIProvider()
    result = selected.distill(model=model, provider_input=provider_input, schema=schema)
    timestamp = datetime.now(UTC)
    run_id = timestamp.strftime("%Y%m%dT%H%M%SZ")
    run_dir = output_dir / f"{source_id}-{run_id}"
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "raw-response.json").write_text(result.raw_response + "\n", encoding="utf-8")
    metadata = {
        "provider": selected.name,
        "model": model,
        "prompt_version": selected_prompt_version,
        "run_timestamp": timestamp.isoformat(),
        "source_id": source_id,
        "source_path": str(transcript_path),
        "response_id": result.response_id,
    }
    _write_json(run_dir / "metadata.json", metadata)
    parsed = parse_and_validate(result.structured_text, transcript, source_id)
    _write_json(run_dir / "validated-output.json", parsed)
    return run_dir


def validate_recorded(raw_path: Path, transcript_path: Path, output_path: Path | None) -> dict:
    transcript = transcript_path.read_text(encoding="utf-8")
    source_id = source_id_from_transcript(transcript)
    parsed = parse_and_validate(raw_path.read_text(encoding="utf-8"), transcript, source_id)
    if output_path:
        _write_json(output_path, parsed)
    return parsed


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="intransient-distill")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run model-backed distillation")
    run.add_argument("transcript", type=Path)
    run.add_argument("--output-dir", type=Path, default=Path("eval/runs"))
    run.add_argument("--model", default=DEFAULT_MODEL)
    run.add_argument("--prompt-version", default=DEFAULT_PROMPT_VERSION)
    validate = commands.add_parser("validate", help="validate recorded structured model output")
    validate.add_argument("raw_output", type=Path)
    validate.add_argument("transcript", type=Path)
    validate.add_argument("--output", type=Path)
    report = commands.add_parser("report", help="compare validated output with ground truth")
    report.add_argument("ground_truth", type=Path)
    report.add_argument("proposed", type=Path)
    report.add_argument("--output", type=Path, required=True)
    batch = commands.add_parser("batch", help="run isolated distillation for matching corpus files")
    batch.add_argument("--corpus-dir", type=Path, default=Path("eval/corpus"))
    batch.add_argument("--ground-truth-dir", type=Path, default=Path("eval/ground-truth"))
    batch.add_argument("--corpus-id", action="append", dest="corpus_ids")
    batch.add_argument("--output-dir", type=Path, default=Path("eval/runs"))
    batch.add_argument("--model", default=DEFAULT_MODEL)
    batch.add_argument("--prompt-version", default=DEFAULT_PROMPT_VERSION)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "run":
            print(
                run_distillation(
                    args.transcript,
                    args.output_dir,
                    args.model,
                    prompt_version=args.prompt_version,
                )
            )
        elif args.command == "validate":
            validate_recorded(args.raw_output, args.transcript, args.output)
            print("valid")
        elif args.command == "report":
            ground_truth = yaml.safe_load(args.ground_truth.read_text(encoding="utf-8"))
            proposed = json.loads(args.proposed.read_text(encoding="utf-8"))
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(generate_report(ground_truth, proposed), encoding="utf-8")
            print(args.output)
        else:
            from .batch import discover_cases, evaluate_batch

            cases = discover_cases(args.corpus_dir, args.ground_truth_dir, args.corpus_ids)
            print(
                evaluate_batch(
                    cases,
                    args.output_dir,
                    args.model,
                    prompt_version=args.prompt_version,
                ).index_path
            )
    except (OSError, RuntimeError, ValidationError, json.JSONDecodeError, yaml.YAMLError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0

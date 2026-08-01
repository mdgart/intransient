from __future__ import annotations

import json
from pathlib import Path

import pytest

from intransient_distill.batch import BatchError, discover_cases, evaluate_batch
from intransient_distill.cli import run_distillation
from intransient_distill.model import ModelResult


class IsolatedRecordingProvider:
    name = "openai"

    def __init__(self) -> None:
        self.requests: list[list[dict[str, str]]] = []

    def distill(self, *, model, provider_input, schema):
        self.requests.append(provider_input)
        user_content = provider_input[1]["content"]
        source_id = next(
            line.removeprefix("id: ")
            for line in user_content.splitlines()
            if line.startswith("id: ")
        )
        return ModelResult(
            raw_response=json.dumps({"id": f"response-{source_id}"}),
            structured_text=json.dumps({"source_id": source_id, "nodes": []}),
            response_id=f"response-{source_id}",
        )


def _write_case(root: Path, stem: str, corpus_id: str, marker: str) -> None:
    corpus_dir = root / "corpus"
    truth_dir = root / "ground-truth"
    corpus_dir.mkdir(exist_ok=True)
    truth_dir.mkdir(exist_ok=True)
    (corpus_dir / f"{stem}.md").write_text(
        f"""---
id: {corpus_id}
type: discussion
---
# Document 1
Transcript marker: {marker}
""",
        encoding="utf-8",
    )
    (truth_dir / f"{stem}.yaml").write_text(
        f"""schema_version: "0.1"
corpus_id: {corpus_id}
expected_nodes: []
excluded_candidates:
  - id: excluded-{corpus_id}
    candidate_type: decision
    statement: GROUND-TRUTH-ONLY-{marker}
expected_relationships: []
""",
        encoding="utf-8",
    )


def test_matching_corpus_and_ground_truth_discovery(tmp_path: Path) -> None:
    _write_case(tmp_path, "001-alpha", "discussion-alpha", "ALPHA")
    _write_case(tmp_path, "002-beta", "discussion-beta", "BETA")

    cases = discover_cases(tmp_path / "corpus", tmp_path / "ground-truth")

    assert [case.corpus_id for case in cases] == ["discussion-alpha", "discussion-beta"]


def test_discovery_rejects_unmatched_files(tmp_path: Path) -> None:
    _write_case(tmp_path, "001-alpha", "discussion-alpha", "ALPHA")
    (tmp_path / "ground-truth/001-alpha.yaml").unlink()

    with pytest.raises(BatchError, match="filename mismatch"):
        discover_cases(tmp_path / "corpus", tmp_path / "ground-truth")


def test_explicit_corpus_selection_preserves_requested_order(tmp_path: Path) -> None:
    _write_case(tmp_path, "001-alpha", "discussion-alpha", "ALPHA")
    _write_case(tmp_path, "002-beta", "discussion-beta", "BETA")

    cases = discover_cases(
        tmp_path / "corpus",
        tmp_path / "ground-truth",
        ["discussion-beta", "discussion-alpha"],
    )

    assert [case.corpus_id for case in cases] == ["discussion-beta", "discussion-alpha"]


def test_batch_isolates_inputs_and_never_sends_ground_truth(tmp_path: Path) -> None:
    _write_case(tmp_path, "001-alpha", "discussion-alpha", "ALPHA")
    _write_case(tmp_path, "002-beta", "discussion-beta", "BETA")
    cases = discover_cases(tmp_path / "corpus", tmp_path / "ground-truth")
    provider = IsolatedRecordingProvider()

    result = evaluate_batch(cases, tmp_path / "runs", provider=provider)

    assert len(provider.requests) == 2
    first = json.dumps(provider.requests[0])
    second = json.dumps(provider.requests[1])
    assert "Transcript marker: ALPHA" in first
    assert "Transcript marker: BETA" not in first
    assert "Transcript marker: BETA" in second
    assert "Transcript marker: ALPHA" not in second
    assert "GROUND-TRUTH-ONLY" not in first + second
    assert all(item.report_path.exists() for item in result.items)
    assert result.index_path.exists()
    index = result.index_path.read_text(encoding="utf-8")
    assert "discussion-alpha" in index
    assert "discussion-beta" in index
    assert "believable false decision" in index
    assert "precision" in index


def test_batch_passes_v2_to_every_isolated_request(tmp_path: Path) -> None:
    _write_case(tmp_path, "001-alpha", "discussion-alpha", "ALPHA")
    _write_case(tmp_path, "002-beta", "discussion-beta", "BETA")
    cases = discover_cases(tmp_path / "corpus", tmp_path / "ground-truth")
    provider = IsolatedRecordingProvider()

    result = evaluate_batch(
        cases,
        tmp_path / "runs",
        provider=provider,
        prompt_version="distillation-v2",
    )

    assert len(provider.requests) == 2
    for request in provider.requests:
        assert "version 2" in request[0]["content"]
        assert "CANONICAL DOCUMENT LOCATORS" in request[1]["content"]
    for item in result.items:
        metadata = json.loads((item.run_dir / "metadata.json").read_text(encoding="utf-8"))
        assert metadata["prompt_version"] == "distillation-v2"


def test_existing_single_corpus_run_remains_valid(tmp_path: Path) -> None:
    _write_case(tmp_path, "001-alpha", "discussion-alpha", "ALPHA")
    provider = IsolatedRecordingProvider()

    run_dir = run_distillation(
        tmp_path / "corpus/001-alpha.md", tmp_path / "single-runs", provider=provider
    )

    assert (run_dir / "validated-output.json").exists()
    assert len(provider.requests) == 1


def test_generated_batch_output_default_is_ignored() -> None:
    ignore_rules = Path(".gitignore").read_text(encoding="utf-8").splitlines()
    assert "eval/runs/" in ignore_rules

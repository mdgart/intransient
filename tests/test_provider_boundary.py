from __future__ import annotations

import json
from pathlib import Path

from intransient_distill.cli import run_distillation
from intransient_distill.model import ModelResult
from intransient_distill.prompt import build_provider_input


class RecordingProvider:
    name = "openai"

    def __init__(self, structured: dict) -> None:
        self.structured = structured
        self.provider_input = None

    def distill(self, *, model, provider_input, schema):
        self.provider_input = provider_input
        return ModelResult(
            raw_response='{"id":"response-test","secret":false}',
            structured_text=json.dumps(self.structured),
            response_id="response-test",
        )


def test_provider_request_contains_only_prompt_transcript_and_schema(
    valid_data: dict, tmp_path: Path
) -> None:
    transcript = """---
id: discussion-test
---
# Document 1
decided to use the small schema
"""
    transcript_path = tmp_path / "transcript.md"
    transcript_path.write_text(transcript, encoding="utf-8")
    provider = RecordingProvider(valid_data)

    run_dir = run_distillation(transcript_path, tmp_path / "runs", provider=provider)

    serialized = json.dumps(provider.provider_input)
    assert transcript in provider.provider_input[1]["content"]
    assert '"source_id"' in provider.provider_input[1]["content"]
    assert "expected_nodes" not in serialized
    assert "target_state_after_human_review" not in serialized
    assert "intransient://discussion-test/document/1" in serialized
    assert str(transcript_path) not in serialized
    assert (run_dir / "raw-response.json").exists()
    assert (run_dir / "validated-output.json").exists()


def test_build_provider_input_cannot_accept_ground_truth(transcript: str) -> None:
    schema = {"type": "object"}
    request = build_provider_input(transcript, schema)
    assert "ground_truth" not in json.dumps(request)


def test_metadata_records_selected_prompt_version(valid_data: dict, tmp_path: Path) -> None:
    transcript_path = tmp_path / "transcript.md"
    transcript_path.write_text(
        """---
id: discussion-test
---
# Document 1
decided to use the small schema
""",
        encoding="utf-8",
    )
    provider = RecordingProvider(valid_data)

    run_dir = run_distillation(
        transcript_path,
        tmp_path / "runs",
        provider=provider,
        prompt_version="distillation-v2",
    )

    metadata = json.loads((run_dir / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["prompt_version"] == "distillation-v2"

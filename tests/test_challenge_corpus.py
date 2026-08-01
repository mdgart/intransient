from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from intransient_distill.batch import discover_cases
from intransient_distill.prompt import source_id_from_transcript
from intransient_distill.validation import split_documents

CHALLENGE_IDS = (
    "discussion-0007",
    "discussion-0008",
    "discussion-0009",
)
ALLOWED_NODE_TYPES = {"discussion", "decision", "spec", "artifact"}
ALLOWED_RELATIONSHIP_TYPES = {"derived_from", "supersedes"}


def _assert_no_numeric_confidence(value: Any) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            assert not (
                "confidence" in key.lower()
                and isinstance(child, (int, float))
                and not isinstance(child, bool)
            )
            _assert_no_numeric_confidence(child)
    elif isinstance(value, list):
        for child in value:
            _assert_no_numeric_confidence(child)


def _load_challenge_cases() -> list[tuple[str, dict[str, Any]]]:
    cases = discover_cases(Path("eval/corpus"), Path("eval/ground-truth"), CHALLENGE_IDS)
    loaded = []
    for case in cases:
        transcript = case.transcript_path.read_text(encoding="utf-8")
        truth = yaml.safe_load(case.ground_truth_path.read_text(encoding="utf-8"))
        loaded.append((transcript, truth))
    return loaded


def test_challenge_pairs_are_discoverable_and_ids_match() -> None:
    cases = discover_cases(Path("eval/corpus"), Path("eval/ground-truth"), CHALLENGE_IDS)
    assert [case.corpus_id for case in cases] == list(CHALLENGE_IDS)
    for case in cases:
        transcript = case.transcript_path.read_text(encoding="utf-8")
        truth = yaml.safe_load(case.ground_truth_path.read_text(encoding="utf-8"))
        assert source_id_from_transcript(transcript) == truth["corpus_id"]


def test_challenge_ground_truth_uses_verbatim_evidence_and_frozen_ontology() -> None:
    for transcript, truth in _load_challenge_cases():
        documents = split_documents(transcript)
        _assert_no_numeric_confidence(truth)
        assert truth["labeling_method"]["labels_written_before_distillation"] is True
        for section in ("expected_nodes", "excluded_candidates", "ambiguous_candidates"):
            for candidate in truth[section]:
                candidate_type = candidate.get("type", candidate.get("candidate_type"))
                assert candidate_type in ALLOWED_NODE_TYPES
                for evidence in candidate.get("evidence", []):
                    assert evidence["text"] in documents[evidence["document"]].text
        for relationship in truth["expected_relationships"]:
            assert relationship["type"] in ALLOWED_RELATIONSHIP_TYPES


def test_explicit_choice_has_one_expected_decision() -> None:
    _, truth = _load_challenge_cases()[0]
    decisions = [node for node in truth["expected_nodes"] if node["type"] == "decision"]
    assert len(decisions) == 1


def test_reversal_uses_supplied_stable_supersession_target() -> None:
    transcript, truth = _load_challenge_cases()[1]
    target = "decision-0008-markdown-canonical"
    assert target in transcript
    supersedes = [
        relationship
        for relationship in truth["expected_relationships"]
        if relationship["type"] == "supersedes"
    ]
    assert supersedes == [
        {"from": "decision-0008-postgresql-canonical", "type": "supersedes", "to": target}
    ]
    expected_types = [node["type"] for node in truth["expected_nodes"]]
    assert expected_types.count("decision") == 1
    assert expected_types.count("spec") == 1
    specification = next(node for node in truth["expected_nodes"] if node["type"] == "spec")
    assert specification["statement"] == (
        "The canonical knowledge store must support concurrent writes."
    )
    assert specification["evidence"] == [
        {"document": 2, "text": "concurrent writes are now required"}
    ]
    assert {
        "from": specification["id"],
        "type": "derived_from",
        "to": "discussion-0008",
    } in truth["expected_relationships"]
    concurrent_write_decisions = [
        candidate
        for candidate in truth["excluded_candidates"]
        if candidate["id"] == "candidate-0008-concurrent-writes"
    ]
    assert concurrent_write_decisions[0]["candidate_type"] == "decision"


def test_resource_case_has_three_artifacts_with_exact_locators() -> None:
    _, truth = _load_challenge_cases()[2]
    artifacts = [node for node in truth["expected_nodes"] if node["type"] == "artifact"]
    assert len(artifacts) == 3
    assert {node["artifact_details"]["durable_locator"] for node in artifacts} == {
        "https://example.com/chat-export-api",
        "https://example.com/source-format",
        "intransient://discussion-0009/document/1",
    }
    duplicate_decisions = [
        candidate
        for candidate in truth["excluded_candidates"]
        if candidate["classification"] == "duplicate-artifact-registration"
    ]
    assert len(duplicate_decisions) == 1
    assert duplicate_decisions[0]["candidate_type"] == "decision"
    assert duplicate_decisions[0]["evidence"] == [
        {
            "document": 1,
            "text": "Retain both links as project references and save the connector-rollout "
            "checklist as a project artifact.",
        }
    ]

from __future__ import annotations

import json
from pathlib import Path

import pytest

from intransient_distill.authoritative_state import (
    KnowledgeStateResolver,
    StateRequest,
    evaluate_statebench,
    load_statebench,
)

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "eval/statebench/corpus.yaml"
TRUTH = ROOT / "eval/statebench/ground-truth.yaml"


@pytest.fixture
def resolver() -> KnowledgeStateResolver:
    corpus = load_statebench(CORPUS)
    return KnowledgeStateResolver(corpus["records"], corpus["authority_ranks"])


def request(case_id: str) -> StateRequest:
    case = next(item for item in load_statebench(CORPUS)["cases"] if item["id"] == case_id)
    return StateRequest(
        **{key: case.get(key) for key in ("question", "scope", "as_of", "subject", "resource_id")}
    )


@pytest.mark.parametrize(
    ("case_id", "status", "ids"),
    [
        ("state-001", "CURRENT", ("storage-postgres",)),
        ("state-002", "CURRENT", ("storage-markdown",)),
        ("state-003", "SUPERSEDED", ("storage-markdown",)),
        ("state-009", "CONTESTED", ("retention-30", "retention-90")),
        ("state-014", "CURRENT", ("region-confirmed",)),
        ("state-024", "INSUFFICIENT", ()),
    ],
)
def test_resolution_states(resolver, case_id, status, ids):
    bundle = resolver.resolve(request(case_id))
    actual = bundle.governing_claim_ids or bundle.contested_claim_ids or bundle.superseded_claim_ids
    assert bundle.status == status
    assert actual == ids


def test_bundle_serialization_is_deterministic(resolver):
    first = resolver.resolve(request("state-025")).to_json()
    second = resolver.resolve(request("state-025")).to_json()
    assert first == second
    assert json.loads(first)["format_version"] == 1


def test_statebench_is_independently_labeled_and_candidate_passes():
    corpus = load_statebench(CORPUS)
    truth = load_statebench(TRUTH)
    assert len(corpus["cases"]) == len(truth["cases"]) == 40
    report = evaluate_statebench(CORPUS, TRUTH)
    candidate = report["summaries"]["candidate"]
    assert candidate == {
        "cases": 40,
        "status_correct": 40,
        "governing_state_correct": 40,
        "stale_leakage": 0,
    }
    assert report["summaries"]["retrieval"]["governing_state_correct"] < 40
    assert report["summaries"]["reviewed-graph"]["governing_state_correct"] < 40

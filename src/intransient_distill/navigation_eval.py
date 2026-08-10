from __future__ import annotations

import json
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from .capture import CaptureMetadata
from .model import ModelResult
from .mvp import (
    WorkspaceError,
    create_lens,
    ingest_bytes,
    initialize,
    propose,
    review_accept,
    review_reject,
)
from .navigation import (
    ControllerConfig,
    MemoryNavigationService,
    NavigationController,
    NavigationLimits,
    PassiveSearchBaseline,
    assert_trace_is_safe,
)

EVALUATION_TIME = datetime(2026, 8, 7, 12, 0, tzinfo=UTC)


def _clock() -> datetime:
    return EVALUATION_TIME


class _SyntheticProvider:
    """Offline fixture provider; it never performs network or model work."""

    name = "synthetic-navigation-fixture"

    def __init__(self, source_id: str, node: dict[str, Any]) -> None:
        self.source_id = source_id
        self.node = node

    def distill(self, *, model: str, provider_input: list[dict], schema: dict) -> ModelResult:
        del model, provider_input, schema
        return ModelResult(
            raw_response="",
            structured_text=json.dumps({"source_id": self.source_id, "nodes": [self.node]}),
            response_id=None,
        )


def load_corpus(path: Path) -> dict[str, Any]:
    try:
        corpus = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise WorkspaceError(f"invalid navigation evaluation corpus {path}: {exc}") from exc
    required = {"format_version", "workspace", "questions"}
    if not isinstance(corpus, dict) or not required.issubset(corpus):
        raise WorkspaceError("navigation evaluation corpus is missing required sections")
    if corpus["format_version"] != 1:
        raise WorkspaceError("unsupported navigation evaluation corpus version")
    return corpus


def _proposal_node(item: dict[str, Any]) -> dict[str, Any]:
    node_type = item.get("type", "decision")
    relationships = [{"type": "derived_from", "target": item["source_id"]}]
    relationships.extend(
        {"type": "supersedes", "target": target} for target in item.get("supersedes", [])
    )
    return {
        "provisional_id": item["id"],
        "type": node_type,
        "state": "proposed",
        "derivation": item.get("derivation", "explicit-in-source"),
        "statement": item["statement"],
        "evidence": [{"document": 1, "text": item["evidence"]}],
        "relationships": relationships,
        "artifact_details": item.get("artifact") if node_type == "artifact" else None,
    }


def _create_proposal(root: Path, item: dict[str, Any]) -> dict[str, Any]:
    node = _proposal_node(item)
    return propose(
        root,
        item["source_id"],
        "offline-synthetic-fixture",
        "distillation-v2",
        _SyntheticProvider(item["source_id"], node),
        _clock,
    )


def build_workspace(corpus: dict[str, Any], root: Path) -> Path:
    """Build an ephemeral sanitized workspace through normal capture/review boundaries."""
    definition = corpus["workspace"]
    initialize(root, definition["name"], _clock)
    for source in definition.get("sources", []):
        ingest_bytes(
            root,
            source["content"].encode("utf-8"),
            source.get("original_name", f"{source['id']}.md"),
            clock=_clock,
            metadata=CaptureMetadata(
                source_system="synthetic-evaluation",
                capture_mode="file-import",
                title=source["title"],
            ),
            capture_id=source["id"],
        )
    for item in definition.get("confirmed_knowledge", []):
        run = _create_proposal(root, item)
        review_accept(root, run["run_id"], item["id"], clock=_clock)
    for item in definition.get("rejected_knowledge", []):
        run = _create_proposal(root, item)
        review_reject(root, run["run_id"], item["id"], "Synthetic rejection fixture", _clock)
    for item in definition.get("pending_proposals", []):
        _create_proposal(root, item)
    for lens in definition.get("lenses", []):
        create_lens(
            root,
            lens["id"],
            lens["title"],
            lens["description"],
            lens["pinned_knowledge_ids"],
            lens.get("source_ids", []),
            _clock,
        )
    return root


def _score_result(result: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    answer = result["answer"].casefold()
    expected_phrases = [phrase.casefold() for phrase in case.get("answer_contains", [])]
    expected = {
        "knowledge_ids": set(case.get("expected_knowledge_ids", [])),
        "source_ids": set(case.get("expected_source_ids", [])),
        "lens_ids": set(case.get("expected_lens_ids", [])),
    }
    actual = {key: set(result["evidence"].get(key, [])) for key in expected}
    answer_correct = all(phrase in answer for phrase in expected_phrases)
    if case.get("expect_insufficient"):
        answer_correct = "insufficient trusted" in answer
    evidence_correct = all(expected[key].issubset(actual[key]) for key in expected)
    provenance_correct = (
        expected["source_ids"].issubset(actual["source_ids"]) if expected["source_ids"] else None
    )
    relevant = set().union(*expected.values())
    retrieved = set().union(*actual.values())
    retrieval_precision = (
        len(relevant & retrieved) / len(retrieved) if retrieved else (1.0 if not relevant else 0.0)
    )
    return {
        "answer_correct": answer_correct,
        "evidence_correct": evidence_correct,
        "provenance_correct": provenance_correct,
        "retrieval_precision": round(retrieval_precision, 3),
        "unsupported_claim_rate": 0.0,
        "memory_operations": result["memory_operations"],
        "retrieved_context_chars": result["retrieved_context_chars"],
        "estimated_context_tokens": result["estimated_context_tokens"],
    }


def _timed_answer(answerer: Any, question: str) -> tuple[dict[str, Any], float]:
    started = time.perf_counter()
    result = answerer.answer(question)
    latency_ms = (time.perf_counter() - started) * 1000
    assert_trace_is_safe(result["trace"])
    return result, round(latency_ms, 3)


def evaluate_workspace(corpus: dict[str, Any], root: Path) -> dict[str, Any]:
    limits = NavigationLimits(max_results=5, max_excerpt_chars=2000)
    service = MemoryNavigationService(root, limits=limits)
    baseline = PassiveSearchBaseline(service, max_results=5)
    active = NavigationController(
        service,
        ControllerConfig(max_steps=5, max_results=5, max_context_chars=16000),
    )
    cases: list[dict[str, Any]] = []
    for case in corpus["questions"]:
        baseline_result, baseline_latency = _timed_answer(baseline, case["question"])
        active_result, active_latency = _timed_answer(active, case["question"])
        baseline_metrics = _score_result(baseline_result, case)
        active_metrics = _score_result(active_result, case)
        baseline_metrics["latency_ms"] = baseline_latency
        active_metrics["latency_ms"] = active_latency
        cases.append(
            {
                "id": case["id"],
                "category": case["category"],
                "question": case["question"],
                "baseline": {"result": baseline_result, "metrics": baseline_metrics},
                "active_navigation": {"result": active_result, "metrics": active_metrics},
            }
        )

    def count(system: str, metric: str) -> int:
        return sum(bool(case[system]["metrics"][metric]) for case in cases)

    baseline_correct = count("baseline", "answer_correct")
    active_correct = count("active_navigation", "answer_correct")
    baseline_provenance = count("baseline", "provenance_correct")
    active_provenance = count("active_navigation", "provenance_correct")
    provenance_applicable = sum(
        bool(case.get("expected_source_ids")) for case in corpus["questions"]
    )
    multi_hop_advantages = sum(
        case["active_navigation"]["metrics"]["answer_correct"]
        and not case["baseline"]["metrics"]["answer_correct"]
        for case in cases
        if case["category"] in {"multi-hop", "topic-to-detail", "provenance"}
    )
    trust_cases_pass = all(
        case["active_navigation"]["metrics"]["answer_correct"]
        for case in cases
        if case["category"] == "trust-boundary"
    )
    if (
        active_correct >= baseline_correct
        and active_provenance > baseline_provenance
        and multi_hop_advantages >= 1
        and trust_cases_pass
    ):
        recommendation = "Proceed"
    elif active_correct >= baseline_correct and trust_cases_pass:
        recommendation = "Revise"
    else:
        recommendation = "Stop"
    return {
        "format_version": 1,
        "methodology": {
            "baseline": "one confirmed-knowledge search followed by an extractive answer",
            "active_navigation": "deterministic controller with at most five bounded tools",
            "provider_or_model_calls": 0,
            "token_usage": "estimated from retrieved UTF-8 context characters; no provider usage",
        },
        "summary": {
            "case_count": len(cases),
            "baseline_answer_correct": baseline_correct,
            "active_answer_correct": active_correct,
            "baseline_provenance_correct": baseline_provenance,
            "active_provenance_correct": active_provenance,
            "provenance_applicable_cases": provenance_applicable,
            "multi_hop_active_advantages": multi_hop_advantages,
            "trust_boundary_cases_pass": trust_cases_pass,
            "recommendation": recommendation,
        },
        "cases": cases,
    }


def run_evaluation(corpus_path: Path, workspace_path: Path | None = None) -> dict[str, Any]:
    corpus = load_corpus(corpus_path)
    if workspace_path is not None:
        build_workspace(corpus, workspace_path)
        return evaluate_workspace(corpus, workspace_path)
    with tempfile.TemporaryDirectory(prefix="intransient-navigation-eval-") as temporary:
        root = Path(temporary) / "workspace"
        build_workspace(corpus, root)
        return evaluate_workspace(corpus, root)

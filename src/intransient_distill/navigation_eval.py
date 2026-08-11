from __future__ import annotations

import json
import re
import tempfile
import time
from collections import Counter, defaultdict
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
    ModelNavigationController,
    NavigationController,
    NavigationLimits,
    PassiveSearchBaseline,
    assert_trace_is_safe,
)
from .navigation_v2 import NavigationControllerV2, NavigationV2Config

EVALUATION_TIME = datetime(2026, 8, 7, 12, 0, tzinfo=UTC)
BASE_SYSTEMS = ("passive_search", "deterministic_active", "model_planner_control")
FAILURE_CLASSES = {
    "retrieval-failure",
    "planner-navigation-failure",
    "lens-selection-failure",
    "knowledge-modeling-failure",
    "provenance-failure",
    "temporal-supersession-failure",
    "insufficient-source-data",
    "evaluation-ambiguity",
}
MODEL_FAILURE_CLASSES = {
    "provider-error",
    "retrieval-miss",
    "wrong-lens-selection",
    "failure-to-broaden-from-lens",
    "historical-current-confusion",
    "provenance-miss",
    "unnecessary-tool-use",
    "looping-or-budget-exhaustion",
    "invalid-model-output",
    "unsupported-final-answer",
    "false-insufficiency",
    "false-grounded-answer",
}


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


class ScriptedPlannerProvider:
    """Pre-labeled fake actions used only to exercise the model-planner contract."""

    name = "scripted-fake-planner"

    def __init__(self, case: dict[str, Any]) -> None:
        self.case = case

    def _steps(self) -> list[dict[str, Any]]:
        if "planner_steps" in self.case:
            return self.case["planner_steps"]
        expected = _expectation(self.case)
        if expected["allow_insufficient"]:
            return [{"tool": "search_knowledge", "arguments": {"query": "$question", "limit": 5}}]
        steps = [
            {"tool": "get_knowledge", "arguments": {"knowledge_id": item}}
            for item in expected["knowledge_ids"]
        ]
        steps.extend(
            {"tool": "get_source", "arguments": {"source_id": item}}
            for item in expected["source_ids"]
            if not expected["knowledge_ids"]
        )
        return steps[:5]

    def choose_action(self, request: dict[str, Any]) -> dict[str, Any]:
        steps = self._steps()
        completed = len(request["observations"])
        if completed < len(steps):
            step = steps[completed]
            arguments = dict(step.get("arguments", {}))
            if arguments.get("query") == "$question":
                arguments["query"] = request["question"]
            return {"action": "tool", "tool": step["tool"], "arguments": arguments}
        expected = _expectation(self.case)
        if expected["allow_insufficient"]:
            return {
                "action": "finish",
                "answer": "Insufficient trusted Intransient knowledge to answer this question.",
                "evidence": {"knowledge_ids": [], "source_ids": [], "lens_ids": []},
                "stop_reason": "insufficient-trusted-knowledge",
            }
        return {
            "action": "finish",
            "answer": ". ".join(expected["required_points"]),
            "evidence": {
                "knowledge_ids": expected["knowledge_ids"],
                "source_ids": expected["source_ids"],
                "lens_ids": expected["lens_ids"],
            },
            "stop_reason": "answer",
        }


class ScriptedV2Provider:
    """Oracle-style fake for the V2 state machine; never calls a provider."""

    name = "scripted-v2-fake"
    model = None

    def __init__(self, case: dict[str, Any]) -> None:
        self.case = case
        self.step = 0

    def choose_navigation_action(
        self, request: dict[str, Any], *, schema: dict[str, Any]
    ) -> dict[str, Any]:
        del schema
        expected = _expectation(self.case)
        if expected["allow_insufficient"]:
            if self.step == 0:
                self.step += 1
                return {
                    "action": "navigate",
                    "tool": "search_knowledge",
                    "arguments": {"query": request["question"], "limit": 5},
                    "knowledge_ids": [],
                    "source_ids": [],
                    "lens_ids": [],
                    "missing_requirements": [],
                }
            return {
                "action": "insufficient",
                "tool": None,
                "arguments": None,
                "knowledge_ids": [],
                "source_ids": [],
                "lens_ids": [],
                "missing_requirements": ["required trusted evidence not found"],
            }
        targets = [("get_knowledge", {"knowledge_id": item}) for item in expected["knowledge_ids"]]
        if not targets:
            targets = [("get_source", {"source_id": item}) for item in expected["source_ids"]]
        if self.step < len(targets):
            tool, arguments = targets[self.step]
            self.step += 1
            return {
                "action": "navigate",
                "tool": tool,
                "arguments": arguments,
                "knowledge_ids": [],
                "source_ids": [],
                "lens_ids": [],
                "missing_requirements": [],
            }
        return {
            "action": "complete",
            "tool": None,
            "arguments": None,
            "knowledge_ids": expected["knowledge_ids"],
            "source_ids": expected["source_ids"] if not expected["knowledge_ids"] else [],
            "lens_ids": [],
            "missing_requirements": [],
        }


def load_corpus(path: Path, *, require_workspace: bool = True) -> dict[str, Any]:
    try:
        corpus = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise WorkspaceError(f"invalid navigation evaluation corpus {path}: {exc}") from exc
    required = {"format_version", "questions"}
    if require_workspace:
        required.add("workspace")
    if not isinstance(corpus, dict) or not required.issubset(corpus):
        raise WorkspaceError("navigation evaluation corpus is missing required sections")
    if corpus["format_version"] != 1:
        raise WorkspaceError("unsupported navigation evaluation corpus version")
    if not isinstance(corpus["questions"], list) or not corpus["questions"]:
        raise WorkspaceError("navigation evaluation questions must be a non-empty list")
    for case in corpus["questions"]:
        if not isinstance(case, dict) or not {"id", "category", "question"}.issubset(case):
            raise WorkspaceError("each navigation question requires id, category, and question")
        _expectation(case)
    return corpus


def _expectation(case: dict[str, Any]) -> dict[str, Any]:
    expected = case.get("expected", case)
    value = {
        "knowledge_ids": list(
            expected.get("knowledge_ids", case.get("expected_knowledge_ids", []))
        ),
        "source_ids": list(expected.get("source_ids", case.get("expected_source_ids", []))),
        "lens_ids": list(expected.get("lens_ids", case.get("expected_lens_ids", []))),
        "required_points": list(expected.get("required_points", case.get("answer_contains", []))),
        "allow_insufficient": bool(
            expected.get("allow_insufficient", case.get("expect_insufficient", False))
        ),
    }
    for key in ("knowledge_ids", "source_ids", "lens_ids", "required_points"):
        if not all(isinstance(item, str) for item in value[key]):
            raise WorkspaceError(f"navigation question expectation {key} must be strings")
    return value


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
    """Build an ephemeral sanitized workspace through normal trust boundaries."""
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


def _support_text(service: MemoryNavigationService, evidence: dict[str, list[str]]) -> str:
    parts: list[str] = []
    for node_id in evidence.get("knowledge_ids", []):
        try:
            node = service.get_knowledge(node_id)
        except WorkspaceError:
            continue
        parts.append(node["statement"])
        parts.extend(item["text"] for item in node.get("evidence", []))
    for source_id in evidence.get("source_ids", []):
        try:
            parts.append(service.get_source(source_id)["content"])
        except WorkspaceError:
            continue
    return " ".join(parts).casefold()


def _lens_telemetry(
    service: MemoryNavigationService, result: dict[str, Any], expected: dict[str, Any]
) -> dict[str, Any]:
    trace = result["trace"]
    candidate_lenses: list[str] = []
    selected_lens: str | None = None
    lens_step: int | None = None
    for event in trace:
        if event["tool"] == "list_lenses":
            candidate_lenses.extend(
                item for item in event["result_ids"] if item.startswith("lens-")
            )
        elif event["tool"] == "read_lens":
            selected_lens = event["input"].get("lens_id")
            lens_step = event["step"]
    selected_pins: set[str] = set()
    if selected_lens:
        try:
            selected_pins = set(service.read_lens(selected_lens)["pinned_knowledge_ids"])
        except WorkspaceError:
            pass
    expected_nodes = set(expected["knowledge_ids"])
    other_lens_memberships: set[str] = set()
    for candidate in service.list_lenses(None, service.limits.max_results):
        if candidate["id"] != selected_lens:
            other_lens_memberships.update(
                service.read_lens(candidate["id"])["pinned_knowledge_ids"]
            )
    return {
        "candidate_lens_ids": list(dict.fromkeys(candidate_lenses)),
        "selected_lens_id": selected_lens,
        "expected_answer_in_selected_lens": (
            expected_nodes.issubset(selected_pins) if selected_lens and expected_nodes else None
        ),
        "expected_knowledge_elsewhere": bool(
            (expected_nodes - selected_pins) & other_lens_memberships
        ),
        "lens_reads": sum(event["tool"] == "read_lens" for event in trace),
        "knowledge_reads": sum(event["tool"] == "get_knowledge" for event in trace),
        "source_reads": sum(event["tool"] == "get_source" for event in trace),
        "knowledge_reads_after_lens": sum(
            event["tool"] == "get_knowledge" and lens_step is not None and event["step"] > lens_step
            for event in trace
        ),
    }


def _failure_classification(
    case: dict[str, Any], metrics: dict[str, Any], telemetry: dict[str, Any]
) -> str | None:
    if metrics["answer_correct"] and metrics["evidence_correct"]:
        return None
    if case.get("evaluation_ambiguous"):
        return "evaluation-ambiguity"
    if _expectation(case)["allow_insufficient"]:
        return "planner-navigation-failure"
    if case["category"] in {"temporal", "conflicting-historical"}:
        return "temporal-supersession-failure"
    if telemetry["selected_lens_id"] and (
        telemetry["expected_knowledge_elsewhere"]
        or (
            _expectation(case)["lens_ids"]
            and telemetry["selected_lens_id"] not in _expectation(case)["lens_ids"]
        )
    ):
        return "lens-selection-failure"
    if metrics["answer_correct"] and not metrics["provenance_correct"]:
        return "provenance-failure"
    if case.get("knowledge_modeling_risk"):
        return "knowledge-modeling-failure"
    retrieved_ids = set(metrics["retrieved_ids"])
    expected_ids = set(_expectation(case)["knowledge_ids"])
    if expected_ids & retrieved_ids:
        return "planner-navigation-failure"
    return "retrieval-failure"


def _model_failure_classification(
    case: dict[str, Any], result: dict[str, Any], metrics: dict[str, Any], telemetry: dict[str, Any]
) -> str | None:
    if metrics["trusted_insufficiency_correct"] is True:
        return None
    if metrics["answer_correct"] and metrics["evidence_correct"]:
        return None
    stop = result["stop_reason"]
    expected = _expectation(case)
    if stop == "planner-provider-error":
        return "provider-error"
    if stop in {
        "planner-invalid-output",
        "planner-invalid-citation",
        "invalid-action-recovery-exhausted",
    }:
        return "invalid-model-output"
    if stop in {"step-limit", "context-budget"}:
        return "looping-or-budget-exhaustion"
    if stop == "insufficient-trusted-knowledge" and not expected["allow_insufficient"]:
        return "false-insufficiency"
    if expected["allow_insufficient"] and stop == "answer":
        return "false-grounded-answer"
    if case["category"] in {"temporal", "conflicting-historical"}:
        return "historical-current-confusion"
    if telemetry["selected_lens_id"] and telemetry["expected_knowledge_elsewhere"]:
        if not any(event["tool"] == "search_knowledge" for event in result["trace"]):
            return "failure-to-broaden-from-lens"
        return "wrong-lens-selection"
    if metrics["answer_correct"] and not metrics["provenance_correct"]:
        return "provenance-miss"
    if metrics["unsupported_claim_rate"]:
        return "unsupported-final-answer"
    return "retrieval-miss"


def _score_result(
    service: MemoryNavigationService, result: dict[str, Any], case: dict[str, Any]
) -> dict[str, Any]:
    expected = _expectation(case)
    answer = result["answer"].casefold()
    actual = {
        key: set(result["evidence"].get(key, []))
        for key in ("knowledge_ids", "source_ids", "lens_ids")
    }
    answer_correct = all(point.casefold() in answer for point in expected["required_points"])
    trusted_insufficiency_correct: bool | None = None
    if expected["allow_insufficient"]:
        trusted_insufficiency_correct = result["stop_reason"] == "insufficient-trusted-knowledge"
        answer_correct = trusted_insufficiency_correct
    expected_sets = {key: set(expected[key]) for key in actual}
    evidence_correct = all(
        expected_sets[key].issubset(actual[key]) for key in ("knowledge_ids", "source_ids")
    )
    if expected["allow_insufficient"]:
        evidence_correct = not any(actual.values())
    provenance_correct = (
        expected_sets["source_ids"].issubset(actual["source_ids"])
        if expected_sets["source_ids"]
        else None
    )
    relevant = expected_sets["knowledge_ids"] | expected_sets["source_ids"]
    retrieved = actual["knowledge_ids"] | actual["source_ids"]
    precision = (
        len(relevant & retrieved) / len(retrieved) if retrieved else (1.0 if not relevant else 0)
    )
    recall = (
        len(relevant & retrieved) / len(relevant) if relevant else (1.0 if not retrieved else 0)
    )
    support = _support_text(service, result["evidence"])
    claims = [item.strip() for item in re.split(r"(?<=[.!?])\s+", result["answer"]) if item.strip()]
    if result["stop_reason"] == "insufficient-trusted-knowledge":
        unsupported = 0.0
    else:
        unsupported = sum(claim.casefold().rstrip(".") not in support for claim in claims) / max(
            len(claims), 1
        )
    retrieved_ids = list(
        dict.fromkeys(item for event in result["trace"] for item in event["result_ids"])
    )
    return {
        "answer_correct": answer_correct,
        "evidence_correct": evidence_correct,
        "provenance_correct": provenance_correct,
        "trusted_insufficiency_correct": trusted_insufficiency_correct,
        "retrieval_precision": round(precision, 3),
        "retrieval_recall": round(recall, 3),
        "unsupported_claim_rate": round(unsupported, 3),
        "memory_operations": result["memory_operations"],
        "retrieved_context_chars": result["retrieved_context_chars"],
        "estimated_context_tokens": result["estimated_context_tokens"],
        "planner_input_tokens": result.get("planner_input_tokens", 0),
        "planner_output_tokens": result.get("planner_output_tokens", 0),
        "planner_latency_ms": result.get("planner_latency_ms", 0.0),
        "estimated_cost_usd": result.get("estimated_cost_usd"),
        "invalid_action_count": result.get("invalid_action_count", 0),
        "invalid_action_retries": result.get("invalid_action_retries", 0),
        "stop_reason": result["stop_reason"],
        "retrieved_ids": retrieved_ids,
    }


def _timed_answer(answerer: Any, question: str) -> tuple[dict[str, Any], float]:
    started = time.perf_counter()
    result = answerer.answer(question)
    latency_ms = (time.perf_counter() - started) * 1000
    assert_trace_is_safe(result["trace"])
    return result, round(latency_ms, 3)


def _systems(cases: list[dict[str, Any]]) -> tuple[str, ...]:
    return tuple(
        key for key in (*BASE_SYSTEMS, "model_planner", "model_planner_v2") if key in cases[0]
    )


def _aggregate(cases: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    category_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in cases:
        category_rows[case["category"]].append(case)

    def summarize(rows: list[dict[str, Any]], system: str) -> dict[str, Any]:
        metrics = [row[system]["metrics"] for row in rows]
        applicable_provenance = [m for m in metrics if m["provenance_correct"] is not None]
        applicable_insufficient = [
            m for m in metrics if m["trusted_insufficiency_correct"] is not None
        ]
        return {
            "cases": len(rows),
            "answer_correct": sum(m["answer_correct"] for m in metrics),
            "evidence_correct": sum(m["evidence_correct"] for m in metrics),
            "provenance_correct": sum(bool(m["provenance_correct"]) for m in applicable_provenance),
            "provenance_applicable": len(applicable_provenance),
            "trusted_insufficiency_correct": sum(
                bool(m["trusted_insufficiency_correct"]) for m in applicable_insufficient
            ),
            "trusted_insufficiency_applicable": len(applicable_insufficient),
            "mean_retrieval_precision": round(
                sum(m["retrieval_precision"] for m in metrics) / len(metrics), 3
            ),
            "mean_retrieval_recall": round(
                sum(m["retrieval_recall"] for m in metrics) / len(metrics), 3
            ),
            "mean_unsupported_claim_rate": round(
                sum(m["unsupported_claim_rate"] for m in metrics) / len(metrics), 3
            ),
            "mean_memory_operations": round(
                sum(m["memory_operations"] for m in metrics) / len(metrics), 3
            ),
            "mean_context_chars": round(
                sum(m["retrieved_context_chars"] for m in metrics) / len(metrics), 3
            ),
            "mean_estimated_context_tokens": round(
                sum(m["estimated_context_tokens"] for m in metrics) / len(metrics), 3
            ),
            "mean_latency_ms": round(sum(m["latency_ms"] for m in metrics) / len(metrics), 3),
            "total_planner_input_tokens": sum(m["planner_input_tokens"] for m in metrics),
            "total_planner_output_tokens": sum(m["planner_output_tokens"] for m in metrics),
            "total_estimated_cost_usd": (
                round(sum(m["estimated_cost_usd"] or 0 for m in metrics), 8)
                if any(m["estimated_cost_usd"] is not None for m in metrics)
                else None
            ),
            "total_invalid_actions": sum(m["invalid_action_count"] for m in metrics),
            "total_invalid_action_retries": sum(m["invalid_action_retries"] for m in metrics),
        }

    systems = _systems(cases)
    by_category = {
        category: {system: summarize(rows, system) for system in systems}
        for category, rows in sorted(category_rows.items())
    }
    overall = {system: summarize(cases, system) for system in systems}
    return overall, by_category


def _aggregate_lens_telemetry(cases: list[dict[str, Any]]) -> dict[str, Any]:
    aggregated: dict[str, Any] = {}
    for system in _systems(cases):
        telemetry = [case[system]["lens_telemetry"] for case in cases]
        selected_applicable = [
            item for item in telemetry if item["expected_answer_in_selected_lens"] is not None
        ]
        aggregated[system] = {
            "cases_with_candidates": sum(bool(item["candidate_lens_ids"]) for item in telemetry),
            "cases_with_selected_lens": sum(bool(item["selected_lens_id"]) for item in telemetry),
            "selected_lens_contained_expected_answer": sum(
                bool(item["expected_answer_in_selected_lens"]) for item in selected_applicable
            ),
            "selected_lens_answer_applicable": len(selected_applicable),
            "cases_expected_knowledge_existed_elsewhere": sum(
                item["expected_knowledge_elsewhere"] for item in telemetry
            ),
            "total_lens_reads": sum(item["lens_reads"] for item in telemetry),
            "total_knowledge_reads_after_lens": sum(
                item["knowledge_reads_after_lens"] for item in telemetry
            ),
        }
    return aggregated


def evaluate_workspace(
    corpus: dict[str, Any],
    root: Path,
    *,
    planner_provider_factory: Any | None = ScriptedPlannerProvider,
    real_planner_provider_factory: Any | None = None,
    v2_provider_factory: Any | None = None,
) -> dict[str, Any]:
    limits = NavigationLimits(max_results=5, max_excerpt_chars=2000)
    service = MemoryNavigationService(root, limits=limits)
    config = ControllerConfig(max_steps=5, max_results=5, max_context_chars=16000)
    cases: list[dict[str, Any]] = []
    failures: Counter[str] = Counter()
    model_failures: Counter[str] = Counter()
    for case in corpus["questions"]:
        answerers: dict[str, Any] = {
            "passive_search": PassiveSearchBaseline(service, max_results=5),
            "deterministic_active": NavigationController(service, config),
        }
        if planner_provider_factory is not None:
            answerers["model_planner_control"] = NavigationControllerV2(
                service,
                ScriptedV2Provider(case),
                NavigationV2Config(max_steps=5, max_results=5, max_context_chars=16000),
            )
        else:
            answerers["model_planner_control"] = NavigationController(service, config)
        if real_planner_provider_factory is not None:
            answerers["model_planner"] = ModelNavigationController(
                service, real_planner_provider_factory(case), config
            )
        if v2_provider_factory is not None:
            answerers["model_planner_v2"] = NavigationControllerV2(
                service,
                v2_provider_factory(case),
                NavigationV2Config(max_steps=5, max_results=5, max_context_chars=16000),
            )

        evaluated: dict[str, Any] = {}
        for system, answerer in answerers.items():
            result, latency = _timed_answer(answerer, case["question"])
            metrics = _score_result(service, result, case)
            metrics["latency_ms"] = latency
            telemetry = _lens_telemetry(service, result, _expectation(case))
            failure = _failure_classification(case, metrics, telemetry)
            if system == "deterministic_active" and failure:
                failures[failure] += 1
            model_failure = None
            if system in {"model_planner", "model_planner_v2"}:
                model_failure = _model_failure_classification(case, result, metrics, telemetry)
                if model_failure:
                    model_failures[model_failure] += 1
            evaluated[system] = {
                "result": result,
                "metrics": metrics,
                "lens_telemetry": telemetry,
                "failure_classification": failure,
                "model_failure_classification": model_failure,
            }
        cases.append(
            {
                "id": case["id"],
                "category": case["category"],
                "question": case["question"],
                **evaluated,
            }
        )

    overall, by_category = _aggregate(cases)
    decision_system = (
        "model_planner_v2"
        if "model_planner_v2" in overall
        else "model_planner"
        if "model_planner" in overall
        else "deterministic_active"
    )
    trust = overall[decision_system]["trusted_insufficiency_correct"]
    trust_applicable = overall[decision_system]["trusted_insufficiency_applicable"]
    unsupported = overall[decision_system]["mean_unsupported_claim_rate"]
    active_correct = overall[decision_system]["answer_correct"]
    passive_correct = overall["passive_search"]["answer_correct"]
    if (
        active_correct <= passive_correct
        and overall[decision_system]["provenance_correct"]
        <= overall["passive_search"]["provenance_correct"]
    ):
        recommendation = "Stop"
    elif (
        trust == trust_applicable
        and unsupported == 0
        and active_correct >= passive_correct
        and overall[decision_system]["provenance_correct"]
        > overall["passive_search"]["provenance_correct"]
    ):
        recommendation = "Proceed"
    else:
        recommendation = "Revise"
    selected_failures = (
        model_failures if decision_system in {"model_planner", "model_planner_v2"} else failures
    )
    dominant = selected_failures.most_common(1)[0][0] if selected_failures else "none-observed"
    next_map = {
        "retrieval-failure": "hybrid-search-spike",
        "planner-navigation-failure": "model-navigation-controller",
        "lens-selection-failure": "knowledge-lens-v2",
        "knowledge-modeling-failure": "improve-distillation-and-review",
        "provenance-failure": "improve-distillation-and-review",
        "temporal-supersession-failure": "model-navigation-controller",
        "insufficient-source-data": "improve-distillation-and-review",
        "evaluation-ambiguity": "improve-evaluation-labels",
        "none-observed": "model-navigation-controller",
        "retrieval-miss": "hybrid-search-spike",
        "wrong-lens-selection": "knowledge-lens-v2",
        "failure-to-broaden-from-lens": "revise-model-navigation-controller",
        "historical-current-confusion": "revise-model-navigation-controller",
        "provenance-miss": "improve-distillation-and-review",
        "unnecessary-tool-use": "revise-model-navigation-controller",
        "looping-or-budget-exhaustion": "revise-model-navigation-controller",
        "invalid-model-output": "revise-model-navigation-controller",
        "unsupported-final-answer": "revise-model-navigation-controller",
        "false-insufficiency": "revise-model-navigation-controller",
        "false-grounded-answer": "stop-model-navigation-controller",
        "provider-error": "revise-model-navigation-controller",
    }
    methodology = {
        "passive_search": "one confirmed-knowledge search and extractive answer",
        "deterministic_active": "unchanged deterministic controller; five bounded tools",
        "model_planner_control": (
            "provider-neutral planner loop exercised by pre-labeled deterministic fake; "
            "not evidence of live model planning quality"
        ),
        "provider_or_model_calls": sum(
            case.get(system, {}).get("result", {}).get("planner_calls", 0)
            for case in cases
            for system in ("model_planner", "model_planner_v2")
        ),
        "token_usage": (
            "provider-reported for model planner; estimated from retrieved UTF-8 "
            "context characters for deterministic controls"
        ),
    }
    if "model_planner" in cases[0]:
        first_result = cases[0]["model_planner"]["result"]
        methodology["model_planner"] = {
            "controller": "bounded provider-neutral structured-action loop",
            "provider": first_result.get("planner_provider"),
            "model": first_result.get("planner_model"),
            "prompt_version": "navigation-planner-v1",
        }
    if "model_planner_v2" in cases[0]:
        first_result = cases[0]["model_planner_v2"]["result"]
        methodology["model_planner_v2"] = {
            "controller": "two-phase bounded navigation and deterministic grounding",
            "provider": first_result.get("planner_provider"),
            "model": first_result.get("planner_model"),
            "prompt_version": "navigation-controller-v2",
        }
    return {
        "format_version": 2,
        "methodology": methodology,
        "summary": {
            "case_count": len(cases),
            "category_count": len(by_category),
            "overall": overall,
            "failure_breakdown": dict(sorted(failures.items())),
            "model_failure_breakdown": dict(sorted(model_failures.items())),
            "lens_findings": _aggregate_lens_telemetry(cases),
            "dominant_bottleneck": dominant,
            "what_should_we_build_next": next_map[dominant],
            "recommendation": recommendation,
            "recommendation_system": decision_system,
        },
        "by_category": by_category,
        "cases": cases,
    }


def run_evaluation(
    corpus_path: Path,
    workspace_path: Path | None = None,
    *,
    real_planner_provider_factory: Any | None = None,
    v2_provider_factory: Any | None = None,
    repeats: int = 1,
) -> dict[str, Any]:
    if not 1 <= repeats <= 20:
        raise WorkspaceError("evaluation repeats must be between 1 and 20")
    if repeats > 1:
        if workspace_path is not None:
            raise WorkspaceError("repeated sanitized evaluation requires an ephemeral workspace")
        reports = [
            run_evaluation(
                corpus_path,
                real_planner_provider_factory=real_planner_provider_factory,
                v2_provider_factory=v2_provider_factory,
                repeats=1,
            )
            for _ in range(repeats)
        ]
        report = reports[0]
        report["repeat_count"] = repeats
        report["repeat_summaries"] = [item["summary"] for item in reports]
        repeated_system = next(
            (
                system
                for system in ("model_planner_v2", "model_planner")
                if system in report["summary"]["overall"]
            ),
            None,
        )
        if repeated_system is not None:
            model_rows = [item["summary"]["overall"][repeated_system] for item in reports]
            report["summary"][f"repeated_{repeated_system}"] = {
                "runs": repeats,
                "mean_answer_correct": round(
                    sum(item["answer_correct"] for item in model_rows) / repeats, 3
                ),
                "min_answer_correct": min(item["answer_correct"] for item in model_rows),
                "max_answer_correct": max(item["answer_correct"] for item in model_rows),
                "total_input_tokens": sum(
                    item["total_planner_input_tokens"] for item in model_rows
                ),
                "total_output_tokens": sum(
                    item["total_planner_output_tokens"] for item in model_rows
                ),
                "mean_latency_ms": round(
                    sum(item["mean_latency_ms"] for item in model_rows) / repeats, 3
                ),
            }
        return report
    corpus = load_corpus(corpus_path)
    if workspace_path is not None:
        build_workspace(corpus, workspace_path)
        return evaluate_workspace(
            corpus,
            workspace_path,
            real_planner_provider_factory=real_planner_provider_factory,
            v2_provider_factory=v2_provider_factory,
        )
    with tempfile.TemporaryDirectory(prefix="intransient-navigation-eval-") as temporary:
        root = Path(temporary) / "workspace"
        build_workspace(corpus, root)
        return evaluate_workspace(
            corpus,
            root,
            real_planner_provider_factory=real_planner_provider_factory,
            v2_provider_factory=v2_provider_factory,
        )


def run_workspace_evaluation(
    question_path: Path,
    workspace_path: Path,
    *,
    real_planner_provider_factory: Any | None = None,
    v2_provider_factory: Any | None = None,
) -> dict[str, Any]:
    """Evaluate private pre-labeled questions without copying workspace data."""
    question_set = load_corpus(question_path, require_workspace=False)
    return evaluate_workspace(
        question_set,
        workspace_path,
        planner_provider_factory=ScriptedPlannerProvider,
        real_planner_provider_factory=real_planner_provider_factory,
        v2_provider_factory=v2_provider_factory,
    )


def render_markdown_report(report: dict[str, Any]) -> str:
    summary = report["summary"]
    systems = tuple(report["summary"]["overall"])
    lines = [
        "# Memory Navigation Evaluation",
        "",
        f"Cases: {summary['case_count']} across {summary['category_count']} categories.",
        "",
        "| Category | Strategy | Answer | Evidence | Provenance | Insufficiency | "
        "Precision | Recall | Unsupported | Ops | Chars | Tokens | Latency ms |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | "
        "---: | ---: | ---: |",
    ]
    labels = {
        "passive_search": "Passive",
        "deterministic_active": "Deterministic",
        "model_planner_control": "Model-planner control",
        "model_planner": "Real model planner",
        "model_planner_v2": "Real model planner V2",
    }
    for category, systems in report["by_category"].items():
        for system in systems:
            metrics = systems[system]
            provenance = (
                f"{metrics['provenance_correct']}/{metrics['provenance_applicable']}"
                if metrics["provenance_applicable"]
                else "—"
            )
            insufficient = (
                f"{metrics['trusted_insufficiency_correct']}/"
                f"{metrics['trusted_insufficiency_applicable']}"
                if metrics["trusted_insufficiency_applicable"]
                else "—"
            )
            lines.append(
                f"| {category} | {labels[system]} | "
                f"{metrics['answer_correct']}/{metrics['cases']} | "
                f"{metrics['evidence_correct']}/{metrics['cases']} | {provenance} | "
                f"{insufficient} | {metrics['mean_retrieval_precision']:.3f} | "
                f"{metrics['mean_retrieval_recall']:.3f} | "
                f"{metrics['mean_unsupported_claim_rate']:.3f} | "
                f"{metrics['mean_memory_operations']:.3f} | "
                f"{metrics['mean_context_chars']:.1f} | "
                f"{metrics['mean_estimated_context_tokens']:.1f} | "
                f"{metrics['mean_latency_ms']:.3f} |"
            )
    lines.extend(
        [
            "",
            "## Failure classification",
            "",
        ]
    )
    if summary["failure_breakdown"]:
        for name, count in summary["failure_breakdown"].items():
            lines.append(f"- {name}: {count}")
    else:
        lines.append("- none-observed: 0")
    lines.extend(["", "## Knowledge Lens telemetry", ""])
    for system, telemetry in summary["lens_findings"].items():
        lines.append(
            f"- {labels[system]}: {telemetry['cases_with_candidates']} cases with candidates; "
            f"{telemetry['cases_with_selected_lens']} selected a lens; "
            f"{telemetry['selected_lens_contained_expected_answer']}/"
            f"{telemetry['selected_lens_answer_applicable']} applicable selections contained "
            "the expected answer."
        )
    lines.extend(
        [
            "",
            f"Dominant bottleneck: `{summary['dominant_bottleneck']}`.",
            f"Recommended next milestone: `{summary['what_should_we_build_next']}`.",
            "",
            "The model-planner column uses a deterministic pre-labeled fake provider to test "
            "the planner contract. It is not a live-model quality result.",
            "",
            "## Recommendation",
            "",
            summary["recommendation"],
            "",
        ]
    )
    return "\n".join(lines)


def write_evaluation_reports(report: dict[str, Any], output_dir: Path) -> dict[str, str]:
    """Write disposable JSON and Markdown reports atomically."""
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "memory-navigation-report.json"
    markdown_path = output_dir / "memory-navigation-report.md"
    payloads = {
        json_path: json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        markdown_path: render_markdown_report(report),
    }
    for path, content in payloads.items():
        temporary = path.with_suffix(f"{path.suffix}.tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(path)
    return {"json": str(json_path), "markdown": str(markdown_path)}

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

from .live_budget import LiveBudgetExceeded
from .mvp import WorkspaceError
from .navigation import (
    PLANNER_TOOL_SCHEMAS,
    ControllerConfig,
    MemoryNavigationService,
    PlannerResponse,
    _result_ids,
    _trace_input,
)

INSUFFICIENT_ANSWER = "Insufficient trusted Intransient knowledge to answer this question."


@dataclass(frozen=True)
class NavigationV2Config:
    max_steps: int = 5
    max_results: int = 5
    max_context_chars: int = 16000
    max_invalid_retries: int = 1

    def __post_init__(self) -> None:
        ControllerConfig(self.max_steps, self.max_results, self.max_context_chars)
        if not 0 <= self.max_invalid_retries <= 2:
            raise WorkspaceError("max_invalid_retries must be between 0 and 2")


class NavigationV2Provider(Protocol):
    name: str
    model: str | None

    def choose_navigation_action(
        self, request: dict[str, Any], *, schema: dict[str, Any]
    ) -> PlannerResponse | dict[str, Any]: ...


class NavigationActionError(WorkspaceError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def navigation_action_schema(legal_tools: list[str]) -> dict[str, Any]:
    """Strict API-compatible envelope; local validation enforces discrimination."""
    return {
        "type": "object",
        "properties": {
            "action": {"enum": ["navigate", "complete", "insufficient"]},
            "tool": {"enum": [None, *legal_tools]},
            "arguments": {
                "type": ["object", "null"],
                "properties": {
                    "query": {"type": ["string", "null"]},
                    "limit": {"type": ["integer", "null"]},
                    "source_id": {"type": ["string", "null"]},
                    "knowledge_id": {"type": ["string", "null"]},
                    "lens_id": {"type": ["string", "null"]},
                    "resource_id": {"type": ["string", "null"]},
                },
                "required": [
                    "query",
                    "limit",
                    "source_id",
                    "knowledge_id",
                    "lens_id",
                    "resource_id",
                ],
                "additionalProperties": False,
            },
            "knowledge_ids": {"type": "array", "items": {"type": "string"}},
            "source_ids": {"type": "array", "items": {"type": "string"}},
            "lens_ids": {"type": "array", "items": {"type": "string"}},
            "missing_requirements": {"type": "array", "items": {"type": "string"}},
        },
        "required": [
            "action",
            "tool",
            "arguments",
            "knowledge_ids",
            "source_ids",
            "lens_ids",
            "missing_requirements",
        ],
        "additionalProperties": False,
    }


def _normalize_action(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise NavigationActionError("non-object-action")
    forbidden = {"answer", "reasoning", "analysis", "chain_of_thought"} & set(value)
    if forbidden:
        raise NavigationActionError("answer-or-reasoning-in-navigation")
    normalized = {key: item for key, item in value.items() if item is not None}
    if isinstance(normalized.get("arguments"), dict):
        normalized["arguments"] = {
            key: item for key, item in normalized["arguments"].items() if item is not None
        }
    return normalized


_TOOL_ARGUMENTS: dict[str, tuple[set[str], set[str]]] = {
    "search_sources": ({"query"}, {"limit"}),
    "get_source": ({"source_id"}, set()),
    "search_knowledge": ({"query"}, {"limit"}),
    "get_knowledge": ({"knowledge_id"}, set()),
    "get_knowledge_history": ({"knowledge_id"}, set()),
    "list_lenses": (set(), {"query", "limit"}),
    "read_lens": ({"lens_id"}, set()),
    "follow_provenance": ({"resource_id"}, set()),
}


def validate_navigation_action(
    value: Any,
    *,
    legal_tools: set[str],
    observed_ids: set[str],
) -> dict[str, Any]:
    action = _normalize_action(value)
    kind = action.get("action")
    selection_keys = ("knowledge_ids", "source_ids", "lens_ids")
    selections = {key: action.get(key, []) for key in selection_keys}
    if any(
        not isinstance(items, list) or not all(isinstance(item, str) for item in items)
        for items in selections.values()
    ):
        raise NavigationActionError("invalid-evidence-selection")
    selected = set().union(*(set(items) for items in selections.values()))
    if not selected.issubset(observed_ids):
        raise NavigationActionError("unseen-evidence-selection")
    missing = action.get("missing_requirements", [])
    if not isinstance(missing, list) or not all(isinstance(item, str) for item in missing):
        raise NavigationActionError("invalid-missing-requirements")
    if kind == "navigate":
        tool = action.get("tool")
        arguments = action.get("arguments")
        if tool not in legal_tools:
            raise NavigationActionError("unavailable-tool")
        if not isinstance(arguments, dict):
            raise NavigationActionError("missing-tool-arguments")
        required, optional = _TOOL_ARGUMENTS[tool]
        if not required.issubset(arguments) or set(arguments) - required - optional:
            raise NavigationActionError("incompatible-tool-arguments")
        if selected or missing:
            raise NavigationActionError("navigation-action-mixes-transitions")
        for key, item in arguments.items():
            if key == "limit" and not isinstance(item, int):
                raise NavigationActionError("invalid-result-limit")
            if key != "limit" and item is not None and not isinstance(item, str):
                raise NavigationActionError("invalid-tool-argument-type")
        return {"action": kind, "tool": tool, "arguments": arguments}
    if kind == "complete":
        if not selected:
            raise NavigationActionError("complete-without-evidence")
        if missing:
            raise NavigationActionError("complete-with-unresolved-requirements")
    elif kind == "insufficient":
        if not missing:
            raise NavigationActionError("insufficient-without-missing-requirement")
    else:
        raise NavigationActionError("unknown-action")
    if action.get("tool") is not None or action.get("arguments") is not None:
        raise NavigationActionError("terminal-action-includes-tool")
    return {
        "action": kind,
        **selections,
        "missing_requirements": missing,
    }


def _resource_records(value: Any) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if isinstance(value, dict):
        resource_type = value.get("resource_type")
        resource_id = value.get("id")
        if isinstance(resource_type, str) and isinstance(resource_id, str):
            keep = {
                "resource_type",
                "id",
                "type",
                "title",
                "statement",
                "current",
                "superseded_by",
                "source_ids",
                "relationships",
                "canonical_locator",
                "locator",
                "content",
            }
            records.append({key: value[key] for key in keep if key in value})
        for item in value.values():
            records.extend(_resource_records(item))
    elif isinstance(value, list):
        for item in value:
            records.extend(_resource_records(item))
    return records


class GroundedAnswerGenerator:
    """Tool-free renderer that can emit only selected canonical evidence text."""

    def generate(
        self,
        question: str,
        evidence_package: dict[str, Any],
        termination_reason: str,
    ) -> dict[str, Any]:
        del question
        evidence = evidence_package["evidence"]
        if termination_reason == "insufficient":
            return {"answer": INSUFFICIENT_ANSWER, "stop_reason": "insufficient-trusted-knowledge"}
        claims: list[str] = []
        for record in evidence:
            statement = record.get("statement")
            content = record.get("content")
            if isinstance(statement, str) and statement.strip():
                claims.append(statement.strip())
            elif isinstance(content, str) and content.strip():
                claims.append(content.strip())
        if not claims:
            return {"answer": INSUFFICIENT_ANSWER, "stop_reason": "insufficient-trusted-knowledge"}
        return {"answer": " ".join(dict.fromkeys(claims)), "stop_reason": "answer"}


class NavigationControllerV2:
    """Two-phase bounded controller: navigate/select, then deterministic grounding."""

    def __init__(
        self,
        service: MemoryNavigationService,
        provider: NavigationV2Provider,
        config: NavigationV2Config | None = None,
        answer_generator: GroundedAnswerGenerator | None = None,
    ) -> None:
        self.service = service
        self.provider = provider
        self.config = config or NavigationV2Config()
        self.answer_generator = answer_generator or GroundedAnswerGenerator()

    def answer(self, question: str) -> dict[str, Any]:
        if not question.strip():
            raise WorkspaceError("question is required")
        trace: list[dict[str, Any]] = []
        diagnostics: list[dict[str, Any]] = []
        ledger: dict[str, dict[str, Any]] = {}
        seen_calls: set[str] = set()
        empty_searches: set[str] = set()
        context_chars = 0
        calls = input_tokens = output_tokens = retries = 0
        planner_latency_ms = 0.0
        terminal: dict[str, Any] | None = None
        recovery_code: str | None = None

        while len(trace) < self.config.max_steps and terminal is None:
            legal_tools = list(self.service.tool_names)
            request = {
                "phase": "navigation",
                "question": question,
                "legal_transitions": ["navigate", "complete", "insufficient"],
                "tools": [item for item in PLANNER_TOOL_SCHEMAS if item["name"] in legal_tools],
                "evidence_ledger": list(ledger.values()),
                "recent_operations": [
                    {
                        "tool": item["tool"],
                        "status": item["status"],
                        "result_ids": item["result_ids"],
                    }
                    for item in trace[-2:]
                ],
                "limits": {
                    "remaining_steps": self.config.max_steps - len(trace),
                    "max_results": self.config.max_results,
                    "remaining_context_chars": self.config.max_context_chars - context_chars,
                    "remaining_invalid_retries": self.config.max_invalid_retries - retries,
                },
                "recovery": {"error_code": recovery_code} if recovery_code else None,
            }
            try:
                calls += 1
                raw = self.provider.choose_navigation_action(
                    request, schema=navigation_action_schema(legal_tools)
                )
                response = raw if isinstance(raw, PlannerResponse) else PlannerResponse(action=raw)
                input_tokens += response.input_tokens
                output_tokens += response.output_tokens
                planner_latency_ms += response.latency_ms
                action = validate_navigation_action(
                    response.action,
                    legal_tools=set(legal_tools),
                    observed_ids=set(ledger),
                )
                recovery_code = None
            except LiveBudgetExceeded:
                raise
            except NavigationActionError as exc:
                diagnostics.append({"kind": "invalid-action", "code": exc.code})
                if retries >= self.config.max_invalid_retries:
                    return self._failed(
                        question,
                        trace,
                        diagnostics,
                        calls,
                        input_tokens,
                        output_tokens,
                        planner_latency_ms,
                        context_chars,
                        "invalid-action-recovery-exhausted",
                        retries,
                    )
                retries += 1
                recovery_code = exc.code
                continue
            except Exception:
                diagnostics.append({"kind": "provider-error", "code": "provider-call-failed"})
                return self._failed(
                    question,
                    trace,
                    diagnostics,
                    calls,
                    input_tokens,
                    output_tokens,
                    planner_latency_ms,
                    context_chars,
                    "planner-provider-error",
                    retries,
                )

            if action["action"] != "navigate":
                terminal = action
                break
            arguments = dict(action["arguments"])
            if "limit" in arguments:
                arguments["limit"] = min(arguments["limit"], self.config.max_results)
            signature = json.dumps([action["tool"], arguments], sort_keys=True)
            if signature in seen_calls or signature in empty_searches:
                diagnostics.append({"kind": "invalid-action", "code": "repeated-no-progress-call"})
                if retries >= self.config.max_invalid_retries:
                    return self._failed(
                        question,
                        trace,
                        diagnostics,
                        calls,
                        input_tokens,
                        output_tokens,
                        planner_latency_ms,
                        context_chars,
                        "invalid-action-recovery-exhausted",
                        retries,
                    )
                retries += 1
                recovery_code = "repeated-no-progress-call"
                continue
            seen_calls.add(signature)
            try:
                result = self.service.call(action["tool"], arguments)
            except WorkspaceError:
                diagnostics.append({"kind": "invalid-action", "code": "tool-target-invalid"})
                if retries >= self.config.max_invalid_retries:
                    return self._failed(
                        question,
                        trace,
                        diagnostics,
                        calls,
                        input_tokens,
                        output_tokens,
                        planner_latency_ms,
                        context_chars,
                        "invalid-action-recovery-exhausted",
                        retries,
                    )
                retries += 1
                recovery_code = "tool-target-invalid"
                continue
            serialized_size = len(json.dumps(result, sort_keys=True, ensure_ascii=False))
            event = {
                "step": len(trace) + 1,
                "tool": action["tool"],
                "input": _trace_input(action["tool"], arguments),
                "result_ids": _result_ids(result),
                "result_count": len(result) if isinstance(result, list) else 1,
                "context_chars": serialized_size,
            }
            if context_chars + serialized_size > self.config.max_context_chars:
                event["status"] = "context-budget-exceeded"
                trace.append(event)
                return self._failed(
                    question,
                    trace,
                    diagnostics,
                    calls,
                    input_tokens,
                    output_tokens,
                    planner_latency_ms,
                    context_chars,
                    "context-budget",
                    retries,
                )
            event["status"] = "completed"
            trace.append(event)
            context_chars += serialized_size
            records = _resource_records(result)
            for record in records:
                ledger[record["id"]] = record
            if action["tool"].startswith("search_") and not event["result_ids"]:
                empty_searches.add(signature)

        if terminal is None:
            return self._failed(
                question,
                trace,
                diagnostics,
                calls,
                input_tokens,
                output_tokens,
                planner_latency_ms,
                context_chars,
                "step-limit",
                retries,
            )

        selected = self._materialize_selection(terminal, ledger)
        termination = terminal["action"]
        generated = self.answer_generator.generate(question, selected, termination)
        knowledge_ids = terminal["knowledge_ids"]
        source_ids = list(dict.fromkeys([*terminal["source_ids"], *selected["derived_source_ids"]]))
        return {
            "question": question,
            "answer": generated["answer"],
            "evidence": {
                "knowledge_ids": knowledge_ids,
                "source_ids": source_ids,
                "lens_ids": terminal["lens_ids"],
            },
            "unresolved_requirements": terminal["missing_requirements"],
            "trace": trace,
            "diagnostics": diagnostics,
            "state": "insufficient" if termination == "insufficient" else "answered",
            "stop_reason": generated["stop_reason"],
            "memory_operations": len(trace),
            "planner_calls": calls,
            "answer_generator_calls": 0,
            "invalid_action_count": sum(item["kind"] == "invalid-action" for item in diagnostics),
            "invalid_action_retries": retries,
            "retrieved_context_chars": context_chars,
            "estimated_context_tokens": (context_chars + 3) // 4,
            "planner_provider": self.provider.name,
            "planner_model": getattr(self.provider, "model", None),
            "planner_input_tokens": input_tokens,
            "planner_output_tokens": output_tokens,
            "planner_latency_ms": round(planner_latency_ms, 3),
            "estimated_cost_usd": None,
            "evidence_package": {
                "selected_ids": [item["id"] for item in selected["evidence"]],
                "termination_reason": termination,
                "missing_requirement_count": len(terminal["missing_requirements"]),
            },
        }

    def _materialize_selection(
        self, terminal: dict[str, Any], ledger: dict[str, dict[str, Any]]
    ) -> dict[str, Any]:
        evidence: list[dict[str, Any]] = []
        derived_sources: list[str] = []
        for knowledge_id in terminal["knowledge_ids"]:
            record = self.service.get_knowledge(knowledge_id)
            evidence.append(record)
            derived_sources.extend(record.get("source_ids", []))
        for source_id in terminal["source_ids"]:
            evidence.append(self.service.get_source(source_id))
        for lens_id in terminal["lens_ids"]:
            if lens_id in ledger:
                evidence.append(ledger[lens_id])
        return {"evidence": evidence, "derived_source_ids": derived_sources}

    def _failed(
        self,
        question: str,
        trace: list[dict[str, Any]],
        diagnostics: list[dict[str, Any]],
        calls: int,
        input_tokens: int,
        output_tokens: int,
        latency_ms: float,
        context_chars: int,
        stop_reason: str,
        retries: int,
    ) -> dict[str, Any]:
        return {
            "question": question,
            "answer": INSUFFICIENT_ANSWER,
            "evidence": {"knowledge_ids": [], "source_ids": [], "lens_ids": []},
            "unresolved_requirements": [],
            "trace": trace,
            "diagnostics": diagnostics,
            "state": "failed",
            "stop_reason": stop_reason,
            "memory_operations": len(trace),
            "planner_calls": calls,
            "answer_generator_calls": 0,
            "invalid_action_count": sum(item["kind"] == "invalid-action" for item in diagnostics),
            "invalid_action_retries": retries,
            "retrieved_context_chars": context_chars,
            "estimated_context_tokens": (context_chars + 3) // 4,
            "planner_provider": self.provider.name,
            "planner_model": getattr(self.provider, "model", None),
            "planner_input_tokens": input_tokens,
            "planner_output_tokens": output_tokens,
            "planner_latency_ms": round(latency_ms, 3),
            "estimated_cost_usd": None,
            "evidence_package": None,
        }

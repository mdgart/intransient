from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from .mvp import (
    WorkspaceError,
    _connect,
    list_lens_records,
    related,
    show_lens,
    show_node,
    show_source,
)

TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
SENSITIVE = re.compile(
    r"(?i)(?:api[_-]?key|password|secret|session[_-]?token|access[_-]?token)\s*[:=]|"
    r"(?:sk-|gh[opusr]_)[A-Za-z0-9_-]{8,}|BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY"
)
SOURCE_INTENT = {
    "capture",
    "captured",
    "conversation",
    "document",
    "source",
    "transcript",
}
STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "did",
    "do",
    "for",
    "from",
    "how",
    "in",
    "is",
    "of",
    "on",
    "the",
    "to",
    "was",
    "what",
    "when",
    "where",
    "which",
    "why",
}


@dataclass(frozen=True)
class NavigationLimits:
    max_results: int = 5
    max_excerpt_chars: int = 2000

    def __post_init__(self) -> None:
        if self.max_results < 1:
            raise WorkspaceError("max_results must be at least 1")
        if self.max_results > 20:
            raise WorkspaceError("max_results must not exceed 20")
        if self.max_excerpt_chars < 128:
            raise WorkspaceError("max_excerpt_chars must be at least 128")
        if self.max_excerpt_chars > 16000:
            raise WorkspaceError("max_excerpt_chars must not exceed 16000")


@dataclass(frozen=True)
class ControllerConfig:
    max_steps: int = 5
    max_results: int = 5
    max_context_chars: int = 16000

    def __post_init__(self) -> None:
        if not 1 <= self.max_steps <= 20:
            raise WorkspaceError("max_steps must be between 1 and 20")
        if not 1 <= self.max_results <= 20:
            raise WorkspaceError("max_results must be between 1 and 20")
        if self.max_context_chars < 512:
            raise WorkspaceError("max_context_chars must be at least 512")
        if self.max_context_chars > 200000:
            raise WorkspaceError("max_context_chars must not exceed 200000")


@dataclass(frozen=True)
class PlannerResponse:
    """One structured planner action plus auditable, non-content usage metadata."""

    action: dict[str, Any]
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0
    estimated_cost_usd: float | None = None


class SearchIndex(Protocol):
    """Derived search boundary; canonical workspace files remain authoritative."""

    def search_sources(self, query: str, limit: int) -> list[dict[str, Any]]: ...

    def search_knowledge(self, query: str, limit: int) -> list[dict[str, Any]]: ...

    def list_lenses(self, query: str | None, limit: int) -> list[dict[str, Any]]: ...


class NavigationPlannerProvider(Protocol):
    """Injectable planner boundary; implementations return actions, never reasoning."""

    name: str

    def choose_action(self, request: dict[str, Any]) -> PlannerResponse | dict[str, Any]: ...


def _terms(value: str) -> list[str]:
    return [
        token.casefold()
        for token in TOKEN.findall(value)
        if token.casefold() not in STOP_WORDS and len(token) > 1
    ]


def _score(query: str, text: str) -> int:
    query_text = query.casefold().strip()
    candidate = text.casefold()
    if not query_text:
        return 1
    terms = list(dict.fromkeys(_terms(query)))
    if not terms:
        return 1 if query_text in candidate else 0
    candidate_terms = set(_terms(text))
    matches = sum(term in candidate_terms for term in terms)
    minimum_matches = 1 if len(terms) == 1 else 2
    if matches < minimum_matches:
        return 0
    score = matches * 10
    if query_text in candidate:
        score += 50
    return score


def _rank(
    rows: list[dict[str, Any]], query: str | None, fields: tuple[str, ...], limit: int
) -> list[dict[str, Any]]:
    if limit < 1:
        raise WorkspaceError("result limit must be at least 1")
    scored: list[tuple[int, str, dict[str, Any]]] = []
    for row in rows:
        text = " ".join(str(row.get(field) or "") for field in fields)
        score = _score(query or "", text)
        if score:
            scored.append((score, str(row["id"]), row))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [row for _, _, row in scored[:limit]]


def _excerpt(text: str, query: str, limit: int) -> tuple[str, bool]:
    normalized = text.strip()
    if len(normalized) <= limit:
        return normalized, False
    positions = [normalized.casefold().find(term) for term in _terms(query)]
    positions = [position for position in positions if position >= 0]
    center = min(positions) if positions else 0
    start = max(0, center - limit // 4)
    end = min(len(normalized), start + limit)
    start = max(0, end - limit)
    prefix = "…" if start else ""
    suffix = "…" if end < len(normalized) else ""
    return f"{prefix}{normalized[start:end]}{suffix}", True


def _bounded_string(value: Any, limit: int = 512) -> Any:
    if not isinstance(value, str) or len(value) <= limit:
        return value
    return f"{value[: limit - 1]}…"


def _public_source_locator(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    lowered = value.casefold()
    if value.startswith(("/", "~", "\\")) or lowered.startswith("file:"):
        return None
    if re.match(r"^[A-Za-z]:[\\/]", value):
        return None
    return _bounded_string(value, 1024)


class SQLiteSearchIndex:
    """Simple ranked substring/token search over the rebuildable SQLite index."""

    def __init__(self, root: Path, limits: NavigationLimits | None = None) -> None:
        self.root = root
        self.limits = limits or NavigationLimits()

    def _limit(self, requested: int) -> int:
        if requested < 1:
            raise WorkspaceError("result limit must be at least 1")
        if requested > self.limits.max_results:
            raise WorkspaceError(
                f"result limit {requested} exceeds configured maximum {self.limits.max_results}"
            )
        return requested

    def search_sources(self, query: str, limit: int) -> list[dict[str, Any]]:
        limit = self._limit(limit)
        with _connect(self.root) as connection:
            rows = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT s.id, s.title, s.content_hash, s.source_system, s.capture_mode,
                           s.source_provider, s.source_product, s.source_surface,
                           s.workspace_id, s.project_id, s.source_locator, x.content
                    FROM sources s JOIN source_search x ON x.source_id = s.id
                    ORDER BY s.id
                    """
                )
            ]
        ranked = _rank(rows, query, ("title", "content"), limit)
        results: list[dict[str, Any]] = []
        for row in ranked:
            excerpt, truncated = _excerpt(row.pop("content"), query, self.limits.max_excerpt_chars)
            row["title"] = _bounded_string(row.get("title"))
            row["source_locator"] = _public_source_locator(row.get("source_locator"))
            results.append(
                {
                    "resource_type": "source",
                    **row,
                    "locator": f"intransient://{row['id']}",
                    "excerpt": excerpt,
                    "truncated": truncated,
                }
            )
        return results

    def search_knowledge(self, query: str, limit: int) -> list[dict[str, Any]]:
        limit = self._limit(limit)
        with _connect(self.root) as connection:
            rows = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT n.id, n.type, n.statement, a.locator, a.description
                    FROM nodes n LEFT JOIN artifacts a ON a.node_id = n.id
                    WHERE NOT EXISTS (
                      SELECT 1 FROM relationships r
                      WHERE r.type = 'supersedes' AND r.target = n.id
                    )
                    ORDER BY n.id
                    """
                )
            ]
        ranked = _rank(rows, query, ("statement", "description"), limit)
        results = []
        for row in ranked:
            row["statement"] = _bounded_string(row.get("statement"), self.limits.max_excerpt_chars)
            row["locator"] = _bounded_string(row.get("locator"), 1024)
            row["description"] = _bounded_string(row.get("description"), 1024)
            results.append(
                {
                    "resource_type": "confirmed-knowledge",
                    **row,
                    "current": True,
                    "canonical_locator": f"intransient://{row['id']}",
                }
            )
        return results

    def list_lenses(self, query: str | None, limit: int) -> list[dict[str, Any]]:
        limit = self._limit(limit)
        with _connect(self.root) as connection:
            rows = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT l.id, l.title, l.description,
                           (SELECT COUNT(*) FROM lens_knowledge k WHERE k.lens_id = l.id)
                             AS pinned_knowledge_count,
                           (SELECT COUNT(*) FROM lens_sources s WHERE s.lens_id = l.id)
                             AS source_count
                    FROM lenses l ORDER BY l.id
                    """
                )
            ]
        ranked = _rank(rows, query, ("id", "title", "description"), limit)
        results = []
        for row in ranked:
            row["title"] = _bounded_string(row["title"])
            row["description"] = _bounded_string(row["description"], 1024)
            results.append(
                {
                    "resource_type": "lens",
                    **row,
                    "canonical_locator": f"intransient://{row['id']}",
                }
            )
        return results


class MemoryNavigationService:
    """Provider-neutral, bounded navigation tools over one local workspace."""

    tool_names = (
        "search_sources",
        "get_source",
        "search_knowledge",
        "get_knowledge",
        "get_knowledge_history",
        "list_lenses",
        "read_lens",
        "follow_provenance",
    )

    def __init__(
        self,
        root: Path,
        *,
        limits: NavigationLimits | None = None,
        search_index: SearchIndex | None = None,
    ) -> None:
        self.root = root
        self.limits = limits or NavigationLimits()
        self.search_index = search_index or SQLiteSearchIndex(root, self.limits)

    def search_sources(self, query: str, limit: int | None = None) -> list[dict[str, Any]]:
        selected_limit = self.limits.max_results if limit is None else limit
        return self.search_index.search_sources(query, selected_limit)

    def get_source(self, source_id: str) -> dict[str, Any]:
        source = show_source(self.root, source_id)
        transcript = str(source.pop("transcript"))
        marker = transcript.find("\n---\n", 4) if transcript.startswith("---\n") else -1
        body = transcript[marker + 5 :] if marker >= 0 else transcript
        excerpt, truncated = _excerpt(body, "", self.limits.max_excerpt_chars)
        keep = {
            "id",
            "title",
            "content_sha256",
            "source_system",
            "capture_mode",
            "captured_at",
            "occurred_at",
            "source_provider",
            "source_product",
            "source_surface",
            "workspace_id",
            "project_id",
            "source_locator",
            "content_type",
        }
        metadata = {key: value for key, value in source.items() if key in keep}
        metadata["title"] = _bounded_string(metadata.get("title"))
        metadata["source_locator"] = _public_source_locator(metadata.get("source_locator"))
        return {
            "resource_type": "source",
            **metadata,
            "locator": f"intransient://{source['id']}",
            "content": excerpt,
            "truncated": truncated,
        }

    def search_knowledge(self, query: str, limit: int | None = None) -> list[dict[str, Any]]:
        selected_limit = self.limits.max_results if limit is None else limit
        return self.search_index.search_knowledge(query, selected_limit)

    def get_knowledge(self, knowledge_id: str) -> dict[str, Any]:
        node = show_node(self.root, knowledge_id)
        incoming_supersession = [
            item
            for item in related(self.root, knowledge_id)
            if item["direction"] == "incoming" and item["type"] == "supersedes"
        ]
        evidence = []
        for item in node.get("evidence", [])[: self.limits.max_results]:
            text, truncated = _excerpt(str(item.get("text", "")), "", 512)
            evidence.append({**item, "text": text, "truncated": truncated})
        relationships = list(node.get("relationships", []))[: self.limits.max_results]
        source_ids = list(node.get("source_ids", []))[: self.limits.max_results]
        statement, statement_truncated = _excerpt(
            str(node["statement"]), "", self.limits.max_excerpt_chars
        )
        artifact = node.get("artifact")
        if isinstance(artifact, dict):
            artifact = {
                "durable_locator": _bounded_string(artifact.get("durable_locator"), 1024),
                "description": _bounded_string(artifact.get("description"), 1024),
            }
        return {
            "resource_type": "confirmed-knowledge",
            "id": node["id"],
            "type": node["type"],
            "state": node["state"],
            "statement": statement,
            "statement_truncated": statement_truncated,
            "derivation": node.get("derivation"),
            "current": not incoming_supersession,
            "superseded_by": [
                item["source"] for item in incoming_supersession[: self.limits.max_results]
            ],
            "source_ids": source_ids,
            "relationships": relationships,
            "relationships_total": len(node.get("relationships", [])),
            "evidence": evidence,
            "artifact": artifact,
            "governance": node.get("governance"),
            "confirmed_at": node.get("confirmed_at"),
            "confirmed_by": node.get("confirmed_by"),
            "canonical_locator": f"intransient://{node['id']}",
        }

    def get_knowledge_history(self, knowledge_id: str) -> dict[str, Any]:
        """Return the bounded supersession component containing one confirmed node."""
        self.get_knowledge(knowledge_id)
        pending = [knowledge_id]
        seen: set[str] = set()
        edges: set[tuple[str, str]] = set()
        while pending and len(seen) < self.limits.max_results:
            current = pending.pop(0)
            if current in seen:
                continue
            seen.add(current)
            for item in related(self.root, current):
                if item["type"] != "supersedes":
                    continue
                source = item["source"]
                target = item["target"]
                edges.add((source, target))
                neighbor = target if current == source else source
                if neighbor not in seen and neighbor not in pending:
                    pending.append(neighbor)
        records = [self.get_knowledge(item) for item in sorted(seen)]
        records.sort(key=lambda item: (not item["current"], item["id"]))
        return {
            "resource_type": "knowledge-history",
            "anchor_id": knowledge_id,
            "current_ids": [item["id"] for item in records if item["current"]],
            "records": records,
            "supersession_edges": [
                {"type": "supersedes", "source": source, "target": target}
                for source, target in sorted(edges)
            ],
            "truncated": bool(pending),
        }

    def list_lenses(
        self, query: str | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        selected_limit = self.limits.max_results if limit is None else limit
        return self.search_index.list_lenses(query, selected_limit)

    def read_lens(self, lens_id: str) -> dict[str, Any]:
        lens = show_lens(self.root, lens_id)
        pinned = lens["pinned_knowledge_ids"]
        sources = lens["source_ids"]
        knowledge = [self.get_knowledge(node_id) for node_id in pinned[: self.limits.max_results]]
        return {
            "resource_type": "lens",
            "id": lens["id"],
            "title": _bounded_string(lens["title"]),
            "description": _bounded_string(lens["description"], 1024),
            "created_at": lens["created_at"],
            "created_by": lens["created_by"],
            "pinned_knowledge_ids": pinned[: self.limits.max_results],
            "pinned_knowledge_total": len(pinned),
            "source_ids": sources[: self.limits.max_results],
            "source_total": len(sources),
            "knowledge": knowledge,
            "truncated": (
                len(pinned) > self.limits.max_results or len(sources) > self.limits.max_results
            ),
            "canonical_locator": f"intransient://{lens['id']}",
        }

    def follow_provenance(self, resource_id: str) -> dict[str, Any]:
        try:
            lens = show_lens(self.root, resource_id)
        except WorkspaceError as exc:
            if not str(exc).startswith("unknown lens:"):
                raise
            lens = None
        if lens is not None:
            return {
                "resource_type": "lens",
                "id": lens["id"],
                "pinned_knowledge_ids": lens["pinned_knowledge_ids"][: self.limits.max_results],
                "source_ids": lens["source_ids"][: self.limits.max_results],
                "provenance_kind": "explicit-human-governed-membership",
            }
        try:
            node = self.get_knowledge(resource_id)
        except WorkspaceError as exc:
            if not str(exc).startswith("unknown confirmed node:"):
                raise
            node = None
        if node is not None:
            source_ids = [
                item["target"] for item in node["relationships"] if item["type"] == "derived_from"
            ]
            sources = [
                {
                    "resource_type": "source",
                    "id": source["id"],
                    "title": source.get("title"),
                    "content_sha256": source.get("content_sha256"),
                    "locator": source["locator"],
                }
                for source in (self.get_source(source_id) for source_id in source_ids)
            ]
            return {
                "resource_type": "confirmed-knowledge",
                "id": node["id"],
                "source_ids": source_ids,
                "sources": sources,
                "relationships": node["relationships"],
            }
        try:
            source = self.get_source(resource_id)
        except WorkspaceError as exc:
            raise WorkspaceError(f"unknown navigable resource: {resource_id}") from exc
        return {
            "resource_type": "source",
            "id": source["id"],
            "content_sha256": source["content_sha256"],
            "capture_mode": source.get("capture_mode"),
            "source_provider": source.get("source_provider"),
            "source_product": source.get("source_product"),
            "source_locator": source.get("source_locator"),
            "locator": source["locator"],
        }

    def call(self, tool: str, arguments: dict[str, Any]) -> Any:
        if tool not in self.tool_names:
            raise WorkspaceError(f"unknown memory navigation tool: {tool}")
        function = getattr(self, tool)
        return function(**arguments)


def _safe_scalar(value: str) -> str:
    if value.startswith(("/", "~")) or SENSITIVE.search(value):
        return "[redacted]"
    return value[:256]


def _trace_input(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    safe: dict[str, Any] = {}
    for key, value in arguments.items():
        if key == "query":
            encoded = str(value).encode("utf-8")
            safe["query_sha256"] = hashlib.sha256(encoded).hexdigest()
            safe["query_length"] = len(str(value))
        elif isinstance(value, str):
            safe[key] = _safe_scalar(value)
        elif isinstance(value, (int, bool)) or value is None:
            safe[key] = value
    return safe


def _result_ids(value: Any) -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"id", "source_id", "node_id", "lens_id", "target"} and isinstance(item, str):
                found.append(_safe_scalar(item))
            elif key.endswith("_ids") and isinstance(item, list):
                found.extend(_safe_scalar(child) for child in item if isinstance(child, str))
            else:
                found.extend(_result_ids(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_result_ids(item))
    return list(dict.fromkeys(found))


class NavigationController:
    """A deterministic bounded planner for the experimental vertical slice."""

    def __init__(
        self,
        service: MemoryNavigationService,
        config: ControllerConfig | None = None,
    ) -> None:
        self.service = service
        self.config = config or ControllerConfig()

    def answer(self, question: str) -> dict[str, Any]:
        if not question.strip():
            raise WorkspaceError("question is required")
        trace: list[dict[str, Any]] = []
        context_chars = 0
        stop_reason = "answer"

        def invoke(tool: str, arguments: dict[str, Any]) -> Any | None:
            nonlocal context_chars, stop_reason
            if len(trace) >= self.config.max_steps:
                stop_reason = "step-limit"
                return None
            result = self.service.call(tool, arguments)
            serialized_size = len(
                json.dumps(result, sort_keys=True, ensure_ascii=False, default=str)
            )
            event = {
                "step": len(trace) + 1,
                "tool": tool,
                "input": _trace_input(tool, arguments),
                "result_ids": _result_ids(result),
                "result_count": len(result) if isinstance(result, list) else 1,
                "context_chars": serialized_size,
            }
            if context_chars + serialized_size > self.config.max_context_chars:
                event["status"] = "context-budget-exceeded"
                trace.append(event)
                stop_reason = "context-budget"
                return None
            event["status"] = "completed"
            trace.append(event)
            context_chars += serialized_size
            return result

        question_terms = set(_terms(question))
        knowledge_records: list[dict[str, Any]] = []
        source_records: list[dict[str, Any]] = []
        source_ids: list[str] = []
        lens_ids: list[str] = []

        if question_terms & SOURCE_INTENT:
            source_results = invoke(
                "search_sources",
                {"query": question, "limit": self.config.max_results},
            )
            if source_results:
                selected = invoke("get_source", {"source_id": source_results[0]["id"]})
                if selected:
                    source_records.append(selected)
                    source_ids.append(selected["id"])
        else:
            lens_results = invoke(
                "list_lenses",
                {"query": question, "limit": self.config.max_results},
            )
            if lens_results:
                lens = invoke("read_lens", {"lens_id": lens_results[0]["id"]})
                if lens:
                    lens_ids.append(lens["id"])
                    candidates = [item for item in lens["knowledge"] if item["current"]]
                    if candidates:
                        knowledge_records.extend(candidates)
                        selected = invoke(
                            "get_knowledge",
                            {"knowledge_id": candidates[0]["id"]},
                        )
                        if selected:
                            knowledge_records[0] = selected
                        for record in knowledge_records:
                            provenance = invoke("follow_provenance", {"resource_id": record["id"]})
                            if provenance:
                                source_ids.extend(provenance.get("source_ids", []))
            else:
                candidates = invoke(
                    "search_knowledge",
                    {"query": question, "limit": self.config.max_results},
                )
                if candidates:
                    selected = invoke("get_knowledge", {"knowledge_id": candidates[0]["id"]})
                    if selected:
                        knowledge_records.append(selected)
                        provenance = invoke("follow_provenance", {"resource_id": selected["id"]})
                        if provenance:
                            source_ids.extend(provenance.get("source_ids", []))

        if knowledge_records:
            parts: list[str] = []
            for record in knowledge_records:
                parts.append(record["statement"])
                parts.extend(item["text"] for item in record.get("evidence", []))
            answer = " ".join(dict.fromkeys(parts))
        elif source_records:
            answer = source_records[0]["content"]
        else:
            answer = "Insufficient trusted Intransient knowledge to answer this question."
            if stop_reason == "answer":
                stop_reason = "insufficient-trusted-knowledge"
        return {
            "question": question,
            "answer": answer,
            "evidence": {
                "knowledge_ids": [record["id"] for record in knowledge_records],
                "source_ids": list(dict.fromkeys(source_ids)),
                "lens_ids": lens_ids,
            },
            "trace": trace,
            "stop_reason": stop_reason,
            "memory_operations": len(trace),
            "retrieved_context_chars": context_chars,
            "estimated_context_tokens": (context_chars + 3) // 4,
        }


class PassiveSearchBaseline:
    """One confirmed-knowledge search call followed by an extractive answer."""

    def __init__(
        self,
        service: MemoryNavigationService,
        *,
        max_results: int = 5,
    ) -> None:
        self.service = service
        self.max_results = max_results

    def answer(self, question: str) -> dict[str, Any]:
        results = self.service.search_knowledge(question, self.max_results)
        context_chars = len(json.dumps(results, sort_keys=True, ensure_ascii=False))
        answer = (
            " ".join(item["statement"] for item in results)
            if results
            else "Insufficient trusted Intransient knowledge to answer this question."
        )
        return {
            "question": question,
            "answer": answer,
            "evidence": {
                "knowledge_ids": [item["id"] for item in results],
                "source_ids": [],
                "lens_ids": [],
            },
            "trace": [
                {
                    "step": 1,
                    "tool": "search_knowledge",
                    "input": _trace_input("search_knowledge", {"query": question}),
                    "result_ids": [item["id"] for item in results],
                    "result_count": len(results),
                    "context_chars": context_chars,
                    "status": "completed",
                }
            ],
            "stop_reason": "answer" if results else "insufficient-trusted-knowledge",
            "memory_operations": 1,
            "retrieved_context_chars": context_chars,
            "estimated_context_tokens": (context_chars + 3) // 4,
        }


PLANNER_TOOL_SCHEMAS: tuple[dict[str, Any], ...] = (
    {"name": "search_sources", "arguments": {"query": "string", "limit": "integer"}},
    {"name": "get_source", "arguments": {"source_id": "string"}},
    {"name": "search_knowledge", "arguments": {"query": "string", "limit": "integer"}},
    {"name": "get_knowledge", "arguments": {"knowledge_id": "string"}},
    {"name": "get_knowledge_history", "arguments": {"knowledge_id": "string"}},
    {"name": "list_lenses", "arguments": {"query": "string|null", "limit": "integer"}},
    {"name": "read_lens", "arguments": {"lens_id": "string"}},
    {"name": "follow_provenance", "arguments": {"resource_id": "string"}},
)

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


def _validate_planner_action(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise WorkspaceError("navigation planner must return an object")
    forbidden = {"reasoning", "chain_of_thought", "analysis"} & set(value)
    if forbidden:
        raise WorkspaceError("navigation planner must not return private reasoning")
    action = value.get("action")
    if action in {"answer", "finish"}:
        allowed = {"action", "answer", "evidence", "stop_reason"}
        if set(value) - allowed:
            raise WorkspaceError("navigation planner finish contains unsupported fields")
        if not isinstance(value.get("answer"), str):
            raise WorkspaceError("navigation planner finish requires an answer")
        evidence = value.get("evidence")
        if not isinstance(evidence, dict):
            raise WorkspaceError("navigation planner finish requires evidence")
        for key in ("knowledge_ids", "source_ids", "lens_ids"):
            if not isinstance(evidence.get(key), list) or not all(
                isinstance(item, str) for item in evidence[key]
            ):
                raise WorkspaceError(f"navigation planner evidence requires string list {key}")
        if value.get("stop_reason") not in {"answer", "insufficient-trusted-knowledge"}:
            raise WorkspaceError("navigation planner returned an invalid stop reason")
        return value
    if action == "insufficient":
        if set(value) != {"action", "reason_code"}:
            raise WorkspaceError("navigation planner insufficiency contains unsupported fields")
        if value["reason_code"] != "missing-trusted-evidence":
            raise WorkspaceError("navigation planner returned an invalid insufficiency reason")
        return value
    if action != "tool":
        raise WorkspaceError("navigation planner action must be tool, answer, or insufficient")
    if set(value) != {"action", "tool", "arguments"}:
        raise WorkspaceError("navigation planner tool action contains unsupported fields")
    tool = value.get("tool")
    arguments = value.get("arguments")
    if tool not in _TOOL_ARGUMENTS or not isinstance(arguments, dict):
        raise WorkspaceError("navigation planner returned an invalid tool action")
    required, optional = _TOOL_ARGUMENTS[tool]
    if not required.issubset(arguments) or set(arguments) - required - optional:
        raise WorkspaceError(f"navigation planner returned invalid arguments for {tool}")
    for key, item in arguments.items():
        if key == "limit":
            if not isinstance(item, int):
                raise WorkspaceError("navigation planner limits must be integers")
        elif item is not None and not isinstance(item, str):
            raise WorkspaceError("navigation planner identifiers and queries must be strings")
    return value


class ModelNavigationController:
    """Bounded provider-neutral planner over the same read-only navigation service."""

    def __init__(
        self,
        service: MemoryNavigationService,
        provider: NavigationPlannerProvider,
        config: ControllerConfig | None = None,
    ) -> None:
        self.service = service
        self.provider = provider
        self.config = config or ControllerConfig()

    def answer(self, question: str) -> dict[str, Any]:
        if not question.strip():
            raise WorkspaceError("question is required")
        trace: list[dict[str, Any]] = []
        observations: list[dict[str, Any]] = []
        observed_ids: set[str] = set()
        context_chars = 0
        planner_calls = 0
        planner_input_tokens = 0
        planner_output_tokens = 0
        planner_latency_ms = 0.0
        estimated_cost_usd = 0.0
        has_cost = False

        def finish(
            stop_reason: str,
            *,
            answer: str = "Insufficient trusted Intransient knowledge to answer this question.",
            evidence: dict[str, list[str]] | None = None,
        ) -> dict[str, Any]:
            return {
                "question": question,
                "answer": answer,
                "evidence": evidence or {"knowledge_ids": [], "source_ids": [], "lens_ids": []},
                "trace": trace,
                "stop_reason": stop_reason,
                "memory_operations": len(trace),
                "planner_calls": planner_calls,
                "retrieved_context_chars": context_chars,
                "estimated_context_tokens": (context_chars + 3) // 4,
                "planner_provider": self.provider.name,
                "planner_model": getattr(self.provider, "model", None),
                "planner_input_tokens": planner_input_tokens,
                "planner_output_tokens": planner_output_tokens,
                "planner_latency_ms": round(planner_latency_ms, 3),
                "estimated_cost_usd": round(estimated_cost_usd, 8) if has_cost else None,
            }

        while True:
            request = {
                "question": question,
                "tools": list(PLANNER_TOOL_SCHEMAS),
                "observations": observations,
                "limits": {
                    "max_steps": self.config.max_steps,
                    "remaining_steps": self.config.max_steps - len(trace),
                    "max_results": self.config.max_results,
                    "max_context_chars": self.config.max_context_chars,
                    "remaining_context_chars": self.config.max_context_chars - context_chars,
                },
                "response_contract": {
                    "tool": {"action": "tool", "tool": "name", "arguments": {}},
                    "finish": {
                        "action": "finish",
                        "answer": "string",
                        "evidence": {
                            "knowledge_ids": [],
                            "source_ids": [],
                            "lens_ids": [],
                        },
                        "stop_reason": "answer|insufficient-trusted-knowledge",
                    },
                },
            }
            try:
                planner_calls += 1
                raw_response = self.provider.choose_action(request)
                response = (
                    raw_response
                    if isinstance(raw_response, PlannerResponse)
                    else PlannerResponse(action=raw_response)
                )
                planner_input_tokens += response.input_tokens
                planner_output_tokens += response.output_tokens
                planner_latency_ms += response.latency_ms
                if response.estimated_cost_usd is not None:
                    estimated_cost_usd += response.estimated_cost_usd
                    has_cost = True
            except Exception:
                return finish("planner-provider-error")
            try:
                action = _validate_planner_action(response.action)
            except WorkspaceError:
                return finish("planner-invalid-output")
            if action["action"] == "insufficient":
                return finish("insufficient-trusted-knowledge")
            if action["action"] in {"answer", "finish"}:
                cited = set().union(*(set(action["evidence"][key]) for key in action["evidence"]))
                if not cited.issubset(observed_ids):
                    return finish("planner-invalid-citation")
                return finish(
                    action.get("stop_reason", "answer"),
                    answer=action["answer"],
                    evidence=action["evidence"],
                )

            if len(trace) >= self.config.max_steps:
                break

            arguments = dict(action["arguments"])
            if "limit" in arguments:
                arguments["limit"] = min(arguments["limit"], self.config.max_results)
            result = self.service.call(action["tool"], arguments)
            serialized = json.dumps(result, sort_keys=True, ensure_ascii=False, default=str)
            event = {
                "step": len(trace) + 1,
                "tool": action["tool"],
                "input": _trace_input(action["tool"], arguments),
                "result_ids": _result_ids(result),
                "result_count": len(result) if isinstance(result, list) else 1,
                "context_chars": len(serialized),
            }
            if context_chars + len(serialized) > self.config.max_context_chars:
                event["status"] = "context-budget-exceeded"
                trace.append(event)
                return finish("context-budget")
            event["status"] = "completed"
            trace.append(event)
            context_chars += len(serialized)
            observed_ids.update(event["result_ids"])
            observations.append({"step": event["step"], "tool": action["tool"], "result": result})

        return finish("step-limit")


def assert_trace_is_safe(trace: list[dict[str, Any]]) -> None:
    serialized = json.dumps(trace, sort_keys=True, ensure_ascii=False)
    if SENSITIVE.search(serialized) or "chain_of_thought" in serialized.casefold():
        raise WorkspaceError("navigation trace contains sensitive or private reasoning data")
    if re.search(r"(?:^|[\s\"'])/(?:Users|home|private|tmp)/", serialized):
        raise WorkspaceError("navigation trace contains a local absolute path")


def canonical_lens_count(root: Path) -> int:
    """Small inspection helper used by the evaluation and rebuild tests."""
    return len(list_lens_records(root))

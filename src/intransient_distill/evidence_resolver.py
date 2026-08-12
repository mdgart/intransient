from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any, Protocol

from .live_budget import LiveBudgetExceeded
from .mvp import WorkspaceError
from .navigation import MemoryNavigationService, PlannerResponse, _score, _terms

EVIDENCE_BUNDLE_FORMAT_VERSION = 1


@dataclass(frozen=True)
class EvidenceRequirement:
    id: str
    text: str


@dataclass(frozen=True)
class KnowledgeRequest:
    text: str
    requirements: tuple[str, ...] = ()
    starting_resource_ids: tuple[str, ...] = ()
    lens_id: str | None = None
    temporal_requirement: str | None = None
    require_confirmed: bool = True

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise WorkspaceError("knowledge request text is required")


@dataclass(frozen=True)
class EvidenceBundle:
    """Versioned authoritative context payload; diagnostics intentionally live elsewhere."""

    format_version: int
    status: str
    request: dict[str, Any]
    requirements: tuple[dict[str, Any], ...]
    evidence: tuple[dict[str, Any], ...]
    relationship_paths: tuple[dict[str, Any], ...]
    unresolved_requirement_ids: tuple[str, ...]
    resolution: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True)
class ResolverResult:
    bundle: EvidenceBundle
    diagnostics: tuple[dict[str, Any], ...] = ()
    operations: tuple[dict[str, Any], ...] = ()
    provider_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def context_payload(self) -> dict[str, Any]:
        """Return only authoritative evidence suitable for a downstream model or tool."""
        return self.bundle.to_dict()

    def to_dict(self) -> dict[str, Any]:
        return {
            "bundle": self.bundle.to_dict(),
            "diagnostics": list(self.diagnostics),
            "operations": list(self.operations),
            "provider_calls": self.provider_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
        }


class EvidenceCandidateSelector(Protocol):
    name: str
    model: str | None

    def select_candidates(
        self, request: dict[str, Any], *, schema: dict[str, Any]
    ) -> PlannerResponse | dict[str, Any]: ...


@dataclass(frozen=True)
class EvidenceResolverConfig:
    max_candidates: int = 20
    max_selected: int = 10
    max_operations: int = 20
    max_invalid_retries: int = 1

    def __post_init__(self) -> None:
        if not 1 <= self.max_candidates <= 100:
            raise WorkspaceError("max_candidates must be between 1 and 100")
        if not 1 <= self.max_selected <= self.max_candidates:
            raise WorkspaceError("max_selected must be between 1 and max_candidates")
        if not 1 <= self.max_operations <= 100:
            raise WorkspaceError("max_operations must be between 1 and 100")
        if not 0 <= self.max_invalid_retries <= 2:
            raise WorkspaceError("max_invalid_retries must be between 0 and 2")


class CandidateDecisionError(WorkspaceError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def candidate_selection_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "decision": {"enum": ["selected", "no-supported-candidate"]},
            "candidate_ids": {"type": "array", "items": {"type": "string"}},
            "supported_requirement_ids": {
                "type": "array",
                "items": {"type": "string"},
            },
        },
        "required": ["decision", "candidate_ids", "supported_requirement_ids"],
        "additionalProperties": False,
    }


def validate_candidate_decision(
    value: Any, *, offered_ids: set[str], requirement_ids: set[str]
) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {
        "decision",
        "candidate_ids",
        "supported_requirement_ids",
    }:
        raise CandidateDecisionError("invalid-candidate-decision-shape")
    selected = value["candidate_ids"]
    supported = value["supported_requirement_ids"]
    if not isinstance(selected, list) or not all(isinstance(item, str) for item in selected):
        raise CandidateDecisionError("invalid-candidate-identifiers")
    if not isinstance(supported, list) or not all(isinstance(item, str) for item in supported):
        raise CandidateDecisionError("invalid-requirement-identifiers")
    if not set(selected).issubset(offered_ids):
        raise CandidateDecisionError("unoffered-candidate-identifier")
    if not set(supported).issubset(requirement_ids):
        raise CandidateDecisionError("unoffered-requirement-identifier")
    if value["decision"] == "no-supported-candidate":
        if selected or supported:
            raise CandidateDecisionError("none-decision-with-selection")
    elif value["decision"] == "selected":
        if not selected or not supported:
            raise CandidateDecisionError("selected-decision-without-support")
    else:
        raise CandidateDecisionError("unknown-candidate-decision")
    return {
        "decision": value["decision"],
        "candidate_ids": list(dict.fromkeys(selected)),
        "supported_requirement_ids": list(dict.fromkeys(supported)),
    }


class ReferenceEvidenceConsumer:
    """Compatibility renderer; it consumes the public bundle and is not resolver core."""

    def render(self, bundle: EvidenceBundle) -> str:
        if bundle.status in {"insufficient", "resolver-error"}:
            return "Insufficient trusted Intransient knowledge to answer this question."
        claims: list[str] = []
        for item in bundle.evidence:
            if item.get("resolution_role") != "selected":
                continue
            statement = item.get("statement")
            content = item.get("content")
            if isinstance(statement, str) and statement.strip():
                claims.append(statement.strip())
            elif isinstance(content, str) and content.strip():
                claims.append(content.strip())
        return " ".join(dict.fromkeys(claims)) or (
            "Insufficient trusted Intransient knowledge to answer this question."
        )


class GenericContextExporter:
    """Provider-neutral handoff that preserves the bundle serialization unchanged."""

    content_type = "application/vnd.intransient.evidence-bundle+json;version=1"

    def export(self, bundle: EvidenceBundle) -> str:
        return bundle.to_json()


class EvidenceResolver:
    """Deterministic evidence orchestration with optional bounded semantic selection."""

    def __init__(
        self,
        service: MemoryNavigationService,
        selector: EvidenceCandidateSelector | None = None,
        config: EvidenceResolverConfig | None = None,
    ) -> None:
        self.service = service
        self.selector = selector
        self.config = config or EvidenceResolverConfig()

    def resolve(self, knowledge_request: KnowledgeRequest | str) -> ResolverResult:
        request = (
            knowledge_request
            if isinstance(knowledge_request, KnowledgeRequest)
            else KnowledgeRequest(knowledge_request)
        )
        requirements = tuple(
            EvidenceRequirement(f"requirement-{index:03d}", text.strip())
            for index, text in enumerate(request.requirements or (request.text,), 1)
            if text.strip()
        )
        diagnostics: list[dict[str, Any]] = []
        operations: list[dict[str, Any]] = []
        candidates: dict[str, dict[str, Any]] = {}
        paths: list[dict[str, Any]] = []
        calls = input_tokens = output_tokens = 0
        try:
            self._generate_candidates(request, requirements, candidates, operations)
            if self.selector is None:
                decision = self._deterministic_selection(request, requirements, candidates)
            else:
                decision = None
                recovery: str | None = None
                for attempt in range(self.config.max_invalid_retries + 1):
                    payload = {
                        "original_request": request.text,
                        "requirements": [asdict(item) for item in requirements],
                        "candidates": [
                            self._candidate_summary(item) for item in candidates.values()
                        ],
                        "recovery": {"error_code": recovery} if recovery else None,
                    }
                    try:
                        calls += 1
                        raw = self.selector.select_candidates(
                            payload, schema=candidate_selection_schema()
                        )
                        response = raw if isinstance(raw, PlannerResponse) else PlannerResponse(raw)
                        input_tokens += response.input_tokens
                        output_tokens += response.output_tokens
                        decision = validate_candidate_decision(
                            response.action,
                            offered_ids=set(candidates),
                            requirement_ids={item.id for item in requirements},
                        )
                        break
                    except CandidateDecisionError as exc:
                        diagnostics.append({"kind": "invalid-decision", "code": exc.code})
                        recovery = exc.code
                        if attempt >= self.config.max_invalid_retries:
                            return self._error(
                                request,
                                requirements,
                                diagnostics,
                                operations,
                                "invalid-decision-recovery-exhausted",
                                calls,
                                input_tokens,
                                output_tokens,
                            )
                assert decision is not None
            selected = [candidates[item] for item in decision["candidate_ids"]]
            selected = self._expand_evidence(selected, paths, operations)
            return self._bundle(
                request,
                requirements,
                selected,
                paths,
                set(decision["supported_requirement_ids"]),
                diagnostics,
                operations,
                calls,
                input_tokens,
                output_tokens,
            )
        except LiveBudgetExceeded as exc:
            return self._error(
                request,
                requirements,
                diagnostics,
                operations,
                exc.reason,
                calls,
                input_tokens,
                output_tokens,
            )
        except (OSError, RuntimeError, WorkspaceError):
            return self._error(
                request,
                requirements,
                diagnostics,
                operations,
                "resolver-system-failure",
                calls,
                input_tokens,
                output_tokens,
            )

    def _record(
        self, operations: list[dict[str, Any]], operation: str, result_ids: list[str]
    ) -> None:
        if len(operations) >= self.config.max_operations:
            raise WorkspaceError("resolver operation budget exhausted")
        operations.append({"operation": operation, "result_ids": list(dict.fromkeys(result_ids))})

    def _generate_candidates(
        self,
        request: KnowledgeRequest,
        requirements: tuple[EvidenceRequirement, ...],
        candidates: dict[str, dict[str, Any]],
        operations: list[dict[str, Any]],
    ) -> None:
        for resource_id in request.starting_resource_ids:
            try:
                item = self.service.get_knowledge(resource_id)
            except WorkspaceError:
                item = self.service.get_source(resource_id)
            candidates[item["id"]] = item
            self._record(operations, "retrieve-known-resource", [item["id"]])
        if request.starting_resource_ids and len(requirements) == 1 and not request.lens_id:
            return
        if request.lens_id:
            lens = self.service.read_lens(request.lens_id)
            self._record(operations, "read-lens", [lens["id"]])
            for item in lens["knowledge"]:
                candidates[item["id"]] = {**item, "_lens_id": lens["id"]}
        elif not request.starting_resource_ids:
            lenses = self.service.list_lenses(request.text, 1)
            self._record(operations, "find-lens", [item["id"] for item in lenses])
            if lenses:
                lens = self.service.read_lens(lenses[0]["id"])
                self._record(operations, "read-lens", [lens["id"]])
                for item in lens["knowledge"]:
                    candidates[item["id"]] = {**item, "_lens_id": lens["id"]}
        for requirement in requirements:
            results = self.service.search_knowledge(
                requirement.text, min(self.config.max_candidates, self.service.limits.max_results)
            )
            self._record(operations, "search-knowledge", [item["id"] for item in results])
            for item in results:
                candidates.setdefault(item["id"], item)
            if len(candidates) < self.config.max_candidates:
                for term in _terms(requirement.text)[:4]:
                    results = self.service.search_knowledge(
                        term,
                        min(self.config.max_candidates, self.service.limits.max_results),
                    )
                    self._record(operations, "search-knowledge", [item["id"] for item in results])
                    for item in results:
                        candidates.setdefault(item["id"], item)
                        if len(candidates) >= self.config.max_candidates:
                            break
                    if len(candidates) >= self.config.max_candidates:
                        break
        ordered = sorted(candidates.items())[: self.config.max_candidates]
        candidates.clear()
        candidates.update(ordered)

    def _deterministic_selection(
        self,
        request: KnowledgeRequest,
        requirements: tuple[EvidenceRequirement, ...],
        candidates: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        selected: list[str] = []
        supported: list[str] = []
        for requirement in requirements:
            ranked = sorted(
                (
                    (_score(requirement.text, self._candidate_text(item)), item_id)
                    for item_id, item in candidates.items()
                    if item.get("resource_type") == "confirmed-knowledge"
                ),
                key=lambda item: (-item[0], item[1]),
            )
            matches = [item_id for score, item_id in ranked if score > 0]
            if len(requirements) == 1 and request.starting_resource_ids:
                matches = [
                    resource_id
                    for resource_id in request.starting_resource_ids
                    if resource_id in candidates
                ]
            if matches:
                supported.append(requirement.id)
                selected.extend(matches[:2])
        selected = list(dict.fromkeys(selected))[: self.config.max_selected]
        return {
            "decision": "selected" if selected else "no-supported-candidate",
            "candidate_ids": selected,
            "supported_requirement_ids": supported if selected else [],
        }

    @staticmethod
    def _candidate_text(item: dict[str, Any]) -> str:
        return " ".join(
            str(item.get(key) or "") for key in ("title", "statement", "content", "excerpt")
        )

    def _candidate_summary(self, item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": item["id"],
            "resource_type": item.get("resource_type"),
            "type": item.get("type"),
            "current": item.get("current"),
            "text": self._candidate_text(item)[:512],
        }

    def _expand_evidence(
        self,
        selected: list[dict[str, Any]],
        paths: list[dict[str, Any]],
        operations: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        materialized: dict[str, dict[str, Any]] = {}
        pending = [(candidate, "selected") for candidate in selected]
        while pending and len(materialized) < self.config.max_selected * 3:
            candidate, role = pending.pop(0)
            if candidate["id"] in materialized:
                continue
            item = (
                self.service.get_knowledge(candidate["id"])
                if candidate.get("resource_type") == "confirmed-knowledge"
                else self.service.get_source(candidate["id"])
            )
            item["resolution_role"] = role
            materialized[item["id"]] = item
            self._record(operations, "retrieve-selected-resource", [item["id"]])
            lens_id = candidate.get("_lens_id")
            if isinstance(lens_id, str):
                paths.append({"type": "lens_member", "source": lens_id, "target": item["id"]})
            if item.get("resource_type") == "confirmed-knowledge":
                for relationship in item.get("relationships", []):
                    paths.append(
                        {
                            "type": relationship["type"],
                            "source": item["id"],
                            "target": relationship["target"],
                        }
                    )
                    if relationship["type"] != "derived_from":
                        try:
                            related = self.service.get_knowledge(relationship["target"])
                        except WorkspaceError:
                            related = None
                        if related is not None and related["id"] not in materialized:
                            pending.append((related, "related"))
                for source_id in item.get("source_ids", []):
                    if source_id not in materialized:
                        source = self.service.get_source(source_id)
                        source["resolution_role"] = "provenance"
                        materialized[source_id] = source
                        self._record(operations, "attach-provenance", [source_id])
                    paths.append(
                        {"type": "derived_from", "source": item["id"], "target": source_id}
                    )
        return [materialized[key] for key in sorted(materialized)]

    def _bundle(
        self,
        request: KnowledgeRequest,
        requirements: tuple[EvidenceRequirement, ...],
        evidence: list[dict[str, Any]],
        paths: list[dict[str, Any]],
        supported: set[str],
        diagnostics: list[dict[str, Any]],
        operations: list[dict[str, Any]],
        calls: int,
        input_tokens: int,
        output_tokens: int,
    ) -> ResolverResult:
        unresolved = tuple(item.id for item in requirements if item.id not in supported)
        if supported and not unresolved:
            status = "complete"
        elif supported:
            status = "partial"
        else:
            status = "insufficient"
        requirement_records_list: list[dict[str, Any]] = []
        for item in requirements:
            supporting_ids = sorted(
                evidence_item["id"]
                for evidence_item in evidence
                if evidence_item.get("resource_type") == "confirmed-knowledge"
                and _score(item.text, self._candidate_text(evidence_item)) > 0
            )
            if item.id in supported and not supporting_ids:
                supporting_ids = sorted(
                    evidence_item["id"]
                    for evidence_item in evidence
                    if evidence_item.get("resource_type") == "confirmed-knowledge"
                    and evidence_item.get("resolution_role") == "selected"
                )
            requirement_records_list.append(
                {
                    "id": item.id,
                    "text": item.text,
                    "status": "supported" if item.id in supported else "unresolved",
                    "supported_by": supporting_ids,
                }
            )
        requirement_records = tuple(requirement_records_list)
        evidence_records = tuple(
            {
                **{key: value for key, value in item.items() if not key.startswith("_")},
                "trust": (
                    {
                        "state": item.get("state"),
                        "derivation": item.get("derivation"),
                        "review_basis": "human-confirmed",
                    }
                    if item.get("resource_type") == "confirmed-knowledge"
                    else {
                        "state": "source-evidence",
                        "review_basis": "not-confirmed-knowledge",
                    }
                ),
                "temporal_status": (
                    "current"
                    if item.get("current") is True
                    else "superseded"
                    if item.get("current") is False
                    else "not-applicable"
                ),
            }
            for item in evidence
        )
        unique_paths = {(item["type"], item["source"], item["target"]): item for item in paths}
        bundle = EvidenceBundle(
            EVIDENCE_BUNDLE_FORMAT_VERSION,
            status,
            {
                "text": request.text,
                "starting_resource_ids": list(request.starting_resource_ids),
                "lens_id": request.lens_id,
                "temporal_requirement": request.temporal_requirement,
                "require_confirmed": request.require_confirmed,
            },
            requirement_records,
            evidence_records,
            tuple(unique_paths[key] for key in sorted(unique_paths)),
            unresolved,
            {
                "model_assistance_used": self.selector is not None,
                "selector": getattr(self.selector, "name", None),
                "selected_resource_count": len(evidence_records),
            },
        )
        return ResolverResult(
            bundle, tuple(diagnostics), tuple(operations), calls, input_tokens, output_tokens
        )

    def _error(
        self,
        request: KnowledgeRequest,
        requirements: tuple[EvidenceRequirement, ...],
        diagnostics: list[dict[str, Any]],
        operations: list[dict[str, Any]],
        code: str,
        calls: int,
        input_tokens: int,
        output_tokens: int,
    ) -> ResolverResult:
        diagnostics.append({"kind": "resolver-error", "code": code})
        bundle = EvidenceBundle(
            EVIDENCE_BUNDLE_FORMAT_VERSION,
            "resolver-error",
            {
                "text": request.text,
                "starting_resource_ids": list(request.starting_resource_ids),
                "lens_id": request.lens_id,
                "temporal_requirement": request.temporal_requirement,
                "require_confirmed": request.require_confirmed,
            },
            tuple(
                {"id": item.id, "text": item.text, "status": "unresolved", "supported_by": []}
                for item in requirements
            ),
            (),
            (),
            tuple(item.id for item in requirements),
            {
                "model_assistance_used": self.selector is not None,
                "selector": getattr(self.selector, "name", None),
                "selected_resource_count": 0,
            },
        )
        return ResolverResult(
            bundle, tuple(diagnostics), tuple(operations), calls, input_tokens, output_tokens
        )

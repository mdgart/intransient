"""Deterministic authoritative knowledge state resolution.

This layer wraps the existing Evidence Resolver. The Evidence Resolver answers
"which trusted records are relevant and where did they come from?"; this layer
answers "which one governs this scope right now, why, and according to whom?".

No model call participates in authority, scope, supersession, or temporal
resolution. Model assistance may only widen candidate discovery.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

from .evidence_resolver import EvidenceResolver, KnowledgeRequest
from .mvp import (
    ROOT_SCOPE,
    WorkspaceError,
    authority_may_govern,
    list_governed_claims,
    load_authority_policy,
    normalize_scope,
    parse_instant,
    scope_covers,
    scope_depth,
)
from .navigation import MemoryNavigationService, _score

RESOLVED_STATE_FORMAT_VERSION = 1

CURRENT = "current"
CONTESTED = "contested"
SUPERSEDED = "superseded"
INSUFFICIENT = "insufficient"
RESOLUTIONS = (CURRENT, CONTESTED, SUPERSEDED, INSUFFICIENT)

EXCLUSION_REASONS = (
    "superseded",
    "expired",
    "not-yet-valid",
    "out-of-scope",
    "narrower-scope-exception",
    "overridden-by-scope-exception",
    "unauthorized-authority",
    "unknown-authority",
    "lower-authority",
)

STALE_REASONS = frozenset({"superseded", "expired"})
NON_GOVERNING_CONFLICT_REASONS = frozenset(
    {"superseded", "expired", "lower-authority", "unauthorized-authority", "unknown-authority"}
)


@dataclass(frozen=True)
class StateRequest:
    """One question about the governing state of a project area."""

    question: str
    scope: str | None = None
    topic: str | None = None
    as_of: str | None = None
    lens_id: str | None = None

    def __post_init__(self) -> None:
        if not self.question.strip():
            raise WorkspaceError("state request question is required")
        if self.scope is not None:
            object.__setattr__(self, "scope", normalize_scope(self.scope, "request scope"))
        if self.as_of is not None:
            object.__setattr__(
                self, "as_of", parse_instant(self.as_of, "request as_of").isoformat()
            )

    def as_of_instant(self, default: datetime) -> datetime:
        return default if self.as_of is None else parse_instant(self.as_of, "request as_of")


@dataclass(frozen=True)
class ResolvedStateBundle:
    """Versioned authoritative state payload consumed by an external AI tool."""

    format_version: int
    resolution: str
    reason: str
    question: str
    scope: str
    topic: str | None
    as_of: str
    governing_claim: dict[str, Any] | None
    authority: dict[str, Any] | None
    validity: dict[str, Any] | None
    contested_claims: tuple[dict[str, Any], ...]
    corroborating_claims: tuple[dict[str, Any], ...]
    supporting_evidence: tuple[str, ...]
    contradicting_evidence: tuple[str, ...]
    supersedes: tuple[str, ...]
    superseded_by: tuple[str, ...]
    excluded: tuple[dict[str, Any], ...]
    evidence_bundle: dict[str, Any] | None
    diagnostics: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))

    @property
    def non_governing_ids(self) -> tuple[str, ...]:
        """Records the consumer must not treat as the current governing state."""
        return tuple(sorted({item["resource_id"] for item in self.excluded}))

    @property
    def excluded_as_stale(self) -> tuple[str, ...]:
        return tuple(
            sorted(item["resource_id"] for item in self.excluded if item["reason"] in STALE_REASONS)
        )


def _normalized_statement(value: str) -> str:
    return " ".join(str(value).casefold().split())


def _claim_text(claim: dict[str, Any]) -> str:
    governance = claim["governance"]
    return " ".join(
        (
            claim["statement"],
            governance["topic"].replace("-", " "),
            governance["scope"].replace("/", " "),
        )
    )


class KnowledgeStateResolver:
    """Deterministic resolution of the governing state for one scope and topic."""

    def __init__(
        self,
        service: MemoryNavigationService,
        *,
        evidence_resolver: EvidenceResolver | None = None,
        default_now: datetime | None = None,
    ) -> None:
        self.service = service
        self.evidence_resolver = evidence_resolver or EvidenceResolver(service)
        self.default_now = default_now or datetime.now(UTC)

    # -- candidate discovery -------------------------------------------------

    def _select_topic(
        self,
        request: StateRequest,
        claims: list[dict[str, Any]],
        scope: str | None,
        diagnostics: list[dict[str, Any]],
    ) -> str | None:
        """Match a question to one governed topic, or surface ambiguity as a failure."""
        if request.topic is not None:
            return request.topic
        scored: dict[str, int] = {}
        for claim in claims:
            claim_scope = claim["governance"]["scope"]
            if scope is not None and not (
                scope_covers(claim_scope, scope) or scope_covers(scope, claim_scope)
            ):
                continue
            topic = claim["governance"]["topic"]
            scored[topic] = max(scored.get(topic, 0), _score(request.question, _claim_text(claim)))
        ranked = [item for item in sorted(scored.items(), key=lambda x: (-x[1], x[0])) if item[1]]
        if not ranked:
            diagnostics.append({"kind": "topic-selection", "code": "no-topic-match"})
            return None
        if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
            diagnostics.append(
                {
                    "kind": "topic-selection",
                    "code": "ambiguous-topic",
                    "topics": sorted(item[0] for item in ranked if item[1] == ranked[0][1]),
                }
            )
            return None
        return ranked[0][0]

    @staticmethod
    def _derive_scope(request: StateRequest, on_topic: list[dict[str, Any]]) -> str:
        """Without a scope hint, answer in the scope of the question's best-matching claim.

        Ties resolve to the most general scope, so an unqualified question gets the
        general rule rather than a region-specific exception.
        """
        ranked = sorted(
            (
                -_score(request.question, _claim_text(claim)),
                scope_depth(claim["governance"]["scope"]),
                claim["governance"]["scope"],
            )
            for claim in on_topic
        )
        return ranked[0][2] if ranked else ROOT_SCOPE

    # -- resolution ----------------------------------------------------------

    def resolve(self, request: StateRequest | str) -> ResolvedStateBundle:
        state_request = request if isinstance(request, StateRequest) else StateRequest(request)
        diagnostics: list[dict[str, Any]] = []
        as_of = state_request.as_of_instant(self.default_now)
        claims = list_governed_claims(self.service.root)
        topic = self._select_topic(state_request, claims, state_request.scope, diagnostics)
        if topic is None:
            code = diagnostics[-1]["code"] if diagnostics else "no-topic-match"
            return self._insufficient(
                state_request, state_request.scope or ROOT_SCOPE, None, as_of, code, [], diagnostics
            )

        policy = load_authority_policy(self.service.root)
        on_topic = sorted(
            (claim for claim in claims if claim["governance"]["topic"] == topic),
            key=lambda item: item["id"],
        )
        scope = state_request.scope or self._derive_scope(state_request, on_topic)
        index = {claim["id"]: claim for claim in on_topic}
        superseded_by: dict[str, list[str]] = {}
        for claim in on_topic:
            for relationship in claim["relationships"]:
                if relationship["type"] == "supersedes":
                    superseded_by.setdefault(relationship["target"], []).append(claim["id"])

        excluded: list[dict[str, Any]] = []
        survivors: list[dict[str, Any]] = []
        ended: list[dict[str, Any]] = []
        for claim in on_topic:
            reason = self._exclusion_reason(claim, scope, as_of, policy, superseded_by, index)
            if reason is None:
                survivors.append(claim)
                continue
            excluded.append(self._exclusion(claim, reason, superseded_by))
            if reason in STALE_REASONS:
                ended.append(claim)

        if not survivors:
            if ended:
                latest = max(ended, key=lambda item: (item["governance"]["valid_from"], item["id"]))
                return self._bundle(
                    state_request,
                    SUPERSEDED,
                    "governing-claim-ended-without-successor",
                    scope,
                    topic,
                    as_of,
                    latest,
                    [],
                    [],
                    excluded,
                    policy,
                    superseded_by,
                    index,
                    diagnostics,
                )
            reasons = {
                item["reason"]
                for item in excluded
                if item["reason"] not in {"out-of-scope", "narrower-scope-exception"}
            }
            if reasons and reasons <= {"not-yet-valid"}:
                code = "no-claim-yet"
            elif reasons & {"unauthorized-authority", "unknown-authority"}:
                code = "only-unauthorized-claims"
            else:
                code = "no-governable-claim"
            return self._insufficient(
                state_request, scope, topic, as_of, code, excluded, diagnostics
            )

        best_depth = max(scope_depth(item["governance"]["scope"]) for item in survivors)
        specific = [
            item for item in survivors if scope_depth(item["governance"]["scope"]) == best_depth
        ]
        specific_ids = {item["id"] for item in specific}
        excluded.extend(
            self._exclusion(item, "overridden-by-scope-exception", superseded_by)
            for item in survivors
            if item["id"] not in specific_ids
        )

        best_rank = max(policy[item["governance"]["authority"]]["rank"] for item in specific)
        top = [
            item
            for item in specific
            if policy[item["governance"]["authority"]]["rank"] == best_rank
        ]
        top_ids = {item["id"] for item in top}
        excluded.extend(
            self._exclusion(item, "lower-authority", superseded_by)
            for item in specific
            if item["id"] not in top_ids
        )

        if len({_normalized_statement(item["statement"]) for item in top}) > 1:
            return self._bundle(
                state_request,
                CONTESTED,
                "equal-authority-disagreement",
                scope,
                topic,
                as_of,
                None,
                top,
                [],
                excluded,
                policy,
                superseded_by,
                index,
                diagnostics,
            )
        governing = max(top, key=lambda item: (item["governance"]["valid_from"], item["id"]))
        corroborating = [item for item in top if item["id"] != governing["id"]]
        return self._bundle(
            state_request,
            CURRENT,
            "corroborated-claim" if corroborating else "single-authoritative-claim",
            scope,
            topic,
            as_of,
            governing,
            [],
            corroborating,
            excluded,
            policy,
            superseded_by,
            index,
            diagnostics,
        )

    @staticmethod
    def _exclusion(
        claim: dict[str, Any], reason: str, superseded_by: dict[str, list[str]]
    ) -> dict[str, Any]:
        return {
            "resource_id": claim["id"],
            "reason": reason,
            "scope": claim["governance"]["scope"],
            "authority": claim["governance"]["authority"],
            "statement": claim["statement"],
            "superseded_by": sorted(superseded_by.get(claim["id"], [])),
        }

    def _exclusion_reason(
        self,
        claim: dict[str, Any],
        scope: str,
        as_of: datetime,
        policy: dict[str, dict[str, Any]],
        superseded_by: dict[str, list[str]],
        index: dict[str, dict[str, Any]],
    ) -> str | None:
        governance = claim["governance"]
        if not scope_covers(governance["scope"], scope):
            return (
                "narrower-scope-exception"
                if scope_covers(scope, governance["scope"])
                else "out-of-scope"
            )
        if parse_instant(governance["valid_from"], "valid_from") > as_of:
            return "not-yet-valid"
        end = self._effective_end(claim, scope, superseded_by, policy, index)
        if end is not None and as_of >= end:
            return (
                "superseded"
                if self._successor_ids(claim, scope, superseded_by, index)
                else ("expired")
            )
        authority = policy.get(governance["authority"])
        if authority is None:
            return "unknown-authority"
        if not authority_may_govern(authority, governance["scope"]):
            return "unauthorized-authority"
        return None

    @staticmethod
    def _successor_ids(
        claim: dict[str, Any],
        scope: str,
        superseded_by: dict[str, list[str]],
        index: dict[str, dict[str, Any]],
    ) -> list[str]:
        """Successors that actually reach the requested scope; others end nothing here."""
        return sorted(
            successor_id
            for successor_id in superseded_by.get(claim["id"], [])
            if successor_id in index
            and scope_covers(index[successor_id]["governance"]["scope"], scope)
        )

    def _effective_end(
        self,
        claim: dict[str, Any],
        scope: str,
        superseded_by: dict[str, list[str]],
        policy: dict[str, dict[str, Any]],
        index: dict[str, dict[str, Any]],
    ) -> datetime | None:
        """A claim ends at its own valid_until or when an authorized successor begins."""
        ends: list[datetime] = []
        declared = claim["governance"]["valid_until"]
        if declared is not None:
            ends.append(parse_instant(declared, "valid_until"))
        for successor_id in self._successor_ids(claim, scope, superseded_by, index):
            successor = index[successor_id]
            authority = policy.get(successor["governance"]["authority"])
            if authority is None or not authority_may_govern(
                authority, successor["governance"]["scope"]
            ):
                continue
            ends.append(parse_instant(successor["governance"]["valid_from"], "valid_from"))
        return min(ends) if ends else None

    # -- bundle assembly -----------------------------------------------------

    def _evidence_bundle(self, request: StateRequest, resource_ids: list[str]) -> dict[str, Any]:
        knowledge_request = KnowledgeRequest(
            request.question,
            starting_resource_ids=tuple(resource_ids),
            lens_id=request.lens_id,
            temporal_requirement=request.as_of,
        )
        return self.evidence_resolver.resolve(knowledge_request).bundle.to_dict()

    @staticmethod
    def _claim_summary(claim: dict[str, Any]) -> dict[str, Any]:
        return {
            "resource_id": claim["id"],
            "statement": claim["statement"],
            "authority": claim["governance"]["authority"],
            "scope": claim["governance"]["scope"],
            "source_ids": list(claim["source_ids"]),
        }

    def _bundle(
        self,
        request: StateRequest,
        resolution: str,
        reason: str,
        scope: str,
        topic: str,
        as_of: datetime,
        governing: dict[str, Any] | None,
        contested: list[dict[str, Any]],
        corroborating: list[dict[str, Any]],
        excluded: list[dict[str, Any]],
        policy: dict[str, dict[str, Any]],
        superseded_by: dict[str, list[str]],
        index: dict[str, dict[str, Any]],
        diagnostics: list[dict[str, Any]],
    ) -> ResolvedStateBundle:
        principals = ([governing] if governing else []) + contested + corroborating
        supports: list[str] = []
        supersedes: list[str] = []
        for claim in principals:
            for relationship in claim["relationships"]:
                if relationship["type"] == "supports":
                    supports.append(relationship["target"])
                elif relationship["type"] == "supersedes":
                    supersedes.append(relationship["target"])
            supports.extend(claim["source_ids"])
        authority_record = None
        validity = None
        if governing is not None:
            governance = governing["governance"]
            authority = policy.get(governance["authority"], {})
            authority_record = {
                "source": governance["authority"],
                "rank": authority.get("rank"),
                "governs": list(authority.get("governs", [])),
                "approved_by": governing.get("confirmed_by"),
                "approved_at": governing.get("confirmed_at"),
            }
            end = self._effective_end(governing, scope, superseded_by, policy, index)
            validity = {
                "valid_from": governance["valid_from"],
                "valid_until": governance["valid_until"],
                "effective_until": None if end is None else end.isoformat(),
            }
        contradicting = sorted(
            {
                item["resource_id"]
                for item in excluded
                if item["reason"] in NON_GOVERNING_CONFLICT_REASONS
            }
            | {item["id"] for item in contested}
        )
        return ResolvedStateBundle(
            RESOLVED_STATE_FORMAT_VERSION,
            resolution,
            reason,
            request.question,
            scope,
            topic,
            as_of.isoformat(),
            None
            if governing is None
            else {
                **self._claim_summary(governing),
                "type": governing["type"],
                "topic": governing["governance"]["topic"],
            },
            authority_record,
            validity,
            tuple(self._claim_summary(item) for item in sorted(contested, key=lambda x: x["id"])),
            tuple(
                self._claim_summary(item) for item in sorted(corroborating, key=lambda x: x["id"])
            ),
            tuple(sorted(dict.fromkeys(supports))),
            tuple(contradicting),
            tuple(sorted(dict.fromkeys(supersedes))),
            tuple(self._successor_ids(governing, scope, superseded_by, index)) if governing else (),
            tuple(sorted(excluded, key=lambda item: (item["reason"], item["resource_id"]))),
            self._evidence_bundle(request, [item["id"] for item in principals]),
            tuple(diagnostics),
        )

    def _insufficient(
        self,
        request: StateRequest,
        scope: str,
        topic: str | None,
        as_of: datetime,
        reason: str,
        excluded: list[dict[str, Any]],
        diagnostics: list[dict[str, Any]],
    ) -> ResolvedStateBundle:
        return ResolvedStateBundle(
            RESOLVED_STATE_FORMAT_VERSION,
            INSUFFICIENT,
            reason,
            request.question,
            scope,
            topic,
            as_of.isoformat(),
            None,
            None,
            None,
            (),
            (),
            (),
            tuple(sorted({item["resource_id"] for item in excluded})),
            (),
            (),
            tuple(sorted(excluded, key=lambda item: (item["reason"], item["resource_id"]))),
            self._evidence_bundle(request, []),
            tuple(diagnostics),
        )

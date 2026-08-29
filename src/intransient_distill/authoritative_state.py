from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import yaml

STATE_BUNDLE_FORMAT_VERSION = 1
StateStatus = Literal["CURRENT", "CONTESTED", "SUPERSEDED", "INSUFFICIENT"]


def _instant(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


@dataclass(frozen=True)
class StateRequest:
    question: str
    scope: str
    as_of: str
    subject: str
    resource_id: str | None = None


@dataclass(frozen=True)
class ResolvedStateBundle:
    format_version: int
    status: StateStatus
    request: dict[str, Any]
    governing_claim_ids: tuple[str, ...]
    superseded_claim_ids: tuple[str, ...]
    contested_claim_ids: tuple[str, ...]
    evidence: tuple[dict[str, Any], ...]
    relationship_paths: tuple[dict[str, str], ...]
    exclusions: tuple[dict[str, str], ...]
    explanation: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))


class KnowledgeStateResolver:
    """Deterministic resolver over explicit authority, scope, time, and relationships."""

    def __init__(self, records: list[dict[str, Any]], authority_ranks: dict[str, int]) -> None:
        self.records = {item["id"]: item for item in records}
        self.authority_ranks = authority_ranks

    @staticmethod
    def _scope_applies(record: dict[str, Any], scope: str) -> bool:
        declared = record["scope"]
        return declared == scope or (
            bool(record.get("applies_to_descendants")) and scope.startswith(f"{declared}/")
        )

    @staticmethod
    def _valid(record: dict[str, Any], as_of: datetime) -> bool:
        start = _instant(record["valid_from"])
        end = _instant(record["valid_until"]) if record.get("valid_until") else None
        return start <= as_of and (end is None or as_of < end)

    def resolve(self, request: StateRequest) -> ResolvedStateBundle:
        as_of = _instant(request.as_of)
        related = [r for r in self.records.values() if r["subject"] == request.subject]
        exclusions: list[dict[str, str]] = []
        eligible: list[dict[str, Any]] = []
        for record in related:
            reason = None
            if record["review_state"] != "confirmed":
                reason = "not-human-confirmed"
            elif not self._scope_applies(record, request.scope):
                reason = "out-of-scope"
            elif not self._valid(record, as_of):
                reason = "outside-validity-window"
            elif record["authority"] not in self.authority_ranks:
                reason = "unknown-authority"
            if reason:
                exclusions.append({"id": record["id"], "reason": reason})
            else:
                eligible.append(record)

        if request.resource_id and request.resource_id not in {r["id"] for r in eligible}:
            return self._bundle(
                request,
                "INSUFFICIENT",
                [],
                (),
                (),
                (),
                [],
                exclusions,
                (f"{request.resource_id} is not applicable at the requested scope and time.",),
            )

        superseded_by: dict[str, str] = {}
        paths: list[dict[str, str]] = []
        for record in eligible:
            for relation in record.get("relationships", []):
                if relation["type"] in {"derived_from", "supports", "contradicts", "supersedes"}:
                    paths.append({"source": record["id"], **relation})
                if relation["type"] == "supersedes" and relation["target"] in self.records:
                    superseded_by[relation["target"]] = record["id"]

        if request.resource_id:
            target = self.records.get(request.resource_id)
            if target and target["id"] in superseded_by:
                return self._bundle(
                    request,
                    "SUPERSEDED",
                    [self.records[superseded_by[target["id"]]], target],
                    (),
                    (target["id"],),
                    (),
                    paths,
                    exclusions,
                    (
                        f"{target['id']} is displaced by "
                        f"{superseded_by[target['id']]} as of the request.",
                    ),
                )

        active = [r for r in eligible if r["id"] not in superseded_by]
        if not active:
            return self._bundle(
                request,
                "INSUFFICIENT",
                [],
                (),
                tuple(sorted(superseded_by)),
                (),
                paths,
                exclusions,
                ("No human-confirmed, in-scope, temporally valid governing claim exists.",),
            )
        top_rank = max(self.authority_ranks[r["authority"]] for r in active)
        governing = [r for r in active if self.authority_ranks[r["authority"]] == top_rank]
        for record in active:
            if record not in governing:
                exclusions.append({"id": record["id"], "reason": "lower-authority"})
        statements = {r["statement"] for r in governing}
        contested = len(statements) > 1
        status: StateStatus = "CONTESTED" if contested else "CURRENT"
        governing_ids = tuple(sorted(r["id"] for r in governing))
        return self._bundle(
            request,
            status,
            governing,
            governing_ids if not contested else (),
            tuple(sorted(superseded_by)),
            governing_ids if contested else (),
            paths,
            exclusions,
            (
                "Equal governing authority contains incompatible claims; "
                "human resolution is required."
                if contested
                else "Selected the highest-authority applicable current claim.",
            ),
        )

    def _bundle(
        self,
        request: StateRequest,
        status: StateStatus,
        evidence: list[dict[str, Any]],
        governing: tuple[str, ...],
        superseded: tuple[str, ...],
        contested: tuple[str, ...],
        paths: list[dict[str, str]],
        exclusions: list[dict[str, str]],
        explanation: tuple[str, ...],
    ) -> ResolvedStateBundle:
        included = {item["id"] for item in evidence}
        relevant_paths = tuple(
            sorted(
                (p for p in paths if p["source"] in included or p["target"] in included),
                key=lambda p: (p["source"], p["type"], p["target"]),
            )
        )
        projected = tuple(
            {
                key: item[key]
                for key in (
                    "id",
                    "statement",
                    "subject",
                    "scope",
                    "authority",
                    "valid_from",
                    "valid_until",
                    "review_state",
                    "source_ids",
                    "evidence",
                )
            }
            for item in sorted(evidence, key=lambda value: value["id"])
        )
        return ResolvedStateBundle(
            STATE_BUNDLE_FORMAT_VERSION,
            status,
            asdict(request),
            governing,
            superseded,
            contested,
            projected,
            relevant_paths,
            tuple(sorted(exclusions, key=lambda item: (item["id"], item["reason"]))),
            explanation,
        )


def load_statebench(path: Path) -> dict[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("format_version") != 1:
        raise ValueError("StateBench format_version must be 1")
    return value


def _simple_retrieval(case: dict[str, Any], records: list[dict[str, Any]]) -> tuple[str, ...]:
    terms = set(case["question"].lower().replace("?", "").split())
    scored = []
    for item in records:
        haystack = f"{item['statement']} {item['subject']} {item['scope']}".lower().split()
        score = len(terms.intersection(haystack))
        if score:
            scored.append((score, item["valid_from"], item["id"]))
    return tuple(item[2] for item in sorted(scored, reverse=True)[:1])


def _reviewed_graph(case: dict[str, Any], records: list[dict[str, Any]]) -> tuple[str, ...]:
    confirmed = [item for item in records if item["review_state"] == "confirmed"]
    superseded = {
        rel["target"]
        for item in confirmed
        for rel in item.get("relationships", [])
        if rel["type"] == "supersedes"
    }
    return _simple_retrieval(case, [item for item in confirmed if item["id"] not in superseded])


def evaluate_statebench(corpus_path: Path, truth_path: Path) -> dict[str, Any]:
    corpus = load_statebench(corpus_path)
    truth = load_statebench(truth_path)
    expected = {item["id"]: item for item in truth["cases"]}
    resolver = KnowledgeStateResolver(corpus["records"], corpus["authority_ranks"])
    results: dict[str, list[dict[str, Any]]] = {
        name: [] for name in ("retrieval", "reviewed-graph", "candidate")
    }
    for case in corpus["cases"]:
        target = expected[case["id"]]
        request = StateRequest(
            **{
                key: case.get(key)
                for key in ("question", "scope", "as_of", "subject", "resource_id")
            }
        )
        bundle = resolver.resolve(request)
        strategies = {
            "retrieval": ("CURRENT", _simple_retrieval(case, corpus["records"])),
            "reviewed-graph": ("CURRENT", _reviewed_graph(case, corpus["records"])),
            "candidate": (
                bundle.status,
                bundle.governing_claim_ids
                or bundle.contested_claim_ids
                or bundle.superseded_claim_ids,
            ),
        }
        for name, (status, ids) in strategies.items():
            results[name].append(
                {
                    "id": case["id"],
                    "status_correct": status == target["status"],
                    "governing_state_correct": set(ids) == set(target["claim_ids"]),
                    "stale_leakage": status == "CURRENT"
                    and bool(set(ids).intersection(target.get("stale_ids", []))),
                    "category": case["category"],
                }
            )
    summaries = {}
    for name, rows in results.items():
        summaries[name] = {
            "cases": len(rows),
            "status_correct": sum(row["status_correct"] for row in rows),
            "governing_state_correct": sum(row["governing_state_correct"] for row in rows),
            "stale_leakage": sum(row["stale_leakage"] for row in rows),
        }
    return {"format_version": 1, "summaries": summaries, "results": results}

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from .capture import CaptureMetadata
from .knowledge_state import CURRENT, KnowledgeStateResolver, StateRequest
from .mvp import ingest_bytes, initialize, propose, review_accept, write_authority_policy
from .navigation import MemoryNavigationService, _score
from .navigation_eval import _proposal_node, _SyntheticProvider


def _load(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _clock(value: str):
    instant = datetime.fromisoformat(value)
    return lambda: instant


def reviewed_claims(packet_path: Path, reviews_path: Path) -> list[dict[str, Any]]:
    packet = _load(packet_path)
    candidates = {item["id"]: item for item in packet["candidates"]}
    reviews = [json.loads(line) for line in reviews_path.read_text(encoding="utf-8").splitlines()]
    claims = []
    for review in reviews:
        if review["action"] not in {"accept", "edit"}:
            continue
        candidate = candidates[review["candidate_id"]]
        annotation = review["final_annotation"]
        claims.append(
            {
                "id": candidate["id"],
                "statement": candidate["proposed_governing_claim"],
                "evidence": candidate["evidence_excerpt"],
                "source_date": candidate["source_date"],
                "source_id": f"discussion-{candidate['id']}",
                "type": "spec" if annotation["classification"] == "governing-spec" else "decision",
                "governance": {
                    key: annotation[key]
                    for key in ("topic", "scope", "authority", "valid_from", "valid_until")
                },
                "supersedes": list(annotation.get("supersedes") or []),
                "supports": list(annotation.get("supports") or []),
            }
        )
    return claims


def build_reviewed_workspace(root: Path, claims: list[dict[str, Any]]) -> Path:
    latest = max(datetime.fromisoformat(item["source_date"]) for item in claims)
    initialize(root, "Real history governance evaluation", lambda: latest)
    write_authority_policy(
        root,
        [{"id": "repository-maintainer", "rank": 100, "governs": ["intransient"]}],
        lambda: latest,
    )
    for item in claims:
        clock = _clock(item["source_date"])
        ingest_bytes(
            root,
            item["evidence"].encode("utf-8"),
            f"{item['source_id']}.md",
            clock=clock,
            metadata=CaptureMetadata(
                source_system="repository-history",
                capture_mode="file-import",
                title=item["statement"],
                occurred_at=item["source_date"],
            ),
            capture_id=item["source_id"],
        )
        proposal_item = {**item, "confirmed_at": item["source_date"]}
        run = propose(
            root,
            item["source_id"],
            "offline-real-history-fixture",
            "distillation-v2",
            _SyntheticProvider(item["source_id"], _proposal_node(proposal_item)),
            clock,
        )
        review_accept(
            root,
            run["run_id"],
            item["id"],
            governance=item["governance"],
            supports=item["supports"],
            clock=clock,
        )
    return root


def _baseline(
    records: list[dict[str, Any]], case: dict[str, Any], *, reviewed_only: bool
) -> dict[str, Any]:
    as_of = datetime.fromisoformat(case.get("as_of") or "9999-12-31T00:00:00+00:00")
    ranked = []
    for item in records:
        if datetime.fromisoformat(item["source_date"]) > as_of:
            continue
        score = _score(case["question"], item["statement"])
        if score:
            ranked.append((score, item["source_date"], item["id"]))
    if not ranked:
        return {"resolution": "insufficient", "id": None, "presented_ids": []}
    selected = max(ranked)[2]
    return {"resolution": CURRENT, "id": selected, "presented_ids": [selected]}


def run_real_history_evaluation(
    packet_path: Path,
    reviews_path: Path,
    questions_path: Path,
    workspace: Path,
) -> dict[str, Any]:
    packet = _load(packet_path)
    cases = _load(questions_path)["cases"]
    claims = reviewed_claims(packet_path, reviews_path)
    accepted = {item["id"] for item in claims}
    all_records = [
        {
            "id": item["id"],
            "statement": item["proposed_governing_claim"],
            "source_date": item["source_date"],
        }
        for item in packet["candidates"]
    ]
    build_reviewed_workspace(workspace, claims)
    resolver = KnowledgeStateResolver(MemoryNavigationService(workspace))
    systems: dict[str, list[dict[str, Any]]] = {
        "retrieval": [],
        "reviewed_graph": [],
        "state_resolver": [],
    }
    for case in cases:
        answers = {
            "retrieval": _baseline(all_records, case, reviewed_only=False),
            "reviewed_graph": _baseline(claims, case, reviewed_only=True),
        }
        bundle = resolver.resolve(
            StateRequest(
                case["question"],
                topic=case["topic"],
                scope=case["scope"],
                as_of=case.get("as_of"),
            )
        )
        answers["state_resolver"] = {
            "resolution": bundle.resolution,
            "id": None if bundle.governing_claim is None else bundle.governing_claim["resource_id"],
            "presented_ids": []
            if bundle.governing_claim is None
            else [bundle.governing_claim["resource_id"]],
            "contested_ids": [item["resource_id"] for item in bundle.contested_claims],
            "reason": bundle.reason,
        }
        for name, answer in answers.items():
            correct = answer["resolution"] == case["expected_resolution"] and answer[
                "id"
            ] == case.get("expected_id")
            systems[name].append(
                {
                    "case_id": case["id"],
                    "category": case["category"],
                    "correct": correct,
                    "answer": answer,
                    "non_governing_leakage": [
                        item for item in answer["presented_ids"] if item not in accepted
                    ],
                }
            )
    summaries = {}
    for name, rows in systems.items():
        summaries[name] = {
            "cases": len(rows),
            "governing_state_correct": sum(item["correct"] for item in rows),
            "historical_correct": sum(
                item["correct"] for item in rows if item["category"] == "historical"
            ),
            "historical_cases": sum(item["category"] == "historical" for item in rows),
            "insufficiency_correct": sum(
                item["correct"] for item in rows if item["category"] == "insufficient"
            ),
            "insufficiency_cases": sum(item["category"] == "insufficient" for item in rows),
            "non_governing_leakage_cases": sum(
                bool(item["non_governing_leakage"]) for item in rows
            ),
            "contested_cases": 0,
        }
    return {"format_version": 1, "summaries": summaries, "results": systems}

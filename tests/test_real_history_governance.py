from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from intransient_distill.real_history_governance import (
    _materiality,
    extract_candidates,
    review_metrics,
    write_independent_packet,
)

ROOT = Path(__file__).resolve().parents[1]


def test_independent_packet_excludes_proposals_and_reviews(tmp_path: Path) -> None:
    source = tmp_path / "packet.yaml"
    source.write_text(
        yaml.safe_dump(
            {
                "format_version": 2,
                "candidate_count": 1,
                "candidates": [
                    {
                        "id": "history-1",
                        "proposed_governing_claim": "Only humans may confirm knowledge.",
                        "source_type": "document-change",
                        "source_title": "Review policy",
                        "source_date": "2026-01-01T00:00:00+00:00",
                        "source_file": "AGENTS.md",
                        "commit_identifier": "1",
                        "pr_identifier": "PR #1",
                        "evidence_locator": "git:1",
                        "evidence_excerpt": "Only humans may confirm knowledge.",
                        "extended_context": "Context before. Only humans may confirm knowledge.",
                        "derivation": "explicit-in-source",
                        "proposal": {"topic": "secret-proposal"},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    output = write_independent_packet(source, tmp_path / "independent.yaml")
    packet = yaml.safe_load(output.read_text(encoding="utf-8"))
    assert "proposal" not in packet["candidates"][0]
    assert "secret-proposal" not in output.read_text(encoding="utf-8")


def test_metrics_measure_actions_time_and_field_edits(tmp_path: Path) -> None:
    packet = tmp_path / "packet.yaml"
    packet.write_text(yaml.safe_dump({"candidate_count": 2}), encoding="utf-8")
    reviews = tmp_path / "reviews.jsonl"
    records = [
        {
            "action": "accept",
            "review_seconds": 10,
            "changed_fields": [],
            "final_annotation": {
                "authority": "owner",
                "scope": "project",
                "valid_from": "2026-01-01",
                "supersedes": [],
            },
        },
        {
            "action": "edit",
            "review_seconds": 40,
            "changed_fields": ["scope"],
            "final_annotation": {
                "authority": "owner",
                "scope": "capture",
                "valid_from": "2026-01-02",
                "supersedes": ["old"],
            },
        },
    ]
    reviews.write_text("".join(json.dumps(item) + "\n" for item in records), encoding="utf-8")
    result = review_metrics(packet, reviews)
    assert result["complete"] is True
    assert result["action_percent"]["accept"] == 50.0
    assert result["per_field_edit_percent"]["scope"] == 50.0
    assert result["review_seconds"] == {"median": 25.0, "p75": 40, "p90": 40}


def test_real_extraction_produces_atomic_source_claims_not_commit_activities() -> None:
    candidates, summary = extract_candidates(ROOT, limit=10)
    assert len(candidates) == 10
    assert summary["filtered_activity_or_heading_count"] > 0
    forbidden = {"Establish project handoff", "Document source connectors"}
    assert not forbidden.intersection(item.proposed_governing_claim for item in candidates)
    for item in candidates:
        assert item.proposed_governing_claim.endswith((".", "!", "?"))
        claim_terms = set(re.findall(r"[a-z0-9]+", item.proposed_governing_claim.lower()))
        evidence_terms = set(re.findall(r"[a-z0-9]+", item.evidence_excerpt.lower()))
        assert len(claim_terms & evidence_terms) / len(claim_terms) >= 0.9


def test_materiality_excludes_local_capture_mechanics_from_governance_review() -> None:
    for claim in (
        "Each message body is audited independently so an embedded wrapper cannot escape.",
        "If the stable anchor cannot be found, use a 32-pixel scroll fallback.",
    ):
        classification, materiality = _materiality(
            claim, "governing-decision", "docs/BROWSER_CAPTURE.md", "PR #11"
        )
        assert classification == "implementation-detail"
        assert materiality["worth_human_governance_review"] is False

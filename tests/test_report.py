from __future__ import annotations

from intransient_distill.report import ERROR_CATEGORIES, generate_report


def test_report_contains_required_human_review_sections(valid_data: dict) -> None:
    ground_truth = {
        "expected_nodes": [
            {"id": "decision-1", "type": "decision", "statement": "Use the small schema."}
        ],
        "excluded_candidates": [
            {
                "id": "candidate-large",
                "candidate_type": "decision",
                "statement": "Use the large schema.",
            }
        ],
        "expected_relationships": [
            {"from": "decision-1", "type": "supersedes", "to": "candidate-large"}
        ],
    }
    report = generate_report(ground_truth, valid_data)
    for heading in (
        "Expected knowledge nodes",
        "Proposed knowledge nodes",
        "Expected excluded candidates",
        "Proposed items that may match excluded candidates",
        "Expected supersession",
        "Proposed supersession",
        "Unmatched expected nodes",
        "Unmatched proposed nodes",
        "Reviewer checklist for semantic equivalence",
    ):
        assert heading in report
    for category in ERROR_CATEGORIES:
        assert category in report

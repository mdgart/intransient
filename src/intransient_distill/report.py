from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

ERROR_CATEGORIES = [
    "missed decision",
    "invented or over-promoted decision",
    "believable false decision",
    "duplicate or fragmented node",
    "incorrect merge",
    "missed or incorrect supersession",
    "wrong derivation mode",
    "weak or missing provenance",
    "useful ambiguity surfaced for review",
]


def _similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, left.casefold(), right.casefold()).ratio()


def _table(nodes: list[dict[str, Any]], expected: bool = False) -> list[str]:
    lines = ["| ID | Type | Statement |", "| --- | --- | --- |"]
    for node in nodes:
        node_id = node.get("id") if expected else node.get("provisional_id")
        node_type = node.get("type", node.get("candidate_type", ""))
        statement = str(node.get("statement", "")).replace("|", "\\|")
        lines.append(f"| {node_id} | {node_type} | {statement} |")
    if not nodes:
        lines.append("| — | — | None |")
    return lines


def generate_report(ground_truth: dict[str, Any], proposed: dict[str, Any]) -> str:
    expected = ground_truth.get("expected_nodes", [])
    excluded = ground_truth.get("excluded_candidates", [])
    proposed_nodes = proposed.get("nodes", [])
    candidates = []
    for node in proposed_nodes:
        matches = [
            item for item in excluded if _similarity(node["statement"], item["statement"]) >= 0.45
        ]
        if matches:
            candidates.append((node, matches))
    expected_supersession = [
        rel
        for rel in ground_truth.get("expected_relationships", [])
        if rel.get("type") == "supersedes"
    ]
    proposed_supersession = [
        {"from": node["provisional_id"], **rel}
        for node in proposed_nodes
        for rel in node.get("relationships", [])
        if rel.get("type") == "supersedes"
    ]
    unmatched_expected = [
        node
        for node in expected
        if not any(
            _similarity(node["statement"], item["statement"]) >= 0.55 for item in proposed_nodes
        )
    ]
    unmatched_proposed = [
        node
        for node in proposed_nodes
        if not any(_similarity(node["statement"], item["statement"]) >= 0.55 for item in expected)
    ]
    lines = [
        "# Distillation comparison report",
        "",
        "> Similarity suggestions are reviewer aids, not precision measurements or label changes.",
        "",
        "## Expected knowledge nodes",
        "",
        *_table(expected, expected=True),
        "",
        "## Proposed knowledge nodes",
        "",
        *_table(proposed_nodes),
        "",
        "## Expected excluded candidates",
        "",
        *_table(excluded, expected=True),
        "",
        "## Proposed items that may match excluded candidates",
        "",
    ]
    if candidates:
        for node, matches in candidates:
            lines.append(
                f"- `{node['provisional_id']}` may match: "
                + ", ".join(f"`{x['id']}`" for x in matches)
            )
    else:
        lines.append("- None suggested.")
    lines.extend(["", "## Expected supersession", ""])
    lines.extend(f"- `{x['from']}` supersedes `{x['to']}`" for x in expected_supersession)
    if not expected_supersession:
        lines.append("- None.")
    lines.extend(["", "## Proposed supersession", ""])
    lines.extend(f"- `{x['from']}` supersedes `{x['target']}`" for x in proposed_supersession)
    if not proposed_supersession:
        lines.append("- None.")
    lines.extend(
        ["", "## Unmatched expected nodes", "", *_table(unmatched_expected, expected=True)]
    )
    lines.extend(["", "## Unmatched proposed nodes", "", *_table(unmatched_proposed)])
    lines.extend(
        [
            "",
            "## Reviewer checklist for semantic equivalence",
            "",
            "- [ ] Review every suggested match; wording need not be exact.",
            "- [ ] Confirm proposals are actual project knowledge, not advice or brainstorming.",
            "- [ ] Confirm agreement is not treated as blanket approval.",
            "- [ ] Confirm future vision is not promoted into a current decision.",
            "- [ ] Confirm superseded recommendations are not presented as current.",
            "- [ ] Confirm evidence is precise and supports the entire statement.",
            "- [ ] Confirm derivation mode is correct.",
            "- [ ] Record reviewer judgment without editing ground-truth labels.",
            "",
            "## Error categories",
            "",
        ]
    )
    lines.extend(f"- [ ] {category}" for category in ERROR_CATEGORIES)
    return "\n".join(lines) + "\n"

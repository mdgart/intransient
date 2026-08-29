from __future__ import annotations

import json
import math
import re
import subprocess
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from statistics import median
from typing import Any

import yaml

FORMAT_VERSION = 2
REVIEW_ACTIONS = {"accept", "edit", "reject", "ambiguous", "skip"}
FIELDS = ("topic", "scope", "authority", "valid_from", "valid_until", "supersedes")
NORMATIVE = re.compile(
    r"\b(must|must not|should|should not|never|only|require[sd]?|cannot|do not|"
    r"may not|remains?|authoritative|canonical|out of scope|supersedes?|replaces?|"
    r"is separate|are separate|is derived|is immutable|are immutable|source of truth)\b",
    re.IGNORECASE,
)
ACTIVITY = re.compile(
    r"^(add|build|create|document|establish|expand|fix|implement|record|refine|"
    r"update|spike|test|close)\b.{0,80}$",
    re.IGNORECASE,
)
WORD = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class Candidate:
    id: str
    proposed_governing_claim: str
    why_extracted: str
    source_type: str
    source_title: str
    source_date: str
    source_file: str
    commit_identifier: str
    pr_identifier: str | None
    evidence_locator: str
    evidence_excerpt: str
    extended_context: str
    derivation: str
    proposal: dict[str, Any]
    later_history: tuple[dict[str, str], ...] = ()


def _git(root: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(["git", *args], cwd=root, check=check, text=True, capture_output=True)
    return result.stdout


def _clean(line: str) -> str:
    text = line.strip().lstrip("*-+> ").strip().replace("**", "").replace("*", "")
    return re.sub(r"\s+", " ", text).strip()


def _sentences(line: str) -> list[str]:
    clean = _clean(line)
    if not clean or clean.startswith(("#", "|", "```", "[")) or clean.endswith(":"):
        return []
    values = [item.strip() for item in re.split(r"(?<=[.!?])\s+|;\s+", clean) if item.strip()]
    normalized = []
    for value in values:
        value = value.rstrip(";")
        value = value[:1].upper() + value[1:]
        normalized.append(value if value.endswith((".", "!", "?")) else f"{value}.")
    return normalized


def _logical_block(lines: list[str], index: int) -> tuple[int, int, str]:
    """Join a Markdown bullet/paragraph wrapped across physical source lines."""

    def boundary(line: str) -> bool:
        stripped = line.lstrip()
        return not stripped or stripped.startswith(("#", "- ", "* ", "+ ", "|", "```"))

    start = index
    while start > 0:
        previous = lines[start - 1]
        current = lines[start]
        if not previous.strip() or previous.lstrip().startswith(("#", "|", "```")):
            break
        if current.lstrip().startswith(("- ", "* ", "+ ")):
            break
        start -= 1
        if lines[start].lstrip().startswith(("- ", "* ", "+ ")):
            break
    end = start + 1
    while end < len(lines):
        line = lines[end]
        if boundary(line):
            break
        end += 1
    return start, end, " ".join(_clean(line) for line in lines[start:end])


def _is_atomic_claim(text: str) -> bool:
    if len(text) < 28 or len(text) > 320 or ACTIVITY.fullmatch(text):
        return False
    contextual = (
        "it ",
        "this ",
        "that ",
        "the result ",
        "statements ",
        "optional ",
        "mechanism ",
        "guarantees ",
        "model, ",
        "human-reviewed mvp workflow",
    )
    if text.count(";") or text.lower().startswith(contextual):
        return False
    return bool(NORMATIVE.search(text))


def _topic_scope(text: str) -> tuple[str, str]:
    lower = text.lower()
    rules = (
        (
            ("provider-neutral", "same intransient workspace", "project knowledge belongs"),
            "cross-provider-memory",
            "intransient",
        ),
        (
            (
                "browser",
                "chatgpt",
                "capture",
                "transcript",
                "message body",
                "code fence",
                "stable anchor",
                "scroll position",
            ),
            "capture",
            "intransient/capture",
        ),
        (
            ("resolver", "evidence bundle", "answer renderer"),
            "evidence-resolution",
            "intransient/read-path",
        ),
        (
            ("navigation", "planner", "memory operation"),
            "navigation",
            "intransient/read-path/navigation",
        ),
        (
            ("prompt", "distill", "proposal", "proposed-knowledge schema"),
            "distillation",
            "intransient/distillation",
        ),
        (("source", "connector", "ingest"), "sources", "intransient/sources"),
        (("budget", "provider call", "spend"), "provider-spend", "intransient/live-evaluation"),
        (("sqlite", "markdown", "yaml", "canonical"), "storage", "intransient/workspace"),
        (("review", "confirmed", "human"), "review-governance", "intransient/review"),
        (("lens",), "knowledge-lens", "intransient/lenses"),
        (("mcp",), "mcp-boundary", "intransient/integrations"),
        (("private", "credential", "cookie", "token"), "privacy", "intransient"),
    )
    for terms, topic, scope in rules:
        if any(term in lower for term in terms):
            return topic, scope
    return "product-boundary", "intransient"


def _proposal(
    claim: str,
    date: str,
    prior: dict[str, str],
    source_file: str,
    pr_identifier: str | None,
) -> dict[str, Any]:
    topic, scope = _topic_scope(claim)
    lower = claim.lower()
    supersedes = []
    if topic in prior and re.search(r"\b(supersedes?|replaces?|no longer|instead)\b", lower):
        supersedes = [prior[topic]]
    if re.search(
        r"\b(did not|was not retained|cannot be asserted retroactively|often chooses|"
        r"manual inspection found|results? (?:show|showed|found))\b",
        lower,
    ):
        normative_classification = "non-governing-evidence"
    elif re.search(r"\b(previously|historical|at the time|was)\b", lower):
        normative_classification = "non-governing-evidence"
    else:
        normative_classification = "governing-decision"
    classification, materiality = _materiality(
        claim, normative_classification, source_file, pr_identifier
    )
    return {
        "classification": classification,
        "normative_classification": normative_classification,
        "materiality": materiality,
        "topic": topic,
        "scope": scope,
        "authority": "repository-maintainer",
        "valid_from": date,
        "valid_until": None,
        "supersedes": supersedes,
        "supports": [],
    }


def _materiality(
    claim: str,
    normative_classification: str,
    source_file: str,
    pr_identifier: str | None,
) -> tuple[str, dict[str, Any]]:
    lower = claim.lower()
    if normative_classification == "non-governing-evidence":
        rationale = "This records an observation or historical limitation, not a future rule."
        return "non-governing-evidence", _materiality_record(False, rationale)
    implementation_signals = (
        "message body is audited",
        "each body is audited",
        "embedded wrapper",
        "unclosed code fence",
        "stable anchor",
        "pixel scroll position",
        "32-pixel tolerance",
        "paragraphs inside one authoritative root",
        "serialized representations inside the same dom owner",
        "observation counters",
        "copied `## assistant 15`",
        "message count and user/assistant/other counts",
        "authoritative roots must still be selected",
    )
    if any(signal in lower for signal in implementation_signals):
        rationale = (
            "This constrains the current implementation, but a future worker normally needs the "
            "higher-level capture-fidelity requirement rather than authoritative resolution of "
            "this mechanism."
        )
        return "implementation-detail", _materiality_record(False, rationale)
    if source_file.startswith("docs/AUTHORITATIVE_STATE_") and pr_identifier is None:
        rationale = (
            "This belongs to the unmerged state-resolver experiment and is not established policy."
        )
        return "unclear", _materiality_record(False, rationale)
    decision_signals = (
        "provider-neutral intransient workspace",
        "knowledge model must not depend",
        "product must not assume that every platform",
        "human must judge",
        "never user decisions unless",
        "human participant's commitment",
        "must remain representable",
        "human review has first created",
        "scope`, `authority`, and validity",
        "provider structurally cannot claim authority",
    )
    spec_signals = (
        "must not be represented as a complete",
        "never credentials",
        "never commit it",
        "must remain distinguishable",
        "capture-id reuse",
        "never send ground truth",
        "canonical data remains intact",
        "browser dom cannot prove",
        "supported fallback should be",
        "diagnostics report only aggregate",
        "cannot promote or downgrade capture evidence",
        "search excludes superseded",
        "every pin must resolve",
        "dry-run estimate",
        "pricing must block",
        "receiver.json",
        "save partial snapshot",
        "earlier target cannot be identified safely",
    )
    if any(signal in lower for signal in decision_signals):
        rationale = (
            "This changes future product or governance choices and stale use could cross a trust "
            "or product boundary."
        )
        return "governing-decision", _materiality_record(True, rationale)
    if any(signal in lower for signal in spec_signals):
        rationale = (
            "This is a durable safety, integrity, or trust-boundary requirement whose stale "
            "version could materially change future behavior."
        )
        return "governing-spec", _materiality_record(True, rationale)
    rationale = (
        "The claim is normative, but the bounded extractor cannot establish that resolving its "
        "current state is worth ongoing governance review."
    )
    return "unclear", _materiality_record(False, rationale)


def _materiality_record(material: bool, rationale: str) -> dict[str, Any]:
    return {
        "constrains_future_work_beyond_immediate_step": material,
        "stale_or_missing_could_materially_change_work": material,
        "useful_as_resolved_state": material,
        "worth_human_governance_review": material,
        "rationale": rationale,
    }


def _added_lines(root: Path, commit: str, path: str) -> set[str]:
    patch = _git(root, "show", "--format=", "--unified=0", commit, "--", path)
    return {
        _clean(line[1:])
        for line in patch.splitlines()
        if line.startswith("+") and not line.startswith("+++") and _clean(line[1:])
    }


def _context(lines: list[str], index: int, radius: int) -> str:
    return "\n".join(lines[max(0, index - radius) : index + radius + 1]).strip()


def _pr_map(root: Path) -> dict[str, str]:
    mapping: dict[str, str] = {}
    merges = _git(root, "log", "main", "--merges", "--format=%H%x09%s", check=False)
    for row in merges.splitlines():
        merge, subject = row.split("\t", 1)
        match = re.search(r"#(\d+)", subject)
        if match:
            for commit in _git(root, "rev-list", f"{merge}^1..{merge}^2", check=False).splitlines():
                mapping.setdefault(commit, f"PR #{match.group(1)}")
    return mapping


def _terms(text: str) -> set[str]:
    stop = {"the", "and", "for", "that", "with", "from", "this", "must", "should", "only"}
    return {term for term in WORD.findall(text.lower()) if len(term) > 3 and term not in stop}


def _downgrade_restatements(candidates: list[Candidate]) -> list[Candidate]:
    """Keep repeated material claims as evidence, but review only the latest restatement."""
    later_material: list[set[str]] = []
    result: list[Candidate] = []
    for item in reversed(candidates):
        classification = item.proposal["classification"]
        terms = _terms(item.proposed_governing_claim)
        duplicate = classification in {"governing-decision", "governing-spec"} and any(
            len(terms & other) >= 5 and len(terms & other) / max(1, len(terms | other)) >= 0.65
            for other in later_material
        )
        if duplicate:
            proposal = dict(item.proposal)
            proposal["classification"] = "non-governing-evidence"
            proposal["materiality"] = _materiality_record(
                False,
                "This is an earlier restatement of the same material rule; retain it as "
                "evidence without paying for a duplicate governance review.",
            )
            item = replace(item, proposal=proposal)
        elif classification in {"governing-decision", "governing-spec"}:
            later_material.append(terms)
        result.append(item)
    return list(reversed(result))


def extract_candidates(root: Path, *, limit: int = 45) -> tuple[list[Candidate], dict[str, Any]]:
    """Extract atomic normative claims from real changed document text."""
    history = _git(root, "log", "--no-merges", "--reverse", "--format=%H%x09%cI%x09%s")
    commits = [row.split("\t", 2) for row in history.splitlines() if row.strip()]
    pr_by_commit = _pr_map(root)
    candidates: list[Candidate] = []
    filtered_activities = 0
    seen: set[str] = set()
    prior: dict[str, str] = {}
    for commit, instant, _commit_title in commits:
        changed = _git(root, "show", "--format=", "--name-only", commit).splitlines()
        for path in (item for item in changed if item.endswith(".md")):
            content = _git(root, "show", f"{commit}:{path}", check=False)
            if not content:
                continue
            lines = content.splitlines()
            title = next((_clean(line[1:]) for line in lines if line.startswith("# ")), path)
            added = _added_lines(root, commit, path)
            processed_blocks: set[int] = set()
            for index, line in enumerate(lines):
                if _clean(line) not in added:
                    continue
                block_start, block_end, block = _logical_block(lines, index)
                if block_start in processed_blocks:
                    continue
                processed_blocks.add(block_start)
                parts = _sentences(block)
                if not parts and ACTIVITY.fullmatch(_clean(block)):
                    filtered_activities += 1
                for claim in parts:
                    if not _is_atomic_claim(claim):
                        if ACTIVITY.fullmatch(claim):
                            filtered_activities += 1
                        continue
                    normalized = " ".join(WORD.findall(claim.lower()))
                    if normalized in seen:
                        continue
                    seen.add(normalized)
                    proposal = _proposal(claim, instant, prior, path, pr_by_commit.get(commit))
                    candidate_id = f"history-{commit[:8]}-{len(candidates) + 1:03d}"
                    signal = NORMATIVE.search(claim)
                    candidates.append(
                        Candidate(
                            candidate_id,
                            claim,
                            f"Explicit normative language ({signal.group(0)!r}) appears "
                            "in durable project documentation.",
                            "document-change",
                            title,
                            instant,
                            path,
                            commit,
                            pr_by_commit.get(commit),
                            f"git:{commit}:{path}#L{block_start + 1}",
                            "\n".join(
                                lines[max(0, block_start - 2) : min(len(lines), block_end + 2)]
                            ).strip(),
                            "\n".join(
                                lines[max(0, block_start - 10) : min(len(lines), block_end + 10)]
                            ).strip(),
                            "explicit-in-source",
                            proposal,
                        )
                    )
                    prior[proposal["topic"]] = candidate_id
    candidates = _downgrade_restatements(candidates)
    strength = {
        "must": 6,
        "never": 6,
        "cannot": 6,
        "only": 5,
        "canonical": 5,
        "authoritative": 5,
        "supersedes": 5,
        "require": 4,
        "should": 3,
    }
    # Drop later fragments/restatements when a more complete proposition contains them.
    complete_first = sorted(
        candidates, key=lambda item: len(item.proposed_governing_claim), reverse=True
    )
    deduplicated: list[Candidate] = []
    normalized_claims: list[str] = []
    for item in complete_first:
        normalized = " ".join(WORD.findall(item.proposed_governing_claim.lower()))
        if any(
            normalized in prior_claim or prior_claim in normalized
            for prior_claim in normalized_claims
        ):
            continue
        deduplicated.append(item)
        normalized_claims.append(normalized)
    ranked = sorted(
        deduplicated,
        key=lambda item: max(
            (
                score
                for word, score in strength.items()
                if word in item.proposed_governing_claim.lower()
            ),
            default=2,
        ),
        reverse=True,
    )
    selected_unsorted: list[Candidate] = []
    per_commit: Counter[str] = Counter()
    for item in ranked:
        if per_commit[item.commit_identifier] >= 4:
            continue
        selected_unsorted.append(item)
        per_commit[item.commit_identifier] += 1
        if len(selected_unsorted) == limit:
            break
    selected = sorted(selected_unsorted, key=lambda item: (item.source_date, item.id))
    enriched = []
    for index, item in enumerate(selected):
        terms = _terms(item.proposed_governing_claim)
        later = []
        for other in selected[index + 1 :]:
            overlap = terms & _terms(other.proposed_governing_claim)
            union = terms | _terms(other.proposed_governing_claim)
            if (
                item.proposal["topic"] == other.proposal["topic"]
                and len(overlap) >= 3
                and len(overlap) / max(1, len(union)) >= 0.25
            ):
                later.append(
                    {
                        "candidate_id": other.id,
                        "date": other.source_date,
                        "claim": other.proposed_governing_claim,
                        "relationship": "potentially-conflicting-or-superseding; reviewer decides",
                    }
                )
        enriched.append(replace(item, later_history=tuple(later[:4])))
    source_counts = Counter(item.source_file for item in selected)
    classification_counts = Counter(item.proposal["classification"] for item in selected)
    summary = {
        "candidate_count": len(enriched),
        "derived_from_commits": len(enriched),
        "derived_from_prs": sum(item.pr_identifier is not None for item in enriched),
        "derived_from_docs": len(enriched),
        "sources_with_multiple_claims": sum(count > 1 for count in source_counts.values()),
        "filtered_activity_or_heading_count": filtered_activities,
        "classification_counts": dict(sorted(classification_counts.items())),
        "timed_governance_review_count": sum(
            classification_counts[item] for item in ("governing-decision", "governing-spec")
        ),
        "downgraded_from_normative_governing": sum(
            item.proposal["normative_classification"] == "governing-decision"
            and item.proposal["classification"] not in {"governing-decision", "governing-spec"}
            for item in selected
        ),
    }
    return enriched, summary


def write_packet(root: Path, output: Path, *, limit: int = 45) -> Path:
    candidates, summary = extract_candidates(root, limit=limit)
    packet = {
        "format_version": FORMAT_VERSION,
        "trial_status": "awaiting-candidate-set-approval",
        "source": "repository-document-history",
        "quality_summary": summary,
        "candidate_count": len(candidates),
        "candidates": [asdict(item) for item in candidates],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(yaml.safe_dump(packet, sort_keys=False), encoding="utf-8")
    return output


def write_independent_packet(packet_path: Path, output: Path) -> Path:
    packet = yaml.safe_load(packet_path.read_text(encoding="utf-8"))
    fields = (
        "id",
        "proposed_governing_claim",
        "source_type",
        "source_title",
        "source_date",
        "source_file",
        "commit_identifier",
        "pr_identifier",
        "evidence_locator",
        "evidence_excerpt",
        "extended_context",
        "derivation",
    )
    independent = {
        "format_version": FORMAT_VERSION,
        "instructions": "Annotate independently; do not inspect proposals or review logs.",
        "candidates": [{key: item[key] for key in fields} for item in packet["candidates"]],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(yaml.safe_dump(independent, sort_keys=False), encoding="utf-8")
    return output


def append_review(path: Path, review: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(review, sort_keys=True) + "\n")


def load_reviews(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[math.ceil(percentile * len(ordered)) - 1]


def review_metrics(packet_path: Path, reviews_path: Path) -> dict[str, Any]:
    packet = yaml.safe_load(packet_path.read_text(encoding="utf-8"))
    reviews = load_reviews(reviews_path)
    candidates = packet.get("candidates")
    eligible_count = (
        sum(
            item["proposal"]["classification"] in {"governing-decision", "governing-spec"}
            for item in candidates
        )
        if isinstance(candidates, list)
        else packet["candidate_count"]
    )
    counts = {action: 0 for action in REVIEW_ACTIONS}
    field_edits = {field: 0 for field in FIELDS}
    times = []
    meaningful_authority = obvious_scope = knowable_validity = obvious_supersession = 0
    for review in reviews:
        counts[review["action"]] += 1
        times.append(review["review_seconds"])
        for field in review["changed_fields"]:
            if field in field_edits:
                field_edits[field] += 1
        final = review.get("final_annotation") or {}
        meaningful_authority += bool(final.get("authority"))
        obvious_scope += bool(final.get("scope") and "scope" not in review["changed_fields"])
        knowable_validity += bool(final.get("valid_from"))
        obvious_supersession += bool(final.get("supersedes"))
    total = len(reviews)

    def ratio(count: int) -> float:
        return round(100 * count / total, 1) if total else 0.0

    return {
        "evidence_candidate_count": packet["candidate_count"],
        "candidate_count": eligible_count,
        "reviewed_count": total,
        "action_percent": {key: ratio(value) for key, value in sorted(counts.items())},
        "review_seconds": {
            "median": round(median(times), 2) if times else 0,
            "p75": round(_percentile(times, 0.75), 2),
            "p90": round(_percentile(times, 0.90), 2),
        },
        "per_field_edit_percent": {key: ratio(value) for key, value in field_edits.items()},
        "meaningful_authority_percent": ratio(meaningful_authority),
        "obvious_scope_percent": ratio(obvious_scope),
        "knowable_validity_percent": ratio(knowable_validity),
        "obvious_supersession_percent": ratio(obvious_supersession),
        "complete": total == eligible_count,
    }

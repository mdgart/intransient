"""StateBench: authoritative-state evaluation against two simpler baselines.

The comparison isolates one variable. Every system receives the same corpus,
the same question text, the same `as_of`, and the same lexical scoring function
used everywhere else in this repository. They differ only in what they do with
the records they retrieve.

Nothing here calls a provider. The evaluation is fully offline and deterministic.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from .capture import CaptureMetadata
from .knowledge_state import CURRENT, INSUFFICIENT, KnowledgeStateResolver, StateRequest
from .mvp import (
    WorkspaceError,
    _knowledge_files,
    _parse_markdown,
    _source_by_id,
    ingest_bytes,
    initialize,
    propose,
    review_accept,
    review_reject,
    write_authority_policy,
)
from .navigation import MemoryNavigationService, _score
from .navigation_eval import _proposal_node, _SyntheticProvider

STATEBENCH_FORMAT_VERSION = 1
SYSTEMS = ("memory_retrieval", "decision_graph", "state_resolver", "state_resolver_no_scope_hint")

#: Metrics a baseline could in principle satisfy without new semantics.
SUBSTANTIVE_METRICS = (
    "governing_state_correct",
    "historical_correct",
    "provenance_correct",
    "trusted_insufficiency",
    "stale_state_leakage",
)
#: Metrics no baseline can express; zero here is structural, not empirical.
STRUCTURAL_METRICS = ("authority_correct", "scope_correct", "contested_correct")


# --------------------------------------------------------------------------- corpus


def load_statebench(corpus_path: Path, truth_path: Path) -> dict[str, Any]:
    corpus = _load(corpus_path, "StateBench corpus")
    truth = _load(truth_path, "StateBench ground truth")
    for section, value in (("corpus", corpus), ("ground truth", truth)):
        if value.get("format_version") != STATEBENCH_FORMAT_VERSION:
            raise WorkspaceError(f"unsupported StateBench {section} version")
    cases = truth.get("cases")
    if not isinstance(cases, list) or not cases:
        raise WorkspaceError("StateBench ground truth requires a non-empty cases list")
    identifiers = {case["id"] for case in cases}
    if len(identifiers) != len(cases):
        raise WorkspaceError("StateBench case identifiers must be unique")
    for case in cases:
        if not {"id", "category", "question", "expected"}.issubset(case):
            raise WorkspaceError(f"StateBench case {case.get('id')} is missing required fields")
    return {"corpus": corpus, "cases": cases, "evaluation_now": corpus["evaluation_now"]}


def _load(path: Path, label: str) -> dict[str, Any]:
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise WorkspaceError(f"invalid {label} {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise WorkspaceError(f"invalid {label} {path}: mapping required")
    return value


def _clock_for(value: str):
    instant = datetime.fromisoformat(value)
    return lambda: instant


def build_statebench_workspace(corpus: dict[str, Any], root: Path) -> Path:
    """Build the sanitized fixture through the normal ingest/propose/review path."""
    definition = corpus["workspace"]
    initialize(root, definition["name"], _clock_for(corpus["evaluation_now"]))
    write_authority_policy(root, corpus["authorities"], _clock_for(corpus["evaluation_now"]))
    for source in definition.get("sources", []):
        clock = _clock_for(source["occurred_at"])
        ingest_bytes(
            root,
            source["content"].encode("utf-8"),
            source.get("original_name", f"{source['id']}.md"),
            clock=clock,
            metadata=CaptureMetadata(
                source_system="synthetic-evaluation",
                capture_mode="file-import",
                title=source["title"],
                occurred_at=source["occurred_at"],
            ),
            capture_id=source["id"],
        )
    for item in definition.get("confirmed_knowledge", []):
        clock = _clock_for(item["confirmed_at"])
        run = propose(
            root,
            item["source_id"],
            "offline-synthetic-fixture",
            "distillation-v2",
            _SyntheticProvider(item["source_id"], _proposal_node(item)),
            clock,
        )
        review_accept(
            root,
            run["run_id"],
            item["id"],
            supports=item.get("supports"),
            governance=item.get("governance"),
            clock=clock,
        )
    for item in definition.get("rejected_knowledge", []):
        clock = _clock_for(item["confirmed_at"])
        run = propose(
            root,
            item["source_id"],
            "offline-synthetic-fixture",
            "distillation-v2",
            _SyntheticProvider(item["source_id"], _proposal_node(item)),
            clock,
        )
        review_reject(root, run["run_id"], item["id"], "Synthetic rejection fixture", clock)
    for item in definition.get("pending_proposals", []):
        clock = _clock_for(item["confirmed_at"])
        propose(
            root,
            item["source_id"],
            "offline-synthetic-fixture",
            "distillation-v2",
            _SyntheticProvider(item["source_id"], _proposal_node(item)),
            clock,
        )
    return root


# --------------------------------------------------------------------------- systems


def _answer(
    resolution: str,
    governing_claim: str | None = None,
    *,
    contested: list[str] | None = None,
    authority: str | None = None,
    scope: str | None = None,
    provenance: list[str] | None = None,
    supporting: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "resolution": resolution,
        "governing_claim": governing_claim,
        "contested_claims": sorted(contested or []),
        "authority": authority,
        "scope": scope,
        "provenance": sorted(provenance or []),
        "supporting": sorted(supporting or []),
        "presented_ids": [governing_claim] if resolution == CURRENT and governing_claim else [],
    }


class _Corpus:
    """Shared retrieval surface; every system reads exactly these records."""

    def __init__(self, root: Path) -> None:
        self.knowledge: list[dict[str, Any]] = []
        for path in _knowledge_files(root):
            metadata, _ = _parse_markdown(path)
            self.knowledge.append(
                {
                    "id": metadata["id"],
                    "type": metadata["type"],
                    "statement": metadata["statement"],
                    "text": " ".join(
                        [metadata["statement"]]
                        + [str(item.get("text", "")) for item in metadata.get("evidence", [])]
                    ),
                    "at": metadata["confirmed_at"],
                    "source_ids": list(metadata.get("source_ids", [])),
                    "relationships": [dict(item) for item in metadata.get("relationships", [])],
                }
            )
        self.sources: list[dict[str, Any]] = []
        for item in sorted((root / "sources/discussions").glob("*.md")):
            metadata, _ = _parse_markdown(item)
            _, _, transcript = _source_by_id(root, metadata["id"])
            self.sources.append(
                {
                    "id": metadata["id"],
                    "text": transcript,
                    "at": metadata.get("occurred_at") or metadata["captured_at"],
                    "source_ids": [metadata["id"]],
                }
            )


def _within(record: dict[str, Any], as_of: datetime) -> bool:
    return datetime.fromisoformat(record["at"]) <= as_of


def memory_retrieval_baseline(
    corpus: _Corpus, case: dict[str, Any], as_of: datetime
) -> dict[str, Any]:
    """Baseline A: relevance first, recency as the tie-break, over everything retained."""
    ranked: list[tuple[int, str, dict[str, Any]]] = []
    for record in corpus.knowledge + corpus.sources:
        if not _within(record, as_of):
            continue
        score = _score(case["question"], record["text"])
        if score:
            ranked.append((score, record["at"], record))
    if not ranked:
        return _answer(INSUFFICIENT)
    top = max(ranked, key=lambda item: (item[0], item[1], item[2]["id"]))[2]
    return _answer(CURRENT, top["id"], provenance=top["source_ids"], supporting=[top["id"]])


def decision_graph_baseline(
    corpus: _Corpus, case: dict[str, Any], as_of: datetime
) -> dict[str, Any]:
    """Baseline B: confirmed knowledge, supersession chains, provenance, `confirmed_at` as-of."""
    visible = [record for record in corpus.knowledge if _within(record, as_of)]
    visible_ids = {record["id"] for record in visible}
    replaced = {
        relationship["target"]
        for record in visible
        for relationship in record["relationships"]
        if relationship["type"] == "supersedes" and relationship["target"] in visible_ids
    }
    heads = [record for record in visible if record["id"] not in replaced]
    ranked = [
        (_score(case["question"], record["text"]), record["at"], record)
        for record in heads
        if _score(case["question"], record["text"])
    ]
    if not ranked:
        return _answer(INSUFFICIENT)
    top = max(ranked, key=lambda item: (item[0], item[1], item[2]["id"]))[2]
    answer = _answer(CURRENT, top["id"], provenance=top["source_ids"], supporting=[top["id"]])
    answer["supersedes"] = sorted(
        relationship["target"]
        for relationship in top["relationships"]
        if relationship["type"] == "supersedes"
    )
    return answer


def state_resolver_system(
    resolver: KnowledgeStateResolver, case: dict[str, Any], *, use_scope_hint: bool
) -> dict[str, Any]:
    """Candidate: the full authority / scope / validity / contest resolution."""
    bundle = resolver.resolve(
        StateRequest(
            case["question"],
            scope=case.get("request_scope") if use_scope_hint else None,
            as_of=case.get("as_of"),
        )
    )
    governing = bundle.governing_claim
    return {
        "resolution": bundle.resolution,
        "governing_claim": None if governing is None else governing["resource_id"],
        "contested_claims": sorted(item["resource_id"] for item in bundle.contested_claims),
        "authority": None if bundle.authority is None else bundle.authority["source"],
        "scope": None if governing is None else governing["scope"],
        "provenance": sorted(governing["source_ids"]) if governing else [],
        "supporting": sorted(bundle.supporting_evidence),
        "presented_ids": [governing["resource_id"]]
        if bundle.resolution == CURRENT and governing
        else [],
        "supersedes": sorted(bundle.supersedes),
        "reason": bundle.reason,
        "excluded": [item["resource_id"] for item in bundle.excluded],
    }


# --------------------------------------------------------------------------- scoring


def score_case(case: dict[str, Any], answer: dict[str, Any]) -> dict[str, Any]:
    expected = case["expected"]
    historical = bool(case.get("as_of"))
    resolution_match = answer["resolution"] == expected["resolution"]
    claim_match = answer["governing_claim"] == expected.get("governing_claim")
    contested_match = sorted(expected.get("contested_claims") or []) == answer["contested_claims"]
    governing_correct = resolution_match and claim_match and contested_match
    leaked = sorted(set(answer["presented_ids"]) & set(expected.get("must_not_govern") or []))
    result: dict[str, Any] = {
        "governing_state_correct": governing_correct,
        "historical_correct": governing_correct if historical else None,
        "provenance_correct": (
            sorted(expected["provenance"]) == answer["provenance"]
            if expected.get("provenance")
            else None
        ),
        "authority_correct": (
            expected["authority"] == answer["authority"] if expected.get("authority") else None
        ),
        "scope_correct": (expected["scope"] == answer["scope"] if expected.get("scope") else None),
        "trusted_insufficiency": (
            resolution_match if expected["resolution"] == INSUFFICIENT else None
        ),
        "contested_correct": (
            resolution_match and contested_match if expected["resolution"] == "contested" else None
        ),
        "stale_state_leakage": bool(leaked),
        "leaked_ids": leaked,
    }
    if expected.get("supporting"):
        result["supporting_covered"] = set(expected["supporting"]).issubset(answer["supporting"])
    else:
        result["supporting_covered"] = None
    if expected.get("supersedes"):
        result["supersedes_covered"] = set(expected["supersedes"]).issubset(
            set(answer.get("supersedes") or [])
        )
    else:
        result["supersedes_covered"] = None
    return result


def _rate(rows: list[dict[str, Any]], metric: str) -> dict[str, Any]:
    applicable = [row[metric] for row in rows if row[metric] is not None]
    if not applicable:
        return {"passed": 0, "applicable": 0, "rate": None}
    passed = sum(1 for value in applicable if value)
    return {
        "passed": passed,
        "applicable": len(applicable),
        "rate": round(passed / len(applicable), 4),
    }


def run_statebench(corpus_path: Path, truth_path: Path, workspace_root: Path) -> dict[str, Any]:
    loaded = load_statebench(corpus_path, truth_path)
    build_statebench_workspace(loaded["corpus"], workspace_root)
    now = datetime.fromisoformat(loaded["evaluation_now"])
    shared = _Corpus(workspace_root)
    service = MemoryNavigationService(workspace_root)
    resolver = KnowledgeStateResolver(service, default_now=now)

    cases: list[dict[str, Any]] = []
    for case in loaded["cases"]:
        as_of = datetime.fromisoformat(case["as_of"]) if case.get("as_of") else now
        answers = {
            "memory_retrieval": memory_retrieval_baseline(shared, case, as_of),
            "decision_graph": decision_graph_baseline(shared, case, as_of),
            "state_resolver": state_resolver_system(resolver, case, use_scope_hint=True),
            "state_resolver_no_scope_hint": state_resolver_system(
                resolver, case, use_scope_hint=False
            ),
        }
        cases.append(
            {
                "id": case["id"],
                "category": case["category"],
                "question": case["question"],
                "as_of": case.get("as_of"),
                "request_scope": case.get("request_scope"),
                "expected": case["expected"],
                "answers": answers,
                "scores": {name: score_case(case, answer) for name, answer in answers.items()},
            }
        )

    metrics = {
        system: {
            metric: _rate([case["scores"][system] for case in cases], metric)
            for metric in SUBSTANTIVE_METRICS[:-1] + STRUCTURAL_METRICS
        }
        for system in SYSTEMS
    }
    for system in SYSTEMS:
        leaks = [case["id"] for case in cases if case["scores"][system]["stale_state_leakage"]]
        metrics[system]["stale_state_leakage"] = {
            "leaked": len(leaks),
            "applicable": len(cases),
            "rate": round(len(leaks) / len(cases), 4),
            "case_ids": leaks,
        }
        metrics[system]["supporting_covered"] = _rate(
            [case["scores"][system] for case in cases], "supporting_covered"
        )
    categories = {
        system: {
            category: _rate(
                [case["scores"][system] for case in cases if case["category"] == category],
                "governing_state_correct",
            )
            for category in sorted({case["category"] for case in cases})
        }
        for system in SYSTEMS
    }
    return {
        "format_version": STATEBENCH_FORMAT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(),
        "evaluation_now": loaded["evaluation_now"],
        "case_count": len(cases),
        "provider_calls": 0,
        "systems": list(SYSTEMS),
        "metrics": metrics,
        "categories": categories,
        "cases": cases,
    }


# --------------------------------------------------------------------------- report


def _percent(value: dict[str, Any]) -> str:
    if value.get("rate") is None:
        return "n/a"
    if "leaked" in value:
        return f"{value['leaked']}/{value['applicable']} ({value['rate'] * 100:.0f}%)"
    return f"{value['passed']}/{value['applicable']} ({value['rate'] * 100:.0f}%)"


def render_statebench_report(report: dict[str, Any]) -> str:
    lines = [
        "# StateBench results",
        "",
        f"Cases: {report['case_count']}. Provider calls: {report['provider_calls']}.",
        f"Evaluation instant: `{report['evaluation_now']}`.",
        "",
        "## Metrics",
        "",
        "| Metric | " + " | ".join(report["systems"]) + " |",
        "| --- |" + " --- |" * len(report["systems"]),
    ]
    order = list(SUBSTANTIVE_METRICS) + list(STRUCTURAL_METRICS) + ["supporting_covered"]
    for metric in order:
        cells = [_percent(report["metrics"][system][metric]) for system in report["systems"]]
        lines.append(f"| {metric} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "## Governing-state correctness by category",
        "",
        "| Category | " + " | ".join(report["systems"]) + " |",
        "| --- |" + " --- |" * len(report["systems"]),
    ]
    for category in sorted(report["categories"][report["systems"][0]]):
        cells = [_percent(report["categories"][system][category]) for system in report["systems"]]
        lines.append(f"| {category} | " + " | ".join(cells) + " |")
    lines += ["", "## Failing cases", ""]
    for system in report["systems"]:
        failures = [
            case["id"]
            for case in report["cases"]
            if not case["scores"][system]["governing_state_correct"]
        ]
        lines.append(
            f"- **{system}**: {len(failures)} failed"
            + (f" — {', '.join(failures)}" if failures else "")
        )
    return "\n".join(lines) + "\n"


def write_statebench_reports(report: dict[str, Any], output_dir: Path) -> dict[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "statebench-report.json"
    markdown_path = output_dir / "statebench-report.md"
    json_path.write_text(
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    markdown_path.write_text(render_statebench_report(report), encoding="utf-8")
    return {"json": str(json_path), "markdown": str(markdown_path)}

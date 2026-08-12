from __future__ import annotations

import json
from pathlib import Path

import pytest

from intransient_distill.evidence_resolver import (
    EVIDENCE_BUNDLE_FORMAT_VERSION,
    EvidenceResolver,
    GenericContextExporter,
    KnowledgeRequest,
    ReferenceEvidenceConsumer,
    validate_candidate_decision,
)
from intransient_distill.navigation import MemoryNavigationService, NavigationLimits
from intransient_distill.navigation_eval import build_workspace, load_corpus
from intransient_distill.product_cli import main

CORPUS = Path(__file__).parents[1] / "eval/navigation/corpus.yaml"


@pytest.fixture
def resolver_workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    build_workspace(load_corpus(CORPUS), root)
    return root


def resolver(root: Path) -> EvidenceResolver:
    return EvidenceResolver(MemoryNavigationService(root, limits=NavigationLimits(max_results=20)))


def test_exact_known_resource_is_complete_without_model_and_serializes_deterministically(
    resolver_workspace: Path,
) -> None:
    result = resolver(resolver_workspace).resolve(
        KnowledgeRequest(
            "Who owns the September release?",
            starting_resource_ids=("decision-release-owner",),
        )
    )

    assert result.bundle.format_version == EVIDENCE_BUNDLE_FORMAT_VERSION
    assert result.bundle.status == "complete"
    assert result.bundle.resolution["model_assistance_used"] is False
    assert result.provider_calls == 0
    assert {item["id"] for item in result.bundle.evidence} == {
        "decision-release-owner",
        "discussion-management-review",
    }
    assert result.bundle.to_json() == result.bundle.to_json()
    assert "diagnostics" not in result.bundle.to_dict()

    schema = json.loads(
        (Path(__file__).parents[1] / "docs/schemas/evidence-bundle-v1.schema.json").read_text(
            encoding="utf-8"
        )
    )
    assert schema["properties"]["format_version"]["const"] == 1
    assert set(schema["required"]) == set(result.bundle.to_dict())


def test_current_and_historical_evidence_remain_structurally_distinct(
    resolver_workspace: Path,
) -> None:
    result = resolver(resolver_workspace).resolve(
        KnowledgeRequest(
            "What is the current canonical knowledge store?",
            starting_resource_ids=("decision-postgres-canonical",),
            temporal_requirement="current",
        )
    )
    evidence = {item["id"]: item for item in result.bundle.evidence}

    assert result.bundle.status == "complete"
    assert evidence["decision-postgres-canonical"]["temporal_status"] == "current"
    assert evidence["decision-markdown-canonical"]["temporal_status"] == "superseded"
    assert {
        "type": "supersedes",
        "source": "decision-postgres-canonical",
        "target": "decision-markdown-canonical",
    } in result.bundle.relationship_paths


def test_lens_multi_requirement_resolution_includes_relationship_paths(
    resolver_workspace: Path,
) -> None:
    result = resolver(resolver_workspace).resolve(
        KnowledgeRequest(
            "Why did Alpha adopt a queue and what later event validated it?",
            requirements=(
                "queue isolates downstream overload",
                "queue backpressure kept billing responsive",
            ),
            lens_id="lens-reliability",
        )
    )

    assert result.bundle.status == "complete"
    assert {"decision-alpha-queue", "discussion-alpha-overload-validation"}.issubset(
        {item["id"] for item in result.bundle.evidence}
    )
    assert any(path["type"] == "lens_member" for path in result.bundle.relationship_paths)
    assert any(path["type"] == "derived_from" for path in result.bundle.relationship_paths)


def test_partial_and_insufficient_are_not_resolver_errors(resolver_workspace: Path) -> None:
    partial = resolver(resolver_workspace).resolve(
        KnowledgeRequest(
            "Resolve storage and backup ownership requirements.",
            requirements=(
                "PostgreSQL current canonical knowledge store",
                "archived backup encryption key owner",
            ),
            starting_resource_ids=("decision-postgres-canonical",),
        )
    )
    insufficient = resolver(resolver_workspace).resolve(
        "Which confirmed policy defines data residency in Brazil?"
    )

    assert partial.bundle.status == "partial"
    assert partial.bundle.unresolved_requirement_ids == ("requirement-002",)
    assert partial.bundle.evidence
    assert insufficient.bundle.status == "insufficient"
    assert insufficient.bundle.unresolved_requirement_ids == ("requirement-001",)
    assert not insufficient.diagnostics


def test_unoffered_candidate_fails_closed_as_resolver_error(resolver_workspace: Path) -> None:
    class InvalidSelector:
        name = "invalid-demo-selector"
        model = None

        def select_candidates(self, request, *, schema):
            del request, schema
            return {
                "decision": "selected",
                "candidate_ids": ["invented-resource"],
                "supported_requirement_ids": ["requirement-001"],
            }

    result = EvidenceResolver(
        MemoryNavigationService(resolver_workspace, limits=NavigationLimits(max_results=20)),
        InvalidSelector(),
    ).resolve("Who owns the September release?")

    assert result.bundle.status == "resolver-error"
    assert result.bundle.status != "insufficient"
    assert result.provider_calls == 2
    assert result.diagnostics[-1]["code"] == "invalid-decision-recovery-exhausted"


def test_bounded_selector_can_explicitly_choose_no_supported_candidate() -> None:
    decision = validate_candidate_decision(
        {
            "decision": "no-supported-candidate",
            "candidate_ids": [],
            "supported_requirement_ids": [],
        },
        offered_ids={"decision-release-owner"},
        requirement_ids={"requirement-001"},
    )
    assert decision["decision"] == "no-supported-candidate"


def test_two_consumers_use_the_identical_bundle_without_resolver_dependency(
    resolver_workspace: Path,
) -> None:
    bundle = (
        resolver(resolver_workspace)
        .resolve(
            KnowledgeRequest(
                "Who owns the September release?",
                starting_resource_ids=("decision-release-owner",),
            )
        )
        .bundle
    )

    assert ReferenceEvidenceConsumer().render(bundle) == "Priya owns the September release."
    assert GenericContextExporter().export(bundle) == bundle.to_json()


def test_cli_human_and_json_outputs_keep_diagnostics_outside_bundle(
    resolver_workspace: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    arguments = [
        "memory",
        "resolve",
        "--request",
        "Who owns the September release?",
        "--start",
        "decision-release-owner",
        "--workspace",
        str(resolver_workspace),
    ]
    assert main([*arguments, "--format", "human"]) == 0
    human = capsys.readouterr().out
    assert "Resolution status: complete" in human
    assert "--- Non-authoritative operations and diagnostics ---" in human

    assert main([*arguments, "--format", "json"]) == 0
    bundle = json.loads(capsys.readouterr().out)
    assert bundle["format_version"] == 1
    assert bundle["status"] == "complete"
    assert "diagnostics" not in bundle

"""Focused tests for authoritative knowledge state resolution and StateBench."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from intransient_distill.knowledge_state import (
    RESOLVED_STATE_FORMAT_VERSION,
    KnowledgeStateResolver,
    StateRequest,
)
from intransient_distill.mvp import (
    WorkspaceError,
    normalize_scope,
    rebuild_index,
    scope_covers,
    validate_governance,
)
from intransient_distill.navigation import MemoryNavigationService
from intransient_distill.product_cli import main
from intransient_distill.statebench import (
    SYSTEMS,
    build_statebench_workspace,
    load_statebench,
    run_statebench,
)

CORPUS = Path(__file__).parents[1] / "eval/statebench/corpus.yaml"
GROUND_TRUTH = Path(__file__).parents[1] / "eval/statebench/ground-truth.yaml"
NOW = datetime(2026, 8, 20, tzinfo=UTC)


@pytest.fixture(scope="module")
def statebench_workspace(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("statebench") / "workspace"
    build_statebench_workspace(load_statebench(CORPUS, GROUND_TRUTH)["corpus"], root)
    return root


@pytest.fixture(scope="module")
def state_resolver(statebench_workspace: Path) -> KnowledgeStateResolver:
    return KnowledgeStateResolver(MemoryNavigationService(statebench_workspace), default_now=NOW)


def resolve(resolver: KnowledgeStateResolver, question: str, **kwargs: object) -> object:
    return resolver.resolve(StateRequest(question, **kwargs))  # type: ignore[arg-type]


def excluded_for(bundle: object, resource_id: str) -> str | None:
    for item in bundle.excluded:  # type: ignore[attr-defined]
        if item["resource_id"] == resource_id:
            return item["reason"]
    return None


# ------------------------------------------------------------------ governance model


def test_governance_requires_topic_scope_authority_and_valid_from() -> None:
    with pytest.raises(WorkspaceError, match="governance requires"):
        validate_governance({"scope": "payments", "authority": "architecture-team"}, "node")
    with pytest.raises(WorkspaceError, match="governance requires valid_from"):
        validate_governance(
            {"topic": "database-engine", "scope": "payments", "authority": "team"}, "node"
        )


def test_governance_rejects_unknown_fields_and_naive_timestamps() -> None:
    with pytest.raises(WorkspaceError, match="unknown governance fields"):
        validate_governance({"topic": "t", "scope": "s", "authority": "a", "rank": 5}, "node")
    with pytest.raises(WorkspaceError, match="must include a UTC offset"):
        validate_governance(
            {"topic": "t", "scope": "s", "authority": "a", "valid_from": "2026-01-01T00:00:00"},
            "node",
        )


def test_scope_inheritance_is_one_directional_by_design() -> None:
    assert scope_covers("payments", "payments/eu")
    assert not scope_covers("payments/eu", "payments")
    assert scope_covers("/", "payments/eu")
    assert not scope_covers("payments", "analytics")
    assert normalize_scope("/payments/eu/") == "payments/eu"


def test_malformed_governance_in_canonical_file_fails_index_rebuild(
    statebench_workspace: Path, tmp_path: Path
) -> None:
    import shutil

    root = tmp_path / "corrupt"
    shutil.copytree(statebench_workspace, root)
    path = root / "knowledge/decision/decision-payments-dynamodb.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "  authority: architecture-team", "  authority: architecture team"
        ),
        encoding="utf-8",
    )
    with pytest.raises(WorkspaceError, match="malformed canonical file"):
        rebuild_index(root)


# ------------------------------------------------------------------------ resolution


def test_authority_precedence_prefers_the_higher_ranked_authority(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver,
        "Which database engine is required?",
        scope="payments",
        topic="database-engine",
    )
    assert bundle.resolution == "current"
    assert bundle.governing_claim["resource_id"] == "decision-payments-dynamodb"
    assert bundle.authority["source"] == "architecture-team"
    assert excluded_for(bundle, "decision-payments-mysql-note") == "lower-authority"


def test_equal_authority_conflict_is_contested_rather_than_guessed(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver,
        "Which deployment strategy governs production releases?",
        scope="platform",
        as_of="2026-04-15T00:00:00+00:00",
    )
    assert bundle.resolution == "contested"
    assert bundle.governing_claim is None
    assert [item["resource_id"] for item in bundle.contested_claims] == [
        "decision-deploy-blue-green",
        "decision-deploy-canary",
    ]


def test_equal_authority_agreement_is_not_reported_as_contested(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver,
        "Which analytics database governs?",
        scope="analytics",
        as_of="2026-02-13T00:00:00+00:00",
    )
    assert bundle.resolution == "current"
    assert bundle.governing_claim["resource_id"] == "decision-analytics-clickhouse"


def test_scope_isolation_keeps_another_area_out_of_the_answer(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver,
        "Which database engine is required?",
        scope="analytics",
        topic="database-engine",
    )
    assert bundle.resolution == "contested"
    assert {item["resource_id"] for item in bundle.contested_claims} == {
        "decision-analytics-clickhouse",
        "decision-analytics-snowflake",
    }
    assert excluded_for(bundle, "decision-payments-dynamodb") == "out-of-scope"


def test_scope_exception_overrides_only_inside_its_own_subtree(
    state_resolver: KnowledgeStateResolver,
) -> None:
    eu = resolve(
        state_resolver, "Which database governs payments in the EU region?", scope="payments/eu"
    )
    assert eu.governing_claim["resource_id"] == "decision-payments-eu-cloudsql"
    assert excluded_for(eu, "decision-payments-dynamodb") == "overridden-by-scope-exception"

    us = resolve(
        state_resolver, "Which database governs payments in the US region?", scope="payments/us"
    )
    assert us.governing_claim["resource_id"] == "decision-payments-dynamodb"
    assert excluded_for(us, "decision-payments-eu-cloudsql") == "out-of-scope"

    general = resolve(
        state_resolver, "Which database governs the payments service?", scope="payments"
    )
    assert general.governing_claim["resource_id"] == "decision-payments-dynamodb"
    assert excluded_for(general, "decision-payments-eu-cloudsql") == "narrower-scope-exception"


def test_scope_inheritance_applies_an_ancestor_rule_to_a_descendant(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver,
        "Which deployment strategy governs releases of the platform export service?",
        scope="platform/export",
    )
    assert bundle.governing_claim["resource_id"] == "decision-deploy-canary-ratified"
    assert bundle.governing_claim["scope"] == "platform"


def test_supersession_ends_the_earlier_claim_and_is_reported(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(state_resolver, "Which public API version is supported?", scope="public-api")
    assert bundle.governing_claim["resource_id"] == "decision-api-v3"
    assert bundle.supersedes == ("decision-api-v2",)
    assert excluded_for(bundle, "decision-api-v2") == "superseded"
    assert excluded_for(bundle, "decision-api-v1") == "superseded"


def test_historical_as_of_returns_the_claim_that_governed_then(
    state_resolver: KnowledgeStateResolver,
) -> None:
    for as_of, expected in (
        ("2026-02-01T00:00:00+00:00", "decision-api-v1"),
        ("2026-04-01T00:00:00+00:00", "decision-api-v2"),
        ("2026-08-01T00:00:00+00:00", "decision-api-v3"),
    ):
        bundle = resolve(
            state_resolver,
            "Which public API version is supported?",
            scope="public-api",
            as_of=as_of,
        )
        assert bundle.resolution == "current"
        assert bundle.governing_claim["resource_id"] == expected


def test_stale_high_relevance_document_is_excluded_not_ranked(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver,
        "Which database governed the payments service?",
        scope="payments",
        as_of="2026-03-15T00:00:00+00:00",
    )
    assert bundle.governing_claim["resource_id"] == "decision-payments-postgres"
    assert excluded_for(bundle, "spec-payments-architecture-doc") == "unauthorized-authority"
    assert "spec-payments-architecture-doc" in bundle.non_governing_ids


def test_expired_claim_without_successor_resolves_as_superseded(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver, "Which rate limit governs the public API today?", scope="public-api"
    )
    assert bundle.resolution == "superseded"
    assert bundle.governing_claim["resource_id"] == "spec-api-rate-limit"
    assert bundle.validity["effective_until"] == "2026-05-01T00:00:00+00:00"
    assert bundle.excluded_as_stale == ("spec-api-rate-limit",)


def test_expired_scope_exception_falls_back_to_the_general_rule(
    state_resolver: KnowledgeStateResolver,
) -> None:
    during = resolve(
        state_resolver,
        "Which onboarding requirement applies to pilot cohort accounts?",
        scope="product/pilot",
        as_of="2026-04-01T00:00:00+00:00",
    )
    assert during.governing_claim["resource_id"] == "spec-onboarding-pilot-two-steps"
    after = resolve(
        state_resolver,
        "Which onboarding requirement applies to pilot cohort accounts?",
        scope="product/pilot",
    )
    assert after.governing_claim["resource_id"] == "spec-onboarding-three-steps"
    assert excluded_for(after, "spec-onboarding-pilot-two-steps") == "expired"


def test_contradicting_evidence_is_derived_without_a_contradicts_relationship(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver, "Which database governs the payments service?", scope="payments"
    )
    assert "spec-payments-architecture-doc" in bundle.contradicting_evidence
    assert "decision-payments-postgres" in bundle.contradicting_evidence
    assert "decision-payments-retry" not in bundle.contradicting_evidence


def test_insufficient_authority_refuses_rather_than_answering(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver,
        "Which secret storage mechanism is required?",
        scope="security",
        as_of="2026-03-01T00:00:00+00:00",
    )
    assert bundle.resolution == "insufficient"
    assert bundle.reason == "only-unauthorized-claims"
    assert bundle.governing_claim is None
    assert excluded_for(bundle, "decision-secrets-env-vars") == "unauthorized-authority"


def test_insufficient_evidence_for_an_area_with_no_governed_claim(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver, "Which database governs the notifications service?", scope="notifications"
    )
    assert bundle.resolution == "insufficient"
    assert bundle.governing_claim is None


def test_no_claim_yet_is_distinct_from_no_governable_claim(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver,
        "Which database governs the payments service?",
        scope="payments",
        as_of="2026-01-04T00:00:00+00:00",
    )
    assert bundle.resolution == "insufficient"
    assert bundle.reason == "no-claim-yet"


def test_ambiguous_topic_is_surfaced_instead_of_silently_choosing(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver,
        "Which payments database decision governed when the settlement migration"
        " script was written?",
        scope="payments",
    )
    assert bundle.resolution == "insufficient"
    assert bundle.reason == "ambiguous-topic"
    assert bundle.diagnostics[0]["code"] == "ambiguous-topic"


def test_artifact_state_lineage_separates_creation_state_from_current_state(
    state_resolver: KnowledgeStateResolver,
) -> None:
    creation = resolve(
        state_resolver,
        "Which database engine is required?",
        scope="payments",
        topic="database-engine",
        as_of="2026-02-20T00:00:00+00:00",
    )
    current = resolve(
        state_resolver,
        "Which database engine is required?",
        scope="payments",
        topic="database-engine",
    )
    assert creation.governing_claim["resource_id"] == "decision-payments-postgres"
    assert current.governing_claim["resource_id"] == "decision-payments-dynamodb"
    assert creation.governing_claim["statement"] != current.governing_claim["statement"]


def test_provenance_and_supporting_evidence_are_preserved(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver, "Which database governs the payments service?", scope="payments"
    )
    assert bundle.governing_claim["source_ids"] == ["discussion-payments-architecture-revision"]
    assert "finding-payments-scaling" in bundle.supporting_evidence
    assert "discussion-payments-architecture-revision" in bundle.supporting_evidence
    assert bundle.authority["approved_by"] == "human"
    assert bundle.evidence_bundle["format_version"] == 1
    assert any(
        item["id"] == "decision-payments-dynamodb" for item in bundle.evidence_bundle["evidence"]
    )


def test_resolution_is_deterministic_and_serializable(
    state_resolver: KnowledgeStateResolver,
) -> None:
    request = StateRequest("Which database governs the payments service?", scope="payments")
    first = state_resolver.resolve(request)
    second = state_resolver.resolve(request)
    assert first.to_json() == second.to_json()
    assert json.loads(first.to_json())["format_version"] == RESOLVED_STATE_FORMAT_VERSION


def test_no_provider_call_is_required_to_resolve_state(
    state_resolver: KnowledgeStateResolver,
) -> None:
    bundle = resolve(
        state_resolver, "Which database governs the payments service?", scope="payments"
    )
    assert bundle.evidence_bundle["resolution"]["model_assistance_used"] is False


def test_state_resolve_cli_reports_the_governing_claim(
    statebench_workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "state",
            "resolve",
            "Which database governs the payments service?",
            "--scope",
            "payments",
            "--format",
            "json",
            "--workspace",
            str(statebench_workspace),
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["resolution"] == "current"
    assert payload["governing_claim"]["resource_id"] == "decision-payments-dynamodb"


# ------------------------------------------------------------------------- StateBench


@pytest.fixture(scope="module")
def statebench_report(tmp_path_factory: pytest.TempPathFactory) -> dict:
    root = tmp_path_factory.mktemp("statebench-run") / "workspace"
    return run_statebench(CORPUS, GROUND_TRUTH, root)


def test_statebench_covers_the_required_categories_and_size(statebench_report: dict) -> None:
    assert statebench_report["case_count"] >= 40
    categories = {case["category"] for case in statebench_report["cases"]}
    assert categories >= {
        "current-state",
        "historical-as-of",
        "supersession",
        "conflicting-confirmed-claims",
        "authority-conflict",
        "scope-conflict",
        "stale-high-relevance-document",
        "new-low-authority-proposal",
        "missing-approval",
        "insufficient-evidence",
        "artifact-created-under-old-state",
        "cross-source-resolution",
        "multi-step-state-change",
    }
    assert statebench_report["provider_calls"] == 0


def test_statebench_ground_truth_labels_every_resolution_state() -> None:
    loaded = load_statebench(CORPUS, GROUND_TRUTH)
    labelled = {case["expected"]["resolution"] for case in loaded["cases"]}
    assert labelled == {"current", "contested", "superseded", "insufficient"}


def test_state_resolver_beats_both_baselines_on_substantive_metrics(
    statebench_report: dict,
) -> None:
    metrics = statebench_report["metrics"]
    candidate = metrics["state_resolver"]
    for baseline in ("memory_retrieval", "decision_graph"):
        assert candidate["governing_state_correct"]["rate"] > (
            metrics[baseline]["governing_state_correct"]["rate"] + 0.3
        )
        assert (
            candidate["stale_state_leakage"]["rate"]
            < metrics[baseline]["stale_state_leakage"]["rate"]
        )


def test_state_resolver_never_presents_a_non_governing_record_as_current(
    statebench_report: dict,
) -> None:
    assert statebench_report["metrics"]["state_resolver"]["stale_state_leakage"]["leaked"] == 0


def test_baselines_are_not_crippled_and_do_win_some_cases(statebench_report: dict) -> None:
    """A baseline that never succeeds would be evidence of a rigged comparison."""
    for baseline in ("memory_retrieval", "decision_graph"):
        rate = statebench_report["metrics"][baseline]["governing_state_correct"]["rate"]
        assert rate > 0.25
    assert statebench_report["metrics"]["decision_graph"]["trusted_insufficiency"]["rate"] == 1.0


def test_statebench_run_is_deterministic(tmp_path: Path) -> None:
    first = run_statebench(CORPUS, GROUND_TRUTH, tmp_path / "one")
    second = run_statebench(CORPUS, GROUND_TRUTH, tmp_path / "two")
    assert json.dumps(first["cases"], sort_keys=True) == json.dumps(second["cases"], sort_keys=True)


def test_every_system_answers_every_case(statebench_report: dict) -> None:
    for case in statebench_report["cases"]:
        assert set(case["answers"]) == set(SYSTEMS)


def test_resolved_state_bundle_matches_its_published_schema_shape(
    state_resolver: KnowledgeStateResolver,
) -> None:
    schema = json.loads(
        (Path(__file__).parents[1] / "docs/schemas/resolved-state-bundle-v1.schema.json").read_text(
            encoding="utf-8"
        )
    )
    bundle = json.loads(
        resolve(
            state_resolver, "Which database governs the payments service?", scope="payments"
        ).to_json()
    )
    assert set(bundle) == set(schema["required"]) == set(schema["properties"])
    reasons = set(schema["properties"]["excluded"]["items"]["properties"]["reason"]["enum"])
    assert {item["reason"] for item in bundle["excluded"]} <= reasons


def test_state_bench_cli_writes_reports(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        [
            "state",
            "bench",
            "--corpus",
            str(CORPUS),
            "--ground-truth",
            str(GROUND_TRUTH),
            "--output-dir",
            str(tmp_path / "reports"),
        ]
    )
    assert code == 0
    assert "StateBench results" in capsys.readouterr().out
    assert (tmp_path / "reports/statebench-report.json").is_file()
    assert (tmp_path / "reports/statebench-report.md").is_file()

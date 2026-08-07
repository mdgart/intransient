from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
import yaml

from intransient_distill.capture import CaptureMetadata
from intransient_distill.mvp import (
    WorkspaceError,
    create_lens,
    ingest_bytes,
    rebuild_index,
    show_lens,
)
from intransient_distill.navigation import (
    ControllerConfig,
    MemoryNavigationService,
    NavigationController,
    NavigationLimits,
    assert_trace_is_safe,
    canonical_lens_count,
)
from intransient_distill.navigation_eval import build_workspace, load_corpus, run_evaluation
from intransient_distill.product_cli import main

CORPUS = Path(__file__).parents[1] / "eval/navigation/corpus.yaml"


@pytest.fixture
def navigation_workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    build_workspace(load_corpus(CORPUS), root)
    return root


def test_lens_is_canonical_searchable_and_contains_confirmed_knowledge_only(
    navigation_workspace: Path,
) -> None:
    service = MemoryNavigationService(navigation_workspace)

    lenses = service.list_lenses("Project Aurora release strategy")
    lens = service.read_lens("lens-aurora-release-strategy")

    assert lenses[0]["resource_type"] == "lens"
    assert lenses[0]["id"] == "lens-aurora-release-strategy"
    assert lens["pinned_knowledge_ids"] == ["spec-aurora-pilot", "spec-aurora-rollback"]
    assert all(item["state"] == "confirmed" for item in lens["knowledge"])
    assert all(item["resource_type"] == "confirmed-knowledge" for item in lens["knowledge"])
    assert show_lens(navigation_workspace, lens["id"])["created_by"] == "human"
    assert canonical_lens_count(navigation_workspace) == 1


def test_pending_rejected_and_nonexistent_records_never_become_trusted_context(
    navigation_workspace: Path,
) -> None:
    service = MemoryNavigationService(navigation_workspace)

    assert service.search_knowledge("connector credentials lens metadata") == []
    assert service.search_knowledge("public telemetry default") == []
    with pytest.raises(WorkspaceError, match="confirmed knowledge only"):
        create_lens(
            navigation_workspace,
            "lens-invalid",
            "Invalid lens",
            "Must not elevate a pending proposal.",
            ["decision-store-credentials-in-lenses"],
        )
    with pytest.raises(WorkspaceError, match="unknown navigable resource"):
        service.follow_provenance("decision-does-not-exist")


def test_lens_provenance_cannot_reference_missing_canonical_resources(
    navigation_workspace: Path,
) -> None:
    path = navigation_workspace / "lenses/lens-aurora-release-strategy.yaml"
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    value["source_ids"] = ["discussion-missing"]
    path.write_text(yaml.safe_dump(value, sort_keys=False), encoding="utf-8")

    with pytest.raises(WorkspaceError, match="references missing source"):
        rebuild_index(navigation_workspace)


def test_index_deletion_and_rebuild_preserve_all_navigation_results(
    navigation_workspace: Path,
) -> None:
    service = MemoryNavigationService(navigation_workspace)
    before = {
        "sources": service.search_sources("Aurora pilot"),
        "knowledge": service.search_knowledge("pilot teams"),
        "lenses": service.list_lenses("Aurora release"),
        "provenance": service.follow_provenance("spec-aurora-pilot"),
    }

    (navigation_workspace / ".cache/index.sqlite").unlink()
    rebuild_index(navigation_workspace)

    after_service = MemoryNavigationService(navigation_workspace)
    after = {
        "sources": after_service.search_sources("Aurora pilot"),
        "knowledge": after_service.search_knowledge("pilot teams"),
        "lenses": after_service.list_lenses("Aurora release"),
        "provenance": after_service.follow_provenance("spec-aurora-pilot"),
    }
    assert after == before


def test_lazy_index_migration_adds_navigation_tables(navigation_workspace: Path) -> None:
    index = navigation_workspace / ".cache/index.sqlite"
    index.unlink()
    with sqlite3.connect(index) as connection:
        connection.execute(
            "CREATE TABLE sources(id TEXT PRIMARY KEY, source_provider TEXT, "
            "source_product TEXT, source_surface TEXT, capture_mode TEXT, "
            "content_type TEXT, occurred_at TEXT, capture_scope TEXT, "
            "completeness_status TEXT, message_count INTEGER)"
        )

    assert MemoryNavigationService(navigation_workspace).list_lenses()

    with sqlite3.connect(index) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    assert {"source_search", "lenses", "lens_knowledge", "lens_sources"}.issubset(tables)


def test_duplicate_source_blob_keeps_distinct_navigable_capture_identities(
    navigation_workspace: Path,
) -> None:
    content = b"Shared sanitized connector note.\n"
    first = ingest_bytes(
        navigation_workspace,
        content,
        "shared.md",
        metadata=CaptureMetadata(
            source_system="manual",
            capture_mode="file-import",
            title="Manual shared note",
        ),
        capture_id="discussion-shared-manual",
    )
    second = ingest_bytes(
        navigation_workspace,
        content,
        "shared.md",
        metadata=CaptureMetadata(
            source_system="connector",
            capture_mode="automatic",
            title="Connector shared note",
            source_provider="ExampleProvider",
        ),
        capture_id="discussion-shared-connector",
    )

    results = MemoryNavigationService(navigation_workspace).search_sources("shared sanitized")

    assert {item["id"] for item in results} == {first["id"], second["id"]}
    assert first["content_sha256"] == second["content_sha256"]
    assert len(list((navigation_workspace / "sources/raw").iterdir())) == 6


def test_navigation_controller_enforces_step_result_and_context_limits(
    navigation_workspace: Path,
) -> None:
    limited_service = MemoryNavigationService(
        navigation_workspace,
        limits=NavigationLimits(max_results=1, max_excerpt_chars=2000),
    )
    assert len(limited_service.search_knowledge("browser session", 1)) == 1
    with pytest.raises(WorkspaceError, match="at least 1"):
        limited_service.search_knowledge("browser session", 0)
    with pytest.raises(WorkspaceError, match="exceeds configured maximum"):
        limited_service.search_knowledge("browser session", 2)

    step_limited = NavigationController(
        limited_service,
        ControllerConfig(max_steps=1, max_results=1, max_context_chars=16000),
    ).answer("Which session mechanism is required for browser authentication?")
    assert step_limited["memory_operations"] == 1
    assert step_limited["stop_reason"] == "step-limit"

    context_limited = NavigationController(
        limited_service,
        ControllerConfig(max_steps=5, max_results=1, max_context_chars=512),
    ).answer("What did the captured operations note report?")
    assert context_limited["stop_reason"] == "context-budget"
    assert context_limited["trace"][-1]["status"] == "context-budget-exceeded"


def test_trace_is_audit_friendly_and_privacy_canary_can_fail(
    navigation_workspace: Path,
) -> None:
    question = (
        "Check /Users/example/private.txt with api_key=sk-example-secret-value for browser auth"
    )
    result = NavigationController(MemoryNavigationService(navigation_workspace)).answer(question)
    serialized = json.dumps(result["trace"])

    assert "query_sha256" in serialized
    assert question not in serialized
    assert "/Users/example" not in serialized
    assert "sk-example-secret-value" not in serialized
    assert "reasoning" not in serialized.casefold()
    assert_trace_is_safe(result["trace"])
    with pytest.raises(WorkspaceError, match="sensitive"):
        assert_trace_is_safe([{"api_key": "sk-detectable-canary"}])
    with pytest.raises(WorkspaceError, match="private reasoning"):
        assert_trace_is_safe([{"chain_of_thought": "detectable canary"}])


def test_active_navigation_evaluation_is_reproducible_and_supports_proceed(
    tmp_path: Path,
) -> None:
    result = run_evaluation(CORPUS, tmp_path / "evaluation-workspace")

    assert result["methodology"]["provider_or_model_calls"] == 0
    assert result["summary"] == {
        "case_count": 6,
        "baseline_answer_correct": 3,
        "active_answer_correct": 6,
        "baseline_provenance_correct": 0,
        "active_provenance_correct": 4,
        "provenance_applicable_cases": 4,
        "multi_hop_active_advantages": 2,
        "trust_boundary_cases_pass": True,
        "recommendation": "Proceed",
    }
    aurora = next(case for case in result["cases"] if case["id"] == "aurora-topic-to-detail")
    assert [event["tool"] for event in aurora["active_navigation"]["result"]["trace"]] == [
        "list_lenses",
        "read_lens",
        "get_knowledge",
        "follow_provenance",
        "follow_provenance",
    ]


def test_navigation_cli_exposes_json_tools_and_controller(
    navigation_workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(
            [
                "memory",
                "read-lens",
                "lens-aurora-release-strategy",
                "--workspace",
                str(navigation_workspace),
                "--json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["resource_type"] == "lens"

    assert (
        main(
            [
                "memory",
                "answer",
                "What is the Project Aurora release strategy?",
                "--workspace",
                str(navigation_workspace),
                "--json",
            ]
        )
        == 0
    )
    answer = json.loads(capsys.readouterr().out)
    assert answer["evidence"]["lens_ids"] == ["lens-aurora-release-strategy"]

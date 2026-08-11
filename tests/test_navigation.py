from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
import yaml

from intransient_distill.capture import CaptureMetadata
from intransient_distill.live_budget import (
    BudgetedNavigationV2Provider,
    LiveBudgetExceeded,
    LiveEvaluationBudget,
    ModelPricing,
)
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
    ModelNavigationController,
    NavigationController,
    NavigationLimits,
    assert_trace_is_safe,
    canonical_lens_count,
)
from intransient_distill.navigation_eval import (
    ScriptedV2Provider,
    build_workspace,
    load_corpus,
    run_evaluation,
    write_evaluation_reports,
)
from intransient_distill.navigation_provider import (
    OpenAINavigationPlannerProvider,
    OpenAINavigationV2Provider,
)
from intransient_distill.navigation_v2 import (
    NavigationControllerV2,
    NavigationV2Config,
    validate_navigation_action,
)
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
    lenses = service.list_lenses("Project Alpha architecture release")
    lens = service.read_lens("lens-project-alpha")

    assert lenses[0]["resource_type"] == "lens"
    assert lenses[0]["id"] == "lens-project-alpha"
    assert lens["pinned_knowledge_ids"] == [
        "decision-alpha-queue",
        "spec-alpha-retry-current",
        "spec-alpha-pilot",
        "spec-alpha-rollback",
    ]
    assert all(item["state"] == "confirmed" for item in lens["knowledge"])
    assert all(item["resource_type"] == "confirmed-knowledge" for item in lens["knowledge"])
    assert show_lens(navigation_workspace, lens["id"])["created_by"] == "human"
    assert canonical_lens_count(navigation_workspace) == 8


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
    path = navigation_workspace / "lenses/lens-project-alpha.yaml"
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
        "sources": service.search_sources("Alpha pilot"),
        "knowledge": service.search_knowledge("pilot teams"),
        "lenses": service.list_lenses("Alpha release"),
        "provenance": service.follow_provenance("spec-alpha-pilot"),
    }

    (navigation_workspace / ".cache/index.sqlite").unlink()
    rebuild_index(navigation_workspace)

    after_service = MemoryNavigationService(navigation_workspace)
    after = {
        "sources": after_service.search_sources("Alpha pilot"),
        "knowledge": after_service.search_knowledge("pilot teams"),
        "lenses": after_service.list_lenses("Alpha release"),
        "provenance": after_service.follow_provenance("spec-alpha-pilot"),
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
            source_system="manual", capture_mode="file-import", title="Manual shared note"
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
    assert len(list((navigation_workspace / "sources/raw").iterdir())) == 16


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
    ).answer("What did the captured Project Alpha architecture source report?")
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


def test_navigation_dogfood_evaluation_is_reproducible_and_exposes_mixed_results(
    tmp_path: Path,
) -> None:
    result = run_evaluation(CORPUS, tmp_path / "evaluation-workspace")

    assert result["methodology"]["provider_or_model_calls"] == 0
    assert result["summary"]["case_count"] == 30
    assert result["summary"]["category_count"] == 10
    assert set(result["by_category"]) == {
        "conflicting-historical",
        "cross-lens-overlap",
        "distractor-heavy",
        "exact-factual",
        "insufficient-knowledge",
        "multi-hop",
        "passive-should-win",
        "provenance-heavy",
        "temporal",
        "topic-to-detail",
    }
    assert result["summary"]["overall"]["passive_search"]["answer_correct"] == 17
    assert result["summary"]["overall"]["deterministic_active"]["answer_correct"] == 18
    assert result["summary"]["overall"]["model_planner_control"]["answer_correct"] == 30
    assert result["summary"]["recommendation"] == "Revise"
    assert result["summary"]["what_should_we_build_next"] == "model-navigation-controller"
    assert result["summary"]["failure_breakdown"]["temporal-supersession-failure"] == 5


def test_navigation_v2_oracle_uses_same_frozen_corpus_and_scores_all_cases() -> None:
    result = run_evaluation(CORPUS, v2_provider_factory=ScriptedV2Provider)
    metrics = result["summary"]["overall"]["model_planner_v2"]
    assert metrics["answer_correct"] == 30
    assert metrics["evidence_correct"] == 30
    assert metrics["provenance_correct"] == 24
    assert metrics["trusted_insufficiency_correct"] == 3
    assert metrics["total_invalid_actions"] == 0
    assert result["summary"]["recommendation_system"] == "model_planner_v2"


def test_model_planner_is_bounded_audit_safe_and_receives_only_explicit_context(
    navigation_workspace: Path,
) -> None:
    class FakePlanner:
        name = "test-fake"

        def __init__(self) -> None:
            self.requests: list[dict] = []

        def choose_action(self, request: dict) -> dict:
            self.requests.append(request)
            if not request["observations"]:
                return {
                    "action": "tool",
                    "tool": "get_knowledge",
                    "arguments": {"knowledge_id": "decision-release-owner"},
                }
            return {
                "action": "finish",
                "answer": "Priya owns the September release.",
                "evidence": {
                    "knowledge_ids": ["decision-release-owner"],
                    "source_ids": ["discussion-management-review"],
                    "lens_ids": [],
                },
                "stop_reason": "answer",
            }

    provider = FakePlanner()
    result = ModelNavigationController(
        MemoryNavigationService(navigation_workspace), provider
    ).answer("Who owns the September release?")

    assert result["answer"] == "Priya owns the September release."
    assert result["memory_operations"] == 1
    assert result["planner_calls"] == 2
    assert set(provider.requests[0]) == {
        "question",
        "tools",
        "observations",
        "limits",
        "response_contract",
    }
    assert "workspace" not in json.dumps(provider.requests[0]).casefold()
    assert_trace_is_safe(result["trace"])


def test_model_planner_rejects_reasoning_and_unobserved_citations(
    navigation_workspace: Path,
) -> None:
    class ReasoningPlanner:
        name = "bad-reasoning"

        def choose_action(self, request: dict) -> dict:
            del request
            return {"action": "finish", "analysis": "hidden"}

    reasoning_result = ModelNavigationController(
        MemoryNavigationService(navigation_workspace), ReasoningPlanner()
    ).answer("Question")
    assert reasoning_result["stop_reason"] == "planner-invalid-output"
    assert not any(reasoning_result["evidence"].values())

    class CitationPlanner:
        name = "bad-citation"

        def choose_action(self, request: dict) -> dict:
            del request
            return {
                "action": "finish",
                "answer": "Unsupported",
                "evidence": {
                    "knowledge_ids": ["decision-release-owner"],
                    "source_ids": [],
                    "lens_ids": [],
                },
                "stop_reason": "answer",
            }

    citation_result = ModelNavigationController(
        MemoryNavigationService(navigation_workspace), CitationPlanner()
    ).answer("Question")
    assert citation_result["stop_reason"] == "planner-invalid-citation"
    assert not any(citation_result["evidence"].values())


def test_model_planner_enforces_step_and_context_limits(navigation_workspace: Path) -> None:
    class RepeatingPlanner:
        name = "repeating-fake"

        def choose_action(self, request: dict) -> dict:
            del request
            return {
                "action": "tool",
                "tool": "list_lenses",
                "arguments": {"query": "Alpha", "limit": 1},
            }

    step_result = ModelNavigationController(
        MemoryNavigationService(navigation_workspace),
        RepeatingPlanner(),
        ControllerConfig(max_steps=1, max_results=1, max_context_chars=16000),
    ).answer("Question")
    assert step_result["stop_reason"] == "step-limit"
    assert step_result["memory_operations"] == 1

    class SourcePlanner:
        name = "source-fake"

        def choose_action(self, request: dict) -> dict:
            del request
            return {
                "action": "tool",
                "tool": "get_source",
                "arguments": {"source_id": "discussion-alpha-architecture"},
            }

    context_result = ModelNavigationController(
        MemoryNavigationService(navigation_workspace),
        SourcePlanner(),
        ControllerConfig(max_steps=5, max_results=1, max_context_chars=512),
    ).answer("Question")
    assert context_result["stop_reason"] == "context-budget"
    assert context_result["trace"][-1]["status"] == "context-budget-exceeded"


def test_knowledge_history_is_bounded_and_preserves_current_and_historical_nodes(
    navigation_workspace: Path,
) -> None:
    history = MemoryNavigationService(navigation_workspace).get_knowledge_history(
        "decision-postgres-canonical"
    )
    assert history["anchor_id"] == "decision-postgres-canonical"
    assert history["current_ids"] == ["decision-postgres-canonical"]
    assert {item["id"] for item in history["records"]} == {
        "decision-postgres-canonical",
        "decision-markdown-canonical",
    }
    assert history["supersession_edges"] == [
        {
            "type": "supersedes",
            "source": "decision-postgres-canonical",
            "target": "decision-markdown-canonical",
        }
    ]


def test_openai_navigation_provider_requests_strict_structured_output_without_storage() -> None:
    class Usage:
        input_tokens = 11
        output_tokens = 7

    class Response:
        output_text = json.dumps(
            {
                "action": "insufficient",
                "tool": None,
                "arguments": None,
                "answer": None,
                "evidence": None,
                "stop_reason": None,
                "reason_code": "missing-trusted-evidence",
            }
        )
        usage = Usage()

    class Responses:
        def __init__(self) -> None:
            self.request: dict = {}

        def create(self, **kwargs: object) -> Response:
            self.request = kwargs
            return Response()

    class Client:
        def __init__(self) -> None:
            self.responses = Responses()

    client = Client()
    provider = OpenAINavigationPlannerProvider(model="test-model", client=client)
    result = provider.choose_action({"question": "Unknown", "observations": []})

    assert result.action["action"] == "insufficient"
    assert result.input_tokens == 11
    assert result.output_tokens == 7
    assert client.responses.request["store"] is False
    assert client.responses.request["text"]["format"]["strict"] is True
    serialized = json.dumps(client.responses.request)
    assert "distillation-v1" not in serialized
    assert "distillation-v2" not in serialized


def test_model_planner_can_broaden_from_lens_and_follow_history(
    navigation_workspace: Path,
) -> None:
    class HistoryPlanner:
        name = "history-fake"

        def choose_action(self, request: dict) -> dict:
            tools = [item["tool"] for item in request["observations"]]
            if not tools:
                return {
                    "action": "tool",
                    "tool": "read_lens",
                    "arguments": {"lens_id": "lens-project-alpha"},
                }
            if tools == ["read_lens"]:
                return {
                    "action": "tool",
                    "tool": "search_knowledge",
                    "arguments": {"query": "PostgreSQL canonical store", "limit": 5},
                }
            if tools[-1] == "search_knowledge":
                return {
                    "action": "tool",
                    "tool": "get_knowledge_history",
                    "arguments": {"knowledge_id": "decision-postgres-canonical"},
                }
            return {
                "action": "answer",
                "answer": "PostgreSQL replaced the historical Markdown-only store.",
                "evidence": {
                    "knowledge_ids": [
                        "decision-postgres-canonical",
                        "decision-markdown-canonical",
                    ],
                    "source_ids": [],
                    "lens_ids": ["lens-project-alpha"],
                },
                "stop_reason": "answer",
            }

    result = ModelNavigationController(
        MemoryNavigationService(navigation_workspace), HistoryPlanner()
    ).answer("What replaced the historical canonical store?")
    assert [event["tool"] for event in result["trace"]] == [
        "read_lens",
        "search_knowledge",
        "get_knowledge_history",
    ]
    assert result["stop_reason"] == "answer"
    assert_trace_is_safe(result["trace"])


def test_model_planner_insufficiency_and_provider_errors_fail_closed(
    navigation_workspace: Path,
) -> None:
    class InsufficientPlanner:
        name = "insufficient-fake"

        def choose_action(self, request: dict) -> dict:
            del request
            return {"action": "insufficient", "reason_code": "missing-trusted-evidence"}

    result = ModelNavigationController(
        MemoryNavigationService(navigation_workspace), InsufficientPlanner()
    ).answer("Unknown")
    assert result["stop_reason"] == "insufficient-trusted-knowledge"
    assert result["trace"] == []
    assert not any(result["evidence"].values())

    class FailingPlanner:
        name = "failing-fake"

        def choose_action(self, request: dict) -> dict:
            del request
            raise RuntimeError("provider unavailable")

    failed = ModelNavigationController(
        MemoryNavigationService(navigation_workspace), FailingPlanner()
    ).answer("Unknown")
    assert failed["stop_reason"] == "planner-provider-error"
    assert "provider unavailable" not in json.dumps(failed)
    assert not any(failed["evidence"].values())


def _v2_action(
    action: str,
    *,
    tool: str | None = None,
    arguments: dict | None = None,
    knowledge_ids: list[str] | None = None,
    source_ids: list[str] | None = None,
    lens_ids: list[str] | None = None,
    missing_requirements: list[str] | None = None,
) -> dict:
    return {
        "action": action,
        "tool": tool,
        "arguments": arguments,
        "knowledge_ids": knowledge_ids or [],
        "source_ids": source_ids or [],
        "lens_ids": lens_ids or [],
        "missing_requirements": missing_requirements or [],
    }


def test_navigation_v2_action_protocol_is_discriminated_and_state_aware() -> None:
    with pytest.raises(WorkspaceError, match="navigation-action-mixes-transitions"):
        validate_navigation_action(
            _v2_action(
                "navigate",
                tool="get_knowledge",
                arguments={"knowledge_id": "decision-release-owner"},
                knowledge_ids=["decision-release-owner"],
            ),
            legal_tools={"get_knowledge"},
            observed_ids={"decision-release-owner"},
        )
    with pytest.raises(WorkspaceError, match="unseen-evidence-selection"):
        validate_navigation_action(
            _v2_action("complete", knowledge_ids=["unseen"]),
            legal_tools=set(),
            observed_ids=set(),
        )
    with pytest.raises(WorkspaceError, match="insufficient-without-missing-requirement"):
        validate_navigation_action(
            _v2_action("insufficient"), legal_tools=set(), observed_ids=set()
        )


def test_navigation_v2_recovers_once_then_generates_exact_grounded_answer(
    navigation_workspace: Path,
) -> None:
    class RepairingProvider:
        name = "repairing-fake"
        model = None

        def __init__(self) -> None:
            self.calls = 0

        def choose_navigation_action(self, request: dict, *, schema: dict) -> dict:
            assert schema["additionalProperties"] is False
            self.calls += 1
            if self.calls == 1:
                return _v2_action(
                    "navigate", tool="get_knowledge", arguments={"source_id": "wrong"}
                )
            if self.calls == 2:
                assert request["recovery"] == {"error_code": "incompatible-tool-arguments"}
                return _v2_action(
                    "navigate",
                    tool="get_knowledge",
                    arguments={"knowledge_id": "decision-release-owner"},
                )
            return _v2_action("complete", knowledge_ids=["decision-release-owner"])

    result = NavigationControllerV2(
        MemoryNavigationService(navigation_workspace), RepairingProvider()
    ).answer("Who owns the September release?")
    assert result["answer"] == "Priya owns the September release."
    assert result["stop_reason"] == "answer"
    assert result["evidence"]["source_ids"] == ["discussion-management-review"]
    assert result["invalid_action_count"] == 1
    assert result["invalid_action_retries"] == 1
    assert result["planner_calls"] == 3
    assert result["answer_generator_calls"] == 0
    assert result["evidence_package"]["selected_ids"] == ["decision-release-owner"]


def test_navigation_v2_invalid_recovery_is_bounded(navigation_workspace: Path) -> None:
    class InvalidProvider:
        name = "invalid-fake"
        model = None

        def choose_navigation_action(self, request: dict, *, schema: dict) -> dict:
            del request, schema
            return _v2_action("complete")

    result = NavigationControllerV2(
        MemoryNavigationService(navigation_workspace),
        InvalidProvider(),
        NavigationV2Config(max_invalid_retries=1),
    ).answer("Question")
    assert result["state"] == "failed"
    assert result["stop_reason"] == "invalid-action-recovery-exhausted"
    assert result["planner_calls"] == 2
    assert result["invalid_action_count"] == 2
    assert not any(result["evidence"].values())


def test_navigation_v2_insufficiency_cannot_be_upgraded_to_answer(
    navigation_workspace: Path,
) -> None:
    class InsufficientProvider:
        name = "insufficient-v2-fake"
        model = None

        def __init__(self) -> None:
            self.calls = 0

        def choose_navigation_action(self, request: dict, *, schema: dict) -> dict:
            del schema
            self.calls += 1
            if self.calls == 1:
                return _v2_action(
                    "navigate",
                    tool="search_sources",
                    arguments={"query": "November launch", "limit": 5},
                )
            source_id = request["evidence_ledger"][0]["id"]
            return _v2_action(
                "insufficient",
                source_ids=[source_id],
                missing_requirements=["confirmed launch decision"],
            )

    result = NavigationControllerV2(
        MemoryNavigationService(navigation_workspace), InsufficientProvider()
    ).answer("Was the November launch confirmed?")
    assert result["state"] == "insufficient"
    assert result["stop_reason"] == "insufficient-trusted-knowledge"
    assert result["answer"].startswith("Insufficient trusted")
    assert result["unresolved_requirements"] == ["confirmed launch decision"]
    assert result["evidence"]["source_ids"] == ["discussion-source-only"]


def test_navigation_v2_retains_multihop_and_temporal_evidence(
    navigation_workspace: Path,
) -> None:
    class MultiHopProvider:
        name = "multihop-v2-fake"
        model = None

        def __init__(self) -> None:
            self.step = 0

        def choose_navigation_action(self, request: dict, *, schema: dict) -> dict:
            del request, schema
            actions = [
                _v2_action(
                    "navigate",
                    tool="get_knowledge",
                    arguments={"knowledge_id": "decision-alpha-queue"},
                ),
                _v2_action(
                    "navigate",
                    tool="get_knowledge",
                    arguments={"knowledge_id": "discussion-alpha-overload-validation"},
                ),
                _v2_action(
                    "navigate",
                    tool="get_knowledge_history",
                    arguments={"knowledge_id": "spec-alpha-retry-current"},
                ),
                _v2_action(
                    "complete",
                    knowledge_ids=[
                        "decision-alpha-queue",
                        "discussion-alpha-overload-validation",
                        "spec-alpha-retry-current",
                        "spec-alpha-retry-original",
                    ],
                ),
            ]
            action = actions[self.step]
            self.step += 1
            return action

    result = NavigationControllerV2(
        MemoryNavigationService(navigation_workspace), MultiHopProvider()
    ).answer("How was the queue validated and how did retry policy change?")
    assert result["stop_reason"] == "answer"
    assert "queue backpressure kept billing responsive" in result["answer"]
    assert "five attempts with exponential backoff" in result["answer"]
    assert "three immediate attempts" in result["answer"]
    assert set(result["evidence"]["source_ids"]) == {
        "discussion-alpha-architecture",
        "discussion-overload-incident",
        "discussion-queue-revision",
        "discussion-queue-original",
    }


def test_openai_navigation_v2_provider_uses_runtime_strict_schema() -> None:
    action = _v2_action(
        "insufficient", missing_requirements=["trusted evidence for requested claim"]
    )

    class Usage:
        input_tokens = 19
        output_tokens = 5

    class Response:
        output_text = json.dumps(action)
        usage = Usage()

    class Responses:
        def __init__(self) -> None:
            self.request: dict = {}

        def create(self, **kwargs: object) -> Response:
            self.request = kwargs
            return Response()

    class Client:
        def __init__(self) -> None:
            self.responses = Responses()

    client = Client()
    provider = OpenAINavigationV2Provider(model="test-model", client=client)
    schema = {
        "type": "object",
        "properties": {"action": {"type": "string"}},
        "required": ["action"],
        "additionalProperties": False,
    }
    response = provider.choose_navigation_action({"phase": "navigation"}, schema=schema)
    assert response.action == action
    assert response.input_tokens == 19
    assert response.output_tokens == 5
    assert client.responses.request["store"] is False
    assert client.responses.request["text"]["format"]["schema"] == schema
    assert client.responses.request["text"]["format"]["strict"] is True


def test_batch_reports_are_machine_and_human_readable(tmp_path: Path) -> None:
    report = run_evaluation(CORPUS)
    paths = write_evaluation_reports(report, tmp_path / "reports")

    assert (
        json.loads(Path(paths["json"]).read_text(encoding="utf-8"))["summary"] == report["summary"]
    )
    markdown = Path(paths["markdown"]).read_text(encoding="utf-8")
    assert "| Category | Strategy | Answer | Evidence | Provenance |" in markdown
    assert "## Recommendation\n\nRevise" in markdown


def test_live_budget_requires_approval_and_stops_before_call_limit() -> None:
    class Provider:
        model = "test-model"
        prompt = "short prompt"
        calls = 0

        def choose_navigation_action(self, request, *, schema, max_output_tokens):
            del request, schema, max_output_tokens
            self.calls += 1
            return type(
                "Response",
                (),
                {"input_tokens": 5, "output_tokens": 2},
            )()

    budget = LiveEvaluationBudget(1, 1000, 300, 60, 1.0)
    pricing = ModelPricing("test-model", 5.0, 30.0, "test", "official-test-source")
    with pytest.raises(WorkspaceError, match="explicit operator approval"):
        BudgetedNavigationV2Provider(Provider(), budget=budget, pricing=pricing, approved=False)

    raw = Provider()
    provider = BudgetedNavigationV2Provider(raw, budget=budget, pricing=pricing, approved=True)
    provider.choose_navigation_action({}, schema={})
    with pytest.raises(LiveBudgetExceeded, match="provider-call-limit"):
        provider.choose_navigation_action({}, schema={})
    assert raw.calls == 1
    assert provider.snapshot()["provider_calls"] == 1


def test_navigation_cli_exposes_json_tools_controller_and_batch_reports(
    navigation_workspace: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert (
        main(
            [
                "memory",
                "read-lens",
                "lens-project-alpha",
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
                "What is the Project Alpha release strategy?",
                "--workspace",
                str(navigation_workspace),
                "--json",
            ]
        )
        == 0
    )
    answer = json.loads(capsys.readouterr().out)
    assert answer["evidence"]["lens_ids"] == ["lens-project-alpha"]

    output = tmp_path / "batch"
    assert main(["memory", "evaluate", str(CORPUS), "--output-dir", str(output)]) == 0
    payload = yaml.safe_load(capsys.readouterr().out)
    assert Path(payload["reports"]["json"]).exists()
    assert Path(payload["reports"]["markdown"]).exists()


def test_private_workspace_evaluation_uses_labels_without_exporting_workspace_path(
    navigation_workspace: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    questions = tmp_path / "private-questions.yaml"
    questions.write_text(
        yaml.safe_dump(
            {
                "format_version": 1,
                "questions": [
                    {
                        "id": "private-owner",
                        "category": "exact-factual",
                        "question": "Who owns the September release?",
                        "expected": {
                            "knowledge_ids": ["decision-release-owner"],
                            "source_ids": ["discussion-management-review"],
                            "lens_ids": [],
                            "required_points": ["Priya owns the September release"],
                            "allow_insufficient": False,
                        },
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "private-reports"

    assert (
        main(
            [
                "memory",
                "evaluate-workspace",
                str(questions),
                "--workspace",
                str(navigation_workspace),
                "--output-dir",
                str(output),
            ]
        )
        == 0
    )
    payload = yaml.safe_load(capsys.readouterr().out)
    report_text = Path(payload["reports"]["json"]).read_text(encoding="utf-8")
    assert str(navigation_workspace) not in report_text
    assert '"case_count": 1' in report_text

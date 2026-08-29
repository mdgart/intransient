from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, BinaryIO

import yaml

from .capture import CaptureMetadata, CaptureRequest
from .cli import DEFAULT_MODEL
from .evidence_resolver import (
    EvidenceResolver,
    EvidenceResolverConfig,
    KnowledgeRequest,
)
from .knowledge_state import KnowledgeStateResolver, StateRequest
from .mvp import (
    WorkspaceCaptureService,
    WorkspaceError,
    create_lens,
    initialize,
    list_lens_records,
    list_proposals,
    list_reviews,
    list_sources,
    proposal_node,
    propose,
    rebuild_index,
    related,
    resolve_workspace,
    review_accept,
    review_reject,
    search,
    show_lens,
    show_node,
    show_review,
    show_source,
)
from .navigation import (
    ControllerConfig,
    MemoryNavigationService,
    ModelNavigationController,
    NavigationController,
    NavigationLimits,
    PassiveSearchBaseline,
)
from .navigation_eval import (
    run_evaluation,
    run_workspace_evaluation,
    write_evaluation_reports,
)
from .navigation_provider import (
    DEFAULT_NAVIGATION_MODEL,
    OpenAINavigationPlannerProvider,
    OpenAINavigationV2Provider,
)
from .navigation_v2 import NavigationControllerV2, NavigationV2Config
from .receiver import DEFAULT_RECEIVER_PORT, ReceiverError, start_receiver
from .statebench import (
    render_statebench_report,
    run_statebench,
    write_statebench_reports,
)
from .validation import ValidationError


def _workspace_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--json", action="store_true", dest="as_json")


def _reuse_provider(provider: Any, case: dict[str, Any]) -> Any:
    del case
    return provider


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="intransient")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("path", type=Path)
    init.add_argument("--name", required=True)

    ingest_parser = commands.add_parser("ingest")
    ingest_parser.add_argument("file", type=Path)
    ingest_parser.add_argument("--source-system", default="manual")
    ingest_parser.add_argument("--capture-mode")
    ingest_parser.add_argument("--title")
    ingest_parser.add_argument("--source-provider")
    ingest_parser.add_argument("--source-product")
    ingest_parser.add_argument("--source-surface")
    ingest_parser.add_argument("--external-conversation-id")
    ingest_parser.add_argument("--source-locator")
    ingest_parser.add_argument("--occurred-at")
    ingest_parser.add_argument("--capture-id")
    ingest_parser.add_argument("--capture-workspace-id")
    ingest_parser.add_argument("--project-id")
    ingest_parser.add_argument(
        "--original-name",
        help="original filename for stdin content (default: stdin.md)",
    )
    _workspace_argument(ingest_parser)

    receiver = commands.add_parser("receiver").add_subparsers(dest="action", required=True)
    receiver_start = receiver.add_parser("start")
    receiver_start.add_argument("--workspace", type=Path)
    receiver_start.add_argument("--port", type=int, default=DEFAULT_RECEIVER_PORT)
    receiver_start.add_argument(
        "--pairing-token",
        help="temporary explicit token; otherwise a strong token is generated or reused",
    )

    propose_parser = commands.add_parser("propose")
    propose_parser.add_argument("source_id")
    propose_parser.add_argument("--prompt-version", default="distillation-v2")
    propose_parser.add_argument("--model", default=DEFAULT_MODEL)
    _workspace_argument(propose_parser)

    proposals = commands.add_parser("proposals").add_subparsers(dest="action", required=True)
    proposals_list = proposals.add_parser("list")
    _workspace_argument(proposals_list)
    proposals_show = proposals.add_parser("show")
    proposals_show.add_argument("run_id")
    proposals_show.add_argument("provisional_id")
    _workspace_argument(proposals_show)

    review = commands.add_parser("review").add_subparsers(dest="action", required=True)
    accept = review.add_parser("accept")
    accept.add_argument("run_id")
    accept.add_argument("provisional_id")
    accept.add_argument("--node-id")
    accept.add_argument("--type", dest="node_type")
    accept.add_argument("--statement")
    accept.add_argument("--supersedes", action="append")
    accept.add_argument("--drop-supersedes", action="store_true")
    accept.add_argument("--artifact-locator")
    accept.add_argument("--artifact-description")
    _workspace_argument(accept)
    reject = review.add_parser("reject")
    reject.add_argument("run_id")
    reject.add_argument("provisional_id")
    reject.add_argument("--reason", required=True)
    _workspace_argument(reject)

    reviews = commands.add_parser("reviews").add_subparsers(dest="action", required=True)
    reviews_list = reviews.add_parser("list")
    _workspace_argument(reviews_list)
    reviews_show = reviews.add_parser("show")
    reviews_show.add_argument("run_id")
    reviews_show.add_argument("provisional_id")
    _workspace_argument(reviews_show)

    index = commands.add_parser("index").add_subparsers(dest="action", required=True)
    index_rebuild = index.add_parser("rebuild")
    _workspace_argument(index_rebuild)

    sources = commands.add_parser("sources").add_subparsers(dest="action", required=True)
    sources_list = sources.add_parser("list")
    sources_list.add_argument("--source-provider")
    sources_list.add_argument("--source-product")
    sources_list.add_argument("--capture-workspace-id")
    sources_list.add_argument("--project-id")
    _workspace_argument(sources_list)
    sources_show = sources.add_parser("show")
    sources_show.add_argument("source_id")
    _workspace_argument(sources_show)

    search_parser = commands.add_parser("search")
    search_parser.add_argument("query")
    search_parser.add_argument("--type", dest="node_type")
    _workspace_argument(search_parser)
    show = commands.add_parser("show")
    show.add_argument("node_id")
    _workspace_argument(show)
    related_parser = commands.add_parser("related")
    related_parser.add_argument("node_id")
    _workspace_argument(related_parser)

    lenses = commands.add_parser("lenses").add_subparsers(dest="action", required=True)
    lenses_create = lenses.add_parser("create")
    lenses_create.add_argument("lens_id")
    lenses_create.add_argument("--title", required=True)
    lenses_create.add_argument("--description", required=True)
    lenses_create.add_argument("--pin", action="append", required=True)
    lenses_create.add_argument("--source", action="append", default=[])
    _workspace_argument(lenses_create)
    lenses_list = lenses.add_parser("list")
    _workspace_argument(lenses_list)
    lenses_show = lenses.add_parser("show")
    lenses_show.add_argument("lens_id")
    _workspace_argument(lenses_show)

    memory = commands.add_parser("memory").add_subparsers(dest="action", required=True)
    memory_search_sources = memory.add_parser("search-sources")
    memory_search_sources.add_argument("query")
    memory_search_sources.add_argument("--limit", type=int, default=5)
    _workspace_argument(memory_search_sources)
    memory_get_source = memory.add_parser("get-source")
    memory_get_source.add_argument("source_id")
    _workspace_argument(memory_get_source)
    memory_search_knowledge = memory.add_parser("search-knowledge")
    memory_search_knowledge.add_argument("query")
    memory_search_knowledge.add_argument("--limit", type=int, default=5)
    _workspace_argument(memory_search_knowledge)
    memory_get_knowledge = memory.add_parser("get-knowledge")
    memory_get_knowledge.add_argument("knowledge_id")
    _workspace_argument(memory_get_knowledge)
    memory_get_history = memory.add_parser("get-knowledge-history")
    memory_get_history.add_argument("knowledge_id")
    _workspace_argument(memory_get_history)
    memory_list_lenses = memory.add_parser("list-lenses")
    memory_list_lenses.add_argument("query", nargs="?")
    memory_list_lenses.add_argument("--limit", type=int, default=5)
    _workspace_argument(memory_list_lenses)
    memory_read_lens = memory.add_parser("read-lens")
    memory_read_lens.add_argument("lens_id")
    _workspace_argument(memory_read_lens)
    memory_provenance = memory.add_parser("follow-provenance")
    memory_provenance.add_argument("resource_id")
    _workspace_argument(memory_provenance)
    memory_answer = memory.add_parser("answer")
    memory_answer.add_argument("question")
    memory_answer.add_argument("--max-steps", type=int, default=5)
    memory_answer.add_argument("--max-results", type=int, default=5)
    memory_answer.add_argument("--max-context-chars", type=int, default=16000)
    memory_answer.add_argument(
        "--planner",
        choices=("deterministic", "model", "model-v1", "model-v2"),
        default="deterministic",
    )
    memory_answer.add_argument("--model", default=DEFAULT_NAVIGATION_MODEL)
    _workspace_argument(memory_answer)
    memory_resolve = memory.add_parser("resolve")
    request_group = memory_resolve.add_mutually_exclusive_group(required=True)
    request_group.add_argument("question", nargs="?")
    request_group.add_argument("--request", dest="request_option")
    memory_resolve.add_argument("--requirement", action="append", default=[])
    memory_resolve.add_argument("--start", action="append", default=[])
    memory_resolve.add_argument("--lens")
    memory_resolve.add_argument("--temporal")
    memory_resolve.add_argument("--max-results", type=int, default=20)
    memory_resolve.add_argument("--format", choices=("human", "json"), default="human")
    _workspace_argument(memory_resolve)
    memory_baseline = memory.add_parser("baseline")
    memory_baseline.add_argument("question")
    memory_baseline.add_argument("--max-results", type=int, default=5)
    _workspace_argument(memory_baseline)
    memory_evaluate = memory.add_parser("evaluate")
    memory_evaluate.add_argument("corpus", type=Path)
    memory_evaluate.add_argument(
        "--output-dir", type=Path, default=Path("eval/private/memory-navigation")
    )
    memory_evaluate.add_argument("--json", action="store_true", dest="as_json")
    memory_evaluate.add_argument(
        "--planner",
        choices=("offline", "model", "model-v1", "model-v2"),
        default="offline",
    )
    memory_evaluate.add_argument("--model", default=DEFAULT_NAVIGATION_MODEL)
    memory_evaluate.add_argument("--repeats", type=int, default=1)
    memory_evaluate_workspace = memory.add_parser("evaluate-workspace")
    memory_evaluate_workspace.add_argument("questions", type=Path)
    memory_evaluate_workspace.add_argument(
        "--output-dir", type=Path, default=Path("eval/private/memory-navigation")
    )
    _workspace_argument(memory_evaluate_workspace)
    memory_evaluate_workspace.add_argument(
        "--planner",
        choices=("offline", "model", "model-v1", "model-v2"),
        default="offline",
    )
    memory_evaluate_workspace.add_argument("--model", default=DEFAULT_NAVIGATION_MODEL)

    state = commands.add_parser("state").add_subparsers(dest="action", required=True)
    state_resolve = state.add_parser("resolve")
    state_resolve.add_argument("question")
    state_resolve.add_argument("--scope")
    state_resolve.add_argument("--topic")
    state_resolve.add_argument("--as-of")
    state_resolve.add_argument("--lens")
    state_resolve.add_argument("--format", choices=("human", "json"), default="human")
    _workspace_argument(state_resolve)
    state_bench = state.add_parser("bench")
    state_bench.add_argument("--corpus", type=Path, default=Path("eval/statebench/corpus.yaml"))
    state_bench.add_argument(
        "--ground-truth", type=Path, default=Path("eval/statebench/ground-truth.yaml")
    )
    state_bench.add_argument("--output-dir", type=Path, default=Path("eval/private/statebench"))
    return parser


def _print(value: Any, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(value, indent=2, ensure_ascii=False))
    elif isinstance(value, (dict, list)):
        print(yaml.safe_dump(value, sort_keys=False, allow_unicode=True).rstrip())
    else:
        print(value)


def _print_source(value: dict[str, Any], as_json: bool = False) -> None:
    if as_json:
        _print(value, True)
        return
    transcript = str(value.get("transcript", ""))
    if transcript.startswith("---\n"):
        frontmatter_end = transcript.find("\n---\n", 4)
        if frontmatter_end >= 0:
            transcript = transcript[frontmatter_end + 5 :]
    transcript = transcript.strip("\r\n")
    metadata = {key: item for key, item in value.items() if key != "transcript"}
    _print(metadata)
    print("\n--- transcript ---\n")
    print(transcript)


def _print_resolved_state(value: dict[str, Any]) -> None:
    print(f"Resolved State Bundle v{value['format_version']}")
    print(f"Resolution: {value['resolution']} ({value['reason']})")
    print(f"Scope: {value['scope']}   Topic: {value['topic']}   As of: {value['as_of']}")
    governing = value["governing_claim"]
    if governing is not None:
        label = "Last governing claim" if value["resolution"] == "superseded" else "Governing claim"
        print(f"{label}: {governing['resource_id']} — {governing['statement']}")
        print(f"  claim scope: {governing['scope']}")
    for claim in value["contested_claims"]:
        print(f"Contested: {claim['resource_id']} ({claim['authority']}) — {claim['statement']}")
    authority = value["authority"]
    if authority is not None:
        print(f"Authority: {authority['source']} (rank {authority['rank']})")
        print(f"  approved by {authority['approved_by']} at {authority['approved_at']}")
    validity = value["validity"]
    if validity is not None:
        print(
            f"Validity: {validity['valid_from']} -> {validity['effective_until'] or 'open-ended'}"
        )
    if value["supporting_evidence"]:
        print("Supporting evidence: " + ", ".join(value["supporting_evidence"]))
    if value["supersedes"]:
        print("Supersedes: " + ", ".join(value["supersedes"]))
    if value["excluded"]:
        print("Must not be treated as governing:")
        for item in value["excluded"]:
            print(f"  - {item['resource_id']} ({item['reason']}, authority {item['authority']})")
    print("\n--- Non-authoritative diagnostics ---")
    for item in value["diagnostics"]:
        print(f"  {item}")


def _print_evidence_resolution(value: dict[str, Any]) -> None:
    bundle = value["bundle"]
    print(f"Evidence Bundle v{bundle['format_version']}")
    print(f"Original request: {bundle['request']['text']}")
    print(f"Resolution status: {bundle['status']}")
    print(
        "Model assistance: "
        + ("used" if bundle["resolution"]["model_assistance_used"] else "not used")
    )
    print("\nEvidence requirements:")
    for requirement in bundle["requirements"]:
        print(f"- [{requirement['status']}] {requirement['id']}: {requirement['text']}")
    print("\nSelected evidence:")
    if not bundle["evidence"]:
        print("- none")
    for item in bundle["evidence"]:
        text = item.get("statement") or item.get("content") or item.get("excerpt") or ""
        locator = item.get("canonical_locator") or item.get("locator")
        print(
            f"- {item['id']} ({item.get('resource_type')}, "
            f"{item.get('temporal_status')}, {item.get('resolution_role')})"
        )
        print(f"  Locator: {locator}")
        print("  Trust: " + yaml.safe_dump(item.get("trust"), default_flow_style=True).strip())
        print(f"  Excerpt: {str(text).strip()[:500]}")
    print("\nRelationship paths:")
    if not bundle["relationship_paths"]:
        print("- none")
    for path in bundle["relationship_paths"]:
        print(f"- {path['source']} -[{path['type']}]-> {path['target']}")
    print("\nUnmet requirements:")
    if not bundle["unresolved_requirement_ids"]:
        print("- none")
    for requirement_id in bundle["unresolved_requirement_ids"]:
        print(f"- {requirement_id}")
    print("\n--- Non-authoritative operations and diagnostics ---")
    print(f"Operations: {len(value['operations'])}")
    print(f"Provider calls: {value['provider_calls']}")
    print(f"Input/output tokens: {value['input_tokens']}/{value['output_tokens']}")
    for operation in value["operations"]:
        print(f"- {operation['operation']}: {', '.join(operation['result_ids']) or 'no results'}")
    if value["diagnostics"]:
        print("Diagnostics:")
        for diagnostic in value["diagnostics"]:
            print(f"- {diagnostic['kind']}: {diagnostic['code']}")


def main(argv: list[str] | None = None, stdin: BinaryIO | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "init":
            _print(initialize(args.path, args.name))
            return 0
        if args.command == "memory" and args.action == "evaluate":
            factory = None
            v2_factory = None
            if args.planner in {"model", "model-v1"}:
                provider = OpenAINavigationPlannerProvider(model=args.model)
                factory = lambda case: _reuse_provider(provider, case)  # noqa: E731
            elif args.planner == "model-v2":
                provider = OpenAINavigationV2Provider(model=args.model)
                v2_factory = lambda case: _reuse_provider(provider, case)  # noqa: E731
            report = run_evaluation(
                args.corpus,
                real_planner_provider_factory=factory,
                v2_provider_factory=v2_factory,
                repeats=args.repeats,
            )
            paths = write_evaluation_reports(report, args.output_dir)
            _print(report if args.as_json else {"reports": paths, "summary": report["summary"]})
            return 0
        if args.command == "state" and args.action == "bench":
            with tempfile.TemporaryDirectory(prefix="statebench-") as temporary:
                report = run_statebench(
                    args.corpus, args.ground_truth, Path(temporary) / "workspace"
                )
            written = write_statebench_reports(report, args.output_dir)
            print(render_statebench_report(report))
            print(f"JSON report: {written['json']}")
            return 0
        root = resolve_workspace(args.workspace)
        if args.command == "memory" and args.action == "evaluate-workspace":
            factory = None
            v2_factory = None
            if args.planner in {"model", "model-v1"}:
                provider = OpenAINavigationPlannerProvider(model=args.model)
                factory = lambda case: _reuse_provider(provider, case)  # noqa: E731
            elif args.planner == "model-v2":
                provider = OpenAINavigationV2Provider(model=args.model)
                v2_factory = lambda case: _reuse_provider(provider, case)  # noqa: E731
            report = run_workspace_evaluation(
                args.questions,
                root,
                real_planner_provider_factory=factory,
                v2_provider_factory=v2_factory,
            )
            paths = write_evaluation_reports(report, args.output_dir)
            _print(report if args.as_json else {"reports": paths, "summary": report["summary"]})
            return 0
        if args.command == "state" and args.action == "resolve":
            root = resolve_workspace(args.workspace)
            bundle = KnowledgeStateResolver(MemoryNavigationService(root)).resolve(
                StateRequest(
                    args.question,
                    scope=args.scope,
                    topic=args.topic,
                    as_of=args.as_of,
                    lens_id=args.lens,
                )
            )
            if args.format == "json" or args.as_json:
                print(bundle.to_json())
            else:
                _print_resolved_state(bundle.to_dict())
            return 0
        if args.command == "receiver":
            start_receiver(root, args.port, args.pairing_token)
            return 0
        if args.command == "ingest":
            original_name = args.original_name or (
                "stdin.md" if str(args.file) == "-" else args.file.name
            )
            capture_mode = args.capture_mode or (
                "stdin" if str(args.file) == "-" else "file-import"
            )
            metadata = CaptureMetadata(
                source_system=args.source_system,
                capture_mode=capture_mode,
                title=args.title or original_name,
                source_provider=args.source_provider,
                source_product=args.source_product,
                source_surface=args.source_surface,
                external_conversation_id=args.external_conversation_id,
                workspace_id=args.capture_workspace_id,
                project_id=args.project_id,
                source_locator=args.source_locator,
                occurred_at=args.occurred_at,
            )
            if str(args.file) == "-":
                stream = stdin if stdin is not None else sys.stdin.buffer
                content = stream.read()
            else:
                content = args.file.read_bytes()
            value = WorkspaceCaptureService(root).submit(
                CaptureRequest(content, original_name, metadata, args.capture_id)
            )
        elif args.command == "propose":
            value = propose(root, args.source_id, args.model, args.prompt_version)
        elif args.command == "proposals":
            value = (
                list_proposals(root)
                if args.action == "list"
                else proposal_node(root, args.run_id, args.provisional_id)[1]
            )
        elif args.command == "review":
            if args.action == "accept":
                value = review_accept(
                    root,
                    args.run_id,
                    args.provisional_id,
                    node_id=args.node_id,
                    node_type=args.node_type,
                    statement=args.statement,
                    supersedes=args.supersedes,
                    drop_supersedes=args.drop_supersedes,
                    artifact_locator=args.artifact_locator,
                    artifact_description=args.artifact_description,
                )
            else:
                value = review_reject(root, args.run_id, args.provisional_id, args.reason)
        elif args.command == "reviews":
            value = (
                list_reviews(root)
                if args.action == "list"
                else show_review(root, args.run_id, args.provisional_id)
            )
        elif args.command == "index":
            value = str(rebuild_index(root))
        elif args.command == "sources":
            value = (
                list_sources(
                    root,
                    args.source_provider,
                    args.source_product,
                    args.capture_workspace_id,
                    args.project_id,
                )
                if args.action == "list"
                else show_source(root, args.source_id)
            )
        elif args.command == "search":
            value = search(root, args.query, args.node_type)
        elif args.command == "show":
            value = show_node(root, args.node_id)
        elif args.command == "related":
            value = related(root, args.node_id)
        elif args.command == "lenses":
            if args.action == "create":
                value = create_lens(
                    root,
                    args.lens_id,
                    args.title,
                    args.description,
                    args.pin,
                    args.source,
                )
            elif args.action == "list":
                value = list_lens_records(root)
            else:
                value = show_lens(root, args.lens_id)
        else:
            max_results = getattr(args, "max_results", getattr(args, "limit", 5))
            service = MemoryNavigationService(
                root,
                limits=NavigationLimits(max_results=max_results),
            )
            if args.action == "search-sources":
                value = service.search_sources(args.query, args.limit)
            elif args.action == "get-source":
                value = service.get_source(args.source_id)
            elif args.action == "search-knowledge":
                value = service.search_knowledge(args.query, args.limit)
            elif args.action == "get-knowledge":
                value = service.get_knowledge(args.knowledge_id)
            elif args.action == "get-knowledge-history":
                value = service.get_knowledge_history(args.knowledge_id)
            elif args.action == "list-lenses":
                value = service.list_lenses(args.query, args.limit)
            elif args.action == "read-lens":
                value = service.read_lens(args.lens_id)
            elif args.action == "follow-provenance":
                value = service.follow_provenance(args.resource_id)
            elif args.action == "resolve":
                question = args.request_option or args.question
                request = KnowledgeRequest(
                    question,
                    tuple(args.requirement),
                    tuple(args.start),
                    args.lens,
                    args.temporal,
                )
                resolved = EvidenceResolver(
                    service,
                    config=EvidenceResolverConfig(max_candidates=args.max_results),
                ).resolve(request)
                if args.format == "json" or args.as_json:
                    print(resolved.bundle.to_json())
                else:
                    _print_evidence_resolution(resolved.to_dict())
                return 0
            elif args.action == "answer":
                config = ControllerConfig(
                    max_steps=args.max_steps,
                    max_results=args.max_results,
                    max_context_chars=args.max_context_chars,
                )
                if args.planner in {"model", "model-v1"}:
                    value = ModelNavigationController(
                        service,
                        OpenAINavigationPlannerProvider(model=args.model),
                        config,
                    ).answer(args.question)
                elif args.planner == "model-v2":
                    value = NavigationControllerV2(
                        service,
                        OpenAINavigationV2Provider(model=args.model),
                        NavigationV2Config(
                            max_steps=args.max_steps,
                            max_results=args.max_results,
                            max_context_chars=args.max_context_chars,
                        ),
                    ).answer(args.question)
                else:
                    value = NavigationController(service, config).answer(args.question)
            else:
                value = PassiveSearchBaseline(service, max_results=args.max_results).answer(
                    args.question
                )
        if args.command == "sources" and args.action == "show":
            _print_source(value, args.as_json)
        else:
            _print(value, args.as_json)
    except (
        OSError,
        ReceiverError,
        RuntimeError,
        WorkspaceError,
        ValidationError,
        yaml.YAMLError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0

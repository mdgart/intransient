from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from intransient_distill.evidence_resolver import (
    EvidenceResolver,
    GenericContextExporter,
    KnowledgeRequest,
    ReferenceEvidenceConsumer,
)
from intransient_distill.navigation import MemoryNavigationService, NavigationLimits
from intransient_distill.navigation_eval import build_workspace, load_corpus

CORPUS = Path(__file__).with_name("corpus.yaml")


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline Evidence Resolver demo helper")
    commands = parser.add_subparsers(dest="command", required=True)
    initialize = commands.add_parser("init")
    initialize.add_argument("workspace", type=Path)
    consumers = commands.add_parser("consumers")
    consumers.add_argument("workspace", type=Path)
    args = parser.parse_args()

    if args.command == "init":
        build_workspace(load_corpus(CORPUS), args.workspace)
        print(args.workspace)
        return 0

    service = MemoryNavigationService(args.workspace, limits=NavigationLimits(max_results=20))
    result = EvidenceResolver(service).resolve(
        KnowledgeRequest(
            "Who owns the September release?",
            starting_resource_ids=("decision-release-owner",),
        )
    )
    rendered = ReferenceEvidenceConsumer().render(result.bundle)
    exported = GenericContextExporter().export(result.bundle)
    print(
        json.dumps(
            {
                "bundle_sha256": hashlib.sha256(exported.encode("utf-8")).hexdigest(),
                "reference_renderer": rendered,
                "context_exporter_content_type": GenericContextExporter.content_type,
                "context_exporter_preserved_bundle": exported == result.bundle.to_json(),
                "resolver_depends_on_consumers": False,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

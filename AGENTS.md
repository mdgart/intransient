# Intransient repository instructions

## Authoritative scope

This repository builds Intransient: an AI-native, Obsidian-style project memory
that:

1. captures internal and external project interactions;
2. distills reviewable discussions, decisions, specifications, and artifacts;
3. connects those records into a navigable knowledge network;
4. explores the network before producing new work; and
5. registers new knowledge and artifacts after producing work.

The knowledge network is the AI's durable project memory, not merely a graph
visualization.

## Hard separation from other projects

Do not import, copy, merge, or design around portable-binding-spike or any
action-binding/conformance project. Certificates, action receipts, gateways,
Faramesh, GitHub Safe Outputs, and binding portability are out of scope.

Do not invent a shared substrate between these projects. They may use
embarrassingly incompatible formats. Reconsider integration only after separate
empirical validation and an explicit project decision.

## Current phase

The current phase is the distillation spike described in
docs/DISTILLATION_SPIKE.md.

Until that spike is evaluated:

- do not build the web UI;
- do not build provider connectors or synchronization;
- do not select or introduce a graph database;
- do not design a shared event schema;
- do not add a broad production architecture;
- do not expand the initial ontology; and
- do not treat a polished demonstration as evidence of distillation quality.

## Product invariants

- Filesystem-first, graph-index second. Human-readable files are the source of
  truth; a search or graph index must be rebuildable.
- Project knowledge belongs to the project and its users, not to an AI provider.
  ChatGPT, Claude, Codex, and future agents must use the same provider-neutral
  Intransient workspace boundary.
- Keep raw source events separate from distilled project knowledge.
- Record capture mode as automatic, agent-reported, or imported; never
  misrepresent an agent summary as a complete automatic capture.
- Do not commit raw conversations or imported private documents by default.
- An AI extraction starts as proposed and never silently becomes project truth.
- Knowledge review states are proposed, confirmed, rejected, and superseded.
- Record whether a claim is explicit-in-source or inferred. Do not use numeric
  confidence scores.
- Initial node types are discussion, decision, spec, and artifact.
- Initial semantic relationships are derived_from and supersedes.
- Every promoted node must retain precise source provenance.
- Every artifact record must include a durable locator and human-readable
  description.
- Superseded knowledge remains accessible but must not be presented as current.

## Evaluation discipline

- Write human labels before inspecting distiller output.
- Compare distiller output with those labels; do not grade from memory.
- Treat week-one results as qualitative error discovery, not statistically
  meaningful precision claims.
- Believable false decisions are the primary kill signal.
- Include a cold-start control when evaluating whether project memory improves
  downstream work.
- Record error classes and examples, including missed decisions, invented
  decisions, duplicate nodes, incorrect supersession, and lost provenance.

## Change discipline

- Read this file, docs/PRODUCT_BRIEF.md, docs/SOURCES_AND_CONNECTORS.md, and
  docs/DISTILLATION_SPIKE.md before proposing architecture or code.
- Keep each branch and pull request focused on one explicit outcome.
- Preserve user-authored corpus text verbatim.
- Never change ground-truth labels merely to make a distiller score better.
- When a product decision changes, document what it supersedes.
- If a request appears to conflict with these instructions, stop and surface the
  conflict before changing scope.

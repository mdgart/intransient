# Intransient

Intransient is an AI-native project memory: a durable, human-readable network of
discussions, decisions, specifications, and artifacts that an AI explores before
working and updates after working.

The repository is currently in the distillation-spike phase. The first question
is not whether we can render a graph. It is whether an AI can reliably promote
useful knowledge from real project conversations without turning speculation
into project truth.

## Current scope

- Preserve source discussions as immutable evidence.
- Distill reviewable knowledge proposals with source provenance.
- Support four initial node types: discussion, decision, spec, and artifact.
- Support confirmed knowledge, rejection, and supersession.
- Evaluate extraction quality on pre-labeled real conversations.

## Explicitly out of scope

- The portable-binding and conformance experiments
- Action certificates, receipts, gateways, Faramesh, and GitHub Safe Outputs
- A production web application
- A graph database or elaborate ontology
- Automatic promotion of AI inferences to confirmed knowledge

## Repository map

- [AGENTS.md](AGENTS.md): durable instructions and scope guardrails
- [Product brief](docs/PRODUCT_BRIEF.md): authoritative product definition
- [Sources and connectors](docs/SOURCES_AND_CONNECTORS.md): cross-provider
  ingestion, access, storage, and privacy model
- [Distillation spike](docs/DISTILLATION_SPIKE.md): the first empirical test
- [Seed corpus](eval/corpus/001-planning-exchange.md): initial smoke-test input
- [Ground truth](eval/ground-truth/001-planning-exchange.yaml): labels written
  independently of a distiller output

## Status

Phase 0: authoritative handoff established. No application architecture or
implementation has been selected.

# Sources and connectors

## Purpose

Intransient is the provider-neutral memory shared by people and the AI tools
working on a project. ChatGPT, Claude, Codex, and future agents should not need
to exchange private memory with one another. They read from and contribute to
the same Intransient workspace.

Project knowledge belongs to the project and its users, not to the AI provider
that happened to create it.

This document defines the intended ingestion and access model. The minimal
capture submission contract and an explicitly activated ChatGPT Chromium
technical preview are implemented. Other provider-specific connector work still
requires its own explicit scope and authorization.

The implemented minimal source metadata and adapter submission boundary are
defined in [Provider-neutral capture foundation](CAPTURE_FOUNDATION.md). That
foundation does not implement any provider-specific connector.

## Core model

An Intransient workspace has three relevant classes of data:

1. **Source records:** Original or imported interactions and documents retained
   as evidence.
2. **Reviewed knowledge:** Confirmed discussions, decisions, specifications, and
   artifacts derived from source records.
3. **Artifact references:** Durable locators and descriptions for resources that
   normally remain in their system of origin.

Every AI client and external connector uses the same workspace boundary:

1. add or synchronize source material;
2. retrieve current reviewed knowledge;
3. record a new interaction;
4. propose knowledge changes; and
5. register artifacts.

Provider-specific formats stop at the connector boundary. The knowledge model
must not depend on a ChatGPT-, Claude-, Codex-, or GitHub-specific transcript
shape.

## How users add sources

The eventual web application has an **Add source** flow. A user:

1. chooses a source type;
2. authorizes it or selects a local import;
3. limits access to specific projects, folders, repositories, channels, or
   conversations;
4. previews what will be captured;
5. chooses a capture and retention policy; and
6. starts the import or synchronization.

The workspace shows synchronization status, scope, capture mode, errors, and
the number of knowledge proposals awaiting review.

### AI tools

Where a platform supports the necessary extension or tool mechanism, the user
configures an Intransient skill, plugin, MCP connection, hook, or agent wrapper.
The integration lets the AI retrieve context before work and contribute source
records, proposals, and artifacts afterward.

The product must not assume that every platform exposes full conversation
history or reliable lifecycle hooks. Integrations may have different capture
guarantees, and the UI must make those guarantees visible.

### External systems

Potential connector categories include:

- Git repositories, issues, pull requests, and discussions;
- document and file stores;
- chat and collaboration systems;
- ticket and project-management systems;
- email;
- local folders and Obsidian vaults; and
- web pages and external documentation.

Connector breadth is not an initial success criterion. New connectors should be
added only after the distillation spike establishes that imported material can
be converted into useful reviewed knowledge.

### Manual import

Manual ingestion is the first practical path and the fallback for sources
without reliable integration support. Users may:

- upload documents or exports;
- paste a conversation;
- submit a resource URL;
- place files in a watched folder; or
- run a future command-line import.

Illustrative commands, not a committed CLI contract:

    intransient import conversation-export.zip
    intransient import ./project-documents/
    intransient add https://example.com/design-document

The distillation spike may remain simpler: a folder of Markdown transcripts
whose filenames are source identifiers.

## Capture modes

Each source record identifies how it entered the workspace.

| Capture mode | Meaning |
| --- | --- |
| automatic | A trusted platform hook or connector captured the interaction |
| agent-reported | An AI client submitted the interaction through its configured tools |
| imported | A user, scheduled import, or batch process added it later |

Capture mode is provenance, not model confidence. It describes the collection
mechanism and must never be used to silently confirm an extracted claim.

An agent-generated summary of a conversation must not be represented as a
complete automatic capture of the original conversation.

## Provider-neutral source record

Connector outputs eventually need a small provider-neutral record. The exact
schema remains undecided, but the required semantics are:

- stable workspace-local identifier;
- source system and connector identity;
- provider-specific external identifier when available;
- original resource locator;
- capture mode;
- occurrence and capture timestamps;
- participants or authors when available;
- content or a private content locator;
- content hash or version when available;
- source permissions and visibility;
- media or document type; and
- parent thread, conversation, document, or artifact relationship.

The original source must remain distinguishable from normalized text and from
AI-generated summaries.

The implemented local foundation separates the immutable content blob from the
capture record. Identical bytes are stored once by content hash, but every
authorized source association remains a separate capture when its provider,
product, workspace/project, connector, or other normalized provenance differs.
This is expected when ChatGPT, Claude, Codex, manual ingestion, or multiple
workspaces legitimately reference the same material. Capture metadata is not
silently merged. Explicit, auditable provenance amendments require a future
design.

This record belongs to Intransient only. It must not be shared with the
portable-binding or conformance experiments.

## AI access boundary

AI clients should eventually reach Intransient through a provider-neutral API,
with MCP as one possible later integration surface where supported. The Active
Memory Navigation spike now implements the bounded local read-side service and
CLI needed to validate the abstraction; it does not implement an MCP, HTTP, or
hosted protocol.

The conceptual operations are:

| Operation | Purpose |
| --- | --- |
| find_knowledge | Search confirmed project knowledge |
| explore_related | Traverse relationships from known nodes |
| get_project_context | Build task-relevant context and a context manifest |
| record_interaction | Preserve a new source interaction |
| propose_knowledge | Submit reviewable nodes and relationships |
| register_artifact | Add a resource locator, description, and provenance |

These names describe product capabilities, not a frozen protocol. The spike's
implemented operations are `search_sources`, `get_source`, `search_knowledge`,
`get_knowledge`, `list_lenses`, `read_lens`, and `follow_provenance`. They are
provider-neutral local interfaces and may be adapted behind a future protocol
without changing canonical storage.

## Ingestion pipeline

1. A connector or import receives provider-specific content.
2. Intransient preserves or references the original source.
3. The connector creates a provider-neutral source record.
4. The distiller proposes knowledge nodes and relationships.
5. A human confirms, edits, merges, rejects, or supersedes proposals.
6. Confirmed knowledge becomes available to every authorized AI client.
7. Later work records which knowledge it consumed in a context manifest.

Imported statements do not become project truth merely because a connector
successfully synchronized them.

## Storage and privacy

### Repository and local mode

Confirmed knowledge may be stored as human-readable Markdown and committed to a
private or public repository according to the user's policy.

Raw conversations and imported documents must not be committed by default.
They may contain credentials, private discussions, personal data, or licensed
content. They should remain in a private local store, encrypted storage, or
their original system, with the repository retaining only the authorized
knowledge, locators, hashes, and provenance.

A generated SQLite search or graph index should normally be excluded from Git
because it can be rebuilt.

### Hosted and team mode

A future hosted deployment may use:

- a relational database for metadata, relationships, review state, and access
  control;
- object storage for permitted raw documents and snapshots;
- search and embedding indexes for discovery; and
- optional Git synchronization for confirmed Markdown knowledge.

The same provider-neutral AI boundary should work with local or hosted storage.
Hosted versus local-first packaging remains an open product decision.

## Permissions

Connecting a source does not grant every agent access to all of its content.

The eventual system must preserve:

- source-level and workspace-level access restrictions;
- connector authorization scope;
- the visibility of derived knowledge;
- deletion and retention policy; and
- the identity of the user or agent that added or reviewed content.

Permission semantics require a separate design after the distillation spike.
Until then, test material must be explicitly authorized and free of secrets.

## Artifact handling

Artifacts normally remain in the system where they were created. An
Intransient artifact node stores:

- a durable locator;
- a human-readable description;
- source and media type;
- version or content hash when available;
- the discussion, decision, or specification that produced it; and
- the interaction or agent that registered it.

Local files may be stored directly when appropriate. External documents,
repositories, pull requests, designs, datasets, and deployments are generally
referenced rather than duplicated.

## Cross-provider acceptance demonstration

The first meaningful integration demonstration should prove:

1. a discussion from one AI tool is imported into an Intransient workspace;
2. the distiller proposes a decision with source provenance;
3. a human confirms it;
4. a different AI tool retrieves that confirmed decision;
5. the second tool creates an artifact based on it; and
6. Intransient registers the artifact and links it back to the decision.

This demonstrates portable project knowledge without requiring AI providers to
share their private memory implementations.

## Delivery sequence

The intended sequence is:

1. Markdown transcript corpus for the distillation spike;
2. manual file and conversation import;
3. minimal provider-neutral source record;
4. review and confirmed-knowledge persistence;
5. provider-neutral AI access boundary;
6. one Codex integration;
7. a second AI-provider integration proving portability;
8. external document connectors; and
9. hosted synchronization and collaboration.

Each step must earn the next. Connector breadth and UI polish must not hide a
distiller that produces unreliable knowledge.

The browser preview architecture, security boundary, setup, and honest capture
limitations are documented in [Browser capture](BROWSER_CAPTURE.md).

Skills and agents are planned to connect to governed
[Knowledge Lenses](KNOWLEDGE_LENS.md), not copied documents or unreviewed
browser captures.

## Open decisions

- Whether MCP, HTTP, or a local SDK is the primary first boundary
- Raw-source retention defaults
- Encryption and key ownership
- Hosted versus local-first packaging
- Connector synchronization frequency
- Deletion propagation
- Permission inheritance
- Versioning and conflict resolution

These decisions should not be frozen during the current spike.

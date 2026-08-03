# Intransient product brief

## Product definition

Intransient is a shared, durable memory for people and AI working on a project.
It captures discussions and external interactions, distills reviewable project
knowledge, connects documents and artifacts, and lets an AI traverse that
network before performing new work.

A useful shorthand is:

> Obsidian for structure, Git for history, and an AI collaborator that remembers
> why everything exists.

## Problem

Project knowledge is fragmented across chats, documents, repositories, tickets,
emails, and generated artifacts. AI assistants usually receive only the current
prompt or a shallow retrieval result. They can miss prior decisions, repeat
discarded proposals, contradict current specifications, and lose the provenance
of generated work.

Saving every interaction does not solve this. It creates a larger search
problem. The difficult part is deciding what should become durable knowledge,
deduplicating it, preserving its source, and recognizing when new information
supersedes old information.

## Product promise

Before substantial work, the AI explores relevant current knowledge and records
what context it consumed. After work, it records the interaction, registers any
artifact, and proposes knowledge changes for review.

The system should be able to answer:

- What do we currently believe or intend?
- Where was that decided?
- What did this decision supersede?
- Which specification governs this artifact?
- Why does this artifact exist?
- What context did the AI use to create it?

## Shared cross-provider memory

Intransient is the provider-neutral workspace shared by people and their AI
tools. ChatGPT, Claude, Codex, and future agents should retrieve from and
contribute to the same reviewed project knowledge rather than relying on
provider-specific private memory.

Users add material through AI integrations, external-system connectors, manual
imports, and eventually watched folders or scheduled synchronization. Every
source records whether it was captured automatically, reported by an agent, or
imported later.

Provider-specific formats stop at the connector boundary. They are normalized
into source records, distilled into reviewable proposals, and made available to
other authorized AI clients only after review.

The detailed ingestion, storage, privacy, and cross-provider acceptance model is
defined in [Sources and connectors](SOURCES_AND_CONNECTORS.md).

## Core loop

1. **Capture:** Preserve a conversation, imported interaction, or artifact event
   as source evidence.
2. **Distill:** Propose decisions, specifications, artifacts, and relationships.
3. **Review:** A human confirms, edits, rejects, merges, or supersedes proposals.
4. **Explore:** Before new work, the AI traverses relevant confirmed knowledge.
5. **Create:** The AI produces a response, document, specification, or artifact.
6. **Register:** The system records outputs, provenance, and proposed knowledge
   updates.

## Two layers

### Source layer

An append-only record of what happened:

- conversations and messages;
- imported emails, tickets, and documents;
- tool or file events;
- artifact creation; and
- review actions.

Source records are evidence. Their presence does not mean every statement is a
decision or current truth.

### Knowledge layer

The reviewed interpretation of what the project currently knows:

- discussions;
- decisions;
- specifications; and
- artifacts.

Knowledge nodes retain links to their source evidence and their review and
supersession history.

## Initial knowledge model

### Node types

| Type | Meaning |
| --- | --- |
| discussion | A source interaction or a coherent discussion derived from it |
| decision | A reviewed choice that constrains or directs future work |
| spec | A reviewed description of required behavior, structure, or evaluation |
| artifact | A resource produced or referenced by the project |

### Relationships

| Relationship | Meaning |
| --- | --- |
| derived_from | The source evidence or knowledge from which a node originated |
| supersedes | New knowledge that replaces an older conclusion or requirement |

Generic navigation links may be added later, but relationship types should earn
their way into the ontology through observed need.

### Review state

- proposed
- confirmed
- rejected
- superseded

### Derivation mode

- explicit-in-source
- inferred

Numeric model confidence is intentionally excluded.

## Artifact registration

Artifacts stay in the systems where they belong. An artifact node records:

- a durable resource locator;
- a human-readable description;
- its media or resource type when known;
- its source discussion or specification;
- the decision or work that produced it; and
- an optional content hash or version identifier.

Examples include a repository, pull request, local file, Google Doc, Figma
design, report, dataset, or deployed URL.

## Storage direction

The intended direction is filesystem-first and graph-index second:

- Markdown plus structured frontmatter for durable knowledge;
- original files or durable locators for artifacts;
- an initially local index, likely SQLite, for traversal and full-text search;
- optional embeddings for discovery, never as the only representation; and
- an index that can be rebuilt from source files.

This is a direction, not an authorization to build the storage layer before the
distillation spike passes.

## Envisioned human experience

The eventual web application has three working areas:

1. a project/sidebar area for recent discussions, decisions, specs, artifacts,
   and search;
2. a central chat, document, graph, or timeline workspace; and
3. a context panel showing sources, related nodes, state, provenance, and
   supersession history.

The review inbox is more important than a sophisticated graph canvas. It lets a
user confirm, edit, reject, merge, or supersede AI proposals without allowing
AI inference to silently become project truth.

The application also includes a **Sources** area where users add integrations
or imports and inspect authorization scope, capture mode, synchronization
status, errors, and pending knowledge proposals.

## Envisioned AI behavior

### Before working

The AI should:

1. identify the relevant project area;
2. traverse connected confirmed decisions and specifications;
3. exclude rejected and superseded knowledge by default;
4. inspect relevant source discussions and artifacts when necessary; and
5. emit a context manifest listing what it used and ignored.

### After working

The AI should:

1. preserve the interaction as source evidence;
2. register new documents and artifacts;
3. propose new or changed knowledge;
4. identify possible duplicates or supersession;
5. preserve provenance; and
6. route uncertain interpretation to human review.

## Initial user

The first user is a developer or technical product lead using several AI tools
across a long-running software project. The first deployment should be
dogfooded on Intransient itself.

## Differentiation

Graph visualization, vector search, and chat history already exist separately.
The differentiating behavior is:

- explore durable project knowledge before working;
- update it after working;
- distinguish source events from confirmed interpretations;
- preserve provenance and supersession; and
- register artifacts as first-class resources in the same network.

## Authoritative decisions

1. Distillation quality is the first empirical risk.
2. Begin with four node types and two semantic relationships.
3. Do not use numeric model confidence.
4. AI-generated knowledge requires an explicit review lifecycle.
5. Use filesystem-first storage with a rebuildable graph/search index.
6. Pre-label evaluation conversations before observing model output.
7. Evaluate memory-assisted work against a cold-start control.
8. Keep this product independent from portable-binding and conformance work.
9. Treat Intransient as the provider-neutral shared memory for multiple AI
   clients.
10. Preserve capture mode and source permissions as provenance.
11. Do not commit raw private conversations or imported documents by default.
12. A Knowledge Lens is a living, governed sub-network of Intransient knowledge
    that can be connected to a skill or agent; this term supersedes Knowledge
    View and Memory Lens. See [Knowledge Lens](KNOWLEDGE_LENS.md).

## Not yet decided

- Programming language and web framework
- Exact Markdown schema
- SQLite versus another initial index
- Model provider
- Hosted versus local-first packaging
- Collaboration and permission model
- Final graph visualization library

These decisions should follow evidence from the distillation spike rather than
precede it.

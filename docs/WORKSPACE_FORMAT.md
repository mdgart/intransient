# Intransient workspace format version 1

## Directory layout

```text
workspace.yaml
.gitignore
sources/
  raw/
  discussions/
proposals/
reviews/
knowledge/
  discussion/
  decision/
  spec/
  artifact/
lenses/
.cache/
  index.sqlite
  provider-responses/
  receiver.json
```

`.cache/` is disposable. All other directories contain canonical source,
proposal, review, or confirmed-knowledge records. The workspace `.gitignore`
ignores `.cache/` and provider raw-response filenames, but not canonical data.
`receiver.json` is noncanonical pairing state, must remain ignored, and uses
owner-only permissions where the operating system supports them.

## Workspace manifest

`workspace.yaml` contains:

```yaml
format_version: 1
name: My Project
created_at: 2026-08-01T12:00:00+00:00
workspace_id: workspace-<uuid>
```

## Sources

Imported file or standard-input bytes are preserved exactly in an immutable
content blob at the relative `raw_locator` recorded in the normalized
discussion. A blob is identified by its SHA-256 hash and identical bytes are
stored only once. Multiple capture discussions may reference that blob while
retaining distinct provider, product, workspace, project, or source provenance.
Standard-input imports use
`stdin.md` as the original filename unless `--original-name` supplies a safe
`.md` or `.txt` name. Canonical discussions use YAML frontmatter followed by one
or more `# Document N` sections:

```markdown
---
format_version: 1
capture_schema_version: 1
id: discussion-example
type: discussion
content_sha256: <hash-of-original-bytes>
original_filename: conversation.md
content_type: text/markdown
source_system: chatgpt
capture_mode: file-import
captured_at: 2026-08-01T12:00:00+00:00
imported_at: 2026-08-01T12:00:00+00:00
workspace_id: workspace-<uuid>
source_provider: OpenAI
source_product: ChatGPT
source_surface: browser-chat
external_conversation_id: optional-external-id
source_locator: https://example.com/conversation
capture_scope: currently-loaded-dom
completeness_status: unknown
collection_method: dom-snapshot
completeness_basis: loaded-dom-only
message_count: 2
message_role_counts:
  user: 1
  assistant: 1
  other: 0
title: Conversation title
locator: intransient://discussion-example
raw_locator: sources/raw/sha256-<hash-of-original-bytes>
---

# Document 1

Original discussion text.
```

No absolute import path is stored. Existing raw sources and their locators
remain valid. A valid existing Intransient envelope keeps its supplied
discussion ID. Other capture IDs are deterministically derived from the content
hash and normalized capture metadata; the generated capture timestamp is not
part of identity. SQLite derives a many-captures-to-one-blob index from these
canonical files and lazily rebuilds older indexes that lack the blob table.
Capture Envelope v1 and its duplicate rules are defined in
[Provider-neutral capture foundation](CAPTURE_FOUNDATION.md).
The six coverage fields are optional as one atomic set. Older sources omit them
and remain valid. SQLite indexes them through lazy rebuild without rewriting
canonical discussions.

## Proposal runs

Each `proposals/<run-id>.yaml` record contains format and run IDs, source ID and
hash, provider/model/prompt/schema provenance, creation time, optional response
ID, and the validated frozen-schema proposal nodes. Nodes remain `proposed`.
Files are immutable. Optional raw provider responses live only beneath the
ignored `.cache/provider-responses/` directory.

## Review records

`reviews/<run-id>--<provisional-id>.yaml` records exactly one immutable human
outcome: `accepted`, `accepted-with-edits`, or `rejected`. It records review
time, `reviewed_by: human`, the source and proposal identities, rejection reason
when applicable, and every explicit acceptance override.

## Confirmed knowledge

Confirmed nodes are stored as `knowledge/<type>/<id>.md`. Their version 1
frontmatter is human-readable and contains the complete review provenance:

```markdown
---
format_version: 1
id: decision-example
type: decision
state: confirmed
statement: Use SQLite for the prototype.
derivation: explicit-in-source
confirmed_at: 2026-08-01T12:00:00+00:00
confirmed_by: human
source_ids:
  - discussion-example
source_sha256: <hash-of-original-source-bytes>
proposal:
  run_id: run-example
  provisional_id: decision-proposed
  provider: openai
  model: gpt-5.6
  prompt_version: distillation-v2
  schema_version: "0.1"
relationships:
  - type: derived_from
    target: discussion-example
evidence:
  - source_id: discussion-example
    document: 1
    text: Use SQLite for the prototype.
artifact: null
---

# Use SQLite for the prototype.

Confirmed project decision.
```

Artifact nodes replace `artifact: null` with `durable_locator` and
`description`. Non-artifact nodes cannot retain artifact details. Numeric
confidence is not part of the format.

## Knowledge Lenses

The Active Memory Navigation spike adds canonical, human-readable lens records
at `lenses/<lens-id>.yaml`:

```yaml
format_version: 1
id: lens-project-release
type: knowledge-lens
title: Project release strategy
description: Governed release constraints for the project.
created_at: 2026-08-07T12:00:00+00:00
created_by: human
pinned_knowledge_ids:
  - spec-pilot-rollout
  - spec-rollback-window
source_ids:
  - discussion-release-planning
```

Lens IDs are stable and workspace-local. Creation is explicit and refuses to
overwrite an existing lens. Every pin must resolve to a canonical confirmed
knowledge node, and every optional source reference must resolve to a canonical
source. Pending and rejected proposals are not valid lens members. A malformed
or dangling lens aborts index rebuild instead of silently disappearing.

The SQLite index derives lens summaries and membership tables from these YAML
files. Deleting and rebuilding the index does not rewrite a lens or change its
observable membership.

## Derived SQLite index

`.cache/index.sqlite` contains sources and their capture provenance, confirmed
nodes, relationships, artifacts, lens membership, derived search text,
canonical relative paths, and content hashes.
It is never authoritative. `intransient index rebuild` validates every
canonical discussion, knowledge, and lens file, builds a temporary database,
and atomically replaces the old index. Older MVP indexes missing capture or
navigation tables are detected and rebuilt automatically. A malformed
canonical file aborts the rebuild with its path and an actionable error.

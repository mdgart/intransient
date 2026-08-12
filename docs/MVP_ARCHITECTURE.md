# Local-first MVP architecture

## Purpose and boundary

The first Intransient MVP is one local CLI workflow:

```text
ingest source
→ retain immutable discussion
→ distill proposed nodes
→ human accept/reject/edit
→ persist confirmed Markdown knowledge
→ rebuild SQLite relationship index
→ search/show/browse
```

Markdown and YAML files are canonical. SQLite is a disposable index rebuilt
entirely from those files. The MVP does not include a web UI, hosted service,
connector framework, MCP server, graph visualization, authentication, automatic
watcher, autonomous capture, or multi-user database.

The browser-capture technical preview adds an explicitly user-triggered source
entry path without changing the knowledge lifecycle:

```text
Chromium popup → loopback receiver → CaptureRequest → WorkspaceCaptureService
```

The Evidence Resolver checkpoint reframes the read-only path over the same
trusted records:

```text
canonical sources + confirmed knowledge + explicit lenses
→ rebuildable SQLite search and relationship traversal
→ deterministic EvidenceResolver
→ versioned EvidenceBundle
→ independent external-model or reference consumers
```

This path cannot confirm proposals or mutate confirmed knowledge. The resolver
does not compose an authoritative user-facing answer. Diagnostics and operations
remain outside the bundle supplied as trusted context.

## Components

- `intransient` is the product CLI and human-review interface.
- `workspace.yaml` marks a workspace and records stable workspace identity.
- `sources/raw/` preserves imported bytes; `sources/discussions/` holds
  Capture Envelope v1 metadata and normalized transcripts accepted by the
  frozen distillation input boundary.
- `proposals/` contains immutable validated proposal runs.
- `reviews/` contains immutable human review actions.
- `knowledge/` contains confirmed Markdown nodes grouped by the four frozen
  node types.
- `lenses/` contains explicit, human-created Knowledge Lens YAML records that
  pin confirmed knowledge and may reference canonical sources.
- `.cache/index.sqlite` and `.cache/provider-responses/` are derived or debug
  data and may be deleted.
- `intransient-distill` remains available as the evaluation harness.
- `intransient receiver start` is a loopback-only, pairing-token-protected HTTP
  adapter into `WorkspaceCaptureService`.
- `browser-extension/` is a no-build Manifest V3 technical preview with one
  ChatGPT adapter. It creates source captures only.
- `MemoryNavigationService` exposes bounded source, confirmed-knowledge, lens,
  and provenance operations behind a provider-neutral internal boundary.
- `NavigationController` is a deterministic five-step experimental planner;
  `PassiveSearchBaseline` is its one-search comparison control.
- `ModelNavigationController` is an optional, provider-neutral, bounded planner
  loop over the same read-only tools. Committed tests use a deterministic fake
  provider and do not make a model call.
- The memory dogfood harness runs labeled cases in batch and emits disposable
  JSON and Markdown reports, including per-category metrics and lens telemetry.

Live proposal generation reuses `distillation-v2`, schema v1, canonical
document locators, the existing provider protocol, and fail-closed validation.
One invocation sends exactly one normalized source discussion plus the selected
prompt and schema. It does not send ground truth, confirmed knowledge, review
records, unrelated discussions, or local paths.

## Durability sequence

Canonical files are written to a temporary sibling, flushed, and atomically
replaced. Ingestion and acceptance refresh the index only after the durable file
write completes. If refresh fails, the canonical record remains intact and the
CLI directs the user to run `intransient index rebuild`.

Proposal and review filenames are unique and never overwritten. Raw imports are
content-addressed by byte hash, while capture records have independent,
retry-stable identities. Reimporting identical bytes with identical normalized
provenance returns the existing capture. Different provenance creates a new
capture pointing to the existing immutable blob. Reusing an explicit capture
identity with different bytes or immutable fields fails without mutation.

## Machine and agent safety contract

- AI may ingest sources and generate proposals.
- AI may search and browse confirmed knowledge.
- AI may display proposals for review.
- AI must never mark its own proposal confirmed.
- Only an explicit human `intransient review accept` command crosses
  `proposed → confirmed`.
- Source events and proposal runs are immutable.
- Rejections remain auditable.
- SQLite can always be discarded and rebuilt.
- Artifact registration confirms that a resource exists and has a role; it does
  not attest that its contents are correct or safe.

The provider never invokes or simulates a review command. Human review remains
the trust boundary.

## Known MVP limitations

- Imports accept local `.md` and `.txt` files or exact bytes piped through
  standard input.
- Search uses simple case-insensitive SQLite substring matching, without
  embeddings, ranking, or fuzzy semantic matching.
- Workspaces are single-user and local; permissions and concurrent editing are
  not implemented.
- There is no background capture, synchronization, or connector lifecycle.
- Browser capture is developer-installed and explicitly activated. Loaded-
  message capture remains available; reachable active-branch collection is
  experimental and not provider-complete.
- Knowledge Lenses support explicit pins only. Dynamic rules, autonomous lens
  evolution, permissions, and skill bindings are not implemented.
- Navigation uses ranked substring/token matching, not embeddings or a learned
  policy. The controller is an experimental validation aid, not a production
  agent runtime.
- There is no provenance-amendment or mutable metadata-merge operation.
- Stable confirmed IDs are human-controlled but workspace-local.
- The CLI does not merge proposals automatically or infer missing supersession
  targets.

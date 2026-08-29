# Intransient repository instructions

## Purpose of this file

This file contains repository-wide instructions for coding agents working on
Intransient.

Keep it focused on durable product boundaries, architectural invariants, safety
rules, validation requirements, and working conventions. Temporary PR
requirements belong in the task prompt or a milestone document, not here.

If an explicit product decision changes these instructions, update this file and
the relevant documentation deliberately. Do not silently work around outdated
instructions.

## Authoritative product scope

Intransient is a portable, governed knowledge layer for authorized activity
across AI tools. It supplies consuming models and tools with correct, complete,
source-backed evidence; it is not another AI chat destination.

It is intended to:

1. capture authorized interactions from connected AI products and imported
   sources;
2. retain immutable source material and its provenance;
3. distill reviewable discussions, decisions, specifications, and artifacts;
4. require human review before proposed knowledge becomes confirmed;
5. connect confirmed records into a navigable knowledge network;
6. resolve confirmed knowledge into portable evidence bundles that AI tools can
   consume while composing their own answers;
7. record supersession instead of silently rewriting project history; and
8. connect skills and agents to governed portions of the knowledge network
   through Knowledge Lenses.

Intransient does not promise invisible or universal capture. It captures activity
only from sources the user has explicitly connected, invoked, shared, or
authorized.

The knowledge network is durable memory, not merely a graph visualization.

## Hard separation from other projects

Do not import, copy, merge, or design around `portable-binding-spike` or any
action-binding or conformance project.

Certificates, action receipts, gateways, Faramesh, GitHub Safe Outputs, and
binding portability are out of scope.

Do not invent a shared substrate between these projects. They may use
deliberately incompatible formats. Reconsider integration only after separate
empirical validation and an explicit documented product decision.

## Current status

The following foundations have been implemented:

* Distillation prompt v1.
* Distillation prompt v2.
* Distillation schema v1.
* Evaluation corpus and frozen ground truth.
* Local-first Intransient workspace.
* Immutable raw-source ingestion.
* Normalized discussion documents.
* Proposed-node generation.
* Explicit human accept, edit, and reject review.
* Confirmed Markdown knowledge.
* Rebuildable SQLite indexing.
* Search, show, source, proposal, review, and relationship browsing.
* File, stdin, and clipboard ingestion.
* Capture Envelope v1.
* Immutable content blobs separated from capture records.
* A shared `CaptureRequest` and `CaptureSink` connector boundary.
* The explicit ChatGPT browser-capture preview.
* An explicit, human-governed Knowledge Lens v1 format.
* Bounded provider-neutral memory navigation tools.
* A deterministic active-navigation controller and passive-search comparison
  harness.
* A 30-case sanitized memory-navigation dogfood corpus and batch evaluator.
* An optional provider-neutral model-planner boundary with deterministic fake
  provider coverage.
* Privacy-safe evaluation against an existing local workspace.
* An experimental deterministic Knowledge State Resolver and the 49-case
  StateBench comparison, kept as a product-decision experiment rather than an
  approved architecture. See `docs/AUTHORITATIVE_STATE_DECISION.md`.

Do not describe planned features as implemented.

## Current milestone

The real-history governance kill test recommends **STOP** for the
Authoritative Knowledge State product direction. Do not continue authority,
scope, validity, or contested-state product development without a new explicit
product decision addressing `docs/REAL_HISTORY_GOVERNANCE_DECISION.md`.

This decision does not invalidate immutable sources, human review, provenance,
explicit supersession, the reviewed graph, or the Evidence Resolver boundary.

The current milestone is the Evidence Resolver demo checkpoint:

```text
sanitized confirmed knowledge + KnowledgeRequest
→ deterministic EvidenceResolver
→ versioned portable EvidenceBundle
→ independent reference and external-context consumers
```

This milestone may implement:

* Larger sanitized, pre-labeled navigation corpora.
* Evaluation-only Knowledge Lens telemetry.
* An injectable provider-neutral tool-capable navigation planner.
* Audit-friendly tool traces containing actions and stable IDs, not hidden
  reasoning.
* Batch JSON and Markdown evaluation reports in ignored derived storage.
* Private local-workspace evaluation without exporting workspace data.

This milestone must not implement:

* Reinforcement learning, model fine-tuning, or NapMem reproduction training.
* Automatic knowledge confirmation.
* Autonomous lens mutation or dynamic inclusion rules.
* Provider-specific skill or agent bindings.
* A broad MCP server.
* Hosted synchronization.
* Multi-user permissions.
* Production vector or graph infrastructure.
* Graph visualization or a new review UI.
* Browser-capture redesign without a concrete regression.

The existing immutable source, capture, proposal, human-review, and confirmed-
knowledge boundaries remain unchanged. SQLite search remains derived and
rebuildable. The Evidence Resolver owns evidence status and never depends on an
answer renderer. Its bundle is authoritative context; diagnostics and traces are
non-authoritative. Historical V1/V2 planners remain evaluation baselines. Do not
continue the broader resolver refactor until the demo checkpoint is reviewed.

A future task may explicitly advance the current milestone. When that happens,
update this section and the relevant product documentation as part of the
decision. If a task conflicts with this section without explicitly advancing the
project phase, stop and surface the conflict.

## Architectural layers

Keep these layers distinct.

### 1. Content blob

A content blob contains immutable captured bytes.

* Identity is derived from SHA-256 content hash.
* Identical bytes are stored once.
* Existing blob bytes must never be overwritten.
* Raw storage must preserve the exact submitted bytes.
* A blob does not, by itself, describe every circumstance in which the content
  was captured.

### 2. Capture record

A capture record represents one authorized capture occurrence or provenance
path.

It may record:

* Provider.
* Product.
* Surface.
* Capture mode.
* Capture time.
* Original activity time or range.
* External conversation or session ID.
* Workspace or project association.
* Original name.
* Content type.
* Source locator.
* Connector-specific provenance allowed by Capture Envelope v1.

Multiple capture records may reference one content blob.

Duplicate behavior is:

* Identical content and identical normalized capture metadata are idempotent.
* Identical content with meaningfully different provenance creates another
  capture record referencing the same blob.
* Different AI tools may legitimately reference the same blob.
* Different workspaces or projects may legitimately reference the same blob.
* Repeated snapshots may share an external conversation ID.
* An evolving conversation with different content creates another immutable
  snapshot.
* Explicit capture-ID reuse with conflicting content or immutable fields must be
  rejected without mutation.
* Metadata must not be silently merged.
* Auditable provenance amendments remain future work.

Generated retry timestamps must not accidentally defeat capture idempotency.

### 3. Normalized discussion

A normalized discussion makes captured source material usable by the
distillation boundary.

* Preserve the source relationship and content hash.
* Retain internal provenance.
* Do not store absolute local import paths in canonical Markdown.
* Do not falsely describe generated or partial content as a complete provider
  export.
* Do not claim access to hidden messages, private model reasoning, deleted
  content, or provider-side activity that was not captured.

### 4. Proposal run

A proposal run contains AI-distilled candidate knowledge.

* Proposal runs are immutable.
* Keep one source discussion per provider request.
* Never send ground truth, unrelated discussions, local paths, review records,
  credentials, or confirmed workspace knowledge unless an explicitly approved
  future design requires it.
* Validate provider output through the existing schema boundary.
* Provider invocation must remain injectable.
* Tests must use fake providers.
* A proposal is never automatically confirmed.

### 5. Review record

A review record captures an explicit human decision.

* Reviews are immutable and auditable.
* Reviews distinguish accepted, accepted-with-edits, and rejected.
* Rejection requires a reason.
* A reviewed proposal cannot be reviewed again.
* Human overrides must be recorded.
* A rejected proposal creates no confirmed knowledge node.
* The AI or provider must never invoke, simulate, or infer human acceptance.

Only an explicit human review action may cross:

```text
proposed → confirmed
```

### 6. Confirmed knowledge

Confirmed Markdown knowledge is the trusted semantic layer.

Initial node types are:

* `discussion`
* `decision`
* `spec`
* `artifact`

Initial semantic relationships are:

* `derived_from`
* `supersedes`
* `supports` (added by the authoritative-state spike; a non-governing record
  that backs a claim)

A confirmed node may also carry an optional review-time `governance` block
(`topic`, `scope`, `authority`, `valid_from`, `valid_until`). It is asserted by
a human reviewer, never proposed by a model: the frozen proposed-knowledge
schema v1 cannot express it. `confirmed` still means "a human reviewed this";
`authoritative` is a separate, additional property. A node without a governance
block remains valid evidence but is never a governing claim.

Confirmed nodes must retain:

* Stable identity.
* Type and state.
* Statement.
* Derivation mode.
* Human confirmation provenance.
* Source IDs and hashes.
* Proposal provenance.
* Exact evidence.
* Relationships.
* Artifact locator and description when applicable.

Do not add numeric confidence scores.

Record whether a claim is:

* `explicit-in-source`
* `inferred`

Every promoted node must retain precise source provenance.

Every artifact node must contain both:

* A durable resource locator.
* A human-readable description.

Artifact registration confirms that a resource exists and has a role. It does not
attest that the resource is correct, trustworthy, executable, or safe.

Superseded knowledge remains accessible but must not be presented as current.

### 7. Derived index

Markdown and YAML canonical files are authoritative.

SQLite is:

* Derived.
* Disposable.
* Rebuildable.
* Never the source of truth.

Deleting and rebuilding the index must preserve observable query results.

Rebuild into a temporary database and replace the existing index atomically.

Malformed canonical files must produce actionable errors. They must not silently
disappear from the index.

Canonical writes must complete safely before index refresh. If index refresh
fails, canonical data remains intact and the error must explain how to rebuild
the index.

Do not introduce a graph database without a separate validated need and an
explicit product decision.

### 8. Knowledge Lens

**Knowledge Lens** is the canonical product term.

A Knowledge Lens is:

> A living, governed sub-network of confirmed Intransient knowledge that can be
> connected to a skill or agent.

Product rules:

* Skills connect to Knowledge Lenses, not copied knowledge documents.
* A lens may combine deliberately pinned knowledge with dynamic inclusion rules.
* Newly confirmed related knowledge may enter a lens automatically.
* Unreviewed proposals remain pending and are not trusted skill context.
* A skill may query a lens and propose changes.
* A skill cannot confirm its own proposals or modify trusted knowledge without
  explicit human review.
* One lens may serve multiple AI tools.
* One skill may query multiple lenses.
* Access to a lens must eventually be governed by explicit permissions.
* Runtime retrieval should select relevant confirmed context instead of loading
  an entire network indiscriminately.

“Knowledge View” and “Memory Lens” are superseded terminology.

The initial motivating example is a `mauro-interview` skill connected to a
living interview-preparation Knowledge Lens.

The Active Memory Navigation spike implements the minimum explicit-pinning lens
runtime. Dynamic inclusion, automatic evolution, permissions, and skill
bindings remain planned.

## Capture truthfulness

Always distinguish:

* Automatic capture.
* Explicit browser-extension capture.
* Agent-reported activity.
* File import.
* Stdin ingestion.
* Clipboard ingestion.
* API, webhook, MCP, IDE, CLI, or other future connector capture.

Record the actual capture mode, product, provider, and surface when known.

Do not:

* Describe manual import as automatic capture.
* Describe a summarized interaction as a complete transcript.
* Claim capture coverage for an unsupported product.
* Claim access to private model reasoning.
* Infer provider or product provenance without evidence.
* Mutate established provenance silently.

Unknown and future products must remain representable without expanding the
confirmed-knowledge ontology.

## Filesystem and canonical-data rules

* Use Markdown and YAML for canonical human-readable records.
* Use atomic writes for canonical files.
* Validate generated filenames.
* Reject path traversal.
* Never silently overwrite an existing canonical file.
* Do not store credentials in canonical files.
* Do not store absolute local input paths in canonical Markdown.
* Keep provider raw responses, generated caches, tokens, and disposable indexes
  outside canonical files.
* Ignore all rebuildable cache data through the workspace-local `.gitignore`.
* Do not ignore canonical sources, proposals, reviews, or confirmed knowledge.
* Preserve imported raw bytes exactly.
* Preserve user-authored evaluation corpus text verbatim.
* Maintain deterministic output ordering.

## Privacy and authorization

Capture only explicitly connected, invoked, imported, or authorized sources.

Do not collect or store:

* Provider credentials.
* Browser cookies.
* Session tokens.
* Passwords.
* Private model reasoning.
* Unrelated browser activity.
* Background screenshots.
* General desktop activity.
* Hidden content unavailable to the authorized adapter.

For local receiver work:

* Bind to `127.0.0.1` by default.
* Do not bind to `0.0.0.0`.
* Require a cryptographically strong pairing token.
* Do not rely on CORS as authentication.
* Never log tokens or transcript bodies.
* Store receiver state only in ignored, noncanonical storage.
* Apply payload limits and strict request validation.
* Do not expose absolute paths or secrets in responses.

Do not add telemetry without an explicit product and privacy decision.

## Provider and network boundaries

* Tests must never require a real API key.
* Tests must never make a model/provider call.
* Browser fixtures must be synthetic and sanitized.
* Offline tests must not fetch ChatGPT or another external site.
* Provider calls are allowed only through the existing injectable provider
  boundary and only when explicitly requested for a live operation.
* `OPENAI_API_KEY` is required only for an explicitly requested live proposal
  operation.
* GitHub Actions secrets are not automatically available in a developer’s local
  shell.
* Never commit provider responses, credentials, private evaluations, or generated
  private workspaces.

### Live provider expenditure guardrails

Every live model-evaluation harness must fail closed unless the operator supplies
explicit aggregate budgets for:

* Maximum provider calls.
* Maximum input tokens.
* Maximum output tokens.
* Maximum wall-clock duration.
* Maximum estimated provider spend in the operator's currency.

Before the first provider call, the harness must show a dry-run estimate based on
the selected model, case count, maximum calls per case, token ceilings, and an
explicit versioned pricing configuration. The operator must explicitly approve
that budget for the run. General authorization to perform an evaluation is not
approval for unbounded expenditure.

During a run, accumulate calls, provider-reported token usage, elapsed time, and
estimated spend after every response. Stop before another request when any limit
has been reached or when the next request could exceed a hard limit. Preserve the
partial result as an incomplete derived report with a budget stop reason; never
present it as a completed evaluation.

Provider-reported billing totals, when available, take precedence over estimates.
When real-time billed cost is unavailable, label spend as estimated and enforce
call and token ceilings as the authoritative safety backstops. Missing, stale, or
unknown pricing must block a spend-limited live run rather than silently treating
cost as zero.

Use a small representative subset before authorizing a full-corpus live run.
Do not retry billing, credit, spend-limit, or quota errors; surface the exact safe
error code and require an external billing or budget change.

## Frozen prompt, schema, and evaluation assets

Do not modify frozen prompts, schema, evaluation corpus, or ground truth as an
incidental part of another change.

Current frozen hashes are:

```text
Prompt v1:
653be2cdf6ed9d1e74d1e523ae8d91502263074e081c2719bb2598af9045b032

Prompt v2:
e82f2a3d10f042e695f29c80bf55ffa0de048c250764a12c6d9f25e35d16c141

Schema v1:
c46959cf80a5d6ce5261930d4e90a8bf5e8d4285f94082c0c390d403da4f8d01
```

Do not create prompt v3 or schema v2 without a separate explicit product
decision.

Never change ground-truth labels merely to improve evaluation results.

If a task intentionally changes a frozen asset, stop and require an explicit
scope decision, updated hashes, evaluation rationale, and dedicated review.

## Evaluation discipline

* Write human labels before inspecting distiller output.
* Compare distiller output with those labels; do not grade from memory.
* Treat small evaluation runs as qualitative error discovery, not statistically
  meaningful precision claims.
* Believable false decisions are the primary kill signal.
* Include a cold-start control when evaluating whether project memory improves
  downstream work.
* Record error classes and examples, including:

  * missed decisions;
  * invented decisions;
  * duplicate nodes;
  * incorrect supersession;
  * lost provenance;
  * incorrect source attribution; and
  * misleading capture completeness.
* A test that cannot fail proves nothing. Verify security and evaluation
  canaries against an intentionally detectable violation before trusting them to
  certify its absence.

## Required reading

Before proposing architecture or making code changes, read:

* This `AGENTS.md`.
* `README.md`.
* `docs/PRODUCT_BRIEF.md`.
* `docs/MVP_ARCHITECTURE.md`.
* `docs/WORKSPACE_FORMAT.md`.
* `docs/SOURCES_AND_CONNECTORS.md`.
* `docs/DISTILLATION_SPIKE.md`.
* Any additional documentation directly relevant to the requested subsystem.

If a listed file does not exist, report it rather than inventing its contents.

Read existing code and tests before introducing a new abstraction. Prefer
extending existing boundaries over creating parallel implementations.

## Change discipline

* Keep each branch and pull request focused on one explicit outcome.
* Preserve unrelated local changes.
* Do not silently broaden scope.
* Do not redesign completed boundaries without evidence and an explicit reason.
* Reuse existing ingestion, capture, hashing, validation, provider, review,
  indexing, and workspace services.
* Prefer Python standard-library components where practical.
* Add external dependencies only when they provide a clear, documented benefit.
* Preserve backward compatibility unless a deliberate migration is part of the
  task.
* Make migrations deterministic and safe.
* Never rewrite canonical sources merely to migrate a disposable index.
* Document what a product decision supersedes.
* Keep documentation aligned with observable behavior.
* Do not describe planned work as shipped functionality.
* If a request conflicts with these instructions, stop and surface the conflict
  before changing scope.
* If an explicit request intentionally changes these instructions, update this
  file and the relevant decision documentation first.

## Testing and validation

For Python changes, run:

```bash
pytest
ruff check .
ruff format --check .
```

Also run:

* Existing CLI smoke tests.
* Frozen-hash verification.
* Relevant offline end-to-end tests.
* Extension tests when browser-extension code changes.
* Index deletion and deterministic rebuild tests when canonical or index formats
  change.

Tests must be deterministic and must not require:

* Network access.
* A real browser account.
* A real API key.
* A live model.
* Private user content.

Use fake providers and synthetic fixtures.

Do not weaken or delete an existing test merely to make a change pass. If a test
represents an obsolete decision, document the superseding decision before
changing the test.

## Git and delivery hygiene

* Do not commit `.DS_Store`.
* Do not commit `node_modules`.
* Do not commit generated private workspaces.
* Do not commit captured private conversations.
* Do not commit browser profiles.
* Do not commit receiver pairing tokens.
* Do not commit credentials.
* Do not commit provider raw responses.
* Do not commit evaluation runs unless the task explicitly creates an approved
  public fixture.
* Use focused, intentional commits.
* Push only the task branch.
* Open a draft PR unless explicitly instructed otherwise.
* Do not merge a PR unless the user explicitly requests it.

Every delivery report should include:

* Branch and commit.
* PR URL and draft status.
* Architecture or behavior implemented.
* Files changed.
* Tests and validation results.
* Frozen hashes.
* Confirmation of whether any live provider or external-network call occurred.
* Known limitations.
* Deferred questions.
* Confirmation that private content, credentials, generated workspaces, tokens,
  and `.DS_Store` were not committed.

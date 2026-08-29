# Intransient

Intransient is a portable, governed knowledge layer: a durable, human-readable
network of discussions, decisions, specifications, and artifacts that supplies
AI models and tools with source-backed evidence. It is not another chat
destination; consuming tools remain responsible for answer composition.

The distillation spike passed with caveats, the first human-reviewed local
workflow is implemented, and authenticated ChatGPT active-branch capture passed
its completeness spike. The current checkpoint demonstrates a deterministic,
versioned Evidence Bundle for external consumers.

## Current scope

- Preserve source discussions as immutable evidence.
- Distill reviewable knowledge proposals with source provenance.
- Support four initial node types: discussion, decision, spec, and artifact.
- Support confirmed knowledge, rejection, and supersession.
- Evaluate extraction quality on pre-labeled real conversations.
- Navigate immutable sources, confirmed knowledge, and explicit Knowledge
  Lenses through bounded provider-neutral tools.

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
- [Artifact promotion policy](docs/ARTIFACT_POLICY.md): boundary between retained
  source interactions and proposed artifacts
- [Browser capture](docs/BROWSER_CAPTURE.md): local receiver, Chromium preview,
  security model, setup, and limitations
- [ChatGPT capture-completeness spike](docs/CHATGPT_CAPTURE_COMPLETENESS_SPIKE.md):
  experimental scrolling, reconciliation, coverage semantics, and live test
- [Knowledge Lens](docs/KNOWLEDGE_LENS.md): canonical planned skill-context
  concept, minimal explicit runtime, and governance principles
- [Active Memory Navigation spike](docs/ACTIVE_MEMORY_NAVIGATION_SPIKE.md):
  architecture, passive baseline, sanitized evaluation, results, and decision
- [Memory Navigation dogfood](docs/MEMORY_NAVIGATION_DOGFOOD.md): 30-case
  challenge set, planner boundary, category results, and revised decision
- [Model Navigation Controller](docs/MODEL_NAVIGATION_CONTROLLER.md): real
  structured-output planning, history navigation, and fail-closed evaluation
- [Navigation Controller v2](docs/NAVIGATION_CONTROLLER_V2.md): constrained
  state machine, explicit insufficiency, and grounded answer boundary
- [Evidence Resolver demo](docs/EVIDENCE_RESOLVER_DEMO.md): executable
  KnowledgeRequest → EvidenceBundle checkpoint and consumer boundary
- [Authoritative state decision](docs/AUTHORITATIVE_STATE_DECISION.md): the
  49-case StateBench comparison, complexity findings, and continuation decision
- [Authoritative state spike design](docs/AUTHORITATIVE_STATE_SPIKE_DESIGN.md):
  reuse analysis and the minimum governance semantics under test
- [Real-history governance decision](docs/REAL_HISTORY_GOVERNANCE_DECISION.md):
  kill-test evidence and recommendation to stop authoritative-state development
- [Seed corpus](eval/corpus/001-planning-exchange.md): initial smoke-test input
- [Ground truth](eval/ground-truth/001-planning-exchange.yaml): labels written
  independently of a distiller output

## Status

Distillation spike: passed with caveats.

Current baseline: `distillation-v2` with schema v1.

Current phase: review the Evidence Resolver demo checkpoint before completing
the broader resolver refactor.

The established product path is:

```text
ingest source
→ retain immutable discussion/event
→ distill proposed nodes
→ human accept/reject/edit
→ persist confirmed Markdown knowledge
→ index relationships
→ resolve sources, confirmed knowledge, and lenses into an Evidence Bundle
→ let an external model or tool compose its answer
```

This workflow is now available through the local CLI. No authoritative database,
UI, graph library, MCP server, connector, or new ontology is selected. The
disposable Python harness remains available to reproduce and extend the
qualitative distillation evaluation.

## Local-first MVP CLI

The `intransient` CLI now implements the first end-to-end, human-reviewed local
workflow. Markdown/YAML is canonical; SQLite is only a rebuildable search and
relationship index. See [MVP architecture](docs/MVP_ARCHITECTURE.md) and the
[workspace format](docs/WORKSPACE_FORMAT.md). The
[provider-neutral capture foundation](docs/CAPTURE_FOUNDATION.md) defines how
future authorized browser, CLI, and IDE adapters submit immutable source bytes
and provenance without turning captured activity into confirmed knowledge.
Content bytes are deduplicated by hash independently from capture records, so
multiple tools or workspace associations can preserve distinct provenance paths
to one immutable blob without silently merging metadata.

The first real browser-capture vertical slice is a developer-installed Chromium
technical preview for explicit ChatGPT capture. It routes through the same
CaptureRequest/CaptureSink path; it does not invoke a model or create knowledge
automatically. See [Browser capture](docs/BROWSER_CAPTURE.md) for security,
setup, limitations, and troubleshooting. The minimal explicit-pinning runtime
for the canonical [Knowledge Lens](docs/KNOWLEDGE_LENS.md) decision is now part
of the Active Memory Navigation spike.

A separate product-decision experiment tests whether explicit authority,
scope, time, and conflict semantics can resolve which reviewed project state
governs a request. It adds an optional review-time `governance` block
(`topic`, `scope`, `authority`, `valid_from`, `valid_until`), a flat workspace
authority policy, one `supports` relationship, and a deterministic
`KnowledgeStateResolver` that wraps the Evidence Resolver and returns `current`,
`contested`, `superseded`, or `insufficient`. Governance is asserted only by a
human at review time; the frozen proposal schema cannot express it, so a model
cannot claim authority for its own output.

On the 49-case sanitized StateBench corpus the state resolver answered 47/49
governing-state questions correctly with zero stale-state leakage, against
22/49 for a reviewed decision graph with supersession and `confirmed_at` as-of
support, and 15/49 for relevance-plus-recency retrieval. The evaluation is
offline and makes no provider call. The recommendation is **Continue**, with the
explicit caveat that the workflow/data moat is unproven: the result depends on
governance annotations that no real project has yet been asked to produce. See
the [decision report](docs/AUTHORITATIVE_STATE_DECISION.md).

```sh
intransient state bench
intransient state resolve "Which database governs the payments service?" \
  --scope payments --workspace ./my-project
```

The current spike adds an explicitly activated **Collect reachable conversation
(Experimental)** workflow for long or virtualized ChatGPT conversations. It
shows stable-ID, boundary, gap, conflict, and role-count evidence plus a bounded,
scrollable unsaved Markdown transcript preview before a separate save action.
The reconciler treats repeated observations idempotently, removes only proven
transitive ordering shortcuts before branch checks, and reports privacy-safe
conflict categories. A retained authenticated DOM snapshot established that a
copied Markdown heading was source content, not another message. A later run
showed that 77 safely resolved lower-priority roots were also being counted as
fatal; resolved root competition and unresolved equal-authority conflicts are
now classified separately. The corrected 36-message run reached both
boundaries, reconciled 18 user and 18 assistant records, restored the reading
position, and produced `reachable`. Cancellation persisted nothing, and an
unchanged retry reused the same capture and blob. After exactly one additional
user/assistant turn, extraction and immutable snapshot creation succeeded with
38 records, but restoration returned to a different visible message. The old
collector incorrectly turned that independent UX failure into
`scroll-restore-failed` / `partial` even though every capture and persistence
gate passed.

The corrected collector separates capture completeness, persistence, and
reading-position restoration. Bottom-origin runs return to the current bottom;
middle-origin runs prefer the same stable message and offset, with the original
pixel position as fallback. A genuine restoration failure remains visible as a
non-fatal preview/diagnostic warning but no longer downgrades an otherwise
`completed` / `reachable` capture or replaces the normal save action. The
authenticated 38-message retest passed with 19 user and 19 assistant messages,
stable IDs, both boundaries, one connected sequence, `completed`, `reachable`,
and successful `current-bottom` restoration. The normal save created a distinct
reachable capture that reused the existing immutable 38-message blob; the prior
36-message capture and historical partial 38-message capture remained
unchanged. The spike recommendation is now **Proceed**. See the
[authenticated-browser evidence](docs/CHATGPT_CAPTURE_COMPLETENESS_SPIKE.md#authenticated-browser-evidence);
successful active-branch collection still does not prove provider-export
completeness.

The Active Memory Navigation spike adds canonical lens YAML, bounded source and
confirmed-knowledge tools, exact retrieval, provenance following, a
deterministic five-step controller, and a one-search passive baseline. Its six
sanitized deterministic cases produced 6/6 answer-correct active results versus
3/6 for the baseline, and 4/4 versus 0/4 provenance-correct results on applicable
questions. Both pending and rejected knowledge stayed outside trusted context.
This small synthetic result supports **Proceed** to broader dogfooding; it is not a general
superiority claim and does not add reinforcement learning, embeddings, a model
call, MCP, or provider-specific bindings. See the
[spike report](docs/ACTIVE_MEMORY_NAVIGATION_SPIKE.md).

The broader dogfood now contains 30 sanitized cases across ten categories.
Passive search answered 17/30, while the unchanged deterministic controller
answered 18/30 and improved applicable provenance from 0/24 to 15/24. However,
the deterministic controller failed all three trusted-insufficiency cases and
all three multi-hop cases. A provider-neutral model-planner boundary is covered
by a deterministic fake; its perfect control result is not a live-model result.
The V1 real planner later scored 11/30, with 10/24 provenance, 0/3 trusted
insufficiency, 128 provider calls, and unacceptable latency. Navigation
Controller v2 now separates bounded navigation/evidence selection from
deterministic grounded rendering and adds one bounded invalid-action repair.
Its offline oracle passes 30/30; live V2 evaluation remains pending API credits.
See the [dogfood report](docs/MEMORY_NAVIGATION_DOGFOOD.md) and
[V2 design](docs/NAVIGATION_CONTROLLER_V2.md).

Install the checkout and initialize a workspace:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
intransient init ./my-project --name "My Project"
```

Import a local Markdown or text conversation:

```sh
intransient ingest ./conversation.md \
  --workspace ./my-project \
  --source-system chatgpt \
  --capture-mode file-import \
  --title "Conversation title"
intransient sources list --workspace ./my-project
```

Technical users can attach optional provider-neutral provenance during manual
ingestion and filter the derived source index:

```sh
intransient ingest ./conversation.md --workspace ./my-project \
  --source-provider OpenAI --source-product ChatGPT \
  --source-surface browser-chat --external-conversation-id external-id
intransient sources list --workspace ./my-project \
  --source-provider OpenAI --source-product ChatGPT
```

These flags prove the connector contract; mainstream capture is intended to
come from explicit, authorized browser or local companion integrations, none of
which are implemented yet.

Pipe Markdown from standard input with `-`. On macOS, `pbpaste` provides a
direct clipboard import while preserving the exact bytes it emits:

```sh
pbpaste | intransient ingest - \
  --workspace ./my-project \
  --source-system macos-clipboard \
  --capture-mode clipboard \
  --title "Clipboard conversation" \
  --original-name clipboard.md
```

Without `--original-name`, stdin content defaults to `stdin.md`. Capture modes
are provenance labels and may include `clipboard`, `stdin`, or `file-import`.

### Browser capture technical preview

After installing this checkout and initializing a workspace, start the local
receiver:

```sh
intransient receiver start --workspace ./my-project
```

Load `browser-extension/` with Chromium's **Load unpacked**, enter the loopback
URL and printed pairing token in **Connection setup**, open a supported
`chatgpt.com/c/…` conversation, and click **Remember loaded messages**. Then
verify the capture:

```sh
intransient sources list --workspace ./my-project \
  --source-provider openai --source-product chatgpt
```

This is manual, one-click capture after developer setup—not automatic capture,
a browser-store extension, or a production companion application.

Generate and inspect proposed knowledge:

```sh
export OPENAI_API_KEY='your-key'
intransient propose discussion-ID \
  --workspace ./my-project \
  --prompt-version distillation-v2 \
  --model gpt-5.6
intransient proposals list --workspace ./my-project
intransient proposals show RUN_ID PROVISIONAL_ID --workspace ./my-project
```

`OPENAI_API_KEY` is required only for `propose`. GitHub Actions secrets are not
automatically available in a local shell. Set the key locally only for an
intentional live proposal request, and never commit it.

Accept, edit, or reject a proposal through an explicit human command:

```sh
intransient review accept RUN_ID PROVISIONAL_ID --workspace ./my-project
intransient review accept RUN_ID PROVISIONAL_ID \
  --workspace ./my-project \
  --node-id decision-edited \
  --statement "Edited confirmed statement"
intransient review reject RUN_ID PROVISIONAL_ID \
  --workspace ./my-project \
  --reason "Not adopted"
intransient reviews list --workspace ./my-project
```

Only `review accept` crosses `proposed → confirmed`; the provider cannot confirm
its own output. Rebuild and query the disposable index:

```sh
intransient index rebuild --workspace ./my-project
intransient search "SQLite" --workspace ./my-project
intransient search "SQLite" --type decision --workspace ./my-project
intransient show NODE_ID --workspace ./my-project
intransient related NODE_ID --workspace ./my-project
```

Create an explicit lens and use the bounded navigation controller:

```sh
intransient lenses create lens-project-release \
  --workspace ./my-project \
  --title "Project release strategy" \
  --description "Governed release constraints" \
  --pin SPEC_ID \
  --source DISCUSSION_ID
intransient memory read-lens lens-project-release --workspace ./my-project
intransient memory answer "What is the release strategy?" \
  --workspace ./my-project --json
```

Run the offline three-strategy dogfood comparison and generate JSON plus
Markdown reports under ignored `eval/private/` storage:

```sh
intransient memory evaluate eval/navigation/corpus.yaml --json
```

Explicitly enable the real provider-backed fourth strategy:

```sh
intransient memory evaluate eval/navigation/corpus.yaml \
  --planner model-v2 --model gpt-5.6-sol
```

Run the same scoring framework against a private local workspace without
copying its content into the repository:

```sh
intransient memory evaluate-workspace questions.yaml \
  --workspace ~/private-intransient
```

The committed navigation evaluation uses only sanitized synthetic data and a
deterministic fake planner. It makes no provider/model call. The fake-planner
result validates the planner protocol; it is not a live-model quality result.

Every read command also accepts `--json`. `--workspace` may be replaced by
`INTRANSIENT_WORKSPACE`; the current directory is used only when it contains
`workspace.yaml`.

### Complete local walkthrough

```sh
intransient init ./demo --name "Demo"
intransient ingest ./conversation.txt --workspace ./demo \
  --source-system imported --capture-mode file-import --title "Planning"
intransient propose discussion-ID --workspace ./demo
intransient proposals list --workspace ./demo
intransient review accept RUN_ID DECISION_ID --workspace ./demo
intransient review reject RUN_ID OTHER_ID --workspace ./demo --reason "Not adopted"
intransient index rebuild --workspace ./demo
intransient search "project term" --workspace ./demo
intransient show DECISION_ID --workspace ./demo
intransient related DECISION_ID --workspace ./demo
```

Imports are local files or standard input only. This milestone does not add a
web or graph UI, hosted service, provider connector framework, MCP server,
embeddings, reinforcement learning, authentication, background watcher, or
multi-user database.

## Distillation spike harness

Requires Python 3.11+ and one OpenAI API key. Generated runs are ignored by Git.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
export OPENAI_API_KEY='your-key'
```

Activate the environment again in each new terminal before running the CLI:

```sh
source .venv/bin/activate
```

GitHub Actions secrets are not automatically available in a local terminal.
Set `OPENAI_API_KEY` locally only when intentionally running an authorized live
evaluation, and never commit it.

Run the seed transcript with the default recorded model identifier (`gpt-5.6`):

```sh
intransient-distill run eval/corpus/001-planning-exchange.md
```

Prompt version 1 remains frozen as the backward-compatible baseline and default.
Select version 2 explicitly:

```sh
intransient-distill run eval/corpus/001-planning-exchange.md \
  --prompt-version distillation-v2
```

Each run writes `raw-response.json`, `metadata.json`, and—only after validation
succeeds—`validated-output.json` beneath `eval/runs/`. Metadata records provider,
model, prompt version, timestamp, and source information but never credentials.

Validate previously recorded structured output independently:

```sh
intransient-distill validate output.json eval/corpus/001-planning-exchange.md \
  --output validated-output.json
```

Generate the qualitative comparison report after validation:

```sh
intransient-distill report \
  eval/ground-truth/001-planning-exchange.yaml \
  eval/runs/RUN/validated-output.json \
  --output eval/runs/RUN/comparison.md
```

Run all matching, pre-labeled corpus files in isolation and generate one report
per corpus plus a qualitative aggregate index:

```sh
intransient-distill batch
```

Select specific corpus IDs by repeating `--corpus-id`:

```sh
intransient-distill batch \
  --corpus-id discussion-0002 \
  --corpus-id discussion-0004
```

Only after the prewritten synthetic challenge labels are merged and frozen, run
the challenge batch with this exact command:

```sh
intransient-distill batch \
  --prompt-version distillation-v2 \
  --corpus-dir eval/corpus \
  --ground-truth-dir eval/ground-truth \
  --corpus-id discussion-0007 \
  --corpus-id discussion-0008 \
  --corpus-id discussion-0009
```

After installing this checkout, rerun an authorized private five-case corpus
entirely outside the repository with this exact command (set
`PRIVATE_EVAL_ROOT` to its absolute external directory first):

```sh
PRIVATE_EVAL_ROOT=/absolute/path/to/private-five-case-evaluation
intransient-distill batch \
  --corpus-dir "$PRIVATE_EVAL_ROOT/corpus" \
  --ground-truth-dir "$PRIVATE_EVAL_ROOT/ground-truth" \
  --output-dir "$PRIVATE_EVAL_ROOT/runs" \
  --prompt-version distillation-v2
```

Default batch output remains beneath the gitignored `eval/runs/` directory.
Each model request contains only one transcript, its canonical document
locators, the selected prompt, and schema version 1; ground truth is loaded only
after validated model output is recorded. The index links reports and groups the
existing qualitative error taxonomy for human review without calculating
small-sample precision or recall.

See [the corpus-labeling guide](docs/CORPUS_LABELING.md) and the templates in
`eval/templates/` before adding evaluation material.

The report's text-similarity suggestions are reviewer aids, not precision
measurements. A human must judge semantic equivalence and must not alter the
ground truth merely to match a model result.

Run checks:

```sh
pytest
ruff check .
ruff format --check .
```

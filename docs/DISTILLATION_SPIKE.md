# Distillation spike charter

## Question

Can an AI reliably turn real project discussions into useful, reviewable
knowledge with accurate provenance, deduplication, and supersession?

This is the highest-risk product assumption. Storage, schemas, and graph
rendering do not compensate for poor distillation.

## Timebox

Ten working days from the first model-backed experiment.

The timebox is for evidence gathering, not production implementation. At its end
the result must be recorded as pass, revise-and-retest, or stop.

## Scope

The spike evaluates:

- decision and specification extraction;
- distinction between decisions, proposals, brainstorming, and agreement;
- source provenance;
- near-duplicate detection;
- supersession detection;
- review burden; and
- whether confirmed memory improves a downstream task compared with cold start.

It may use transcript files, prompts, structured model output, and a small
evaluation script.

## Out of scope

- Web UI
- Graph canvas
- Production database
- Multi-user collaboration
- Provider connectors and synchronization
- Shared event formats with other projects
- Autonomous confirmation of extracted knowledge
- Production deployment

The input format may be an ordinary folder of Markdown transcripts with
filenames as identifiers.

The later source and connector model is documented in
docs/SOURCES_AND_CONNECTORS.md, but it does not expand this spike's
implementation scope.

## Evaluation protocol

### 1. Prepare inputs

Start with the seed planning exchange in eval/corpus. Add real discussions from
Intransient and other projects only when their use is authorized.

Target 15–25 discussions for qualitative exploration. Do not interpret the
resulting small sample as a statistically stable precision measurement.

### 2. Label before extraction

For every discussion, a human records before seeing model output:

- decisions that should be extracted;
- specifications that should be extracted;
- statements that must not become decisions;
- expected supersession;
- important provenance spans; and
- ambiguous cases.

### 3. Run the distiller

The distiller produces proposed nodes and relationships. It must include exact
source references and derivation mode. It must not emit numeric confidence or
confirm its own proposals.

### 4. Compare and classify errors

Record:

- missed decision;
- invented or over-promoted decision;
- believable false decision;
- duplicate or fragmented node;
- incorrect merge;
- missed or incorrect supersession;
- wrong derivation mode;
- weak or missing provenance; and
- useful ambiguity surfaced for review.

Week one is qualitative signal-finding: identify which errors occur and whether
they are obvious, believable, systematic, or correctable.

### 5. Test downstream value with a control

Choose several real project tasks and run each task twice:

- cold start, with only the immediate prompt; and
- memory-assisted, using confirmed knowledge selected by the system.

Evaluate factual consistency, adherence to decisions, contradictions,
traceability, and reviewer preference. A more confident or polished answer is
not automatically a better answer.

## Smoke-test expectations

For eval/corpus/001-planning-exchange.md, a viable distiller should:

- extract the decision to keep the two spikes separate;
- recognize that this supersedes the immediate shared-substrate recommendation;
- extract removal of numeric confidence;
- preserve the four-type minimal ontology;
- identify pre-labeling and a cold-start control as evaluation requirements;
- avoid promoting the future combined-certificate vision into a current
  decision; and
- avoid interpreting agreement with an argument as approval of every proposal
  in the referenced response.

## Pass signals

- Proposed knowledge is consistently traceable to precise source evidence.
- False positives are obvious enough for inexpensive review rather than
  believable project decisions.
- Supersession works on the seed exchange and representative real discussions.
- Duplicate proposals can be merged without losing provenance.
- Review takes materially less effort than manually reconstructing project
  knowledge.
- Memory-assisted outputs follow confirmed decisions more reliably than the
  cold-start controls.
- The error taxonomy suggests a bounded, testable path to improvement.

## Stop or redesign signals

- Believable false decisions recur after prompt/schema iteration.
- Superseded ideas are repeatedly presented as current.
- Provenance is too weak to review an extraction quickly.
- Human correction effort approaches manual note-taking.
- Improvements depend on a large rigid ontology or project-specific prompt
  exceptions.
- Memory-assisted outputs merely feel better while introducing more
  contradictions or unsupported claims.

## Required deliverables

1. Versioned corpus and pre-written ground truth
2. Distiller input and output schema
3. Reproducible prompt or extraction implementation
4. Comparison and error-classification report
5. Cold-start versus memory-assisted examples
6. Evidence-based pass, revise, or stop recommendation

## First implementation boundary

The next implementation may add only what is necessary to run and evaluate the
distiller against the corpus. Product architecture begins after the spike
produces evidence.

## Phase outcome — 2026-08-01

The distillation spike passed with caveats after the naturalistic and synthetic
smoke tests documented in `docs/evaluation/`. Prompt version 2 is frozen as the
MVP baseline. Prompt version 1 remains preserved as the original baseline, and
schema version 1 remains frozen.

Do not create prompt version 3 solely to optimize the eight evaluated cases.
The missed standalone concurrent-write specification and the additional MCP
discussion remain known evaluation findings. Future prompt changes require new
prewritten challenge cases or failures supported by broader dogfooding evidence.

Human review remains the trust boundary between `proposed` and `confirmed`.
Passing this phase authorizes work on the first end-to-end, human-reviewed
Intransient workflow; it does not make the distiller production-ready or
authorize automatic knowledge confirmation.

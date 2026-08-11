# Active Memory Navigation spike

## Decision and scope

This spike tests one question:

> Does structured, multi-step memory navigation produce better grounded answers
> than a single passive search over the same Intransient workspace?

The direction is informed by the paper title *From Passive Retrieval to Active
Memory Navigation: Learning to Use Memory as a Structured Action Space*. This
repository does not include, reproduce, or claim integration with NapMem
software. The implemented controller is deterministic and uses no reinforcement
learning, model fine-tuning, or provider-specific behavior.

The capture, immutable-source, proposal, review, and confirmed-knowledge
boundaries are unchanged.

## Implemented architecture

```text
canonical sources + confirmed Markdown knowledge + lens YAML
                         ↓
              rebuildable SQLite index
                         ↓
          provider-neutral navigation service
                         ↓
       bounded deterministic navigation controller
                         ↓
        extractive answer + evidence IDs + tool trace
```

The three navigable levels are:

1. immutable source captures;
2. human-confirmed knowledge; and
3. explicit, human-created Knowledge Lenses.

`SearchIndex` separates the navigation API from SQLite so a future semantic or
hybrid implementation does not need to change canonical storage. The initial
`SQLiteSearchIndex` uses deterministic ranked token/substring matching.

## Knowledge Lens v1

A lens is canonical YAML with:

- stable lens ID;
- title and description;
- `created_by: human` and creation time;
- explicitly pinned confirmed-knowledge IDs; and
- optional canonical source IDs.

Lens creation is explicit, atomic, and refuses overwrite. Every reference is
validated during creation and index rebuild. A proposal ID cannot be pinned
unless an explicit human review has first created the corresponding confirmed
knowledge node. Reading a lens never promotes or edits knowledge.

## Navigation tools

The provider-neutral service implements bounded forms of:

```text
search_sources(query)
get_source(source_id)
search_knowledge(query)
get_knowledge(knowledge_id)
list_lenses(query?)
read_lens(lens_id)
follow_provenance(resource_id)
```

Every result identifies its resource level and uses stable workspace IDs.
Exact retrieval fails safely for missing IDs. Search excludes superseded nodes
by default and never indexes a pending or rejected proposal as confirmed
knowledge. Source bodies and evidence excerpts are bounded; raw locators and
local canonical paths are not exposed through the navigation tools.

## Controller and trace

The experimental controller has defaults of:

- at most five memory operations;
- at most five results per search;
- at most 16,000 retrieved context characters; and
- an explicit `answer`, `insufficient-trusted-knowledge`, `step-limit`, or
  `context-budget` stop reason.

It may navigate directly to a source or use a lens, confirmed knowledge, and
provenance. The final answer is extractive: it uses confirmed statements and
their exact evidence, or a bounded source excerpt for an explicit source
question.

The audit trace records tool names, ordinal steps, stable result IDs, result
counts, and context sizes. Search queries are represented by SHA-256 and length,
not raw text. The trace contains no chain-of-thought. A deterministic privacy
canary proves the validator rejects secrets or private reasoning fields.

## CLI surface

Create and inspect an explicit lens:

```sh
intransient lenses create lens-project-release \
  --workspace ./my-project \
  --title "Project release strategy" \
  --description "Governed release constraints" \
  --pin spec-pilot-rollout \
  --pin spec-rollback-window \
  --source discussion-release-planning
intransient lenses show lens-project-release --workspace ./my-project
```

Use individual navigation tools or the controller:

```sh
intransient memory search-knowledge "rollback" --workspace ./my-project
intransient memory read-lens lens-project-release --workspace ./my-project
intransient memory follow-provenance spec-rollback-window --workspace ./my-project
intransient memory answer "What is the release strategy?" \
  --workspace ./my-project --json
```

Run the sanitized comparison harness without a model or provider call:

```sh
intransient memory evaluate eval/navigation/corpus.yaml --json
```

## Evaluation methodology

The committed sanitized corpus creates an ephemeral workspace through normal
capture, proposal, explicit review, rejection, and lens-creation boundaries.
It contains six prewritten questions:

- exact confirmed fact lookup;
- rationale requiring exact evidence and provenance;
- topic-to-detail navigation through a two-node lens;
- recent source-event lookup;
- exclusion of a pending proposal; and
- exclusion of rejected knowledge.

The comparison is:

- **Passive baseline:** one confirmed-knowledge search, then an extractive
  answer.
- **Active navigation:** up to five bounded navigation operations, then an
  extractive answer.

Per case, the harness records answer, evidence, and provenance correctness;
retrieval precision; unsupported-claim rate; operation count; retrieved context
characters; estimated context tokens; and local elapsed time. Token counts are
estimates because neither path calls a provider.

## Results

The deterministic evaluation produced:

| Measure | Passive search | Active navigation |
| --- | ---: | ---: |
| Answer-correct cases | 3 / 6 | 6 / 6 |
| Provenance-correct applicable cases | 0 / 4 | 4 / 4 |
| Trust-boundary cases passed | 2 / 2 | 2 / 2 |
| Provider/model calls | 0 | 0 |

Active navigation had two answer-correct advantages in the provenance and
topic-to-detail categories. It used more operations and more retrieved context,
as expected. Both paths remained extractive in this harness, so the measured
unsupported-claim rate was zero; this does not predict the behavior of a future
generative controller.

These six synthetic cases are qualitative spike evidence, not a statistically
meaningful superiority claim. The exact corpus and scoring code are committed
so the result is reproducible and can be challenged with additional cases.

## Recommendation: Proceed

Proceed to bounded dogfooding and a larger pre-labeled challenge set. The spike
demonstrates useful value on provenance inspection, source lookup, and
topic-to-detail navigation without weakening the human-review trust boundary.
It does not justify a learned policy, embeddings, production agent bindings, or
automatic lens evolution.

Revise this recommendation if broader cases show that the deterministic
controller's extra context and operations do not improve grounded answers.

The follow-on 30-case dogfood did revise this recommendation after exposing
trusted-insufficiency, multi-hop, temporal, and static-lens failures. See
[Memory Navigation Dogfood](MEMORY_NAVIGATION_DOGFOOD.md).

## Known limitations and deferred work

- The corpus is small, sanitized, and synthetic.
- Search is lexical and English-oriented; there are no embeddings.
- The planner uses fixed heuristics rather than a tool-capable model.
- Answers are extractive and intentionally simple.
- Latency is local-machine dependent and is not part of the gate.
- Lens updates and amendments have no governed runtime operation yet.
- Dynamic inclusion, automatic evolution, permissions, hosted sync, richer
  traversal, learned policies, MCP, provider bindings, and UI remain planned.

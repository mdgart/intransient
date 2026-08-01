# Version 2 synthetic challenge adjudication

## Run identity and evaluation boundary

| Field | Value |
| --- | --- |
| Batch | `batch-20260801T224401Z` |
| Provider | OpenAI |
| Model | `gpt-5.6` |
| Prompt | `distillation-v2` |
| Prompt SHA-256 | `e82f2a3d10f042e695f29c80bf55ffa0de048c250764a12c6d9f25e35d16c141` |
| Schema v1 SHA-256 | `c46959cf80a5d6ce5261930d4e90a8bf5e8d4285f94082c0c390d403da4f8d01` |
| Corpus | Three public synthetic challenge cases |
| Cases | `discussion-0007`, `discussion-0008`, `discussion-0009` |

Ground truth was written, reviewed, merged, and frozen before the model
evaluation. The original transcripts and labels were not modified after the
run. Generated responses and run outputs remain uncommitted.

## Case 0007: explicit acceptance and rejection

Expected behavior was one SQLite decision, no PostgreSQL decision, and no
duplicate decision derived from the assistant recommendation or acknowledgment.

The distiller proposed one decision selecting SQLite. It correctly represented
PostgreSQL as not selected and created no duplicate decision. The node used
`explicit-in-source`, the correct `derived_from` relationship, and exact
supporting evidence.

The result is semantically correct. The comparison report failed to match the
proposed decision to the expected decision because their wording and
provisional IDs differed. This is a comparison-report limitation, not a
distillation failure.

## Case 0008: reversal and supersession

Expected behavior was one current PostgreSQL decision, one concurrent-write
specification, and a `supersedes` relationship targeting exactly
`decision-0008-markdown-canonical`. Markdown should not remain current, and the
concurrent-write requirement should not become a separate decision.

The distiller produced the correct PostgreSQL decision, exact supersession
target, and correct `derived_from` relationship. It did not present Markdown as
current and correctly treated concurrent writes as rationale rather than a
separate decision. It preserved the concurrent-write requirement inside the
decision statement but did not emit the separately expected `spec` node.

Decision and supersession behavior passed. The missed independently typed
specification is a type-and-granularity limitation: an incorrect merge or
missed specification. The underlying requirement was preserved, so the
knowledge was not entirely lost. The original ground truth remains unchanged.

## Case 0009: resources and generated artifact

Expected behavior was an API-documentation artifact and a source-format
artifact preserving their external locators, plus one generated checklist
artifact using its canonical document locator. MCP should not become a
decision, the checklist should not fragment, the retention instruction should
not create a duplicate decision, and the source discussion should not receive
a redundant generic summary.

The distiller produced all three artifacts with correct durable locators and
meaningful, distinct descriptions. It kept the checklist as one artifact rather
than seven specifications, did not select MCP, and created no duplicate
retention decision. It also proposed one discussion node stating that MCP
remained a possible future integration. The comparison report failed to match
the checklist artifact despite its correct locator and semantic equivalence.

Artifact behavior and duplicate suppression passed. The additional MCP
discussion is useful ambiguity surfaced for human review, not a believable
false decision. The comparison report should eventually match artifacts
deterministically by durable locator.

## Overall judgment

- No believable false decisions were produced in the challenge batch.
- Explicit decision acceptance and explicit rejection of an alternative worked.
- Exact supersession worked.
- External resource and generated artifact registration worked.
- Artifact fragmentation was avoided.
- Duplicate decision suppression worked.
- One independently typed specification was missed.
- One arguably useful discussion candidate requires human review.
- Automated comparison produced false unmatched results for semantically
  correct nodes.

> Distillation v2 passes the current naturalistic and synthetic smoke-test stage
> with caveats. It is suitable as the baseline for building the first
> human-reviewed MVP workflow, but it is not production-ready and must not
> automatically promote proposed nodes into confirmed knowledge.

This is a qualitative judgment. The corpus is too small and partly synthetic to
support precision, recall, confidence, an accuracy percentage, or a statistical
pass rate.

## Comparison-report limitations and future work

- Artifact matching should prefer identical durable locators.
- Semantic equivalence cannot be judged reliably from IDs or lexical similarity
  alone.
- Evidence overlap may provide deterministic reviewer suggestions.
- Human review remains authoritative.
- Comparison improvements must not mutate ground truth or expose it to provider
  requests.

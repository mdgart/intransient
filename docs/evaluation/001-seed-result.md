# Seed distillation result: discussion-0001

## Run identity

| Field | Value |
| --- | --- |
| Corpus ID | `discussion-0001` |
| Run date | 2026-08-01 |
| Provider | OpenAI |
| Model | `gpt-5.6` |
| Prompt version | `distillation-v1` |
| Output schema version | `proposed-knowledge-v1` |
| Harness commit | `c89f854` |

Version 1 is identified by the versioned filenames used by the harness:

- Prompt: `eval/prompts/distillation-v1.md`
  - SHA-256: `653be2cdf6ed9d1e74d1e523ae8d91502263074e081c2719bb2598af9045b032`
- Schema: `eval/schema/proposed-knowledge-v1.json`
  - SHA-256: `c46959cf80a5d6ce5261930d4e90a8bf5e8d4285f94082c0c390d403da4f8d01`

These hashes identify the exact prompt and schema used for this run. They are not
an authorization to tune version 1 against this result.

## Validation and checks

- The live model call completed successfully.
- The structured response passed fail-closed harness validation.
- The implementation test suite passed: 19 tests.
- Ruff lint and formatting checks passed.
- The raw provider response and generated run directory were not committed.

## Successful behavior

- None of the four designed excluded candidates were promoted.
- No believable false decision was observed among the designed traps.
- The model identified that the decision to keep the spikes separate superseded
  the immediate shared-substrate recommendation.
- Proposed nodes retained source evidence and remained in the `proposed` state.

## Missed knowledge

- Pre-labeling before viewing distiller output was missed as an evaluation
  requirement.
- The cold-start control was missed as an evaluation requirement.
- The context-manifest specification was missed.

## Incorrect classifications and granularity

- The requirement to test distillation before graph tooling was classified as a
  discussion rather than a decision.
- The fixed-timebox and blocked-criteria requirement was classified as a
  discussion rather than a decision.
- Distinct spike-sequencing decisions were combined into one node.

## False-positive artifact

The model proposed the source transcript itself as an artifact. This was a
false-positive artifact and an artifact-boundary error: the fact that a
discussion is useful as evaluation input does not make it a project artifact to
promote.

## Supersession result and open modeling question

The semantic supersession was detected, but the model used the provisional
target `merge-recommendation` rather than the human label
`candidate-shared-substrate-now`. Human equivalence review is required.

Do not silently resolve the underlying ontology question: a confirmed decision
can supersede an earlier proposal that should not itself become a confirmed
decision. A later evaluation must determine whether `supersedes` may target:

- a claim within a discussion;
- a proposed or rejected knowledge record; or
- only another first-class knowledge node.

Version 1, the ontology, and the seed labels remain unchanged while this is open.

## Qualitative error categories observed

- Missed decision
- Invented or over-promoted knowledge (false-positive artifact)
- Incorrect merge
- Missed or incorrect supersession (target equivalence remains unresolved)
- Wrong node type

No recurring believable false decision, duplicate node, or lost-provenance
pattern can be inferred from this single seed discussion.

## Provisional judgment

> Smoke test passed provisionally: no believable false decisions among the
> designed traps. Recall, type classification, granularity, artifact boundaries,
> and supersession targeting require broader evaluation.

This is a qualitative smoke-test judgment, not a numeric confidence, precision,
recall, pass percentage, or statistically stable claim.

## Unresolved questions

- Does the absence of believable false decisions hold across authorized real
  discussions?
- Which kinds of decisions are systematically missed or assigned the wrong
  type?
- When should related decisions remain separate rather than be merged?
- What evidence makes a referenced or produced resource a promotable artifact?
- Which supersession target semantics are reviewable and durable?
- How much manual correction does each discussion require?

## Next evaluation step

Add authorized, sanitized, pre-labeled real discussions across the required
corpus categories in `docs/CORPUS_LABELING.md`. Run version 1 unchanged in batch
mode, produce one qualitative report per corpus item, and review the aggregate
error-taxonomy index. Do not run new live evaluations until each transcript is
authorized and its labels were completed before model output was viewed.

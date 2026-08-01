# Distillation corpus labeling guide

Use this guide to add real discussions for qualitative distillation evaluation.
The purpose is disciplined error discovery, not improving a score on material
the model has already seen.

## Before adding a source

1. Obtain explicit authorization to use the discussion for this evaluation.
2. Remove secrets, credentials, and unnecessary personal information while
   preserving the meaning and evidence spans needed for review.
3. Record the source and sanitization notes. Never present a synthetic exchange
   as empirical evidence from a real discussion.
4. Create the transcript and ground-truth files with the same filename stem.
5. Complete all labels and reviewer notes before any model output is viewed.
6. Record the labeling timestamp and explicitly state whether labeling occurred
   before distillation.

## Required labels

For every discussion, record:

- decisions that should be extracted;
- specifications that should be extracted;
- statements that must not be promoted;
- expected `derived_from` and `supersedes` relationships;
- exact evidence spans and source-document numbers;
- ambiguous candidates that require human judgment;
- human reviewer notes written before extraction; and
- the labeling timestamp and pre-distillation status.

Do not change labels merely to improve model results. If a genuine labeling
error is found, document the correction and its reason independently of the
model output.

## Required next corpus categories

The next qualitative round must include authorized real examples of:

1. Brainstorming with no final decisions
2. Explicit decision-making
3. A decision that is later reversed
4. Repeated or paraphrased decisions
5. A discussion that produces a real artifact

Coverage is qualitative. Do not report pseudo-statistical precision from this
small corpus.

## File conventions

- Transcript: `eval/corpus/<sequence>-<slug>.md`
- Ground truth: `eval/ground-truth/<sequence>-<slug>.yaml`
- The transcript frontmatter `id` must equal the ground truth `corpus_id`.
- Preserve the four node types: `discussion`, `decision`, `spec`, and `artifact`.
- Preserve the two semantic relationships: `derived_from` and `supersedes`.
- Artifact labels require a durable locator and human-readable description.

Start from the templates in `eval/templates/`. Clearly labeled, public synthetic
challenge cases may share the batch corpus so that the existing loader can run
them, but they must remain distinguishable from the authorized human corpus and
must never be presented as naturalistic empirical evidence. Write and freeze
their ground truth before any model evaluation.

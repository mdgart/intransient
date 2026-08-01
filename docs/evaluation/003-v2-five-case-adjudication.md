# Version 2 five-case qualitative adjudication

## Run identity and privacy boundary

| Field | Value |
| --- | --- |
| Batch | `batch-20260801T213145Z` |
| Provider | OpenAI |
| Model | `gpt-5.6` |
| Prompt | `distillation-v2` |
| Prompt SHA-256 | `e82f2a3d10f042e695f29c80bf55ffa0de048c250764a12c6d9f25e35d16c141` |
| Schema v1 SHA-256 | `c46959cf80a5d6ce5261930d4e90a8bf5e8d4285f94082c0c390d403da4f8d01` |

The corpus was private and contained five naturalistic discussions. Raw
transcripts, resource URLs, names, labels, model responses, and run outputs
remain private and uncommitted. The original prewritten labels were not
retroactively changed after reviewing model output.

## Sanitized adjudication

- Version 1 proposed 23 nodes; version 2 proposed 6.
- Version 1 produced two believable false decision nodes from assistant
  imperatives; version 2 produced no decision nodes.
- Version 2 stopped promoting most generic and time-sensitive assistant content.
- A translated deliverable that version 1 fragmented into three specifications
  became one correctly located artifact in version 2.
- An expected team-values specification was extracted correctly and concisely.
- The comparison report did not recognize that specification as semantically
  equivalent, so semantic comparison remains a human-review limitation.
- Version 2 proposed several substantial assistant-produced deliverables as
  artifacts. This is consistent with the product direction but exposed
  ambiguity in the original ground truth.
- Version 2 did not register two externally supplied resource links
  individually, revealing a remaining artifact-coverage gap.
- One remaining discussion node appeared redundant with the source discussion
  already retained by the event layer.
- Every version 2 node remained `proposed`, used exact evidence, and had correct
  `derived_from` relationships.

## Judgment

Version 2 passes the five-case naturalistic smoke test with caveats and is ready
for pre-labeled challenge evaluation, not production use. This is a qualitative
judgment; it is not a precision, recall, confidence, or pass-percentage claim.

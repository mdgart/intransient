# Version 1 five-case qualitative evaluation

## Scope

This sanitized note records qualitative findings from the completed naturalistic
five-case evaluation. It intentionally excludes private transcript content,
names, URLs, generated outputs, and numeric precision or recall.

The batch infrastructure completed successfully and maintained one transcript
per provider request. Prompt version 1 and schema version 1 remain frozen as the
experimental baseline.

## Findings

- A semantically correct specification was extracted but was not recognized by
  the comparison report, confirming that report similarity is only a reviewer
  aid and not an automatic semantic grade.
- Assistant imperatives produced believable false decisions even though the
  user had not explicitly adopted those recommendations.
- Generic advice and time-sensitive assistant content were over-promoted into
  durable knowledge.
- A generated deliverable was fragmented into specifications instead of being
  registered as one artifact.
- Source URLs were correctly proposed as artifacts, exposing an omission in the
  original human ground truth. Existing labels are not changed merely to make
  the model result look better; any label correction requires its own documented
  rationale.
- The expected generated artifact exposed a missing provider-input contract:
  embedded deliverables had no canonical durable source locator available to
  the model.

## Judgment

Version 1 is a no-go for knowledge promotion. Believable false decisions and
over-promotion violate the spike's primary safety criterion. Continue the spike
with prompt version 2, deterministic canonical document locators, and the same
qualitative review discipline. Do not treat prompt version 2 as validated until
it is evaluated on authorized, pre-labeled material after this implementation is
merged.

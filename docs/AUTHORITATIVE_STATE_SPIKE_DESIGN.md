# Authoritative Knowledge State spike: pre-implementation design note

## Reuse without reinterpretation

The spike reuses immutable sources, exact evidence, human review provenance,
confirmed knowledge identities, and the existing `derived_from` and
`supersedes` relationships. It also reuses the Evidence Resolver rule that a
versioned authoritative payload is separate from operational diagnostics.
SQLite remains a disposable index and the frozen distillation contract remains
unchanged.

## Missing semantics

The current model can prove that a human confirmed a statement and that one
node supersedes another. It cannot determine which confirmed statement governs
a particular scope or date, distinguish equal-authority disagreement from an
ordinary search result, or explain why a lower-authority record was excluded.
Confirmed is therefore not synonymous with authoritative.

The minimum experimental additions are:

- an explicit governed subject;
- scope plus an explicit descendant-applicability flag;
- `valid_from` and optional `valid_until`;
- a project-defined authority class and deterministic rank;
- `supports` and `contradicts`, alongside the reused relationships; and
- a deterministic state request and versioned resolved-state bundle.

Authority rank is workspace policy, not an intrinsic truth score. Scope never
widens implicitly: an ancestor applies to a child only when the record says it
does. Human confirmation remains required, while proposed or unapproved records
cannot govern regardless of recency.

## Minimum resolver behavior

For a question, scope, and `as_of` instant, the resolver filters to confirmed,
temporally valid, scope-applicable claims for the governed subject; removes
claims superseded as of that instant; and compares only the highest applicable
authority rank. One compatible governing claim yields `CURRENT`; incompatible
claims at the same governing rank yield `CONTESTED`; no governing claim yields
`INSUFFICIENT`. An exact request for a displaced record yields `SUPERSEDED` and
identifies its successor. Every result explains selections and exclusions with
stable IDs and provenance.

## Deliberately avoided rewrite

This spike does not migrate canonical node version 1, alter review, add a policy
engine, infer authority from source names, or replace the Evidence Resolver.
StateBench uses a sanitized experimental contract so the product decision can
be made before committing canonical data to new semantics. A continuation
decision would require a separately reviewed migration design.

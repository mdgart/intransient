CONTINUE

# Authoritative Knowledge State continuation decision

## Decision

Continue, narrowly, with the thesis that Intransient should resolve which
reviewed project knowledge governs a question at a scope and time. Do not
continue as a generic memory, search, or chat product. This is a product
experiment result, not proof of demand or a durable competitive moat.

## Product thesis tested

The spike tested whether Intransient can answer “what governs now, why, and
according to whom?” more reliably than retrieval or a reviewed decision graph.
The candidate adds explicit authority, scope, validity, and conflict semantics
without weakening human review or immutable provenance.

## Reused foundation and added semantics

Reused: stable confirmed nodes, human review provenance, exact evidence,
immutable sources, `derived_from`, `supersedes`, deterministic/versioned
bundles, and authoritative-payload/diagnostic separation.

Added experimentally: governed subject, explicit scope inheritance,
workspace-defined authority rank, validity interval, `supports`, `contradicts`,
`StateRequest`, four state outcomes, and `ResolvedStateBundle` v1. Confirmed is
required but does not by itself mean governing.

No canonical workspace format was migrated. The new semantics live in the
sanitized spike contract pending this decision.

## StateBench design

StateBench contains 40 independently labeled cases over sanitized records. It
covers current and historical-as-of answers, two- and three-node supersession,
equal-authority conflicts, higher-authority selection, parent/child and sibling
scope, proposed knowledge, missing approval, future and expired policies,
insufficient knowledge, stale artifacts, cross-source evidence, and multi-step
resolution. Corpus inputs and labels are separate files.

The comparison is intentionally asymmetric only in capability, not quality:

1. `retrieval` is lexical, recency-biased top-one retrieval over all records.
2. `reviewed-graph` filters to confirmed records and follows supersession before
   using the same retrieval.
3. `candidate` deterministically applies review, scope, time, supersession,
   authority, and conflict rules.

Neither baseline is deliberately prevented from finding relevant text. They
fail when text relevance cannot determine governance.

## Results

| Measure | Retrieval | Reviewed graph | Candidate |
| --- | ---: | ---: | ---: |
| Governing state correct | 7/40 | 8/40 | 40/40 |
| Status correct | 23/40 | 23/40 | 40/40 |
| Current-state cases | incomplete | incomplete | 100% |
| Historical-as-of cases | incomplete | incomplete | 100% |
| Authority cases | incomplete | incomplete | 100% |
| Scope cases | incomplete | incomplete | 100% |
| Insufficiency cases | 0% status recognition | 0% status recognition | 100% |
| Contested-state cases | 0% status recognition | 0% status recognition | 100% |
| Candidate stale leakage | — | — | 0 |

The candidate meets the spike gates: at least 95% current and historical
correctness, 100% authority and scope correctness, and zero stale leakage on
this corpus. Exact counts and per-case records are reproducible with:

```bash
.venv/bin/python eval/statebench/run.py
```

## Why the advantage exists

Search retrieves similar words. The reviewed graph adds a valuable trust
boundary and explicit replacement history, but it still cannot decide whether
a source is authoritative for a scope, whether it was valid at an instant, or
whether equal governing authorities disagree. Those are state-resolution
questions, not ranking questions. The candidate's advantage is therefore
explainable and tied directly to the added contract.

## Complexity and generality

The resolver is small and deterministic. Its complexity comes from making
policy explicit, not from a large ontology, graph database, model planner, or
project-specific prompt. The semantics generalize to engineering policies,
architecture decisions, security controls, release rules, runbooks, and other
governed project records if each workspace can name its authority classes and
scopes.

The largest operational cost is upstream: users must establish authority,
scope, and validity during review. If that burden approaches maintaining a
second policy system, the thesis fails.

## Differentiation and defensibility

The demonstrated behavior is differentiated from ordinary retrieval and from
the present reviewed graph: it returns a governed state, a contested state, or
an explicit absence, with temporal and provenance explanations. The algorithm
itself is not defensible; a competitor can implement these rules. Potential
defensibility would have to come from a trusted cross-tool history, review
workflow, portable canonical data, and accumulated provenance—not from the
resolver code or benchmark score. This spike provides no evidence yet that
users will maintain that data or pay for it.

## Why continue instead of stop or pivot

Stop is not warranted because the candidate produces a large, causal advantage
on the exact failure classes that motivated the thesis, without a broad rewrite.
A broader pivot is premature because the existing capture/review/provenance
foundation is the useful substrate. Continue only to validate usefulness and
maintenance cost with real authorized project decisions.

## Next milestones (maximum three)

1. Dogfood 25–50 real, non-sensitive Intransient governance questions with
   labels written before resolution; measure correctness and metadata/review
   burden against the same two baselines.
2. Design a backward-compatible canonical metadata amendment only if dogfood
   meets the gates; do not infer authority or scope from filenames or prose.
3. Demonstrate one unchanged resolved-state bundle consumed by two external AI
   tools, measuring stale-answer prevention rather than answer fluency.

## Kill criteria

Stop or pivot if any of these occur:

- real current or historical correctness is below 95%, authority or scope
  correctness below 100%, or stale leakage is nonzero after one bounded repair;
- reviewers cannot assign authority, scope, and validity reliably, or the added
  review effort approaches manually maintaining project policy;
- the candidate has no material advantage over a reasonably tuned reviewed
  graph on real cases;
- most useful questions are ordinary retrieval questions rather than governing
  state questions; or
- portability cannot be demonstrated without provider-specific behavior.

## Limitations

StateBench is synthetic, English-language, deliberately compact, and authored
to exercise known semantics. It does not test ambiguous natural-language
subject extraction, permissions, concurrent policy administration, or user
demand. The deterministic resolver is a semantic reference, not a production
policy engine. No provider/model call was made.

RECOMMENDATION: STOP

# Real-history governance kill test

This experiment determines whether continued development is justified. It is
not authorization to continue development.

## 1. Corpus

The experiment inspected real repository Markdown and Git history through PR
#17's branch. No private chat export was present. Atomic extraction retained 45
evidence candidates tied to document and commit locators; 16 also mapped to
merged PRs, nine documents yielded multiple claims, and 29 activity/title/
heading records were filtered.

The first coarse packet was invalidated before review and produced zero review
records. The approved v2 human-review log is immutable:

```text
SHA-256 f177168b9b79e28650bcce3b6b36a821da00d49bf0069f8174132e3a05170d5e
26 records
```

## 2. Candidate decisions

| Proposed classification | Count |
| --- | ---: |
| governing-decision | 8 |
| governing-spec | 18 |
| implementation-detail | 9 |
| non-governing-evidence | 6 |
| unclear | 4 |

Only 26 proposed governing decisions/specifications entered timed review. The
reviewer accepted 25 unchanged and marked one unclear. No candidate was edited,
rejected, or skipped. The 25 accepted claims are experiment evidence, not new
canonical project knowledge.

## 3. Annotation economics

| Outcome | Count | Percent |
| --- | ---: | ---: |
| accepted unchanged | 25 | 96.2% |
| accepted with edits | 0 | 0.0% |
| rejected | 0 | 0.0% |
| unclear | 1 | 3.8% |
| skipped | 0 | 0.0% |

| Review time | Seconds |
| --- | ---: |
| median | 48.73 |
| p75 | 71.27 |
| p90 | 128.29 |

One review took 254 seconds and one took 751 seconds. Topic, scope, authority,
valid-from, valid-until, and supersession edit rates were all 0%. Authority,
scope, and valid-from were accepted for 25/26 candidates. No accepted claim had
a supersession relationship.

Expanded-context (`V`) usage is **unavailable**: the approved immutable log did
not record view events. Inferring zero use or reconstructing it from elapsed
time would alter the evidence.

## 4. Annotation quality and human burden

The 96.2% unchanged acceptance rate indicates proposal validation rather than
manual YAML/database authoring. Evidence was insufficient for 1/26 candidates,
and no individual field caused a recorded edit.

Review was nevertheless slower than the declared continuation indicators:
median exceeded 30 seconds, p75 exceeded one minute, and p90 exceeded two
minutes. More importantly, independent claim review did not expose that broad
topics such as `capture`, `review-governance`, and `distillation` grouped many
compatible rules as though they competed for one governing answer.

## 5. Real-history benchmark

Twenty-eight questions were generated only from accepted claims plus explicit
absence/as-of checks, then frozen before any system ran:

```text
Question-set SHA-256:
8e3141fe9063fc4e0d9ceb97af1987a0433b1801632bd3cf6b4b8693e5092c25
```

Retrieval used relevance with recency tie-breaking over all 45 real evidence
claims. The strongest reviewed graph used the 25 accepted claims, provenance,
and reviewed supersession. The candidate used the actual
`KnowledgeStateResolver` over a temporary workspace built through normal
ingestion, proposal, and review boundaries. Execution was offline.

| Metric | Retrieval | Reviewed graph | State resolver |
| --- | ---: | ---: | ---: |
| governing-state correctness | 25/28 (89.3%) | 25/28 (89.3%) | 5/28 (17.9%) |
| historical correctness | 3/3 | 3/3 | 2/3 |
| insufficiency handling | 1/1 | 1/1 | 1/1 |
| legitimate contested cases | 0 | 0 | 0 |
| false contested results | 0 | 0 | 23 |
| non-governing leakage | 0 | 0 | 0 |
| stale-state leakage | 0 | 0 | 0 |

The resolver's 23 false contests came from compatible same-topic claims with
different wording. Repair would require finer topics/facets, explicit
compatibility semantics, or semantic adjudication—ontology growth after seeing
the result.

The baselines each missed three current questions: credentials in run metadata,
API-key handling, and proposal-request context. Their selections were accepted
claims governing other questions, not superseded, expired, or unreviewed state.
These are retrieval errors, not stale-state discoveries.

## 6. Real stale-state examples

**Zero meaningful real stale-state failures were found.** The reviewed corpus
contained no supersession, validity end date, or legitimate equal-authority
conflict. The three baseline errors above are not relabeled as stale examples.

## 7. Complexity

Input annotation stayed within topic, scope, authority, validity, and
supersession. Operational resolution did not: real compatible rules require a
new distinction from contradictory claims and finer topics or claim facets.
No repair or domain-specific rule was added after evaluation.

## 8. Human burden

The interaction resembled validating proposals, which is positive, but the
time distribution missed the fast-review gates. The review also failed to catch
the cross-record grouping defect. Adding a second related-claim adjudication
pass would move the workflow toward manually maintaining governance state.

## 9. Moat assessment

- **Feature moat:** none; the fields and rules are reproducible.
- **Architecture moat:** weak; the review boundary is valuable, but the simpler
  reviewed graph captured nearly all observed practical benefit.
- **Workflow/data moat:** unsupported; proposals were accepted, but slowly, and
  the resulting annotations did not form usable resolved state.
- **Distribution moat:** none.

## 10. Recommendation

**STOP the authoritative-state product direction.** Preserve immutable sources,
human review, provenance, supersession, and Evidence Resolver work, but do not
continue authority/scope/validity state resolution as a product layer.

The predeclared kill criteria materially triggered:

1. the reviewed graph closed and reversed the gap (89.3% versus 17.9%);
2. real history yielded zero stale-state failures;
3. compatible claims forced ontology growth;
4. false contests dominated (23/28); and
5. review missed median ≤30 seconds and p90 ≤60 seconds.

The strongest reason to continue is 96.2% unchanged acceptance: proposals were
intelligible. The strongest reason to stop is behavioral: accepted annotations
made resolution dramatically worse than the reviewed graph while preventing no
observed stale-state failure.

No provider/model call occurred. No raw chat, private excerpt, review log,
question packet, generated workspace, credential, token, cookie, or private
path is committed.

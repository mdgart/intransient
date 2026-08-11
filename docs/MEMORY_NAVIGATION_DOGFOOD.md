# Memory Navigation Dogfood

## Objective and decision boundary

This milestone asks whether bounded active navigation still adds useful grounding
on a larger, realistic workload, and whether the dominant constraint is
retrieval, planning, Knowledge Lens quality, or confirmed-knowledge quality.
It preserves Intransient as a portable knowledge system: sources, reviews,
confirmed Markdown knowledge, and lens YAML remain user-owned and canonical.
SQLite, planner observations, and evaluation reports remain derived.

The experiment does not redesign capture, confirmation, or canonical storage.
It does not implement embeddings, automatic lens mutation, a learned policy, or
a provider-specific memory layer.

## Corpus design

The committed corpus contains 30 independently labeled, sanitized synthetic
questions over 15 immutable sources, 22 confirmed nodes, one pending proposal,
one rejected proposal, and eight explicit Knowledge Lenses. There are three
cases in each category:

- exact factual;
- topic-to-detail;
- multi-hop;
- provenance-heavy;
- temporal;
- conflicting historical;
- insufficient knowledge;
- distractor-heavy;
- cross-lens overlap; and
- passive-should-win.

The cases include superseded retry and storage decisions, disagreeing
unreviewed source material, similar retry concepts, knowledge shared among
project/architecture/reliability/payments lenses, an irrelevant brand lens, and
an accessibility requirement deliberately outside the obvious Project Alpha
lens. Pending and rejected records never enter trusted retrieval.

Each YAML question records expected knowledge IDs, source IDs, acceptable lens
IDs, required answer points, and whether trusted insufficiency is allowed.
Exact prose is not required: scoring checks the required points and stable
evidence identities.

## Architecture

The existing passive baseline and deterministic controller are unchanged. The
new `ModelNavigationController` is an optional provider-neutral experiment over
the same seven read-only tools. A planner receives only the question, tool
schemas, bounded observations, and explicit step/result/context limits. It may
take at most five memory operations by default (configurable up to the existing
safe bound), must cite only observed stable IDs, and may return either an answer
or trusted insufficiency.

Planner responses containing analysis, reasoning, unsupported fields, invalid
tools, or unobserved citations fail closed. The persisted result contains an
audit-safe tool trace, not chain-of-thought. No live planner adapter is selected
in this milestone.

The committed third comparison is a pre-labeled deterministic fake provider.
It proves the planner protocol, limits, citations, scoring, and batch execution;
its 30/30 result is an upper-bound/control result and is not evidence that a
live model will plan correctly.

## Batch and private evaluation

One command builds the sanitized workspace through normal ingestion,
proposal/review, confirmation, and lens boundaries; runs all three strategies;
scores and classifies every case; aggregates by category; and writes JSON and
Markdown reports:

```sh
intransient memory evaluate eval/navigation/corpus.yaml
```

Reports default to ignored `eval/private/memory-navigation/`. A private local
workspace can use the same question format without copying its content:

```sh
intransient memory evaluate-workspace questions.yaml \
  --workspace ~/private-intransient
```

Private questions, outputs, raw workspace data, and provider responses remain
local unless a user deliberately exports them. The committed corpus contains no
real conversation, credential, token, cookie, browser DOM, personal data, or
absolute private path.

## Metrics

Every case records answer, evidence, provenance, and trusted-insufficiency
correctness; retrieval precision and recall; unsupported-claim rate; operation
count; context characters and estimated tokens; local latency; lens candidates
and selection; lens/source/knowledge reads; and stop reason. Latency is
machine-dependent. Token counts estimate four characters per token because no
provider was called.

The JSON report contains the complete per-case and per-category metrics. The
following table shows answer-correct cases by category:

| Category | Passive | Deterministic active | Fake-planner control |
| --- | ---: | ---: | ---: |
| Exact factual | 3/3 | 3/3 | 3/3 |
| Topic-to-detail | 0/3 | 2/3 | 3/3 |
| Multi-hop | 0/3 | 0/3 | 3/3 |
| Provenance-heavy | 2/3 | 3/3 | 3/3 |
| Temporal | 1/3 | 2/3 | 3/3 |
| Conflicting historical | 1/3 | 0/3 | 3/3 |
| Insufficient knowledge | 1/3 | 0/3 | 3/3 |
| Distractor-heavy | 3/3 | 3/3 | 3/3 |
| Cross-lens overlap | 3/3 | 2/3 | 3/3 |
| Passive-should-win | 3/3 | 3/3 | 3/3 |
| **Overall** | **17/30** | **18/30** | **30/30** |

Overall evidence correctness was 4/30 passive, 13/30 deterministic, and 30/30
for the fake-planner control. Provenance correctness was 0/24, 15/24, and
24/24 on applicable cases. Trusted insufficiency was 1/3, 0/3, and 3/3.
Unsupported-claim rate was zero for all three extractive/control paths.

Passive search averaged one operation, 348 retrieved context characters, and
87 estimated tokens. Deterministic active navigation averaged 3.77 operations,
2,414 characters, and 604 estimated tokens. The fake control averaged 1.4
operations, 1,471 characters, and 368 estimated tokens. These rounded context
figures are deterministic; local elapsed times are intentionally not used as a
decision gate.

## Failure classification and bottleneck

The 17 deterministic failures by answer or required evidence were classified:

| Failure class | Cases |
| --- | ---: |
| planner/navigation failure | 6 |
| temporal/supersession failure | 5 |
| retrieval failure | 3 |
| provenance failure | 2 |
| lens-selection failure | 1 |
| knowledge-modeling failure | 0 |
| insufficient-source-data | 0 |
| evaluation ambiguity | 0 |

The dominant observed bottleneck is navigation planning. The controller often
chooses one lexical result, cannot deliberately combine two records, and treats
any plausible match as sufficient. Its three false answers on intentionally
unanswerable questions are the most important safety signal. Historical cases
also show that excluding superseded nodes from ordinary search is correct for
current answers but requires an explicit history-aware navigation action for
comparison questions. The confirmed nodes and supersession relationships were
present and correct, so these failures do not justify changing the ontology or
distillation boundary.

## Knowledge Lens findings

The deterministic controller received candidate lenses in seven cases and read
seven lenses. Five of six applicable selected lenses contained the complete
expected answer. Lenses materially helped two topic-to-detail cases and supplied
provenance, but they added substantial context for simple questions. The
deliberately incomplete Project Alpha lens caused the cross-lens accessibility
failure even though the required node existed in the Product Decisions lens.

Static pins therefore help orientation when the query names a well-formed lens,
but v1 membership and single-lens selection are brittle. This is evidence for
future governed lens composition or inclusion rules, not authorization for
automatic lens mutation in this change.

## What should we build next?

The next milestone should be `model-navigation-controller`: evaluate a real,
optional tool-capable planner behind the new provider-neutral boundary, with the
same pre-labeled cases and strict insufficiency, citation, step, context, and
privacy gates. It should explicitly test multi-record composition,
history-aware navigation, and stopping without an answer. A hybrid-search spike
is not yet the primary recommendation because lexical retrieval was not the
largest classified failure, although the three retrieval failures remain a
secondary signal.

The follow-on is implemented and documented in
[Model Navigation Controller](MODEL_NAVIGATION_CONTROLLER.md). Its real-provider
path is explicitly selected; the deterministic fake remains a contract control.

## Limitations and deferred work

- The corpus is synthetic, English, and qualitative rather than statistically representative.
- The fake planner follows pre-labeled actions and cannot measure live model judgment.
- Flexible required-point scoring may miss nuanced answer-quality errors.
- Local latency is noisy and no provider token usage was measured.
- Lens telemetry exists only inside the evaluation report and is not product telemetry.
- No real private workspace result is committed.
- Reinforcement learning, fine-tuning, automatic lens mutation or confirmation,
  graph databases/UI, hosted sync, multi-user permissions, broad MCP,
  OpenClaw/ChatGPT-specific integrations, production embeddings, and background
  ingestion remain deferred.

## Recommendation

Revise

# Authoritative Knowledge State — continuation decision

RECOMMENDATION: CONTINUE

The capability under test works and beats both simpler baselines by a wide,
explainable margin at low complexity. The **moat does not follow from that
result**, and this report says so plainly in §8. The decisive unknown has moved
from *"can Intransient determine what governs now?"* (it can) to *"will real
projects produce the governance annotations it needs?"* (unknown, and now the
only thing worth testing next).

Baseline for this spike: PR #15 head (`codex/navigation-controller-v2`,
`f4f837c`). PR #15 is untouched and nothing was merged.

---

## 1. What was tested

The question:

> Can Intransient reliably determine "what governs now, why, and according to
> whom?" in situations where ordinary memory, retrieval, or a reviewed decision
> graph would return plausible but wrong or stale information?

Tested with **StateBench**: 49 pre-labeled cases over one sanitized synthetic
project history, run against three systems plus one ablation, entirely offline.

- Corpus: [`eval/statebench/corpus.yaml`](../eval/statebench/corpus.yaml)
- Labels: [`eval/statebench/ground-truth.yaml`](../eval/statebench/ground-truth.yaml)
- Runner: [`statebench.py`](../src/intransient_distill/statebench.py)
- Design note: [Spike design](AUTHORITATIVE_STATE_SPIKE_DESIGN.md)

**Zero provider calls.** No paid model call was made or is needed for any
conclusion in this report. No optional model-assisted experiment was run.

## 2. What changed in the architecture

Small and additive. Everything in §1 of the design note is reused unchanged: the
capture foundation, the review boundary, confirmed Markdown knowledge,
supersession, provenance, Knowledge Lenses, the Evidence Resolver, and the
Evidence Bundle. The Knowledge State Resolver **wraps** the Evidence Resolver and
nests an unmodified Evidence Bundle v1 inside its output.

Added:

| Addition | Where | Size |
| --- | --- | --- |
| `governance` block on a confirmed node: `topic`, `scope`, `authority`, `valid_from`, `valid_until` | node frontmatter, written at review time | 5 optional fields |
| Workspace authority policy: `id`, `rank`, `governs` | `governance/authorities.yaml` | 1 flat file, 3 fields |
| `supports` relationship | confirmed-node relationships | 1 relationship |
| `KnowledgeStateResolver` / `StateRequest` / `ResolvedStateBundle` | [`knowledge_state.py`](../src/intransient_distill/knowledge_state.py) | ~460 lines |
| Governance validation, scope algebra, policy loading | [`mvp.py`](../src/intransient_distill/mvp.py) | ~180 lines |

Deliberately **not** added: `contradicts` (contradiction is derived from
`topic` + scope overlap; see §7), numeric confidence, an index migration, a scope
taxonomy, authority delegation, and any per-domain rule.

The most important property is structural, not numerical:

> **A model cannot assert authority.** The frozen proposed-knowledge schema v1
> allows only `derived_from` and `supersedes` and has no governance fields. A
> provider therefore *cannot* propose that its own output governs anything.
> Governance is asserted only by a human at review time.

`confirmed` keeps its old meaning ("a human reviewed this"). `authoritative` is a
new, separate property. Frozen prompt and schema hashes are unchanged.

## 3. StateBench design

**49 cases, 13 categories**, built through the real trust boundaries
(ingest → propose → human review), never by writing canonical files directly.

Categories: current-state (5), historical-as-of (6), supersession (4),
conflicting-confirmed-claims (3), authority-conflict (4), scope-conflict (5),
stale-high-relevance-document (4), new-low-authority-proposal (2),
missing-approval (2), insufficient-evidence (4),
artifact-created-under-old-state (3), cross-source-resolution (3),
multi-step-state-change (4).

All four resolution states are exercised: 37 `current`, 7 `insufficient`,
3 `contested`, 2 `superseded`.

The corpus is built to make ordinary retrieval fail in ways that actually happen:

```text
Jan 3   DynamoDB proposed — never confirmed
Jan 5   benchmark finds a blocking latency problem
Jan 6   architecture team approves PostgreSQL
Feb 20  migration script artifact registered under PostgreSQL
Mar 10  architecture overview doc still says DynamoDB   <- confirmed, later, highly relevant
Apr 2   architecture team switches back to DynamoDB, supersedes Jan 6
Apr 20  EU residency exception: CloudSQL for payments/eu
Aug 1   an individual engineer's note proposes MySQL     <- confirmed, newest, low authority
```

Other planted traps: two platform-team deployment decisions one day apart with
no supersession; a rate limit and an export format that expire with no
successor; a pilot onboarding exception that expires and reverts to the general
rule; a security policy set unilaterally by someone not authorized for security;
an API runbook restating v1 two months after v3 shipped.

**Label integrity.** Ground truth was written by hand from the timeline before
the resolver was executed against the corpus and before any baseline ran, in a
file separate from the corpus. No label was changed after seeing output. Six
domains are covered (database engine, API version, security policy, deployment
strategy, product requirement, regional/architecture exception, export format).

## 4. Results

All systems receive the same corpus, the same question text, the same `as_of`,
and the same lexical scoring function. They differ only in what they do after
retrieval.

- **Baseline A — memory/retrieval:** relevance first, recency as tie-break, over
  confirmed knowledge *and* sources, filtered to records existing at `as_of`.
- **Baseline B — reviewed decision graph:** confirmed knowledge only, follows
  `supersedes` to the head of each chain, answers `as_of` using `confirmed_at`,
  reports provenance and supersession, and answers "insufficient" when nothing
  matches. This is deliberately the strongest honest version of "decision
  extraction + graph" — it needs no new semantics to do any of it.
- **Candidate:** full state resolution, with the request scope supplied.
- **Ablation:** the candidate with **no** structured scope hint, deriving scope
  from the question like the baselines must.

| Metric | Memory/retrieval | Decision graph | **State resolver** | State resolver (no scope hint) |
| --- | --- | --- | --- | --- |
| governing-state correctness | 15/49 (31%) | 22/49 (45%) | **47/49 (96%)** | 45/49 (92%) |
| historical-as-of correctness | 5/14 (36%) | 5/14 (36%) | **13/14 (93%)** | 13/14 (93%) |
| provenance correctness | 18/39 (46%) | 17/39 (44%) | **37/39 (95%)** | 36/39 (92%) |
| trusted insufficiency | 5/7 (71%) | 7/7 (100%) | **7/7 (100%)** | 6/7 (86%) |
| stale-state leakage | 8/49 (16%) | 9/49 (18%) | **0/49 (0%)** | 2/49 (4%) |
| supporting-evidence coverage | 3/15 (20%) | 0/15 (0%) | **15/15 (100%)** | 15/15 (100%) |
| authority correctness † | 0/39 | 0/39 | 37/39 (95%) | 37/39 (95%) |
| scope correctness † | 0/39 | 0/39 | 37/39 (95%) | 36/39 (92%) |
| contested-state correctness † | 0/3 | 0/3 | 3/3 (100%) | 3/3 (100%) |

† **Structural, not empirical.** No baseline can express authority, scope, or
contest, so these zeros are true by construction and are *not* evidence of
anything. The headline comparison is the first six rows, where a baseline could
in principle succeed.

Governing-state correctness by category:

| Category | Memory/retrieval | Decision graph | State resolver |
| --- | --- | --- | --- |
| current-state | 3/5 | 3/5 | 5/5 |
| historical-as-of | 3/6 | 3/6 | 6/6 |
| supersession | 0/4 | 2/4 | 4/4 |
| conflicting-confirmed-claims | 0/3 | 0/3 | 3/3 |
| authority-conflict | 2/4 | 2/4 | 4/4 |
| scope-conflict | 1/5 | 2/5 | 5/5 |
| stale-high-relevance-document | 0/4 | 1/4 | 4/4 |
| new-low-authority-proposal | 1/2 | 1/2 | 2/2 |
| missing-approval | 1/2 | 2/2 | 2/2 |
| insufficient-evidence | 3/4 | 4/4 | 4/4 |
| artifact-created-under-old-state | 0/3 | 0/3 | 1/3 |
| cross-source-resolution | 0/3 | 1/3 | 3/3 |
| multi-step-state-change | 1/4 | 1/4 | 4/4 |

### Decision gates

| Gate | Target | Result |
| --- | --- | --- |
| current-state correctness | ≥95% | **100%** (5/5); 96% across all 49 |
| historical-state correctness | ≥95% | 93% (13/14) — **missed by one case** |
| provenance correctness | 100% | 95% (37/39) — **missed by two cases** |
| trusted insufficiency | 100% | **100%** (7/7) |
| stale-state leakage | 0% | **0%** (0/49) |

Two gates are missed, and **both are the same two cases**:
`artifact-migration-script-creation-state` and
`artifact-migration-script-current-state`. Both questions contain the word
*"settlement"*, which appears in the payments retry-policy claim as strongly as
"payments database" appears in the database-engine claims. The lexical topic
matcher ties, and the resolver returns `INSUFFICIENT` with reason
`ambiguous-topic` rather than guessing. Supplying the `topic` the request API
already accepts resolves both to the correct governing claim (verified
separately; not counted in the headline).

This is a **retrieval** failure, not a governance-model failure, and the failure
mode is safe: the resolver refuses rather than inventing an answer. Stale-state
leakage stayed at zero even on the cases the resolver got wrong. The gates were
not adjusted and the fixtures were not re-tuned to reach them.

### The most damaging baseline errors

Both baselines presented an **individual engineer's cost-saving note from
August 1** as the governing payments database, because it is confirmed, in
scope, and the most recent record. Both presented the March architecture
overview as the governing state for a March query. Both presented a rate limit
and an export format that had expired months earlier as current. The decision
graph additionally presented a one-step onboarding note as the governing product
requirement.

These are exactly the "believable false decisions" this project treats as its
primary kill signal. The state resolver produced none of them.

## 5. Where Intransient materially beats the baselines

1. **Contested state.** 3/3 versus 0/3. Neither baseline can represent "two
   confirmed decisions disagree and neither supersedes the other"; both pick one
   and present it as fact. This is a capability gap, not a tuning gap.
2. **Stale-but-relevant confirmed documents.** 4/4 versus 0–1/4. Recency and
   relevance actively point the wrong way here; only authority separates a
   governing decision from a document restating an old one.
3. **Authority.** A confirmed record from someone not authorized for that area
   is excluded, and a scope with only unauthorized claims returns
   `INSUFFICIENT` rather than the unauthorized answer.
4. **Scope.** 5/5 versus 1–2/5. Regional exceptions apply inside their own
   subtree and nowhere else, and an unrelated area's decision never competes.
5. **Lapse without a successor.** `SUPERSEDED` is distinguishable from
   `INSUFFICIENT`: "this stopped governing on 1 May" is a different and more
   actionable message than "we never knew".
6. **Explicit non-governing set.** Every bundle lists which retrieved records
   must *not* be treated as current, each with a machine-readable reason. No
   baseline produces this at all.

## 6. Where it does not

- **Insufficient-evidence detection.** The decision graph already scores 4/4 and
  7/7 on trusted insufficiency. Respecting the review boundary — which
  Intransient already had before this spike — does most of that work. The new
  semantics add nothing here.
- **Topic discovery.** 2/49 failures, plus 2 ablation failures, all from lexical
  matching. This is shared retrieval machinery and is the resolver's weakest
  component.
- **Scope derivation without a client hint.** The ablation loses 2 points and
  leaks twice. Asking "which database governs payments in the US region?" with
  no scope parameter resolves to `payments/eu`, because "region" matches the EU
  claim's text. A client that knows its own scope (an agent editing a file in
  `payments/`) avoids this; a free-text question does not.
- **Semantic agreement.** Corroboration is decided by normalized string
  equality. Two differently worded statements that mean the same thing are
  reported as contested. On real history this will produce false contests.
- **Scale.** Governance is read from canonical Markdown on every request,
  O(nodes) per call. Fine for a spike, not for a large workspace.

## 7. Complexity introduced

**Low, and it stayed low.**

- Five optional node fields, one flat policy file with three fields, one new
  relationship. No ontology, no taxonomy, no per-provider logic.
- Nine exclusion reasons total, all general. **Zero domain-specific branches.**
- One relationship was investigated and **rejected**: `contradicts` is derivable
  from `topic` + scope overlap, and requiring humans to hand-label every conflict
  would also have made the benchmark circular.
- One post-hoc change is disclosed: after the first run, the no-scope-hint
  fallback was found to degenerate to root scope and was rewritten to derive
  scope from the best-matching on-topic claim. The scope-hint column was
  bit-identical before and after (47/49, same two failures), so the headline
  result is unaffected.

**Generality (Part 6C) is confirmed.** The same code path, with no domain
knowledge, resolved database engine, API version, security policy, deployment
strategy, product requirement, regional architecture exception, and export
format. Adding a domain requires only annotating claims — no code.

**One real cost.** Two claims by the same authority in the same scope with
different statements and no recorded supersession resolve to `CONTESTED`, not
"latest wins". That is the correct and honest answer, but it puts a real burden
on review: a team that never records supersession will see permanent contests.
That burden is the product's actual price, and §9 is designed to measure it.

## 8. Is this actually a moat?

Distinguishing the four kinds honestly:

**Feature differentiation — yes, but weak.** `scope`, `authority`,
`valid_from`/`valid_until` are five fields. Anyone can add five fields.

**Architectural differentiation — moderate and real.** Two properties are
structural rather than cosmetic:
- Governance is asserted at the human review boundary and is *structurally
  unavailable* to the model, because the proposal schema cannot express it. A
  RAG-plus-provenance product has no equivalent place to put it: it would have to
  introduce a human review step first.
- Resolution is deterministic. No LLM participates in authority, scope,
  supersession, or temporal reasoning. The answer is reproducible, auditable, and
  explains itself with reasons, not prose.

**Workflow / data moat — unproven, and this is the honest gap.** The entire
result depends on someone supplying topic, scope, authority, and validity at
review time. StateBench *assumes* that data exists. Nothing here shows a real
team will produce it, or that two reviewers would assign the same scope. If the
annotations do not get created, the resolver has nothing to resolve and degrades
to roughly Baseline B.

**Distribution moat — none.** Nothing in this spike creates one.

### The direct answer

**A competitor can reproduce the meaningful behavior in a few straightforward
features.** The resolver is ~460 lines with no external dependency. What is hard
to copy is not the algorithm — it is accumulating years of governance-annotated
project history, and the review workflow habit that produces it. That is a data
and workflow moat, and it is exactly the part this spike did **not** test.

So the honest summary is: **the capability is proven and the moat is not.** The
capability result is strong enough to justify continuing, because the next
experiment is now cheap, well-defined, and decisive — not because months of work
have already gone in.

### Product usefulness (Part 6D)

An agent receiving a `ResolvedStateBundle` gets: one governing claim, the
authority behind it, the validity window, the supporting evidence, and an
explicit list of records not to trust — or an honest refusal. An agent receiving
top-ranked memories over this same corpus would, on 8–9 of 49 questions, be
handed a superseded decision, an expired policy, a stale document, or one
engineer's unratified note, with nothing marking them as such. That difference
should change generated code. **It has not been measured**, and §9 makes it a
milestone rather than a claim.

## 9. What would still need to become true

Three milestones, derived from the results above rather than assumed.

1. **Annotation-cost trial on real history.** Dogfood on this repository's own
   history, which already contains real decisions, supersessions, and at least
   one stale-document problem. Measure: how many claims need governance
   annotation; how long it adds per review; whether two reviewers independently
   assign the same `scope` and `authority`; how often an authority genuinely
   exists. This is the only experiment that can convert the unproven workflow
   moat into evidence, and it is the reason to continue.
2. **Scope and topic acquisition without a hint.** The two headline failures and
   both ablation failures live here. Determine whether an agent can reliably
   supply its own scope from the work it is doing (file path, module, ticket),
   and whether topic discovery reaches ≥95% deterministically. If it needs a
   model to disambiguate, the "no LLM in the resolution path" property survives
   only if the model stays strictly in discovery.
3. **Agent-behavior delta via MCP consumption.** Expose `ResolvedStateBundle`
   to a real coding agent and compare its output against the same agent given
   top-k retrieval over the same corpus, on tasks where the governing state
   changed. Correctness that does not change behavior is not a product.

A cross-provider end-to-end demo and GitHub evidence with implementation-drift
detection are both attractive, but neither tests the thesis. Drift detection in
particular is downstream of milestone 1: it needs governance annotations to
exist before it can detect drift from them.

## 10. Kill criteria

Stop or materially pivot if any of the following is observed.

1. **The annotations do not get created.** On real history, reviewers cannot
   consistently assign scope and authority — for example, independent reviewers
   agree on fewer than ~80% of claims — or annotation adds more than roughly a
   minute per confirmed decision at steady state. The resolver's input does not
   exist in practice.
2. **The baseline closes the gap.** On real (not synthetic) history, the reviewed
   decision graph comes within ~15 points of the state resolver on
   governing-state correctness. The extra semantics are not earning their cost.
3. **The ontology starts growing.** Holding ≥90% on real history requires more
   than roughly ten exclusion reasons, any domain-specific branch, a scope
   taxonomy, or authority delegation rules. That is the overcomplicated-ontology
   outcome this spike was meant to detect.
4. **False contests dominate.** Normalized string equality proves too brittle and
   real corroborating claims are routinely reported as contested, such that
   deciding agreement requires a model in the resolution path.
5. **No behavior change.** Agents given resolved state produce work no better
   than agents given top-k retrieval on tasks where the governing state changed.
6. **Stale-state leakage appears.** Any leakage above 0% on real history that is
   not traceable to a missing annotation. The zero-leakage property is the
   single most valuable result here; losing it removes the reason to continue.

## Reproducing

```bash
.venv/bin/intransient state bench
```

Offline, deterministic, zero provider calls. Reports are written to the ignored
`eval/private/statebench/` directory. Inspect one resolution directly:

```bash
.venv/bin/intransient state resolve "Which database governs the payments service?" --scope payments --workspace ./workspace
```

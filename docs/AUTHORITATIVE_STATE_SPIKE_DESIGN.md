# Authoritative Knowledge State — spike design note

This is the internal design note for the go/no-go spike on
**Authoritative Knowledge State Resolution**. It records what the existing
implementation already provides, what is genuinely missing, and the smallest
set of additional semantics the decision cases require.

Baseline: PR #15 head (`codex/navigation-controller-v2`, `f4f837c`).
Nothing in this note authorizes a permanent architecture. It exists to answer
one question:

> Can Intransient reliably determine *what governs now, why, and according to
> whom* in situations where ordinary memory, retrieval, or a reviewed decision
> graph returns a plausible but wrong or stale answer?

## 1. Reusable unchanged

These boundaries are load-bearing for authoritative-state resolution and are
reused without modification.

| Existing capability | Why it is sufficient |
| --- | --- |
| Immutable capture, content blobs, capture records | Evidence fidelity is a precondition for "why"; nothing about authority changes it. |
| Normalized discussions and `source_ids` / `source_sha256` | Supplies the provenance half of an authoritative answer for free. |
| Proposal runs and the frozen distillation schema v1 | Governance fields must *not* be model-proposed (see §3.1); the frozen schema stays frozen. |
| Human review boundary (`proposed → confirmed`) | Remains the trust gate. Authority is layered on top, not substituted for it. |
| Confirmed Markdown knowledge with YAML frontmatter | `show_node` returns raw frontmatter, so an additive `governance:` block needs no parser change. |
| `supersedes` relationship + `get_knowledge_history` | Already models replacement and exposes the supersession component. |
| `MemoryNavigationService` bounded tools | Provides the shared retrieval surface for the candidate *and* both baselines. |
| `EvidenceResolver` / `EvidenceBundle` v1 | Already produces deterministic, versioned, provenance-bearing evidence with `complete` / `partial` / `insufficient`. The state resolver wraps it; it does not replace it. |
| `navigation_eval.build_workspace` | Builds fixtures through the real trust boundaries (ingest → propose → review). StateBench extends it rather than writing canonical files directly. |
| Rebuildable SQLite index | Stays derived and disposable. |

## 2. What is missing

The Evidence Bundle answers *"which trusted records are relevant, and where did
they come from?"*. It does not answer *"which one governs?"*. Concretely:

1. **No authority.** `confirmed` is the only trust signal. Two engineers can
   each confirm a contradictory claim and the resolver has no basis to prefer
   either, nor to say that neither may govern the area in question.
2. **No scope.** Every confirmed claim is implicitly global. A payments-specific
   exception and a platform-wide rule are indistinguishable, so a legitimate
   scoped exception looks like a contradiction and an unrelated area's decision
   looks like a competitor.
3. **No validity time.** `confirmed_at` records when a record was *written*, not
   the period it *governed*. `as_of` questions ("what governed on February 1?")
   cannot be answered except by proxy, and a decision that expires without a
   replacement cannot be represented at all.
4. **No contest state.** Bundle status is about *evidence sufficiency*
   (`complete` / `partial` / `insufficient`), not about *state resolvability*.
   There is no way to say `CONTESTED`, and no way to distinguish "we never knew"
   from "what we knew stopped governing".
5. **No non-governing classification.** A stale but highly relevant confirmed
   document is selected by lexical relevance exactly like a governing decision.
   The bundle has no `excluded_as_stale` concept, so a consumer cannot tell
   which retrieved records must *not* be treated as current.
6. **No supporting-evidence link.** A benchmark that motivated a decision is
   reachable only if it happens to share vocabulary with the question.

Items 1–5 are the substance of the thesis. Item 6 is small but is required by
the mandated question *"which evidence supports the current state?"*.

## 3. Minimum additional semantics

### 3.1 Governance is a review-time property, not a distillation output

The single most important design decision: `scope`, `authority`, and validity
are asserted by the **human reviewer at confirmation time**, never by the model.

This falls out of the existing architecture rather than being bolted on. The
frozen proposed-knowledge schema v1 permits only `derived_from` and
`supersedes` relationships and has no governance fields, so a provider
*structurally cannot* claim authority for its own output. The frozen prompt and
schema hashes are unchanged by this spike.

`confirmed` therefore keeps its existing meaning ("a human reviewed this"), and
`authoritative` becomes a separate, additional property ("this authority may
govern this scope, and no higher authority or later claim displaces it here").

### 3.2 Node-level `governance` block (additive frontmatter)

```yaml
governance:
  topic: database-engine        # which question this claim answers
  scope: payments               # where it applies (hierarchical, "/"-separated)
  authority: architecture-team  # according to whom
  valid_from: 2026-01-06T00:00:00Z
  valid_until: null             # null = open-ended; may be ended by supersession
```

All five fields are optional. A node without a `governance` block is an
ordinary confirmed node: still retrievable and still valid evidence, but never
a *governing claim*. This keeps every existing fixture and workspace valid.

**Why `topic` is separate from `scope`.** Scope alone cannot serve as the
contest key. `payments/database` would have to hold both "PostgreSQL is the
engine" and "connections must use TLS", which do not compete; and encoding the
subject into the path (`payments/database-engine/eu`) makes an unrelated
sub-subject look like a scoped exception. Two claims compete only when they
share a `topic` **and** their scopes overlap. This is the minimum pair that
makes "most specific scope wins" mean anything.

### 3.3 Workspace authority policy

One canonical file, `governance/authorities.yaml`:

```yaml
authorities:
  - id: architecture-team
    rank: 30
    governs: ["/"]          # scope prefixes this authority may govern
  - id: security-team
    rank: 40
    governs: ["security"]
  - id: individual-engineer
    rank: 10
    governs: ["/"]
```

`rank` orders competing authorities. `governs` expresses that an authority may
not govern an area at all — which is what makes *insufficient authority*
(a lone engineer unilaterally setting security policy) distinguishable from
*current* (a lone authorized claim). Rank alone cannot express that.

This is a flat list, not an ontology. It has no inheritance, no roles, no
delegation, and no permissions model.

### 3.4 Relationships: one added, one deliberately rejected

* **`supports`** — added. A non-governing record that backs a claim (a
  benchmark, an incident review). Required by "which evidence supports the
  current state?" and not derivable: a benchmark need share no vocabulary with
  the decision it motivated.
* **`contradicts`** — **rejected**. Contradiction is *derived*: two governing
  claims with the same `topic` and overlapping scope that are not related by
  supersession and whose normalized statements differ are contested by
  construction. Adding the relationship would mean a human has to hand-label
  every conflict the resolver is supposed to find on its own — which would also
  make any benchmark result circular.
* `derived_from` and `supersedes` are unchanged.

Because `supports` cannot be proposed (frozen schema), it is attached at review
time like the governance block.

### 3.5 Resolution states

```text
CURRENT      one authorized claim governs the requested scope at as_of
CONTESTED    two or more equally authorized claims disagree and none supersedes
SUPERSEDED   what governed here has ended and nothing governs the scope now
INSUFFICIENT no governable claim, an unauthorized-only claim, or ambiguous topic
```

`SUPERSEDED` and `INSUFFICIENT` are deliberately distinct: "this stopped
governing" is actionable, "we never knew" is not the same message to an agent.

## 4. What would require a large ontology or a rewrite (and is therefore excluded)

* **Semantic agreement detection.** Deciding whether two differently worded
  statements *mean* the same thing is not deterministic. The spike uses
  normalized string equality for corroboration and reports every remaining
  disagreement as contested. This is a real, named limitation, not a solved
  problem.
* **Scope ontology.** No taxonomy, no synonyms, no scope aliasing. Scopes are
  literal `/`-separated paths compared by prefix.
* **Authority delegation / RBAC.** Explicitly out of scope; `governs` is a flat
  prefix allowlist, not a permission system.
* **Automatic topic assignment.** The resolver matches a question to a topic
  lexically over the *same* retrieval surface the baselines use. Ambiguity is
  surfaced as `INSUFFICIENT`, not resolved by a model.
* **Index migration.** Governance is read from canonical Markdown, which is the
  source of truth. `rebuild_index` validates governance blocks so malformed
  files produce actionable errors, but no index schema bump is required. This is
  O(nodes) per request and is a known scaling limitation of the spike.
* **Numeric confidence.** Still excluded, per the product brief.

## 5. Evaluation design (summary)

Full detail lives in `docs/AUTHORITATIVE_STATE_DECISION.md`.

The comparison isolates one variable. All three systems receive **the same
candidate retrieval surface**; they differ only in what they do afterwards.

* **Baseline A — memory/retrieval.** Lexical relevance over confirmed knowledge
  *and* sources, preferring non-superseded and recent records. Not crippled: it
  gets recency, `current`, and the whole corpus.
* **Baseline B — reviewed decision graph.** Confirmed knowledge only, follows
  `supersedes` to the head of the chain, reports provenance, and answers
  `insufficient` when nothing matches. It also answers `as_of` using
  `confirmed_at`, which requires no new semantics — this is deliberately the
  strongest honest version of a competitor's "decision extraction + graph".
* **Candidate — Intransient State Resolver.** Full governance resolution.

A **no-scope-hint ablation** runs the candidate without the structured `scope`
parameter, deriving scope lexically like the baselines, so that any advantage
attributable purely to a richer request contract is visible and reported
separately.

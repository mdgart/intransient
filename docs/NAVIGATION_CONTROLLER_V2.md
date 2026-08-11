# Navigation Controller v2

## Decision boundary

Navigation Controller v1 established that retrieval was not the primary
bottleneck: passive search scored 17/30, deterministic active navigation 18/30,
the real planner 11/30, and the oracle control 30/30 on the same frozen corpus.
The tools can express the expected paths. V2 therefore changes orchestration,
action validity, evidence selection, insufficiency, and answer grounding—not
retrieval, canonical knowledge, or Knowledge Lens v1.

## V1 root-cause classification

The retained live report showed eight invalid-output stops after useful
navigation. V1 used one nullable response envelope for unrelated tool and
terminal transitions. The API could validate the envelope while local
discrimination later rejected incompatible tool arguments or terminal fields.
V1 then failed closed immediately and discarded useful evidence; it had no
bounded repair transition or sanitized invalid-action subtype.

The eight rubric-classified unsupported answers were not homogeneous. Several
were supported paraphrases with correct evidence IDs, but the frozen lexical
rubric requires answer sentences to occur verbatim in evidence. The scoring rule
and corpus remain frozen. V2 mechanically renders selected canonical statements
instead of asking the navigation planner to paraphrase them.

Other V1 causes were incomplete multi-hop evidence, failure to stop as
insufficient, missing provenance selection, and inadequate use of structured
current/historical fields. Prompt changes alone cannot enforce these properties.

The V1 trace format recorded the terminal stop but not the rejected action or a
validation subtype. The eight cases can therefore be classified concretely only
to the last valid state below; claiming a more specific rejected field from the
retained report would be fabrication.

| V1 invalid case | Last valid state | V2 prevention |
| --- | --- | --- |
| multi-hop deploy recovery | selected deployment record after five tools | explicit evidence ledger, terminal selection, one repair |
| multi-hop auth incident | five searches, final search empty | no-progress detection, missing-requirement terminal |
| provenance source only | source found after two tools | source IDs are selectable evidence |
| temporal storage current | source found after four tools | structured current/history fields and terminal selection |
| conflicting launch rumor | five searches, final search empty | empty-search loop prevention and insufficiency |
| insufficient data residency | four tools, final source search empty | explicit missing requirements |
| insufficient credential storage | five tools, final search empty | explicit missing requirements and repair bound |
| insufficient incident owner | incident source found after four tools | insufficiency cannot be upgraded to an answer |

Responsibility is deliberately split: the strict schema bounds shapes; runtime
validation discriminates transitions; controller state prevents loops and
post-terminal tools; deterministic orchestration materializes provenance; the
V2 prompt explains selection policy; grounded rendering prevents invented prose;
and documentation identifies the lexical unsupported-claim rubric as an
evaluation limitation without changing it.

## State machine

```text
NAVIGATING
  ├─ navigate(valid read-only tool) ────────────────┐
  ├─ invalid action → one sanitized repair → retry │
  ├─ complete(observed evidence, no missing claims) → ANSWER_READY
  └─ insufficient(material missing requirements) ──→ INSUFFICIENT

ANSWER_READY → deterministic grounded renderer → ANSWERED
INSUFFICIENT → fixed insufficiency renderer → STOPPED
repair exhaustion / provider / budget error → FAILED
```

Navigation and answering are separate. The provider selects navigation actions
and evidence IDs but cannot provide answer prose. `GroundedAnswerGenerator` has
no tools and can emit only selected canonical statements or source content. An
insufficient terminal state cannot be upgraded to a confident answer.

## Mechanical guarantees

- Every response is locally discriminated as exactly `navigate`, `complete`, or
  `insufficient`.
- Legal tool names are supplied at runtime; arguments must match the chosen tool.
- Terminal selections must reference observed stable IDs.
- `complete` requires evidence and forbids unresolved requirements.
- `insufficient` requires an explicit missing requirement.
- Navigation answer prose or reasoning fields are rejected.
- Identical calls and repeated empty searches are rejected as no-progress loops.
- Invalid actions get at most one repair request with a sanitized error code.
- Provider, step, result, and context failures remain fail-closed.
- Selected knowledge is materialized canonically and its `derived_from` source
  IDs are propagated into final provenance automatically.
- Current, superseded, source, relationship, and locator fields remain structured.

The strict API schema uses a nullable envelope because the provider API does not
accept `oneOf`; local validation supplies the discriminated-state guarantee.

## Safe insufficiency

An insufficiency action contains selected relevant evidence and explicit missing
requirements. The final response uses the standard insufficient-knowledge text
and preserves useful evidence/provenance separately. V2 failure classification
treats a correct insufficient stop as successful even when non-supporting audit
evidence is retained.

## Representative deterministic traces

- Multi-hop: `get_knowledge(decision-alpha-queue)` →
  `get_knowledge(discussion-alpha-overload-validation)` → select both → exact
  canonical grounded answer with both source IDs.
- Temporal: `get_knowledge_history(spec-alpha-retry-current)` → select current
  and historical records → preserve both statuses and provenance.
- Insufficient: `search_sources("November launch")` → retain the unconfirmed
  source as audit context → stop with missing “confirmed launch decision”.
- Invalid recovery: incompatible `get_knowledge` arguments → diagnostic
  `incompatible-tool-arguments` → one corrected action → success. A second
  invalid action terminates as recovery exhausted.

Traces contain safe inputs, stable IDs, sizes, statuses, and sanitized diagnostic
codes—not raw provider responses, reasoning, credentials, paths, or source bodies.

## Evaluation status

| Category | V1 answer correct |
| --- | ---: |
| Exact factual | 2/3 |
| Topic-to-detail | 0/3 |
| Multi-hop | 0/3 |
| Provenance-heavy | 2/3 |
| Temporal | 2/3 |
| Conflicting historical | 0/3 |
| Insufficient knowledge | 0/3 |
| Distractor-heavy | 1/3 |
| Cross-lens overlap | 2/3 |
| Passive should win | 2/3 |
| **Overall** | **11/30** |

V1 used 128 provider calls, 127,037 input tokens, 13,015 output tokens, and
113,128.876 ms mean latency per case. Provenance was 10/24 and insufficiency 0/3.

The V2 oracle/control passes 30/30 with 24/24 provenance, 3/3 insufficiency,
zero invalid actions, and no provider calls. This proves the V2 state machine and
renderer can express the frozen labels; it is not live-model evidence.

The requested live V2 subset and full run are blocked because the API account
returned `credit_balance_exhausted` after V1. No V2 recommendation should be
inferred until credits are restored and the same model/corpus are run. Detailed
derived reports remain ignored local data.

## Commands

```bash
intransient memory evaluate eval/navigation/corpus.yaml
OPENAI_API_KEY=... intransient memory evaluate eval/navigation/corpus.yaml \
  --planner model-v2 --model gpt-5.6-sol
```

V1 remains separately runnable with `--planner model-v1`.

# Model Navigation Controller

## Decision and scope

The 30-case dogfood identified planner/navigation failure as the dominant
bottleneck. This milestone evaluates a real provider-backed planner over the
existing read-only navigation service before changing retrieval or the Knowledge
Lens format.

This is an evaluation controller, not an autonomous agent. It cannot write,
confirm, reject, or mutate knowledge. Confirmed Markdown/YAML remains canonical;
SQLite remains derived and rebuildable.

## Architecture

The provider-neutral `ModelNavigationController` owns the bounded loop. A
provider returns one schema-validated `tool`, `answer`, or `insufficient` action.
`OpenAINavigationPlannerProvider` uses the Responses API with strict structured
output and `store=false`. The independent prompt and schema are versioned as
`navigation-planner-v1` under `eval/navigation/`; they are not distillation assets.

The controller does not request or persist chain-of-thought. Audit traces contain
tool names, bounded safe inputs, result IDs, sizes, status, provider/model name,
latency, and token totals. They exclude raw prompts, provider responses, workspace
paths, credentials, and transcript bodies.

## History-aware navigation

`get_knowledge_history ID` walks the bounded confirmed `supersedes` component in
both directions and returns current records, historical records, and explicit
edges. It does not infer history from dates or rewrite canonical records.

The planner begins with a relevant Knowledge Lens when useful, then broadens to
confirmed-knowledge search when lens contents are missing, irrelevant,
incomplete, or historical.

## Limits and failure behavior

Existing step, result, excerpt, and context-character limits remain hard limits.
Provider output is validated again locally. Provider errors, invalid actions,
and citations to unseen IDs fail closed with explicit stop reasons and no
evidence-bearing answer. Budget exhaustion also returns no grounded answer.

Model-specific failures distinguish retrieval, lens selection, failure to
broaden, history, provenance, unnecessary tool use, budget exhaustion, invalid
output, unsupported answers, false insufficiency, and false grounded answers.

## Commands

Offline controls remain the default and never call a provider:

```bash
intransient memory evaluate eval/navigation/corpus.yaml
```

Run the real planner only by explicit selection:

```bash
OPENAI_API_KEY=... intransient memory evaluate eval/navigation/corpus.yaml \
  --planner model-v1 --model gpt-5.6-sol --repeats 3
```

Run a private labeled question set without copying workspace content into reports:

```bash
intransient memory evaluate-workspace private-questions.yaml \
  --workspace /path/to/workspace --planner model-v1
```

Reports remain ignored derived data. They compare passive search, deterministic
active navigation, the deterministic fake control, and—when explicitly
enabled—the real model planner.

## Interpretation

The fake planner is an oracle-style contract control, not a quality result. A
single live run is qualitative evidence, not statistical proof. Repeated live
runs are needed to characterize variance before a Proceed, Revise, or Stop
decision. Do not add hybrid retrieval or a new Knowledge Lens format unless this
comparison supplies evidence for that change.

## Current evidence

Offline validation covers structured actions, fail-closed invalid output,
provider failure, explicit insufficiency, lens-to-search broadening, multi-hop
history navigation, bounds, safe traces, the unchanged 30-case controls, and
private-workspace command wiring.

One authorized live run on 2026-08-11 used `gpt-5.6-sol` with
`navigation-planner-v1`. The first schema canary correctly failed closed because
the API does not permit `oneOf` in strict response schemas. After replacing that
schema with a strict nullable envelope and local action normalization, the full
30-case run completed:

| Strategy | Answer correct | Evidence correct | Provenance | Insufficiency |
| --- | ---: | ---: | ---: | ---: |
| Passive search | 17/30 | 4/30 | 0/24 | 1/3 |
| Deterministic active | 18/30 | 13/30 | 15/24 | 0/3 |
| Fake planner control | 30/30 | 30/30 | 24/24 | 3/3 |
| Real model planner | 11/30 | 16/30 | 10/24 | 0/3 |

The real planner made 128 provider calls, used 127,037 input tokens and 13,015
output tokens, averaged 3.267 memory operations and 113,128.876 ms per case, and
reported no price because the harness intentionally does not hard-code mutable
provider pricing. The local derived report recorded eight rubric-classified
unsupported answers, eight invalid model actions, three provenance misses, two
historical/current confusions, and one retrieval miss. Unsupported-answer
classification is a deterministic lexical rubric and should not be treated as a
human semantic judgment.

Recommendation: **Revise**. The real planner underperformed both passive and
deterministic navigation, failed all insufficiency cases, and had unacceptable
latency. The next work should tighten action semantics, expose sanitized invalid-
action subtypes, add an aggregate wall-clock/request budget, and rerun before
considering hybrid retrieval or Knowledge Lens v2. The committed fake remains a
contract canary, not a quality result.

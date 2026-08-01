# Intransient

Intransient is an AI-native project memory: a durable, human-readable network of
discussions, decisions, specifications, and artifacts that an AI explores before
working and updates after working.

The distillation spike has passed with caveats. The current baseline is
`distillation-v2` with schema v1. The next phase is to build the first
end-to-end, human-reviewed Intransient workflow.

## Current scope

- Preserve source discussions as immutable evidence.
- Distill reviewable knowledge proposals with source provenance.
- Support four initial node types: discussion, decision, spec, and artifact.
- Support confirmed knowledge, rejection, and supersession.
- Evaluate extraction quality on pre-labeled real conversations.

## Explicitly out of scope

- The portable-binding and conformance experiments
- Action certificates, receipts, gateways, Faramesh, and GitHub Safe Outputs
- A production web application
- A graph database or elaborate ontology
- Automatic promotion of AI inferences to confirmed knowledge

## Repository map

- [AGENTS.md](AGENTS.md): durable instructions and scope guardrails
- [Product brief](docs/PRODUCT_BRIEF.md): authoritative product definition
- [Sources and connectors](docs/SOURCES_AND_CONNECTORS.md): cross-provider
  ingestion, access, storage, and privacy model
- [Distillation spike](docs/DISTILLATION_SPIKE.md): the first empirical test
- [Artifact promotion policy](docs/ARTIFACT_POLICY.md): boundary between retained
  source interactions and proposed artifacts
- [Seed corpus](eval/corpus/001-planning-exchange.md): initial smoke-test input
- [Ground truth](eval/ground-truth/001-planning-exchange.yaml): labels written
  independently of a distiller output

## Status

Distillation spike: passed with caveats.

Current baseline: `distillation-v2` with schema v1.

Next phase: build the first end-to-end human-reviewed Intransient workflow.

The next product slice is:

```text
ingest source
→ retain immutable discussion/event
→ distill proposed nodes
→ human accept/reject/edit
→ persist confirmed Markdown knowledge
→ index relationships
→ browse/query the graph
```

This is a product boundary, not an implementation in this PR. No database, UI,
graph library, MCP server, connector, or new ontology is selected here. The
disposable Python harness below remains available to reproduce and extend the
qualitative distillation evaluation.

## Distillation spike harness

Requires Python 3.11+ and one OpenAI API key. Generated runs are ignored by Git.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
export OPENAI_API_KEY='your-key'
```

Activate the environment again in each new terminal before running the CLI:

```sh
source .venv/bin/activate
```

GitHub Actions secrets are not automatically available in a local terminal.
Set `OPENAI_API_KEY` locally only when intentionally running an authorized live
evaluation, and never commit it.

Run the seed transcript with the default recorded model identifier (`gpt-5.6`):

```sh
intransient-distill run eval/corpus/001-planning-exchange.md
```

Prompt version 1 remains frozen as the backward-compatible baseline and default.
Select version 2 explicitly:

```sh
intransient-distill run eval/corpus/001-planning-exchange.md \
  --prompt-version distillation-v2
```

Each run writes `raw-response.json`, `metadata.json`, and—only after validation
succeeds—`validated-output.json` beneath `eval/runs/`. Metadata records provider,
model, prompt version, timestamp, and source information but never credentials.

Validate previously recorded structured output independently:

```sh
intransient-distill validate output.json eval/corpus/001-planning-exchange.md \
  --output validated-output.json
```

Generate the qualitative comparison report after validation:

```sh
intransient-distill report \
  eval/ground-truth/001-planning-exchange.yaml \
  eval/runs/RUN/validated-output.json \
  --output eval/runs/RUN/comparison.md
```

Run all matching, pre-labeled corpus files in isolation and generate one report
per corpus plus a qualitative aggregate index:

```sh
intransient-distill batch
```

Select specific corpus IDs by repeating `--corpus-id`:

```sh
intransient-distill batch \
  --corpus-id discussion-0002 \
  --corpus-id discussion-0004
```

Only after the prewritten synthetic challenge labels are merged and frozen, run
the challenge batch with this exact command:

```sh
intransient-distill batch \
  --prompt-version distillation-v2 \
  --corpus-dir eval/corpus \
  --ground-truth-dir eval/ground-truth \
  --corpus-id discussion-0007 \
  --corpus-id discussion-0008 \
  --corpus-id discussion-0009
```

After installing this checkout, rerun an authorized private five-case corpus
entirely outside the repository with this exact command (set
`PRIVATE_EVAL_ROOT` to its absolute external directory first):

```sh
PRIVATE_EVAL_ROOT=/absolute/path/to/private-five-case-evaluation
intransient-distill batch \
  --corpus-dir "$PRIVATE_EVAL_ROOT/corpus" \
  --ground-truth-dir "$PRIVATE_EVAL_ROOT/ground-truth" \
  --output-dir "$PRIVATE_EVAL_ROOT/runs" \
  --prompt-version distillation-v2
```

Default batch output remains beneath the gitignored `eval/runs/` directory.
Each model request contains only one transcript, its canonical document
locators, the selected prompt, and schema version 1; ground truth is loaded only
after validated model output is recorded. The index links reports and groups the
existing qualitative error taxonomy for human review without calculating
small-sample precision or recall.

See [the corpus-labeling guide](docs/CORPUS_LABELING.md) and the templates in
`eval/templates/` before adding evaluation material.

The report's text-similarity suggestions are reviewer aids, not precision
measurements. A human must judge semantic equivalence and must not alter the
ground truth merely to match a model result.

Run checks:

```sh
pytest
ruff check .
ruff format --check .
```

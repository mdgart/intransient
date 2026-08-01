# Intransient

Intransient is an AI-native project memory: a durable, human-readable network of
discussions, decisions, specifications, and artifacts that an AI explores before
working and updates after working.

The repository is currently in the distillation-spike phase. The first question
is not whether we can render a graph. It is whether an AI can reliably promote
useful knowledge from real project conversations without turning speculation
into project truth.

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
- [Seed corpus](eval/corpus/001-planning-exchange.md): initial smoke-test input
- [Ground truth](eval/ground-truth/001-planning-exchange.yaml): labels written
  independently of a distiller output

## Status

The repository is in the model-backed distillation-spike phase. The disposable
Python harness below evaluates extraction quality; it does not select the
production application stack or architecture.

## Distillation spike harness

Requires Python 3.11+ and one OpenAI API key. Generated runs are ignored by Git.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
export OPENAI_API_KEY='your-key'
```

Run the seed transcript with the default recorded model identifier (`gpt-5.6`):

```sh
intransient-distill run eval/corpus/001-planning-exchange.md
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

Batch output remains beneath the gitignored `eval/runs/` directory. Each model
request contains only one transcript, prompt version 1, and schema version 1;
ground truth is loaded only after validated model output is recorded. The index
links reports and groups the existing qualitative error taxonomy for human
review without calculating small-sample precision or recall.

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

# Evidence Resolver demo checkpoint

## What this proves

This executable checkpoint demonstrates the corrected product boundary:

```text
KnowledgeRequest
    → EvidenceResolver
    → EvidenceBundle v1
        → ReferenceEvidenceConsumer
        → GenericContextExporter
```

Intransient resolves portable, governed evidence. It does not require a chat UI
or an answer-generating model. The resolver depends on neither consumer. The
reference renderer is a compatibility example; the context exporter emits the
same deterministic bundle bytes for an external model or tool.

The demo uses the sanitized navigation corpus and normal workspace builders. It
makes no provider call and contains no private capture.

## Prepare the sanitized workspace

From the repository root:

```bash
.venv/bin/python eval/navigation/evidence_resolver_demo.py init \
  /tmp/intransient-evidence-demo
```

The helper only builds the existing sanitized fixture. Every scenario below
uses the product `memory resolve` command and the real `KnowledgeRequest`,
`EvidenceResolver`, and `EvidenceBundle` implementations.

## Demo scenarios

### 1. Exact stable resource — `complete`

```bash
.venv/bin/intransient memory resolve \
  --request "Who owns the September release?" \
  --start decision-release-owner \
  --workspace /tmp/intransient-evidence-demo --format human
```

Expected highlights:

```text
Evidence Bundle v1
Resolution status: complete
Model assistance: not used
- decision-release-owner (confirmed-knowledge, current, selected)
- discussion-management-review (source, not-applicable, provenance)
- decision-release-owner -[derived_from]-> discussion-management-review
Provider calls: 0
```

The known ID bypasses search. Canonical knowledge and its source are attached in
three deterministic operations.

### 2. Current versus historical — `complete`

```bash
.venv/bin/intransient memory resolve \
  --request "What is the current canonical knowledge store?" \
  --start decision-postgres-canonical --temporal current \
  --workspace /tmp/intransient-evidence-demo --format human
```

The bundle marks `decision-postgres-canonical` as `current`, retains
`decision-markdown-canonical` as `superseded`, and records:

```text
decision-postgres-canonical -[supersedes]-> decision-markdown-canonical
```

Historical evidence stays retrievable without being presented as current.

### 3. Multi-resource lens resolution — `complete`

```bash
.venv/bin/intransient memory resolve \
  --request "Why did Alpha adopt a queue and what later event validated it?" \
  --requirement "queue isolates downstream overload" \
  --requirement "queue backpressure kept billing responsive" \
  --lens lens-reliability \
  --workspace /tmp/intransient-evidence-demo --format human
```

The two requirements select `decision-alpha-queue` and
`discussion-alpha-overload-validation`. The bundle includes lens-membership and
source-provenance paths for both nodes.

### 4. Partial knowledge — `partial`

```bash
.venv/bin/intransient memory resolve \
  --request "Resolve storage and backup ownership requirements." \
  --requirement "PostgreSQL current canonical knowledge store" \
  --requirement "archived backup encryption key owner" \
  --start decision-postgres-canonical \
  --workspace /tmp/intransient-evidence-demo --format human
```

`requirement-001` is supported, `requirement-002` is unresolved, and the
supported evidence remains present. The status is `partial`, not `insufficient`
or `resolver-error`.

### 5. Trusted knowledge absent — `insufficient`

```bash
.venv/bin/intransient memory resolve \
  --request "Which confirmed policy defines data residency in Brazil?" \
  --workspace /tmp/intransient-evidence-demo --format human
```

Resolution completes successfully, selects no confirmed evidence, and returns
`insufficient` with `requirement-001` unresolved. Operational failure is a
separate `resolver-error` state.

## Portable JSON bundle

Use `--format json` with any command above. JSON output is only the authoritative
Evidence Bundle; it excludes diagnostics and operation traces.

```json
{
  "format_version": 1,
  "status": "complete",
  "request": {
    "text": "Who owns the September release?",
    "starting_resource_ids": ["decision-release-owner"],
    "lens_id": null,
    "temporal_requirement": null,
    "require_confirmed": true
  },
  "requirements": [{
    "id": "requirement-001",
    "text": "Who owns the September release?",
    "status": "supported",
    "supported_by": ["decision-release-owner"]
  }],
  "evidence": [
    {
      "resource_type": "confirmed-knowledge",
      "id": "decision-release-owner",
      "canonical_locator": "intransient://decision-release-owner",
      "resolution_role": "selected",
      "temporal_status": "current",
      "trust": {
        "state": "confirmed",
        "derivation": "explicit-in-source",
        "review_basis": "human-confirmed"
      }
    },
    {
      "resource_type": "source",
      "id": "discussion-management-review",
      "locator": "intransient://discussion-management-review",
      "resolution_role": "provenance",
      "temporal_status": "not-applicable",
      "trust": {
        "state": "source-evidence",
        "review_basis": "not-confirmed-knowledge"
      }
    }
  ],
  "relationship_paths": [{
    "type": "derived_from",
    "source": "decision-release-owner",
    "target": "discussion-management-review"
  }],
  "unresolved_requirement_ids": [],
  "resolution": {
    "model_assistance_used": false,
    "selector": null,
    "selected_resource_count": 2
  }
}
```

Actual evidence records also contain their bounded statements, excerpts,
source metadata, and structured relationships. The normative structural schema
is [Evidence Bundle v1](schemas/evidence-bundle-v1.schema.json).

## Two consumers, one unchanged bundle

```bash
.venv/bin/python eval/navigation/evidence_resolver_demo.py consumers \
  /tmp/intransient-evidence-demo
```

The command shows the reference rendering, exporter media type, bundle SHA-256,
and `context_exporter_preserved_bundle: true`. The generic exporter returns
`EvidenceBundle.to_json()` unchanged.

## Authority boundary

The JSON bundle is authoritative context. Human output places resource-use
statistics, operations, and sanitized diagnostics below:

```text
--- Non-authoritative operations and diagnostics ---
```

`ResolverResult.context_payload()` returns only the bundle. A consumer never
needs to treat traces, retry codes, or operational failures as project facts.

## Intentionally unimplemented at this checkpoint

- No paid or fake model-assisted candidate ranking demo.
- No provider adapter, MCP server, UI, or chat destination.
- No embeddings, Knowledge Lens v2, permissions expansion, or retrieval redesign.
- No broad replacement of the historical navigation evaluation.
- No claim that the deterministic lexical resolver is production quality.

The optional selector contract already rejects unoffered candidate and
requirement IDs, supports `no-supported-candidate`, and uses bounded recovery.
Broader resolver evaluation and migration wait for review of this checkpoint.

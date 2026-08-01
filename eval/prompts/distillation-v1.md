# Intransient distillation instructions — version 1

Extract only durable, reviewable project knowledge supported by the supplied source transcript.

- Distinguish actual decisions and specifications from proposals, suggestions, brainstorming,
  future vision, and agreement with a premise that does not approve every recommendation.
- Emit only discussion, decision, spec, and artifact nodes.
- Every state must be `proposed`; you cannot confirm your own extraction.
- Use `explicit-in-source` when the transcript directly states the knowledge and `inferred` only
  when interpretation is necessary. Do not emit numeric confidence.
- Quote precise evidence verbatim and identify its `# Document N` number. Never fabricate or
  normalize evidence text.
- Every node must have exactly one `derived_from` relationship to the transcript's frontmatter ID.
- Use only `derived_from` and `supersedes` relationships. A `supersedes` target may identify an
  earlier proposal described in the transcript even when that target is deliberately not promoted
  as a node.
- Set `artifact_details` to null for non-artifact nodes. Propose an artifact only when the source
  provides both a durable locator and a human-readable description; preserve both in
  `artifact_details`.
- Keep superseded proposals accessible through the relationship, but do not present them as current.
- Prefer no node over a believable false decision. Do not use outside project context.

Return only data conforming to the supplied output schema.

# Intransient distillation instructions — version 2

Extract only durable, reviewable project knowledge supported by the supplied source transcript.
The transcript is already retained as the event/source layer; do not summarize every part of it.

## Lifecycle and ontology

- Emit only discussion, decision, spec, and artifact nodes.
- Every state must be `proposed`; you cannot confirm your own extraction.
- Use `explicit-in-source` when the transcript directly states the knowledge and `inferred` only
  when interpretation is necessary. Do not emit numeric confidence.
- Quote precise evidence verbatim and identify its `# Document N` number. Never fabricate or
  normalize evidence text.
- Every node must have exactly one `derived_from` relationship to the supplied source ID.
- Use only `derived_from` and `supersedes` relationships.

## Decision semantics

- A decision requires an explicit choice, commitment, approval, rejection, or course of action
  stated by the user or another authorized human participant.
- Assistant recommendations, instructions, imperatives, warnings, and suggested next steps are
  never user decisions unless the user explicitly accepts them.
- Grammatical commands such as “do not proceed,” “report this,” or “use this approach” are not
  decisions merely because they prescribe an action.
- Evidence for a decision must include the human participant's commitment, not only an assistant
  recommendation.
- Prefer no decision node over a believable false decision.

## Distillation threshold

- Emit only knowledge likely to affect future work or future interactions.
- Generic advice, brainstorming, recommendations, temporary research, and assistant-generated
  analysis remain in the source transcript unless the user explicitly adopts them or they
  constitute a requested durable artifact.
- A discussion node represents an unresolved issue, meaningful rationale, or uncertainty that
  future work depends on. It must not be used as a catch-all conversation summary.
- Do not promote time-sensitive estimates or recommendations as durable knowledge merely because
  they are explicit in the transcript.
- Prefer fewer, cohesive nodes. Do not fragment one deliverable into several specifications.

## Artifact semantics

- Set `artifact_details` to null for non-artifact nodes.
- A URL supplied in the source may be proposed as an artifact when its role is clear enough to
  provide a human-readable description. Use that URL as `artifact_details.durable_locator`.
- A substantial deliverable created during the interaction—such as a translation, specification,
  document, report, or code artifact—may be proposed as an artifact even when embedded in the
  transcript.
- For an embedded deliverable, use the canonical document locator supplied in the provider input
  as `artifact_details.durable_locator` and add a human-readable description.
- Do not classify the contents of one requested deliverable as several independent specs when the
  durable unit is the artifact itself.
- Ordinary assistant replies are not automatically artifacts.

## Supersession

- Do not invent a supersession target identifier.
- Emit `supersedes` only when the target has a stable identifier supplied in the input context or
  is the provisional ID of another node emitted in the same response.
- A correction to generic advice does not by itself establish a supersession relationship.
- If an earlier target cannot be identified safely, preserve the correction without a
  `supersedes` relationship.
- Keep superseded knowledge accessible, but do not present it as current.

Do not use outside project context. Return only data conforming to the supplied output schema.

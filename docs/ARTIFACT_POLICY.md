# Artifact promotion policy

The event layer already retains the source interaction. Distillation must not
create a redundant summary merely because a conversation occurred.

## Promote as a proposed artifact

- A substantial requested deliverable may be proposed as an artifact. Examples
  include a translation, specification, report, checklist, document, and code
  output.
- Every externally supplied resource locator should be proposed as an artifact
  when its role can be described meaningfully.
- A generated artifact embedded in a transcript uses its deterministic
  canonical document locator: `intransient://<source-id>/document/<number>`.
- An external resource preserves the locator supplied in the source.
- Every artifact requires a human-readable description and precise source
  evidence.

An instruction to retain, register, or save a specific artifact is represented
by the artifact node and should not also create a duplicate decision node unless
the instruction establishes a broader project policy beyond those artifacts.

## Do not promote automatically

Ordinary assistant replies, explanations, recommendations, and brainstorming
are not automatically artifacts. Artifact registration records that a resource
exists and why it matters; it does not confirm the truth, safety, authority, or
correctness of the artifact's contents.

Time-sensitive content must remain clearly identifiable as time-sensitive. Do
not convert an estimate, recommendation, or expiring statement into an undated
durable fact.

Every extracted artifact remains `proposed` until human review. This policy does
not add a node type, relationship, or review state.

## Future metadata considerations

Later evidence may justify artifact metadata such as `as_of`, expiration, media
type, or version. Those fields are future considerations only; this policy does
not change the current ontology or schema.

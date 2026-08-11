# Knowledge Lens

## Status

Canonical product decision with a minimal explicit-pinning runtime implemented
by the Active Memory Navigation spike.

> A Knowledge Lens is a living, governed sub-network of Intransient knowledge
> that can be connected to a skill or agent.

**Knowledge Lens** supersedes the earlier terms **Knowledge View** and
**Memory Lens**.

## Principles

- Skills connect to Knowledge Lenses, not copied documents.
- A lens can combine pinned knowledge with dynamic inclusion rules.
- Newly confirmed related knowledge may enter a lens automatically.
- Unreviewed proposals remain pending and are not trusted skill context.
- A skill may search a lens and propose changes but cannot confirm its own
  knowledge.
- One lens may serve multiple AI tools, and a skill may use multiple lenses.

The initial motivating example is a `mauro-interview` skill connected to a
living interview-preparation Knowledge Lens. As relevant interview knowledge is
confirmed, the lens may evolve without copying a new static document into the
skill.

## Implemented in the spike

- Canonical YAML records in `lenses/` with stable ID, title, description,
  creation provenance, explicit confirmed-knowledge pins, and optional source
  references.
- Explicit CLI creation that refuses overwrite and validates all references.
- Derived, rebuildable SQLite membership and search tables.
- Bounded `list_lenses` and `read_lens` navigation operations.
- Read-only use by the deterministic active-navigation controller.
- Fail-closed protection against pending, rejected, missing, or malformed lens
  members.

The runtime does not copy confirmed knowledge into the lens. Pins remain stable
references to canonical records. Reading a lens does not confirm, edit, or
promote anything.

## Planned, not implemented

- Dynamic inclusion rules.
- Autonomous proposals for lens changes.
- Automatic lens evolution after new confirmations.
- Multi-agent or multi-user permissions.
- Skill and provider-specific agent bindings.
- Hosted synchronization.
- Richer graph traversal.
- Vector or hybrid search.
- A learned navigation policy.
- Lens management or graph visualization interfaces.

The initial format is intentionally narrow. Evidence from dogfooding should
determine whether and how governed lens amendment/versioning is added.

The 30-case memory-navigation dogfood found that explicit pins help orientation
for well-named lenses, but single-lens selection and incomplete static
membership can omit relevant confirmed knowledge held by another lens. This is
evidence for a future governed Lens v2 experiment; it does not authorize
automatic membership changes.

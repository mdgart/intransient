# Knowledge Lens

## Status

Canonical product decision; implementation is planned and explicitly outside
the browser-capture preview.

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

This decision establishes terminology and governance direction only. Lens
execution, inclusion rules, skill bindings, automatic updates, and user
interfaces require later design and implementation.

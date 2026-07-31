---
id: discussion-0001
type: discussion
title: Planning exchange about project memory and adjacent conformance work
source: user-provided conversation
documents: 3
---

# Document 1

The response is good — better than most "is this a real product" answers because
it's honest that the pieces exist and correctly identifies that the
differentiation is in the AI's behavior (explore before working, update after,
register artifacts with provenance) rather than the graph visualization. The
event layer / knowledge layer split is the strongest part, and "filesystem-first,
graph-index second" is the right architectural call. Markdown + frontmatter +
SQLite index is exactly where I'd start too.

That said, a few things it glosses over or gets slightly wrong:

It underplays the actual hard problem. Storage and schema are the easy 20%. The
hard 80% is distillation quality: can the AI reliably tell a decision from a
musing, dedupe near-identical notes, detect that a new statement supersedes an
old one without being told? That's an eval problem, not an architecture problem,
and the response treats it as a solved step in a flowchart ("AI distillation" →
done). In practice this is where the landfill risk lives, even with the
two-layer design. If I were you I'd prototype the distillation step first, with
real transcripts from your own projects, before building any graph tooling. If
the promoted knowledge is 70% accurate, the whole thing is dead regardless of
how elegant the schema is.

The proposed schema is too big. Twelve node types and ten relationship types on
day one is an ontology you'll spend more time maintaining than using. Start
with maybe four: decision, spec, artifact, discussion — plus supersedes and
derived_from. Let the rest earn their way in when you actually feel the pain of
their absence. Rigid taxonomies imposed upfront is the classic
knowledge-management failure mode (see: every corporate wiki).

The competitive picture is missing the most relevant threat. It compares
against memory infrastructure (Cognee, Zep, Letta) but the real convergence is
coming from the coding-agent side: CLAUDE.md / agent memory files, spec-driven
dev tools like Kiro and GitHub's spec-kit, and the general trend of agents
maintaining their own project context. Your wedge — "durable project memory for
AI-assisted software development" — is right, but that's exactly the space the
big agent platforms are moving into. Your moat, if there is one, is the
provenance and supersession semantics, which nobody is doing well.

The obvious tie-in it can't see: this overlaps heavily with your
receipts/conformance project. Your receipts are a tamper-proof event layer for
agent actions; this is a distilled knowledge layer for agent context. Same
underlying shape — immutable events, promoted/attested artifacts, provenance
chains. There might be one substrate here, not two projects. "Why does this
artifact exist and can you prove what produced it" is a single question that
both systems answer halves of.

Practical suggestion: dogfood it as the memory system for the conformance spike
itself. Small, real, and you'll find out within two weeks whether the
distillation step actually works — which is the only question that matters
right now.

# Document 2

This is a strong revision — it took the critique seriously and came back with
something more coherent rather than just agreeing. The "proves what happened
vs. interprets what it means" framing is the right articulation of the trust
boundary, and the proposed/confirmed/rejected/superseded lifecycle is exactly
the mechanism that prevents AI inferences from silently becoming project truth.
The context manifest is the sleeper idea in there: it's effectively a receipt
for context consumption, which is the natural mirror of your receipts for
actions. That's worth keeping even if everything else changes.

A few things I'd still push on:

**Drop the numeric confidence field.** confidence: 0.82 is pseudo-precision —
LLM self-reported confidence is poorly calibrated, and a number like that
invites downstream code to threshold on something meaningless. The review state
is the real epistemic signal. If you want gradation, make it categorical
(explicit-in-source vs. inferred) which describes how the claim was derived
rather than pretending to quantify how likely it's true.

**The precision gates are fine directionally but check your sample size.**
15–25 discussions might yield only 30–50 real decisions. At that scale, "90%
precision" is separated from 80% by a couple of labeling judgment calls. Treat
week 1 as qualitative signal-finding — what kinds of errors does it make, are
the false decisions believable or obviously wrong — rather than a statistical
gate. Believable false decisions are the kill criterion; a clean numeric
threshold on a tiny sample isn't.

**You're both generator and reviewer.** Solo dogfooding means labeling bias:
you'll unconsciously grade extractions of your own conversations generously
because you know what you meant. Acceptable for a spike, but write the labels
before looking at what the distiller produced — jot down "the decisions in this
discussion were X, Y" first, then compare. Cheap blinding, big difference.

**Week 2 has no control.** "Did memory improve the output" is unanswerable
without a baseline. Run a few tasks both ways — memory available vs. cold start
— even informally. Otherwise you'll get the very failure mode the response
itself warns about: better-feeling, more confident outputs that you can't
distinguish from actually better ones.

**Watch the sequencing.** The one place I'd disagree with the revised
recommendation: don't let this replace the binding-portability spike — that was
your go/no-go criterion for the conformance project, and it's still the question
that determines whether the receipts concept survives contact with Faramesh and
GitHub Safe Outputs. Merging two unproven projects into one bigger unproven
project is how both die. Do the binding spike first (or in parallel if it's
genuinely small), and let the distillation eval be spike two on the same
substrate. If binding portability fails, the knowledge projection is a
standalone product decision again, and you'd want to know that before investing
in the shared substrate.

The end-state vision — certificates that bind both the artifact and the
confirmed knowledge context that produced it — is genuinely differentiated.
Nobody's doing that. But it's the reward for both spikes passing, not the
starting point.

# Document 3

This has converged to a solid plan, and honestly there's not much left to
critique — which is itself the signal. Three rounds of refinement have squeezed
out most of the conceptual risk. The remaining risk is now almost entirely
empirical, and no amount of further planning will reduce it. The marginal value
of another revision pass is near zero; the marginal value of running Spike 1 is
everything.

Two small things before you close the planning doc:

**Watch "using the same event format where convenient" in Spike 2.** That
phrase is the one soft spot — it's how the shared substrate sneaks back in before
it's earned. For the distillation spike, the "event format" can literally be a
folder of markdown transcripts with filenames as IDs. If you find yourself
designing an event schema that serves both spikes, stop; that's the merge
happening prematurely. The two spikes should be allowed to have embarrassingly
incompatible formats. Reconciling them later is cheap if both pass, and wasted
work if either fails.

**Decide the Spike 1 timebox now, while you're objective.** Kill criteria are
easy to write and hard to honor — especially on a solo project where nobody
else will call it. Write down: how many days before binding portability either
works or you declare it blocked, and what "blocked" means (e.g., "requires
forking Faramesh" or "certificate format can't survive Safe Outputs' execution
model without gateway-specific hacks"). Future-you, three weeks deep and
emotionally invested, will not make that call cleanly. Present-you can.

One observation worth banking for later, whatever happens: this three-document
exchange is itself a perfect test corpus for the distiller. It contains real
decisions (drop numeric confidence, four node types, spike sequencing), real
supersessions (the merged-substrate recommendation was proposed and then
explicitly walked back), brainstorming that shouldn't become decisions, and
agreement-with-premise moments that aren't approvals. If the distiller can
correctly extract "decision-0001: spikes stay separate, supersedes:
merge-recommendation" from these transcripts, that's a genuinely meaningful
smoke test — and you already have the ground truth in your head.

Go run the binding spike.

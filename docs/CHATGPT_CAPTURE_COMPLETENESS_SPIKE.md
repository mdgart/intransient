# ChatGPT capture-completeness spike

## Status and finding

This is an experimental, developer-installed workflow. It is not production
ready. A retained authenticated DOM snapshot corrected the diagnosis of one
36-message run, and a later run showed that safely resolved lower-priority roots
were being counted as fatal. The corrected authenticated 36-message run passed
the finalized-array, reconciliation, serializer, preview/save, boundary, root-
selection, and scroll-restoration checks and produced `reachable`. Cancellation
and unchanged-retry behavior also passed. Adding one user/assistant turn created
a distinct immutable 38-message snapshot without mutating the 36-message
capture. That run passed every capture and persistence invariant but exposed a
separate scroll-restoration failure. The implementation now keeps capture
completeness, persistence correctness, and reading-position restoration as
three distinct results. The authenticated 38-message retest passed all three:
19 user and 19 assistant messages, stable IDs, both boundaries, one connected
sequence, `completed`, `reachable`, and successful `current-bottom`
restoration. The recommendation is now **Proceed**.

The first real Intransient dogfood run completed the full capture, distillation,
human-review, confirmation, and search path. Its source nevertheless contained
only part of a long ChatGPT conversation. Later discussion, including the
confirmed **Knowledge Lens** terminology, was absent. The distiller could not
recover evidence that capture never retained.

Loaded-DOM capture remains truthful and useful, but it is not sufficient as the
mainstream experience when ChatGPT virtualizes or lazily loads conversation
turns.

### Authenticated-browser evidence

A four-message conversation exposed stable IDs, reached both boundaries,
reconciled one connected sequence without gaps, cycles, or conflicts, restored
the reading position, and produced `reachable`. Repeating unchanged content was
idempotent. Extending the conversation produced a new immutable snapshot under
the same external conversation ID. One expanded run reported restoration
failure even though it visibly returned to the same message with a small pixel
offset.

A 30-message conversation (15 user and 15 assistant messages) reached both
boundaries and observed one connected sequence over 34 windows, including 12
duplicate windows. It reported 15 structural conflicts and therefore persisted
truthful `partial` coverage. Manual inspection found all 30 turns plus beginning,
middle, and ending canaries once and in order.

The collector did not persist raw observation windows, so the original live
diagnostic cannot be retroactively split into categories. A sanitized fixture
matching the observed counts and order reproduces the exact old total as eight
multiple-predecessor and seven multiple-successor classifications. The old
algorithm treated each consecutive pair in a transient rendered subset as an
immediate global adjacency. When another window supplied an omitted middle
message, the earlier order-consistent shortcut looked like a second predecessor
and successor. The graph was not contradictory; those edges were transitive.

After the conversation expanded to 32 messages, the transitive-edge correction
passed its live retest: 16 user messages, 16 assistant messages, stable IDs,
both boundaries, one component, zero structural conflicts, and `reachable` with
`stable-id-connected-boundaries`.

Manual inspection of that transcript appeared to show Assistant 15 content
again after User 16 and before Assistant 16. This motivated nearest-message
ownership, hidden/inactive filtering, and nested-root handling. Those remain
important safeguards, but they did not explain the apparent repeat.

The same conversation later expanded to 36 messages and reported 18 user, 18
assistant, zero other, stable IDs, both boundaries, and one connected sequence,
but completeness was `partial` with `dom-structure-conflict`. The serialized
ending appeared to contain User 15, Assistant 15, User 16, Assistant 15 again,
then Assistant 16 through Assistant 18.

The retained authenticated DOM disproved the stale-record interpretation. Turn
containers used `data-turn-id`/`data-turn-id-container`; message nodes used
`data-message-author-role` and stable `data-message-id`. User 16's body itself
contained a copied transcript wrapper heading. There was no extra assistant
message between User 16 and Assistant 16, and extraction had correctly produced
36 unique records.

The earlier false conflict came from the final Markdown framing audit. It scanned every
line for wrapper-looking headings, so arbitrary source text could be mistaken
for a generated section. Message bodies may contain copied transcripts,
headings, examples, blockquotes, lists, code fences, or unmatched-looking
format strings. They are opaque source content and cannot safely be parsed to
infer transcript structure.

The same authenticated conversation was then retested on the corrected
serializer build. It again produced exactly 36 unique messages (18 user, 18
assistant, zero other), found stable IDs, reached both boundaries, formed one
connected component, restored the same visible message, and preserved the
copied heading inside User 16. Reconciliation conflicts and every final-sequence
and serializer invariant were zero; preview and saved bytes were equal. It was
still marked `partial` only because `domStructureConflictCount` was 77.

Those 77 events had an exact one-to-one counterpart in
`lower-priority-content-roots-ignored`. There were zero ambiguous stable owners,
stable-owner role conflicts, stable-owner content conflicts, distinct DOM owners
sharing an ID, inactive-branch uncertainties, reconciliation conflicts, or
sequence conflicts. The adapter had incremented a generic visible-root conflict
as soon as multiple distinct candidates were observed, before its existing
priority step selected one and ignored the lower-priority alternatives. The
finalized transcript was already correct. This established that the remaining
failure was conflict accounting, not extraction fidelity.

The earlier DOM work remains necessary: authoritative roots must still be
selected, hidden/accessibility/inactive branches pruned, and writing-block
headers and controls excluded while repeated content-bearing prose is
preserved. Those DOM concerns are now kept separate from serializer structure.
Privacy-safe aggregate DOM and serializer diagnostics now distinguish resolved
root selection from genuine ownership, reconciliation, and emission failures
without retaining DOM, IDs, or content.

### Operational retest after corrected root accounting

The remaining cancellation, unchanged-retry, and immutable-snapshot tests were
run against the same authorized authenticated conversation. Only aggregate
diagnostics and canonical capture metadata were inspected; transcript content,
cookies, credentials, tokens, raw DOM, and browser-private state were not
retained or committed.

Cancellation passed. The collection was cancelled before save, the popup
discarded its pending preview, and the canonical discussion set, immutable blob
set, derived capture index, capture identities, and file fingerprints remained
unchanged.

The unchanged retry passed. The first corrected save contained 36 messages—18
user and 18 assistant—with stable IDs, both boundaries, one connected sequence,
successful restoration, `completed`, and `reachable`. Repeating collection and
save without changing the conversation reused the same capture identity. Its
content hash, canonical hash, capture timestamp, coverage metadata, canonical
file, and raw blob were unchanged, and no duplicate snapshot or blob appeared.

The immutable-snapshot portion of the expanded test also passed. After exactly
one new user/assistant turn, collection found 38 messages—19 user and 19
assistant—with stable IDs, both boundaries, one connected sequence, no gap,
cycle, reconciliation conflict, DOM conflict, or sequence-invariant failure.
All finalized and serializer counts were 38; preview/save equality was true.
Across 42 observed windows, 61 multiple-root observations were matched by 61
resolved selections and 61 safely ignored lower-priority roots, with zero
unresolved visible-root conflicts and zero fatal DOM conflicts.

The 38-message collection passed the capture and persistence gates but failed
the then-coupled restoration gate. Restoration reported
`different-visible-message`; the old implementation rewrote the stop reason to
`scroll-restore-failed` and completeness to `partial`. The explicit partial-save
action created a new capture and new content blob under the same external
conversation identity. The prior 36-message capture, blob bytes, hashes,
timestamp, counts, coverage metadata, and provenance remained unchanged. That
historical run motivated the independent restoration model below.

### Authenticated retest after restoration separation

The corrected build was reloaded against the same authorized 38-message
conversation. The popup reported 19 user messages, 19 assistant messages, zero
other messages, stable IDs, both boundaries reached, one connected sequence,
`completed`, `reachable`, and `current-bottom` restoration. Because `reachable`
is emitted only after reconciliation, fatal DOM classification, finalized-array
validation, and serializer validation pass, this also establishes that no
content-affecting conflict or invariant failure survived the collection.

The normal **Save collected snapshot** action was available and succeeded. The
corrected reachable coverage metadata produced a distinct capture record while
reusing the existing immutable 38-message content blob. The canonical
discussion count increased by one and the blob count did not change. The prior
36-message capture and the historical partial 38-message capture retained their
original canonical fingerprints, content hashes, timestamps, counts, coverage,
and provenance. No metadata was merged or overwritten.

Only aggregate popup results and canonical metadata were recorded. Conversation
content, raw authenticated DOM, stable message IDs, cookies, credentials,
tokens, browser profiles, receiver state, and generated workspace data were not
added to the repository.

## Experimental collector

The extension now offers two explicit actions:

* **Remember loaded messages** retains the messages currently represented in
  the active conversation DOM.
* **Collect reachable conversation (Experimental)** attempts to scroll the
  active conversation, observe successive rendered windows, and reconcile them.

The collector runs only after a click. It reads semantic rendered DOM, preserves
the original scroll position, applies duration/iteration/no-progress limits,
supports cancellation, and restores the position after success or failure. It
does not fetch a provider API, read cookies, intercept network traffic, inspect
React state, call page-owned private functions, or access another tab.

Before any experimental snapshot is sent to the receiver, the popup shows
counts, stable-ID availability, boundary observations, chain connectivity,
conflicts, gaps, stop reason, a categorical coverage state, and a scrollable
Markdown transcript preview. Preview text remains local to the extension until
save. It is bounded to 64 KiB for popup responsiveness and says when the full
unsaved collection is larger. Saving requires a separate click. Partial or
unknown results are labeled **Save partial snapshot anyway** and are never
submitted silently. A restoration failure is instead shown as a non-fatal
warning and does not replace the normal save action when capture completeness
is `reachable`.

## Stable message identity and DOM windows

The adapter probes each semantic message container and its ancestors for a
`data-message-id`, then a sufficiently structured element `id`. This spike must
determine in a real browser whether those attributes are stable external
message identities across virtualization. Positional test IDs and message text
are not treated as stable identity.

Each observed window is an ordered sequence of records containing stable ID,
role, and extracted Markdown. Stable identity takes priority over content:
identical text under two IDs remains two messages. A repeated ID with changed
role or content is a conflict. Missing IDs stop reliable reconciliation rather
than triggering content-only deduplication.

For overlapping windows such as:

```text
Window A: m1 → m2 → m3
Window B:      m2 → m3 → m4
Window C:                m4 → m5
```

the browser-independent reconciler accumulates observed ordering edges and
deterministically topologically orders the graph. Repeated edges are idempotent.
Before testing branch shape, it removes an edge only when another observed path
already proves the same ordering, so transient subset shortcuts do not pretend
to be immediate neighbors. Multiple connected components indicate a gap.
Multiple predecessors or successors after this transitive reduction indicate a
genuine unresolved branch shape. A cycle indicates contradictory ordering.
Consecutive messages with the same role are preserved.

Within one observation, the adapter first assigns every semantic container to
its actual nearest DOM message owner and records stable-ID reuse separately.
Hidden, accessibility-only, and explicitly inactive branch containers are
excluded. A content root belongs only to its nearest semantic message.
Candidate roots are discovered and filtered before any body serialization.
Visible active leaves are preferred first. The outermost shell on each selected
leaf path is then serialized once, preserving legitimate shell prose while
excluding candidate branches outside that path. An explicit semantic boundary
also prunes nested message subtrees. This prevents a root called ignored from
already being present inside retained Markdown.

The terminal root on a surviving leaf path is selected by an explicit fixed
priority, highest first:

1. `[data-writing-block-content]`;
2. `[data-message-content]`;
3. `.markdown`; and
4. visible `[class~="whitespace-pre-wrap"]` plain text.

Multiple visible candidates are first recorded as
`multiple-visible-content-roots-observed`. If one candidate has strictly higher
priority, it is the authoritative root; the choice increments
`resolved-content-root-selections`, and distinct alternatives increment
`lower-priority-content-roots-ignored`. Equivalent serialized representations
inside the same DOM owner may collapse at this selection boundary, but content
is never used to deduplicate final message records or distinct stable IDs.
Incompatible candidates tied at the best priority increment
`unresolved-visible-content-root-conflicts`; the first node in DOM order does not
turn that unsafe choice into a resolved one.

ChatGPT writing-block shells are handled structurally. The authoritative
content-bearing body is serialized, while sticky headers, toolbars,
Edit/Copy/Send/Open-in-app controls, accessibility copies, and presentation
chrome are excluded. Repeated prose inside that body remains source content;
similar text in another turn is never treated as duplicate evidence by itself.

Each actual DOM owner produces at most one record. Exact role/content
representations collapse first inside that owner and then across distinct DOM
owners carrying the same stable ID. The diagnostics distinguish actual owner
nodes from stable-ID cardinality. Equal-authority incompatible roots or owner
representations retain a categorical conflict while only one deterministic
record reaches the window; they never become two records with the same stable
ID. Strictly lower-priority roots are resolved observations and do not make an
otherwise valid collection partial.

A repeated stable ID with changed role or normalized content remains a failure.
Two stable IDs are never collapsed merely because their text matches.
Paragraphs inside one selected path are never deduplicated, so intentionally
repeated prose is preserved verbatim in the normalized Markdown structure.

## Final sequence and transcript invariants

After window reconciliation, the collector copies and freezes the final message
array once. That array is the sole source of transcript structure. Message count
and user/assistant/other counts are derived directly from it, never from emitted
Markdown.

The renderer serializes each finalized message exactly once and records a
structured event containing its finalized-array index, object identity, role,
role ordinal, wrapper-emitted count, and body-emitted count. The event manifest
is created by the serializer itself. It is not reconstructed from transcript
text.

Before public coverage or a pending capture is created, validation requires:

* no repeated non-null stable ID in the final array;
* declared message count equal to final array length;
* declared/computed role counts equal and sum to message count;
* serializer event count equal to final array length;
* exactly one wrapper and one body event per finalized message;
* event indices cover the finalized array once, without duplicates, omissions,
  or outside indices;
* event order and source-object identity match the finalized array;
* event roles match their finalized messages;
* user, assistant, and other event counts match finalized role counts; and
* role ordinals equal `1..N` without repeats or gaps.

Message Markdown is never scanned for structural headings or fence state.
Literal `## User N`, `## Assistant N`, and `## Other N` lines, complete copied
transcripts, blockquotes, lists, inline code, fenced code, repeated headings,
and unmatched-looking fence strings remain untouched source content. They do
not independently produce a conflict.

The same finalized transcript string feeds the untruncated preview and the
pending CaptureRequest. Preview truncation only slices that string for display;
save never regenerates it from DOM or another array.

An invariant failure prevents `reachable` and uses the most specific compatible
partial basis, including `duplicate-stable-message`, `role-count-mismatch`,
`serializer-message-count-mismatch`, `serializer-wrapper-count-mismatch`,
`serializer-body-count-mismatch`, `serializer-duplicate-index`,
`serializer-omitted-index`, `serializer-outside-finalized-array`,
`serializer-order-mismatch`, `serializer-source-array-mismatch`,
`serializer-role-mismatch`, `serializer-ordinal-mismatch`, or
`preview-save-mismatch`. The ordinary save label is replaced by the explicit
partial-save action. No failure is silently repaired by removing paragraphs or
matching text.

## Coverage semantics

Coverage metadata describes collection evidence; it is not model confidence and
never claims provider-export completeness.

| User-facing state | Stored scope/status | Meaning |
| --- | --- | --- |
| Currently loaded messages | `currently-loaded-dom` / `unknown` | One rendered DOM snapshot only |
| Reachable active branch collected | `reachable-active-branch` / `reachable` | Both page boundaries were observed and one connected, conflict-free stable-ID sequence was reconciled |
| Partial collection | `reachable-active-branch` / `partial` | A content-affecting gap, conflict, mutation, final-sequence invariant failure, limit, or collection error occurred |
| Unknown completeness | `reachable-active-branch` / `unknown` | Stable identity or another prerequisite for reliable reconciliation was unavailable |

`reachable` means reachable through the active rendered branch under this
collector. It does not mean complete provider export. Reaching the current page
boundaries alone never establishes completeness. Reading-position restoration
is an operational UX result and cannot promote or downgrade capture evidence.

Capture Envelope v1 accepts an optional atomic set of provider-neutral fields:

* `capture_scope`
* `completeness_status`
* `collection_method`
* `completeness_basis`
* `message_count`
* `message_role_counts`

Old envelopes omit all six and remain valid. The fields participate in capture
identity, are written only on new captures, and are indexed in rebuildable
SQLite. Existing canonical sources are not rewritten.

## Diagnostics and privacy

The popup can display a local diagnostic record containing only extension and
adapter versions, window and role counts, stable-ID availability, duplicate
window count, boundary flags, component/conflict/cycle/gap state, aggregate
reconciliation/DOM category counts, final-sequence counts and invariant
categories, stop reason, elapsed time, categorical scroll restoration, a fixed
content-free restoration warning when needed, and configured limits.

The category counts distinguish:

* repeated-edge observation (non-conflicting);
* exact duplicate semantic containers (non-conflicting when contiguous and
  identical);
* multiple-predecessor and multiple-successor conflicts after transitive
  reduction;
* role and content mutation;
* stable-ID collision or reuse;
* contradictory ordering;
* branch-shaped structure; and
* other structural conflict.

Separate DOM structure counts distinguish candidate semantic containers,
actual DOM owners, stable identities, duplicate candidates per owner, distinct
DOM owners sharing a stable ID, nested semantic observations/subtrees, ignored
hidden/accessibility/inactive candidates, ancestor content shells, nested and
selected roots, exact same-DOM-owner collapses, exact cross-owner/same-ID
collapses, multiple visible root observations, resolved root selections,
lower-priority roots ignored, unresolved visible-root conflicts, ambiguous
stable owners, and stable-owner role/content conflicts.

`domStructureConflictCount` is derived by one fixed classifier from only:

* `unresolved-visible-content-root-conflicts`;
* `ambiguous-stable-message-owners`;
* `stable-owner-role-conflicts`; and
* `stable-owner-content-conflicts`.

Reconciliation retains its separate branch, mutation, ordering, and cycle
failures. Observation counters—including multiple candidates, resolved
selections, lower-priority roots, ancestor shells, nested roots, hidden roots,
and writing-block chrome—cannot become fatal merely because they are added to
diagnostics. A separate fixed conflict-category map makes the fatal derivation
auditable in the popup diagnostic.

Final-sequence diagnostics contain only the unique reconciled-ID count, final
array count, declared message count, finalized role counts, serializer message,
wrapper, and body event counts, serializer per-role event counts, ordinal
mismatch count, duplicate/omitted/outside-index counts, preview/save equality,
duplicate final-ID count, a validity flag, and fixed invariant-failure category
counts. Only fixed category names, aggregate numbers, and the equality boolean
leave the adapter. Unexpected DOM or sequence category keys are dropped at the
collector boundary. Diagnostics no longer contain fields whose purpose was to
detect wrapper-shaped strings inside source content.

Diagnostics exclude transcript text, title, URL, external conversation ID,
message IDs, tokens, workspace paths, raw DOM, cookies, browser storage, and
user identity, or hashes derived from message content or IDs. They are not
transmitted remotely. Synthetic tests include secret text and stable-ID canaries,
prove they exist in unsafe reconciliation state, and prove they are absent from
serialized diagnostics. Transcript preview content is deliberately separate
from diagnostics.

## Scroll restoration

Restoration is evaluated independently from capture completeness:

* If collection starts at the bottom, restoration targets the current bottom.
  This succeeds within the boundary tolerance even when a newly added turn
  changes the visible stable-message anchor.
* If collection starts in the middle and a stable visible-message anchor is
  available, the collector first restores the original pixel position to
  render the virtualized neighborhood, then relocates that same stable message
  and corrects its container-relative offset within 32 pixels.
* If the stable anchor cannot be found, the original pixel scroll position is
  the fallback and is evaluated with the same 32-pixel tolerance.
* A top-origin collection restores the top boundary.

A failed attempt remains explicit as `scrollRestored: false`, a categorical
`scrollRestorationStatus`, and a fixed non-fatal preview/diagnostic warning. It
does not change `completed`, the capture completeness basis, `reachable`, or the
normal save action when every capture requirement passed. `partial` remains
reserved for failures that can affect captured content.

## Stop conditions and limitations

Defaults are a 30-second duration, 120 render observations, four no-progress
observations, a 250 ms render wait, and the receiver's existing 2 MiB request
limit. Collection also stops for cancellation, active response streaming,
missing stable IDs, detached scroll containers, page mutation, conflicts, gaps,
or unexpected collector errors.

The browser DOM cannot prove that hidden branches, deleted turns, unloaded
provider-side history, tool activity, or invisible attachments were captured.
Appending messages is reliably detected when collection begins at the current
bottom; mutation detection from an arbitrary middle position remains weaker and
requires live evaluation. ChatGPT may change its DOM or stable-ID behavior at
any time.

## Manual authenticated-browser procedure

Reload the unpacked extension from this branch and use the same non-sensitive
authenticated conversation, now containing 38 messages, with unique known
phrases near the beginning, middle, and end.

1. Record the loaded-message count and current scroll position.
2. Run **Collect reachable conversation (Experimental)**.
3. Require stable IDs, top and bottom reached, one connected component, zero
   reconciliation conflicts, zero unresolved visible-root conflicts, zero fatal
   DOM conflicts, stop reason `completed`, and completeness `reachable`.
4. Require exactly 38 final messages: 19 user, 19 assistant, zero other.
5. In diagnostics, require unique reconciled ID count, final array count,
   declared count, serializer message count, wrapper event count, and body event
   count all equal 38; finalized and serializer role counts 19/19/0; duplicate,
   omitted, and outside-index counts zero; ordinal mismatch count zero;
   preview/save equality true; duplicate final-ID count zero; and every
   invariant-failure category zero.
6. Inspect the untruncated preview. Require strict User ordinals 1–19 and
   Assistant ordinals 1–19 with no repeats or gaps.
7. Require the generated wrapper sequence to continue through User 19 and
   Assistant 19 without repeats or gaps. The copied `## Assistant 15` heading
   must remain literal content inside User 16 and must not create another
   assistant record or a false DOM conflict.
8. Require the beginning, middle, and end canaries once and in order. Check
   headings, lists, quotes, inline code, fenced code, and visible attachment
   metadata.
9. Require `completed`, `reachable`, the unchanged
   `stable-id-connected-boundaries` basis, and the normal **Save collected
   snapshot** action.
10. Verify scroll restoration independently. A bottom-origin run succeeds when
    it returns to the current bottom even if the visible message changed. Any
    genuine failure must remain visible as a non-fatal warning without changing
    step 9.
11. Save explicitly, show the stored source through the CLI, and byte-compare
    the untruncated preview text with the persisted raw transcript.
12. Record all aggregate DOM ownership/root categories, especially actual owner
    count, stable identity count, duplicate owner candidates, distinct DOM
    owners sharing an ID, ancestor shells, nested semantic subtrees, inactive/
    hidden roots, selected roots, `multiple-visible-content-roots-observed`,
    `resolved-content-root-selections`,
    `lower-priority-content-roots-ignored`, and
    `unresolved-visible-content-root-conflicts`. Resolved selections may be
    nonzero; the unresolved and fixed fatal category counts must all be zero.
13. Search diagnostics for phrases, IDs, title, URL, tokens, paths, selectors,
    and other content canaries; none may appear.
14. Verify the prior 36-message capture, blob, metadata, and fingerprints remain
    unchanged. The existing 38-message blob must also remain immutable. Because
    corrected reachable coverage differs from the historical partial capture
    metadata while transcript bytes are unchanged, a new capture record may
    legitimately reference the existing 38-message blob; metadata is never
    merged into either record.

The corrected 36-message run and the prior operational tests already establish
cancellation, unchanged retry idempotency, and immutable expanded snapshots.
The authenticated 38-message rerun established successful current-bottom
restoration while all capture and persistence gates remained passed.

## Success and failure criteria

Proceed only if a real long-conversation test demonstrates stable IDs across
virtualized windows, deterministic connected ordering, beginning/middle/end
coverage, faithful formatting, independently reported restoration,
cancellation, immutable retry behavior, and content-free diagnostics. A
restoration failure is acceptable only when it is visible, non-fatal, and does
not change otherwise valid capture or persistence results.

Revise if stable IDs exist but DOM behavior causes unresolved mutation,
detachment, ordering, or privacy problems. Stop this strategy if stable identity
or overlapping windows are not exposed reliably enough to distinguish gaps and
duplicates.

Current recommendation: **Proceed.** The corrected 36-message run was
`completed` and `reachable`; cancellation saved nothing; an unchanged retry
reused the existing capture and blob; and one additional turn created a new
immutable 38-message snapshot without altering the previous capture. Root
accounting behaved correctly: resolved lower-priority choices remained
nonfatal and all genuine conflict categories were zero. The final authenticated
38-message retest remained `completed` and `reachable`, restored the current
bottom successfully, exposed the normal save action, reused the existing
content blob, created one distinct reachable capture record, and left both
earlier captures unchanged.

## Alternatives

| Strategy | Assessment |
| --- | --- |
| Currently loaded DOM capture | Implemented and truthful; insufficient for long virtualized conversations |
| Explicit scrolling and window reconciliation | Extraction, reconciliation, serializer bookkeeping, resolved-root accounting, and current-bottom restoration passed the final authenticated 38-message run |
| Repeated immutable snapshot reconciliation | Live cancellation, unchanged retry, and expanded immutable snapshots passed; this still cannot prove omitted middle turns were ever observed |
| User-provided ChatGPT export/import | Strong fallback when an authorized export contains the needed active branch; requires import-format work |
| User-provided shared or copied transcript | Practical fallback with user-visible scope; fidelity depends on supplied material |
| Provider-supported API/export integration | Preferred when a documented authorized interface becomes available; none is assumed here |
| Internal/private provider endpoints | Rejected for this spike due to authorization, stability, privacy, and credential risks |

If live DOM collection cannot meet the criteria, the supported fallback should
be an explicit user-provided export or copied transcript with truthful import
provenance, not private endpoint scraping.

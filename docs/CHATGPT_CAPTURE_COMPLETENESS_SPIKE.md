# ChatGPT capture-completeness spike

## Status and finding

This is an experimental, developer-installed workflow. It is not production
ready. A retained authenticated DOM snapshot corrected the diagnosis of the
latest 36-message run. The page contained 36 real stable message records—18
user and 18 assistant—and the apparent second Assistant 15 was a literal copied
Markdown heading inside User 16, not another message node or stale branch. The
`dom-structure-conflict` was a false positive from reparsing transcript body
text as generated wrapper structure. The serializer-bookkeeping correction
still requires an authenticated-browser retest.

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

The false conflict came from the final Markdown framing audit. It scanned every
line for wrapper-looking headings, so arbitrary source text could be mistaken
for a generated section. Message bodies may contain copied transcripts,
headings, examples, blockquotes, lists, code fences, or unmatched-looking
format strings. They are opaque source content and cannot safely be parsed to
infer transcript structure.

The earlier DOM work remains necessary: authoritative roots must still be
selected, hidden/accessibility/inactive branches pruned, and writing-block
headers and controls excluded while repeated content-bearing prose is
preserved. Those DOM concerns are now kept separate from serializer structure.
Privacy-safe aggregate DOM and serializer diagnostics will distinguish genuine
ownership, reconciliation, and emission failures on the next live run without
retaining DOM, IDs, or content.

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
submitted silently.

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

ChatGPT writing-block shells are handled structurally. The authoritative
content-bearing body is serialized, while sticky headers, toolbars,
Edit/Copy/Send/Open-in-app controls, accessibility copies, and presentation
chrome are excluded. Repeated prose inside that body remains source content;
similar text in another turn is never treated as duplicate evidence by itself.

Each actual DOM owner produces at most one record. Exact role/content
representations collapse first inside that owner and then across distinct DOM
owners carrying the same stable ID. The diagnostics distinguish actual owner
nodes from stable-ID cardinality. Conflicting visible roots or owner
representations retain a categorical conflict while only one deterministic
record reaches the window; they never become two records with the same stable
ID.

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
| Partial collection | `reachable-active-branch` / `partial` | A gap, conflict, mutation, final-sequence invariant failure, limit, or error occurred |
| Unknown completeness | `reachable-active-branch` / `unknown` | Stable identity or another prerequisite for reliable reconciliation was unavailable |

`reachable` means reachable through the active rendered branch under this
collector. It does not mean complete provider export. Reaching the current page
boundaries alone never establishes completeness.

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
categories, stop reason, elapsed time, categorical scroll restoration, and
configured limits.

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
collapses, ambiguous visible roots/owners, and same-owner role/content
conflicts.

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

Restoration is evaluated against the meaningful reading position. When a stable
visible message anchor is available, returning to that same message within 32
pixels of its prior relative offset succeeds. If no anchor geometry is
available, a 32-pixel scroll-position tolerance is used. A changed visible
message, changed top/bottom boundary state, larger relative offset, larger pixel
drift, or restoration error fails. A genuine restoration failure continues to
downgrade an otherwise completed collection to `partial`; this spike does not
separate UX restoration from coverage truth.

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
authenticated conversation that produced the 36-message failure, with unique
known phrases near the beginning, middle, and end.

1. Record the loaded-message count and current scroll position.
2. Run **Collect reachable conversation (Experimental)**.
3. Require stable IDs, top and bottom reached, one connected component, zero
   reconciliation conflicts, zero DOM conflicts, stop reason `completed`, and
   completeness `reachable`.
4. Require exactly 36 final messages: 18 user, 18 assistant, zero other.
5. In diagnostics, require unique reconciled ID count, final array count,
   declared count, serializer message count, wrapper event count, and body event
   count all equal 36; finalized and serializer role counts 18/18/0; duplicate,
   omitted, and outside-index counts zero; ordinal mismatch count zero;
   preview/save equality true; duplicate final-ID count zero; and every
   invariant-failure category zero.
6. Inspect the untruncated preview. Require strict User ordinals 1–18 and
   Assistant ordinals 1–18 with no repeats or gaps.
7. Require the ending exactly User 15, Assistant 15, User 16, Assistant 16, User
   17, Assistant 17, User 18, Assistant 18. The copied `## Assistant 15` heading
   must remain literal content inside User 16 and must not create another
   assistant record or a false DOM conflict.
8. Require the beginning, middle, and end canaries once and in order. Check
   headings, lists, quotes, inline code, fenced code, and visible attachment
   metadata.
9. Save explicitly, show the stored source through the CLI, and byte-compare the
   untruncated preview text with the persisted raw transcript.
10. Verify the original scroll position restores successfully.
11. Record all aggregate DOM ownership/root categories, especially actual owner
    count, stable identity count, duplicate owner candidates, distinct DOM
    owners sharing an ID, ancestor shells, nested semantic subtrees, inactive/
    hidden roots, selected roots, and ambiguities.
12. Search diagnostics for phrases, IDs, title, URL, tokens, paths, selectors,
    and other content canaries; none may appear.
13. Start again, cancel, and verify no pending or stored source is created.
14. Repeat the unchanged save and verify idempotent reuse.
15. Add a message, repeat, and verify a new immutable snapshot with the same
    external conversation ID.

The structural reconciliation corrections passed live, and the retained DOM
proved the 36-record extraction itself was correct. Repeat this complete
procedure after reloading the serializer-bookkeeping correction; synthetic
evidence alone does not authorize `Proceed`.

## Success and failure criteria

Proceed only if a real long-conversation test demonstrates stable IDs across
virtualized windows, deterministic connected ordering, beginning/middle/end
coverage, faithful formatting, restoration/cancellation, immutable retry
behavior, and content-free diagnostics.

Revise if stable IDs exist but DOM behavior causes unresolved mutation,
detachment, ordering, or privacy problems. Stop this strategy if stable identity
or overlapping windows are not exposed reliably enough to distinguish gaps and
duplicates.

Current recommendation: **Revise.** Structural reconciliation passed live, and
the retained DOM corrected the stale-assistant diagnosis. The content-based
wrapper audit has been replaced deterministically, but `Proceed` still requires
the authenticated 36-message procedure above to pass with exact
counts/ordinals, the copied heading preserved inside User 16, ordered canaries,
preview equal to saved content, zero genuine conflicts, `completed`,
`reachable`, and successful restoration.

## Alternatives

| Strategy | Assessment |
| --- | --- |
| Currently loaded DOM capture | Implemented and truthful; insufficient for long virtualized conversations |
| Explicit scrolling and window reconciliation | Structural reconciliation passed live; serializer bookkeeping still requires the 36-message retest |
| Repeated immutable snapshot reconciliation | Preserves history safely but cannot prove omitted middle turns were ever observed |
| User-provided ChatGPT export/import | Strong fallback when an authorized export contains the needed active branch; requires import-format work |
| User-provided shared or copied transcript | Practical fallback with user-visible scope; fidelity depends on supplied material |
| Provider-supported API/export integration | Preferred when a documented authorized interface becomes available; none is assumed here |
| Internal/private provider endpoints | Rejected for this spike due to authorization, stability, privacy, and credential risks |

If live DOM collection cannot meet the criteria, the supported fallback should
be an explicit user-provided export or copied transcript with truthful import
provenance, not private endpoint scraping.

# ChatGPT capture-completeness spike

## Status and finding

This is an experimental, developer-installed workflow. It is not production
ready. Authenticated-browser dogfooding has validated a small conversation and
the structural-conflict correction on a 32-message conversation. That retest
exposed a separate DOM extraction-fidelity defect: stale assistant content and
content such as email text could be repeated inside the persisted transcript.
The DOM ownership correction still requires an authenticated-browser retest.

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

Manual transcript inspection nevertheless found Assistant 15 content repeated
after User 16 and before Assistant 16. Email text could also occur twice inside
one assistant response. The adapter's `messageMarkdown()` implementation was
the unsafe boundary: it queried every matching descendant content root and
joined all nonempty results. It did not constrain candidates to their nearest
semantic-message owner, remove nested parent/child roots, or exclude hidden,
accessibility-only, and inactive-branch representations. That implementation
can serialize the same DOM-owned response more than once even when stable-ID
reconciliation correctly yields 32 records.

The original live DOM structure was not retained, so whether that page used a
nested root, stale same-ID semantic container, hidden representation, inactive
branch, or another supported category cannot be asserted retroactively. The
adapter now reports privacy-safe aggregate DOM structure categories so the next
live run can classify it without retaining DOM, IDs, or content.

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
its nearest stable message owner. Hidden, accessibility-only, and explicitly
inactive branch containers are excluded. A content root belongs only to its
nearest semantic message; an outer authoritative root replaces its nested
candidate roots, and the highest-priority visible active root is selected.
Exact duplicate representations collapse only inside the same stable owner.

If multiple conflicting visible roots or semantic representations remain under
one stable ID, the adapter preserves them as alternatives and reconciliation
reports mutation/collision rather than silently combining them. A repeated
stable ID with changed role or normalized content remains a failure. Two stable
IDs are never collapsed merely because their text matches. Paragraphs inside
one authoritative root are never deduplicated, so intentionally repeated prose
is preserved verbatim in the normalized Markdown structure.

## Coverage semantics

Coverage metadata describes collection evidence; it is not model confidence and
never claims provider-export completeness.

| User-facing state | Stored scope/status | Meaning |
| --- | --- | --- |
| Currently loaded messages | `currently-loaded-dom` / `unknown` | One rendered DOM snapshot only |
| Reachable active branch collected | `reachable-active-branch` / `reachable` | Both page boundaries were observed and one connected, conflict-free stable-ID sequence was reconciled |
| Partial collection | `reachable-active-branch` / `partial` | A gap, conflict, mutation, limit, or error occurred |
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
reconciliation category counts, stop reason, elapsed time, categorical scroll
restoration, and configured limits.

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

Separate DOM structure counts distinguish observed semantic containers and
stable owners; nested semantic containers; ignored hidden, accessibility-only,
and inactive-branch containers; exact same-owner representations; observed and
nested content roots; lower-priority roots; ambiguous visible roots; and
same-owner role/content conflicts. Only fixed category names and aggregate
integers leave the adapter. Unexpected category keys are dropped at the
collector boundary.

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

Use a long, non-sensitive ChatGPT conversation with unique known phrases near
the beginning, middle, and end.

1. Record the loaded-message capture count.
2. Run **Collect reachable conversation (Experimental)** and record the count.
3. Verify whether stable IDs are reported.
4. Verify top and bottom flags and connected-chain status.
5. Inspect the unsaved transcript preview and then explicitly save it. If the
   popup marks a bounded preview as truncated, save only non-sensitive test
   content and inspect the complete stored transcript afterward.
6. Confirm the stored transcript contains all three known phrases in order. For
   the 32-message regression conversation, confirm exactly 16 user and 16
   assistant headings, strict role ordinals 1–16, and no repeated Assistant 15
   content after User 16.
7. Check headings, lists, quotes, inline code, fenced code, and visible attachment
   metadata.
8. Verify the original scroll position is restored.
9. Start again, cancel, and verify no source is submitted.
10. Repeat an unchanged save and verify idempotent reuse.
11. Add a message, repeat, and verify a new immutable snapshot with the same
    external conversation ID.
12. Search the diagnostic output for phrases, IDs, title, URL, tokens, paths,
    and other content canaries; none may appear.
13. Record the aggregate DOM structure categories, especially nested semantic
    containers, duplicate same-owner representations, nested/hidden/
    accessibility/inactive content roots, and ambiguous visible roots.

The structural-conflict correction passed the first retest and produced the
32-message evidence above. After reloading this DOM-ownership correction,
repeat the procedure to validate exact transcript fidelity, structure category
counts, bounded transcript preview, and anchored restoration on the current
ChatGPT DOM.

## Success and failure criteria

Proceed only if a real long-conversation test demonstrates stable IDs across
virtualized windows, deterministic connected ordering, beginning/middle/end
coverage, faithful formatting, restoration/cancellation, immutable retry
behavior, and content-free diagnostics.

Revise if stable IDs exist but DOM behavior causes unresolved mutation,
detachment, ordering, or privacy problems. Stop this strategy if stable identity
or overlapping windows are not exposed reliably enough to distinguish gaps and
duplicates.

Current recommendation: **Revise.** The structural-conflict correction passed
live, and the extraction defect is reproduced and corrected deterministically.
`Proceed` still requires an authenticated-browser retest showing exactly 32
ordered messages without stale or nested content duplication while genuine
visible branch ambiguity continues to produce `partial`.

## Alternatives

| Strategy | Assessment |
| --- | --- |
| Currently loaded DOM capture | Implemented and truthful; insufficient for long virtualized conversations |
| Explicit scrolling and window reconciliation | Structural reconciliation passed a 32-message live retest; DOM ownership fidelity correction still requires retest |
| Repeated immutable snapshot reconciliation | Preserves history safely but cannot prove omitted middle turns were ever observed |
| User-provided ChatGPT export/import | Strong fallback when an authorized export contains the needed active branch; requires import-format work |
| User-provided shared or copied transcript | Practical fallback with user-visible scope; fidelity depends on supplied material |
| Provider-supported API/export integration | Preferred when a documented authorized interface becomes available; none is assumed here |
| Internal/private provider endpoints | Rejected for this spike due to authorization, stability, privacy, and credential risks |

If live DOM collection cannot meet the criteria, the supported fallback should
be an explicit user-provided export or copied transcript with truthful import
provenance, not private endpoint scraping.

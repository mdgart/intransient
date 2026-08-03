# ChatGPT capture-completeness spike

## Status and finding

This is an experimental, developer-installed workflow. It is not production
ready and has not yet passed the required authenticated-browser test.

The first real Intransient dogfood run completed the full capture, distillation,
human-review, confirmation, and search path. Its source nevertheless contained
only part of a long ChatGPT conversation. Later discussion, including the
confirmed **Knowledge Lens** terminology, was absent. The distiller could not
recover evidence that capture never retained.

Loaded-DOM capture remains truthful and useful, but it is not sufficient as the
mainstream experience when ChatGPT virtualizes or lazily loads conversation
turns.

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
conflicts, gaps, stop reason, and a categorical coverage state. Saving requires
a separate click. Partial or unknown results are labeled **Save partial snapshot
anyway** and are never submitted silently.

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

the browser-independent reconciler accumulates observed adjacency edges and
deterministically topologically orders the graph. Multiple connected components
indicate a gap. Multiple predecessors or successors indicate structural
conflict. A cycle indicates inconsistent observations. Consecutive messages
with the same role are preserved.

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
window count, boundary flags, component/conflict/cycle/gap state, stop reason,
elapsed time, scroll restoration, and configured limits.

Diagnostics exclude transcript text, title, URL, external conversation ID,
message IDs, tokens, workspace paths, raw DOM, cookies, browser storage, and
user identity. They are not transmitted remotely. Synthetic tests include a
secret canary and prove it is absent from serialized diagnostics.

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
5. Inspect the unsaved preview and then explicitly save it.
6. Confirm the stored transcript contains all three known phrases in order.
7. Check headings, lists, quotes, inline code, fenced code, and visible attachment
   metadata.
8. Verify the original scroll position is restored.
9. Start again, cancel, and verify no source is submitted.
10. Repeat an unchanged save and verify idempotent reuse.
11. Add a message, repeat, and verify a new immutable snapshot with the same
    external conversation ID.
12. Search the diagnostic output for phrases, IDs, title, URL, tokens, paths,
    and other content canaries; none may appear.

This procedure has not been run by Codex because no authenticated browser was
controlled during implementation.

## Success and failure criteria

Proceed only if a real long-conversation test demonstrates stable IDs across
virtualized windows, deterministic connected ordering, beginning/middle/end
coverage, faithful formatting, restoration/cancellation, immutable retry
behavior, and content-free diagnostics.

Revise if stable IDs exist but DOM behavior causes unresolved mutation,
detachment, ordering, or privacy problems. Stop this strategy if stable identity
or overlapping windows are not exposed reliably enough to distinguish gaps and
duplicates.

Current recommendation: **Revise.** Synthetic evidence shows that the algorithm
and privacy boundary are testable, but stable-ID availability and virtualization
behavior on a real ChatGPT page remain unverified.

## Alternatives

| Strategy | Assessment |
| --- | --- |
| Currently loaded DOM capture | Implemented and truthful; insufficient for long virtualized conversations |
| Explicit scrolling and window reconciliation | Implemented experimentally; requires live stable-ID and virtualization validation |
| Repeated immutable snapshot reconciliation | Preserves history safely but cannot prove omitted middle turns were ever observed |
| User-provided ChatGPT export/import | Strong fallback when an authorized export contains the needed active branch; requires import-format work |
| User-provided shared or copied transcript | Practical fallback with user-visible scope; fidelity depends on supplied material |
| Provider-supported API/export integration | Preferred when a documented authorized interface becomes available; none is assumed here |
| Internal/private provider endpoints | Rejected for this spike due to authorization, stability, privacy, and credential risks |

If live DOM collection cannot meet the criteria, the supported fallback should
be an explicit user-provided export or copied transcript with truthful import
provenance, not private endpoint scraping.

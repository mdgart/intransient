# Browser capture technical preview and completeness spike

## Scope

The first browser-capture vertical slice lets a user explicitly retain the
visible state of one ChatGPT conversation:

```text
ChatGPT conversation
→ click “Remember loaded messages”
→ authenticated loopback receiver
→ CaptureRequest / WorkspaceCaptureService
→ immutable content blob and capture record
→ sources list/show/filter
```

This is a developer-installed technical preview, not a browser-store release or
a claim of universal ChatGPT compatibility. Capture creates source evidence
only. It does not invoke a model, generate a proposal, confirm knowledge,
modify knowledge, or enable automatic/background capture.

That preview is complete. The current experimental spike adds a separate
**Collect reachable conversation (Experimental)** action that scrolls through
rendered DOM windows, reconciles stable message IDs when available, restores
the original reading position, and shows a coverage result plus a bounded
unsaved transcript preview before submission.
See [ChatGPT capture-completeness spike](CHATGPT_CAPTURE_COMPLETENESS_SPIKE.md).

## Architecture and HTTP contract

The Manifest V3 extension reads only the active tab after the user clicks the
capture button. A ChatGPT adapter creates deterministic Markdown and sends a
versioned payload from the extension service worker to the local receiver. The
receiver validates authentication, origin, content type, payload size, and
schema, then constructs a `CaptureRequest` and delegates to
`WorkspaceCaptureService`. It does not implement hashing, deduplication, blob
storage, canonicalization, or indexing itself.

Start the receiver with:

```sh
intransient receiver start --workspace ./my-project
```

It binds only to `127.0.0.1`, using stable non-privileged port `43119` by
default. Select another loopback port with `--port PORT`. There is deliberately
no host flag and no `0.0.0.0`/LAN mode.

The version 1 contract exposes only:

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/v1/status` | Authenticated receiver/workspace validation |
| `POST` | `/v1/captures` | Authenticated capture submission |
| `OPTIONS` | either endpoint | Restricted Chromium-extension preflight |

Capture requests use `application/json` and include
`capture_request_version: 1`, UTF-8 transcript text, a safe original filename,
`text/markdown` or `text/plain`, and Capture Envelope v1 metadata. Successful
responses expose a safe capture ID, content hash, provider/product/surface, and
`captured` or `already-remembered` status. Responses never contain a workspace
path, pairing token, raw transcript, or raw locator. The maximum HTTP request
body is 2 MiB.

## Security and privacy boundary

- The receiver listens on IPv4 loopback only; it is not a LAN service.
- A cryptographically strong token is generated with Python's `secrets` module
  or may temporarily be supplied with `--pairing-token`.
- Receiver state lives only at `.cache/receiver.json`, which is derived,
  ignored, and written with owner-only permissions where supported.
- The token never enters canonical source, proposal, review, or knowledge
  files. A newly generated token is shown once in the starting terminal for
  temporary developer pairing, but is not emitted in HTTP responses or request
  logs.
- Capture and authenticated status require `Authorization: Bearer TOKEN`.
- CORS permits a validated `chrome-extension://` origin and never enables
  credentials. CORS is an additional restriction, not authentication.
- Ordinary web-page origins, cookies, unknown fields, malformed UTF-8/JSON,
  mismatched content types, and oversized payloads are rejected.
- The extension stores only its loopback receiver URL and pairing token in
  extension-local storage. It does not receive or store ChatGPT cookies,
  session tokens, account credentials, or browser history.
- The receiver and extension add no telemetry and do not log transcript bodies.

CLI token handoff is temporary. A future installed companion should pair and
rotate credentials without asking the user to copy a token.

## Developer installation and pairing

1. Install the checkout and initialize a workspace as described in the README.
2. Run `intransient receiver start --workspace ./my-project` and keep the
   terminal open.
3. Open `chrome://extensions` in a Chromium browser.
4. Enable **Developer mode**, choose **Load unpacked**, and select this
   repository's `browser-extension/` directory.
5. Open the extension's **Connection setup** page.
6. Enter `http://127.0.0.1:43119` (or the selected port) and copy the new pairing
   token shown once by the receiver.
7. Save, open the extension popup, and use **Test connection**. The popup shows
   the authenticated workspace name, never its path.

## Remember a ChatGPT conversation

1. Open an authenticated conversation page beneath `https://chatgpt.com/c/…`.
2. Open the Intransient extension. It should identify ChatGPT and the connected
   workspace.
3. Click **Remember loaded messages**.
4. The popup reports the number of currently loaded messages and the user and
   assistant role counts. Repeating the unchanged capture reports **Already
   remembered** as a successful idempotent result with the same counts.
5. Verify through the existing CLI:

```sh
intransient sources list --workspace ./my-project \
  --source-provider openai --source-product chatgpt
intransient sources show CAPTURE_ID --workspace ./my-project
```

The adapter records `source_provider: openai`, `source_product: chatgpt`,
`source_surface: browser-chat`, and `capture_mode: browser-extension`. It adds
the conversation ID, sanitized locator, and title when they can be derived. It
does not invent workspace/project metadata.

## Extraction and snapshot semantics

The ChatGPT adapter locates semantically marked user and assistant message
containers, processes them in exact DOM order without assuming role
alternation, and serializes visible paragraphs, lists, block quotes, headings,
inline code, and fenced code blocks. Each content root belongs only to its
nearest semantic message. Candidate discovery, visibility/branch filtering, and
root selection now finish before serialization. An ancestor content shell is
never allowed to absorb descendant roots and then call them ignored; each shell
is serialized once along a selected leaf path, preserving shell prose while
excluding candidate branches outside that path. Visible active leaves are
preferred, and nested semantic subtrees are pruned at the serializer boundary.
Writing-block content bodies remain content-bearing roots, while sticky
headers, toolbars, Edit/Copy/Send/Open-in-app controls, accessibility copies,
and presentation chrome are excluded structurally.

After visibility, branch, ownership, and leaf-path filtering, terminal content
roots use this explicit precedence from highest to lowest:

1. `[data-writing-block-content]`;
2. `[data-message-content]`;
3. `.markdown`; and
4. visible `[class~="whitespace-pre-wrap"]` plain text.

The outermost shell on the winning leaf path is serialized so unique legitimate
ancestor prose is retained without admitting sibling candidate branches.
Multiple distinct candidates are an observation, not automatically an
ambiguity. One strictly higher-priority candidate produces a resolved selection
and the alternatives increment `lower-priority-content-roots-ignored`.
Incompatible candidates tied at the best priority remain an
`unresolved-visible-content-root-conflicts` failure; DOM order is never treated
as authority.

One DOM owner emits at most one record. Exact duplicates collapse only inside
one stable message identity; distinct stable IDs remain distinct even when
their text matches. Equal-priority incompatible roots and conflicting owner
representations remain explicit DOM conflicts and produce partial coverage. It
never deduplicates paragraphs inside the selected root, so intentional repeated
prose remains. Code language labels become Markdown fence identifiers; visible
labels, copy buttons, and other code-block controls are excluded from code
bodies. The adapter also excludes navigation, menus, buttons, feedback controls,
and unrelated page text. It strips URL query strings/fragments and sanitizes
generated `.md` names. No generated capture timestamp enters the transcript
bytes.

The experimental collector does not replace this path. It probes stable IDs on
semantic message elements or ancestors, observes overlapping windows while
scrolling, and uses a browser-independent directed-chain reconciler. Repeated
edges are idempotent, order-consistent transitive shortcuts are removed before
branch checks, and exact duplicate same-ID semantic containers collapse without
merging distinct IDs. Role/content mutation, ID reuse, irreducible branching,
contradictory ordering, cycles, and gaps still fail truthfully. The popup shows
a scrollable Markdown transcript preview before save; it is limited to 64 KiB
and clearly marks truncation. Partial or unknown results require an explicit
**Save partial snapshot anyway** action.

After reconciliation, the experimental path copies and freezes one final
message array. Message and role counts come directly from that array. One
renderer pass serializes every message once and records structured events for
the finalized index, role, role ordinal, generated wrapper, and body. Validation
compares those events with the frozen array; it never parses the emitted
Markdown to recover transcript structure. Literal headings such as
`## Assistant 15`, complete copied transcripts, repeated prose, and unmatched-
looking fences therefore remain opaque source content.

The preview and pending CaptureRequest reuse the one generated transcript
string; preview truncation is presentation-only. Duplicate final stable IDs,
declared-count disagreement, serializer duplication/omission, outside indices,
order, source-array, role or ordinal mismatch, wrapper/body-count disagreement,
or preview/save mismatch prevent `reachable`, set a categorical partial basis,
and suppress the normal save label in favor of the explicit partial-save
action. No invariant silently removes, merges, escapes, or rewrites body text.

Capture completeness and reading-position restoration are independent results.
For a middle-of-conversation starting point, restoration first returns to the
original pixel position so virtualized content can render, then relocates the
same visible stable message and corrects its relative offset within a 32-pixel
tolerance. If that anchor is unavailable, the original pixel position is the
fallback. A user who started at the bottom is returned to the current bottom;
conversation growth may legitimately change the visible anchor there. Starting
at the top restores the top boundary.

A failed restoration remains visible through `scrollRestored`,
`scrollRestorationStatus`, and a clear non-fatal warning in diagnostics and the
preview. It does not change otherwise valid `completed` / `reachable` capture
evidence or replace the normal save action. Diagnostics report only aggregate
reconciliation, DOM-ownership, and final-sequence categories plus categorical
restoration outcomes, never transcript text or stable IDs.
DOM diagnostics separately report
`multiple-visible-content-roots-observed`,
`resolved-content-root-selections`,
`lower-priority-content-roots-ignored`, and
`unresolved-visible-content-root-conflicts`. The fatal DOM count is derived only
from the last category plus ambiguous stable owners and stable-owner role or
content conflicts; observation-only counters cannot change completeness.

The existing Capture Envelope model remains authoritative:

- identical visible Markdown plus identical normalized provenance is
  idempotent and reuses one capture and one blob;
- additional visible messages produce a new immutable blob and capture
  snapshot, even with the same external conversation ID;
- another authorized provenance path may create another capture referencing
  identical bytes;
- metadata is not merged; and
- an explicit capture-ID conflict is rejected without mutation.

## Honest limitations and troubleshooting

This adapter captures only currently loaded messages in the active conversation
DOM. The popup's total and role counts describe those currently loaded
messages; they do not prove conversation completeness. The extension does not
claim hidden branches, deleted messages, unloaded history, invisible
attachment contents, private model reasoning, provider-side tool activity that
the page does not expose, or another tab. Very long conversations may exceed
the 2 MiB request limit. ChatGPT can change its DOM without notice; semantic
selectors reduce but do not eliminate that fragility.

Even a successful experimental result means only **reachable active branch
collected**. It does not prove a provider-complete export. The transitive-edge
and resolved-root-accounting corrections passed an authenticated 36-message
run: 18 user and 18 assistant records, stable IDs, both boundaries, one
component, valid serialization, preview/save equality, successful restoration,
and `reachable`. Cancellation produced no persisted source or blob. Repeating
the unchanged save reused the same capture and immutable blob.

Adding exactly one user/assistant turn then produced a new immutable 38-message
snapshot while leaving the 36-message capture, blob, and metadata unchanged.
All extraction, root-selection, reconciliation, and serializer conflict counts
were zero, including zero unresolved visible-root conflicts; 61 lower-priority
roots were resolved safely. That run also exposed an independent restoration
failure: it returned to a different visible message. The earlier implementation
incorrectly rewrote the successful capture stop reason to
`scroll-restore-failed` and downgraded completeness to `partial`.

The corrected implementation reserves `partial` for content-affecting failures.
It restores a bottom-origin collection to the current bottom, restores a middle
position by stable anchor and offset when possible, falls back to pixels only
when the anchor cannot be found, and reports any remaining restoration failure
as a non-fatal warning while keeping an otherwise complete capture normally
saveable. The authenticated 38-message retest then passed with 19 user and 19
assistant records, stable IDs, both boundaries, one connected sequence,
`completed`, `reachable`, and `current-bottom` restoration. Its normal save
created a new reachable capture record referencing the existing immutable
38-message blob. No additional blob was created, and both the prior 36-message
capture and historical partial 38-message capture remained unchanged. The
spike recommendation is now **Proceed**.

If connection testing fails:

- confirm the receiver terminal is still running;
- confirm the extension URL exactly matches the receiver's loopback port;
- if the token is no longer available, stop the receiver, remove
  `.cache/receiver.json`, restart it, and copy the newly generated token;
- confirm the selected directory is `browser-extension/`;
- reload the unpacked extension after source changes; and
- if capture reports a saved-source/index error, run
  `intransient index rebuild --workspace ./my-project`.

To remove access, stop the receiver, remove the extension from
`chrome://extensions`, and delete the workspace's `.cache/receiver.json` if the
temporary pairing state should be discarded. Removing `.cache/index.sqlite` is
also safe because the index is rebuildable. Canonical captures are not deleted
by uninstalling the extension.

## Planned, unimplemented integrations

Claude, Gemini, NotebookLM, Codex, Claude Code, Gemini CLI, and Cursor adapters
remain unimplemented. Safari/Firefox packaging, automatic authorized capture,
a desktop companion/installer, hosted sync, MCP, provenance amendments, and a
web review UI are also outside this preview.

The extension has no build step or third-party JavaScript dependencies. Run its
sanitized fixture and popup-controller tests offline with:

```sh
node --test browser-extension/tests/*.test.js
```

Future skills and agents are intended to consume governed
[Knowledge Lenses](KNOWLEDGE_LENS.md), not raw browser captures or unreviewed
proposals.

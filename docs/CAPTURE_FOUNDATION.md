# Provider-neutral capture foundation

## Product direction and boundary

Intransient captures authorized activity across AI tools, turns important
outcomes into reviewed structured knowledge, and makes that knowledge available
to other AI tools.

Capture and knowledge are separate layers:

1. The **capture/source layer** records what happened, where it came from, and
   preserves the immutable original bytes.
2. The **knowledge layer** distills a source into proposed discussions,
   decisions, specifications, and artifacts. A human must accept a proposal
   before it becomes confirmed knowledge.

Successful capture proves only that a source was retained with provenance. It
does not confirm the source's statements, register every mentioned resource, or
make any content project truth.

## Capture Envelope v1

Capture Envelope v1 is a small capture record that references one
immutable content blob. Optional fields remain absent rather than being
guessed. The content blob owns the raw locator and integrity hash; the envelope
owns the provenance of one authorized capture occurrence or source
association. Multiple envelopes may reference the same blob.

| Field | Required | Semantics |
| --- | --- | --- |
| `capture_schema_version` | yes | Envelope contract version; currently `1` |
| `id` | yes | Stable internal capture/source discussion ID |
| `source_system` | yes | Descriptive submitting system or adapter |
| `source_provider` | no | Provider organization, such as OpenAI, Anthropic, or Google |
| `source_product` | no | Product, such as ChatGPT, Claude, Codex, Gemini, or NotebookLM |
| `source_surface` | no | Surface, such as `browser-chat`, `CLI-agent`, `IDE-agent`, `notebook`, `API-agent`, or `manual-import` |
| `capture_mode` | yes | How capture occurred, such as `file-import`, `stdin`, `clipboard`, or a future connected adapter mode |
| `captured_at` | yes | When Intransient retained the payload |
| `occurred_at` | no | Original activity time, when known |
| `occurred_from`, `occurred_to` | no | Original activity range; supplied together instead of `occurred_at` |
| `external_conversation_id` | no | Provider/product session or conversation ID |
| `workspace_id` | no | Intransient workspace association; known for local ingestion |
| `project_id` | no | Upstream or connector project association |
| `original_filename` | yes | Safe original or assigned `.md`/`.txt` name |
| `content_type` | yes | `text/markdown` or `text/plain` in v1 |
| `source_locator` | no | Original source URL or durable product locator |
| `content_sha256` | yes | SHA-256 of the exact original bytes |
| `raw_locator` | yes | Safe workspace-relative locator of preserved original bytes |
| `capture_scope` | no | `currently-loaded-dom` or `reachable-active-branch`; supplied only as part of the complete coverage set |
| `completeness_status` | no | `unknown`, `partial`, or `reachable`; never provider-export completeness |
| `collection_method` | no | Provider-neutral mechanism, currently `dom-snapshot` or `dom-scroll-reconciliation` |
| `completeness_basis` | no | Categorical reason supporting the status, without numeric confidence |
| `message_count` | no | Number of messages serialized into this snapshot |
| `message_role_counts` | no | Non-negative counts by participant role that sum to `message_count` |

The normalized discussion retains the existing `title`, internal `locator`,
and backward-compatible `imported_at` field. Categories are descriptive strings
rather than a closed provider/product enumeration, so unknown future products
remain representable. Numeric confidence is not part of capture metadata.

Coverage fields are an optional atomic addition to Envelope v1: either all six
are present or all are absent. Existing envelopes remain valid and are never
rewritten. Coverage participates in capture identity because two authorized
captures of identical bytes may have materially different collection evidence.
`reachable` means that a collector reconciled the reachable rendered active
branch under its documented basis; it never means provider-confirmed complete.

## Content and capture identity

Content identity is the SHA-256 digest of the exact source bytes. A content blob
is immutable and stored once per digest. Existing raw source locators remain
valid; new blobs use a content-addressed locator.

Capture identity is separate. Unless a connector supplies an explicit stable
`capture_id`, Intransient deterministically derives one from the content hash,
safe original filename and content type, and normalized capture metadata. The
normalized metadata includes source system, capture mode, title, provider,
product, surface, occurrence time, external ID, workspace/project association,
and source locator. It excludes the Intransient-generated `captured_at`, so a
retry occurring later remains idempotent. Whitespace and equivalent aware ISO
8601 occurrence timestamps are normalized before identity is calculated.

The exact duplicate semantics are:

- identical bytes plus identical normalized capture metadata reuse the existing
  capture record and blob;
- identical bytes plus meaningfully different provenance, source,
  workspace/project, or connector metadata create another immutable capture
  record that references the existing blob;
- reuse of an explicit capture identity with different content or conflicting
  immutable fields fails without changing the existing capture or blob; and
- a shared external conversation ID does not itself identify a capture, so an
  evolving conversation may produce multiple immutable snapshots.

This permits ChatGPT, Claude, Codex, manual imports, and multiple workspaces to
legitimately reference identical content while preserving every authorized
provenance path. Metadata is never silently merged. A complete, explicit,
auditable provenance-amendment operation remains future work.

## Connector contract

Future adapters submit a `CaptureRequest` to the `CaptureSink` protocol:

```python
request = CaptureRequest(
    content=original_bytes,
    original_name="conversation.md",
    metadata=CaptureMetadata(
        source_system="future-adapter",
        capture_mode="connected-export",
        source_provider="OpenAI",
        source_product="ChatGPT",
        source_surface="browser-chat",
        external_conversation_id="external-id",
        source_locator="https://example.com/conversation",
    ),
    capture_id="discussion-adapter-stable-event-id",  # optional
)
result = WorkspaceCaptureService(workspace).submit(request)
```

`WorkspaceCaptureService` is the same service used by the product CLI. Adapters
do not implement their own hashing, ID generation, raw storage,
canonicalization, deduplication, collision policy, or index refresh.

The CLI flags expose the contract for technical testing and manual imports; they
are not the intended mainstream integration experience:

```sh
intransient ingest conversation.md \
  --source-system manual-cli \
  --capture-mode file-import \
  --source-provider OpenAI \
  --source-product ChatGPT \
  --source-surface browser-chat \
  --external-conversation-id external-id \
  --source-locator https://example.com/conversation \
  --occurred-at 2026-08-01T12:00:00Z
```

`intransient sources list` can filter exact provider, product, workspace
association, and project categories with `--source-provider`,
`--source-product`, `--capture-workspace-id`, and `--project-id`.

## Privacy and authorization

- Capture only sources a user has explicitly connected, selected, imported, or
  otherwise authorized.
- Do not promise universal, invisible, or complete capture. Product surfaces
  expose different extension, export, and lifecycle capabilities.
- Intransient does not claim access to private model reasoning or hidden
  chain-of-thought. It retains only content available through the authorized
  source surface.
- Preserve the original source bytes and expose how, when, and from where they
  were captured.
- Raw conversations may contain private or licensed content and should not be
  committed by default.
- Captured content remains source evidence until human-reviewed knowledge is
  confirmed separately.

## Integration coverage

| Integration | Status after this PR | Intended capture path |
| --- | --- | --- |
| ChatGPT web | Technical preview | Explicit Chromium extension capture through the local receiver |
| Claude web | Planned; unimplemented | Authorized browser extension |
| Gemini web | Planned; unimplemented | Authorized browser extension |
| NotebookLM | Planned; unimplemented, capabilities require research | Authorized browser extension or export fallback |
| Codex | Planned; unimplemented | Local companion or explicit agent submission |
| Claude Code | Planned; unimplemented | Local companion or explicit agent submission |
| Gemini CLI | Planned; unimplemented | Local companion or explicit agent submission |
| Cursor | Planned; unimplemented | Local companion for IDE activity |
| File import | Implemented | Explicit local `.md`/`.txt` import |
| Stdin/clipboard | Implemented | Explicit stdin or clipboard pipe |

The ChatGPT browser-capture preview is the only implemented provider adapter. It
reads the active page only after a click and submits through the existing
CaptureSink. No provider API/network integration, background scraping, other
provider adapter, daemon packaging, or MCP server is implemented.

## Intended consumer experience

The intended experience is one Intransient account and workspace shared across
authorized AI tools. Browser AI products eventually use an explicit browser
extension; CLI and IDE agents use a local companion; file, share, and import
flows remain the fallback. Captured activity enters a review inbox as source
material and proposed knowledge. Nothing becomes confirmed until a human
accepts or edits it.

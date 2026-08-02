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

Capture Envelope v1 is a small, flat metadata record around one captured
payload. Optional fields remain absent rather than being guessed.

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

The normalized discussion retains the existing `title`, internal `locator`,
and backward-compatible `imported_at` field. Categories are descriptive strings
rather than a closed provider/product enumeration, so unknown future products
remain representable. Numeric confidence is not part of capture metadata.

## Identity and duplicate semantics

Raw identity remains content-based unless a valid normalized Intransient
discussion ID is supplied. Capture never mutates the original bytes.

For an already captured content hash:

- identical stable provenance is idempotent and returns the established source;
- newly supplied optional metadata fails with an explicit `additional metadata`
  error;
- changed established metadata fails with an explicit `conflicting provenance`
  error; and
- neither failure edits the canonical envelope or raw bytes.

Capture timestamps and workspace identity do not make a recapture distinct.
This conservative rule avoids a silent metadata merge. A future explicit,
auditable provenance-amendment operation may be added after dogfooding.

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

`intransient sources list` can filter exact provider and product categories with
`--source-provider` and `--source-product`.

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
| ChatGPT web | Planned; unimplemented | Authorized browser extension |
| Claude web | Planned; unimplemented | Authorized browser extension |
| Gemini web | Planned; unimplemented | Authorized browser extension |
| NotebookLM | Planned; unimplemented, capabilities require research | Authorized browser extension or export fallback |
| Codex | Planned; unimplemented | Local companion or explicit agent submission |
| Claude Code | Planned; unimplemented | Local companion or explicit agent submission |
| Gemini CLI | Planned; unimplemented | Local companion or explicit agent submission |
| Cursor | Planned; unimplemented | Local companion for IDE activity |
| File import | Implemented | Explicit local `.md`/`.txt` import |
| Stdin/clipboard | Implemented | Explicit stdin or clipboard pipe |

No provider-specific network integration, scraping, extension, daemon, or MCP
server is implemented by this foundation.

## Intended consumer experience

The intended experience is one Intransient account and workspace shared across
authorized AI tools. Browser AI products eventually use an explicit browser
extension; CLI and IDE agents use a local companion; file, share, and import
flows remain the fallback. Captured activity enters a review inbox as source
material and proposed knowledge. Nothing becomes confirmed until a human
accepts or edits it.

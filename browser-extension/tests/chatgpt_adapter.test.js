"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const adapter = require("../lib/chatgpt_adapter.js");
const registry = require("../lib/adapter_registry.js");
const transport = require("../lib/transport.js");
const reconciliation = require("../lib/window_reconciliation.js");
const { parseFixture } = require("./dom_fixture.js");

const FIXTURE = path.join(__dirname, "fixtures/chatgpt-conversation.html");
const VARIED_FIXTURE = path.join(__dirname, "fixtures/chatgpt-varied-conversation.html");
const COLLECTOR_FIXTURE = path.join(__dirname, "fixtures/chatgpt-collector-dom.html");
const DUPLICATE_CONTAINER_FIXTURE = path.join(
  __dirname,
  "fixtures/chatgpt-duplicate-semantic-containers.html",
);
const URL = "https://chatgpt.com/c/12345678-abcd-4000-8000-123456789abc?model=gpt#latest";

test("detects only supported ChatGPT conversation pages", () => {
  const document = parseFixture(FIXTURE);

  assert.equal(adapter.detect(document, URL), true);
  assert.equal(adapter.detect(document, "https://chatgpt.com/"), false);
  assert.equal(adapter.detect(document, "https://example.com/c/12345678"), false);
});

test("extracts conversation identity, title, safe locator, and filename", () => {
  const document = parseFixture(FIXTURE);

  assert.equal(adapter.conversationId(URL), "12345678-abcd-4000-8000-123456789abc");
  assert.equal(adapter.title(document), "Synthetic launch plan");
  assert.equal(
    adapter.sanitizeLocator(URL),
    "https://chatgpt.com/c/12345678-abcd-4000-8000-123456789abc",
  );
  assert.equal(adapter.sanitizeFilename("Synthetic / launch plan", "unused"), "Synthetic-launch-plan.md");
});

test("serializes visible messages in order without unrelated UI", () => {
  const document = parseFixture(FIXTURE);
  const messages = adapter.extractMessages(document);

  assert.deepEqual(
    messages.map((message) => message.role),
    ["user", "assistant"],
  );
  assert.equal(
    messages[0].markdown,
    "Plan the `alpha` launch.\n\n- Keep it local\n- Preserve provenance",
  );
  assert.equal(
    messages[1].markdown,
    "Here is the deterministic example:\n\n```\nconst capture = true;\nconsole.log(capture);\n```",
  );
  const markdown = adapter.transcript(document, URL);
  assert.equal(markdown, adapter.transcript(document, URL));
  assert.match(markdown, /## User 1[\s\S]+## Assistant 1/);
  assert.doesNotMatch(markdown, /navigation|sidebar|Copy user|Regenerate|Good response/i);
  assert.doesNotMatch(markdown, /captured_at|2026-/);
});

test("preserves DOM order across consecutive and structurally varied messages", () => {
  const document = parseFixture(VARIED_FIXTURE);
  const messages = adapter.extractMessages(document);

  assert.deepEqual(
    messages.map((message) => message.role),
    [
      "user",
      "user",
      "user",
      "user",
      "assistant",
      "assistant",
      "user",
      "assistant",
      "user",
      "assistant",
    ],
  );
  assert.equal(messages[4].markdown, "Assistant from a later content container.");
  assert.equal(messages[5].markdown, "Assistant from a whitespace container.");
  assert.equal(messages[7].markdown, "Assistant from the message container fallback.");

  const markdown = adapter.transcript(document, URL);
  assert.match(
    markdown,
    /## User 1[\s\S]+## User 2[\s\S]+## User 3[\s\S]+## User 4[\s\S]+## Assistant 1[\s\S]+## Assistant 2[\s\S]+## User 5[\s\S]+## Assistant 3[\s\S]+## User 6[\s\S]+## Assistant 4/,
  );
});

test("uses code language as the fence identifier and excludes code controls", () => {
  const messages = adapter.extractMessages(parseFixture(VARIED_FIXTURE));
  const codeMessage = messages.at(-1).markdown;

  assert.equal(
    codeMessage,
    "Run this:\n\n```bash\nintransient receiver start --workspace ./demo\necho ready\n```",
  );
  assert.doesNotMatch(codeMessage, /Bashintransient|Copy code|Copy\n/);
});

test("reports currently loaded message and role counts", () => {
  const capture = adapter.capture(parseFixture(VARIED_FIXTURE), URL);

  assert.equal(capture.messageScope, "currently-loaded-dom");
  assert.equal(capture.messageCount, 10);
  assert.deepEqual(capture.roleCounts, { user: 6, assistant: 4, other: 0 });
  assert.deepEqual(transport.captureSummary(capture), {
    scope: "currently-loaded-dom",
    total: 10,
    roles: { user: 6, assistant: 4, other: 0 },
  });
});

test("extracts stable IDs from message containers and semantic ancestors", () => {
  const window = adapter.extractMessageWindow(parseFixture(COLLECTOR_FIXTURE));

  assert.deepEqual(
    window.messages.map((message) => message.stableId),
    ["message-000001", "message-000002", "message-000003", "message-000004", "message-000005"],
  );
  assert.deepEqual(
    window.messages.map((message) => message.role),
    ["user", "user", "assistant", "assistant", "other"],
  );
  assert.match(window.messages[0].markdown, /## Request[\s\S]+`inline`[\s\S]+> Quoted requirement/);
  assert.match(window.messages[3].markdown, /```bash\necho safe\n```/);
  assert.equal(
    window.messages[4].markdown,
    "Attachment: requirements.pdf (PDF, visible metadata only)",
  );
  assert.doesNotMatch(JSON.stringify(window), /CANARY-NAVIGATION-SECRET|Download|Copy/);
});

test("collector reconciliation safely collapses exact duplicate semantic containers", () => {
  const window = adapter.extractMessageWindow(parseFixture(DUPLICATE_CONTAINER_FIXTURE));
  const result = reconciliation.reconcileWindows([window.messages]);

  assert.equal(window.messages.length, 3);
  assert.deepEqual(
    window.messages.map((item) => item.stableId),
    ["message-duplicate", "message-duplicate", "message-distinct"],
  );
  assert.deepEqual(
    result.messages.map((item) => item.stableId),
    ["message-duplicate", "message-distinct"],
  );
  assert.equal(result.categoryCounts["duplicate-semantic-container"], 1);
  assert.equal(result.conflictCount, 0);
});

test("detects an actively streaming response", () => {
  const document = parseFixture(COLLECTOR_FIXTURE);
  document.querySelector('[data-message-id="message-000004"]').attributes[
    "data-is-streaming"
  ] = "true";

  assert.equal(adapter.extractMessageWindow(document).streaming, true);
});

test("detects the semantic scrolling ancestor for the active conversation", () => {
  const document = parseFixture(COLLECTOR_FIXTURE);
  const main = document.querySelector("main");
  main.scrollHeight = 1200;
  main.clientHeight = 300;
  const original = globalThis.getComputedStyle;
  globalThis.getComputedStyle = (node) => ({ overflowY: node === main ? "auto" : "visible" });
  try {
    assert.equal(adapter.findScrollContainer(document), main);
  } finally {
    globalThis.getComputedStyle = original;
  }
});

test("builds the versioned provider-neutral capture payload", () => {
  const capture = adapter.capture(parseFixture(FIXTURE), URL);
  const payload = transport.capturePayload(capture);

  assert.equal(payload.capture_request_version, 1);
  assert.equal(payload.content_type, "text/markdown");
  assert.equal(payload.metadata.source_provider, "openai");
  assert.equal(payload.metadata.source_product, "chatgpt");
  assert.equal(payload.metadata.source_surface, "browser-chat");
  assert.equal(payload.metadata.capture_mode, "browser-extension");
  assert.equal(
    payload.metadata.external_conversation_id,
    "12345678-abcd-4000-8000-123456789abc",
  );
  assert.equal(Object.hasOwn(payload.metadata, "workspace_id"), false);
  assert.equal(Object.hasOwn(payload.metadata, "project_id"), false);
  assert.equal(payload.metadata.capture_scope, "currently-loaded-dom");
  assert.equal(payload.metadata.completeness_status, "unknown");
  assert.equal(payload.metadata.collection_method, "dom-snapshot");
  assert.equal(payload.metadata.completeness_basis, "loaded-dom-only");
  assert.equal(payload.metadata.message_count, 2);
  assert.deepEqual(payload.metadata.message_role_counts, {
    user: 1,
    assistant: 1,
    other: 0,
  });
});

test("adapter registry returns ChatGPT and rejects unsupported pages", () => {
  assert.equal(registry.adapters.length, 1);
  assert.equal(registry.findAdapter(URL).id, "chatgpt");
  assert.equal(registry.findAdapter("https://claude.ai/chat/123"), null);
  assert.equal(registry.findAdapter("not a URL"), null);
});

test("receiver URL accepts loopback only", () => {
  assert.equal(transport.normalizeReceiverUrl("http://127.0.0.1:43119/"), "http://127.0.0.1:43119");
  assert.throws(() => transport.normalizeReceiverUrl("http://localhost:43119"), /127\.0\.0\.1/);
  assert.throws(() => transport.normalizeReceiverUrl("https://example.com"), /127\.0\.0\.1/);
});

test("manifest requests only explicit capture and loopback permissions", () => {
  const manifest = JSON.parse(
    fs.readFileSync(path.join(__dirname, "../manifest.json"), "utf8"),
  );

  assert.deepEqual(manifest.permissions, ["activeTab", "scripting", "storage"]);
  assert.deepEqual(manifest.host_permissions, ["http://127.0.0.1/*"]);
  assert.equal(JSON.stringify(manifest).includes("cookies"), false);
  assert.equal(JSON.stringify(manifest).includes("history"), false);
  assert.equal(JSON.stringify(manifest).includes("<all_urls>"), false);
});

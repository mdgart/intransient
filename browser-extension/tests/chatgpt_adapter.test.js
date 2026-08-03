"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const adapter = require("../lib/chatgpt_adapter.js");
const registry = require("../lib/adapter_registry.js");
const transport = require("../lib/transport.js");
const { parseFixture } = require("./dom_fixture.js");

const FIXTURE = path.join(__dirname, "fixtures/chatgpt-conversation.html");
const VARIED_FIXTURE = path.join(__dirname, "fixtures/chatgpt-varied-conversation.html");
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

  assert.equal(capture.messageScope, "currently-loaded");
  assert.equal(capture.messageCount, 10);
  assert.deepEqual(capture.roleCounts, { user: 6, assistant: 4 });
  assert.deepEqual(transport.captureSummary(capture), {
    scope: "currently-loaded",
    total: 10,
    roles: { user: 6, assistant: 4 },
  });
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
  assert.equal(Object.hasOwn(payload, "messageCount"), false);
  assert.equal(Object.hasOwn(payload.metadata, "roleCounts"), false);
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

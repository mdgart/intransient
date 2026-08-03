"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const adapter = require("../lib/chatgpt_adapter.js");
const collector = require("../lib/conversation_collector.js");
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
const DOM_OWNERSHIP_FIXTURE = path.join(__dirname, "fixtures/chatgpt-dom-ownership.html");
const THIRTY_TWO_MESSAGE_FIXTURE = path.join(
  __dirname,
  "fixtures/chatgpt-32-message-ending.html",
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

  assert.equal(window.messages.length, 2);
  assert.deepEqual(
    result.messages.map((item) => item.stableId),
    ["message-duplicate", "message-distinct"],
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "duplicate-semantic-representations-collapsed"
    ],
    1,
  );
  assert.equal(result.conflictCount, 0);
});

test("DOM ownership selects one visible authoritative representation", () => {
  const window = adapter.extractMessageWindow(parseFixture(DOM_OWNERSHIP_FIXTURE));
  const byId = new Map(window.messages.map((message) => [message.stableId, message]));

  assert.equal(byId.get("message-nested").markdown, "Nested semantic response.");
  assert.equal(byId.get("message-parent-child").markdown, "Email: synthetic@example.test");
  assert.equal(
    byId.get("message-parent-child").markdown.match(/synthetic@example\.test/g).length,
    1,
  );
  assert.equal(byId.get("message-root-duplicate").markdown, "One duplicate-root response.");
  assert.equal(byId.get("message-hidden").markdown, "Visible response.");
  assert.equal(byId.get("message-accessibility").markdown, "Visible accessible response.");
  assert.equal(byId.get("message-branch").markdown, "Active branch response.");
  assert.equal(
    window.structureDiagnostics.categoryCounts["nested-semantic-containers-observed"],
    1,
  );
  assert.equal(window.structureDiagnostics.categoryCounts["nested-content-roots-ignored"], 1);
  assert.equal(
    window.structureDiagnostics.categoryCounts["duplicate-content-roots-collapsed"],
    1,
  );
  assert.equal(window.structureDiagnostics.categoryCounts["hidden-content-roots-ignored"], 1);
  assert.equal(
    window.structureDiagnostics.categoryCounts["hidden-semantic-containers-ignored"],
    1,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["accessibility-content-roots-ignored"],
    1,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "accessibility-semantic-containers-ignored"
    ],
    1,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["inactive-branch-content-roots-ignored"],
    1,
  );
  assert.doesNotMatch(
    window.messages.map((message) => message.markdown).join("\n"),
    /Hidden duplicate|Hidden semantic|Accessibility duplicate|Accessibility semantic|Inactive branch/,
  );
});

test("conflicting visible content roots remain explicit mutation evidence", async () => {
  const window = adapter.extractMessageWindow(parseFixture(DOM_OWNERSHIP_FIXTURE));
  const conflictRepresentations = window.messages.filter(
    (message) => message.stableId === "message-conflict",
  );

  assert.equal(conflictRepresentations.length, 2);
  assert.equal(
    window.structureDiagnostics.categoryCounts["ambiguous-visible-content-roots"],
    1,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["stable-owner-content-conflicts"],
    1,
  );

  const environment = {
    attached: () => true,
    atTop: () => true,
    atBottom: () => true,
    cancelled: () => false,
    now: () => 0,
    position: () => 0,
    restorationState: () => ({
      anchorKey: "synthetic-anchor-not-diagnostic",
      anchorOffset: 0,
      atTop: true,
      atBottom: true,
      scrollTop: 0,
    }),
    restore: () => undefined,
    scroll: () => undefined,
    snapshot: () => window,
    wait: async () => undefined,
  };
  const result = await collector.collectReachable(environment, { restorationSettleMs: 0 });
  const diagnostic = collector.diagnostic(result, adapter.ADAPTER_VERSION, result.limits);
  const serialized = JSON.stringify(diagnostic);

  assert.equal(result.stopReason, "structural-conflict");
  assert.equal(result.coverage.completenessStatus, "partial");
  assert.equal(result.domStructureConflictCount > 0, true);
  assert.equal(diagnostic.domStructureCategoryCounts["ambiguous-visible-content-roots"] > 0, true);
  for (const forbidden of [
    "Visible branch alpha",
    "Visible branch beta",
    "message-conflict",
    "synthetic-anchor-not-diagnostic",
  ]) {
    assert.equal(serialized.includes(forbidden), false);
  }
});

test("observed ending produces exactly sixteen user and assistant messages", () => {
  const document = parseFixture(THIRTY_TWO_MESSAGE_FIXTURE);
  const window = adapter.extractMessageWindow(document);
  const reconciled = reconciliation.reconcileWindows([window.messages]);
  const transcript = adapter.transcriptFromMessages(adapter.title(document), reconciled.messages);
  const userOrdinals = Array.from(transcript.matchAll(/^## User (\d+)$/gm), (match) =>
    Number(match[1]),
  );
  const assistantOrdinals = Array.from(
    transcript.matchAll(/^## Assistant (\d+)$/gm),
    (match) => Number(match[1]),
  );

  assert.equal(window.messages.length, 32);
  assert.equal(reconciled.messages.length, 32);
  assert.deepEqual(reconciled.roleCounts, { user: 16, assistant: 16, other: 0 });
  assert.equal(reconciled.conflictCount, 0);
  assert.deepEqual(userOrdinals, Array.from({ length: 16 }, (_, index) => index + 1));
  assert.deepEqual(assistantOrdinals, Array.from({ length: 16 }, (_, index) => index + 1));
  assert.equal((transcript.match(/Assistant turn 15\./g) || []).length, 1);
  assert.match(
    transcript,
    /## User 15[\s\S]+## Assistant 15[\s\S]+## User 16[\s\S]+## Assistant 16/,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "duplicate-semantic-representations-collapsed"
    ],
    1,
  );
});

test("intentional repeated paragraphs inside one authoritative root are preserved", () => {
  const window = adapter.extractMessageWindow(parseFixture(THIRTY_TWO_MESSAGE_FIXTURE));
  const assistant16 = window.messages.find(
    (message) => message.stableId === "assistant-000016",
  );

  assert.equal(
    assistant16.markdown,
    "Intentionally repeated paragraph.\n\nIntentionally repeated paragraph.",
  );
});

test("distinct stable IDs with identical DOM-owned text remain distinct", () => {
  const window = adapter.extractMessageWindow(parseFixture(DOM_OWNERSHIP_FIXTURE));
  const identical = window.messages.filter((message) =>
    ["message-identical-one", "message-identical-two"].includes(message.stableId),
  );

  assert.equal(identical.length, 2);
  assert.equal(identical[0].markdown, identical[1].markdown);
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

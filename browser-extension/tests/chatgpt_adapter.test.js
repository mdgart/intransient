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
const { collectionPreviewState } = require("../lib/popup_controller.js");
const { parseFixture } = require("./dom_fixture.js");

const FIXTURE = path.join(__dirname, "fixtures/chatgpt-conversation.html");
const VARIED_FIXTURE = path.join(__dirname, "fixtures/chatgpt-varied-conversation.html");
const COLLECTOR_FIXTURE = path.join(__dirname, "fixtures/chatgpt-collector-dom.html");
const DUPLICATE_CONTAINER_FIXTURE = path.join(
  __dirname,
  "fixtures/chatgpt-duplicate-semantic-containers.html",
);
const DOM_OWNERSHIP_FIXTURE = path.join(__dirname, "fixtures/chatgpt-dom-ownership.html");
const DOM_CONFLICTS_FIXTURE = path.join(__dirname, "fixtures/chatgpt-dom-conflicts.html");
const RESOLVED_ROOT_FIXTURE = path.join(
  __dirname,
  "fixtures/chatgpt-resolved-root-competition.html",
);
const THIRTY_TWO_MESSAGE_FIXTURE = path.join(
  __dirname,
  "fixtures/chatgpt-32-message-ending.html",
);
const COPIED_HEADING_FIXTURE = path.join(
  __dirname,
  "fixtures/chatgpt-copied-wrapper-heading.html",
);
const THIRTY_SIX_MESSAGE_FIXTURE = path.join(
  __dirname,
  "fixtures/chatgpt-36-copied-heading.html",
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

test("adapter and collector share fixed privacy-safe diagnostic allowlists", () => {
  assert.deepEqual(collector.DOM_STRUCTURE_CATEGORY_NAMES, adapter.STRUCTURE_CATEGORY_NAMES);
  assert.deepEqual(
    collector.SEQUENCE_INVARIANT_CATEGORY_NAMES,
    adapter.SEQUENCE_INVARIANT_CATEGORY_NAMES,
  );
});

test("content-root priority and structured selection outcomes are explicit", () => {
  assert.deepEqual(
    adapter.CONTENT_ROOT_PRIORITY_RULES.map((rule) => rule.name),
    ["writing-block-content", "message-content", "markdown", "visible-plain-text"],
  );
  const higher = { priority: 1, markdown: "Authoritative content" };
  const lower = { priority: 2, markdown: "Lower-priority representation" };
  const resolved = adapter.selectAuthoritativeContentRoot([lower, higher]);
  const equivalent = adapter.selectAuthoritativeContentRoot([
    { priority: 2, markdown: higher.markdown },
    higher,
  ]);
  const conflict = adapter.selectAuthoritativeContentRoot([
    { priority: 2, markdown: "Equal authority alpha" },
    { priority: 2, markdown: "Equal authority beta" },
  ]);

  assert.equal(resolved.status, "resolved");
  assert.equal(resolved.selectedRoot, higher);
  assert.equal(resolved.candidateCount, 2);
  assert.equal(resolved.ignoredLowerPriorityCount, 1);
  assert.equal(resolved.conflictCategory, null);
  assert.equal(equivalent.status, "resolved");
  assert.equal(equivalent.selectedRoot, higher);
  assert.equal(equivalent.equivalentCandidatesCollapsedCount, 1);
  assert.equal(equivalent.ignoredLowerPriorityCount, 0);
  assert.equal(conflict.status, "conflict");
  assert.equal(conflict.ignoredLowerPriorityCount, 0);
  assert.equal(
    conflict.conflictCategory,
    "unresolved-visible-content-root-conflicts",
  );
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
  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "same-dom-owner-representations-collapsed"
    ],
    1,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "same-stable-id-owner-records-collapsed"
    ],
    0,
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
    byId.get("message-ancestor-prose").markdown,
    "Legitimate ancestor prose.\n\nActive branch detail.",
  );
  assert.equal(byId.get("message-branch-shortcut").markdown, "Active plain-text branch.");
  assert.equal(
    byId.get("message-ancestor-code").markdown,
    "```text\nLegitimate ancestor code.\n```\n\nActive branch beside code.",
  );
  assert.equal(
    byId.get("message-code-language-attributes").markdown,
    "```bash\necho attribute\n```\n\n```python\nprint(\"wrapper\")\n```",
  );
  assert.equal(byId.get("message-semantic-boundary").markdown, "Owned outer response.");
  assert.equal(
    window.structureDiagnostics.categoryCounts["nested-semantic-containers-observed"],
    1,
  );
  assert.equal(window.structureDiagnostics.categoryCounts["ancestor-content-shells-observed"], 4);
  assert.equal(window.structureDiagnostics.categoryCounts["nested-content-roots-observed"], 6);
  assert.equal(
    window.structureDiagnostics.categoryCounts["unselected-content-branches-ignored"],
    2,
  );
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
  assert.equal(
    window.structureDiagnostics.categoryCounts["nested-semantic-subtrees-ignored"],
    1,
  );
  assert.doesNotMatch(
    window.messages.map((message) => message.markdown).join("\n"),
    /Hidden duplicate|Hidden semantic|Accessibility duplicate|Accessibility semantic|Inactive branch|Stale branch detail|stale_code_should_not_render|Nested stale semantic|Assistant 99/,
  );
});

test("conflicting visible content roots remain explicit mutation evidence", async () => {
  const window = adapter.extractMessageWindow(parseFixture(DOM_OWNERSHIP_FIXTURE));
  const conflictRepresentations = window.messages.filter(
    (message) => message.stableId === "message-conflict",
  );

  assert.equal(conflictRepresentations.length, 1);
  assert.equal(
    window.messages.find((message) => message.stableId === "message-selector-conflict")
      .markdown,
    "Visible data-content branch.",
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "multiple-visible-content-roots-observed"
    ],
    3,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["resolved-content-root-selections"],
    2,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "unresolved-visible-content-root-conflicts"
    ],
    1,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["lower-priority-content-roots-ignored"],
    1,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["stable-owner-content-conflicts"],
    0,
  );
  assert.equal(
    collector.classifyDomStructureCategories(
      window.structureDiagnostics.categoryCounts,
    ).conflictCount,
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

  assert.equal(result.stopReason, "dom-structure-conflict");
  assert.equal(result.coverage.completenessStatus, "partial");
  assert.equal(result.domStructureConflictCount > 0, true);
  assert.equal(
    diagnostic.domStructureConflictCategoryCounts[
      "unresolved-visible-content-root-conflicts"
    ] > 0,
    true,
  );
  for (const forbidden of [
    "Visible branch alpha",
    "Visible branch beta",
    "message-conflict",
    "synthetic-anchor-not-diagnostic",
  ]) {
    assert.equal(serialized.includes(forbidden), false);
  }
});

test("lower-priority visible roots are resolved deterministically without a conflict", async () => {
  const window = adapter.extractMessageWindow(parseFixture(RESOLVED_ROOT_FIXTURE));

  assert.deepEqual(
    window.messages.map(({ stableId, markdown }) => ({ stableId, markdown })),
    [
      { stableId: "resolved-user-1", markdown: "Authoritative user one." },
      {
        stableId: "resolved-assistant-1",
        markdown: "Authoritative assistant one.",
      },
      { stableId: "resolved-user-2", markdown: "Authoritative user two." },
      {
        stableId: "resolved-assistant-2",
        markdown: "Authoritative assistant two.",
      },
    ],
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "multiple-visible-content-roots-observed"
    ],
    4,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["resolved-content-root-selections"],
    4,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["lower-priority-content-roots-ignored"],
    4,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "unresolved-visible-content-root-conflicts"
    ],
    0,
  );
  assert.equal(
    collector.classifyDomStructureCategories(
      window.structureDiagnostics.categoryCounts,
    ).conflictCount,
    0,
  );
  assert.doesNotMatch(
    window.messages.map((message) => message.markdown).join("\n"),
    /Lower-priority/,
  );

  const environment = {
    attached: () => true,
    atTop: () => true,
    atBottom: () => true,
    cancelled: () => false,
    now: () => 0,
    position: () => 0,
    restorationState: () => ({
      anchorKey: "resolved-root-anchor",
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
  const collected = await collector.collectReachable(environment, {
    restorationSettleMs: 0,
  });

  assert.equal(collected.stopReason, "completed");
  assert.equal(collected.coverage.completenessStatus, "reachable");
  assert.equal(collected.domStructureConflictCount, 0);
  assert.equal(
    collected.domStructureCategoryCounts["resolved-content-root-selections"] >= 4,
    true,
  );
});

test("equal-authority roots and stable-owner conflicts remain fatal and require partial save", async () => {
  const window = adapter.extractMessageWindow(parseFixture(DOM_CONFLICTS_FIXTURE));
  const classification = collector.classifyDomStructureCategories(
    window.structureDiagnostics.categoryCounts,
  );

  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "unresolved-visible-content-root-conflicts"
    ],
    2,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["ambiguous-stable-message-owners"],
    3,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["stable-owner-role-conflicts"],
    1,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["stable-owner-content-conflicts"],
    2,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["distinct-dom-owners-sharing-stable-id"],
    1,
  );
  assert.equal(classification.conflictCount, 8);
  assert.equal(classification.hasFatalConflict, true);

  const environment = {
    attached: () => true,
    atTop: () => true,
    atBottom: () => true,
    cancelled: () => false,
    now: () => 0,
    position: () => 0,
    restorationState: () => ({
      anchorKey: "conflict-anchor",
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
  const collected = await collector.collectReachable(environment, {
    restorationSettleMs: 0,
  });
  const publicResult = collector.publicResult(
    collected,
    adapter.ADAPTER_VERSION,
    128,
    "Synthetic partial transcript",
  );
  const preview = collectionPreviewState(publicResult);

  assert.equal(collected.stopReason, "dom-structure-conflict");
  assert.equal(collected.coverage.completenessStatus, "partial");
  assert.equal(preview.partial, true);
  assert.equal(preview.saveLabel, "Save partial snapshot anyway");
  assert.notEqual(preview.saveLabel, "Save collected snapshot");
});

test("copied wrapper heading remains inside User 16 without creating a DOM conflict", async () => {
  const document = parseFixture(COPIED_HEADING_FIXTURE);
  const window = adapter.extractMessageWindow(document);
  const reconciled = reconciliation.reconcileWindows([window.messages]);
  const finalized = adapter.finalizeMessageSequence(adapter.title(document), reconciled.messages, {
    messageCount: reconciled.messages.length,
    roleCounts: reconciled.roleCounts,
  });

  assert.equal(window.messages.length, 8);
  assert.deepEqual(reconciled.roleCounts, { user: 4, assistant: 4, other: 0 });
  assert.equal(reconciled.conflictCount, 0);
  assert.equal(
    collector.classifyDomStructureCategories(
      window.structureDiagnostics.categoryCounts,
    ).conflictCount,
    0,
  );
  assert.equal(finalized.sequenceDiagnostics.valid, true);
  assert.equal(finalized.renderManifest.events.length, 8);
  assert.deepEqual(
    finalized.renderManifest.events.filter((event) => event.role === "user").map((event) => event.ordinal),
    [1, 2, 3, 4],
  );
  assert.deepEqual(
    finalized.renderManifest.events
      .filter((event) => event.role === "assistant")
      .map((event) => event.ordinal),
    [1, 2, 3, 4],
  );
  assert.match(window.messages[2].markdown, /## Assistant 15/);
  assert.match(finalized.transcript, /## User 2[\s\S]+## Assistant 15[\s\S]+## Assistant 2/);
  assert.doesNotMatch(finalized.transcript, /Writing block|Edit|Copy|Send|Open in app/);
  assert.doesNotMatch(finalized.transcript, /Lower-priority writing-block layout copy/);
  assert.equal(
    window.structureDiagnostics.categoryCounts["resolved-content-root-selections"],
    1,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["lower-priority-content-roots-ignored"],
    1,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "unresolved-visible-content-root-conflicts"
    ],
    0,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "writing-block-presentation-subtrees-ignored"
    ] > 0,
    true,
  );

  const environment = {
    attached: () => true,
    atTop: () => true,
    atBottom: () => true,
    cancelled: () => false,
    now: () => 0,
    position: () => 0,
    restorationState: () => ({
      anchorKey: "synthetic-eight-anchor",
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
  const collected = await collector.collectReachable(environment, { restorationSettleMs: 0 });
  collector.applySequenceValidation(collected, finalized.sequenceDiagnostics);

  assert.equal(collected.stopReason, "completed");
  assert.equal(collected.coverage.completenessStatus, "reachable");
});

test("full 36-message copied-heading case remains one valid finalized sequence", async () => {
  const document = parseFixture(THIRTY_SIX_MESSAGE_FIXTURE);
  const window = adapter.extractMessageWindow(document);
  const reconciled = reconciliation.reconcileWindows([window.messages]);
  const finalized = adapter.finalizeMessageSequence(adapter.title(document), reconciled.messages, {
    messageCount: reconciled.messages.length,
    roleCounts: reconciled.roleCounts,
  });
  const userOrdinals = finalized.renderManifest.events
    .filter((event) => event.role === "user")
    .map((event) => event.ordinal);
  const assistantOrdinals = finalized.renderManifest.events
    .filter((event) => event.role === "assistant")
    .map((event) => event.ordinal);

  assert.equal(window.messages.length, 36);
  assert.equal(new Set(window.messages.map((message) => message.stableId)).size, 36);
  assert.equal(reconciled.messages.length, 36);
  assert.deepEqual(reconciled.roleCounts, { user: 18, assistant: 18, other: 0 });
  assert.equal(reconciled.conflictCount, 0);
  assert.equal(
    collector.classifyDomStructureCategories(
      window.structureDiagnostics.categoryCounts,
    ).conflictCount,
    0,
  );
  assert.equal(finalized.sequenceDiagnostics.valid, true);
  assert.equal(finalized.renderManifest.messageCount, 36);
  assert.equal(finalized.renderManifest.wrapperEventCount, 36);
  assert.equal(finalized.renderManifest.bodyEventCount, 36);
  assert.deepEqual(finalized.renderManifest.roleEventCounts, {
    user: 18,
    assistant: 18,
    other: 0,
  });
  assert.deepEqual(userOrdinals, Array.from({ length: 18 }, (_, index) => index + 1));
  assert.deepEqual(assistantOrdinals, Array.from({ length: 18 }, (_, index) => index + 1));
  assert.match(
    window.messages.find((message) => message.stableId === "user-000016").markdown,
    /## Assistant 15/,
  );
  assert.match(
    finalized.transcript,
    /## User 15[\s\S]+## Assistant 15[\s\S]+## User 16[\s\S]+## Assistant 16[\s\S]+## User 17[\s\S]+## Assistant 17[\s\S]+## User 18[\s\S]+## Assistant 18/,
  );
  const environment = {
    attached: () => true,
    atTop: () => true,
    atBottom: () => true,
    cancelled: () => false,
    now: () => 0,
    position: () => 0,
    restorationState: () => ({
      anchorKey: "synthetic-36-anchor",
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
  const collected = await collector.collectReachable(environment, { restorationSettleMs: 0 });
  collector.applySequenceValidation(collected, finalized.sequenceDiagnostics);

  assert.equal(collected.stopReason, "completed");
  assert.equal(collected.coverage.completenessStatus, "reachable");
});

test("observed ending produces exactly sixteen user and assistant messages", () => {
  const document = parseFixture(THIRTY_TWO_MESSAGE_FIXTURE);
  const window = adapter.extractMessageWindow(document);
  const reconciled = reconciliation.reconcileWindows([window.messages]);
  const finalized = adapter.finalizeMessageSequence(adapter.title(document), reconciled.messages);
  const userOrdinals = finalized.renderManifest.events
    .filter((event) => event.role === "user")
    .map((event) => event.ordinal);
  const assistantOrdinals = finalized.renderManifest.events
    .filter((event) => event.role === "assistant")
    .map((event) => event.ordinal);

  assert.equal(window.messages.length, 32);
  assert.equal(reconciled.messages.length, 32);
  assert.deepEqual(reconciled.roleCounts, { user: 16, assistant: 16, other: 0 });
  assert.equal(reconciled.conflictCount, 0);
  assert.deepEqual(userOrdinals, Array.from({ length: 16 }, (_, index) => index + 1));
  assert.deepEqual(assistantOrdinals, Array.from({ length: 16 }, (_, index) => index + 1));
  assert.match(
    finalized.transcript,
    /## User 15[\s\S]+## Assistant 15[\s\S]+## User 16[\s\S]+## Assistant 16/,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "duplicate-semantic-representations-collapsed"
    ],
    1,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts["distinct-dom-owners-sharing-stable-id"],
    1,
  );
  assert.equal(
    window.structureDiagnostics.categoryCounts[
      "same-stable-id-owner-records-collapsed"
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

test("final message snapshot is frozen and renderer invariants match one-pass counts", () => {
  const messages = adapter.extractMessageWindow(parseFixture(THIRTY_SIX_MESSAGE_FIXTURE)).messages;
  const finalized = adapter.finalizeMessageSequence("Synthetic invariant test", messages);

  assert.equal(Object.isFrozen(finalized.messages), true);
  assert.equal(finalized.messages.every((message) => Object.isFrozen(message)), true);
  assert.throws(() => finalized.messages.push({}), TypeError);
  assert.equal(finalized.sequenceDiagnostics.finalMessageArrayCount, 36);
  assert.equal(finalized.sequenceDiagnostics.serializerMessageCount, 36);
  assert.equal(finalized.sequenceDiagnostics.serializerWrapperEventCount, 36);
  assert.equal(finalized.sequenceDiagnostics.serializerBodyEventCount, 36);
  assert.deepEqual(finalized.sequenceDiagnostics.serializerRoleEventCounts, {
    user: 18,
    assistant: 18,
    other: 0,
  });
  assert.equal(finalized.sequenceDiagnostics.serializerOrdinalMismatchCount, 0);
  assert.equal(finalized.sequenceDiagnostics.serializerDuplicateIndexCount, 0);
  assert.equal(finalized.sequenceDiagnostics.serializerOmittedIndexCount, 0);
  assert.equal(finalized.sequenceDiagnostics.previewSaveEqual, true);
  assert.equal(finalized.sequenceDiagnostics.duplicateFinalIdCount, 0);
  assert.equal(finalized.sequenceDiagnostics.valid, true);
});

test("duplicate stable IDs remain a finalized-array invariant failure", () => {
  const duplicate = adapter.finalizeMessageSequence("Duplicate ID", [
    { stableId: "message-duplicate-final", role: "assistant", markdown: "First" },
    { stableId: "message-duplicate-final", role: "assistant", markdown: "Second" },
  ]);
  assert.equal(duplicate.sequenceDiagnostics.valid, false);
  assert.equal(
    duplicate.sequenceDiagnostics.invariantFailureCategoryCounts["duplicate-stable-message"],
    1,
  );

});

test("declared message and role-count mismatches expose specific categories", () => {
  const finalized = adapter.finalizeMessageSequence("Declared counts", [
    { stableId: "message-count-user", role: "user", markdown: "Question" },
    { stableId: "message-count-assistant", role: "assistant", markdown: "Answer" },
    { stableId: "message-count-other", role: "other", markdown: "Visible tool event" },
  ]);

  assert.equal(finalized.sequenceDiagnostics.valid, true);
  assert.deepEqual(finalized.roleCounts, { user: 1, assistant: 1, other: 1 });
  assert.deepEqual(
    finalized.renderManifest.events.map(({ role, ordinal }) => ({ role, ordinal })),
    [
      { role: "user", ordinal: 1 },
      { role: "assistant", ordinal: 1 },
      { role: "other", ordinal: 1 },
    ],
  );

  const messageMismatch = adapter.validateFinalizedSequence(
    finalized.messages,
    finalized.renderManifest,
    { messageCount: 4, roleCounts: { user: 1, assistant: 1, other: 1 } },
  );
  assert.equal(
    messageMismatch.invariantFailureCategoryCounts["message-count-mismatch"],
    1,
  );

  const roleMismatch = adapter.validateFinalizedSequence(
    finalized.messages,
    finalized.renderManifest,
    { messageCount: 3, roleCounts: { user: 1, assistant: 2, other: 0 } },
  );
  assert.equal(roleMismatch.invariantFailureCategoryCounts["role-count-mismatch"], 1);
  assert.equal(roleMismatch.invariantFailureCategoryCounts["message-count-mismatch"], 0);
});

test("serializer bookkeeping detects duplicate, omitted, reordered, and outside messages", () => {
  const finalized = adapter.finalizeMessageSequence("Role sequence", [
    { stableId: "message-role-order-user-1", role: "user", markdown: "First question" },
    {
      stableId: "message-role-order-assistant-1",
      role: "assistant",
      markdown: "First answer",
    },
    { stableId: "message-role-order-user-2", role: "user", markdown: "Second question" },
    {
      stableId: "message-role-order-assistant-2",
      role: "assistant",
      markdown: "Second answer",
    },
  ]);
  const validateEvents = (events) =>
    adapter.validateFinalizedSequence(
      finalized.messages,
      { ...finalized.renderManifest, events },
      { messageCount: finalized.messageCount, roleCounts: finalized.roleCounts },
    );
  const events = finalized.renderManifest.events;
  const duplicated = validateEvents([events[0], events[0], events[2], events[3]]);
  const omitted = validateEvents([events[0], events[1], events[3]]);
  const reordered = validateEvents([events[1], events[0], events[2], events[3]]);
  const outside = validateEvents([
    events[0],
    events[1],
    events[2],
    { ...events[3], finalizedMessageIndex: 99 },
  ]);
  const wrongWrapperCount = validateEvents([
    { ...events[0], wrapperEmittedCount: 2 },
    ...events.slice(1),
  ]);
  const wrongBodyCount = validateEvents([
    { ...events[0], bodyEmittedCount: 0 },
    ...events.slice(1),
  ]);

  assert.equal(duplicated.invariantFailureCategoryCounts["serializer-duplicate-index"], 1);
  assert.equal(duplicated.invariantFailureCategoryCounts["serializer-omitted-index"], 1);
  assert.equal(omitted.invariantFailureCategoryCounts["serializer-message-count-mismatch"], 1);
  assert.equal(omitted.invariantFailureCategoryCounts["serializer-omitted-index"], 1);
  assert.equal(reordered.invariantFailureCategoryCounts["serializer-order-mismatch"], 2);
  assert.equal(reordered.valid, false);
  assert.equal(
    outside.invariantFailureCategoryCounts["serializer-outside-finalized-array"],
    1,
  );
  assert.equal(
    wrongWrapperCount.invariantFailureCategoryCounts[
      "serializer-wrapper-count-mismatch"
    ],
    1,
  );
  assert.equal(
    wrongBodyCount.invariantFailureCategoryCounts["serializer-body-count-mismatch"],
    1,
  );
});

test("serializer bookkeeping detects wrong role, ordinal, and source array", () => {
  const finalized = adapter.finalizeMessageSequence("Serializer identity", [
    { stableId: "serializer-user", role: "user", markdown: "Question" },
    { stableId: "serializer-assistant", role: "assistant", markdown: "Answer" },
  ]);
  const events = finalized.renderManifest.events;
  const validateEvents = (tamperedEvents, transcriptPair = {}) =>
    adapter.validateFinalizedSequence(
      finalized.messages,
      { ...finalized.renderManifest, events: tamperedEvents },
      { messageCount: finalized.messageCount, roleCounts: finalized.roleCounts },
      transcriptPair,
    );
  const wrongRole = validateEvents([{ ...events[0], role: "assistant" }, events[1]]);
  const wrongOrdinal = validateEvents([events[0], { ...events[1], ordinal: 2 }]);
  const otherFinalized = adapter.finalizeMessageSequence("Different array", [
    { stableId: "different-user", role: "user", markdown: "Different question" },
    { stableId: "different-assistant", role: "assistant", markdown: "Different answer" },
  ]);
  const differentArray = validateEvents(otherFinalized.renderManifest.events);
  const previewMismatch = validateEvents(events, {
    previewTranscript: finalized.transcript,
    savedRawTranscript: `${finalized.transcript}changed`,
  });

  assert.equal(wrongRole.invariantFailureCategoryCounts["serializer-role-mismatch"] > 0, true);
  assert.equal(
    wrongOrdinal.invariantFailureCategoryCounts["serializer-ordinal-mismatch"],
    1,
  );
  assert.equal(
    differentArray.invariantFailureCategoryCounts["serializer-source-array-mismatch"],
    2,
  );
  assert.equal(previewMismatch.invariantFailureCategoryCounts["preview-save-mismatch"], 1);
  assert.equal(previewMismatch.previewSaveEqual, false);
});

test("literal wrapper-like headings and copied transcripts remain opaque source content", () => {
  const copiedTranscript = [
    "## User 1",
    "",
    "First copied question.",
    "",
    "## Assistant 1",
    "",
    "First copied answer.",
    "",
    "## Other 1",
    "",
    "> ## User 2",
    "",
    "- ## Assistant 2",
    "",
    "`## Other 2`",
    "",
    "```markdown",
    "## Assistant 3",
    "```",
  ].join("\n");
  const finalized = adapter.finalizeMessageSequence("Literal heading", [
    {
      stableId: "message-literal-heading-user",
      role: "user",
      markdown: `Quote this literal heading:\n\n## Assistant 15\n\n${copiedTranscript}`,
    },
    {
      stableId: "message-literal-heading-assistant",
      role: "assistant",
      markdown: "Preserved without text deduplication.",
    },
  ]);

  assert.equal(finalized.sequenceDiagnostics.valid, true);
  assert.equal(finalized.renderManifest.messageCount, 2);
  assert.equal(finalized.renderManifest.wrapperEventCount, 2);
  assert.deepEqual(finalized.renderManifest.roleEventCounts, {
    user: 1,
    assistant: 1,
    other: 0,
  });
  assert.equal(finalized.transcript.includes(copiedTranscript), true);
  assert.match(finalized.transcript, /## User 1[\s\S]+## Assistant 15[\s\S]+## Assistant 1/);
});

test("wrapper-shaped lines and unmatched fences never become transcript structure", () => {
  const finalized = adapter.finalizeMessageSequence("Fenced heading", [
    {
      stableId: "message-fenced-heading-user",
      role: "user",
      markdown: "```markdown\n## Assistant 15\n```\n\nUnmatched-looking example:\n\n```",
    },
    {
      stableId: "message-fenced-heading-assistant",
      role: "assistant",
      markdown: "The fenced example remains source code.",
    },
  ]);

  assert.equal(finalized.sequenceDiagnostics.valid, true);
  assert.equal(finalized.renderManifest.wrapperEventCount, 2);
  assert.equal(finalized.renderManifest.bodyEventCount, 2);
  assert.match(finalized.transcript, /```markdown\n## Assistant 15\n```/);
});

test("capture assembly rejects reachable coverage for an invalid finalized sequence", () => {
  const document = parseFixture(FIXTURE);
  const finalized = adapter.finalizeMessageSequence("Invalid serialization", [
    {
      stableId: "message-invalid-serialization-user",
      role: "user",
      markdown: "## Assistant 15",
    },
  ]);
  const invalidDiagnostics = adapter.validateFinalizedSequence(
    finalized.messages,
    {
      ...finalized.renderManifest,
      events: [finalized.renderManifest.events[0], finalized.renderManifest.events[0]],
    },
    { messageCount: finalized.messageCount, roleCounts: finalized.roleCounts },
  );
  const invalidFinalized = Object.freeze({ ...finalized, sequenceDiagnostics: invalidDiagnostics });
  const reachableCoverage = {
    captureScope: "reachable-active-branch",
    completenessStatus: "reachable",
    collectionMethod: "dom-scroll-reconciliation",
    completenessBasis: "stable-id-connected-boundaries",
  };

  assert.equal(invalidFinalized.sequenceDiagnostics.valid, false);
  assert.throws(
    () => adapter.captureFromFinalized(document, URL, invalidFinalized, reachableCoverage),
    /cannot be classified as reachable/,
  );
  const partial = adapter.captureFromFinalized(document, URL, invalidFinalized, {
    ...reachableCoverage,
    completenessStatus: "partial",
    completenessBasis: "serializer-duplicate-index",
  });
  assert.equal(partial.coverage.completenessStatus, "partial");
  assert.equal(partial.coverage.completenessBasis, "serializer-duplicate-index");
});

test("untruncated preview and saved CaptureRequest use the identical finalized transcript", () => {
  const document = parseFixture(THIRTY_SIX_MESSAGE_FIXTURE);
  const messages = adapter.extractMessageWindow(document).messages;
  const finalized = adapter.finalizeMessageSequence(adapter.title(document), messages);
  const capture = adapter.captureFromFinalized(document, URL, finalized, {
    captureScope: "reachable-active-branch",
    completenessStatus: "reachable",
    collectionMethod: "dom-scroll-reconciliation",
    completenessBasis: "stable-id-connected-boundaries",
  });
  const preview = collector.boundedTranscriptPreview(capture.transcript, 1024 * 1024);
  const payload = transport.capturePayload(capture);

  assert.equal(preview.truncated, false);
  assert.equal(preview.text, finalized.transcript);
  assert.equal(payload.content, preview.text);
  assert.deepEqual(payload.metadata.message_role_counts, finalized.roleCounts);
  assert.equal(payload.metadata.message_count, finalized.messageCount);
});

test("experimental start previews and saves one immutable finalized transcript", async () => {
  const document = parseFixture(THIRTY_SIX_MESSAGE_FIXTURE);
  const main = document.querySelector("main");
  main.scrollTop = 500;
  main.scrollHeight = 1000;
  main.clientHeight = 500;
  main.isConnected = true;
  main.getBoundingClientRect = () => ({ top: 0 });
  const originalStyle = globalThis.getComputedStyle;
  globalThis.getComputedStyle = (node) => ({
    display: "block",
    visibility: "visible",
    contentVisibility: "visible",
    overflowY: node === main ? "auto" : "visible",
  });
  collector.discardPending();
  try {
    const result = await collector.start(document, URL, {
      renderWaitMs: 0,
      restorationSettleMs: 0,
      maxNoProgress: 10,
    });
    const pending = collector.peekPending();
    const payload = transport.capturePayload(pending);

    assert.equal(result.summary.total, 36);
    assert.deepEqual(result.summary.roles, { user: 18, assistant: 18, other: 0 });
    assert.equal(result.summary.stopReason, "completed");
    assert.equal(result.summary.completenessStatus, "reachable");
    assert.equal(result.diagnostic.sequenceInvariantValid, true);
    assert.equal(result.diagnostic.uniqueReconciledIdCount, 36);
    assert.equal(result.diagnostic.finalMessageArrayCount, 36);
    assert.equal(result.diagnostic.serializerMessageCount, 36);
    assert.equal(result.diagnostic.serializerWrapperEventCount, 36);
    assert.equal(result.diagnostic.serializerBodyEventCount, 36);
    assert.deepEqual(result.diagnostic.serializerRoleEventCounts, {
      user: 18,
      assistant: 18,
      other: 0,
    });
    assert.equal(result.diagnostic.serializerOrdinalMismatchCount, 0);
    assert.equal(result.diagnostic.serializerDuplicateIndexCount, 0);
    assert.equal(result.diagnostic.serializerOmittedIndexCount, 0);
    assert.equal(result.diagnostic.previewSaveEqual, true);
    assert.equal(result.transcriptPreview.truncated, false);
    assert.equal(result.transcriptPreview.text, pending.transcript);
    assert.equal(payload.content, pending.transcript);
  } finally {
    collector.discardPending();
    globalThis.getComputedStyle = originalStyle;
  }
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

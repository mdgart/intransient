"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");

const collector = require("../lib/conversation_collector.js");

function messages(count, prefix = "message") {
  return Array.from({ length: count }, (_, index) => ({
    stableId: `${prefix}-${String(index + 1).padStart(4, "0")}`,
    role: index % 2 === 0 ? "user" : "assistant",
    markdown: `Synthetic message ${index + 1}`,
  }));
}

function virtualEnvironment(source, options = {}) {
  const state = {
    source: [...source],
    windowSize: options.windowSize || source.length,
    position: options.position ?? Math.max(0, source.length - (options.windowSize || source.length)),
    originalPosition: null,
    now: 0,
    waits: 0,
    cancelled: false,
    attached: true,
    restored: false,
  };
  state.originalPosition = state.position;
  const environment = {
    attached: () => state.attached,
    atTop: () => state.position === 0,
    atBottom: () => state.position >= Math.max(0, state.source.length - state.windowSize),
    cancelled: () => state.cancelled,
    now: () => state.now,
    position: () => state.position,
    restore: (position) => {
      state.restored = true;
      state.position = Math.max(0, Math.min(state.source.length - 1, position + (options.restorePositionDelta || 0)));
    },
    restorationState: () => ({
      anchorKey:
        state.source[state.position]?.stableId || null,
      anchorOffset: state.restored ? options.restoreOffset || 0 : 0,
      atTop: state.position === 0,
      atBottom: state.position >= Math.max(0, state.source.length - state.windowSize),
      scrollTop: state.position,
    }),
    scroll: (direction) => {
      if (options.freezeScroll) return;
      const maximum = Math.max(0, state.source.length - state.windowSize);
      const step = Math.max(1, state.windowSize - 1);
      state.position = Math.max(0, Math.min(maximum, state.position + direction * step));
    },
    snapshot: () => {
      if (options.failSnapshot && state.waits > 0) throw new Error("synthetic snapshot failure");
      return {
        messages: state.source.slice(state.position, state.position + state.windowSize),
        structureDiagnostics: options.structureDiagnostics,
        streaming: Boolean(options.streaming),
      };
    },
    wait: async (milliseconds) => {
      state.waits += 1;
      state.now += options.waitAdvanceMs ?? milliseconds;
      if (options.detachAtWait === state.waits) state.attached = false;
      if (options.appendAtWait === state.waits) {
        state.source.push({
          stableId: "message-new-arrival",
          role: "assistant",
          markdown: "New arrival during capture",
        });
      }
    },
  };
  return { environment, state };
}

test("all simultaneously rendered messages produce a reachable connected result", async () => {
  const { environment, state } = virtualEnvironment(messages(6));
  const result = await collector.collectReachable(environment);

  assert.equal(result.coverage.completenessStatus, "reachable");
  assert.equal(result.reconciliation.messages.length, 6);
  assert.equal(result.reachedTop, true);
  assert.equal(result.reachedBottom, true);
  assert.equal(state.position, state.originalPosition);
});

test("fifty virtualized messages reconcile through overlapping windows", async () => {
  const { environment, state } = virtualEnvironment(messages(55), { windowSize: 6 });
  const progress = [];
  const result = await collector.collectReachable(
    environment,
    { renderWaitMs: 1 },
    (value) => progress.push(value.uniqueMessageCount),
  );

  assert.equal(result.stopReason, "completed");
  assert.equal(result.reconciliation.messages.length, 55);
  assert.deepEqual(
    result.reconciliation.messages.map((message) => message.stableId),
    messages(55).map((message) => message.stableId),
  );
  assert.equal(progress.at(-1), 55);
  assert.equal(state.position, state.originalPosition);
});

test("missing stable IDs stop without unsafe text deduplication", async () => {
  const repeated = [
    { stableId: null, role: "user", markdown: "identical" },
    { stableId: null, role: "user", markdown: "identical" },
  ];
  const { environment } = virtualEnvironment(repeated);
  const result = await collector.collectReachable(environment);

  assert.equal(result.stopReason, "missing-stable-message-ids");
  assert.equal(result.coverage.completenessStatus, "unknown");
  assert.equal(result.reconciliation.messages.length, 2);
});

test("active streaming stops collection at an unknown boundary", async () => {
  const { environment } = virtualEnvironment(messages(4), { streaming: true });
  const result = await collector.collectReachable(environment);

  assert.equal(result.stopReason, "streaming-response");
  assert.equal(result.coverage.completenessStatus, "unknown");
});

test("only fixed unresolved DOM categories are fatal", () => {
  const resolved = collector.classifyDomStructureCategories({
    "multiple-visible-content-roots-observed": 77,
    "resolved-content-root-selections": 77,
    "lower-priority-content-roots-ignored": 77,
    "content-root-candidates-observed": 154,
    "future-observation-counter": 999,
  });
  const conflicted = collector.classifyDomStructureCategories({
    "multiple-visible-content-roots-observed": 77,
    "resolved-content-root-selections": 77,
    "unresolved-visible-content-root-conflicts": 2,
    "ambiguous-stable-message-owners": 3,
    "stable-owner-role-conflicts": 4,
    "stable-owner-content-conflicts": 5,
  });

  assert.deepEqual(collector.DOM_FATAL_CONFLICT_CATEGORY_NAMES, [
    "unresolved-visible-content-root-conflicts",
    "ambiguous-stable-message-owners",
    "stable-owner-role-conflicts",
    "stable-owner-content-conflicts",
  ]);
  assert.equal(resolved.conflictCount, 0);
  assert.equal(resolved.hasFatalConflict, false);
  assert.equal(conflicted.conflictCount, 14);
  assert.equal(conflicted.hasFatalConflict, true);
  assert.deepEqual(conflicted.conflictCategoryCounts, {
    "unresolved-visible-content-root-conflicts": 2,
    "ambiguous-stable-message-owners": 3,
    "stable-owner-role-conflicts": 4,
    "stable-owner-content-conflicts": 5,
  });
});

test("resolved root competition remains reachable even with live-equivalent counts", async () => {
  const { environment } = virtualEnvironment(messages(36), {
    windowSize: 6,
    structureDiagnostics: {
      categoryCounts: {
        "multiple-visible-content-roots-observed": 77,
        "resolved-content-root-selections": 77,
        "lower-priority-content-roots-ignored": 77,
      },
    },
  });
  const result = await collector.collectReachable(environment);

  assert.equal(result.stopReason, "completed");
  assert.equal(result.coverage.completenessStatus, "reachable");
  assert.equal(result.reconciliation.messages.length, 36);
  assert.deepEqual(
    result.reconciliation.messages.map((message) => message.stableId),
    messages(36).map((message) => message.stableId),
  );
  assert.equal(result.domStructureConflictCount, 0);
  assert.equal(
    result.domStructureCategoryCounts["multiple-visible-content-roots-observed"] >= 77,
    true,
  );
  assert.equal(
    result.domStructureCategoryCounts["resolved-content-root-selections"] >= 77,
    true,
  );
  assert.equal(
    result.domStructureCategoryCounts["multiple-visible-content-roots-observed"],
    result.domStructureCategoryCounts["resolved-content-root-selections"],
  );
  assert.equal(
    result.domStructureCategoryCounts["resolved-content-root-selections"],
    result.domStructureCategoryCounts["lower-priority-content-roots-ignored"],
  );
  assert.equal(
    result.domStructureCategoryCounts[
      "unresolved-visible-content-root-conflicts"
    ],
    0,
  );
});

test("unresolved DOM structure ambiguity downgrades an otherwise connected result", async () => {
  const { environment } = virtualEnvironment(messages(4), {
    structureDiagnostics: {
      categoryCounts: { "unresolved-visible-content-root-conflicts": 1 },
    },
  });
  const result = await collector.collectReachable(environment);

  assert.equal(result.reconciliation.conflictCount, 0);
  assert.equal(result.stopReason, "dom-structure-conflict");
  assert.equal(result.coverage.completenessStatus, "partial");
  assert.equal(result.domStructureConflictCount > 0, true);
  assert.equal(
    result.domStructureConflictCategoryCounts[
      "unresolved-visible-content-root-conflicts"
    ] > 0,
    true,
  );
});

test("serializer invariant failure downgrades reachable coverage", async () => {
  const { environment } = virtualEnvironment(messages(4));
  const result = await collector.collectReachable(environment);
  const invalid = collector.emptySequenceDiagnostics();
  invalid.valid = false;
  invalid.uniqueReconciledIdCount = 4;
  invalid.finalMessageArrayCount = 4;
  invalid.declaredMessageCount = 4;
  invalid.serializerMessageCount = 4;
  invalid.serializerWrapperEventCount = 5;
  invalid.serializerBodyEventCount = 4;
  invalid.computedRoleCounts = { user: 2, assistant: 2, other: 0 };
  invalid.serializerRoleEventCounts = { user: 2, assistant: 2, other: 0 };
  invalid.invariantFailureCategoryCounts["serializer-wrapper-count-mismatch"] = 1;

  collector.applySequenceValidation(result, invalid);

  assert.equal(result.stopReason, "serializer-wrapper-count-mismatch");
  assert.equal(result.coverage.completenessStatus, "partial");
  assert.equal(result.coverage.completenessBasis, "serializer-wrapper-count-mismatch");
  const publicResult = collector.publicResult(result, "adapter-test", 100, "preview");
  assert.equal(publicResult.summary.completenessStatus, "partial");
  assert.equal(publicResult.summary.stopReason, "serializer-wrapper-count-mismatch");
  assert.equal(publicResult.requiresConfirmation, true);
});

test("serializer ordinal mismatches force an explicit partial result", async () => {
  const { environment } = virtualEnvironment(messages(2));
  const result = await collector.collectReachable(environment);
  const invalid = collector.emptySequenceDiagnostics();
  invalid.valid = false;
  invalid.uniqueReconciledIdCount = 2;
  invalid.finalMessageArrayCount = 2;
  invalid.declaredMessageCount = 2;
  invalid.serializerMessageCount = 2;
  invalid.serializerWrapperEventCount = 2;
  invalid.serializerBodyEventCount = 2;
  invalid.serializerOrdinalMismatchCount = 1;
  invalid.computedRoleCounts = { user: 1, assistant: 1, other: 0 };
  invalid.serializerRoleEventCounts = { user: 1, assistant: 1, other: 0 };
  invalid.invariantFailureCategoryCounts["serializer-ordinal-mismatch"] = 1;

  collector.applySequenceValidation(result, invalid);

  assert.equal(result.stopReason, "serializer-ordinal-mismatch");
  assert.equal(result.coverage.completenessStatus, "partial");
  const diagnostic = collector.diagnostic(result, "adapter-test", result.limits);
  assert.equal(diagnostic.serializerOrdinalMismatchCount, 1);
  assert.equal(JSON.stringify(diagnostic).includes("Synthetic message"), false);
});

test("new messages arriving during a bottom-origin collection are detected", async () => {
  const { environment } = virtualEnvironment(messages(12), {
    windowSize: 4,
    appendAtWait: 1,
  });
  const result = await collector.collectReachable(environment, { renderWaitMs: 1 });

  assert.equal(result.stopReason, "conversation-changed");
  assert.equal(result.coverage.completenessStatus, "partial");
});

test("cancellation, timeout, iteration, no-progress, and detachment limits stop safely", async () => {
  const cancellation = virtualEnvironment(messages(20), { windowSize: 4 });
  const cancelled = await collector.collectReachable(
    cancellation.environment,
    { renderWaitMs: 1 },
    () => {
      cancellation.state.cancelled = true;
    },
  );
  assert.equal(cancelled.stopReason, "cancelled");
  assert.equal(cancellation.state.position, cancellation.state.originalPosition);
  assert.equal(collector.peekPending(), null);

  const timeout = virtualEnvironment(messages(20), { windowSize: 4, waitAdvanceMs: 10 });
  assert.equal(
    (await collector.collectReachable(timeout.environment, { maxDurationMs: 5 })).stopReason,
    "timeout",
  );

  const iterations = virtualEnvironment(messages(20), { windowSize: 4 });
  assert.equal(
    (await collector.collectReachable(iterations.environment, { maxIterations: 2 })).stopReason,
    "maximum-iterations",
  );

  const frozen = virtualEnvironment(messages(20), { windowSize: 4, freezeScroll: true });
  assert.equal(
    (await collector.collectReachable(frozen.environment, { maxNoProgress: 2 })).stopReason,
    "no-progress",
  );

  const detached = virtualEnvironment(messages(20), { windowSize: 4, detachAtWait: 1 });
  assert.equal(
    (await collector.collectReachable(detached.environment)).stopReason,
    "scroll-container-detached",
  );
});

test("scroll position is restored after collector failure", async () => {
  const { environment, state } = virtualEnvironment(messages(12), {
    windowSize: 4,
    failSnapshot: true,
  });
  const result = await collector.collectReachable(environment);

  assert.equal(result.stopReason, "collector-error");
  assert.equal(result.scrollRestored, true);
  assert.equal(state.position, state.originalPosition);
});

test("small pixel restoration drift on the same visible message passes", async () => {
  const { environment } = virtualEnvironment(messages(12), {
    windowSize: 4,
    position: 5,
    restoreOffset: 12,
  });
  const result = await collector.collectReachable(environment, { restorationTolerancePx: 32 });

  assert.equal(result.scrollRestored, true);
  assert.equal(result.scrollRestorationStatus, "same-visible-message");
  assert.equal(result.stopReason, "completed");
});

test("complete capture plus failed restoration remains reachable with a warning", async () => {
  const { environment } = virtualEnvironment(messages(12), {
    windowSize: 4,
    position: 5,
    restorePositionDelta: -2,
  });
  const result = await collector.collectReachable(environment);

  assert.equal(result.scrollRestored, false);
  assert.equal(result.scrollRestorationStatus, "different-visible-message");
  assert.equal(result.stopReason, "completed");
  assert.equal(result.coverage.completenessStatus, "reachable");
  const publicResult = collector.publicResult(result, "adapter-test", 100, "preview");
  assert.equal(publicResult.summary.completenessStatus, "reachable");
  assert.equal(publicResult.summary.scrollRestored, false);
  assert.equal(
    publicResult.summary.scrollRestorationWarning,
    "Reading position was not restored (different-visible-message); this is a non-fatal operational warning separate from capture completeness.",
  );
  assert.equal(publicResult.diagnostic.scrollRestorationWarning, publicResult.summary.scrollRestorationWarning);
});

test("bottom restoration targets the current bottom after one turn is added", async () => {
  const container = {
    scrollTop: 800,
    clientHeight: 200,
    scrollHeight: 1000,
    isConnected: true,
    getBoundingClientRect: () => ({ top: 0, bottom: 200 }),
  };
  const renderedMessages = [
    {
      stableId: "synthetic-old-tail",
      getBoundingClientRect: () => ({ top: 100, bottom: 200 }),
    },
  ];
  const document = { querySelectorAll: () => renderedMessages };
  const environment = collector.browserEnvironment(
    document,
    {
      findScrollContainer: () => container,
      stableMessageId: (message) => message.stableId,
      extractMessageWindow: () => ({ messages: [] }),
    },
    { cancelled: false },
  );
  const before = environment.restorationState();

  renderedMessages.push(
    {
      stableId: "synthetic-new-user",
      getBoundingClientRect: () => ({ top: 200, bottom: 300 }),
    },
    {
      stableId: "synthetic-new-assistant",
      getBoundingClientRect: () => ({ top: 300, bottom: 400 }),
    },
  );
  container.scrollHeight = 1200;
  container.scrollTop = 0;
  await environment.restore(800, before, 0);
  const after = environment.restorationState();

  assert.equal(container.scrollTop, 1000);
  assert.equal(after.atBottom, true);
  assert.equal(collector.restorationStatus(before, after, 32), "current-bottom");
});

test("middle restoration relocates the same stable anchor and offset", async () => {
  const container = {
    scrollTop: 400,
    clientHeight: 200,
    scrollHeight: 1000,
    isConnected: true,
    getBoundingClientRect: () => ({ top: 100, bottom: 300 }),
  };
  let layoutShift = 0;
  const anchor = {
    stableId: "synthetic-middle-anchor",
    getBoundingClientRect: () => ({
      top: 530 + layoutShift - container.scrollTop,
      bottom: 630 + layoutShift - container.scrollTop,
    }),
  };
  const document = { querySelectorAll: () => [anchor] };
  const environment = collector.browserEnvironment(
    document,
    {
      findScrollContainer: () => container,
      stableMessageId: (message) => message.stableId,
      extractMessageWindow: () => ({ messages: [] }),
    },
    { cancelled: false },
  );
  const before = environment.restorationState();

  layoutShift = 20;
  container.scrollTop = 800;
  await environment.restore(400, before, 0);
  const after = environment.restorationState();

  assert.equal(container.scrollTop, 420);
  assert.equal(after.anchorKey, before.anchorKey);
  assert.equal(after.anchorOffset, before.anchorOffset);
  assert.equal(collector.restorationStatus(before, after, 32), "same-visible-message");
});

test("missing stable anchor falls back to the original pixel position", async () => {
  const container = {
    scrollTop: 400,
    clientHeight: 200,
    scrollHeight: 1000,
    isConnected: true,
    getBoundingClientRect: () => ({ top: 100, bottom: 300 }),
  };
  const anchor = {
    stableId: "synthetic-disappearing-anchor",
    getBoundingClientRect: () => ({ top: 130, bottom: 230 }),
  };
  let anchors = [anchor];
  const document = { querySelectorAll: () => anchors };
  const environment = collector.browserEnvironment(
    document,
    {
      findScrollContainer: () => container,
      stableMessageId: (message) => message.stableId,
      extractMessageWindow: () => ({ messages: [] }),
    },
    { cancelled: false },
  );
  const before = environment.restorationState();

  anchors = [];
  container.scrollTop = 800;
  await environment.restore(400, before, 0);
  const after = environment.restorationState();

  assert.equal(container.scrollTop, 400);
  assert.equal(after.anchorKey, null);
  assert.equal(collector.restorationStatus(before, after, 32), "exact-scroll-position");
});

test("privacy diagnostics exclude content, IDs, titles, URLs, tokens, paths, and raw DOM", async () => {
  const canary = [
    ...messages(2, "privacy-before"),
    {
      stableId: "message-private-canary-id",
      role: "user",
      markdown: "CANARY-TRANSCRIPT-SECRET",
    },
    ...messages(2, "privacy-after"),
  ];
  const { environment } = virtualEnvironment(canary, {
    windowSize: 2,
    position: 2,
    restorePositionDelta: -1,
    structureDiagnostics: {
      categoryCounts: {
        "semantic-containers-observed": 1,
        "message-private-canary-id": 999,
      },
    },
  });
  const result = await collector.collectReachable(environment);
  result.sequenceDiagnostics = {
    ...collector.emptySequenceDiagnostics(),
    invariantFailureCategoryCounts: {
      "serializer-message-count-mismatch": 0,
      "message-private-canary-id": 999,
    },
  };
  const diagnostic = collector.diagnostic(result, "adapter-test", result.limits);
  const serialized = JSON.stringify(diagnostic);
  const unsafeSource = JSON.stringify(result.reconciliation);

  assert.match(unsafeSource, /CANARY-TRANSCRIPT-SECRET/);
  assert.match(unsafeSource, /message-private-canary-id/);

  for (const forbidden of [
    "CANARY-TRANSCRIPT-SECRET",
    "message-private-canary-id",
    "Synthetic private title",
    "https://chatgpt.com/c/private",
    "pairing-token-canary",
    "/private/workspace",
    "<article",
  ]) {
    assert.equal(serialized.includes(forbidden), false);
  }
  assert.equal(typeof diagnostic.reconciliationCategoryCounts, "object");
  assert.equal(
    Object.hasOwn(diagnostic.reconciliationCategoryCounts, "repeated-edge-observation"),
    true,
  );
  assert.equal(typeof diagnostic.scrollRestorationStatus, "string");
  assert.equal(typeof diagnostic.scrollRestorationWarning, "string");
  assert.match(diagnostic.scrollRestorationWarning, /non-fatal operational warning/);
  assert.equal(typeof diagnostic.domStructureConflictCategoryCounts, "object");
  assert.equal(
    Object.hasOwn(diagnostic.domStructureConflictCategoryCounts, "message-private-canary-id"),
    false,
  );
  assert.equal(diagnostic.domStructureCategoryCounts["semantic-containers-observed"] > 0, true);
  assert.equal(typeof diagnostic.uniqueReconciledIdCount, "number");
  assert.equal(typeof diagnostic.finalMessageArrayCount, "number");
  assert.equal(typeof diagnostic.finalizedRoleCounts, "object");
  assert.equal(typeof diagnostic.serializerMessageCount, "number");
  assert.equal(typeof diagnostic.serializerWrapperEventCount, "number");
  assert.equal(typeof diagnostic.serializerBodyEventCount, "number");
  assert.equal(typeof diagnostic.serializerRoleEventCounts, "object");
  assert.equal(typeof diagnostic.serializerOrdinalMismatchCount, "number");
  assert.equal(typeof diagnostic.serializerDuplicateIndexCount, "number");
  assert.equal(typeof diagnostic.serializerOmittedIndexCount, "number");
  assert.equal(typeof diagnostic.previewSaveEqual, "boolean");
  assert.equal(typeof diagnostic.sequenceInvariantCategoryCounts, "object");
  assert.equal(Object.hasOwn(diagnostic.sequenceInvariantCategoryCounts, "message-private-canary-id"), false);
});

test("bounded transcript preview is local content outside privacy-safe diagnostics", () => {
  const transcript = `# Conversation\n\n${"visible markdown\n".repeat(100)}`;
  const preview = collector.boundedTranscriptPreview(transcript, 64);

  assert.equal(preview.truncated, true);
  assert.equal(preview.displayedBytes <= 64, true);
  assert.equal(preview.totalBytes > preview.displayedBytes, true);
  assert.match(preview.text, /# Conversation/);
});

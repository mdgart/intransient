"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const {
  collectionPreviewState,
  createPopupController,
  resultState,
} = require("../lib/popup_controller.js");

function fixture() {
  const renders = [];
  let rememberHandler;
  let collectHandler;
  let saveHandler;
  let cancelHandler;
  let testHandler;
  const view = {
    render(state) {
      renders.push(state);
    },
    onRemember(handler) {
      rememberHandler = handler;
    },
    onCollect(handler) {
      collectHandler = handler;
    },
    onSaveCollection(handler) {
      saveHandler = handler;
    },
    onCancelCollection(handler) {
      cancelHandler = handler;
    },
    onTestConnection(handler) {
      testHandler = handler;
    },
  };
  return {
    renders,
    view,
    remember: () => rememberHandler(),
    collect: () => collectHandler(),
    save: () => saveHandler(),
    cancel: () => cancelHandler(),
    testConnection: () => testHandler(),
  };
}

test("popup contains a bounded scrollable unsaved transcript preview", () => {
  const markup = fs.readFileSync(path.join(__dirname, "../popup.html"), "utf8");
  const styles = fs.readFileSync(path.join(__dirname, "../styles.css"), "utf8");

  assert.match(markup, /id="transcript-preview"/);
  assert.match(markup, /id="preview-output"/);
  assert.match(markup, /Unsaved transcript preview/);
  assert.match(styles, /max-height:\s*260px/);
  assert.match(styles, /overflow:\s*auto/);
});

test("does not capture before explicit remember action", async () => {
  const page = fixture();
  let captureCalls = 0;
  const controller = createPopupController(page.view, {
    detect: async () => ({ supported: true, product: "ChatGPT" }),
    status: async () => ({ workspace: { name: "Synthetic workspace" } }),
    capture: async () => {
      captureCalls += 1;
      return {
        ok: true,
        status: "captured",
        capture: { id: "discussion-one" },
        captureSummary: {
          scope: "currently-loaded-dom",
          total: 9,
          roles: { user: 6, assistant: 3 },
        },
      };
    },
  });

  assert.equal(captureCalls, 0);
  await controller.start();
  assert.equal(captureCalls, 0);
  assert.equal(page.renders.at(-1).kind, "ready");
  await page.remember();
  assert.equal(captureCalls, 1);
  assert.equal(page.renders.at(-1).kind, "success");
  assert.match(
    page.renders.at(-1).message,
    /9 currently loaded messages \(6 user, 3 assistant\)/,
  );
});

test("shows unsupported pages clearly", async () => {
  const page = fixture();
  const controller = createPopupController(page.view, {
    detect: async () => ({ supported: false }),
    status: async () => {
      throw new Error("status should not run");
    },
    capture: async () => {
      throw new Error("capture should not run");
    },
  });

  await controller.start();

  assert.equal(page.renders.at(-1).kind, "unsupported");
  assert.match(page.renders.at(-1).message, /ChatGPT conversation/);
});

test("maps success, idempotent duplicate, counts, and error states", () => {
  assert.deepEqual(
    resultState({
      ok: true,
      status: "captured",
      capture: { id: "discussion-new" },
      captureSummary: {
        scope: "currently-loaded-dom",
        total: 10,
        roles: { user: 6, assistant: 4 },
      },
    }),
    {
      kind: "success",
      message: "Conversation remembered: 10 currently loaded messages (6 user, 4 assistant).",
      captureId: "discussion-new",
    },
  );
  assert.deepEqual(
    resultState({
      ok: true,
      status: "already-remembered",
      capture: { id: "discussion-existing" },
      captureSummary: {
        scope: "currently-loaded-dom",
        total: 10,
        roles: { user: 6, assistant: 4 },
      },
    }),
    {
      kind: "duplicate",
      message:
        "Already remembered — the existing capture was reused: 10 currently loaded messages (6 user, 4 assistant).",
      captureId: "discussion-existing",
    },
  );
  assert.equal(resultState({ ok: false, error: "Receiver unavailable" }).kind, "error");
});

test("experimental collection previews before receiver submission", async () => {
  const page = fixture();
  let saveCalls = 0;
  let collectCalls = 0;
  const controller = createPopupController(page.view, {
    detect: async () => ({ supported: true, product: "ChatGPT" }),
    status: async () => ({ workspace: { name: "Synthetic workspace" } }),
    capture: async () => ({ ok: true }),
    collect: async () => {
      collectCalls += 1;
      return {
        ok: true,
        status: "collection-ready",
        requiresConfirmation: true,
        summary: {
          total: 47,
          roles: { user: 21, assistant: 26, other: 0 },
          stableIdsAvailable: true,
          reachedTop: true,
          reachedBottom: true,
          connected: true,
          conflicts: 0,
          gaps: "none-observed",
          completenessStatus: "reachable",
          stopReason: "completed",
          payloadWithinLimit: true,
        },
        diagnostic: { uniqueMessageCount: 47 },
        transcriptPreview: {
          text: "# ChatGPT Conversation: Synthetic\n\n## User 1\n\nPreview me.\n",
          truncated: false,
          displayedBytes: 61,
          totalBytes: 61,
        },
      };
    },
    saveCollection: async () => {
      saveCalls += 1;
      return {
        ok: true,
        status: "captured",
        capture: { id: "discussion-collected" },
        captureSummary: {
          scope: "reachable-active-branch",
          total: 47,
          roles: { user: 21, assistant: 26, other: 0 },
        },
      };
    },
    cancelCollection: async () => ({ ok: true }),
    discardCollection: async () => ({ ok: true }),
  });

  await controller.start();
  assert.equal(collectCalls, 0);
  await page.collect();

  assert.equal(collectCalls, 1);
  assert.equal(saveCalls, 0);
  assert.equal(page.renders.at(-1).kind, "collection-preview");
  assert.match(page.renders.at(-1).message, /does not prove provider-export completeness/);
  assert.match(page.renders.at(-1).transcriptPreview.text, /## User 1/);
  assert.equal(page.renders.at(-1).diagnostic.uniqueMessageCount, 47);
  await page.save();
  assert.equal(saveCalls, 1);
  assert.equal(page.renders.at(-1).kind, "success");
});

test("restoration warning remains visible while normal reachable save stays available", () => {
  const state = collectionPreviewState({
    requiresConfirmation: true,
    summary: {
      total: 38,
      roles: { user: 19, assistant: 19, other: 0 },
      stableIdsAvailable: true,
      reachedTop: true,
      reachedBottom: true,
      connected: true,
      conflicts: 0,
      gaps: "none-observed",
      completenessStatus: "reachable",
      stopReason: "completed",
      scrollRestored: false,
      scrollRestorationStatus: "different-visible-message",
      scrollRestorationWarning:
        "Reading position was not restored (different-visible-message); this is a non-fatal operational warning separate from capture completeness.",
      payloadWithinLimit: true,
    },
    diagnostic: {
      scrollRestored: false,
      scrollRestorationStatus: "different-visible-message",
      scrollRestorationWarning:
        "Reading position was not restored (different-visible-message); this is a non-fatal operational warning separate from capture completeness.",
    },
    transcriptPreview: { text: "synthetic reachable transcript", truncated: false },
  });

  assert.equal(state.partial, false);
  assert.equal(state.saveEnabled, true);
  assert.equal(state.saveLabel, "Save collected snapshot");
  assert.match(state.message, /Warning: Reading position was not restored/);
  assert.match(state.message, /non-fatal operational warning/);
  assert.equal(state.restorationWarning, state.collectionSummary.scrollRestorationWarning);
});

test("popup renders restoration separately from completeness", () => {
  const source = fs.readFileSync(path.join(__dirname, "../popup.js"), "utf8");

  assert.match(source, /Completeness:/);
  assert.match(source, /Reading position restored:/);
  assert.match(source, /scrollRestorationWarning/);
});

test("partial collection requires an explicit save-anyway state and can be discarded", async () => {
  const page = fixture();
  let discardCalls = 0;
  const controller = createPopupController(page.view, {
    detect: async () => ({ supported: true, product: "ChatGPT" }),
    status: async () => ({ workspace: { name: "Synthetic workspace" } }),
    capture: async () => ({ ok: true }),
    collect: async () => ({
      ok: true,
      status: "collection-ready",
      requiresConfirmation: true,
      summary: {
        total: 12,
        roles: { user: 6, assistant: 6, other: 0 },
        stableIdsAvailable: true,
        reachedTop: true,
        reachedBottom: false,
        connected: false,
        completenessStatus: "partial",
        stopReason: "maximum-iterations",
        payloadWithinLimit: true,
      },
      diagnostic: {},
    }),
    saveCollection: async () => {
      throw new Error("must not save");
    },
    cancelCollection: async () => ({ ok: true }),
    discardCollection: async () => {
      discardCalls += 1;
      return { ok: true };
    },
  });

  await controller.start();
  await page.collect();
  assert.equal(page.renders.at(-1).partial, true);
  assert.equal(page.renders.at(-1).saveEnabled, true);
  assert.equal(page.renders.at(-1).saveLabel, "Save partial snapshot anyway");
  assert.notEqual(page.renders.at(-1).saveLabel, "Save collected snapshot");
  await page.cancel();
  assert.equal(discardCalls, 1);
  assert.equal(page.renders.at(-1).kind, "ready");
});

test("serializer mismatch never presents the normal collected-snapshot save state", () => {
  const state = collectionPreviewState({
    requiresConfirmation: true,
    summary: {
      total: 36,
      roles: { user: 18, assistant: 18, other: 0 },
      stableIdsAvailable: true,
      reachedTop: true,
      reachedBottom: true,
      connected: true,
      conflicts: 0,
      gaps: "none-observed",
      completenessStatus: "partial",
      stopReason: "serializer-order-mismatch",
      payloadWithinLimit: true,
    },
    diagnostic: {
      sequenceInvariantValid: false,
      sequenceInvariantCategoryCounts: { "serializer-order-mismatch": 1 },
    },
    transcriptPreview: { text: "synthetic partial transcript", truncated: false },
  });

  assert.equal(state.partial, true);
  assert.equal(state.saveEnabled, true);
  assert.equal(state.saveLabel, "Save partial snapshot anyway");
  assert.notEqual(state.saveLabel, "Save collected snapshot");
  assert.match(state.message, /Partial or unknown collection/);
  assert.equal(state.collectionSummary.stopReason, "serializer-order-mismatch");
});

test("collector progress and cancellation are surfaced", async () => {
  const page = fixture();
  let resolveCollection;
  let cancellationCalls = 0;
  const controller = createPopupController(page.view, {
    detect: async () => ({ supported: true, product: "ChatGPT" }),
    status: async () => ({ workspace: { name: "Synthetic workspace" } }),
    capture: async () => ({ ok: true }),
    collect: () => new Promise((resolve) => (resolveCollection = resolve)),
    saveCollection: async () => ({ ok: true }),
    cancelCollection: async () => {
      cancellationCalls += 1;
      resolveCollection({ ok: true, status: "collection-cancelled" });
    },
    discardCollection: async () => ({ ok: true }),
  });

  await controller.start();
  const collection = page.collect();
  controller.progress({ uniqueMessageCount: 23 });
  assert.match(page.renders.at(-1).message, /23 unique messages observed/);
  await page.cancel();
  await collection;
  assert.equal(cancellationCalls, 1);
  assert.equal(page.renders.at(-1).kind, "ready");
});

test("oversized collection previews cannot be saved", () => {
  const state = collectionPreviewState({
    requiresConfirmation: true,
    summary: {
      total: 5000,
      roles: { user: 2500, assistant: 2500, other: 0 },
      completenessStatus: "partial",
      payloadWithinLimit: false,
    },
    diagnostic: {},
  });

  assert.equal(state.kind, "collection-preview");
  assert.equal(state.saveEnabled, false);
});

test("receiver failure preserves the collection preview for retry or cancel", async () => {
  const page = fixture();
  const summary = {
    total: 3,
    roles: { user: 2, assistant: 1, other: 0 },
    stableIdsAvailable: true,
    reachedTop: true,
    reachedBottom: true,
    connected: true,
    completenessStatus: "reachable",
    stopReason: "completed",
    payloadWithinLimit: true,
  };
  const controller = createPopupController(page.view, {
    detect: async () => ({ supported: true, product: "ChatGPT" }),
    status: async () => ({ workspace: { name: "Synthetic workspace" } }),
    capture: async () => ({ ok: true }),
    collect: async () => ({
      ok: true,
      status: "collection-ready",
      requiresConfirmation: true,
      summary,
      diagnostic: {},
    }),
    saveCollection: async () => {
      throw new Error("Receiver unavailable");
    },
    cancelCollection: async () => ({ ok: true }),
    discardCollection: async () => ({ ok: true }),
  });

  await controller.start();
  await page.collect();
  await page.save();

  assert.equal(page.renders.at(-1).kind, "collection-preview");
  assert.equal(page.renders.at(-1).saveEnabled, true);
  assert.match(page.renders.at(-1).message, /remains available to retry or cancel/);
});

"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");

const { createPopupController, resultState } = require("../lib/popup_controller.js");

function fixture() {
  const renders = [];
  let rememberHandler;
  let testHandler;
  const view = {
    render(state) {
      renders.push(state);
    },
    onRemember(handler) {
      rememberHandler = handler;
    },
    onTestConnection(handler) {
      testHandler = handler;
    },
  };
  return {
    renders,
    view,
    remember: () => rememberHandler(),
    testConnection: () => testHandler(),
  };
}

test("does not capture before explicit remember action", async () => {
  const page = fixture();
  let captureCalls = 0;
  const controller = createPopupController(page.view, {
    detect: async () => ({ supported: true, product: "ChatGPT" }),
    status: async () => ({ workspace: { name: "Synthetic workspace" } }),
    capture: async () => {
      captureCalls += 1;
      return { ok: true, status: "captured", capture: { id: "discussion-one" } };
    },
  });

  assert.equal(captureCalls, 0);
  await controller.start();
  assert.equal(captureCalls, 0);
  assert.equal(page.renders.at(-1).kind, "ready");
  await page.remember();
  assert.equal(captureCalls, 1);
  assert.equal(page.renders.at(-1).kind, "success");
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

test("maps success, idempotent duplicate, and error states", () => {
  assert.deepEqual(
    resultState({ ok: true, status: "captured", capture: { id: "discussion-new" } }),
    { kind: "success", message: "Conversation remembered.", captureId: "discussion-new" },
  );
  assert.deepEqual(
    resultState({
      ok: true,
      status: "already-remembered",
      capture: { id: "discussion-existing" },
    }),
    {
      kind: "duplicate",
      message: "Already remembered — the existing capture was reused.",
      captureId: "discussion-existing",
    },
  );
  assert.equal(resultState({ ok: false, error: "Receiver unavailable" }).kind, "error");
});

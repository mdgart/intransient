"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");

const { reconcileWindows } = require("../lib/window_reconciliation.js");

function message(stableId, role = "user", markdown = stableId) {
  return { stableId, role, markdown };
}

test("overlapping and repeated windows form one deterministic ordered chain", () => {
  const result = reconcileWindows([
    [message("m1"), message("m2", "assistant"), message("m3")],
    [message("m2", "assistant"), message("m3"), message("m4", "assistant")],
    [message("m4", "assistant"), message("m5")],
    [message("m4", "assistant"), message("m5")],
  ]);

  assert.deepEqual(result.messages.map((item) => item.stableId), ["m1", "m2", "m3", "m4", "m5"]);
  assert.equal(result.connectedComponentCount, 1);
  assert.equal(result.duplicateWindowCount, 1);
  assert.equal(result.gapStatus, "none-observed");
});

test("identical text under distinct stable IDs remains distinct with consecutive roles", () => {
  const result = reconcileWindows([
    [
      message("u1", "user", "same"),
      message("u2", "user", "same"),
      message("a1", "assistant", "answer"),
      message("a2", "assistant", "answer"),
    ],
  ]);

  assert.equal(result.messages.length, 4);
  assert.deepEqual(result.roleCounts, { user: 2, assistant: 2, other: 0 });
});

test("disconnected windows expose an observed gap", () => {
  const result = reconcileWindows([
    [message("m1"), message("m2")],
    [message("m4"), message("m5")],
  ]);

  assert.equal(result.connectedComponentCount, 2);
  assert.equal(result.gapStatus, "observed-gap");
});

test("role, content, and structural conflicts are detected", () => {
  const result = reconcileWindows([
    [message("m1"), message("m2", "assistant", "first"), message("m3")],
    [message("m1"), message("m2", "user", "changed"), message("m4")],
  ]);

  assert.deepEqual(
    new Set(result.conflicts.map((conflict) => conflict.type)),
    new Set(["role-mutation", "content-mutation", "multiple-successors"]),
  );
});

test("cycles are detected and output order remains deterministic", () => {
  const windows = [
    [message("m1"), message("m2")],
    [message("m2"), message("m1")],
  ];
  const first = reconcileWindows(windows);
  const second = reconcileWindows(windows);

  assert.equal(first.cycleDetected, true);
  assert.deepEqual(first.messages, second.messages);
});

test("missing stable IDs never trigger content-only deduplication", () => {
  const result = reconcileWindows([
    [message(null, "user", "same"), message(null, "user", "same")],
    [message(null, "user", "same")],
  ]);

  assert.equal(result.stableIdsAvailable, false);
  assert.equal(result.gapStatus, "unknown");
  assert.equal(result.messages.length, 2);
});

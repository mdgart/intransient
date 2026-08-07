"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const { reconcileWindows } = require("../lib/window_reconciliation.js");

const MEDIUM_PATTERN = path.join(
  __dirname,
  "fixtures/chatgpt-medium-window-pattern.json",
);

function message(stableId, role = "user", markdown = stableId) {
  return { stableId, role, markdown };
}

function ids(result) {
  return result.messages.map((item) => item.stableId);
}

function conflictTypes(result) {
  return new Set(result.conflicts.map((conflict) => conflict.type));
}

function legacyImmediateNeighborConflictCounts(windows) {
  const outgoing = new Map();
  const incoming = new Map();
  for (const window of windows) {
    for (const item of window) {
      outgoing.set(item.stableId, outgoing.get(item.stableId) || new Set());
      incoming.set(item.stableId, incoming.get(item.stableId) || new Set());
    }
    for (let index = 0; index + 1 < window.length; index += 1) {
      outgoing.get(window[index].stableId).add(window[index + 1].stableId);
      incoming.get(window[index + 1].stableId).add(window[index].stableId);
    }
  }
  const multipleSuccessors = Array.from(outgoing.values()).filter(
    (targets) => targets.size > 1,
  ).length;
  const multiplePredecessors = Array.from(incoming.values()).filter(
    (sources) => sources.size > 1,
  ).length;
  return {
    multiplePredecessors,
    multipleSuccessors,
    total: multiplePredecessors + multipleSuccessors,
  };
}

test("repeated identical windows and edges are observations, not conflicts", () => {
  const window = [message("m1"), message("m2", "assistant"), message("m3")];
  const result = reconcileWindows([window, window, window]);

  assert.deepEqual(ids(result), ["m1", "m2", "m3"]);
  assert.equal(result.duplicateWindowCount, 2);
  assert.equal(result.categoryCounts["repeated-edge-observation"], 4);
  assert.equal(result.conflictCount, 0);
});

test("overlapping downward windows form one deterministic ordered chain", () => {
  const result = reconcileWindows([
    [message("m1"), message("m2", "assistant"), message("m3")],
    [message("m2", "assistant"), message("m3"), message("m4", "assistant")],
    [message("m3"), message("m4", "assistant"), message("m5")],
  ]);

  assert.deepEqual(ids(result), ["m1", "m2", "m3", "m4", "m5"]);
  assert.equal(result.connectedComponentCount, 1);
  assert.equal(result.gapStatus, "none-observed");
  assert.equal(result.conflictCount, 0);
});

test("reverse observation order reconciles the same valid overlaps", () => {
  const windows = [
    [message("m1"), message("m2", "assistant"), message("m3")],
    [message("m2", "assistant"), message("m3"), message("m4", "assistant")],
    [message("m3"), message("m4", "assistant"), message("m5")],
  ];

  assert.deepEqual(ids(reconcileWindows(windows)), ids(reconcileWindows([...windows].reverse())));
});

test("thirty-message live-pattern fixture reconciles 34 windows and 12 repeats", () => {
  const fixture = JSON.parse(fs.readFileSync(MEDIUM_PATTERN, "utf8"));
  const source = Array.from({ length: fixture.messageCount }, (_, index) =>
    message(
      `message-${String(index + 1).padStart(4, "0")}`,
      index % 2 === 0 ? "user" : "assistant",
      `Synthetic turn ${index + 1}`,
    ),
  );
  const uniqueWindows = fixture.uniqueWindows.map(({ start, end, omit }) =>
    source.slice(start - 1, end).filter((_item, index) => !omit.includes(start + index)),
  );
  const windows = [
    ...uniqueWindows,
    ...fixture.duplicateWindowIndexes.map((index) => uniqueWindows[index]),
  ];

  const result = reconcileWindows(windows);

  assert.equal(windows.length, 34);
  assert.deepEqual(legacyImmediateNeighborConflictCounts(windows), {
    multiplePredecessors: 8,
    multipleSuccessors: 7,
    total: 15,
  });
  assert.equal(result.duplicateWindowCount, 12);
  assert.equal(result.messages.length, 30);
  assert.deepEqual(result.roleCounts, { user: 15, assistant: 15, other: 0 });
  assert.equal(result.connectedComponentCount, 1);
  assert.equal(result.gapStatus, "none-observed");
  assert.equal(result.cycleDetected, false);
  assert.equal(result.conflictCount, 0);
  assert.deepEqual(ids(result), ids(reconcileWindows([...windows].reverse())));
  assert.deepEqual(ids(result), source.map((item) => item.stableId));
});

test("transitive shortcut observations do not become false branches", () => {
  const result = reconcileWindows([
    [message("m1"), message("m2"), message("m3")],
    [message("m1"), message("m3")],
  ]);

  assert.deepEqual(ids(result), ["m1", "m2", "m3"]);
  assert.equal(result.conflictCount, 0);
});

test("exact duplicate semantic containers collapse safely", () => {
  const result = reconcileWindows([
    [message("m1", "assistant", "answer"), message("m1", "assistant", "answer")],
  ]);

  assert.equal(result.messages.length, 1);
  assert.equal(result.categoryCounts["duplicate-semantic-container"], 1);
  assert.equal(result.conflictCount, 0);
});

test("same stable ID with a different role remains a genuine conflict", () => {
  const result = reconcileWindows([
    [message("m1", "assistant", "answer")],
    [message("m1", "user", "answer")],
  ]);

  assert.deepEqual(
    conflictTypes(result),
    new Set(["role-mutation", "stable-id-collision-or-reuse"]),
  );
});

test("same stable ID with different normalized content remains a genuine conflict", () => {
  const equivalent = reconcileWindows([
    [message("m1", "assistant", "answer  \r\n")],
    [message("m1", "assistant", "answer\n")],
  ]);
  const changed = reconcileWindows([
    [message("m1", "assistant", "first")],
    [message("m1", "assistant", "changed")],
  ]);

  assert.equal(equivalent.conflictCount, 0);
  assert.deepEqual(
    conflictTypes(changed),
    new Set(["content-mutation", "stable-id-collision-or-reuse"]),
  );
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

test("genuine multiple-predecessor graph remains a conflict", () => {
  const result = reconcileWindows([
    [message("m1"), message("m3")],
    [message("m2"), message("m3")],
  ]);

  assert.equal(result.categoryCounts["multiple-predecessor-conflict"], 1);
  assert.equal(result.categoryCounts["branch-shaped-structure"], 1);
  assert.equal(result.conflictCount > 0, true);
});

test("genuine multiple-successor graph remains a conflict", () => {
  const result = reconcileWindows([
    [message("m1"), message("m2")],
    [message("m1"), message("m3")],
  ]);

  assert.equal(result.categoryCounts["multiple-successor-conflict"], 1);
  assert.equal(result.categoryCounts["branch-shaped-structure"], 1);
  assert.equal(result.conflictCount > 0, true);
});

test("cycles and contradictory ordering remain failures with deterministic output", () => {
  const windows = [
    [message("m1"), message("m2")],
    [message("m2"), message("m1")],
  ];
  const first = reconcileWindows(windows);
  const second = reconcileWindows(windows);

  assert.equal(first.cycleDetected, true);
  assert.equal(first.categoryCounts["contradictory-ordering"] > 0, true);
  assert.deepEqual(first.messages, second.messages);
});

test("disconnected windows expose an observed gap", () => {
  const result = reconcileWindows([
    [message("m1"), message("m2")],
    [message("m4"), message("m5")],
  ]);

  assert.equal(result.connectedComponentCount, 2);
  assert.equal(result.gapStatus, "observed-gap");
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

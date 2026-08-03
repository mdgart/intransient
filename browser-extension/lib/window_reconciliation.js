(function (root, factory) {
  const reconciliation = factory();
  root.IntransientWindowReconciliation = reconciliation;
  if (typeof module !== "undefined" && module.exports) module.exports = reconciliation;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const CATEGORY_NAMES = Object.freeze([
    "repeated-edge-observation",
    "duplicate-semantic-container",
    "multiple-predecessor-conflict",
    "multiple-successor-conflict",
    "role-mutation",
    "content-mutation",
    "stable-id-collision-or-reuse",
    "contradictory-ordering",
    "branch-shaped-structure",
    "other-structural-conflict",
  ]);

  function emptyCategoryCounts() {
    return Object.fromEntries(CATEGORY_NAMES.map((name) => [name, 0]));
  }

  function compareRecords(left, right) {
    return (
      left.firstWindow - right.firstWindow ||
      left.firstPosition - right.firstPosition ||
      left.stableId.localeCompare(right.stableId)
    );
  }

  function normalizedRole(value) {
    return value === "user" || value === "assistant" ? value : "other";
  }

  function normalizedMarkdown(value) {
    return String(value || "")
      .replace(/\r\n?/g, "\n")
      .replace(/[ \t]+$/gm, "")
      .trim();
  }

  function normalizedMessage(message) {
    return {
      stableId: message.stableId || null,
      role: normalizedRole(message.role),
      markdown: normalizedMarkdown(message.markdown),
    };
  }

  function roleCounts(messages) {
    return messages.reduce(
      (counts, message) => {
        counts[normalizedRole(message.role)] += 1;
        return counts;
      },
      { user: 0, assistant: 0, other: 0 },
    );
  }

  function components(records, outgoing, incoming) {
    const unseen = new Set(records.keys());
    let count = 0;
    while (unseen.size > 0) {
      count += 1;
      const queue = [unseen.values().next().value];
      while (queue.length > 0) {
        const current = queue.pop();
        if (!unseen.delete(current)) continue;
        const adjacent = new Set([...(outgoing.get(current) || []), ...(incoming.get(current) || [])]);
        for (const item of adjacent) if (unseen.has(item)) queue.push(item);
      }
    }
    return count;
  }

  function pathExists(outgoing, start, target, skippedEdge) {
    const seen = new Set();
    const stack = [start];
    while (stack.length > 0) {
      const current = stack.pop();
      if (!seen.add(current)) continue;
      for (const next of outgoing.get(current) || []) {
        if (current === skippedEdge[0] && next === skippedEdge[1]) continue;
        if (next === target) return true;
        if (!seen.has(next)) stack.push(next);
      }
    }
    return false;
  }

  function reducedEdges(records, outgoing) {
    const reducedOutgoing = new Map(
      Array.from(records.keys(), (stableId) => [stableId, new Set(outgoing.get(stableId) || [])]),
    );
    for (const [before, targets] of outgoing) {
      for (const after of targets) {
        if (pathExists(outgoing, before, after, [before, after])) {
          reducedOutgoing.get(before).delete(after);
        }
      }
    }
    const reducedIncoming = new Map(
      Array.from(records.keys(), (stableId) => [stableId, new Set()]),
    );
    for (const [before, targets] of reducedOutgoing) {
      for (const after of targets) reducedIncoming.get(after).add(before);
    }
    return { outgoing: reducedOutgoing, incoming: reducedIncoming };
  }

  function reconcileWindows(windows) {
    const records = new Map();
    const outgoing = new Map();
    const incoming = new Map();
    const conflicts = [];
    const conflictKeys = new Set();
    const categoryCounts = emptyCategoryCounts();
    const windowSignatures = new Set();
    let duplicateWindowCount = 0;
    let stableIdsAvailable = true;

    function observeCategory(type) {
      categoryCounts[type] += 1;
    }

    function addConflict(type, identity) {
      const key = `${type}:${identity}`;
      if (conflictKeys.has(key)) return;
      conflictKeys.add(key);
      categoryCounts[type] += 1;
      conflicts.push({ type });
    }

    windows.forEach((windowMessages, windowIndex) => {
      const normalizedWindow = [];
      const seenInWindow = new Map();
      windowMessages.forEach((rawMessage, rawPosition) => {
        const message = normalizedMessage(rawMessage);
        if (!message.stableId) {
          stableIdsAvailable = false;
          normalizedWindow.push(message);
          return;
        }
        const previousInWindow = seenInWindow.get(message.stableId);
        if (previousInWindow) {
          const sameRole = previousInWindow.message.role === message.role;
          const sameContent = previousInWindow.message.markdown === message.markdown;
          if (sameRole && sameContent) {
            observeCategory("duplicate-semantic-container");
            if (rawPosition !== previousInWindow.lastRawPosition + 1) {
              addConflict("stable-id-collision-or-reuse", message.stableId);
            }
          } else {
            if (!sameRole) addConflict("role-mutation", message.stableId);
            if (!sameContent) addConflict("content-mutation", message.stableId);
            addConflict("stable-id-collision-or-reuse", message.stableId);
          }
          previousInWindow.lastRawPosition = rawPosition;
          return;
        }
        seenInWindow.set(message.stableId, {
          message,
          lastRawPosition: rawPosition,
        });
        normalizedWindow.push(message);
      });

      const stableIds = [];
      normalizedWindow.forEach((message, position) => {
        if (!message.stableId) return;
        const stableId = message.stableId;
        stableIds.push(stableId);
        const existing = records.get(stableId);
        if (existing) {
          existing.lastWindow = windowIndex;
          existing.lastPosition = position;
          if (existing.role !== message.role) {
            addConflict("role-mutation", stableId);
            addConflict("stable-id-collision-or-reuse", stableId);
          }
          if (existing.markdown !== message.markdown) {
            addConflict("content-mutation", stableId);
            addConflict("stable-id-collision-or-reuse", stableId);
          }
        } else {
          records.set(stableId, {
            stableId,
            role: message.role,
            markdown: message.markdown,
            firstWindow: windowIndex,
            firstPosition: position,
            lastWindow: windowIndex,
            lastPosition: position,
          });
          outgoing.set(stableId, new Set());
          incoming.set(stableId, new Set());
        }
      });
      if (stableIds.length !== normalizedWindow.length) return;
      const signature = JSON.stringify(stableIds);
      if (windowSignatures.has(signature)) duplicateWindowCount += 1;
      else windowSignatures.add(signature);
      for (let index = 0; index + 1 < stableIds.length; index += 1) {
        const before = stableIds[index];
        const after = stableIds[index + 1];
        if (outgoing.get(after)?.has(before)) {
          addConflict("contradictory-ordering", [before, after].sort().join("\u0000"));
        }
        if (outgoing.get(before).has(after)) observeCategory("repeated-edge-observation");
        else {
          outgoing.get(before).add(after);
          incoming.get(after).add(before);
        }
      }
    });

    if (!stableIdsAvailable) {
      const messages = (windows[0] || []).map(normalizedMessage).map(({ role, markdown }) => ({
        role,
        markdown,
      }));
      return {
        messages,
        stableIdsAvailable: false,
        duplicateWindowCount,
        connectedComponentCount: null,
        conflictCount: conflicts.length,
        conflicts,
        categoryCounts,
        cycleDetected: false,
        gapStatus: "unknown",
        roleCounts: roleCounts(messages),
      };
    }

    const componentCount = records.size === 0 ? 0 : components(records, outgoing, incoming);
    const indegrees = new Map(
      Array.from(records.keys(), (stableId) => [stableId, incoming.get(stableId).size]),
    );
    const ready = Array.from(records.values())
      .filter((record) => indegrees.get(record.stableId) === 0)
      .sort(compareRecords);
    const ordered = [];
    while (ready.length > 0) {
      const record = ready.shift();
      ordered.push(record);
      for (const target of outgoing.get(record.stableId)) {
        indegrees.set(target, indegrees.get(target) - 1);
        if (indegrees.get(target) === 0) {
          ready.push(records.get(target));
          ready.sort(compareRecords);
        }
      }
    }
    const cycleDetected = ordered.length !== records.size;
    if (cycleDetected) {
      addConflict("contradictory-ordering", "cycle");
      for (const record of Array.from(records.values()).sort(compareRecords)) {
        if (!ordered.includes(record)) ordered.push(record);
      }
    }

    if (!cycleDetected) {
      const reduced = reducedEdges(records, outgoing);
      for (const [stableId, targets] of reduced.outgoing) {
        if (targets.size > 1) {
          addConflict("multiple-successor-conflict", stableId);
          addConflict("branch-shaped-structure", `successor:${stableId}`);
        }
      }
      for (const [stableId, sources] of reduced.incoming) {
        if (sources.size > 1) {
          addConflict("multiple-predecessor-conflict", stableId);
          addConflict("branch-shaped-structure", `predecessor:${stableId}`);
        }
      }
    }

    const messages = ordered.map(({ stableId, role, markdown }) => ({ stableId, role, markdown }));
    return {
      messages,
      stableIdsAvailable: true,
      duplicateWindowCount,
      connectedComponentCount: componentCount,
      conflictCount: conflicts.length,
      conflicts,
      categoryCounts,
      cycleDetected,
      gapStatus: componentCount > 1 ? "observed-gap" : "none-observed",
      roleCounts: roleCounts(messages),
    };
  }

  return { CATEGORY_NAMES, reconcileWindows, roleCounts };
});

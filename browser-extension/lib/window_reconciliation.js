(function (root, factory) {
  const reconciliation = factory();
  root.IntransientWindowReconciliation = reconciliation;
  if (typeof module !== "undefined" && module.exports) module.exports = reconciliation;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function compareRecords(left, right) {
    return (
      left.firstWindow - right.firstWindow ||
      left.firstPosition - right.firstPosition ||
      left.stableId.localeCompare(right.stableId)
    );
  }

  function roleCounts(messages) {
    return messages.reduce(
      (counts, message) => {
        const role = message.role === "user" || message.role === "assistant" ? message.role : "other";
        counts[role] += 1;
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

  function reconcileWindows(windows) {
    const records = new Map();
    const outgoing = new Map();
    const incoming = new Map();
    const conflicts = [];
    const conflictKeys = new Set();
    const windowSignatures = new Set();
    let duplicateWindowCount = 0;
    let stableIdsAvailable = true;

    function addConflict(type, stableId) {
      const key = `${type}:${stableId}`;
      if (conflictKeys.has(key)) return;
      conflictKeys.add(key);
      conflicts.push({ type });
    }

    windows.forEach((windowMessages, windowIndex) => {
      const stableIds = [];
      windowMessages.forEach((message, position) => {
        if (!message.stableId) {
          stableIdsAvailable = false;
          return;
        }
        const stableId = message.stableId;
        stableIds.push(stableId);
        const existing = records.get(stableId);
        if (existing) {
          existing.lastWindow = windowIndex;
          existing.lastPosition = position;
          if (existing.role !== message.role) addConflict("role-mutation", stableId);
          if (existing.markdown !== message.markdown) addConflict("content-mutation", stableId);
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
      if (stableIds.length !== windowMessages.length) return;
      const signature = JSON.stringify(stableIds);
      if (windowSignatures.has(signature)) duplicateWindowCount += 1;
      else windowSignatures.add(signature);
      for (let index = 0; index + 1 < stableIds.length; index += 1) {
        const before = stableIds[index];
        const after = stableIds[index + 1];
        outgoing.get(before).add(after);
        incoming.get(after).add(before);
      }
    });

    if (!stableIdsAvailable) {
      const messages = (windows[0] || []).map(({ role, markdown }) => ({ role, markdown }));
      return {
        messages,
        stableIdsAvailable: false,
        duplicateWindowCount,
        connectedComponentCount: null,
        conflictCount: conflicts.length,
        conflicts,
        cycleDetected: false,
        gapStatus: "unknown",
        roleCounts: roleCounts(messages),
      };
    }

    for (const [stableId, targets] of outgoing) {
      if (targets.size > 1) addConflict("multiple-successors", stableId);
    }
    for (const [stableId, sources] of incoming) {
      if (sources.size > 1) addConflict("multiple-predecessors", stableId);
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
      for (const record of Array.from(records.values()).sort(compareRecords)) {
        if (!ordered.includes(record)) ordered.push(record);
      }
      conflicts.push({ type: "cycle" });
    }
    const messages = ordered.map(({ stableId, role, markdown }) => ({ stableId, role, markdown }));
    return {
      messages,
      stableIdsAvailable: true,
      duplicateWindowCount,
      connectedComponentCount: componentCount,
      conflictCount: conflicts.length,
      conflicts,
      cycleDetected,
      gapStatus: componentCount > 1 ? "observed-gap" : "none-observed",
      roleCounts: roleCounts(messages),
    };
  }

  return { reconcileWindows, roleCounts };
});

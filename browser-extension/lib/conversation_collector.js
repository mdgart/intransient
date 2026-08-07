(function (root, factory) {
  const reconciliation =
    typeof module !== "undefined" && module.exports
      ? require("./window_reconciliation.js")
      : root.IntransientWindowReconciliation;
  const collector = factory(reconciliation);
  root.IntransientConversationCollector = collector;
  if (typeof module !== "undefined" && module.exports) module.exports = collector;
})(typeof globalThis !== "undefined" ? globalThis : this, function (reconciliation) {
  "use strict";

  const DEFAULT_LIMITS = Object.freeze({
    maxDurationMs: 30000,
    maxIterations: 120,
    maxNoProgress: 4,
    renderWaitMs: 250,
    restorationSettleMs: 100,
    restorationTolerancePx: 32,
    payloadLimitBytes: 2 * 1024 * 1024,
    previewLimitBytes: 64 * 1024,
  });
  const DOM_STRUCTURE_CATEGORY_NAMES = Object.freeze([
    "semantic-containers-observed",
    "dom-message-owners-observed",
    "stable-message-owners-observed",
    "duplicate-owner-candidates-observed",
    "distinct-dom-owners-sharing-stable-id",
    "nested-semantic-containers-observed",
    "nested-semantic-subtrees-ignored",
    "hidden-semantic-containers-ignored",
    "accessibility-semantic-containers-ignored",
    "inactive-branch-semantic-containers-ignored",
    "duplicate-semantic-representations-collapsed",
    "same-dom-owner-representations-collapsed",
    "same-stable-id-owner-records-collapsed",
    "content-root-candidates-observed",
    "nested-content-roots-observed",
    "ancestor-content-shells-observed",
    "unselected-content-branches-ignored",
    "hidden-content-roots-ignored",
    "accessibility-content-roots-ignored",
    "inactive-branch-content-roots-ignored",
    "non-active-content-roots-ignored",
    "hidden-descendant-subtrees-ignored",
    "accessibility-descendant-subtrees-ignored",
    "inactive-branch-descendant-subtrees-ignored",
    "lower-priority-content-roots-ignored",
    "duplicate-content-roots-collapsed",
    "selected-content-roots-observed",
    "multiple-visible-content-roots-observed",
    "resolved-content-root-selections",
    "unresolved-visible-content-root-conflicts",
    "ambiguous-stable-message-owners",
    "stable-owner-role-conflicts",
    "stable-owner-content-conflicts",
    "writing-block-presentation-subtrees-ignored",
  ]);
  const DOM_FATAL_CONFLICT_CATEGORY_NAMES = Object.freeze([
    "unresolved-visible-content-root-conflicts",
    "ambiguous-stable-message-owners",
    "stable-owner-role-conflicts",
    "stable-owner-content-conflicts",
  ]);
  const SEQUENCE_INVARIANT_CATEGORY_NAMES = Object.freeze([
    "duplicate-stable-message",
    "message-count-mismatch",
    "role-count-mismatch",
    "serializer-message-count-mismatch",
    "serializer-wrapper-count-mismatch",
    "serializer-body-count-mismatch",
    "serializer-order-mismatch",
    "serializer-source-array-mismatch",
    "serializer-role-mismatch",
    "serializer-ordinal-mismatch",
    "serializer-duplicate-index",
    "serializer-omitted-index",
    "serializer-outside-finalized-array",
    "preview-save-mismatch",
  ]);
  let activeState = null;
  let pendingCapture = null;

  function signature(snapshot) {
    return JSON.stringify(
      snapshot.messages.map((message) => [message.stableId, message.role, message.markdown]),
    );
  }

  function roleCounts(value) {
    return {
      user: Number(value?.user || 0),
      assistant: Number(value?.assistant || 0),
      other: Number(value?.other || 0),
    };
  }

  function classifyDomStructureCategories(categoryCounts = {}) {
    const conflictCategoryCounts = Object.fromEntries(
      DOM_FATAL_CONFLICT_CATEGORY_NAMES.map((category) => {
        const observed = Number(categoryCounts?.[category] || 0);
        return [category, Number.isFinite(observed) ? Math.max(0, observed) : 0];
      }),
    );
    const conflictCount = Object.values(conflictCategoryCounts).reduce(
      (total, count) => total + count,
      0,
    );
    return Object.freeze({
      conflictCount,
      conflictCategoryCounts: Object.freeze(conflictCategoryCounts),
      hasFatalConflict: conflictCount > 0,
    });
  }

  function emptySequenceDiagnostics() {
    return {
      valid: true,
      uniqueReconciledIdCount: 0,
      finalMessageArrayCount: 0,
      declaredMessageCount: 0,
      computedRoleCounts: roleCounts(),
      serializerMessageCount: 0,
      serializerWrapperEventCount: 0,
      serializerBodyEventCount: 0,
      serializerRoleEventCounts: roleCounts(),
      serializerOrdinalMismatchCount: 0,
      serializerDuplicateIndexCount: 0,
      serializerOmittedIndexCount: 0,
      serializerOutsideFinalizedArrayCount: 0,
      previewSaveEqual: true,
      duplicateFinalIdCount: 0,
      invariantFailureCategoryCounts: Object.fromEntries(
        SEQUENCE_INVARIANT_CATEGORY_NAMES.map((name) => [name, 0]),
      ),
    };
  }

  function sequenceDiagnostics(value) {
    const safe = emptySequenceDiagnostics();
    if (!value) return safe;
    safe.valid = value?.valid === true;
    for (const field of [
      "uniqueReconciledIdCount",
      "finalMessageArrayCount",
      "declaredMessageCount",
      "serializerMessageCount",
      "serializerWrapperEventCount",
      "serializerBodyEventCount",
      "serializerOrdinalMismatchCount",
      "serializerDuplicateIndexCount",
      "serializerOmittedIndexCount",
      "serializerOutsideFinalizedArrayCount",
      "duplicateFinalIdCount",
    ]) {
      safe[field] = Math.max(0, Number(value?.[field] || 0));
    }
    safe.computedRoleCounts = roleCounts(value?.computedRoleCounts);
    safe.serializerRoleEventCounts = roleCounts(value?.serializerRoleEventCounts);
    safe.previewSaveEqual = value?.previewSaveEqual === true;
    for (const category of SEQUENCE_INVARIANT_CATEGORY_NAMES) {
      safe.invariantFailureCategoryCounts[category] = Math.max(
        0,
        Number(value?.invariantFailureCategoryCounts?.[category] || 0),
      );
    }
    return safe;
  }

  function sequenceFailureBasis(value) {
    const counts = value.invariantFailureCategoryCounts;
    for (const category of [
      "duplicate-stable-message",
      "role-count-mismatch",
      "message-count-mismatch",
      "serializer-message-count-mismatch",
      "serializer-duplicate-index",
      "serializer-omitted-index",
      "serializer-outside-finalized-array",
      "serializer-wrapper-count-mismatch",
      "serializer-body-count-mismatch",
      "serializer-order-mismatch",
      "serializer-source-array-mismatch",
      "serializer-role-mismatch",
      "serializer-ordinal-mismatch",
      "preview-save-mismatch",
    ]) {
      if (counts[category] > 0) return category;
    }
    return "serializer-message-count-mismatch";
  }

  function coverage(stopReason, reconciliationResult, reachedTop, reachedBottom) {
    const reliable =
      stopReason === "completed" &&
      reconciliationResult.stableIdsAvailable &&
      reachedTop &&
      reachedBottom &&
      reconciliationResult.connectedComponentCount === 1 &&
      reconciliationResult.conflictCount === 0 &&
      !reconciliationResult.cycleDetected;
    if (reliable) {
      return {
        captureScope: "reachable-active-branch",
        completenessStatus: "reachable",
        collectionMethod: "dom-scroll-reconciliation",
        completenessBasis: "stable-id-connected-boundaries",
      };
    }
    const unknownReasons = new Set([
      "missing-stable-message-ids",
      "scroll-container-unavailable",
      "streaming-response",
      "no-messages",
    ]);
    return {
      captureScope: "reachable-active-branch",
      completenessStatus: unknownReasons.has(stopReason) ? "unknown" : "partial",
      collectionMethod: "dom-scroll-reconciliation",
      completenessBasis: stopReason,
    };
  }

  function applySequenceValidation(result, value) {
    const safe = sequenceDiagnostics(value);
    result.sequenceDiagnostics = safe;
    if (!safe.valid && result.stopReason === "completed") {
      result.stopReason = sequenceFailureBasis(safe);
    }
    result.coverage = coverage(
      result.stopReason,
      result.reconciliation,
      result.reachedTop,
      result.reachedBottom,
    );
    return result;
  }

  function diagnostic(result, adapterVersion, limits) {
    const sequence = sequenceDiagnostics(result.sequenceDiagnostics);
    return {
      extensionVersion: "0.2.0",
      adapterVersion,
      windowsObserved: result.windowsObserved,
      uniqueMessageCount: result.reconciliation.messages.length,
      roleCounts: result.reconciliation.roleCounts,
      stableIdsAvailable: result.reconciliation.stableIdsAvailable,
      duplicateWindowCount: result.reconciliation.duplicateWindowCount,
      reachedTop: result.reachedTop,
      reachedBottom: result.reachedBottom,
      connectedComponentCount: result.reconciliation.connectedComponentCount,
      conflictCount: result.reconciliation.conflictCount,
      reconciliationCategoryCounts: { ...result.reconciliation.categoryCounts },
      domStructureConflictCount: result.domStructureConflictCount,
      domStructureConflictCategoryCounts: {
        ...result.domStructureConflictCategoryCounts,
      },
      domStructureCategoryCounts: { ...result.domStructureCategoryCounts },
      sequenceInvariantValid: sequence.valid,
      uniqueReconciledIdCount: sequence.uniqueReconciledIdCount,
      finalMessageArrayCount: sequence.finalMessageArrayCount,
      declaredMessageCount: sequence.declaredMessageCount,
      finalizedRoleCounts: { ...sequence.computedRoleCounts },
      serializerMessageCount: sequence.serializerMessageCount,
      serializerWrapperEventCount: sequence.serializerWrapperEventCount,
      serializerBodyEventCount: sequence.serializerBodyEventCount,
      serializerRoleEventCounts: { ...sequence.serializerRoleEventCounts },
      serializerOrdinalMismatchCount: sequence.serializerOrdinalMismatchCount,
      serializerDuplicateIndexCount: sequence.serializerDuplicateIndexCount,
      serializerOmittedIndexCount: sequence.serializerOmittedIndexCount,
      serializerOutsideFinalizedArrayCount:
        sequence.serializerOutsideFinalizedArrayCount,
      previewSaveEqual: sequence.previewSaveEqual,
      duplicateFinalIdCount: sequence.duplicateFinalIdCount,
      sequenceInvariantCategoryCounts: {
        ...sequence.invariantFailureCategoryCounts,
      },
      cycleDetected: result.reconciliation.cycleDetected,
      gapStatus: result.reconciliation.gapStatus,
      stopReason: result.stopReason,
      elapsedMs: result.elapsedMs,
      scrollRestored: result.scrollRestored,
      scrollRestorationStatus: result.scrollRestorationStatus,
      scrollRestorationWarning: restorationWarning(
        result.scrollRestored,
        result.scrollRestorationStatus,
      ),
      limits: { ...limits },
    };
  }

  function restorationState(environment) {
    if (typeof environment.restorationState === "function") return environment.restorationState();
    return {
      anchorKey: null,
      anchorOffset: null,
      atTop: environment.atTop(),
      atBottom: environment.atBottom(),
      scrollTop: environment.position(),
    };
  }

  function restorationStatus(before, after, tolerance) {
    if (before.atBottom) {
      return after.atBottom ? "current-bottom" : "not-at-current-bottom";
    }
    if (before.atTop) {
      return after.atTop ? "top-boundary" : "different-boundary";
    }
    if (after.atTop || after.atBottom) {
      return "different-boundary";
    }
    if (before.anchorKey && after.anchorKey) {
      if (before.anchorKey !== after.anchorKey) return "different-visible-message";
      const drift = Math.abs(Number(before.anchorOffset || 0) - Number(after.anchorOffset || 0));
      return drift <= tolerance ? "same-visible-message" : "visible-message-offset-changed";
    }
    const drift = Math.abs(Number(before.scrollTop || 0) - Number(after.scrollTop || 0));
    return drift === 0 ? "exact-scroll-position" : drift <= tolerance ? "pixel-tolerance" : "pixel-drift";
  }

  function restorationSucceeded(status) {
    return new Set([
      "current-bottom",
      "top-boundary",
      "same-visible-message",
      "exact-scroll-position",
      "pixel-tolerance",
    ]).has(status);
  }

  function restorationWarning(restored, status) {
    if (restored) return null;
    return `Reading position was not restored (${status}); this is a non-fatal operational warning separate from capture completeness.`;
  }

  function boundedTranscriptPreview(transcript, limitBytes) {
    const encoder = new TextEncoder();
    const totalBytes = encoder.encode(transcript).byteLength;
    if (totalBytes <= limitBytes) {
      return { text: transcript, truncated: false, displayedBytes: totalBytes, totalBytes };
    }
    let low = 0;
    let high = transcript.length;
    while (low < high) {
      const middle = Math.ceil((low + high) / 2);
      if (encoder.encode(transcript.slice(0, middle)).byteLength <= limitBytes) low = middle;
      else high = middle - 1;
    }
    const text = transcript.slice(0, low);
    return {
      text,
      truncated: true,
      displayedBytes: encoder.encode(text).byteLength,
      totalBytes,
    };
  }

  async function collectReachable(environment, requestedLimits = {}, onProgress = () => {}) {
    const limits = { ...DEFAULT_LIMITS, ...requestedLimits };
    const startedAt = environment.now();
    const originalPosition = environment.position();
    const originalRestorationState = restorationState(environment);
    const windows = [];
    const domStructureCategoryCounts = Object.fromEntries(
      DOM_STRUCTURE_CATEGORY_NAMES.map((name) => [name, 0]),
    );
    let iterations = 0;
    let noProgress = 0;
    let reachedTop = false;
    let reachedBottom = false;
    let stopReason = null;
    let lastSignature = null;
    let lastPosition = originalPosition;
    const initialAtBottom = environment.atBottom();
    let initialTail = null;

    function stopped() {
      if (environment.cancelled()) return "cancelled";
      if (!environment.attached()) return "scroll-container-detached";
      if (environment.now() - startedAt >= limits.maxDurationMs) return "timeout";
      if (iterations >= limits.maxIterations) return "maximum-iterations";
      return null;
    }

    function observe() {
      const snapshot = environment.snapshot();
      if (snapshot.streaming) {
        stopReason = "streaming-response";
        return null;
      }
      if (snapshot.messages.length === 0) {
        stopReason = "no-messages";
        return null;
      }
      windows.push(snapshot.messages);
      for (const category of DOM_STRUCTURE_CATEGORY_NAMES) {
        domStructureCategoryCounts[category] += Number(
          snapshot.structureDiagnostics?.categoryCounts?.[category] || 0,
        );
      }
      iterations += 1;
      if (initialTail === null && initialAtBottom) {
        initialTail = snapshot.messages.at(-1)?.stableId || null;
      }
      const current = signature(snapshot);
      const position = environment.position();
      if (current === lastSignature && position === lastPosition) noProgress += 1;
      else noProgress = 0;
      lastSignature = current;
      lastPosition = position;
      const partial = reconciliation.reconcileWindows(windows);
      onProgress({
        uniqueMessageCount: partial.messages.length,
        windowsObserved: windows.length,
      });
      if (!partial.stableIdsAvailable) stopReason = "missing-stable-message-ids";
      if (noProgress >= limits.maxNoProgress) stopReason = "no-progress";
      return snapshot;
    }

    async function walk(direction) {
      while (!stopReason) {
        const limitReason = stopped();
        if (limitReason) {
          stopReason = limitReason;
          break;
        }
        const snapshot = observe();
        if (!snapshot || stopReason) break;
        if (direction < 0 && environment.atTop()) {
          reachedTop = true;
          break;
        }
        if (direction > 0 && environment.atBottom()) {
          reachedBottom = true;
          break;
        }
        environment.scroll(direction);
        await environment.wait(limits.renderWaitMs);
      }
    }

    let scrollRestored = false;
    let scrollRestorationStatus = "not-attempted";
    try {
      await walk(-1);
      if (!stopReason) await walk(1);
      if (!stopReason && reachedBottom) {
        const before = lastSignature;
        await environment.wait(limits.renderWaitMs);
        const settled = observe();
        if (settled && before !== lastSignature) stopReason = "conversation-changed";
        const finalTail = settled?.messages.at(-1)?.stableId || null;
        if (initialAtBottom && initialTail && finalTail && initialTail !== finalTail) {
          stopReason = "conversation-changed";
        }
      }
      if (!stopReason) stopReason = "completed";
    } catch (_error) {
      stopReason = "collector-error";
    } finally {
      try {
        await environment.restore(
          originalPosition,
          originalRestorationState,
          limits.restorationSettleMs,
        );
        if (limits.restorationSettleMs > 0) await environment.wait(limits.restorationSettleMs);
        scrollRestorationStatus = restorationStatus(
          originalRestorationState,
          restorationState(environment),
          limits.restorationTolerancePx,
        );
        scrollRestored = restorationSucceeded(scrollRestorationStatus);
      } catch (_error) {
        scrollRestored = false;
        scrollRestorationStatus = "restoration-error";
      }
    }
    const reconciled = reconciliation.reconcileWindows(windows);
    const domStructureConflicts = classifyDomStructureCategories(
      domStructureCategoryCounts,
    );
    if (stopReason === "completed" && reconciled.cycleDetected) stopReason = "cycle-detected";
    else if (stopReason === "completed" && reconciled.conflictCount > 0) {
      stopReason = "structural-conflict";
    } else if (stopReason === "completed" && domStructureConflicts.hasFatalConflict) {
      stopReason = "dom-structure-conflict";
    } else if (stopReason === "completed" && reconciled.connectedComponentCount > 1) {
      stopReason = "observed-gap";
    }
    return {
      windowsObserved: windows.length,
      reachedTop,
      reachedBottom,
      stopReason,
      elapsedMs: Math.max(0, environment.now() - startedAt),
      scrollRestored,
      scrollRestorationStatus,
      domStructureConflictCount: domStructureConflicts.conflictCount,
      domStructureConflictCategoryCounts:
        domStructureConflicts.conflictCategoryCounts,
      domStructureCategoryCounts,
      reconciliation: reconciled,
      coverage: coverage(stopReason, reconciled, reachedTop, reachedBottom),
      limits,
    };
  }

  function browserEnvironment(documentValue, adapter, state) {
    const container = adapter.findScrollContainer(documentValue);
    if (!container) return null;
    function clampScrollTop(value) {
      const maximum = Math.max(
        0,
        Number(container.scrollHeight || 0) - Number(container.clientHeight || 0),
      );
      return Math.max(0, Math.min(maximum, Number(value || 0)));
    }
    function stableAnchor(anchorKey) {
      if (!anchorKey) return null;
      const containerRect = container.getBoundingClientRect?.();
      const containerTop = Number(containerRect?.top || 0);
      const containerBottom = Number(
        containerRect?.bottom || containerTop + Number(container.clientHeight || 0),
      );
      return (
        Array.from(documentValue.querySelectorAll("[data-message-author-role]"))
          .map((message) => ({
            message,
            anchorKey: adapter.stableMessageId(message),
            rect: message.getBoundingClientRect?.(),
          }))
          .filter((candidate) => candidate.anchorKey === anchorKey && candidate.rect)
          .filter(
            (candidate) =>
              candidate.rect.bottom > containerTop && candidate.rect.top < containerBottom,
          )
          .sort(
            (left, right) =>
              Math.abs(left.rect.top - containerTop) -
              Math.abs(right.rect.top - containerTop),
          )[0]?.message || null
      );
    }
    function restorationStateValue() {
      const scrollTop = Number(container.scrollTop || 0);
      const atTop = scrollTop <= 1;
      const atBottom =
        scrollTop + Number(container.clientHeight || 0) >= Number(container.scrollHeight || 0) - 1;
      const containerTop = Number(container.getBoundingClientRect?.().top || 0);
      const candidates = Array.from(documentValue.querySelectorAll("[data-message-author-role]"))
        .map((message) => ({
          anchorKey: adapter.stableMessageId(message),
          rect: message.getBoundingClientRect?.(),
        }))
        .filter((candidate) => candidate.anchorKey && candidate.rect)
        .filter((candidate) => candidate.rect.bottom > containerTop)
        .sort((left, right) => Math.abs(left.rect.top - containerTop) - Math.abs(right.rect.top - containerTop));
      const anchor = candidates[0] || null;
      return {
        anchorKey: anchor?.anchorKey || null,
        anchorOffset: anchor ? anchor.rect.top - containerTop : null,
        atTop,
        atBottom,
        scrollTop,
      };
    }
    return {
      attached: () => container.isConnected !== false,
      atTop: () => Number(container.scrollTop || 0) <= 1,
      atBottom: () =>
        Number(container.scrollTop || 0) + Number(container.clientHeight || 0) >=
        Number(container.scrollHeight || 0) - 1,
      cancelled: () => state.cancelled,
      now: () => Date.now(),
      position: () => Number(container.scrollTop || 0),
      restorationState: restorationStateValue,
      restore: async (position, originalState = {}, settleMs = 0) => {
        if (originalState.atBottom) {
          container.scrollTop = clampScrollTop(container.scrollHeight);
          return;
        }
        if (originalState.atTop) {
          container.scrollTop = 0;
          return;
        }

        // The original pixel position is both the virtualization bootstrap and
        // the fallback when the stable anchor is no longer rendered.
        container.scrollTop = clampScrollTop(position);
        if (!originalState.anchorKey) return;
        if (settleMs > 0) await new Promise((resolve) => setTimeout(resolve, settleMs));

        const anchor = stableAnchor(originalState.anchorKey);
        const rect = anchor?.getBoundingClientRect?.();
        if (!rect) return;
        const containerTop = Number(container.getBoundingClientRect?.().top || 0);
        const currentOffset = Number(rect.top || 0) - containerTop;
        const desiredOffset = Number(originalState.anchorOffset || 0);
        container.scrollTop = clampScrollTop(
          Number(container.scrollTop || 0) + currentOffset - desiredOffset,
        );
      },
      scroll: (direction) => {
        const step = Math.max(100, Number(container.clientHeight || 500) * 0.8);
        const maximum = Math.max(0, Number(container.scrollHeight || 0) - Number(container.clientHeight || 0));
        container.scrollTop = Math.max(0, Math.min(maximum, Number(container.scrollTop || 0) + direction * step));
      },
      snapshot: () => adapter.extractMessageWindow(documentValue),
      wait: (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds)),
    };
  }

  function publicResult(result, adapterVersion, transcriptBytes, transcript = null) {
    const details = diagnostic(result, adapterVersion, result.limits);
    return {
      ok: true,
      status: result.stopReason === "cancelled" ? "collection-cancelled" : "collection-ready",
      summary: {
        total: result.reconciliation.messages.length,
        roles: result.reconciliation.roleCounts,
        stableIdsAvailable: result.reconciliation.stableIdsAvailable,
        reachedTop: result.reachedTop,
        reachedBottom: result.reachedBottom,
        connected: result.reconciliation.connectedComponentCount === 1,
        conflicts: result.reconciliation.conflictCount + result.domStructureConflictCount,
        gaps: result.reconciliation.gapStatus,
        completenessStatus: result.coverage.completenessStatus,
        stopReason: result.stopReason,
        scrollRestored: result.scrollRestored,
        scrollRestorationStatus: result.scrollRestorationStatus,
        scrollRestorationWarning: restorationWarning(
          result.scrollRestored,
          result.scrollRestorationStatus,
        ),
        payloadWithinLimit: transcriptBytes < result.limits.payloadLimitBytes,
      },
      diagnostic: details,
      transcriptPreview: transcript
        ? boundedTranscriptPreview(transcript, result.limits.previewLimitBytes)
        : null,
      requiresConfirmation: result.stopReason !== "cancelled",
    };
  }

  async function start(documentValue, urlValue, options = {}, onProgress = () => {}) {
    if (activeState) throw new Error("A collection is already running in this tab.");
    const adapter = globalThis.IntransientChatGPTAdapter;
    if (!adapter?.detect(documentValue, urlValue)) {
      throw new Error("This is not a supported ChatGPT conversation page.");
    }
    const state = { cancelled: false };
    activeState = state;
    pendingCapture = null;
    const environment = browserEnvironment(documentValue, adapter, state);
    if (!environment) {
      activeState = null;
      const empty = {
        windowsObserved: 0,
        reachedTop: false,
        reachedBottom: false,
        stopReason: "scroll-container-unavailable",
        elapsedMs: 0,
        scrollRestored: true,
        scrollRestorationStatus: "not-needed",
        domStructureConflictCount: 0,
        domStructureConflictCategoryCounts:
          classifyDomStructureCategories().conflictCategoryCounts,
        domStructureCategoryCounts: Object.fromEntries(
          DOM_STRUCTURE_CATEGORY_NAMES.map((name) => [name, 0]),
        ),
        sequenceDiagnostics: emptySequenceDiagnostics(),
        reconciliation: reconciliation.reconcileWindows([]),
        coverage: {
          captureScope: "reachable-active-branch",
          completenessStatus: "unknown",
          collectionMethod: "dom-scroll-reconciliation",
          completenessBasis: "scroll-container-unavailable",
        },
        limits: { ...DEFAULT_LIMITS, ...options },
      };
      return publicResult(empty, adapter.ADAPTER_VERSION, 0);
    }
    try {
      const result = await collectReachable(environment, options, onProgress);
      if (result.stopReason !== "cancelled" && result.reconciliation.messages.length > 0) {
        const finalized = adapter.finalizeMessageSequence(
          adapter.title(documentValue),
          result.reconciliation.messages,
          {
            messageCount: result.reconciliation.messages.length,
            roleCounts: result.reconciliation.roleCounts,
          },
        );
        const sequenceDiagnostics = adapter.validateFinalizedSequence(
          finalized.messages,
          finalized.renderManifest,
          {
            messageCount: result.reconciliation.messages.length,
            roleCounts: result.reconciliation.roleCounts,
          },
          {
            previewTranscript: finalized.transcript,
            savedRawTranscript: finalized.transcript,
          },
        );
        applySequenceValidation(result, sequenceDiagnostics);
        pendingCapture = adapter.captureFromFinalized(
          documentValue,
          urlValue,
          finalized,
          result.coverage,
        );
      } else {
        result.sequenceDiagnostics = emptySequenceDiagnostics();
      }
      const transcriptBytes = pendingCapture
        ? new TextEncoder().encode(pendingCapture.transcript).byteLength
        : 0;
      return publicResult(
        result,
        adapter.ADAPTER_VERSION,
        transcriptBytes,
        pendingCapture?.transcript || null,
      );
    } finally {
      activeState = null;
    }
  }

  function cancel() {
    if (activeState) activeState.cancelled = true;
    return { ok: true, cancellationRequested: Boolean(activeState) };
  }

  function peekPending() {
    return pendingCapture;
  }

  function discardPending() {
    pendingCapture = null;
    return { ok: true };
  }

  return {
    DEFAULT_LIMITS,
    DOM_FATAL_CONFLICT_CATEGORY_NAMES,
    DOM_STRUCTURE_CATEGORY_NAMES,
    SEQUENCE_INVARIANT_CATEGORY_NAMES,
    applySequenceValidation,
    cancel,
    classifyDomStructureCategories,
    collectReachable,
    boundedTranscriptPreview,
    browserEnvironment,
    diagnostic,
    discardPending,
    emptySequenceDiagnostics,
    peekPending,
    publicResult,
    restorationStatus,
    restorationWarning,
    start,
  };
});

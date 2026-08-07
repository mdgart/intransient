(function (root, factory) {
  const controller = factory();
  root.IntransientPopupController = controller;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = controller;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function messageCountSummary(summary) {
    if (!summary) return "";
    const user = summary.roles?.user ?? 0;
    const assistant = summary.roles?.assistant ?? 0;
    const other = summary.roles?.other ?? 0;
    const scope =
      summary.scope === "reachable-active-branch"
        ? "reachable active-branch messages"
        : "currently loaded messages";
    const otherText = other ? `, ${other} other` : "";
    return `${summary.total} ${scope} (${user} user, ${assistant} assistant${otherText})`;
  }

  function collectionPreviewState(result) {
    const summary = result.summary;
    const reliable = summary.completenessStatus === "reachable";
    const prefix = reliable ? "Reachable active branch collected" : "Partial or unknown collection";
    const restorationWarning = summary.scrollRestorationWarning || null;
    return {
      kind: "collection-preview",
      message:
        `${prefix}: ${summary.total} messages (${summary.roles.user} user, ` +
        `${summary.roles.assistant} assistant, ${summary.roles.other || 0} other). ` +
        "This does not prove provider-export completeness." +
        (restorationWarning ? ` Warning: ${restorationWarning}` : ""),
      collectionSummary: summary,
      diagnostic: result.diagnostic,
      transcriptPreview: result.transcriptPreview || null,
      restorationWarning,
      partial: !reliable,
      saveLabel: reliable ? "Save collected snapshot" : "Save partial snapshot anyway",
      saveEnabled: result.requiresConfirmation && summary.total > 0 && summary.payloadWithinLimit,
    };
  }

  function resultState(result) {
    if (!result || result.ok !== true) {
      return { kind: "error", message: result?.error || "Capture failed." };
    }
    const summary = messageCountSummary(result.captureSummary);
    const suffix = summary ? `: ${summary}.` : ".";
    if (result.status === "already-remembered") {
      return {
        kind: "duplicate",
        message: `Already remembered — the existing capture was reused${suffix}`,
        captureId: result.capture?.id,
      };
    }
    return {
      kind: "success",
      message: `Conversation remembered${suffix}`,
      captureId: result.capture?.id,
    };
  }

  function createPopupController(view, client) {
    let detected = null;
    let collecting = false;
    let preview = null;

    async function start() {
      view.render({ kind: "checking", message: "Checking this tab and receiver…" });
      let detection;
      try {
        detection = await client.detect();
        detected = detection;
      } catch (error) {
        view.render({ kind: "error", message: error.message });
        return;
      }
      if (!detection.supported) {
        view.render({
          kind: "unsupported",
          message: "Open a ChatGPT conversation, then try again.",
          product: detection.product || null,
        });
        return;
      }
      try {
        const status = await client.status();
        view.render({
          kind: "ready",
          message: "Ready to capture currently loaded messages or run the experimental collector.",
          product: detection.product,
          workspaceName: status.workspace.name,
        });
      } catch (error) {
        view.render({
          kind: "disconnected",
          message: error.message,
          product: detection.product,
        });
      }
    }

    async function remember() {
      view.render({ kind: "capturing", message: "Remembering visible messages…" });
      try {
        view.render(resultState(await client.capture()));
      } catch (error) {
        view.render({ kind: "error", message: error.message });
      }
    }

    async function collect() {
      collecting = true;
      view.render({ kind: "collecting", message: "Collecting… 0 unique messages observed" });
      try {
        const result = await client.collect();
        if (result.status === "collection-cancelled") {
          view.render({ kind: "ready", message: "Collection cancelled; no source was saved." });
        } else {
          preview = collectionPreviewState(result);
          view.render(preview);
        }
      } catch (error) {
        view.render({ kind: "error", message: error.message });
      } finally {
        collecting = false;
      }
    }

    async function saveCollection() {
      view.render({ kind: "saving", message: "Saving the inspected collection snapshot…" });
      try {
        view.render(resultState(await client.saveCollection()));
        preview = null;
      } catch (error) {
        if (preview) {
          view.render({
            ...preview,
            message: `Not saved: ${error.message} The collection remains available to retry or cancel.`,
          });
        } else {
          view.render({ kind: "error", message: error.message });
        }
      }
    }

    async function cancelCollection() {
      try {
        if (collecting) await client.cancelCollection();
        else await client.discardCollection();
        preview = null;
        view.render({ kind: "ready", message: "Collection cancelled; no source was saved." });
      } catch (error) {
        view.render({ kind: "error", message: error.message });
      }
    }

    function progress(value) {
      if (!collecting) return;
      view.render({
        kind: "collecting",
        message: `Collecting… ${value.uniqueMessageCount} unique messages observed`,
      });
    }

    async function testConnection() {
      try {
        const status = await client.status();
        view.render({
          kind: detected?.supported ? "ready" : "connected",
          message: detected?.supported
            ? "Receiver connected; ready to remember this conversation."
            : "Receiver connection succeeded.",
          product: detected?.product || null,
          workspaceName: status.workspace.name,
        });
      } catch (error) {
        view.render({ kind: "error", message: error.message });
      }
    }

    view.onRemember(remember);
    view.onCollect(collect);
    view.onSaveCollection(saveCollection);
    view.onCancelCollection(cancelCollection);
    view.onTestConnection(testConnection);
    return {
      cancelCollection,
      collect,
      progress,
      remember,
      saveCollection,
      start,
      testConnection,
    };
  }

  return { collectionPreviewState, createPopupController, messageCountSummary, resultState };
});

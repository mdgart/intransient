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
    return `${summary.total} currently loaded messages (${user} user, ${assistant} assistant)`;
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
          message: "Ready to remember the visible conversation.",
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
    view.onTestConnection(testConnection);
    return { start, remember, testConnection };
  }

  return { createPopupController, messageCountSummary, resultState };
});

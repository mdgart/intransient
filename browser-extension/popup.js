const elements = {
  product: document.querySelector("#product"),
  workspace: document.querySelector("#workspace"),
  status: document.querySelector("#status"),
  captureId: document.querySelector("#capture-id"),
  coverage: document.querySelector("#coverage"),
  transcriptPreview: document.querySelector("#transcript-preview"),
  previewNotice: document.querySelector("#preview-notice"),
  previewOutput: document.querySelector("#preview-output"),
  diagnostics: document.querySelector("#diagnostics"),
  diagnosticOutput: document.querySelector("#diagnostic-output"),
  remember: document.querySelector("#remember"),
  collect: document.querySelector("#collect"),
  saveCollection: document.querySelector("#save-collection"),
  cancelCollection: document.querySelector("#cancel-collection"),
  test: document.querySelector("#test"),
  options: document.querySelector("#options"),
};

const view = {
  render(state) {
    elements.status.textContent = state.message;
    elements.status.dataset.kind = state.kind;
    if (state.product) elements.product.textContent = state.product;
    if (state.workspaceName) elements.workspace.textContent = state.workspaceName;
    elements.remember.disabled = state.kind !== "ready";
    elements.collect.disabled = state.kind !== "ready";
    elements.saveCollection.hidden = state.kind !== "collection-preview";
    elements.saveCollection.disabled = !state.saveEnabled;
    elements.saveCollection.textContent =
      state.saveLabel ||
      (state.partial ? "Save partial snapshot anyway" : "Save collected snapshot");
    elements.cancelCollection.hidden = !["collecting", "collection-preview"].includes(state.kind);
    elements.coverage.hidden = !state.collectionSummary;
    elements.coverage.textContent = state.collectionSummary
      ? [
          `${state.collectionSummary.total} messages`,
          `${state.collectionSummary.roles.user} user`,
          `${state.collectionSummary.roles.assistant} assistant`,
          `${state.collectionSummary.roles.other || 0} other`,
          state.collectionSummary.stableIdsAvailable ? "Stable IDs found" : "Stable IDs unavailable",
          state.collectionSummary.reachedTop && state.collectionSummary.reachedBottom
            ? "Top and bottom reached"
            : "Page boundaries not both reached",
          state.collectionSummary.connected ? "One connected sequence" : "Sequence not connected",
          `Completeness: ${state.collectionSummary.completenessStatus}`,
          `Stopped: ${state.collectionSummary.stopReason}`,
          state.collectionSummary.scrollRestored
            ? `Reading position restored: ${state.collectionSummary.scrollRestorationStatus}`
            : `Warning: ${state.collectionSummary.scrollRestorationWarning}`,
        ].join("\n")
      : "";
    elements.transcriptPreview.hidden = !state.transcriptPreview;
    elements.previewNotice.textContent = state.transcriptPreview
      ? state.transcriptPreview.truncated
        ? `This bounded preview shows ${state.transcriptPreview.displayedBytes} of ${state.transcriptPreview.totalBytes} UTF-8 bytes. The full collection remains local until you save.`
        : "This collection remains local until you click save."
      : "";
    elements.previewOutput.textContent = state.transcriptPreview?.text || "";
    elements.diagnostics.hidden = !state.diagnostic;
    elements.diagnosticOutput.textContent = state.diagnostic
      ? JSON.stringify(state.diagnostic, null, 2)
      : "";
    elements.captureId.hidden = !state.captureId;
    elements.captureId.textContent = state.captureId ? `Capture: ${state.captureId}` : "";
  },
  onRemember(callback) {
    elements.remember.addEventListener("click", callback);
  },
  onCollect(callback) {
    elements.collect.addEventListener("click", callback);
  },
  onSaveCollection(callback) {
    elements.saveCollection.addEventListener("click", callback);
  },
  onCancelCollection(callback) {
    elements.cancelCollection.addEventListener("click", callback);
  },
  onTestConnection(callback) {
    elements.test.addEventListener("click", callback);
  },
};

function send(type) {
  return chrome.runtime.sendMessage({ type }).then((result) => {
    if (result?.ok === false) throw new Error(result.error || "Extension request failed.");
    return result;
  });
}

const controller = IntransientPopupController.createPopupController(view, {
  detect: () => send("detect"),
  status: () => send("status"),
  capture: () => send("capture"),
  collect: () => send("collect-reachable"),
  saveCollection: () => send("save-collection"),
  cancelCollection: () => send("cancel-collection"),
  discardCollection: () => send("discard-collection"),
});

chrome.runtime.onMessage.addListener((message) => {
  if (message.type === "collection-progress") controller.progress(message.progress);
});

elements.options.addEventListener("click", () => chrome.runtime.openOptionsPage());
controller.start();

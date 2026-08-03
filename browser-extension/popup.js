const elements = {
  product: document.querySelector("#product"),
  workspace: document.querySelector("#workspace"),
  status: document.querySelector("#status"),
  captureId: document.querySelector("#capture-id"),
  remember: document.querySelector("#remember"),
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
    elements.captureId.hidden = !state.captureId;
    elements.captureId.textContent = state.captureId ? `Capture: ${state.captureId}` : "";
  },
  onRemember(callback) {
    elements.remember.addEventListener("click", callback);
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
});

elements.options.addEventListener("click", () => chrome.runtime.openOptionsPage());
controller.start();

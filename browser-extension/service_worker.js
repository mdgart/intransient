importScripts("lib/adapter_registry.js", "lib/transport.js");

async function config() {
  const stored = await chrome.storage.local.get(["receiverUrl", "pairingToken"]);
  return {
    receiverUrl: stored.receiverUrl || IntransientTransport.DEFAULT_RECEIVER_URL,
    pairingToken: stored.pairingToken || "",
  };
}

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.id) throw new Error("No active browser tab is available.");
  return tab;
}

async function detection() {
  const tab = await activeTab();
  const adapter = IntransientAdapterRegistry.findAdapter(tab.url || "");
  return { supported: Boolean(adapter), product: adapter?.product || null };
}

async function extract(tab, adapter) {
  await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: [adapter.script] });
  const [result] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: (globalName) => globalThis[globalName].capture(document, location.href),
    args: [adapter.globalName],
  });
  return result.result;
}

async function captureLoaded() {
  const tab = await activeTab();
  const adapter = IntransientAdapterRegistry.findAdapter(tab.url || "");
  if (!adapter) throw new Error("This page is not a supported ChatGPT conversation.");
  const captured = await extract(tab, adapter);
  const result = await IntransientTransport.request(await config(), "/v1/captures", {
    method: "POST",
    body: JSON.stringify(IntransientTransport.capturePayload(captured)),
  });
  return IntransientTransport.withCaptureSummary(result, captured);
}

async function collectReachable() {
  const tab = await activeTab();
  const adapter = IntransientAdapterRegistry.findAdapter(tab.url || "");
  if (!adapter) throw new Error("This page is not a supported ChatGPT conversation.");
  await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    files: [
      adapter.script,
      "lib/window_reconciliation.js",
      "lib/conversation_collector.js",
    ],
  });
  const [result] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: () =>
      globalThis.IntransientConversationCollector.start(
        document,
        location.href,
        {},
        (progress) =>
          chrome.runtime
            .sendMessage({ type: "collection-progress", progress })
            .catch(() => undefined),
      ),
  });
  return result.result;
}

async function collectorOperation(operation) {
  const tab = await activeTab();
  const [result] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: (method) => {
      const collector = globalThis.IntransientConversationCollector;
      if (!collector) return null;
      return collector[method]();
    },
    args: [operation],
  });
  return result.result;
}

async function saveCollection() {
  const captured = await collectorOperation("peekPending");
  if (!captured) throw new Error("The collection preview expired; collect the conversation again.");
  const payload = IntransientTransport.capturePayload(captured);
  const body = JSON.stringify(payload);
  if (new TextEncoder().encode(body).byteLength > 2 * 1024 * 1024) {
    throw new Error("The collected snapshot exceeds the receiver's 2 MiB payload limit.");
  }
  const result = await IntransientTransport.request(await config(), "/v1/captures", {
    method: "POST",
    body,
  });
  await collectorOperation("discardPending");
  return IntransientTransport.withCaptureSummary(result, captured);
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message.type === "collection-progress") return false;
  let operation;
  switch (message.type) {
    case "detect":
      operation = detection();
      break;
    case "status":
      operation = config().then((value) => IntransientTransport.request(value, "/v1/status"));
      break;
    case "capture":
      operation = captureLoaded();
      break;
    case "collect-reachable":
      operation = collectReachable();
      break;
    case "cancel-collection":
      operation = collectorOperation("cancel");
      break;
    case "discard-collection":
      operation = collectorOperation("discardPending");
      break;
    case "save-collection":
      operation = saveCollection();
      break;
    default:
      operation = Promise.reject(new Error("Unknown extension operation."));
  }
  operation.then(sendResponse).catch((error) => sendResponse({ ok: false, error: error.message }));
  return true;
});

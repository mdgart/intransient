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

async function capture() {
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

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  const operation =
    message.type === "detect"
      ? detection()
      : message.type === "status"
        ? config().then((value) => IntransientTransport.request(value, "/v1/status"))
        : message.type === "capture"
          ? capture()
          : Promise.reject(new Error("Unknown extension operation."));
  operation.then(sendResponse).catch((error) => sendResponse({ ok: false, error: error.message }));
  return true;
});

const form = document.querySelector("#settings");
const receiverUrl = document.querySelector("#receiver-url");
const pairingToken = document.querySelector("#pairing-token");
const status = document.querySelector("#status");

chrome.storage.local.get(["receiverUrl", "pairingToken"]).then((stored) => {
  receiverUrl.value = stored.receiverUrl || IntransientTransport.DEFAULT_RECEIVER_URL;
  pairingToken.value = stored.pairingToken || "";
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const normalized = IntransientTransport.normalizeReceiverUrl(receiverUrl.value);
    if (!pairingToken.value.trim()) throw new Error("Pairing token is required.");
    await chrome.storage.local.set({
      receiverUrl: normalized,
      pairingToken: pairingToken.value.trim(),
    });
    status.textContent = "Connection settings saved.";
    status.dataset.kind = "success";
  } catch (error) {
    status.textContent = error.message;
    status.dataset.kind = "error";
  }
});

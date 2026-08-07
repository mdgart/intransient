(function (root, factory) {
  const transport = factory();
  root.IntransientTransport = transport;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = transport;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const DEFAULT_RECEIVER_URL = "http://127.0.0.1:43119";

  function normalizeReceiverUrl(value) {
    const candidate = (value || DEFAULT_RECEIVER_URL).trim().replace(/\/$/, "");
    const url = new URL(candidate);
    if (url.protocol !== "http:" || url.hostname !== "127.0.0.1" || url.username || url.password) {
      throw new Error("Receiver URL must use http://127.0.0.1 with no credentials.");
    }
    return url.origin;
  }

  function capturePayload(capture) {
    return {
      capture_request_version: 1,
      content: capture.transcript,
      original_name: capture.originalName,
      content_type: "text/markdown",
      metadata: {
        source_system: "chatgpt-browser-extension",
        capture_mode: "browser-extension",
        title: capture.title,
        source_provider: "openai",
        source_product: "chatgpt",
        source_surface: "browser-chat",
        ...(capture.externalConversationId
          ? { external_conversation_id: capture.externalConversationId }
          : {}),
        ...(capture.sourceLocator ? { source_locator: capture.sourceLocator } : {}),
        ...(capture.coverage
          ? {
              capture_scope: capture.coverage.captureScope,
              completeness_status: capture.coverage.completenessStatus,
              collection_method: capture.coverage.collectionMethod,
              completeness_basis: capture.coverage.completenessBasis,
              message_count: capture.coverage.messageCount,
              message_role_counts: capture.coverage.roleCounts,
            }
          : {}),
      },
    };
  }

  function captureSummary(capture) {
    return {
      scope: capture.messageScope,
      total: capture.messageCount,
      roles: {
        user: capture.roleCounts.user,
        assistant: capture.roleCounts.assistant,
        other: capture.roleCounts.other || 0,
      },
    };
  }

  function withCaptureSummary(result, capture) {
    return { ...result, captureSummary: captureSummary(capture) };
  }

  async function request(config, path, options = {}) {
    if (!config.pairingToken) throw new Error("Pairing token is not configured.");
    const receiverUrl = normalizeReceiverUrl(config.receiverUrl);
    const response = await fetch(`${receiverUrl}${path}`, {
      ...options,
      credentials: "omit",
      cache: "no-store",
      headers: {
        Authorization: `Bearer ${config.pairingToken}`,
        ...(options.body ? { "Content-Type": "application/json" } : {}),
      },
    });
    const result = await response.json().catch(() => ({
      ok: false,
      error: { code: "invalid_response", message: "Receiver returned invalid JSON." },
    }));
    if (!response.ok) {
      throw new Error(result.error?.message || `Receiver request failed (${response.status}).`);
    }
    return result;
  }

  return {
    DEFAULT_RECEIVER_URL,
    capturePayload,
    captureSummary,
    normalizeReceiverUrl,
    request,
    withCaptureSummary,
  };
});

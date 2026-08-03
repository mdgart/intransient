(function (root, factory) {
  const registry = factory();
  root.IntransientAdapterRegistry = registry;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = registry;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const adapters = [
    {
      id: "chatgpt",
      product: "ChatGPT",
      matches(urlValue) {
        try {
          const url = new URL(urlValue);
          return (
            (url.hostname === "chatgpt.com" || url.hostname === "www.chatgpt.com") &&
            /(?:^|\/)c\/[A-Za-z0-9_-]{8,128}(?:\/|$)/.test(url.pathname)
          );
        } catch (_error) {
          return false;
        }
      },
      script: "lib/chatgpt_adapter.js",
      globalName: "IntransientChatGPTAdapter",
    },
  ];

  function findAdapter(urlValue) {
    return adapters.find((adapter) => adapter.matches(urlValue)) || null;
  }

  return { adapters, findAdapter };
});

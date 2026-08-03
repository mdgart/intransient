(function (root, factory) {
  const adapter = factory();
  root.IntransientChatGPTAdapter = adapter;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = adapter;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const MESSAGE_SELECTOR =
    '[data-message-author-role="user"], [data-message-author-role="assistant"]';
  const CONTENT_SELECTOR = '[data-message-content], .markdown, [class~="whitespace-pre-wrap"]';
  const SKIPPED_TAGS = new Set([
    "BUTTON",
    "FORM",
    "INPUT",
    "MENU",
    "NAV",
    "SCRIPT",
    "STYLE",
    "SVG",
    "TEXTAREA",
  ]);

  function conversationId(urlValue) {
    let url;
    try {
      url = new URL(urlValue);
    } catch (_error) {
      return null;
    }
    if (url.hostname !== "chatgpt.com" && url.hostname !== "www.chatgpt.com") {
      return null;
    }
    const parts = url.pathname.split("/").filter(Boolean);
    const marker = parts.lastIndexOf("c");
    if (marker < 0 || marker + 1 >= parts.length) {
      return null;
    }
    const candidate = parts[marker + 1];
    return /^[A-Za-z0-9_-]{8,128}$/.test(candidate) ? candidate : null;
  }

  function sanitizeLocator(urlValue) {
    const id = conversationId(urlValue);
    if (!id) {
      return null;
    }
    const url = new URL(urlValue);
    return `https://${url.hostname}${url.pathname.replace(/\/$/, "")}`;
  }

  function title(documentValue) {
    const explicit = documentValue.querySelector('[data-testid="conversation-title"]');
    const candidate = explicit ? explicit.textContent : documentValue.title;
    const cleaned = cleanText(candidate || "")
      .replace(/\s+/g, " ")
      .replace(/\s*[|–-]\s*ChatGPT\s*$/i, "")
      .trim();
    return cleaned || "ChatGPT conversation";
  }

  function sanitizeFilename(titleValue, id) {
    const base = cleanText(titleValue)
      .normalize("NFKD")
      .replace(/[^A-Za-z0-9._ -]+/g, "")
      .trim()
      .replace(/[ .]+/g, "-")
      .replace(/^[.-]+|[.-]+$/g, "")
      .slice(0, 72);
    return `${base || `chatgpt-${id || "conversation"}`}.md`;
  }

  function detect(documentValue, urlValue) {
    const id = conversationId(urlValue);
    return Boolean(id && documentValue.querySelectorAll(MESSAGE_SELECTOR).length > 0);
  }

  function cleanText(value) {
    return String(value).replace(/\u00a0/g, " ").replace(/[ \t\f\v]+/g, " ");
  }

  function inline(node) {
    if (!node) return "";
    if (node.nodeType === 3) return cleanText(node.textContent || "");
    const tag = node.tagName || "";
    if (SKIPPED_TAGS.has(tag)) return "";
    if (tag === "BR") return "\n";
    if (tag === "CODE") return `\`${cleanText(node.textContent || "").trim()}\``;
    return Array.from(node.childNodes || []).map(inline).join("");
  }

  function block(node) {
    if (!node || node.nodeType === 3) return inline(node).trim();
    const tag = node.tagName || "";
    if (SKIPPED_TAGS.has(tag)) return "";
    if (tag === "PRE") {
      const code = String(node.textContent || "").replace(/^\n|\n$/g, "").trimEnd();
      return `\`\`\`\n${code}\n\`\`\``;
    }
    if (tag === "UL" || tag === "OL") {
      let number = 1;
      return Array.from(node.children || [])
        .filter((child) => child.tagName === "LI")
        .map((child) => {
          const prefix = tag === "OL" ? `${number++}. ` : "- ";
          return `${prefix}${inline(child).trim()}`;
        })
        .join("\n");
    }
    if (tag === "BLOCKQUOTE") {
      return inline(node)
        .trim()
        .split("\n")
        .map((line) => `> ${line}`)
        .join("\n");
    }
    if (/^H[1-6]$/.test(tag)) {
      return `${"#".repeat(Number(tag[1]))} ${inline(node).trim()}`;
    }
    if (tag === "P" || tag === "LI") return inline(node).trim();
    const childBlocks = Array.from(node.children || []).map(block).filter(Boolean);
    if (childBlocks.length > 0) return childBlocks.join("\n\n");
    return inline(node).trim();
  }

  function messageMarkdown(message) {
    const content = message.querySelector(CONTENT_SELECTOR) || message;
    return block(content).replace(/\n{3,}/g, "\n\n").trim();
  }

  function extractMessages(documentValue) {
    return Array.from(documentValue.querySelectorAll(MESSAGE_SELECTOR))
      .map((message) => ({
        role: message.getAttribute("data-message-author-role"),
        markdown: messageMarkdown(message),
      }))
      .filter(
        (message) =>
          (message.role === "user" || message.role === "assistant") && message.markdown,
      );
  }

  function transcript(documentValue, urlValue) {
    if (!detect(documentValue, urlValue)) {
      throw new Error("This is not a supported ChatGPT conversation page.");
    }
    const conversationTitle = title(documentValue);
    const messages = extractMessages(documentValue);
    const counts = { user: 0, assistant: 0 };
    const sections = messages.map((message) => {
      counts[message.role] += 1;
      const label = message.role === "user" ? "User" : "Assistant";
      return `## ${label} ${counts[message.role]}\n\n${message.markdown}`;
    });
    return `# ChatGPT Conversation: ${conversationTitle}\n\n${sections.join("\n\n")}`.trimEnd() + "\n";
  }

  function capture(documentValue, urlValue) {
    const id = conversationId(urlValue);
    const conversationTitle = title(documentValue);
    return {
      product: "ChatGPT",
      externalConversationId: id,
      title: conversationTitle,
      sourceLocator: sanitizeLocator(urlValue),
      originalName: sanitizeFilename(conversationTitle, id),
      transcript: transcript(documentValue, urlValue),
    };
  }

  return {
    capture,
    conversationId,
    detect,
    extractMessages,
    messageMarkdown,
    sanitizeFilename,
    sanitizeLocator,
    title,
    transcript,
  };
});

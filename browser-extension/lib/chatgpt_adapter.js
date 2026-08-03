(function (root, factory) {
  const adapter = factory();
  root.IntransientChatGPTAdapter = adapter;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = adapter;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const MESSAGE_SELECTOR = "[data-message-author-role]";
  const CONTENT_SELECTORS = [
    "[data-message-content]",
    ".markdown",
    '[class~="whitespace-pre-wrap"]',
  ];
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

  function codeText(node) {
    if (!node) return "";
    if (node.nodeType === 3) return String(node.textContent || "");
    const tag = node.tagName || "";
    const testId = node.getAttribute?.("data-testid") || "";
    if (
      SKIPPED_TAGS.has(tag) ||
      node.getAttribute?.("data-code-language") !== null ||
      /copy/i.test(testId)
    ) {
      return "";
    }
    return Array.from(node.childNodes || []).map(codeText).join("");
  }

  function codeLanguage(pre, code, wrapper) {
    const candidates = [
      code?.getAttribute?.("data-language"),
      pre.getAttribute?.("data-language"),
      String(code?.getAttribute?.("class") || "").match(/(?:^|\s)language-([^\s]+)/)?.[1],
      wrapper?.querySelector?.("[data-code-language]")?.textContent,
    ];
    const language = candidates.find((candidate) => candidate && String(candidate).trim());
    const normalized = String(language || "")
      .trim()
      .toLowerCase();
    return /^[a-z0-9_+.-]+$/.test(normalized) ? normalized : "";
  }

  function fencedCode(pre, wrapper = pre) {
    const code = pre.querySelector?.("code") || pre;
    const content = codeText(code).replace(/^\n/, "").replace(/\n$/, "").trimEnd();
    const language = codeLanguage(pre, code, wrapper);
    return `\`\`\`${language}\n${content}\n\`\`\``;
  }

  function block(node) {
    if (!node || node.nodeType === 3) return inline(node).trim();
    const tag = node.tagName || "";
    if (SKIPPED_TAGS.has(tag)) return "";
    if (tag === "PRE") {
      return fencedCode(node);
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
    const preformatted = Array.from(node.querySelectorAll?.("pre") || []);
    const narrative = Array.from(
      node.querySelectorAll?.("p, ul, ol, blockquote, h1, h2, h3, h4, h5, h6") || [],
    );
    if (preformatted.length === 1 && narrative.length === 0) {
      return fencedCode(preformatted[0], node);
    }
    const childBlocks = Array.from(node.children || []).map(block).filter(Boolean);
    if (childBlocks.length > 0) return childBlocks.join("\n\n");
    return inline(node).trim();
  }

  function messageMarkdown(message) {
    for (const selector of CONTENT_SELECTORS) {
      const values = Array.from(message.querySelectorAll(selector))
        .map(block)
        .map((value) => value.replace(/\n{3,}/g, "\n\n").trim())
        .filter(Boolean);
      if (values.length > 0) return values.join("\n\n");
    }
    return block(message).replace(/\n{3,}/g, "\n\n").trim();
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

  function transcriptFromMessages(conversationTitle, messages) {
    const counts = { user: 0, assistant: 0 };
    const sections = messages.map((message) => {
      counts[message.role] += 1;
      const label = message.role === "user" ? "User" : "Assistant";
      return `## ${label} ${counts[message.role]}\n\n${message.markdown}`;
    });
    return `# ChatGPT Conversation: ${conversationTitle}\n\n${sections.join("\n\n")}`.trimEnd() + "\n";
  }

  function transcript(documentValue, urlValue) {
    if (!detect(documentValue, urlValue)) {
      throw new Error("This is not a supported ChatGPT conversation page.");
    }
    return transcriptFromMessages(title(documentValue), extractMessages(documentValue));
  }

  function capture(documentValue, urlValue) {
    const id = conversationId(urlValue);
    const conversationTitle = title(documentValue);
    if (!detect(documentValue, urlValue)) {
      throw new Error("This is not a supported ChatGPT conversation page.");
    }
    const messages = extractMessages(documentValue);
    const roleCounts = messages.reduce(
      (counts, message) => ({ ...counts, [message.role]: counts[message.role] + 1 }),
      { user: 0, assistant: 0 },
    );
    return {
      product: "ChatGPT",
      externalConversationId: id,
      title: conversationTitle,
      sourceLocator: sanitizeLocator(urlValue),
      originalName: sanitizeFilename(conversationTitle, id),
      transcript: transcriptFromMessages(conversationTitle, messages),
      messageCount: messages.length,
      roleCounts,
      messageScope: "currently-loaded",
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
    transcriptFromMessages,
  };
});

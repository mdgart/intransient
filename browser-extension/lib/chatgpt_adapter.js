(function (root, factory) {
  const adapter = factory();
  root.IntransientChatGPTAdapter = adapter;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = adapter;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const ADAPTER_VERSION = "chatgpt-dom-v4-experimental";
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
  const STRUCTURE_CATEGORY_NAMES = Object.freeze([
    "semantic-containers-observed",
    "dom-message-owners-observed",
    "stable-message-owners-observed",
    "duplicate-owner-candidates-observed",
    "distinct-dom-owners-sharing-stable-id",
    "nested-semantic-containers-observed",
    "nested-semantic-subtrees-ignored",
    "hidden-semantic-containers-ignored",
    "accessibility-semantic-containers-ignored",
    "inactive-branch-semantic-containers-ignored",
    "duplicate-semantic-representations-collapsed",
    "same-dom-owner-representations-collapsed",
    "same-stable-id-owner-records-collapsed",
    "content-root-candidates-observed",
    "nested-content-roots-observed",
    "ancestor-content-shells-observed",
    "unselected-content-branches-ignored",
    "hidden-content-roots-ignored",
    "accessibility-content-roots-ignored",
    "inactive-branch-content-roots-ignored",
    "non-active-content-roots-ignored",
    "hidden-descendant-subtrees-ignored",
    "accessibility-descendant-subtrees-ignored",
    "inactive-branch-descendant-subtrees-ignored",
    "lower-priority-content-roots-ignored",
    "duplicate-content-roots-collapsed",
    "selected-content-roots-observed",
    "ambiguous-visible-content-roots",
    "ambiguous-stable-message-owners",
    "stable-owner-role-conflicts",
    "stable-owner-content-conflicts",
  ]);
  const SEQUENCE_INVARIANT_CATEGORY_NAMES = Object.freeze([
    "duplicate-stable-message",
    "message-count-mismatch",
    "role-count-mismatch",
    "transcript-section-mismatch",
    "transcript-role-heading-mismatch",
    "role-ordinal-mismatch",
    "unbalanced-message-markdown-fence",
    "embedded-transcript-wrapper-heading",
    "emitted-sequence-mismatch",
  ]);

  function structureDiagnostics() {
    return {
      categoryCounts: Object.fromEntries(STRUCTURE_CATEGORY_NAMES.map((name) => [name, 0])),
      conflictCount: 0,
    };
  }

  function observeStructure(diagnostics, category, count = 1) {
    diagnostics.categoryCounts[category] += count;
  }

  function conflictStructure(diagnostics, category) {
    diagnostics.categoryCounts[category] += 1;
    diagnostics.conflictCount += 1;
  }

  function classTokens(node) {
    return String(node?.getAttribute?.("class") || "")
      .split(/\s+/)
      .filter(Boolean);
  }

  function exclusionCategory(node, boundary = null, includeComputedStyle = false) {
    let current = node;
    while (current) {
      if (
        current.getAttribute?.("hidden") !== null ||
        current.getAttribute?.("aria-hidden") === "true" ||
        current.getAttribute?.("inert") !== null ||
        current.hidden === true
      ) {
        return "hidden";
      }
      const testId = String(current.getAttribute?.("data-testid") || "");
      const accessibilityOnly =
        current.getAttribute?.("data-a11y-only") !== null ||
        classTokens(current).some((token) =>
          ["sr-only", "screen-reader-only", "visually-hidden", "a11y-only"].includes(token),
        ) ||
        /(?:screen-reader|sr-only|visually-hidden|a11y-only)/i.test(testId);
      if (accessibilityOnly) return "accessibility";
      if (
        current.getAttribute?.("data-branch-active") === "false" ||
        current.getAttribute?.("data-message-active") === "false" ||
        current.getAttribute?.("data-branch-state") === "inactive"
      ) {
        return "inactive-branch";
      }
      const style = includeComputedStyle ? globalThis.getComputedStyle?.(current) : null;
      if (
        style &&
        (style.display === "none" ||
          style.visibility === "hidden" ||
          style.contentVisibility === "hidden")
      ) {
        return "hidden";
      }
      if (current === boundary) break;
      current = current.parentElement;
    }
    return null;
  }

  function explicitlyActive(node, boundary) {
    let current = node;
    while (current) {
      if (
        current.getAttribute?.("data-branch-active") === "true" ||
        current.getAttribute?.("data-message-active") === "true" ||
        current.getAttribute?.("data-branch-state") === "active" ||
        current.getAttribute?.("aria-current") === "true"
      ) {
        return true;
      }
      if (current === boundary) break;
      current = current.parentElement;
    }
    return false;
  }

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

  function isSemanticMessage(node) {
    return node?.getAttribute?.("data-message-author-role") !== null;
  }

  function isCodeControl(node) {
    const tag = node?.tagName || "";
    const contentBearing =
      tag === "PRE" || tag === "CODE" || Boolean(node?.querySelector?.("pre, code"));
    const languageAttribute = node?.getAttribute?.("data-code-language");
    const languageLabel = languageAttribute !== null && languageAttribute !== undefined;
    const copyControl = /copy/i.test(String(node?.getAttribute?.("data-testid") || ""));
    return !contentBearing && (languageLabel || copyControl);
  }

  function serializationContext(root, semanticBoundary, diagnostics, skippedNodes = new Set()) {
    return {
      diagnostics,
      root,
      semanticBoundary,
      skippedNodes,
      observedSkips: new WeakSet(),
    };
  }

  function serializationExclusion(node, context, observe = true) {
    if (!context || !node || node.nodeType !== 1 || node === context.root) return null;
    let category = null;
    let current = node;
    while (current && current !== context.root) {
      if (context.skippedNodes.has(current)) {
        category = "content-root";
        break;
      }
      if (isSemanticMessage(current) && current !== context.semanticBoundary) {
        category = "nested-semantic";
        break;
      }
      current = current.parentElement;
    }
    if (!category) category = exclusionCategory(node, context.root, true);
    if (!observe || !category || context.observedSkips.has(node)) return category;
    context.observedSkips.add(node);
    if (category === "nested-semantic") {
      observeStructure(context.diagnostics, "nested-semantic-subtrees-ignored");
    } else if (["hidden", "accessibility", "inactive-branch"].includes(category)) {
      observeStructure(context.diagnostics, `${category}-descendant-subtrees-ignored`);
    }
    return category;
  }

  function inline(node, context = null) {
    if (!node) return "";
    if (node.nodeType === 3) return cleanText(node.textContent || "");
    const tag = node.tagName || "";
    if (
      SKIPPED_TAGS.has(tag) ||
      isCodeControl(node) ||
      serializationExclusion(node, context) ||
      exclusionCategory(node)
    ) {
      return "";
    }
    if (tag === "BR") return "\n";
    if (tag === "CODE") return `\`${cleanText(node.textContent || "").trim()}\``;
    return Array.from(node.childNodes || [])
      .map((child) => inline(child, context))
      .join("");
  }

  function codeText(node, context = null) {
    if (!node) return "";
    if (node.nodeType === 3) return String(node.textContent || "");
    const tag = node.tagName || "";
    if (
      SKIPPED_TAGS.has(tag) ||
      serializationExclusion(node, context) ||
      exclusionCategory(node) ||
      isCodeControl(node)
    ) {
      return "";
    }
    return Array.from(node.childNodes || [])
      .map((child) => codeText(child, context))
      .join("");
  }

  function codeLanguage(pre, code, wrapper, context = null) {
    const languageLabel = Array.from(
      wrapper?.querySelectorAll?.("[data-code-language]") || [],
    ).find(
      (node) =>
        !serializationExclusion(node, context, false) && !exclusionCategory(node),
    );
    const candidates = [
      code?.getAttribute?.("data-language"),
      code?.getAttribute?.("data-code-language"),
      pre.getAttribute?.("data-language"),
      pre.getAttribute?.("data-code-language"),
      wrapper?.getAttribute?.("data-code-language"),
      String(code?.getAttribute?.("class") || "").match(/(?:^|\s)language-([^\s]+)/)?.[1],
      languageLabel?.getAttribute?.("data-code-language"),
      languageLabel?.textContent,
    ];
    const language = candidates.find((candidate) => candidate && String(candidate).trim());
    const normalized = String(language || "")
      .trim()
      .toLowerCase();
    return /^[a-z0-9_+.-]+$/.test(normalized) ? normalized : "";
  }

  function fencedCode(pre, wrapper = pre, context = null) {
    if (
      !pre ||
      serializationExclusion(pre, context, false) ||
      exclusionCategory(pre)
    ) {
      return "";
    }
    const code = pre.querySelector?.("code") || pre;
    const content = codeText(code, context).replace(/^\n/, "").replace(/\n$/, "").trimEnd();
    const language = codeLanguage(pre, code, wrapper, context);
    return `\`\`\`${language}\n${content}\n\`\`\``;
  }

  function nearestCodeWrapper(pre, boundary = null) {
    let current = pre;
    while (current) {
      if (
        current.getAttribute?.("data-code-language") !== null ||
        current.querySelector?.("[data-code-language]")
      ) {
        return current;
      }
      if (current === boundary) break;
      current = current.parentElement;
    }
    return pre;
  }

  function block(node, context = null) {
    if (!node || node.nodeType === 3) return inline(node, context).trim();
    const tag = node.tagName || "";
    if (
      SKIPPED_TAGS.has(tag) ||
      isCodeControl(node) ||
      serializationExclusion(node, context) ||
      exclusionCategory(node)
    ) {
      return "";
    }
    if (tag === "PRE") {
      return fencedCode(node, nearestCodeWrapper(node, context?.root), context);
    }
    if (tag === "UL" || tag === "OL") {
      let number = 1;
      return Array.from(node.children || [])
        .filter((child) => child.tagName === "LI")
        .map((child) => {
          const prefix = tag === "OL" ? `${number++}. ` : "- ";
          return `${prefix}${inline(child, context).trim()}`;
        })
        .join("\n");
    }
    if (tag === "BLOCKQUOTE") {
      return inline(node, context)
        .trim()
        .split("\n")
        .map((line) => `> ${line}`)
        .join("\n");
    }
    if (/^H[1-6]$/.test(tag)) {
      return `${"#".repeat(Number(tag[1]))} ${inline(node, context).trim()}`;
    }
    if (tag === "P" || tag === "LI") return inline(node, context).trim();
    const childBlocks = Array.from(node.children || [])
      .map((child) => block(child, context))
      .filter(Boolean);
    if (childBlocks.length > 0) return childBlocks.join("\n\n");
    return inline(node, context).trim();
  }

  function normalizeMarkdown(value) {
    return String(value || "")
      .replace(/\r\n?/g, "\n")
      .replace(/[ \t]+$/gm, "")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  function contentRootRepresentations(message, diagnostics) {
    const candidateByNode = new Map();
    CONTENT_SELECTORS.forEach((selector, priority) => {
      for (const node of message.querySelectorAll(selector)) {
        if (node.closest?.(MESSAGE_SELECTOR) !== message) continue;
        const existing = candidateByNode.get(node);
        if (!existing || priority < existing.priority) candidateByNode.set(node, { node, priority });
      }
    });
    observeStructure(diagnostics, "content-root-candidates-observed", candidateByNode.size);

    const eligible = [];
    for (const candidate of candidateByNode.values()) {
      const excluded = exclusionCategory(candidate.node, message, true);
      if (excluded) {
        observeStructure(diagnostics, `${excluded}-content-roots-ignored`);
        continue;
      }
      eligible.push(candidate);
    }

    if (eligible.length === 0) {
      if (message.querySelector(MESSAGE_SELECTOR)) return [];
      const fallback = normalizeMarkdown(
        block(message, serializationContext(message, message, diagnostics)),
      );
      return fallback ? [fallback] : [];
    }

    const leaves = eligible.filter(
      (candidate) =>
        !eligible.some(
          (other) => other !== candidate && candidate.node.contains?.(other.node),
        ),
    );
    const shells = eligible.filter((candidate) => !leaves.includes(candidate));
    observeStructure(diagnostics, "ancestor-content-shells-observed", shells.length);
    observeStructure(
      diagnostics,
      "nested-content-roots-observed",
      shells.reduce(
        (count, shell) =>
          count +
          leaves.filter((candidate) => shell.node.contains?.(candidate.node)).length,
        0,
      ),
    );

    const activeLeaves = leaves.filter((candidate) => explicitlyActive(candidate.node, message));
    const selectedLeaves = activeLeaves.length > 0 ? activeLeaves : leaves;
    if (activeLeaves.length > 0) {
      observeStructure(
        diagnostics,
        "unselected-content-branches-ignored",
        leaves.length - activeLeaves.length,
      );
      observeStructure(
        diagnostics,
        "non-active-content-roots-ignored",
        leaves.length - activeLeaves.length,
      );
    }

    const eligibleNodes = new Set(eligible.map((candidate) => candidate.node));
    let preferred = selectedLeaves
      .map((leaf) => {
        const path = eligible.filter(
          (candidate) => candidate.node.contains?.(leaf.node),
        );
        const root = path.find(
          (candidate) =>
            !path.some(
              (other) => other !== candidate && other.node.contains?.(candidate.node),
            ),
        );
        const pathNodes = new Set(path.map((candidate) => candidate.node));
        const skippedNodes = new Set(
          Array.from(eligibleNodes).filter(
            (node) => root.node.contains?.(node) && !pathNodes.has(node),
          ),
        );
        const markdown = normalizeMarkdown(
          block(
            root.node,
            serializationContext(root.node, message, diagnostics, skippedNodes),
          ),
        );
        return { node: leaf.node, priority: leaf.priority, markdown };
      })
      .filter((candidate) => candidate.markdown);
    if (preferred.length === 0) return [];

    const unique = [];
    const seenMarkdown = new Set();
    for (const candidate of preferred) {
      if (seenMarkdown.has(candidate.markdown)) {
        observeStructure(diagnostics, "duplicate-content-roots-collapsed");
        continue;
      }
      seenMarkdown.add(candidate.markdown);
      unique.push(candidate);
    }
    if (unique.length > 1) conflictStructure(diagnostics, "ambiguous-visible-content-roots");
    if (unique.length === 0) return [];

    const bestPriority = Math.min(...unique.map((candidate) => candidate.priority));
    const prioritized = unique.filter((candidate) => candidate.priority === bestPriority);
    observeStructure(
      diagnostics,
      "lower-priority-content-roots-ignored",
      unique.length - prioritized.length,
    );
    observeStructure(diagnostics, "selected-content-roots-observed");
    return [prioritized[0].markdown];
  }

  function messageRepresentations(message, diagnostics) {
    return contentRootRepresentations(message, diagnostics);
  }

  function messageMarkdown(message) {
    return messageRepresentations(message, structureDiagnostics())[0] || "";
  }

  function extractMessages(documentValue) {
    return extractMessageWindow(documentValue).messages
      .filter(
        (message) =>
          (message.role === "user" || message.role === "assistant") && message.markdown,
      )
      .map(({ role, markdown }) => ({ role, markdown }));
  }

  function stableMessageOwner(message) {
    return message.closest?.("[data-message-id]") || message;
  }

  function stableMessageId(message) {
    const owner = stableMessageOwner(message);
    const explicit = owner.getAttribute?.("data-message-id");
    if (explicit && /^[A-Za-z0-9._:-]{6,256}$/.test(explicit)) return explicit;
    const elementId = owner.getAttribute?.("id") || message.getAttribute?.("id");
    return elementId && /^[A-Za-z0-9._:-]{8,256}$/.test(elementId) ? elementId : null;
  }

  function extractMessageWindow(documentValue) {
    const diagnostics = structureDiagnostics();
    const semanticContainers = Array.from(documentValue.querySelectorAll(MESSAGE_SELECTOR));
    observeStructure(diagnostics, "semantic-containers-observed", semanticContainers.length);
    const ownerGroups = new Map();
    semanticContainers.forEach((message, semanticPosition) => {
      const excluded = exclusionCategory(message, null, true);
      if (excluded) {
        observeStructure(diagnostics, `${excluded}-semantic-containers-ignored`);
        return;
      }
      const stableId = stableMessageId(message);
      const owner = stableMessageOwner(message);
      const parentSemantic = message.parentElement?.closest?.(MESSAGE_SELECTOR);
      if (parentSemantic) observeStructure(diagnostics, "nested-semantic-containers-observed");
      const sourceRole = message.getAttribute("data-message-author-role");
      const role = sourceRole === "user" || sourceRole === "assistant" ? sourceRole : "other";
      if (!ownerGroups.has(owner)) {
        ownerGroups.set(owner, {
          firstPosition: semanticPosition,
          stableId,
          representations: [],
        });
      } else {
        observeStructure(diagnostics, "duplicate-owner-candidates-observed");
      }
      const ownerGroup = ownerGroups.get(owner);
      for (const markdown of messageRepresentations(message, diagnostics)) {
        ownerGroup.representations.push({ stableId, role, markdown, semanticPosition });
      }
    });
    observeStructure(diagnostics, "dom-message-owners-observed", ownerGroups.size);

    const ownerRecords = [];
    for (const ownerGroup of ownerGroups.values()) {
      const unique = [];
      const signatures = new Set();
      for (const representation of ownerGroup.representations) {
        const signature = `${representation.role}\u0000${representation.markdown}`;
        if (signatures.has(signature)) {
          observeStructure(diagnostics, "duplicate-semantic-representations-collapsed");
          observeStructure(diagnostics, "same-dom-owner-representations-collapsed");
          continue;
        }
        signatures.add(signature);
        unique.push(representation);
      }
      if (new Set(unique.map((item) => item.role)).size > 1) {
        conflictStructure(diagnostics, "stable-owner-role-conflicts");
      }
      if (new Set(unique.map((item) => item.markdown)).size > 1) {
        conflictStructure(diagnostics, "stable-owner-content-conflicts");
      }
      if (unique.length > 1) {
        conflictStructure(diagnostics, "ambiguous-stable-message-owners");
      }
      if (unique.length > 0) {
        ownerRecords.push({
          ...unique[0],
          semanticPosition: ownerGroup.firstPosition,
        });
      }
    }

    const stableGroups = new Map();
    for (const record of ownerRecords) {
      const key = record.stableId
        ? `stable:${record.stableId}`
        : `unstable:${record.semanticPosition}`;
      if (!stableGroups.has(key)) stableGroups.set(key, []);
      else if (record.stableId) {
        observeStructure(diagnostics, "distinct-dom-owners-sharing-stable-id");
      }
      stableGroups.get(key).push(record);
    }
    observeStructure(diagnostics, "stable-message-owners-observed", stableGroups.size);

    const messages = [];
    for (const group of stableGroups.values()) {
      const unique = [];
      const signatures = new Set();
      for (const representation of group) {
        const signature = `${representation.role}\u0000${representation.markdown}`;
        if (signatures.has(signature)) {
          observeStructure(diagnostics, "duplicate-semantic-representations-collapsed");
          observeStructure(diagnostics, "same-stable-id-owner-records-collapsed");
          continue;
        }
        signatures.add(signature);
        unique.push(representation);
      }
      if (new Set(unique.map((item) => item.role)).size > 1) {
        conflictStructure(diagnostics, "stable-owner-role-conflicts");
      }
      if (new Set(unique.map((item) => item.markdown)).size > 1) {
        conflictStructure(diagnostics, "stable-owner-content-conflicts");
      }
      if (unique.length > 1) {
        conflictStructure(diagnostics, "ambiguous-stable-message-owners");
      }
      if (unique.length > 0) {
        const { stableId, role, markdown } = unique[0];
        messages.push({ stableId, role, markdown });
      }
    }
    return {
      messages,
      structureDiagnostics: diagnostics,
      streaming: Boolean(
        documentValue.querySelector('[data-testid="stop-button"]') ||
          documentValue.querySelector('[data-is-streaming="true"]'),
      ),
    };
  }

  function findScrollContainer(documentValue) {
    const messages = Array.from(documentValue.querySelectorAll(MESSAGE_SELECTOR));
    if (messages.length === 0) return null;
    const last = messages.at(-1);
    let candidate = messages[0].parentElement;
    while (candidate) {
      const containsLast = candidate.contains?.(last) !== false;
      const scrollable = candidate.scrollHeight > candidate.clientHeight + 1;
      const overflow = globalThis.getComputedStyle?.(candidate)?.overflowY || "";
      if (containsLast && scrollable && /auto|scroll|overlay/.test(overflow)) return candidate;
      candidate = candidate.parentElement;
    }
    return documentValue.scrollingElement || documentValue.documentElement || null;
  }

  function normalizedRole(value) {
    return value === "user" || value === "assistant" ? value : "other";
  }

  function frozenRoleCounts(value) {
    return Object.freeze({
      user: Number(value?.user || 0),
      assistant: Number(value?.assistant || 0),
      other: Number(value?.other || 0),
    });
  }

  function freezeFinalMessages(messages) {
    return Object.freeze(
      messages.map((message) =>
        Object.freeze({
          stableId: message.stableId || null,
          role: normalizedRole(message.role),
          markdown: String(message.markdown || ""),
        }),
      ),
    );
  }

  function transcriptFraming(markdown) {
    const roleHeadingCounts = { user: 0, assistant: 0, other: 0 };
    const roleOrdinals = { user: [], assistant: [], other: [] };
    const roleSequence = [];
    let fence = null;
    for (const rawLine of String(markdown || "").split("\n")) {
      const line = rawLine.replace(/\r$/, "");
      const fenceMatch = line.match(/^ {0,3}(`{3,}|~{3,})/);
      if (fence) {
        if (
          fenceMatch &&
          fenceMatch[1][0] === fence.marker &&
          fenceMatch[1].length >= fence.length
        ) {
          fence = null;
        }
        continue;
      }
      if (fenceMatch) {
        fence = { marker: fenceMatch[1][0], length: fenceMatch[1].length };
        continue;
      }
      const heading = line.match(/^## (User|Assistant|Other) (\d+)$/);
      if (!heading) continue;
      const role = heading[1].toLowerCase();
      const ordinal = Number(heading[2]);
      roleHeadingCounts[role] += 1;
      roleOrdinals[role].push(ordinal);
      roleSequence.push(`${role}:${ordinal}`);
    }
    return {
      fenceBalanced: fence === null,
      roleHeadingCounts,
      roleOrdinals,
      roleSequence,
      sectionCount: Object.values(roleHeadingCounts).reduce(
        (total, count) => total + count,
        0,
      ),
    };
  }

  function renderFinalizedTranscript(conversationTitle, messages) {
    const generatedRoleHeadingCounts = { user: 0, assistant: 0, other: 0 };
    const embeddedWrapperHeadingCounts = { user: 0, assistant: 0, other: 0 };
    const generatedRoleSequence = [];
    let unbalancedMessageMarkdownFenceCount = 0;
    const sections = messages.map((message) => {
      generatedRoleHeadingCounts[message.role] += 1;
      const ordinal = generatedRoleHeadingCounts[message.role];
      generatedRoleSequence.push(`${message.role}:${ordinal}`);
      const bodyFraming = transcriptFraming(message.markdown);
      for (const role of ["user", "assistant", "other"]) {
        embeddedWrapperHeadingCounts[role] += bodyFraming.roleHeadingCounts[role];
      }
      if (!bodyFraming.fenceBalanced) unbalancedMessageMarkdownFenceCount += 1;
      const label =
        message.role === "user" ? "User" : message.role === "assistant" ? "Assistant" : "Other";
      return `## ${label} ${ordinal}\n\n${message.markdown}`;
    });
    const text =
      `# ChatGPT Conversation: ${conversationTitle}\n\n${sections.join("\n\n")}`.trimEnd() +
      "\n";
    const framing = transcriptFraming(text);
    const embeddedWrapperHeadingCount = Object.values(embeddedWrapperHeadingCounts).reduce(
      (total, count) => total + count,
      0,
    );
    return Object.freeze({
      text,
      manifest: Object.freeze({
        sectionCount: framing.sectionCount,
        generatedSectionCount: sections.length,
        roleHeadingCounts: frozenRoleCounts(framing.roleHeadingCounts),
        generatedRoleHeadingCounts: frozenRoleCounts(generatedRoleHeadingCounts),
        embeddedWrapperHeadingCount,
        embeddedWrapperHeadingCounts: frozenRoleCounts(embeddedWrapperHeadingCounts),
        unbalancedMessageMarkdownFenceCount,
        roleSequence: Object.freeze([...framing.roleSequence]),
        generatedRoleSequence: Object.freeze([...generatedRoleSequence]),
        roleOrdinals: Object.freeze({
          user: Object.freeze([...framing.roleOrdinals.user]),
          assistant: Object.freeze([...framing.roleOrdinals.assistant]),
          other: Object.freeze([...framing.roleOrdinals.other]),
        }),
      }),
    });
  }

  function validateFinalizedSequence(messages, renderManifest, declared = {}) {
    const failureCounts = Object.fromEntries(
      SEQUENCE_INVARIANT_CATEGORY_NAMES.map((name) => [name, 0]),
    );
    const computedRoleCounts = { user: 0, assistant: 0, other: 0 };
    const expectedRoleSequence = messages.map((message) => {
      const role = normalizedRole(message.role);
      computedRoleCounts[role] += 1;
      return `${role}:${computedRoleCounts[role]}`;
    });
    const declaredMessageCount = Number(declared.messageCount ?? messages.length);
    const declaredRoleCounts = frozenRoleCounts(declared.roleCounts || computedRoleCounts);
    const stableIds = messages.map((message) => message.stableId).filter(Boolean);
    const uniqueStableIds = new Set(stableIds);
    const duplicateFinalIdCount = stableIds.length - uniqueStableIds.size;

    function fail(category) {
      failureCounts[category] = 1;
    }

    if (duplicateFinalIdCount > 0) fail("duplicate-stable-message");
    if (declaredMessageCount !== messages.length) fail("message-count-mismatch");
    const declaredRoleSum =
      declaredRoleCounts.user + declaredRoleCounts.assistant + declaredRoleCounts.other;
    if (
      declaredRoleSum !== declaredMessageCount ||
      ["user", "assistant", "other"].some(
        (role) => declaredRoleCounts[role] !== computedRoleCounts[role],
      )
    ) {
      fail("role-count-mismatch");
    }
    if (
      Number(renderManifest?.generatedSectionCount) !== messages.length ||
      Number(renderManifest?.sectionCount) !== messages.length
    ) {
      fail("transcript-section-mismatch");
    }
    if (
      ["user", "assistant", "other"].some(
        (role) =>
          Number(renderManifest?.generatedRoleHeadingCounts?.[role] ?? -1) !==
            computedRoleCounts[role] ||
          Number(renderManifest?.roleHeadingCounts?.[role] ?? -1) !== computedRoleCounts[role],
      )
    ) {
      fail("transcript-role-heading-mismatch");
    }
    if (Number(renderManifest?.embeddedWrapperHeadingCount || 0) > 0) {
      fail("embedded-transcript-wrapper-heading");
    }
    if (Number(renderManifest?.unbalancedMessageMarkdownFenceCount || 0) > 0) {
      fail("unbalanced-message-markdown-fence");
    }
    if (
      ["user", "assistant", "other"].some((role) => {
        const ordinals = Array.from(renderManifest?.roleOrdinals?.[role] || []);
        return (
          ordinals.length !== computedRoleCounts[role] ||
          ordinals.some((ordinal, index) => ordinal !== index + 1)
        );
      })
    ) {
      fail("role-ordinal-mismatch");
    }
    if (
      [renderManifest?.generatedRoleSequence, renderManifest?.roleSequence].some(
        (sequence) =>
          !Array.isArray(sequence) ||
          sequence.length !== expectedRoleSequence.length ||
          sequence.some((item, index) => item !== expectedRoleSequence[index]),
      )
    ) {
      fail("emitted-sequence-mismatch");
    }
    const specificFailureCount = SEQUENCE_INVARIANT_CATEGORY_NAMES.filter(
      (name) => name !== "emitted-sequence-mismatch",
    ).reduce((total, name) => total + failureCounts[name], 0);
    if (specificFailureCount > 0) fail("emitted-sequence-mismatch");

    return Object.freeze({
      valid: failureCounts["emitted-sequence-mismatch"] === 0,
      uniqueReconciledIdCount: uniqueStableIds.size,
      finalMessageArrayCount: messages.length,
      declaredMessageCount,
      computedRoleCounts: frozenRoleCounts(computedRoleCounts),
      transcriptSectionCount: Number(renderManifest?.sectionCount || 0),
      generatedTranscriptSectionCount: Number(renderManifest?.generatedSectionCount || 0),
      transcriptRoleHeadingCounts: frozenRoleCounts(renderManifest?.roleHeadingCounts),
      generatedTranscriptRoleHeadingCounts: frozenRoleCounts(
        renderManifest?.generatedRoleHeadingCounts,
      ),
      embeddedTranscriptWrapperHeadingCount: Number(
        renderManifest?.embeddedWrapperHeadingCount || 0,
      ),
      unbalancedMessageMarkdownFenceCount: Number(
        renderManifest?.unbalancedMessageMarkdownFenceCount || 0,
      ),
      duplicateFinalIdCount,
      invariantFailureCategoryCounts: Object.freeze(failureCounts),
    });
  }

  function finalizeMessageSequence(conversationTitle, messages, declared = {}) {
    const finalMessages = freezeFinalMessages(messages);
    const rendered = renderFinalizedTranscript(conversationTitle, finalMessages);
    const sequenceDiagnostics = validateFinalizedSequence(
      finalMessages,
      rendered.manifest,
      declared,
    );
    return Object.freeze({
      messages: finalMessages,
      transcript: rendered.text,
      messageCount: finalMessages.length,
      roleCounts: sequenceDiagnostics.computedRoleCounts,
      renderManifest: rendered.manifest,
      sequenceDiagnostics,
    });
  }

  function transcriptFromMessages(conversationTitle, messages) {
    return finalizeMessageSequence(conversationTitle, messages).transcript;
  }

  function transcript(documentValue, urlValue) {
    if (!detect(documentValue, urlValue)) {
      throw new Error("This is not a supported ChatGPT conversation page.");
    }
    return transcriptFromMessages(title(documentValue), extractMessages(documentValue));
  }

  function capture(documentValue, urlValue) {
    if (!detect(documentValue, urlValue)) {
      throw new Error("This is not a supported ChatGPT conversation page.");
    }
    const messages = extractMessages(documentValue);
    return captureFromMessages(documentValue, urlValue, messages, {
      captureScope: "currently-loaded-dom",
      completenessStatus: "unknown",
      collectionMethod: "dom-snapshot",
      completenessBasis: "loaded-dom-only",
    });
  }

  function captureFromMessages(documentValue, urlValue, messages, coverage) {
    const finalized = finalizeMessageSequence(title(documentValue), messages);
    return captureFromFinalized(documentValue, urlValue, finalized, coverage);
  }

  function captureFromFinalized(documentValue, urlValue, finalized, coverage) {
    const id = conversationId(urlValue);
    const conversationTitle = title(documentValue);
    if (!Object.isFrozen(finalized?.messages)) {
      throw new Error("Final message sequence must be frozen before capture assembly.");
    }
    if (
      finalized?.sequenceDiagnostics?.valid !== true &&
      coverage?.completenessStatus === "reachable"
    ) {
      throw new Error(
        "A capture with failed final-sequence invariants cannot be classified as reachable.",
      );
    }
    const captureCoverage = Object.freeze({
      ...coverage,
      messageCount: finalized.messageCount,
      roleCounts: finalized.roleCounts,
    });
    return Object.freeze({
      product: "ChatGPT",
      externalConversationId: id,
      title: conversationTitle,
      sourceLocator: sanitizeLocator(urlValue),
      originalName: sanitizeFilename(conversationTitle, id),
      transcript: finalized.transcript,
      messageCount: finalized.messageCount,
      roleCounts: finalized.roleCounts,
      messageScope: coverage.captureScope,
      coverage: captureCoverage,
    });
  }

  return {
    ADAPTER_VERSION,
    capture,
    captureFromFinalized,
    captureFromMessages,
    conversationId,
    detect,
    extractMessageWindow,
    extractMessages,
    finalizeMessageSequence,
    findScrollContainer,
    messageMarkdown,
    normalizeMarkdown,
    sanitizeFilename,
    sanitizeLocator,
    title,
    transcript,
    transcriptFromMessages,
    stableMessageId,
    stableMessageOwner,
    validateFinalizedSequence,
    SEQUENCE_INVARIANT_CATEGORY_NAMES,
    STRUCTURE_CATEGORY_NAMES,
  };
});

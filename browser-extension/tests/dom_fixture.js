"use strict";

const fs = require("node:fs");

class FixtureNode {
  constructor(nodeType, tagName = "", attributes = {}, text = "") {
    this.nodeType = nodeType;
    this.tagName = tagName;
    this.attributes = attributes;
    this._text = text;
    this.childNodes = [];
    this.parentElement = null;
  }

  get children() {
    return this.childNodes.filter((child) => child.nodeType === 1);
  }

  get textContent() {
    return this.nodeType === 3
      ? this._text
      : this.childNodes.map((child) => child.textContent).join("");
  }

  getAttribute(name) {
    return Object.hasOwn(this.attributes, name) ? this.attributes[name] : null;
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }

  querySelectorAll(selector) {
    const selectors = selector.split(",").map((item) => item.trim());
    const matches = [];
    function visit(node) {
      for (const child of node.children) {
        if (selectors.some((item) => matchesSelector(child, item))) matches.push(child);
        visit(child);
      }
    }
    visit(this);
    return matches;
  }

  closest(selector) {
    let node = this;
    while (node) {
      if (node.nodeType === 1 && matchesSelector(node, selector)) return node;
      node = node.parentElement;
    }
    return null;
  }

  contains(candidate) {
    if (this === candidate) return true;
    return this.children.some((child) => child.contains(candidate));
  }
}

function matchesSelector(node, selector) {
  if (selector.startsWith(".")) {
    return (node.getAttribute("class") || "").split(/\s+/).includes(selector.slice(1));
  }
  const wordAttribute = selector.match(/^\[([^=~]+)~="([^"]+)"\]$/);
  if (wordAttribute) {
    return (node.getAttribute(wordAttribute[1]) || "")
      .split(/\s+/)
      .includes(wordAttribute[2]);
  }
  const exactAttribute = selector.match(/^\[([^=]+)="([^"]+)"\]$/);
  if (exactAttribute) return node.getAttribute(exactAttribute[1]) === exactAttribute[2];
  const presentAttribute = selector.match(/^\[([^\]]+)\]$/);
  if (presentAttribute) return node.getAttribute(presentAttribute[1]) !== null;
  return node.tagName === selector.toUpperCase();
}

function parseFixture(path) {
  const html = fs.readFileSync(path, "utf8");
  const document = new FixtureNode(9, "DOCUMENT");
  const stack = [document];
  const tokens = html.match(/<!--[\s\S]*?-->|<![^>]+>|<\/?[^>]+>|[^<]+/g) || [];
  for (const token of tokens) {
    if (token.startsWith("<!--") || token.startsWith("<!")) continue;
    if (token.startsWith("</")) {
      stack.pop();
      continue;
    }
    if (token.startsWith("<")) {
      const match = token.match(/^<([A-Za-z0-9]+)([^>]*)>/);
      if (!match) continue;
      const attributes = {};
      for (const attribute of match[2].matchAll(/([A-Za-z0-9_-]+)(?:="([^"]*)")?/g)) {
        attributes[attribute[1]] = attribute[2] || "";
      }
      const node = new FixtureNode(1, match[1].toUpperCase(), attributes);
      node.parentElement = stack.at(-1).nodeType === 1 ? stack.at(-1) : null;
      stack.at(-1).childNodes.push(node);
      if (!/^(BR|HR|IMG|INPUT|META|LINK)$/.test(node.tagName) && !token.endsWith("/>")) {
        stack.push(node);
      }
      continue;
    }
    const text = new FixtureNode(3, "", {}, token);
    text.parentElement = stack.at(-1).nodeType === 1 ? stack.at(-1) : null;
    stack.at(-1).childNodes.push(text);
  }
  document.title = document.querySelector("title")?.textContent.trim() || "";
  return document;
}

module.exports = { parseFixture };

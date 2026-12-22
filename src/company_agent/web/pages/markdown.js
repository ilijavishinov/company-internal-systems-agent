// Shows Markdown as page elements. It never uses innerHTML and never creates images, so text from
// a model, a file or the web cannot run code or load anything.

export function element(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

const INLINE = /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>)\]]+[^\s<>)\].,;:!?])|(?<![\w*])\*([^*\s][^*]*)\*(?![\w*])/g;

function inline(text) {
  const parts = [];
  let end = 0;
  for (const match of text.matchAll(INLINE)) {
    parts.push(text.slice(end, match.index));
    end = match.index + match[0].length;
    const [, bold, code, label, target, address, italic] = match;
    if (bold) parts.push(element("strong", {}, ...inline(bold)));
    else if (code) parts.push(element("code", {}, code));
    else if (italic) parts.push(element("em", {}, italic));
    else parts.push(element("a", { href: target ?? address, target: "_blank", rel: "noopener noreferrer" }, label ?? address));
  }
  parts.push(text.slice(end));
  return parts.filter((part) => part !== "");
}

const cells = (line) => line.trim().replace(/^\||\|$/g, "").split("|").map((cell) => cell.trim());
const isItem = (line) => /^\s*([-*]|\d+[.)])\s+/.test(line);
const isRule = (line) => /^\s*\|?[\s:|-]*-[\s:|-]*\|?\s*$/.test(line) && line.includes("|");

function list(lines) {
  const indent = (line) => line.match(/^\s*/)[0].length;
  const base = indent(lines[0]);
  const node = element(/^\s*\d/.test(lines[0]) ? "ol" : "ul");
  if (node.tagName === "OL") node.start = parseInt(lines[0], 10);
  let nested = [];
  const close = () => {
    if (nested.length) node.lastChild.append(list(nested));
    nested = [];
  };
  for (const line of lines) {
    if (indent(line) > base && node.lastChild) {
      nested.push(line);
    } else {
      close();
      node.append(element("li", {}, ...inline(line.replace(/^\s*([-*]|\d+[.)])\s+/, ""))));
    }
  }
  close();
  return node;
}

export function markdown(text) {
  const root = document.createDocumentFragment();
  const lines = text.split("\n");
  let at = 0;
  const take = (test) => {
    const taken = [];
    while (at < lines.length && test(lines[at])) taken.push(lines[at++]);
    return taken;
  };
  while (at < lines.length) {
    const line = lines[at];
    if (!line.trim()) {
      at++;
    } else if (line.startsWith("```")) {
      at++;
      const code = take((next) => !next.startsWith("```"));
      at++;
      root.append(element("pre", {}, element("code", {}, code.join("\n"))));
    } else if (/^#{1,6}\s/.test(line)) {
      const level = Math.min(4, Math.max(2, line.match(/^#+/)[0].length));
      root.append(element(`h${level}`, {}, ...inline(line.replace(/^#+\s+/, ""))));
      at++;
    } else if (line.includes("|") && at + 1 < lines.length && isRule(lines[at + 1])) {
      const head = cells(line);
      at += 2;
      const rows = take((next) => next.includes("|") && next.trim());
      root.append(
        element("div", { className: "table" }, element("table", {},
          element("thead", {}, element("tr", {}, ...head.map((cell) => element("th", {}, ...inline(cell))))),
          element("tbody", {}, ...rows.map((row) => element("tr", {}, ...cells(row).map((cell) => element("td", {}, ...inline(cell)))))),
        )),
      );
    } else if (isItem(line)) {
      root.append(list(take((next) => isItem(next))));
    } else if (/^\s*([-*_])\1{2,}\s*$/.test(line)) {
      at++;
    } else {
      const first = at;
      const paragraph = take((next) => next.trim() && !isItem(next) && !/^(#{1,6}\s|```)/.test(next) && !(at > first && isRule(lines[at + 1] ?? "")));
      root.append(element("p", {}, ...inline(paragraph.join("\n"))));
    }
  }
  return root;
}

// A small, safe Markdown renderer for the built-in guide (README.md + docs/*.md).
// Everything is HTML-escaped first; only the constructs below produce markup:
// headings, paragraphs, **bold**, *italic*, `code`, ```fenced code```, lists
// (nested, with code blocks inside), tables, block quotes (> **Warning** ...),
// links, images from docs/img, <kbd>, horizontal rules.
import { esc } from "./ui.js";

// Heading anchors follow the rule of GitHub and of the VS Code preview (lower case, punctuation
// dropped, every space a hyphen, "-1", "-2" for repeats), so a link like 03_SENSORS.md#section-1
// works the same in this GUI and when the .md files are read anywhere else.
function slug(text, used) {
  let s = text.toLowerCase().replace(/<[^>]+>/g, "").trim().replace(/[^\p{L}\p{M}\p{N}_\- ]/gu, "").replace(/ /g, "-") || "section";
  const base = s;
  let k = 1;
  while (used.has(s)) s = base + "-" + k++;
  used.add(s);
  return s;
}

/** rendered inline HTML -> the bare text of it (what esc() made is turned back, "&amp;" last) */
function plainText(html) {
  return html.replace(/<[^>]+>/g, "").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
}

function inline(src) {
  const keep = [];
  const stash = html => { keep.push(html); return "\u0000" + (keep.length - 1) + "\u0000"; };
  let s = String(src);
  // code spans first: nothing inside them is formatted
  s = s.replace(/(`+)([\s\S]*?[^`]?)\1(?!`)/g, (m, ticks, code) => stash(`<code>${esc(code.replace(/^ | $/g, ""))}</code>`));
  s = esc(s);
  s = s.replace(/&lt;kbd&gt;([\s\S]*?)&lt;\/kbd&gt;/g, (m, k) => stash(`<kbd>${k}</kbd>`));
  s = s.replace(/&lt;br\s*\/?&gt;/g, "<br>");
  // images
  s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (m, alt, url) => {
    const mm = /^(?:\.\/)?(?:docs\/)?img\/([A-Za-z0-9_.-]+\.(?:png|jpg|jpeg|gif|svg|webp))$/.exec(url);
    return mm ? stash(`<img src="/docs/img/${mm[1]}" alt="${alt}" loading="lazy">`) : alt;
  });
  // links
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, text, url) => {
    url = url.replace(/&amp;/g, "&");
    let mm;
    if ((mm = /^(?:\.\/|\.\.\/)?(?:docs\/)?([A-Za-z0-9_.-]+\.md)(#[A-Za-z0-9_\-.%]+)?$/.exec(url))) {
      return stash(`<a href="#/guide/${encodeURIComponent(mm[1])}" data-doc="${esc(mm[1])}" data-anchor="${esc((mm[2] || "").slice(1))}">`) + text + stash("</a>");
    }
    if ((mm = /^#(.+)$/.exec(url))) return stash(`<a href="#" data-anchor="${esc(mm[1])}">`) + text + stash("</a>");
    if ((mm = /^gui:([a-z]+)$/.exec(url))) return stash(`<a href="#/${mm[1]}">`) + text + stash("</a>");
    if (/^https?:\/\//.test(url)) return stash(`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">`) + text + stash("</a>");
    return text;
  });
  // Emphasis may run over a line break inside a paragraph (the .md files are wrapped at about
  // 100 characters), exactly as on GitHub. It can never cross a blank line: this function only
  // ever gets one paragraph, one list item or one table cell.
  s = s.replace(/\*\*([^*]+?)\*\*/g, "<b>$1</b>");
  s = s.replace(/(^|[\s(>])\*([^*\s][^*]*?)\*(?=[\s).,;:!?]|$)/g, "$1<i>$2</i>");
  s = s.replace(/(^|[\s(>])_([^_\s][^_]*?)_(?=[\s).,;:!?]|$)/g, "$1<i>$2</i>");
  s = s.replace(/~~([^~]+?)~~/g, "<s>$1</s>");
  s = s.replace(/ {2,}\n|\\\n/g, "<br>");
  // eslint-disable-next-line no-control-regex
  let prev;
  do { prev = s; s = s.replace(/\u0000(\d+)\u0000/g, (m, i) => keep[Number(i)]); } while (s !== prev);
  return s;
}

const RE_LIST = /^(\s*)([-*+]|\d{1,3}[.)])\s+(.*)$/;
const RE_FENCE = /^(\s*)(```+|~~~+)\s*([A-Za-z0-9_+-]*)\s*$/;
const RE_TABLE_SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

function splitRow(line) {
  let s = line.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
  const cells = [];
  let cur = "", code = false;
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (ch === "`") code = !code;
    if (ch === "\\" && s[i + 1] === "|") { cur += "|"; i++; continue; }
    if (ch === "|" && !code) { cells.push(cur.trim()); cur = ""; continue; }
    cur += ch;
  }
  cells.push(cur.trim());
  return cells;
}

function blocks(lines, ctx) {
  let out = "";
  let i = 0;
  const n = lines.length;
  while (i < n) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    let m;
    // fenced code
    if ((m = RE_FENCE.exec(line))) {
      const fence = m[2], indent = m[1].length, lang = m[3];
      const body = [];
      i++;
      while (i < n && !(lines[i].trim().startsWith(fence[0].repeat(fence.length)) && /^\s*(```+|~~~+)\s*$/.test(lines[i]))) {
        body.push(lines[i].slice(Math.min(indent, lines[i].length - lines[i].trimStart().length)));
        i++;
      }
      i++;
      const text = body.join("\n");
      const shell = /^(bash|sh|shell|console|terminal)$/.test(lang);
      const copy = shell ? text.split("\n").filter(l => l.trim() && !l.trim().startsWith("#")).map(l => l.replace(/^\s*\$ /, "")).join("\n") : text;
      const htmlBody = shell
        ? text.split("\n").map(l => /^\s*#/.test(l) ? `<span class="cm">${esc(l)}</span>` : /^\s*\$ /.test(l) ? `<span class="ps">$ </span>${esc(l.replace(/^\s*\$ /, ""))}` : esc(l)).join("\n")
        : esc(text);
      out += `<div class="term-wrap"><pre${shell ? ' class="term"' : ""}><code>${htmlBody}</code></pre><button class="btn sm ghost copy" data-copy="${esc(copy)}">Copy</button></div>`;
      continue;
    }
    // heading
    if ((m = /^(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line))) {
      const level = m[1].length;
      const html = inline(m[2]);
      const id = slug(m[2], ctx.used);
      if (level >= 2 && level <= 3) ctx.toc.push({ level, id, text: plainText(html) });
      out += `<h${level} id="${id}">${html}</h${level}>`;
      i++;
      continue;
    }
    // horizontal rule
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { out += "<hr>"; i++; continue; }
    // block quote
    if (/^\s*>/.test(line)) {
      const body = [];
      while (i < n && /^\s*>/.test(lines[i])) { body.push(lines[i].replace(/^\s*>\s?/, "")); i++; }
      let cls = "";
      const first = (body[0] || "").trim();
      if (/^\[!(WARNING|IMPORTANT)\]/i.test(first) || /^\*\*(warning|important|careful)/i.test(first)) cls = "warn";
      else if (/^\[!(CAUTION|DANGER)\]/i.test(first) || /^\*\*(danger|stop|never)/i.test(first)) cls = "danger";
      if (/^\[![A-Z]+\]\s*$/i.test(first)) body.shift(); else body[0] = body[0].replace(/^\[![A-Z]+\]\s*/i, "");
      out += `<blockquote${cls ? ` class="${cls}"` : ""}>${blocks(body, ctx)}</blockquote>`;
      continue;
    }
    // table
    if (line.includes("|") && i + 1 < n && RE_TABLE_SEP.test(lines[i + 1]) && lines[i + 1].includes("-")) {
      const head = splitRow(line);
      const align = splitRow(lines[i + 1]).map(c => /^:-+:$/.test(c) ? "center" : /-+:$/.test(c) ? "right" : "");
      i += 2;
      let rows = "";
      while (i < n && lines[i].trim() && lines[i].includes("|")) {
        const cells = splitRow(lines[i]);
        rows += "<tr>" + head.map((h, k) => `<td${align[k] ? ` style="text-align:${align[k]}"` : ""}>${inline(cells[k] || "")}</td>`).join("") + "</tr>";
        i++;
      }
      out += `<table><thead><tr>${head.map((h, k) => `<th${align[k] ? ` style="text-align:${align[k]}"` : ""}>${inline(h)}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table>`;
      continue;
    }
    // list
    if ((m = RE_LIST.exec(line))) {
      const baseIndent = m[1].length;
      const ordered = /\d/.test(m[2]);
      const start = ordered ? parseInt(m[2], 10) : 1;
      const items = [];
      let cur = null;
      while (i < n) {
        const l = lines[i];
        const lm = RE_LIST.exec(l);
        if (lm && lm[1].length === baseIndent && (/\d/.test(lm[2]) === ordered)) {
          cur = { content: lm[1].length + lm[2].length + 1, lines: [lm[3]] };
          items.push(cur);
          i++;
          continue;
        }
        if (!l.trim()) {
          // a blank line stays inside the item only if more indented text follows
          let k = i + 1;
          while (k < n && !lines[k].trim()) k++;
          if (k < n && cur && (lines[k].length - lines[k].trimStart().length) > baseIndent) { cur.lines.push(""); i++; continue; }
          break;
        }
        const ind = l.length - l.trimStart().length;
        if (cur && ind > baseIndent) { cur.lines.push(l.slice(Math.min(ind, cur.content))); i++; continue; }
        if (cur && !lm && !RE_FENCE.test(l) && !/^\s*(#{1,6}\s|>)/.test(l) && cur.lines[cur.lines.length - 1] !== "") { cur.lines.push(l.trim()); i++; continue; }
        break;
      }
      const body = items.map(it => {
        let first = it.lines[0];
        let box = "";
        const cb = /^\[( |x|X)\]\s+(.*)$/.exec(first);
        if (cb) { box = `<input type="checkbox" disabled${cb[1] !== " " ? " checked" : ""}> `; it.lines[0] = cb[2]; }
        let html = blocks(it.lines, ctx);
        const single = /^<p>([\s\S]*)<\/p>$/.exec(html);
        if (single && !single[1].includes("<p>")) html = single[1];
        else html = html.replace(/^<p>([\s\S]*?)<\/p>/, "$1");
        return `<li${box ? ' style="list-style:none;margin-left:-20px"' : ""}>${box}${html}</li>`;
      }).join("");
      out += ordered ? `<ol${start !== 1 ? ` start="${start}"` : ""}>${body}</ol>` : `<ul>${body}</ul>`;
      continue;
    }
    // paragraph
    const para = [line.trim()];
    i++;
    while (i < n && lines[i].trim() && !RE_FENCE.test(lines[i]) && !/^(#{1,6}\s|\s*>)/.test(lines[i]) && !RE_LIST.test(lines[i]) &&
      !(lines[i].includes("|") && i + 1 < n && RE_TABLE_SEP.test(lines[i + 1])) && !/^\s*([-*_])(\s*\1){2,}\s*$/.test(lines[i])) {
      para.push(lines[i].replace(/^\s+/, ""));
      i++;
    }
    out += `<p>${inline(para.join("\n"))}</p>`;
  }
  return out;
}

/** -> {html, toc:[{level,id,text}], title} */
export function renderMarkdown(src) {
  const ctx = { toc: [], used: new Set() };
  const lines = String(src || "").replace(/\r\n?/g, "\n").replace(/\t/g, "    ").split("\n");
  const html = blocks(lines, ctx);
  const t = /^#\s+(.*)$/m.exec(src || "");
  return { html, toc: ctx.toc, title: t ? t[1].trim() : "" };
}

// Guide: the README and docs/*.md of this folder, readable inside the GUI.
import { $, $$, esc, setHTML } from "../ui.js";
import { renderMarkdown } from "../markdown.js";

let rootEl = null;
let ctxRef = null;
let docs = [];
let cur = null;
let pendingAnchor = null;
let index = null;            // search index: [{doc, title, id, heading, text}]
let scrollBound = null;
const cache = {};

async function text(name) {
  if (cache[name] === undefined) {
    try { cache[name] = (await ctxRef.get("/api/doc?name=" + encodeURIComponent(name))).text; }
    catch (e) { return "# This page could not be opened\n\n" + e.message; }
  }
  return cache[name];
}

function renderList() {
  setHTML($("#gList", rootEl), docs.map(d =>
    `<a class="it ${d.name === cur ? "on" : ""}" href="#/guide/${encodeURIComponent(d.name)}" style="text-decoration:none"><span>${esc(d.title)}</span></a>`).join(""));
}

function scrollToAnchor(id, smooth = true) {
  if (!rootEl) return;
  const main = $("#main");
  if (!id) { main.scrollTop = 0; return; }
  let el = null;
  try { el = $("#gDoc", rootEl).querySelector("#" + CSS.escape(decodeURIComponent(id))); } catch (e) { el = null; }
  if (el) el.scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "start" });
}

function markToc() {
  if (!rootEl) return;
  const heads = $$("#gDoc h2[id], #gDoc h3[id]", rootEl);
  const top = $("#main").getBoundingClientRect().top + 24;
  let on = null;
  for (const h of heads) { if (h.getBoundingClientRect().top <= top) on = h.id; else break; }
  let mark = null;
  for (const a of $$("#gToc a", rootEl)) { const hit = a.dataset.anchor === on; a.classList.toggle("on", hit); if (hit) mark = a; }
  // keep the marked line inside the contents column: the column scrolls by itself, the page does not move
  const box = $("#gFill", rootEl);
  if (mark && box && box.scrollHeight > box.clientHeight + 1) {
    const b = box.getBoundingClientRect(), m = mark.getBoundingClientRect();
    if (m.top < b.top + 4) box.scrollTop += m.top - b.top - 28;
    else if (m.bottom > b.bottom - 4) box.scrollTop += m.bottom - b.bottom + 28;
  }
}

async function open(name, anchor) {
  if (!rootEl) return;
  if (!docs.find(d => d.name === name)) name = docs.length ? docs[0].name : null;
  if (!name) {
    cur = null;
    renderList();
    setHTML($("#gDoc", rootEl), `<div class="empty"><div>No guide files were found.<br><span class="small">They belong in <code>README.md</code> and <code>docs/*.md</code> of this folder.</span></div></div>`);
    setHTML($("#gToc", rootEl), "");
    setHTML($("#gNav", rootEl), "");
    return;
  }
  const same = name === cur && $("#gDoc", rootEl).__doc === name;
  cur = name;
  renderList();
  if (!same) {
    const src = await text(name);
    if (cur !== name || !rootEl) return;
    const r = renderMarkdown(src);
    const el = $("#gDoc", rootEl);
    el.__html = null;
    el.innerHTML = r.html;
    el.__doc = name;
    setHTML($("#gToc", rootEl), r.toc.length ? `<h3 style="margin:14px 0 6px">On this page</h3>` + r.toc.map(t => `<a href="#" class="l${t.level}" data-anchor="${esc(t.id)}">${esc(t.text)}</a>`).join("") : "");
    const i = docs.findIndex(d => d.name === name);
    const prev = docs[i - 1], next = docs[i + 1];
    setHTML($("#gNav", rootEl), `<div class="row mt2" style="border-top:1px solid var(--line);padding-top:14px">
      ${prev ? `<a class="btn ghost" href="#/guide/${encodeURIComponent(prev.name)}">← ${esc(prev.title)}</a>` : ""}<span class="spacer"></span>
      ${next ? `<a class="btn" href="#/guide/${encodeURIComponent(next.name)}">${esc(next.title)} →</a>` : ""}</div>`);
  }
  scrollToAnchor(anchor, same);
  markToc();
}

async function buildIndex() {
  if (index) return index;
  const out = [];
  for (const d of docs) {
    const r = renderMarkdown(await text(d.name));
    const box = document.createElement("div");
    box.innerHTML = r.html;
    let id = "", heading = d.title;
    for (const el of box.children) {
      if (/^H[1-6]$/.test(el.tagName)) { id = el.id || id; heading = el.textContent; }
      const t = el.textContent.replace(/\s+/g, " ").trim();
      if (t) out.push({ doc: d.name, title: d.title, id, heading, text: t, low: t.toLowerCase() });
    }
  }
  index = out;
  return out;
}

async function search(q) {
  const box = $("#gResults", rootEl);
  q = q.trim().toLowerCase();
  if (q.length < 2) { setHTML(box, ""); box.classList.add("hide"); return; }
  const idx = await buildIndex();
  if (!rootEl || $("#gSearch", rootEl).value.trim().toLowerCase() !== q) return;
  const seen = new Set(), hits = [];
  for (const e of idx) {
    const p = e.low.indexOf(q);
    if (p < 0) continue;
    const key = e.doc + "#" + e.id;
    if (seen.has(key)) continue;
    seen.add(key);
    const a = Math.max(0, p - 40), b = Math.min(e.text.length, p + q.length + 60);
    hits.push({ e, snip: (a ? "…" : "") + esc(e.text.slice(a, p)) + "<b>" + esc(e.text.slice(p, p + q.length)) + "</b>" + esc(e.text.slice(p + q.length, b)) + (b < e.text.length ? "…" : "") });
    if (hits.length >= 40) break;
  }
  box.classList.remove("hide");
  setHTML(box, hits.length ? hits.map(h => `<a class="it" href="#" data-doc="${esc(h.e.doc)}" data-anchor="${esc(h.e.id)}" style="display:block;text-decoration:none">
      <div class="tiny dim">${esc(h.e.title)}${h.e.heading && h.e.heading !== h.e.title ? " › " + esc(h.e.heading) : ""}</div><div class="small" style="color:var(--txt2)">${h.snip}</div></a>`).join("")
    : `<div class="small dim" style="padding:8px">Nothing found for “${esc(q)}”.</div>`);
}

function go(doc, anchor) {
  if (doc && doc !== cur) { pendingAnchor = anchor || null; ctxRef.nav("guide", doc); }
  else scrollToAnchor(anchor);
}

export default {
  id: "guide", title: "Guide",

  mount(root, ctx, arg) {
    rootEl = root; ctxRef = ctx;
    cur = null; index = null;
    root.innerHTML = `
      <div class="grid g-nav">
        <div class="card stick-nav">
          <input type="text" id="gSearch" placeholder="Search" title="Key: /" spellcheck="false" autocomplete="off">
          <div class="list fill hide" id="gResults" style="margin-top:8px;max-height:320px;border-bottom:1px solid var(--line);padding-bottom:8px"></div>
          <div class="fill" id="gFill">
            <h3 style="margin:14px 0 6px">Chapters</h3>
            <div class="list" id="gList" style="max-height:none;overflow:visible"></div>
            <div class="toc" id="gToc"></div>
          </div>
        </div>
        <div class="card doc-card"><div class="doc" id="gDoc"><div class="skeleton" style="height:22px;width:40%"></div></div><div id="gNav"></div></div>
      </div>`;
    let timer = 0;
    $("#gSearch", root).addEventListener("input", e => { clearTimeout(timer); const v = e.target.value; timer = setTimeout(() => rootEl && search(v), 160); });
    $("#gSearch", root).addEventListener("keydown", e => { if (e.key === "Escape") { e.target.value = ""; search(""); e.target.blur(); } });
    root.addEventListener("click", e => {
      const a = e.target.closest("a[data-anchor], a[data-doc]");
      if (!a || !root.contains(a)) return;
      e.preventDefault();
      go(a.dataset.doc || null, a.dataset.anchor || null);
    });
    scrollBound = () => markToc();
    $("#main").addEventListener("scroll", scrollBound, { passive: true });
    ctx.get("/api/docs").then(r => {
      if (!rootEl) return;
      docs = r.docs || [];
      open(arg || "README.md", pendingAnchor);
      pendingAnchor = null;
    }).catch(e => { if (rootEl) setHTML($("#gDoc", rootEl), `<div class="hint err">${esc(e.message)}</div>`); });
  },

  arg(arg) {
    if (!rootEl) return;
    const a = pendingAnchor;
    pendingAnchor = null;
    open(arg || "README.md", a);
  },

  unmount() {
    if (scrollBound) $("#main").removeEventListener("scroll", scrollBound);
    scrollBound = null;
    rootEl = null;
  },

  keys(ev) {
    if (ev.key === "/" && rootEl) { $("#gSearch", rootEl).focus(); return true; }
    return false;
  },
};

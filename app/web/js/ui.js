// Small DOM helpers, icons, toasts and dialogs shared by every page.

export const FINGERS = ["thumb", "index", "middle", "ring"];
// the four data colours of the fingers (the same values as --thumb ... --ring in app.css)
export const FINGER_COLOR = { thumb: "#e76624", index: "#338ced", middle: "#00a888", ring: "#9887ef" };
// colours the canvases share with the style sheet: THEME for the charts, TILE for the picture tiles
export const THEME = { acc: "#3fd6ff", ok: "#37d67a", txt: "#e4f1f8", txt2: "#96b0be", txt3: "#64808f", grid: "rgba(120,205,255,0.08)",
  gridStrong: "rgba(120,205,255,0.3)", hover: "rgba(228,241,248,0.35)", err: "#ff4757", warn: "#fbb315" };
export const TILE = { txt2: "#96b0be", txt3: "#64808f", ring: "rgba(120,205,255,0.2)", grid: "rgba(120,205,255,0.06)" };
/** canvas fonts in the typefaces of the page (the style sheet decides which ones they are) */
let family = null, mono = null;
export function uiFont(size, weight = 400) {
  if (!family) family = getComputedStyle(document.body).fontFamily || "sans-serif";
  return `${weight} ${size}px ${family}`;
}
export function monoFont(size, weight = 400) {
  if (!mono) mono = getComputedStyle(document.documentElement).getPropertyValue("--mono").trim() || "monospace";
  return `${weight} ${size}px ${mono}`;
}
export const JOINT_FINGER = ["index", "index", "index", "index", "middle", "middle", "middle", "middle",
  "ring", "ring", "ring", "ring", "thumb", "thumb", "thumb", "thumb"];

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

export function esc(s) {
  return String(s === null || s === undefined ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

/** innerHTML that is only touched when the markup really changed (keeps hover / scroll). */
export function setHTML(el, html) {
  if (!el) return false;
  if (el.__html === html) return false;
  el.__html = html;
  el.innerHTML = html;
  return true;
}
export function setText(el, text) {
  if (!el) return;
  text = String(text);
  if (el.__text !== text) { el.__text = text; el.textContent = text; }
}
export function setClass(el, cls, on) { if (el) el.classList.toggle(cls, !!on); }

const P = {
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  warn: '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
  play: '<path d="M7 4l13 8-13 8z" fill="currentColor"/>',
  pause: '<rect x="6" y="5" width="4" height="14" rx="1" fill="currentColor"/><rect x="14" y="5" width="4" height="14" rx="1" fill="currentColor"/>',
  cam: '<rect x="3" y="7" width="13" height="11" rx="2"/><path d="M16 11l5-3v9l-5-3z"/>',
  trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  dot: '<circle cx="12" cy="12" r="4" fill="currentColor"/>',
  folder: '<path d="M3 7.5V18a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1V9.5a1 1 0 0 0-1-1h-8L10 6H4a1 1 0 0 0-1 1z"/>',
  up: '<path d="M12 19V5M6 11l6-6 6 6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
};
export function icon(name, cls = "") {
  return `<svg class="ic${cls ? " " + cls : ""}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[name] || P.dot}</svg>`;
}

export const pad2 = n => String(n).padStart(2, "0");
export function fmtClock(t) {
  if (!t) return "";
  const d = new Date(t * 1000);
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
}
export function fmtDate(t) {
  if (!t) return "—";
  const d = new Date(t * 1000);
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
}
export function fmtDur(s) {
  s = Math.max(0, Math.round(s));
  if (s < 60) return s + " s";
  if (s < 3600) return Math.floor(s / 60) + " min " + pad2(s % 60) + " s";
  return Math.floor(s / 3600) + " h " + pad2(Math.floor((s % 3600) / 60)) + " min";
}
export const f2 = (v, n = 2) => (v === null || v === undefined || Number.isNaN(v)) ? "—" : Number(v).toFixed(n);
export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

const PILL = { ok: "ok", todo: "", busy: "busy", warn: "warn", error: "err", running: "ok", starting: "busy", stopping: "busy", failed: "err", exited: "", stopped: "" };
export function pill(kind, text) { return `<span class="pill ${PILL[kind] !== undefined ? PILL[kind] : kind}">${esc(text)}</span>`; }
export function dot(kind, live = false) { return `<span class="dot ${kind}${live ? " live" : ""}"></span>`; }
export function fingerTag(f) { return `<span class="tag-finger f-${f}">${f}</span>`; }

// Terminal blocks are folded away until somebody wants to see the commands. Which ones are open is
// remembered here, so a redraw of the page does not close a block the user has just opened.
const termOpen = new Set();
document.addEventListener("toggle", e => {
  const d = e.target;
  if (!d || !d.classList || !d.classList.contains("termblock")) return;
  if (d.open) termOpen.add(d.dataset.k); else termOpen.delete(d.dataset.k);
}, true);
function hash(s) {
  let h = 5381;
  for (let i = 0; i < s.length; i++) h = ((h << 5) + h + s.charCodeAt(i)) | 0;
  return (h >>> 0).toString(36);
}
/** What a person would type in a terminal for the same thing. Folded away; open = true shows it at once. */
export function termBlock(lines, label = "Terminal", open = false) {
  lines = (lines || []).filter(Boolean);
  if (!lines.length) return "";
  const body = lines.map(l => (l.startsWith("(") ? `<span class="cm">${esc(l)}</span>` : `<span class="ps">$ </span>${esc(l)}`)).join("\n");
  const text = lines.filter(l => !l.startsWith("(")).join("\n");
  const key = "t" + hash(label + "\n" + lines.join("\n"));
  return `<details class="termblock" data-k="${key}"${open || termOpen.has(key) ? " open" : ""}><summary><span>${esc(label)}</span></summary>` +
    `<div class="term-wrap"><pre class="term">${body}</pre><button class="btn sm ghost copy" data-copy="${esc(text)}">Copy</button></div></details>`;
}

export function apiAttr(action, params = {}, extra = {}) {
  let s = `data-api="${esc(action)}" data-params="${esc(JSON.stringify(params))}"`;
  if (extra.confirm) s += ` data-confirm="${esc(extra.confirm)}"`;
  if (extra.title) s += ` data-ctitle="${esc(extra.title)}"`;
  if (extra.danger) s += ` data-danger="1"`;
  if (extra.say) s += ` data-say="1"`;
  return s;
}

// ------------------------------------------------------------------ toasts
export function toast(level, text, ms) {
  const box = $("#toasts");
  const el = document.createElement("div");
  el.className = "toast " + (level || "info");
  el.innerHTML = `<div>${esc(text)}</div><button aria-label="close">×</button>`;
  const close = () => { el.classList.add("out"); setTimeout(() => el.remove(), 260); };
  el.querySelector("button").onclick = close;
  box.appendChild(el);
  while (box.children.length > 5) box.firstChild.remove();
  setTimeout(close, ms || (level === "error" ? 9000 : level === "warn" ? 7000 : 4200));
}

// ------------------------------------------------------------------ modal
let modalClose = null;
export function modal({ title, sub = "", body = "", buttons = [], wide = false, onClose = null }) {
  const root = $("#modal");
  if (modalClose) modalClose();
  root.innerHTML = "";
  const dlg = document.createElement("div");
  dlg.className = "dialog" + (wide ? " wide" : "");
  dlg.innerHTML = `<h2><span>${esc(title)}</span></h2>${sub ? `<div class="sub">${sub}</div>` : ""}<div class="dbody"></div><div class="foot"></div>`;
  const bodyEl = dlg.querySelector(".dbody");
  if (typeof body === "string") bodyEl.innerHTML = body; else bodyEl.appendChild(body);
  const foot = dlg.querySelector(".foot");
  const close = () => {
    if (modalClose !== close) return;
    modalClose = null;
    root.classList.remove("open");
    root.innerHTML = "";
    if (onClose) onClose();
  };
  for (const b of buttons) {
    const btn = document.createElement("button");
    btn.className = "btn " + (b.cls || "");
    btn.innerHTML = b.label;
    if (b.id) btn.id = b.id;
    btn.onclick = () => b.onClick ? b.onClick(close, btn) : close();
    foot.appendChild(btn);
  }
  if (!buttons.length) foot.remove();
  root.appendChild(dlg);
  root.classList.add("open");
  root.onclick = e => { if (e.target === root) close(); };
  modalClose = close;
  const first = dlg.querySelector("input, select, .btn.primary, .btn");
  if (first) setTimeout(() => first.focus(), 30);
  return { close, el: dlg, body: bodyEl, foot };
}
export const modalOpen = () => !!modalClose;
export function closeModal() { if (modalClose) modalClose(); }

export function confirmDialog(title, html, okLabel = "Yes, do it", cls = "primary") {
  return new Promise(resolve => {
    let done = false;
    modal({
      title, body: `<div class="muted">${html}</div>`,
      buttons: [
        { label: "Cancel", cls: "ghost", onClick: c => { done = true; resolve(false); c(); } },
        { label: okLabel, cls, onClick: c => { done = true; resolve(true); c(); } },
      ],
      onClose: () => { if (!done) resolve(false); },
    });
  });
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch (e) {
    const ta = document.createElement("textarea");
    ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy"); } catch (e2) { /* ignore */ }
    ta.remove();
  }
  toast("ok", "Copied to the clipboard.", 1600);
}

/** Render log rows ({i,t,s,l}) into a .log element, keeping it scrolled to the end. */
export function appendLog(el, rows, max = 1500) {
  if (!rows || !rows.length) return;
  const atEnd = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
  const frag = document.createDocumentFragment();
  for (const r of rows) {
    const d = document.createElement("div");
    if (r.l && r.l !== "info") d.className = "l-" + r.l;
    const ts = document.createElement("span");
    ts.className = "ts";
    ts.textContent = fmtClock(r.t);
    d.appendChild(ts);
    d.appendChild(document.createTextNode(r.s));
    frag.appendChild(d);
  }
  el.appendChild(frag);
  while (el.childElementCount > max) el.firstChild.remove();
  if (atEnd) el.scrollTop = el.scrollHeight;
}

/** Size a canvas for the screen's pixel density; returns a 2-D context in CSS pixels. */
export function fitCanvas(canvas) {
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = Math.max(2, Math.round(canvas.clientWidth * dpr)), h = Math.max(2, Math.round(canvas.clientHeight * dpr));
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, w: canvas.clientWidth, h: canvas.clientHeight, dpr };
}

/** tiny floating tooltip that follows the mouse */
let tipEl = null;
export function showTip(html, x, y) {
  if (!tipEl) { tipEl = document.createElement("div"); tipEl.className = "tooltip"; document.body.appendChild(tipEl); }
  tipEl.innerHTML = html;
  tipEl.style.display = "block";
  const r = tipEl.getBoundingClientRect();
  tipEl.style.left = Math.min(window.innerWidth - r.width - 8, x + 14) + "px";
  tipEl.style.top = Math.min(window.innerHeight - r.height - 8, y + 14) + "px";
}
export function hideTip() { if (tipEl) tipEl.style.display = "none"; }

/** read a form: every [name] inside root -> {name: value} (checkbox -> bool, number -> Number) */
export function readForm(root) {
  const out = {};
  for (const el of $$("[name]", root)) {
    if (el.type === "checkbox") out[el.name] = el.checked;
    else if (el.type === "number" || el.type === "range") out[el.name] = el.value === "" ? null : Number(el.value);
    else out[el.name] = el.value;
  }
  return out;
}
/** set a form control without disturbing the one the user is typing in */
export function setField(el, value) {
  if (!el || document.activeElement === el) return;
  if (el.type === "checkbox") { if (el.checked !== !!value) el.checked = !!value; return; }
  const v = value === null || value === undefined ? "" : String(value);
  if (el.value !== v) el.value = v;
}
export const tildePath = (p, root) => String(p || "").replace(/^\/home\/[^/]+/, "~");

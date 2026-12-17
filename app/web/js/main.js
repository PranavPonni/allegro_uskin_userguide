// Application shell: top bar, menu, live stream, E-STOP, log drawer.
// The menu has six entries; an entry with more than one page shows them as tabs.
import { act, connect, get } from "./api.js";
import {
  $, $$, appendLog, closeModal, confirmDialog, copyText, dot, esc, modalOpen, pill, setHTML,
  setText, termBlock, toast, FINGERS,
} from "./ui.js";
import home from "./pages/home.js";
import mission from "./pages/mission.js";
import sensors from "./pages/sensors.js";
import hand from "./pages/hand.js";
import teleop from "./pages/teleop.js";
import data from "./pages/data.js";
import learn from "./pages/learn.js";
import guide from "./pages/guide.js";
import tools from "./pages/tools.js";
import settings from "./pages/settings.js";

const GROUPS = [
  { id: "home", label: "Home", pages: [home] },
  { id: "setup", label: "Setup", pages: [mission, sensors] },
  { id: "control", label: "Control", pages: [hand, teleop] },
  { id: "data", label: "Data", pages: [data] },
  { id: "learn", label: "Learn", pages: [learn] },
  { id: "system", label: "System", pages: [tools, settings] },
];
const PAGES = GROUPS.reduce((all, g) => all.concat(g.pages), []).concat([guide]);   // the guide opens from the "?" button
const groupOf = p => GROUPS.find(g => g.pages.includes(p)) || null;
const label = p => p.tab || p.nav || p.title;
const ALIAS = { record: "home" };          // links written before the Home page existed
const last = {};                           // group id -> page id used last, so a menu entry reopens where it was left

const store = { state: null, tm: null, tare: null, tmNew: false };
const logSubs = new Set();        // functions(rows) for live log lines
let page = null;
let pageRoot = null;
let drawerUnit = null;

const ctx = {
  store, act, get,
  nav(id, arg) { location.hash = "#/" + id + (arg ? "/" + encodeURIComponent(arg) : ""); },
  openLog,
  onLog(fn) { logSubs.add(fn); return () => logSubs.delete(fn); },
  get state() { return store.state; },
  get tm() { return store.tm; },
  get tare() { return store.tare; },
  get sim() { return !!(store.state && store.state.sim); },
};

// ------------------------------------------------------------------ menu
function buildNav() {
  $("#nav").innerHTML = GROUPS.map(g =>
    `<a href="#/${g.pages[0].id}" data-group="${g.id}"><span>${esc(g.label)}</span><span class="badge hide" id="badge-${g.id}"></span></a>`).join("");
}
function drawTabs(group) {
  const tabs = $("#tabs");
  const show = !!group && group.pages.length > 1;
  tabs.classList.toggle("hide", !show);
  tabs.innerHTML = show ? `<div class="seg">` + group.pages.map(p =>
    `<a href="#/${p.id}" data-page="${p.id}"${p === page ? ` class="on" aria-current="page"` : ""}>${esc(label(p))}</a>`).join("") + `</div>` : "";
}

function route() {
  const parts = location.hash.replace(/^#\/?/, "").split("/");
  let id = ALIAS[parts[0]] || parts[0] || "home";
  const asGroup = GROUPS.find(g => g.id === id && !g.pages.some(p => p.id === id));
  if (asGroup) id = last[asGroup.id] || asGroup.pages[0].id;        // "#/setup" opens the page of that entry used last
  const arg = parts[1] ? decodeURIComponent(parts[1]) : null;
  const next = PAGES.find(p => p.id === id) || home;
  if (page === next) {
    if (page.arg) page.arg(arg, ctx);
    return;
  }
  if (page && page.unmount) { try { page.unmount(ctx); } catch (e) { console.error(e); } }
  closeModal();                    // a dialog belongs to the page it was opened on
  page = next;
  const group = groupOf(page);
  if (group) last[group.id] = page.id;
  $$("#nav a").forEach(a => {
    const g = GROUPS.find(x => x.id === a.dataset.group);
    a.classList.toggle("active", g === group);
    a.setAttribute("href", "#/" + (last[g.id] || g.pages[0].id));
  });
  $("#helpBtn").classList.toggle("active", page === guide);
  drawTabs(group);
  document.body.dataset.page = page.id;
  document.title = (page === home ? "" : label(page) + " · ") + "Allegro uSkin";
  const view = $("#view");
  view.innerHTML = "";
  $("#main").scrollTop = 0;
  pageRoot = document.createElement("div");
  pageRoot.className = "page";
  view.appendChild(pageRoot);
  try {
    page.mount(pageRoot, ctx, arg);
    if (store.state && page.update) page.update(store.state, ctx);
  } catch (e) {
    console.error(e);
    pageRoot.innerHTML = `<div class="hint err">This page could not be drawn: ${esc(e.message)}</div>`;
  }
}

// ------------------------------------------------------------------ top bar
function chip(kind, text, value, title, live) {
  return `<span class="chip${kind ? " on" : ""}" title="${esc(title || "")}">${dot(kind, live)}${esc(text)}${value !== undefined && value !== "" ? ` <b>${esc(value)}</b>` : ""}</span>`;
}

function updateChrome(s) {
  document.body.classList.toggle("sim", !!s.sim);
  const mode = $("#modeTag");
  mode.className = "mode " + (s.sim ? "simm" : "real");
  mode.title = s.sim ? "Practice mode: simulated hand, sensors and glove. Nothing here reaches the real hardware."
    : "Connected to the real hand and sensors.";
  setHTML(mode, s.sim ? "SIM" : `${dot("err", true)}LIVE`);
  const h = s.health || {};
  const tac = h.tactile || {};
  const nTac = FINGERS.filter(f => tac[f] && tac[f].ok).length;
  const nEn = FINGERS.filter(f => s.sensors[f].enable).length;
  const owner = s.control.owner;
  const chips = [
    chip(h.hand && h.hand.ok ? "ok" : "", "Hand", "", h.hand ? h.hand.text : "", true),
    chip(nTac === nEn && nEn ? "ok" : nTac ? "warn" : "", "Sensors", nTac + "/" + nEn, FINGERS.map(f => f + ": " + (tac[f] ? tac[f].text : "")).join("\n")),
    chip(h.manus && h.manus.ok ? "ok" : "", "Glove", "", h.manus ? h.manus.text : ""),
  ];
  const drives = { jog: s.control.policy ? "Policy drives" : "Sliders drive", teleop: "Glove drives", script: "Script drives" }[owner];
  if (drives) chips.push(chip("busy", drives, "", "Who is sending joint commands to the hand right now"));
  if (s.control.foreign && s.control.foreign.length) chips.push(chip("err", "Other commander", "", "Another program is sending joint commands: " + s.control.foreign.join(", "), true));
  if (s.recorder.state === "recording") chips.push(chip("err", "Rec", "episode" + s.recorder.episode_index, "", true));
  setHTML($("#chips"), chips.join(""));

  const b = (id, text, cls) => {
    const el = $("#badge-" + id);
    if (!el) return;
    el.className = "badge " + (text ? cls || "" : "hide");
    setText(el, text || "");
  };
  b("home", s.recorder.state === "recording" ? "REC" : s.recorder.state === "armed" ? "armed" : "", s.recorder.state === "recording" ? "live" : "ok");
  const failed = Object.values(s.units).filter(u => u.state === "failed" && u.name !== "hub1" && u.name !== "hub2" && u.group !== "learn").length;
  b("system", failed ? failed + " !" : "", "live");
  // Learn: how far a training is, or that a policy is driving the hand
  const lj = s.learn && s.learn.job && s.learn.job.active ? s.learn.job : null;
  const driving = !!lj && lj.kind === "run" && !lj.dry;
  const lp = lj && lj.kind === "train" && lj.progress && lj.progress.of ? Math.floor(100 * lj.progress.done / lj.progress.of) + " %" : "";
  b("learn", !lj ? "" : driving ? "RUN" : lp || "busy", driving ? "live" : "ok");
  if (drawerUnit) updateDrawerHead(s);
}

// ------------------------------------------------------------------ E-STOP
async function estop() {
  const btn = $("#estop");
  btn.classList.remove("fired");
  void btn.offsetWidth;
  btn.classList.add("fired");
  const r = await act("estop", {}, { quiet: true });
  // the backend announces the result itself (in every open window); only a dead backend needs a message from here
  if (r.net) toast("error", "E-STOP could NOT be sent: the GUI backend does not answer. Switch the power supply of the hand off.", 15000);
}

// ------------------------------------------------------------------ log drawer
function drawerButtons(u) {
  if (!u) return "";
  const controllable = !["hub1", "hub2", "xela_conf", "script", "learn"].includes(u.name);
  const active = ["starting", "running", "stopping"].includes(u.state);
  let s = "";
  if (controllable && !active) s += `<button class="btn sm ok" data-api="unit_start" data-params='${esc(JSON.stringify({ name: u.name }))}'>Start</button>`;
  if (active && u.name !== "hub1" && u.name !== "hub2") {
    s += `<button class="btn sm" data-api="unit_stop" data-params='${esc(JSON.stringify({ name: u.name }))}'>Stop</button>`;
    s += `<button class="btn sm ghost" data-api="unit_kill" data-params='${esc(JSON.stringify({ name: u.name }))}' data-confirm="Kill this program immediately (SIGKILL)? Use this only when Stop does not work.">Kill</button>`;
  }
  return s;
}
function updateDrawerHead(s) {
  const u = s.units[drawerUnit];
  const head = $("#drawerHead");
  if (!head) return;
  const title = u ? u.title : (drawerUnit === "gui" ? "Activity log" : drawerUnit);
  setHTML(head, `<div class="row"><h2 class="grow">${esc(title)}</h2>${u ? pill(u.state, u.state) : ""}` +
    `${u && u.sim ? pill("sim", "simulated") : ""}${drawerButtons(u)}` +
    `<button class="btn sm ghost" data-do-global="closeDrawer">Close</button></div>` +
    (u ? `<div class="muted small wrap" style="margin-top:6px">${esc(u.description)}</div>` +
      (u.health ? `<div class="small wrap" style="margin-top:4px">${dot(u.ready ? "ok" : "busy")} ${esc(u.health)}</div>` : "") +
      (u.last_error ? `<div class="small c-err wrap" style="margin-top:4px">${esc(u.last_error)}</div>` : "") +
      (u.hint && !u.last_error && !u.ready ? `<div class="small c-warn wrap" style="margin-top:4px">${esc(u.hint)}</div>` : "") : ""));
  setHTML($("#drawerTerm"), u ? termBlock(u.terminal) : "");
}
async function openLog(unit) {
  drawerUnit = unit;
  const d = $("#drawer");
  d.innerHTML = `<div id="drawerHead"></div><div id="drawerTerm"></div>
    <div class="row"><h3 class="grow">Output</h3>
    <label class="switch cap"><input type="checkbox" id="drawerErr"><i></i>Warnings only</label></div>
    <div class="log" id="drawerLog"></div>`;
  d.classList.add("open");
  if (store.state) updateDrawerHead(store.state);
  const logEl = $("#drawerLog");
  let rows = [];
  const draw = () => {
    logEl.innerHTML = "";
    const only = $("#drawerErr").checked;
    appendLog(logEl, only ? rows.filter(r => r.l === "err" || r.l === "warn" || r.l === "hint") : rows);
    logEl.scrollTop = logEl.scrollHeight;
  };
  $("#drawerErr").onchange = draw;
  try {
    const r = await get(`/api/logs?name=${encodeURIComponent(unit)}&limit=1500`);
    if (drawerUnit !== unit) return;
    rows = r.rows || [];
    draw();
  } catch (e) { /* ignore */ }
  d.__unsub && d.__unsub();
  d.__unsub = ctx.onLog(all => {
    const mine = all.filter(r => r.u === unit && (!rows.length || r.i > rows[rows.length - 1].i));
    if (!mine.length) return;
    rows = rows.concat(mine).slice(-3000);
    const only = $("#drawerErr") && $("#drawerErr").checked;
    appendLog(logEl, only ? mine.filter(r => r.l === "err" || r.l === "warn" || r.l === "hint") : mine);
  });
}
function closeDrawer() {
  const d = $("#drawer");
  d.classList.remove("open");
  d.__unsub && d.__unsub();
  d.__unsub = null;
  drawerUnit = null;
}

// ------------------------------------------------------------------ global events
document.addEventListener("click", async ev => {
  const t = ev.target.closest("[data-api],[data-nav],[data-log],[data-copy],[data-do],[data-do-global]");
  if (!t) {
    if ($("#drawer").classList.contains("open") && !ev.target.closest("#drawer") && !ev.target.closest("#modal") && !ev.target.closest("#toasts")) closeDrawer();
    return;
  }
  if (t.dataset.copy !== undefined) { copyText(t.dataset.copy); return; }
  if (t.dataset.nav) { ctx.nav(t.dataset.nav, t.dataset.arg); return; }
  if (t.dataset.log) { ev.stopPropagation(); openLog(t.dataset.log); return; }
  if (t.dataset.doGlobal === "closeDrawer") { closeDrawer(); return; }
  if (t.dataset.do) {
    const fn = page && page.handlers && page.handlers[t.dataset.do];
    if (fn) { try { await fn(t, ev, ctx); } catch (e) { console.error(e); toast("error", e.message); } }
    return;
  }
  if (t.dataset.api) {
    let params = {};
    try { params = JSON.parse(t.dataset.params || "{}"); } catch (e) { /* ignore */ }
    if (t.dataset.confirm) {
      const ok = await confirmDialog(t.dataset.ctitle || "Are you sure?", esc(t.dataset.confirm), "Yes, go ahead", t.dataset.danger ? "danger" : "primary");
      if (!ok) return;
    }
    t.classList.add("busy");
    try {
      await act(t.dataset.api, params, { say: t.dataset.say !== undefined });
    } finally { t.classList.remove("busy"); }
  }
});

document.addEventListener("keydown", ev => {
  if (ev.key === "Escape") {
    // Esc is the E-STOP key, always: an open dialog or log drawer is closed AND the motors go off.
    const s = store.state;
    const live = !!s && ((s.health.hand && s.health.hand.ok) || s.control.owner !== "none");
    if (modalOpen()) closeModal();
    else if ($("#drawer").classList.contains("open")) closeDrawer();
    if (live) { ev.preventDefault(); estop(); }
    return;
  }
  const el = ev.target;
  const tag = (el.tagName || "").toLowerCase();
  const type = tag === "input" ? String(el.type || "text").toLowerCase() : "";
  const widget = tag === "input" && ["checkbox", "radio", "range", "button", "submit", "reset"].includes(type);
  // typing into a field never triggers a shortcut
  if (tag === "textarea" || tag === "select" || el.isContentEditable || (tag === "input" && !widget)) return;
  if (ev.ctrlKey || ev.metaKey || ev.altKey || modalOpen()) return;
  // a focused button, link, switch or slider keeps its own keys (one key press must never do two things)
  if ((ev.key === " " || ev.key === "Enter") && (tag === "button" || tag === "a" || widget)) return;
  if (type === "range" && ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "PageUp", "PageDown"].includes(ev.key)) return;
  if (page && page.keys && page.keys(ev, ctx)) ev.preventDefault();
});

$("#estop").addEventListener("click", estop);
window.addEventListener("hashchange", route);

// ------------------------------------------------------------------ live loop
function loop() {
  if (store.tmNew && page && page.frame && store.tm) {
    store.tmNew = false;
    try { page.frame(store.tm, ctx); } catch (e) { console.error(e); }
  }
  requestAnimationFrame(loop);
}

buildNav();
route();
connect({
  state(s) {
    if (s.error) { console.error(s.error); return; }
    store.state = s;
    try { updateChrome(s); } catch (e) { console.error(e); }
    if (page && page.update) { try { page.update(s, ctx); } catch (e) { console.error(e); } }
  },
  tm(f) { store.tm = f; store.tmNew = true; },
  tare(t) { store.tare = t; if (page && page.tareChanged) page.tareChanged(t, ctx); },
  log(d) { for (const fn of logSubs) { try { fn(d.rows); } catch (e) { console.error(e); } } },
  toast(ev) { toast(ev.level, ev.text); },
  up() { $("#offline").classList.remove("on"); },
  down() { $("#offline").classList.add("on"); },
});
requestAnimationFrame(loop);
window.__uskin = { store, ctx };   // handy in the browser console

// the room a page really has (the top bar wraps on narrow windows): side columns that stay in view size themselves by it
{
  const main = $("#main");
  const fit = () => {
    const cs = getComputedStyle(main);
    const h = main.clientHeight - (parseFloat(cs.paddingTop) || 0) - (parseFloat(cs.paddingBottom) || 0);
    if (h > 0) document.documentElement.style.setProperty("--main-h", Math.floor(h) + "px");
  };
  fit();
  if (window.ResizeObserver) new ResizeObserver(fit).observe(main);
  else window.addEventListener("resize", fit);
}

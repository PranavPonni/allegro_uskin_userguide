// Data: browse the recorded episodes (timestep pickles + video), replay them and check them.
//   <data folder>/<dataset>/episode<N>/timestep<K>.pkl  (+ episode_video.mp4)
import {
  $, $$, clamp, confirmDialog, esc, fingerTag, fmtDate, icon, modal, pill, setHTML, setText, tildePath, toast,
  FINGERS, FINGER_COLOR, JOINT_FINGER,
} from "../ui.js";
import { LineChart, bindLegend, legendHTML } from "../charts.js";
import { drawTip } from "../tactile.js";
import { bindViewButtons, handView, view3dHTML } from "../hand3d.js";
import { checkRow } from "../widgets.js";

let rootEl = null;
let ctxRef = null;
const sel = { root: 0, dataset: null, episode: null };
let roots = [];
let datasets = [];
let epInfo = null;          // episode list of the selected dataset
let ep = null;              // the loaded episode
let D = null;               // series derived from it
let loadSeq = 0;
let k = 0;
let playing = false;
let speed = 1;
let raf = 0;
let playT = 0, playK = 0;
let charts = {};
let recKey = "";
let busyLoad = false;       // an episode is being fetched
const view = { qty: "pos", finger: "all", tac: "max", manus: "all", fullScale: 800, relative: false, tipMode: "upright", ghost: true };
const newVid = (cam, img) => ({ cam, img, want: -1, shown: -1, busy: false, url: null, token: 0 });
const vids = [newVid(1, "#dImg"), newVid(2, "#dImg2")];
const videoOf = v => (v.cam === 1 ? ep.video : ep.video2) || { exists: false, frames: 0 };
const resetVids = () => { for (const v of vids) { v.token++; v.want = -1; v.shown = -1; } };

const MODE_NAME = { manus: "glove teleoperation", jog: "GUI sliders", direct: "direct teaching" };
const QTY = { pos: ["Angle", "rad"], both: ["Angle + command", "rad"], vel: ["Velocity", "rad/s"], trq: ["Torque", "torque"] };
const TAC = { max: "Strongest taxel", sz: "Σ Z press", sx: "Σ X shear", sy: "Σ Y shear" };
const GLOVE_COLOR = { Thumb: FINGER_COLOR.thumb, Index: FINGER_COLOR.index, Middle: FINGER_COLOR.middle, Ring: FINGER_COLOR.ring, Pinky: "#9fb3c0" };   // the pinky drives nothing on the hand: neutral

const qs = (episode = sel.episode) => `root=${sel.root}&dataset=${encodeURIComponent(sel.dataset || "")}` + (episode ? `&episode=${encodeURIComponent(episode)}` : "");

function shade(hexc, i) {
  const n = parseInt(hexc.slice(1), 16), c = [n >> 16, (n >> 8) & 255, n & 255];
  const t = [0, 0.38, 0.68, -0.25][i % 4];        // lighter steps, and one darker one that still stands out on the dark page
  return "rgb(" + c.map(v => Math.round(t >= 0 ? v + (255 - v) * t : v * (1 + t))).join(",") + ")";
}
const fingerOfNs = ns => FINGERS.find(f => String(ns).toLowerCase().startsWith(f)) || null;
const segHTML = (id, opts, cur) => `<div class="seg" id="${id}">${Object.entries(opts).map(([v, l]) => `<button data-v="${esc(v)}" class="${v === cur ? "on" : ""}">${esc(Array.isArray(l) ? l[0] : l)}</button>`).join("")}</div>`;

// ---------------------------------------------------------------- derived series
function looksRaw(t) {
  const row = t.data.find(r => r);
  if (!row || !row.length) return false;
  const z = row.map(v => Math.abs(v[2])).sort((a, b) => a - b);
  return z[Math.floor(z.length / 2)] > 5000;
}

function deriveTactile() {
  D.tac = {};
  for (const [ns, t] of Object.entries(ep.tactile)) {
    const n = t.taxels || 0;
    const base = view.relative ? t.data.find(r => r && r.length === n) : null;
    const frames = [], max = [], sx = [], sy = [], sz = [];
    for (const row of t.data) {
      if (!row || row.length !== n || !n) { frames.push(null); max.push(null); sx.push(null); sy.push(null); sz.push(null); continue; }
      const d = new Float32Array(n * 3);
      let m = 0, ax = 0, ay = 0, az = 0;
      for (let i = 0; i < n; i++) {
        const x = row[i][0] - (base ? base[i][0] : 0), y = row[i][1] - (base ? base[i][1] : 0), z = row[i][2] - (base ? base[i][2] : 0);
        d[i * 3] = x; d[i * 3 + 1] = y; d[i * 3 + 2] = z;
        const h = Math.hypot(x, y, z);
        if (h > m) m = h;
        ax += x; ay += y; az += z;
      }
      frames.push(d); max.push(Math.round(m)); sx.push(ax); sy.push(ay); sz.push(az);
    }
    D.tac[ns] = { finger: fingerOfNs(ns), n, frames, max, sx, sy, sz, missing: t.missing };
  }
}

function derive() {
  const col = (rows, j) => rows.map(r => (r ? r[j] : null));
  D = { H: {}, tac: {}, M: null };
  for (const key of ["pos", "cmd", "vel", "trq"]) {
    if (ep.hand[key]) D.H[key] = Array.from({ length: 16 }, (_, j) => col(ep.hand[key], j));
  }
  D.raw = Object.values(ep.tactile).some(looksRaw);
  view.relative = D.raw;
  deriveTactile();
  // glove chart only when at least one timestep really holds glove angles (older sets have the names but no values)
  if (ep.manus && ep.manus.names.length && ep.manus.pos.some(r => r && r.some(v => v !== null && v !== undefined))) D.M = ep.manus.names.map((_, i) => col(ep.manus.pos, i));
}

// ---------------------------------------------------------------- lists
function renderRoots() {
  const s = $("#dRoot", rootEl);
  setHTML(s, roots.map(r => `<option value="${r.id}" ${r.id === sel.root ? "selected" : ""}>${esc(r.label)}${r.writable ? "" : " (read-only)"}</option>`).join(""));
  s.value = String(sel.root);
  const r = roots.find(x => x.id === sel.root);
  setText($("#dRootPath", rootEl), r ? tildePath(r.path) + (r.exists ? "" : "  — this folder does not exist yet") : "");
}
function renderSets() {
  setHTML($("#dSets", rootEl), datasets.length ? datasets.map(d =>
    `<div class="it ${d.name === sel.dataset ? "on" : ""}" data-set="${esc(d.name)}" title="last change ${esc(fmtDate(d.mtime))}"><span style="overflow-wrap:anywhere">${esc(d.name)}</span><span class="c">${d.episodes}</span></div>`).join("")
    : `<div class="empty" style="padding:18px 8px"><div class="small">No recordings yet. Record one on the <a href="#/home">Home</a> page.</div></div>`);
}
function renderEps() {
  const list = epInfo ? epInfo.episodes : [];
  setText($("#dEpInfo", rootEl), epInfo ? `${list.length} episode${list.length === 1 ? "" : "s"}` : "");
  setHTML($("#dEps", rootEl), list.map(e => {
    const warn = !e.timesteps || !e.contiguous;
    return `<div class="it ${e.name === sel.episode ? "on" : ""}" data-ep="${esc(e.name)}" title="${esc(fmtDate(e.mtime))}${e.meta && e.meta.mode ? " · " + esc(MODE_NAME[e.meta.mode] || e.meta.mode) : ""}${e.video ? " · video " + esc(e.video_size || "") : " · no video"}">
      <span>${esc(e.name)}</span>${e.video ? `<span class="dim" style="display:inline-flex;width:14px">${icon("cam")}</span>` : ""}${warn ? '<span class="c-warn">!</span>' : ""}<span class="c">${e.timesteps}</span></div>`;
  }).join("") || (sel.dataset ? `<div class="small dim" style="padding:8px">no episode folders</div>` : `<div class="small dim" style="padding:8px">choose a dataset above</div>`));
  const on = $("#dEps .it.on", rootEl);
  if (on && on.scrollIntoView) on.scrollIntoView({ block: "nearest" });
}

async function loadRoot(wantSet, wantEp) {
  const seq = ++loadSeq;
  try {
    const r = await ctxRef.get("/api/datasets?root=" + sel.root);
    if (seq !== loadSeq || !rootEl) return;
    roots = r.roots; datasets = r.datasets;
  } catch (e) {
    if (seq !== loadSeq || !rootEl) return;
    datasets = [];
    toast("error", e.message);
  }
  renderRoots();
  let name = wantSet && datasets.find(d => d.name === wantSet) ? wantSet : null;
  if (!name && datasets.length) name = datasets.slice().sort((a, b) => (b.mtime || 0) - (a.mtime || 0))[0].name;
  if (!name) {
    sel.dataset = null; sel.episode = null; epInfo = null; ep = null;
    renderSets(); renderEps(); showEmpty(roots.length && datasets.length === 0 ? "This data folder holds no recordings yet." : "Choose a dataset on the left.");
    return;
  }
  await selectSet(name, wantEp);
}

async function selectSet(name, wantEp, keepEpisode) {
  const seq = ++loadSeq;
  sel.dataset = name;
  renderSets();
  try {
    const r = await ctxRef.get("/api/episodes?" + qs(null));
    if (seq !== loadSeq || !rootEl) return;
    epInfo = r.data;
  } catch (e) {
    if (seq !== loadSeq || !rootEl) return;
    epInfo = null; sel.episode = null; ep = null;
    renderEps(); showEmpty(e.message);
    return;
  }
  const list = epInfo.episodes;
  if (keepEpisode && ep && list.find(e => e.name === sel.episode)) { renderEps(); renderHead(); return; }
  let e = wantEp && list.find(x => x.name === wantEp);
  // asked for an episode that is no longer there (deleted or moved to .trash meanwhile): say so, do not silently show another one
  if (wantEp && !e && list.length) toast("warn", `${wantEp} is no longer in ${name} — showing the newest episode instead.`);
  if (!e) e = list.filter(x => x.timesteps > 0).pop() || list[list.length - 1];
  if (!e) { sel.episode = null; ep = null; renderEps(); showEmpty("This dataset has no episodes."); return; }
  await loadEpisode(e.name);
}

async function loadEpisode(name) {
  const seq = ++loadSeq;
  play(false);
  busyLoad = true;
  sel.episode = name;
  renderEps();
  $("#dBody", rootEl).style.opacity = "0.45";
  setText($("#dLoading", rootEl), "Reading " + name + " …");
  let data;
  try {
    data = (await ctxRef.get("/api/episode?" + qs(name))).data;
  } catch (e) {
    if (seq !== loadSeq || !rootEl) return;
    busyLoad = false;
    ep = null;
    showEmpty("This episode could not be read: " + e.message);
    return;
  }
  if (seq !== loadSeq || !rootEl) return;
  busyLoad = false;
  ep = data;
  k = 0;
  derive();
  resetVids();
  showViewer();
}

// ---------------------------------------------------------------- viewer
function showEmpty(text) {
  if (!rootEl) return;
  play(false);
  $("#dBody", rootEl).classList.add("hide");
  const e = $("#dEmpty", rootEl);
  e.classList.remove("hide");
  setHTML(e, `<div class="empty"><div>${esc(text)}</div></div>`);
  setText($("#dLoading", rootEl), "");
}

function renderHead() {
  if (!ep) return;
  const m = ep.meta || {};
  const T = ep.timesteps;
  const facts = [T + " timesteps"];
  if (ep.freq) facts.push(ep.freq + " Hz", (T / ep.freq).toFixed(1) + " s");
  if (m.mode) facts.push(MODE_NAME[m.mode] || m.mode);
  facts.push(ep.video.exists && ep.video.frames ? `video with ${ep.video.frames} frames` : "no video");
  if (videoOf(vids[1]).frames > 0) facts.push("2 cameras");
  const bad = ep.report.filter(c => !c.ok && c.level === "error").length, warn = ep.report.filter(c => !c.ok && c.level === "warn").length;
  const p = [bad ? pill("err", `${bad} problem${bad > 1 ? "s" : ""}`) : warn ? pill("warn", `${warn} warning${warn > 1 ? "s" : ""}`) : pill("ok", "format OK")];
  if (m.simulation) p.push(pill("sim", "practice"));
  const writable = epInfo && epInfo.writable;
  setHTML($("#dHead", rootEl), `<div class="row"><h2>${esc(ep.dataset)} <span class="dim">/</span> ${esc(ep.episode)}</h2>${p.join("")}<span class="spacer"></span>
      <button class="btn sm ghost" data-do="prevEp" title="Previous episode  [">Previous</button><button class="btn sm ghost" data-do="nextEp" title="Next episode  ]">Next</button>
      ${writable ? `<button class="btn sm ghost" data-do="trash" title="Move this episode into the .trash folder of the dataset">Remove</button>` : ""}</div>
    <div class="cap" id="dFacts" style="margin-top:4px">${esc(facts.join(" · "))}</div>
    <div class="tiny dim wrap" style="margin-top:2px">${esc(tildePath(ep.path))}${m.created ? " · recorded " + esc(m.created) : ""}${ep.cmd_source ? " · command source: " + esc(ep.cmd_source) : ""}</div>`);
}

function jointSeries() {
  const labels = (ctxRef.state && ctxRef.state.joint_labels) || [];
  const series = [], ys = [];
  for (let j = 0; j < 16; j++) {
    const f = JOINT_FINGER[j];
    if (view.finger !== "all" && f !== view.finger) continue;
    const color = shade(FINGER_COLOR[f], j % 4), name = labels[j] || "joint " + j;
    const key = view.qty === "both" ? "pos" : view.qty;
    if (D.H[key]) { series.push({ name, color }); ys.push(D.H[key][j]); }
    if (view.qty === "both" && D.H.cmd) { series.push({ name: name + " cmd", color, dash: [5, 4], width: 1.2 }); ys.push(D.H.cmd[j]); }
  }
  return { series, ys };
}
function tacSeries() {
  const series = [], ys = [];
  for (const [ns, t] of Object.entries(D.tac)) {
    series.push({ name: ns, color: FINGER_COLOR[t.finger] || "#9fb3c0" });
    ys.push(t[view.tac]);
  }
  return { series, ys };
}
function manusSeries() {
  const series = [], ys = [];
  if (!D.M) return { series, ys };
  const count = {};
  ep.manus.names.forEach((nm, i) => {
    const f = Object.keys(GLOVE_COLOR).find(x => nm.startsWith(x)) || "Index";
    if (view.manus !== "all" && f !== view.manus) return;
    count[f] = (count[f] || 0);
    series.push({ name: nm, color: shade(GLOVE_COLOR[f], count[f]++) });
    ys.push(D.M[i]);
  });
  return { series, ys };
}
function drawChart(name, legendId, make, unit) {
  const c = charts[name];
  if (!c) return;
  const { series, ys } = make();
  c.o.unit = unit;
  c.o.xScale = ep.freq ? 1 / ep.freq : 0;
  c.cursor = k;
  c.setSeries(series);
  c.setData(ys);
  setHTML($("#" + legendId, rootEl), legendHTML(series));
}
function drawCharts() {
  drawChart("joints", "dlJ", jointSeries, QTY[view.qty][1]);
  drawChart("tactile", "dlT", tacSeries, "counts");
  $("#dManusCard", rootEl).classList.toggle("hide", !D.M);
  $("#dcT", rootEl).closest(".card").style.gridColumn = D.M ? "" : "1 / -1";
  if (D.M) drawChart("manus", "dlM", manusSeries, "degrees");
}

function showViewer() {
  const T = ep.timesteps;
  $("#dEmpty", rootEl).classList.add("hide");
  const body = $("#dBody", rootEl);
  body.classList.remove("hide");
  body.style.opacity = "1";
  setText($("#dLoading", rootEl), "");
  renderHead();
  const sc = $("#dScrub", rootEl);
  sc.max = String(Math.max(0, T - 1));
  // fingertips (thumb, index, middle, ring - then anything else)
  const rank = ns => { const i = FINGERS.indexOf(D.tac[ns].finger); return i < 0 ? 9 : i; };
  const names = Object.keys(D.tac).sort((a, b) => rank(a) - rank(b));
  setHTML($("#dTips", rootEl), names.length ? names.map(ns => {
    const t = D.tac[ns];
    return `<div class="tip-card"><div class="row small" style="gap:6px">${t.finger ? fingerTag(t.finger) : esc(ns)}<span class="spacer"></span><span class="num dim" id="dTipV-${esc(ns)}"></span></div><canvas data-ns="${esc(ns)}" style="margin-top:4px"></canvas></div>`;
  }).join("") : `<div class="empty" style="grid-column:1/-1"><div class="small">This episode has no <code>tactile_*</code> data.</div></div>`);
  $("#dTips", rootEl).style.gridTemplateColumns = names.length === 1 ? "minmax(0,220px)" : "repeat(2, minmax(0, 1fr))";
  $("#dRel", rootEl).checked = view.relative;
  setHTML($("#dRawNote", rootEl), D.raw ? `<div class="ep-note">Raw counts: the maps show the change since the first timestep.</div>` : "");
  // video
  const hasVid = ep.video.exists && ep.video.frames > 0;
  $("#dImg", rootEl).style.display = hasVid ? "" : "none";
  $("#dNoVid", rootEl).style.display = hasVid ? "none" : "";
  setText($("#dNoVid", rootEl), ep.video.exists ? "episode_video.mp4 cannot be decoded" : "no episode_video.mp4 in this episode");
  setText($("#dVidInfo", rootEl), hasVid ? `${ep.video.width} × ${ep.video.height} · ${Math.round(ep.video.fps)} fps` : "");
  const video2 = videoOf(vids[1]), has2 = video2.exists && video2.frames > 0;
  $("#dCam2", rootEl).classList.toggle("hide", !video2.exists);
  $("#dImg2", rootEl).style.display = has2 ? "" : "none";
  setText($("#dNoVid2", rootEl), has2 ? "" : "episode_video2.mp4 cannot be decoded");
  // checks + keys
  setHTML($("#dReport", rootEl), ep.report.map(checkRow).join("") +
    (ep.errors && ep.errors.length ? `<div class="hint err small mt">${ep.errors.map(esc).join("<br>")}</div>` : ""));
  setHTML($("#dKeys", rootEl), `<div style="max-height:300px;overflow:auto"><table class="t"><thead><tr><th>Key</th><th>Type</th><th>Shape / value</th></tr></thead><tbody>${ep.keys.map(x =>
    `<tr><td class="mono">${esc(x.key)}</td><td class="dim">${esc(x.type === "ndarray" ? x.dtype : x.type)}</td><td class="num" style="text-align:left">${x.shape ? "(" + x.shape.join(", ") + (x.shape.length === 1 ? ",)" : ")") : x.value !== undefined ? esc(typeof x.value === "number" ? Number(x.value.toFixed ? x.value.toFixed(4) : x.value) : x.value) : x.len !== undefined ? "len " + x.len : "—"}</td></tr>`).join("")}</tbody></table></div>`);
  // manus filter buttons
  $("#dManF", rootEl).classList.toggle("hide", !D.M);
  drawCharts();
  setK(0, true);
  handView().setLive(true);
}

function frameIndex(i, video) {
  const n = video.frames, T = ep.timesteps;
  return n > 0 ? Math.round(i * (n - 1) / Math.max(1, T - 1)) : -1;
}
async function pumpFrames(vid) {
  if (vid.busy) return;
  vid.busy = true;
  try {
    while (rootEl && ep && vid.want >= 0 && vid.want !== vid.shown) {
      const i = vid.want, token = vid.token;
      let blob = null;
      try {
        const r = await fetch(`/api/frame?${qs()}&cam=${vid.cam}&i=${i}`, { credentials: "same-origin", cache: "no-store" });
        if (r.ok) blob = await r.blob();
      } catch (e) { blob = null; }
      if (token !== vid.token || !rootEl) continue;
      vid.shown = i;
      if (!blob) continue;
      const url = URL.createObjectURL(blob), old = vid.url;
      $(vid.img, rootEl).src = url;
      vid.url = url;
      if (old) setTimeout(() => URL.revokeObjectURL(old), 500);
    }
  } finally { vid.busy = false; }
}

function setK(i, force) {
  if (!ep || !rootEl) return;
  const T = ep.timesteps;
  i = clamp(Math.round(i), 0, Math.max(0, T - 1));
  if (i === k && !force) return;
  k = i;
  const sc = $("#dScrub", rootEl);
  if (sc.value !== String(k)) sc.value = String(k);
  const stepNo = ep.order[k];
  setText($("#dK", rootEl), `timestep ${stepNo} / ${ep.order[T - 1]}` + (ep.freq ? ` · ${(k / ep.freq).toFixed(2)} s` : ""));
  setText($("#dInspK", rootEl), String(stepNo));
  for (const c of Object.values(charts)) c.setCursor(k);
  // hand
  const hv = handView();
  const pos = ep.hand.pos && ep.hand.pos[k];
  if (pos && pos.every(v => v !== null)) hv.snapPose(pos);
  const cmd = view.ghost && ep.hand.cmd && ep.hand.cmd[k];
  hv.setGhost(cmd && cmd.every(v => v !== null) ? cmd : null);
  // fingertips
  const seen = {};
  for (const cv of $$("#dTips canvas", rootEl)) {
    const ns = cv.dataset.ns, t = D.tac[ns];
    if (!t) continue;
    const d = t.frames[k];
    drawTip(cv, t.finger || "index", d, t.n, { mode: view.tipMode, fullScale: view.fullScale, message: "no data in this timestep" });
    setText(cv.parentElement.querySelector(".num"), d ? "peak " + t.max[k] : "—");
    if (t.finger) seen[t.finger] = d ? Math.min(1, t.max[k] / view.fullScale) : 0;
  }
  for (const f of FINGERS) hv.setTip(f, seen[f] || 0);
  // video
  for (const v of vids) {
    const video = videoOf(v);
    if (video.exists && video.frames > 0) { v.want = frameIndex(k, video); pumpFrames(v); }
  }
}

function play(on) {
  playing = !!on && !!ep && ep.timesteps > 1;
  cancelAnimationFrame(raf);
  const b = rootEl && $("#dPlay", rootEl);
  if (b) { b.innerHTML = icon(playing ? "pause" : "play"); b.title = playing ? "Pause (Space)" : "Play (Space)"; }
  if (!playing) return;
  if (k >= ep.timesteps - 1) setK(0, true);
  playT = performance.now(); playK = k;
  const tick = () => {
    if (!playing || !rootEl || !ep) return;
    const i = playK + Math.floor((performance.now() - playT) / 1000 * (ep.freq || 10) * speed);
    if (i >= ep.timesteps - 1) { setK(ep.timesteps - 1); play(false); return; }
    setK(i);
    raf = requestAnimationFrame(tick);
  };
  raf = requestAnimationFrame(tick);
}

function stepEpisode(dir) {
  if (!epInfo) return;
  const list = epInfo.episodes, i = list.findIndex(e => e.name === sel.episode);
  const n = list[i + dir];
  if (n) loadEpisode(n.name);
}

function bindSeg(id, key, after) {
  $("#" + id, rootEl).addEventListener("click", e => {
    const b = e.target.closest("button[data-v]");
    if (!b) return;
    view[key] = b.dataset.v;
    $$("#" + id + " button", rootEl).forEach(x => x.classList.toggle("on", x === b));
    if (ep) after();
  });
}

function parseArg(arg) {
  if (!arg) return null;
  const p = String(arg).split("|");
  if (p.length < 2) return null;
  return { root: Number(p[0]) || 0, dataset: p[1], episode: p[2] || null };
}

export default {
  id: "data", title: "Data",

  mount(root, ctx, arg) {
    rootEl = root; ctxRef = ctx;
    charts = {};
    root.innerHTML = `
      <div class="grid g-nav">
        <div class="card stick-nav">
          <header><h2>Recordings</h2><span class="spacer"></span><button class="btn sm ghost" data-do="refresh" title="Read the folders again">Refresh</button></header>
          <label class="f"><span>Data folder</span><select id="dRoot"></select></label>
          <div class="tiny dim" id="dRootPath" style="margin:6px 0 14px;overflow-wrap:anywhere"></div>
          <h3>Datasets</h3>
          <div class="list fill" id="dSets" style="max-height:230px;margin-top:6px"></div>
          <div class="row mt" style="gap:6px"><h3>Episodes</h3><span class="small dim" id="dEpInfo"></span><span class="spacer"></span><button class="linkbtn" data-do="report">Check all</button></div>
          <div class="list fill" id="dEps" style="max-height:330px;margin-top:6px"></div>
        </div>
        <div style="min-width:0">
          <div id="dEmpty" class="card"><div class="empty cap"><div>Looking for recordings …</div></div></div>
          <div id="dBody" class="stack hide">
            <div class="card">
              <div id="dHead"></div>
              <div class="scrub mt">
                <div class="row nowrap" style="gap:6px"><button class="btn primary ico" id="dPlay" data-do="play" title="Play (Space)">${icon("play")}</button>
                  <button class="btn sm ghost" data-do="stepBack" title="One timestep back  ←">◀</button><button class="btn sm ghost" data-do="stepFwd" title="One timestep forward  →">▶</button></div>
                <input type="range" id="dScrub" min="0" max="0" step="1" value="0" aria-label="timestep" title="Space: play / pause · ← →: one timestep (Shift: ten) · Home, End · [ ]: previous / next episode">
                <div class="row" style="gap:8px"><span class="num small" id="dK"></span>
                  <select id="dSpeed" style="width:78px" title="Replay speed"><option value="0.25">0.25×</option><option value="0.5">0.5×</option><option value="1" selected>1×</option><option value="2">2×</option><option value="4">4×</option></select></div>
              </div>
              <div class="ep-note c-info" id="dLoading"></div>
            </div>
            <div class="grid g-trio">
              <div class="card" style="display:flex;flex-direction:column"><header><h2>Camera</h2><span class="spacer"></span><span class="cap" id="dVidInfo"></span></header>
                <div class="cam" style="flex:1 1 auto;aspect-ratio:auto;min-height:240px"><img id="dImg" alt="video frame of this timestep" style="position:absolute;inset:0"><span id="dNoVid" class="small"></span></div>
                <div class="cam mt hide" id="dCam2" style="flex:1 1 auto;aspect-ratio:auto;min-height:240px"><img id="dImg2" alt="second camera: video frame of this timestep" style="position:absolute;inset:0"><span id="dNoVid2" class="small"></span></div></div>
              <div class="card"><header><h2>Hand</h2><span class="spacer"></span><label class="switch cap" title="Draw the commanded pose (hand_jnt_cmd_pos) in amber when it differs from the measured one"><input type="checkbox" id="dGhost" checked><i></i>Command</label></header>
                ${view3dHTML()}</div>
              <div class="card"><header><h2>Fingertips</h2><span class="spacer"></span>
                  <div class="seg" id="dTipMode"><button data-v="upright" class="on" title="Fingertip up, as the visualizer scripts draw it">Upright</button><button data-v="xela" title="As xela_server prints it (fingertip left)">XELA</button></div></header>
                <div class="grid" id="dTips" style="gap:10px"></div>
                <div class="ctl cap mt"><span>Scale</span><input type="range" id="dFs" min="100" max="4000" step="50" value="800" aria-label="Full scale in sensor counts"><b class="num" id="dFsV" style="width:40px;text-align:right">800</b>
                  <label class="switch cap" title="Show the change since the first timestep instead of the stored numbers"><input type="checkbox" id="dRel"><i></i>Relative</label></div>
                <div id="dRawNote"></div></div>
            </div>
            <div class="card"><header><h2>Joints</h2><span class="spacer"></span>${segHTML("dQty", QTY, view.qty)}
                ${segHTML("dFing", { all: "All", thumb: "Thumb", index: "Index", middle: "Middle", ring: "Ring" }, view.finger)}</header>
              <canvas class="chart lg" id="dcJ"></canvas><div class="legend" id="dlJ"></div></div>
            <div class="grid g2">
              <div class="card"><header><h2>Touch</h2><span class="spacer"></span>${segHTML("dTacM", TAC, view.tac)}</header>
                <canvas class="chart" id="dcT"></canvas><div class="legend" id="dlT"></div></div>
              <div class="card" id="dManusCard"><header><h2>Glove</h2><span class="spacer"></span>${segHTML("dManF", { all: "All", Thumb: "Thumb", Index: "Index", Middle: "Middle", Ring: "Ring", Pinky: "Pinky" }, view.manus)}</header>
                <canvas class="chart" id="dcM"></canvas><div class="legend" id="dlM"></div></div>
            </div>
            <div class="grid g2">
              <div class="card"><header><h2>Format check</h2></header><div id="dReport"></div></div>
              <div class="card"><header><h2>Timestep file</h2><span class="spacer"></span>
                <button class="btn sm" data-do="inspect" title="Like data_inspect.py">Open timestep <span id="dInspK">0</span></button></header><div id="dKeys"></div></div>
            </div>
          </div>
        </div>
      </div>`;
    const v3 = $(".view3d", root);
    v3.parentElement.style.display = "flex";
    v3.parentElement.style.flexDirection = "column";
    v3.style.height = "auto";
    v3.style.flex = "1 1 300px";
    v3.style.minHeight = "300px";
    handView().attach(v3);
    bindViewButtons(root);
    const pick = i => { play(false); setK(i); };
    charts.joints = new LineChart($("#dcJ", root), { onPick: pick, empty: "no joint data" });
    charts.tactile = new LineChart($("#dcT", root), { onPick: pick, empty: "no tactile data", yMin: view.tac === "max" ? 0 : undefined });
    charts.manus = new LineChart($("#dcM", root), { onPick: pick, empty: "no glove data" });
    bindLegend($("#dlJ", root), charts.joints);
    bindLegend($("#dlT", root), charts.tactile);
    bindLegend($("#dlM", root), charts.manus);
    bindSeg("dQty", "qty", () => drawChart("joints", "dlJ", jointSeries, QTY[view.qty][1]));
    bindSeg("dFing", "finger", () => drawChart("joints", "dlJ", jointSeries, QTY[view.qty][1]));
    bindSeg("dTacM", "tac", () => { charts.tactile.o.yMin = view.tac === "max" ? 0 : undefined; drawChart("tactile", "dlT", tacSeries, "counts"); });
    bindSeg("dManF", "manus", () => drawChart("manus", "dlM", manusSeries, "degrees"));
    bindSeg("dTipMode", "tipMode", () => setK(k, true));
    $("#dRoot", root).addEventListener("change", e => { sel.root = Number(e.target.value); sel.dataset = null; sel.episode = null; loadRoot(); });
    $("#dSets", root).addEventListener("click", e => { const it = e.target.closest("[data-set]"); if (it) selectSet(it.dataset.set); });
    $("#dEps", root).addEventListener("click", e => { const it = e.target.closest("[data-ep]"); if (it) loadEpisode(it.dataset.ep); });
    $("#dScrub", root).addEventListener("input", e => { play(false); setK(Number(e.target.value)); });
    $("#dSpeed", root).addEventListener("change", e => { speed = Number(e.target.value) || 1; if (playing) { playT = performance.now(); playK = k; } });
    $("#dFs", root).addEventListener("input", e => { view.fullScale = Number(e.target.value); setText($("#dFsV", root), String(view.fullScale)); setK(k, true); });
    $("#dRel", root).addEventListener("change", e => { view.relative = e.target.checked; if (ep) { deriveTactile(); drawChart("tactile", "dlT", tacSeries, "counts"); setK(k, true); } });
    $("#dGhost", root).addEventListener("change", e => { view.ghost = e.target.checked; setK(k, true); });
    $("#dFs", root).value = String(view.fullScale);
    setText($("#dFsV", root), String(view.fullScale));
    $("#dGhost", root).checked = view.ghost;
    $("#dSpeed", root).value = String(speed);
    recKey = "";
    busyLoad = false;
    const a = parseArg(arg);
    if (a) { sel.root = a.root; loadRoot(a.dataset, a.episode); }
    else loadRoot(sel.dataset, sel.episode);
  },

  arg(arg) {
    const a = parseArg(arg);
    if (!a || !rootEl) return;
    sel.root = a.root;
    loadRoot(a.dataset, a.episode);
  },

  unmount() {
    play(false);
    loadSeq++;
    for (const c of Object.values(charts)) c.destroy();
    charts = {};
    const hv = handView();
    hv.setGhost(null);
    for (const f of FINGERS) hv.setTip(f, 0);
    hv.setLive(false);
    hv.detach();
    for (const v of vids) if (v.url) { URL.revokeObjectURL(v.url); v.url = null; }
    resetVids();
    ep = null; D = null; epInfo = null;
    rootEl = null;
  },

  update(s) {
    if (!rootEl || busyLoad) return;
    // a new episode was recorded (or removed) while this page is open: refresh the lists
    const key = s.recorder.dataset_dir + ":" + s.recorder.existing_episodes + ":" + (s.recorder.state === "recording");
    if (recKey && key !== recKey && s.recorder.state !== "recording") {
      const seqBefore = loadSeq;
      ctxRef.get("/api/datasets?root=" + sel.root).then(r => {
        if (!rootEl || loadSeq !== seqBefore) return;
        roots = r.roots; datasets = r.datasets;
        renderRoots(); renderSets();
        if (sel.dataset && datasets.find(d => d.name === sel.dataset)) selectSet(sel.dataset, null, true);
        else if (!sel.dataset && datasets.length) loadRoot();
      }).catch(() => { /* ignore */ });
    }
    recKey = key;
  },

  keys(ev) {
    if (!ep) return false;
    const tag = (ev.target.tagName || "").toLowerCase();
    const step = ev.shiftKey ? 10 : 1;
    switch (ev.key) {
      case " ": if (tag === "button" || tag === "a") return false; play(!playing); return true;
      case "ArrowLeft": play(false); setK(k - step); return true;
      case "ArrowRight": play(false); setK(k + step); return true;
      case "Home": play(false); setK(0); return true;
      case "End": play(false); setK(ep.timesteps - 1); return true;
      case "[": stepEpisode(-1); return true;
      case "]": stepEpisode(1); return true;
      default: return false;
    }
  },

  handlers: {
    refresh() { return loadRoot(sel.dataset, sel.episode); },
    play() { play(!playing); },
    stepBack() { play(false); setK(k - 1); },
    stepFwd() { play(false); setK(k + 1); },
    prevEp() { stepEpisode(-1); },
    nextEp() { stepEpisode(1); },

    async report(el, ev, ctx) {
      if (!sel.dataset) { toast("info", "Choose a dataset first."); return; }
      const r = (await ctx.get("/api/dataset_report?" + qs(null))).data;
      const counts = r.timestep_counts.map(([n, c]) => `<tr><td class="num">${n}</td><td class="num">${c}</td></tr>`).join("");
      const same = r.timestep_counts.length === 1;
      modal({
        title: "Dataset check · " + r.dataset,
        body: `<dl class="kv"><dt>Episodes</dt><dd><b>${r.episodes}</b></dd><dt>Timesteps in total</dt><dd>${r.total_timesteps}</dd><dt>Episodes with a video</dt><dd>${r.with_video} of ${r.episodes}</dd></dl>
          <h3 class="mt">Episode lengths</h3>
          <table class="t" style="max-width:320px"><thead><tr><th class="num">Timesteps</th><th class="num">Episodes</th></tr></thead><tbody>${counts}</tbody></table>
          <div class="hint ${same ? "ok" : "warn"} small mt">${same ? "Every episode has the same length." : "The episodes have different lengths. That is fine for the training code, but check that no episode was cut short by mistake."}</div>
          ${r.issues.length ? `<h3 class="mt">Things to look at</h3>${r.issues.map(t => checkRow({ ok: false, level: "warn", text: t })).join("")}` : `<div class="mt">${checkRow({ ok: true, text: "No missing or broken timestep files were found." })}</div>`}
          <p class="small dim mt">File names only. Open an episode to check what is inside.</p>`,
        buttons: [{ label: "Close", cls: "primary" }],
      });
    },

    async inspect(el, ev, ctx) {
      if (!ep) return;
      const stepNo = ep.order[k];
      const r = (await ctx.get(`/api/timestep?${qs()}&k=${stepNo}`)).data;
      const rows = r.keys.map(x => {
        const type = x.type === "ndarray" ? `${esc(x.dtype)} (${x.shape.join(", ")}${x.shape.length === 1 ? "," : ""})` : esc(x.type);
        const val = x.repr !== undefined ? `<pre class="term" style="max-height:220px;overflow:auto;white-space:pre">${esc(x.repr)}</pre>`
          : x.value !== undefined ? `<code>${esc(x.value)}</code>` : '<span class="dim">None</span>';
        return `<tr><td class="mono" style="vertical-align:top">${esc(x.key)}</td><td class="dim nowrap" style="vertical-align:top">${type}</td><td style="min-width:0">${val}</td></tr>`;
      }).join("");
      modal({
        title: `${ep.episode} / ${r.file}`, wide: true,
        sub: "Every key of this pickle file, as Python sees it (what <code>data_inspect.py</code> prints).",
        body: `<div class="tscroll"><table class="t fixed" style="min-width:560px"><colgroup><col style="width:28%"><col style="width:18%"><col></colgroup><thead><tr><th>Key</th><th>Type</th><th>Value</th></tr></thead><tbody>${rows}</tbody></table></div>`,
        buttons: [{ label: "Close", cls: "primary" }],
      });
    },

    async trash(el, ev, ctx) {
      if (!ep) return;
      const name = ep.episode;
      const ok = await confirmDialog("Remove " + name + "?", `The folder <code>${esc(name)}</code> of <code>${esc(ep.dataset)}</code> is moved into the <code>.trash</code> folder of the dataset. Nothing is deleted — you can move it back by hand.`, "Move to .trash", "danger");
      if (!ok) return;
      play(false);
      const r = await ctx.act("data_trash_episode", { root: sel.root, dataset: sel.dataset, episode: name }, { say: true });
      if (r.ok) { ep = null; sel.episode = null; await loadRoot(sel.dataset, null); }
    },
  },
};

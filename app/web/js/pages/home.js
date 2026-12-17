// Home: the console for everyday work. One round button brings the whole system up; around it the
// live hand, the four fingertip maps, the camera and the episode recorder (format:
// timestepN.pkl + episode_video.mp4), with the folder the episodes are saved in.
// Keys as in manus_datacollection.py:  S start · Y keep · N discard   (and A = arm).
import {
  $, apiAttr, confirmDialog, dot, esc, fingerTag, icon, pill, setClass, setField, setHTML, setText,
  tildePath, FINGERS,
} from "../ui.js";
import { handView, view3dHTML } from "../hand3d.js";
import { delta, drawTip, summary } from "../tactile.js";
import { canDialog, enabledFingers, folderDialog, unitActive } from "../widgets.js";

const FULL_SCALE = 800;           // sensor counts that fill a fingertip map (the Sensors page can zoom further)
let rootEl = null;
let saveTimer = null;
let flush = null;                 // sends the edited settings now (set in mount)
const CAMS = [1, 2];
const camOn = { 1: false, 2: false };        // is the live picture of this camera being shown?
let guardSys = 0, guardRec = 0;    // clicks on buttons that were swapped a moment ago are ignored (double clicks): Start/Stop and the episode buttons separately
let lastRec = null;               // recorder state of the last refresh
let lastCore = null;              // what the round button did at the last refresh
let modeSent = null;              // { v, until, done }: a mode chosen here that the recorder has not confirmed yet
let pathBusy = false;             // the folder typed into "Save to" is being stored
// Fields the user changed and the recorder has not confirmed yet: name -> { v: the value sent, until: time }.
// Such a field is never overwritten by a refresh, and ONLY such fields are sent - so a refresh that is a
// moment out of date can neither put an old value back into the form nor send an old value again.
const edited = new Map();

function fieldValue(el) {
  if (el.type === "checkbox") return el.checked;
  if (el.type === "number") return el.value === "" ? undefined : Number(el.value);
  return el.value.trim();
}
/** the fields the user changed and that still wait to be sent */
function editedPatch() {
  const patch = {};
  if (!rootEl) return patch;
  for (const [name, e] of edited) {
    if (e.v !== undefined) continue;                     // already sent, waiting for the recorder's state
    const el = rootEl.querySelector(`#rSet [name="${name}"]`);
    const v = el ? fieldValue(el) : undefined;
    if (v !== undefined) patch[name] = v;
  }
  return patch;
}
const sameValue = (a, b) => (typeof a === "number" || typeof b === "number") ? Number(a) === Number(b) : String(a) === String(b);

const MODE = {
  manus: { name: "Glove", run: "Glove drives the hand", tip: "Manus glove teleoperation, as manus_datacollection.py" },
  jog: { name: "Sliders", run: "Sliders drive the hand", tip: "The joint sliders of Control → Hand give the command" },
  direct: { name: "Direct", run: "Motors off · move the fingers by hand", tip: "Direct teaching: the motors stay off and you move the fingers by hand" },
};
const RESULT = { success: ["ok", "kept"], auto_success: ["ok", "kept"], discard: ["", "discarded"], failed: ["error", "failed"] };
const CHECK_LABEL = { hand: "Hand", tac_thumb: "Thumb", tac_index: "Index", tac_middle: "Middle", tac_ring: "Ring", manus: "Glove", cmd: "Command", camera: "Camera", camera2: "Camera 2", disk: "Disk" };
const shownMode = s => (modeSent ? modeSent.v : s.recorder.settings.mode);

// ------------------------------------------------------------------ the system
/** what the chosen recording mode needs, each part with its state */
function parts(s) {
  const h = s.health, u = s.units, set = s.recorder.settings, tac = h.tactile || {};
  const en = enabledFingers(s);
  const dead = en.filter(f => !(tac[f] && tac[f].ok));
  const failed = names => names.some(n => u[n] && u[n].state === "failed");
  const kind = (ok, names, busy) => ok ? "ok" : failed(names) ? "error" : busy.some(n => unitActive(u[n])) ? "busy" : "";
  const list = [{ kind: kind(h.hand.ok, ["roscore", "hand"], ["hand"]), what: "hand", start: "Hand" }];
  if (en.length) {
    list.push({
      kind: kind(!dead.length, en.map(f => "tactile_" + f), dead.map(f => "tactile_" + f)),
      what: dead.length === en.length ? "sensors" : dead.join(" + ") + " sensor",
      start: en.length + (en.length === 1 ? " sensor" : " sensors"),
    });
  }
  if (set.mode === "manus") {
    const [unit, what] = !h.manus.ok ? ["manus_pub", "glove"] : !h.bridge.ok ? ["bridge", "ROS bridge"] : ["teleop", "teleoperation"];
    list.push({ kind: kind(h.manus.ok && h.bridge.ok && h.teleop.ok, ["manus_pub", "bridge", "teleop"], [unit]), what, start: "Glove" });
  } else if (set.mode === "jog") {
    list.push({ kind: s.control.owner === "jog" ? "ok" : "", what: "sliders", start: "Sliders" });
  }
  if (set.camera_enabled) {
    const two = !!s.camera2 && set.camera2_enabled, closed = [];
    if (!s.camera.opened) closed.push("camera");
    if (two && !s.camera2.opened) closed.push("camera 2");
    list.push({ kind: closed.length ? "" : "ok", what: closed.join(" + ") || "camera", start: two ? "2 cameras" : "Camera" });
  }
  return list;
}
const guiActive = s => Object.values(s.units).some(u => unitActive(u) && u.name !== "hub1" && u.name !== "hub2");

function sysState(s) {
  const list = parts(s), q = s.sequence;
  const all = list.every(p => p.kind === "ok");
  const any = list.some(p => p.kind !== "") || guiActive(s) || s.control.owner !== "none";
  const stopping = q.running && q.name === "Stop everything";
  let key, title, sub;
  if (q.running) { key = stopping ? "stopping" : "starting"; title = ""; sub = q.step || q.name || ""; }
  else if (all) { key = "on"; title = "Running"; sub = (MODE[s.recorder.settings.mode] || MODE.manus).run; }
  else if (any) { key = "part"; title = "Partly running"; sub = "Missing: " + list.filter(p => p.kind !== "ok").map(p => p.what).join(", "); }
  else { key = "off"; title = "System off"; sub = list.map(p => p.start).join(" · "); }
  return { list, all, any, stopping, key, title, sub };
}
const CORE = {
  off: ["off", "Start"], part: ["part", "Start"], on: ["on", "Stop"], starting: ["busy", "Starting"], stopping: ["busy", "Stopping"],
};

// ------------------------------------------------------------------ episode
function episodeView(s) {
  const r = s.recorder, st = r.state, l = r.last;
  const blocking = r.preflight.filter(c => !c.ok && c.level === "error");
  const armBlock = blocking.filter(c => c.key !== "cmd");
  let buttons, sub = "", cls = "";
  if (st === "idle") {
    if (!s.health.hand.ok) sub = "Start the system first.";
    else if (armBlock.length) { sub = "Not ready: " + armBlock.map(c => c.text).join("; ") + "."; cls = "c-warn"; }
    else if (l && l.error) { sub = l.error; cls = "c-err"; }
    else if (l && l.manus_missing) { sub = l.manus_missing + " timesteps of episode" + l.index + " had no glove data."; cls = "c-warn"; }
    else if (r.message && /WARNING/.test(r.message)) { sub = r.message; cls = "c-warn"; }
    else sub = "Keep the fingertips free while arming.";
    buttons = `<button class="btn primary xl" ${apiAttr("rec_arm", {}, { say: true })} ${armBlock.length ? "disabled" : ""}>Arm <kbd>A</kbd></button>`;
  } else if (st === "armed") {
    if (blocking.length) { sub = "Cannot start: " + blocking.map(c => c.text).join("; ") + "."; cls = "c-warn"; }
    buttons = `<button class="btn ok xl" ${apiAttr("rec_start")} ${blocking.length ? "disabled" : ""}>Record <kbd>S</kbd></button>
      <button class="btn" ${apiAttr("rec_retare", {}, { say: true })} title="Take the tactile zero again. Keep the fingertips free.">Zero</button>
      <button class="btn ghost" ${apiAttr("rec_disarm")}>Disarm</button>`;
  } else {
    buttons = `<button class="btn ok xl" ${apiAttr("rec_keep")}>Keep <kbd>Y</kbd></button>
      <button class="btn danger xl" ${apiAttr("rec_discard")}>Discard <kbd>N</kbd></button>`;
  }
  const state = st === "recording" ? `<span class="pill err"><span class="recdot"></span>rec</span>` : st === "armed" ? pill("ok", "armed") : pill("", "idle");
  const title = "episode" + (st === "recording" ? r.episode_index : r.next_index);
  // only what is NOT fine is shown: a row of green marks tells nobody anything
  const pre = s.health.hand.ok ? r.preflight.filter(c => !c.ok).map(c =>
    `<span class="tag ${c.level === "error" ? "error" : "warn"}" title="${esc(c.text)}">${dot("")}${esc(CHECK_LABEL[c.key] || c.key)}</span>`).join("") : "";
  return { buttons, sub, cls, state, title, pre };
}

// While an episode is being recorded its folder already exists, so it is not counted yet (Discard removes it again).
function savedCount(r) {
  const rec = r.state === "recording" && r.episode_index != null;
  return Math.max(0, r.existing_episodes - (rec ? 1 : 0));
}

function sessionHTML(s) {
  const r = s.recorder;
  const rows = r.session.slice().reverse().map(e => {
    const [k, label] = e.trashed ? ["", "in .trash"] : (RESULT[e.result] || ["", e.result]);
    return `<div class="se"><span class="nm">episode${e.index}</span>${pill(k, label)}
      <span class="meta">${e.timesteps} steps · ${e.duration} s${e.dataset && e.dataset !== r.settings.dataset ? " · " + esc(e.dataset) : ""}</span>
      ${e.kept && !e.trashed ? `<button class="btn sm ghost" data-nav="data" data-arg="0|${esc(e.dataset)}|episode${e.index}">View</button>` : e.error ? `<span class="tiny c-err" title="${esc(e.error)}">why?</span>` : "<span></span>"}</div>`;
  }).join("");
  return rows || `<div class="empty cap">No episodes yet</div>`;
}

/** "Save to": while nobody types in it the field shows the END of a long path (the part that matters), marked with "…" in front */
function showPathEnd(path) {
  const typing = document.activeElement === path;
  if (!typing) path.scrollLeft = path.scrollWidth;
  path.parentElement.classList.toggle("cut", !typing && path.scrollLeft > 2);
}

const pad = (n, max) => String(n).padStart(Math.max(3, String(max).length), "0");
function drawCounter(s, rec) {
  const set = s.recorder.settings, on = !!rec && rec.state === "recording";
  const total = (set.max_timestep / set.ctrl_freq).toFixed(1);
  setText($("#rBig", rootEl), pad(on ? rec.timestep : 0, set.max_timestep));
  setText($("#rOf", rootEl), "/ " + set.max_timestep);
  setText($("#rEl", rootEl), on ? rec.elapsed.toFixed(1) + " / " + total + " s" : total + " s");
  const bar = $("#rBar", rootEl);
  if (bar) bar.style.width = (on ? Math.min(100, rec.timestep / set.max_timestep * 100) : 0).toFixed(1) + "%";
}

/** state of camera 1 or 2 (undefined: the running GUI program knows only one camera) */
const camState = (s, n) => n === 1 ? s.camera : s.camera2;
const camKey = n => n === 1 ? "camera_device" : "camera2_device";

function devOptions(s, n) {
  const hw = s.system ? s.system.hardware : {}, names = {};
  for (const c of hw.camera_list || []) names[c.device] = c.name;
  const devs = hw.camera_list ? hw.camera_list.map(c => c.device)
    : (hw.cameras || []).map(d => parseInt(String(d).replace(/\D+/g, ""), 10)).filter(v => !Number.isNaN(v));
  const cur = s.config.recorder[camKey(n)];
  const all = Array.from(new Set(devs.concat([cur]))).sort((a, b) => a - b);
  return all.map(d => `<option value="${d}" ${d === cur ? "selected" : ""}>${esc(names[d] ? `${names[d]} (video${d})` : `/dev/video${d}`)}</option>`).join("");
}

function camCard(n) {
  return `<section class="card" id="hCamCard${n}">
            <header><h2>Camera${n === 1 ? "" : " 2"}</h2><span class="spacer"></span><span id="rCamRec${n}"></span><span class="cap num" id="rCamStat${n}"></span></header>
            <div class="cam"><img id="rCamImg${n}" alt="" style="display:none"><span id="rCamOff${n}">Camera closed</span></div>
            <div class="pathrow mt"><select id="rDev${n}" data-cam="${n}" aria-label="Device of camera ${n}"></select><span id="rCamBtn${n}"></span></div>
            <div class="ep-note c-err" id="rCamNote${n}"></div>
          </section>`;
}

function drawCamera(s, n, rec) {
  const c = camState(s, n);
  $("#hCamCard" + n, rootEl).classList.toggle("hide", !c);
  if (!c) return;
  const dev = $("#rDev" + n, rootEl);
  if (document.activeElement !== dev) setHTML(dev, devOptions(s, n));
  dev.disabled = !!c.opened;
  setHTML($("#rCamBtn" + n, rootEl), c.opened
    ? `<button class="btn" ${apiAttr("camera_close", { camera: n })} ${rec ? "disabled" : ""}>Close</button>`
    : `<button class="btn" data-do="camOpen" data-cam="${n}">Open</button>`);
  setText($("#rCamStat" + n, rootEl), c.recording ? c.rec_frames + " frames" : c.opened ? `${c.width} × ${c.height} · ${Math.round(c.fps)} fps${c.synthetic ? " · sim" : ""}` : "");
  setHTML($("#rCamRec" + n, rootEl), c.recording ? `<span class="pill err"><span class="recdot"></span>rec</span>` : "");
  setText($("#rCamNote" + n, rootEl), !c.opened && c.error ? c.error : "");
  const img = $("#rCamImg" + n, rootEl), off = $("#rCamOff" + n, rootEl);
  if (c.opened && !camOn[n]) {
    camOn[n] = true;
    img.onerror = () => { setTimeout(() => { camOn[n] = false; }, 800); };      // stream refused or broken: ask again with the next update
    img.src = `/api/camera.mjpg?cam=${n}&t=${Date.now()}`; img.style.display = ""; off.style.display = "none";
  }
  if (!c.opened && (camOn[n] || img.style.display !== "none")) { camOn[n] = false; img.removeAttribute("src"); img.style.display = "none"; off.style.display = ""; }
}

const CORE_SVG = `<svg viewBox="0 0 200 200" aria-hidden="true"><circle class="r0" cx="100" cy="100" r="97"/>
  <circle class="r1" cx="100" cy="100" r="92"/><circle class="r2" cx="100" cy="100" r="80"/>
  <circle class="r3" cx="100" cy="100" r="68"/><circle class="r4" cx="100" cy="100" r="58"/></svg>`;

const page = {
  id: "home", title: "Home",

  mount(root, ctx) {
    rootEl = root;
    for (const n of CAMS) camOn[n] = false;
    lastRec = null;
    lastCore = null;
    modeSent = null;
    pathBusy = false;
    root.innerHTML = `
      <div class="home">
        <div class="hcol hc-l">
          <section class="card" id="hSys">
            <header><h2>System</h2></header>
            <div class="sysbox">
              <button class="core off" id="hCore" data-do="sysToggle">${CORE_SVG}
                <span class="lbl"><b id="hCoreT">Start</b><small id="hSysTitle"></small></span></button>
              <div class="sys-state"><span id="hSysSub"></span></div>
              <div class="scanbar hide" id="hSeq"></div>
              <div class="sys-act" id="hSysBtn"></div>
              <div class="hide" id="hSeqErr"></div>
              <div class="seg" id="hMode" role="group" aria-label="Recording mode">${Object.keys(MODE).map(m =>
                `<button data-do="mode" data-mode="${m}" title="${esc(MODE[m].tip)}">${MODE[m].name}</button>`).join("")}</div>
            </div>
          </section>
          <section class="card ep fill" id="rMainCard">
            <header><h2>Episode</h2><span class="cap num" id="rTitle"></span><span class="spacer"></span><span id="rState"></span></header>
            <div class="counter"><span class="big" id="rBig">000</span><span class="of" id="rOf"></span><span class="el" id="rEl"></span></div>
            <div class="prog"><i id="rBar"></i></div>
            <div class="ep-btns" id="rBtns"></div>
            <div class="ep-note" id="rSub"></div>
            <div class="tags mt" id="rPre"></div>
            <div class="ep-set" id="rSet">
              <div class="f"><span class="row nowrap"><span class="grow">Save to</span><span class="num" id="rCount"></span></span>
                <div class="pathrow"><span class="pathbox" id="rPathBox"><input type="text" id="rPath" class="mono" spellcheck="false" autocomplete="off" aria-label="Folder the episodes are saved in"
                    title="Type a path and press Enter, or choose a folder."></span>
                  <button class="btn ico" data-do="browse" id="rBrowse" title="Choose a folder" aria-label="Choose a folder">${icon("folder")}</button></div></div>
              <div class="ep-par">
                <label class="f"><span>Steps</span><input type="number" name="max_timestep" min="1" max="100000" step="1" title="Timesteps per episode. The episode is kept by itself at the last one."></label>
                <label class="f"><span>Rate Hz</span><input type="number" name="ctrl_freq" min="1" max="100" step="1"></label>
                <label class="switch" title="Record video with the episodes (episode_video.mp4)"><input type="checkbox" name="camera_enabled"><i></i>Video</label>
                <label class="switch" id="rVid2" title="Record the second camera too (episode_video2.mp4). Needs Video to be on."><input type="checkbox" name="camera2_enabled"><i></i>Camera 2</label>
                <label class="switch" title="Refuse to record while an enabled fingertip sensor gives no data"><input type="checkbox" name="require_all_sensors"><i></i>All sensors</label>
              </div>
            </div>
          </section>
        </div>
        <div class="hcol hc-c">
          <section class="card hand-card fill" id="hHandCard">
            <header><h2>Hand</h2><span class="spacer"></span><span class="cap num" id="hHandStat"></span></header>
            ${view3dHTML("", false)}
          </section>
          <section class="card" id="hTacCard">
            <header><h2>Tactile</h2><span class="spacer"></span>
              <button class="btn sm ghost" ${apiAttr("tare", {}, { say: true })} title="Take the present readings as zero. Keep the fingertips free.">Zero</button>
              <button class="btn sm ghost" data-nav="sensors">Sensors</button></header>
            <div class="tacs">${FINGERS.map(f => `<div class="tip-card f-${f}">
              <div class="tip-h">${fingerTag(f)}<b id="hTipV-${f}"></b></div>
              <canvas id="hTip-${f}"></canvas><div class="meter"><i id="hTipM-${f}"></i></div></div>`).join("")}</div>
          </section>
        </div>
        <div class="hcol hc-r">
          ${CAMS.map(camCard).join("\n          ")}
          <section class="card ses-card fill" id="hSesCard">
            <header><h2>Session</h2><span class="spacer"></span><span id="rUndo"></span></header>
            <div class="sess" id="rSess"></div>
          </section>
        </div>
      </div>`;
    const hv = handView().attach($(".view3d", root));
    if (ctx.state) hv.setSide(ctx.state.config.hand.side);

    const form = $("#rSet", root);
    edited.clear();
    const send = async () => {
      clearTimeout(saveTimer);
      if (!rootEl) return;
      const patch = editedPatch();
      const names = Object.keys(patch);
      if (!names.length) return;
      for (const n of names) edited.set(n, { v: patch[n], until: Infinity });      // sent: keep the field until it is confirmed
      const r = await ctx.act("rec_settings", { patch });
      for (const n of names) {
        const e = edited.get(n);
        if (!e || !sameValue(e.v, patch[n])) continue;                              // edited again meanwhile: that edit decides
        if (r.ok) e.until = performance.now() + 3000;                                // released when the state shows it (see update), at the latest then
        else edited.delete(n);                                                       // refused: show the recorder's value again
      }
      if (!rootEl) return;
      if (!r.ok && ctx.state) page.update(ctx.state, ctx);       // refused: the form shows the recorder's values again
    };
    flush = async () => { await send(); if (modeSent && modeSent.done) await modeSent.done; };
    const later = (name, ms) => { if (name) edited.set(name, { v: undefined, until: Infinity }); clearTimeout(saveTimer); saveTimer = setTimeout(send, ms); };
    form.addEventListener("input", e => { if (e.target.name) later(e.target.name, e.target.type === "number" ? 900 : 300); });   // while typing: wait for a pause
    form.addEventListener("change", e => { if (e.target.name) later(e.target.name, 250); });                                      // field left / option chosen
    // "Save to": Enter (or leaving the field) stores the typed folder; Esc puts the present one back
    const path = $("#rPath", root);
    const setPath = async () => {
      const s = ctx.state;
      if (!s || pathBusy || !rootEl) return;
      const typed = path.value.trim(), now = tildePath(s.recorder.dataset_dir);
      if (!typed || typed === now) { path.value = now; return; }
      pathBusy = true;
      const r = await ctx.act("rec_folder", { path: typed }, { say: true });
      pathBusy = false;
      if (!r.ok && rootEl && ctx.state) path.value = tildePath(ctx.state.recorder.dataset_dir);
    };
    path.addEventListener("keydown", e => {
      if (e.key === "Enter") { e.preventDefault(); path.blur(); }
      else if (e.key === "Escape" && ctx.state) { path.value = tildePath(ctx.state.recorder.dataset_dir); }
    });
    path.addEventListener("change", setPath);
    path.addEventListener("focus", () => showPathEnd(path));
    path.addEventListener("blur", () => showPathEnd(path));
    root.addEventListener("change", e => { if (e.target.matches("select[data-cam]")) ctx.act("settings_update", { patch: { recorder: { [camKey(Number(e.target.dataset.cam))]: Number(e.target.value) } } }, { quiet: true }); });
    // a button that has just taken the place of another one does not react for a moment: the second
    // click of a double click must never land on "Keep", "Record" or "Stop"
    root.addEventListener("click", e => {
      const now = performance.now();
      if ((now < guardSys && e.target.closest("#hSysBtn, #hCore")) || (now < guardRec && e.target.closest("#rBtns"))) { e.stopPropagation(); e.preventDefault(); }
    }, true);
  },

  unmount(ctx) {
    clearTimeout(saveTimer);
    const left = editedPatch();
    if (Object.keys(left).length) ctx.act("rec_settings", { patch: left });        // do not lose an edit made just before leaving the page
    edited.clear();
    flush = null;
    modeSent = null;
    handView().detach();
    const img = rootEl && $("#rCamImg", rootEl);
    if (img) img.removeAttribute("src");
    rootEl = null;
  },

  update(s, ctx) {
    if (!rootEl) return;
    handView().setSide(s.config.hand.side);
    const r = s.recorder, q = s.sequence, set = r.settings, rec = r.state === "recording";
    // the system
    const st = sysState(s);
    const [coreCls, coreText] = CORE[st.key];
    const core = $("#hCore", rootEl);
    if (lastCore !== st.key) {
      if (lastCore !== null) guardSys = performance.now() + 400;
      lastCore = st.key;
      core.className = "core " + coreCls;
      core.disabled = q.running;
      core.setAttribute("aria-label", st.key === "on" ? "Stop the system" : "Start the system");
    }
    setText($("#hCoreT", rootEl), coreText);
    setText($("#hSysTitle", rootEl), st.title);
    setText($("#hSysSub", rootEl), st.sub);
    setClass($("#hSeq", rootEl), "hide", !q.running);
    if (setHTML($("#hSysBtn", rootEl), st.key === "part" ? `<button class="btn sm danger" data-do="sysStop">Stop</button>`
      : st.key === "starting" ? `<button class="btn sm ghost" ${apiAttr("sequence_cancel")}>Cancel</button>` : "")) guardSys = performance.now() + 400;
    const lastLine = q.log.length ? q.log[q.log.length - 1] : null;
    const failed = !q.running && q.ok === false && lastLine && !st.all;
    const err = $("#hSeqErr", rootEl);
    setClass(err, "hide", !failed);
    setHTML(err, failed ? `<div class="hint ${lastLine.level === "warn" ? "warn" : "err"}">${esc(lastLine.text)}<br>
      <button class="linkbtn" data-nav="mission">Step by step</button> · <button class="linkbtn" data-log="gui">Log</button></div>` : "");
    if (modeSent && (sameValue(set.mode, modeSent.v) || performance.now() > modeSent.until)) modeSent = null;
    for (const b of $("#hMode", rootEl).children) {
      b.classList.toggle("on", b.dataset.mode === shownMode(s));
      b.disabled = rec;
    }
    // episode
    const v = episodeView(s);
    setHTML($("#rBtns", rootEl), v.buttons);
    if (r.state !== lastRec) { if (lastRec !== null) guardRec = performance.now() + 400; lastRec = r.state; }
    setHTML($("#rState", rootEl), v.state);
    setText($("#rTitle", rootEl), v.title);
    const sub = $("#rSub", rootEl);
    sub.className = "ep-note " + v.cls;
    setText(sub, v.sub);
    setHTML($("#rPre", rootEl), v.pre);
    const n = savedCount(r);
    setText($("#rCount", rootEl), n + (n === 1 ? " episode" : " episodes"));
    const card = $("#rMainCard", rootEl);
    setClass(card, "recording", rec);
    setClass(card, "glow-err", rec);
    setClass(card, "glow-ok", r.state === "armed");
    drawCounter(s, ctx.tm ? ctx.tm.rec : null);
    setHTML($("#rSess", rootEl), sessionHTML(s));
    const kept = r.session.filter(e => e.kept && !e.trashed).length;
    setHTML($("#rUndo", rootEl), kept ? `<button class="btn sm ghost" ${apiAttr("rec_trash_last", {}, { confirm: "The newest kept episode of this session is moved into the “.trash” folder of the dataset. Nothing is deleted.", title: "Undo the last episode?", say: true })} ${rec ? "disabled" : ""}>Undo last</button>` : "");
    // settings
    const form = $("#rSet", rootEl);
    for (const el of form.querySelectorAll("[name]")) {
      const e = edited.get(el.name);
      // a sent value is confirmed when the recorder's state shows it (or, if the recorder tidied the value, a moment later)
      if (e && e.v !== undefined && (sameValue(set[el.name], e.v) || performance.now() > e.until)) edited.delete(el.name);
      if (!edited.has(el.name)) setField(el, set[el.name]);
      el.disabled = rec;
    }
    const path = $("#rPath", rootEl);
    if (!pathBusy) setField(path, tildePath(r.dataset_dir));
    path.disabled = rec;
    path.parentElement.classList.toggle("off", rec);
    showPathEnd(path);
    const tip = tildePath(r.dataset_dir) + "\nType a path and press Enter, or choose a folder.";      // pointing at the field reads the whole path
    if (path.title !== tip) path.title = tip;
    $("#rBrowse", rootEl).disabled = rec;
    // cameras
    for (const n of CAMS) drawCamera(s, n, rec);
    $("#rVid2", rootEl).classList.toggle("hide", !s.camera2);
  },

  frame(tm, ctx) {
    if (!rootEl) return;
    const hv = handView(), h = tm.hand, live = !!h && h.age < 0.5;
    hv.setLive(live);
    if (live) hv.setPose(h.pos);
    const cmdFresh = tm.cmd && tm.cmd.age < 0.5 && tm.cmd.pos.length >= 16;
    hv.setGhost(tm.jog.enabled && tm.jog.target.length >= 16 ? tm.jog.target : cmdFresh ? tm.cmd.pos : null);
    const zero = (ctx.tare && ctx.tare.fingers) || {};
    const en = ctx.state ? ctx.state.sensors : null;
    for (const f of FINGERS) {
      const t = tm.tac[f], cv = $("#hTip-" + f, rootEl);
      const stale = !t || t.age > 0.6;
      const d = t && zero[f] ? delta(t.raw, zero[f]) : null;
      const max = stale || !d ? 0 : summary(d).max;
      const lv = Math.min(1, max / FULL_SCALE);
      hv.setTip(f, lv);
      if (cv && cv.clientWidth > 4) {
        drawTip(cv, f, d, t ? t.n : 30, {
          mode: "upright", fullScale: FULL_SCALE, stale,
          message: en && en[f] && !en[f].enable ? "off" : !t ? "no data" : !zero[f] ? "zero …" : stale ? "stopped" : "",
        });
      }
      setText($("#hTipV-" + f, rootEl), stale || !d ? "" : String(Math.round(max)));
      const m = $("#hTipM-" + f, rootEl);
      if (m) m.style.width = (lv * 100).toFixed(0) + "%";
    }
    setText($("#hHandStat", rootEl), live ? Math.round(h.hz / 10) * 10 + " Hz" : "No data");
    if (ctx.state) drawCounter(ctx.state, tm.rec);
  },

  keys(ev, ctx) {
    const s = ctx.state;
    if (!s) return false;
    const st = s.recorder.state, k = ev.key.toLowerCase();
    if (k === "a" && st === "idle") {
      if (!s.recorder.preflight.some(c => !c.ok && c.level === "error" && c.key !== "cmd")) ctx.act("rec_arm", {}, { say: true });
      return true;
    }
    if (k === "s" && st === "armed") { ctx.act("rec_start"); return true; }
    if (k === "y" && st === "recording") { ctx.act("rec_keep"); return true; }
    if (k === "n" && st === "recording") { ctx.act("rec_discard"); return true; }
    return false;
  },

  handlers: {
    /** the round button: Stop when everything runs, otherwise Start (of whatever is still missing) */
    sysToggle(el, ev, ctx) {
      const s = ctx.state;
      if (!s || s.sequence.running) return;
      return sysState(s).all ? page.handlers.sysStop(el, ev, ctx) : page.handlers.sysStart(el, ev, ctx);
    },
    /** the one-click start: CAN bus (if it is down) -> one question -> the back end starts everything in order */
    async sysStart(el, ev, ctx) {
      if (!ctx.state || ctx.state.sequence.running) return;
      if (flush) await flush();                                  // the mode chosen a moment ago is the one that is started
      const s = ctx.state, h = s.health, tac = h.tactile || {}, set = s.recorder.settings;
      const down = enabledFingers(s).filter(f => !(tac[f] && tac[f].ok) && !unitActive(s.units["tactile_" + f]) && !(s.external.tactile || {})[f])
        .filter(f => !(s.can.find(c => c.name === s.sensors[f].channel) || {}).up);
      if (down.length && !(await canDialog(ctx, "up"))) return;
      const hand = !h.hand.ok, tele = set.mode === "manus" && !h.teleop.ok, jog = set.mode === "jog" && s.control.owner !== "jog";
      if ((!ctx.sim && hand) || tele || jog) {
        const lines = [];
        if (!ctx.sim && hand) lines.push("This connects to the <b>real hand</b>. Its power supply must be on, and nothing may be within reach of the fingers.");
        if (tele) lines.push("Glove mode: the hand moves to its <b>straight home pose</b>, then follows your glove. Hold your gloved hand open and flat.");
        if (jog) lines.push("Slider mode: the motors switch on and the hand <b>holds the pose it has right now</b>.");
        if (set.mode === "direct") lines.push("Direct teaching: the motors stay off.");
        lines.push("<b>E-STOP</b> or the <kbd>Esc</kbd> key lets the hand go limp at once.");
        if (!(await confirmDialog("Start the system?", lines.join("<br><br>"), tele ? "Start — the hand will move" : "Start"))) return;
      }
      await ctx.act("start_all", { what: "session" });
    },
    async sysStop(el, ev, ctx) {
      const rec = ctx.state && ctx.state.recorder.state === "recording";
      const ok = await confirmDialog("Stop everything?",
        (rec ? "<b>The episode that is being recorded is discarded.</b><br><br>" : "") +
        "Motors off, then every program the GUI started is stopped.", "Stop everything", "danger");
      if (ok) await ctx.act("stop_all", {});
    },
    /** the recording mode; shown at once, and kept until the recorder confirms it */
    mode(el, ev, ctx) {
      const v = el.dataset.mode, s = ctx.state;
      if (!s || !MODE[v] || s.recorder.state === "recording" || shownMode(s) === v) return;
      const mine = { v, until: performance.now() + 3000, done: null };
      modeSent = mine;
      for (const b of el.parentNode.children) b.classList.toggle("on", b === el);
      mine.done = ctx.act("rec_settings", { patch: { mode: v } }).then(r => {
        if (!r.ok && modeSent === mine) { modeSent = null; if (rootEl && ctx.state) page.update(ctx.state, ctx); }
      });
      return mine.done;
    },
    browse(el, ev, ctx) { return folderDialog(ctx); },
    camOpen(el, ev, ctx) { const n = Number(el.dataset.cam); return ctx.act("camera_open", { camera: n, device: Number($("#rDev" + n, rootEl).value) }, { say: true }); },
  },
};
export default page;

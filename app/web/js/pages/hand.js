// Hand: controller, grasp-library buttons (the keyboard node of the terminal
// method), manual joint control with sliders, saved poses and the zero check.
import {
  $, $$, apiAttr, confirmDialog, dot, esc, fingerTag, fmtDate, icon, pill, setClass, setHTML, setText, termBlock,
  FINGERS, JOINT_FINGER,
} from "../ui.js";
import { bindViewButtons, handView, view3dHTML } from "../hand3d.js";
import { delta, summary } from "../tactile.js";
import { HAND_START_CONFIRM, unitRow } from "../widgets.js";

let rootEl = null;
const ui = { keys: false, deg: false, dragging: -1, sending: false, pending: false, jogBusy: false, lastSent: 0 };
const SHORT = ["abd", "MCP", "PIP", "DIP", "abd", "MCP", "PIP", "DIP", "abd", "MCP", "PIP", "DIP", "rot", "abd", "MCP", "IP"];
const ORDER = ["thumb", "index", "middle", "ring"];           // how the slider groups are laid out
const JOINTS = { index: [0, 1, 2, 3], middle: [4, 5, 6, 7], ring: [8, 9, 10, 11], thumb: [12, 13, 14, 15] };

const fmtAngle = v => ui.deg ? (v * 57.2958).toFixed(0) + "°" : v.toFixed(2);

function slidersHTML(s) {
  const lim = s.joint_limits;
  return ORDER.map(f => `<div class="jgroup f-${f}"><h4>${fingerTag(f)}</h4>${JOINTS[f].map(i => {
    const [lo, hi] = lim[i];
    const zero = lo < 0 && hi > 0 ? `<i class="zero" style="left:calc(8px + ${((0 - lo) / (hi - lo)).toFixed(4)} * (100% - 16px))"></i>` : "";
    return `<div class="jrow" title="joint ${i} · ${esc(s.joint_labels[i])} · ${lo} … ${hi} rad">
      <span class="lab"><span class="dim num">${String(i).padStart(2, "0")}</span> ${SHORT[i]}</span>
      <div class="jtrack">${zero}<i class="meas" id="hM-${i}"></i><input type="range" data-j="${i}" min="${lo}" max="${hi}" step="0.005" value="0" disabled></div>
      <span class="val" id="hV-${i}">—</span></div>`;
  }).join("")}</div>`).join("");
}

function ctlHTML(s) {
  const u = s.units.hand, h = s.health.hand, c = s.control;
  const owner = { none: "nobody", jog: c.policy ? (c.policy_from === "terminal" ? "a policy (hu run in a terminal)" : "a policy (Learn page)") : "the sliders", teleop: "the glove", script: "a lab script" }[c.owner];
  let html = unitRow(u, { external: s.external.hand, confirm: s.sim ? null : HAND_START_CONFIRM, confirmTitle: "Start the hand controller?" });
  html += `<dl class="kv mt"><dt>Controller</dt><dd>${esc(s.config.hand.side)} hand · <code>${esc(s.config.hand.controller)}</code>${s.sim && s.config.hand.controller !== "grasp" ? '<div class="tiny dim">the simulated hand always behaves like <code>grasp</code></div>' : ""}</dd>
    <dt>In control</dt><dd>${dot(c.owner === "none" ? "" : "busy")} ${esc(owner)}</dd>
    <dt>Last command</dt><dd id="hLast">—</dd></dl>`;
  if (c.foreign && c.foreign.length) html += `<div class="hint err mt">Another program is sending joint commands: <b>${esc(c.foreign.join(", "))}</b>. Stop it first.</div>`;
  if (s.external.hand) html += `<div class="hint mt">Started outside the GUI (${esc((s.external.hand_nodes || []).join(", "))}): the GUI can command it, but not stop it.</div>`;
  if (!s.sim && !h.ok && s.system && !s.system.hardware.peak.count) html += `<div class="hint warn mt">No PCAN-USB adapter (<code>/dev/pcanusb*</code>). Plug in the hand's USB cable and switch its power supply on.</div>`;
  html += `<div class="row mt"><button class="btn sm danger" ${apiAttr("lib", { cmd: "off" })} ${h.ok ? "" : "disabled"}>Motors off</button>
    <button class="btn sm" ${apiAttr("hold", {}, { say: true })} ${h.ok && (!s.hand_ctl || !s.hand_ctl.lib || s.hand_ctl.lib.includes("pdControl")) ? "" : "disabled"} title="save + pdControl: hold the pose the hand has right now">Hold pose</button>
    ${!s.sim ? `<button class="btn sm ghost" ${apiAttr("unit_start", { name: "rviz" })} ${h.ok ? "" : "disabled"}>RViz</button>` : ""}</div>
    <div class="mt">${termBlock(u ? u.terminal : [])}</div>`;
  return html;
}

function libHTML(s) {
  const ok = s.health.hand.ok, policy = !!s.control.policy;
  const blocked = s.control.owner === "teleop" || s.control.owner === "script" || policy;
  const hc = s.hand_ctl || { name: "grasp", lib: null, joint_cmd: true };
  const knows = c => !hc.lib || hc.lib.includes(c.cmd);          // lib === null: the controller knows every word
  const known = s.lib_commands.filter(knows).map(c => c.title).join(", ");
  return `<div class="libgrid">${s.lib_commands.map(c => `<button class="libbtn ${c.cmd === "off" ? "off" : ""}" data-lib="${c.cmd}" ${apiAttr("lib", { cmd: c.cmd })} ${ok && knows(c) && !(blocked && c.cmd !== "off") ? "" : "disabled"} title="${esc(knows(c) ? c.desc : "The controller “" + hc.name + "” does not know this command.")}">
      <span>${esc(c.title)}</span><kbd>${esc(c.key)}</kbd></button>`).join("")}</div>
    ${hc.lib ? `<div class="hint warn mt">The controller <code>${esc(hc.name)}</code> only understands: <b>${esc(known)}</b>. ${hc.joint_cmd ? "" : "It takes torque commands only: sliders, saved poses and the glove cannot move the hand. "}The normal choice is <code>grasp</code> — <button class="linkbtn" data-nav="settings">Settings</button>.</div>` : ""}
    ${blocked ? `<div class="hint warn mt">${policy ? "A policy" : "The teleoperation"} drives the hand: pose buttons are locked. Motors off and E-STOP always work.</div>` : ""}`;
}

function posesHTML(s) {
  const on = s.control.owner === "jog" && !s.control.policy;
  return `<div class="list" style="max-height:230px">${s.poses.map(p => `<div class="it" style="cursor:default">
      <span>${esc(p.name)}</span>${p.builtin ? '<span class="pill">built-in</span>' : ""}
      <span class="c" ${on ? "" : `title="${s.control.policy ? "A policy drives the hand" : "Switch joint control on first"}"`}><button class="btn sm ${on ? "primary" : ""}" ${apiAttr("pose_go", { name: p.name })} ${on ? "" : "disabled"}>Go</button>
      ${p.builtin ? "" : `<button class="btn sm ghost ico" title="Delete this pose" ${apiAttr("pose_delete", { name: p.name }, { confirm: "Delete the saved pose “" + p.name + "”?", title: "Delete pose" })}>${icon("trash")}</button>`}</span></div>`).join("")}</div>`;
}

function zeroHTML(s) {
  const r = s.zero_report;
  if (!r) return "";
  const rows = r.rows.map(q => `<tr><td class="num dim">${String(q.joint).padStart(2, "0")}</td><td>${esc(q.label)}</td><td class="num">${q.pos.toFixed(3)}</td>
    <td class="num">${q.has_zero ? (q.deg > 0 ? "+" : "") + q.deg + "°" : '<span class="dim">cannot reach 0</span>'}</td>
    <td>${q.outside ? pill("error", "outside its range") : q.ok === null ? "" : pill(q.ok ? "ok" : "warn", q.ok ? "ok" : "off")}</td></tr>`).join("");
  return `<div class="hint ${r.ok ? "ok" : "warn"}">${r.ok ? `Every joint that can reach zero reads within ${r.tolerance} rad of it.` : `Largest deviation: <b>${r.max_dev} rad</b> (${(r.max_dev * 57.2958).toFixed(1)}°). Were the fingers really straight? <button class="linkbtn" data-nav="guide" data-arg="04_HAND.md">If a joint is off</button>`}
      <span class="dim">${fmtDate(r.t)} · ${esc(r.side)} hand</span></div>
    <div style="max-height:300px;overflow:auto" class="mt"><table class="t"><thead><tr><th>#</th><th>Joint</th><th class="num">Reads (rad)</th><th class="num">From zero</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

async function sendTarget(ctx) {
  if (ui.sending) { ui.pending = true; return; }
  ui.sending = true;
  do {
    ui.pending = false;
    const q = [];
    for (let i = 0; i < 16; i++) q.push(Number($(`input[data-j="${i}"]`, rootEl).value));
    await ctx.act("jog_target", { q }, { quiet: true });
    if (!rootEl) break;
  } while (ui.pending);
  ui.lastSent = performance.now();
  ui.sending = false;
}

export default {
  id: "hand", title: "Hand",

  mount(root, ctx) {
    rootEl = root;
    root.innerHTML = `
      <div class="grid g-main">
        <div class="stack stick">
          ${view3dHTML("Amber = commanded pose")}
          <div class="card"><header><h2>Motor effort</h2><span class="spacer"></span><span class="cap num" id="hHz"></span></header>
            <div class="bars" id="hBars">${JOINT_FINGER.map(f => `<i class="f-${f}" style="height:2px"></i>`).join("")}</div>
            <div class="bars-legend cap"><span>index 0–3</span><span>middle 4–7</span><span>ring 8–11</span><span>thumb 12–15</span></div></div>
        </div>
        <div class="stack">
          <div class="card" id="hCtlCard"><header><h2>Controller</h2></header><div id="hCtl"></div></div>
          <div class="card"><header><h2>Poses</h2><span class="spacer"></span>
              <label class="switch cap" title="H R G F P M E Z O S Space, like the keyboard node of the terminal method"><input type="checkbox" id="hKeys"><i></i>Keys</label></header>
            <div id="hLib"></div>
            <div class="ctl mt cap"><span>Envelop</span><input type="range" id="hEnv" min="0" max="2" step="0.05" value="1" style="max-width:220px" aria-label="Envelop strength" title="Grasp strength of the envelop pose"><b class="num" id="hEnvV">1.00</b>
              <button class="btn sm" data-do="envelop">Set</button></div></div>
          <div class="card" id="hJogCard"><header><h2>Joint control</h2><span id="hJogPill"></span><span class="spacer"></span>
              <label class="switch" title="On: the hand holds its pose and each slider moves one joint. The green mark is the measured angle."><input type="checkbox" id="hJog"><i></i><b class="cap" id="hJogLab">OFF</b></label></header>
            <div class="row mb" style="gap:10px 18px">
              <div class="ctl cap grow" style="flex-basis:240px"><span>Speed</span><input type="range" id="hSpeed" min="0.05" max="2" step="0.05" value="0.8" aria-label="Speed limit in rad/s"><span class="nowrap"><b class="num" id="hSpeedV">0.80</b> rad/s</span></div>
              <div class="seg" id="hUnit"><button data-u="rad" class="on">rad</button><button data-u="deg">deg</button></div>
            </div>
            <div class="grid g2" id="hSliders"></div></div>
          <div class="card"><header><h2>Saved poses</h2><span class="spacer"></span>
              <input type="text" id="hPoseName" placeholder="name" aria-label="Name for the present pose" style="width:170px" maxlength="40">
              <button class="btn sm" data-do="poseSave" title="Save the pose the hand has right now">Save</button></header><div id="hPoses"></div></div>
          <div class="card"><header><h2>Zero check</h2><span class="spacer"></span>
              <select id="hTol" style="width:120px" aria-label="Tolerance"><option value="0.05">± 0.05 rad</option><option value="0.1" selected>± 0.10 rad</option><option value="0.15">± 0.15 rad</option></select>
              <button class="btn sm" data-do="zeroCheck" title="Motors off, straighten all four fingers and stretch the thumb, then read. Every joint that can reach zero should read near 0.">Read</button></header>
            <div id="hZero"></div></div>
        </div>
      </div>`;
    const hv = handView().attach($(".view3d", root));
    bindViewButtons(root);
    if (ctx.state) hv.setSide(ctx.state.config.hand.side);
    $("#hKeys", root).checked = ui.keys;
    $("#hKeys", root).addEventListener("change", e => { ui.keys = e.target.checked; e.target.blur(); });   // blur: Space must reach the page, not this switch
    $("#hEnv", root).addEventListener("input", e => setText($("#hEnvV", root), Number(e.target.value).toFixed(2)));
    $("#hSpeed", root).addEventListener("input", e => setText($("#hSpeedV", root), Number(e.target.value).toFixed(2)));
    $("#hSpeed", root).addEventListener("change", e => ctx.act("jog_speed", { speed: Number(e.target.value) }, { quiet: true }));
    $("#hUnit", root).addEventListener("click", e => {
      const b = e.target.closest("button[data-u]");
      if (!b) return;
      ui.deg = b.dataset.u === "deg";
      $$("#hUnit button", root).forEach(x => x.classList.toggle("on", x === b));
    });
    $("#hJog", root).addEventListener("change", async e => {
      const want = e.target.checked;
      ui.jogBusy = true;
      let ok = true;
      if (want) {
        if (!ctx.sim) ok = await confirmDialog("Switch joint control on?", "The motors switch ON and the hand holds the pose it has right now. Keep clear of the fingers. Use <b>E-STOP</b> (or <kbd>Esc</kbd>) at any time to let go.", "Switch ON");
        if (ok) ok = (await ctx.act("jog_enable", { speed: Number($("#hSpeed", root).value) }, { say: true })).ok;
      } else {
        await ctx.act("jog_disable", {}, { say: true });
      }
      if (want && !ok) e.target.checked = false;
      setTimeout(() => { ui.jogBusy = false; }, 500);
    });
    const sl = $("#hSliders", root);
    sl.addEventListener("pointerdown", e => { const i = e.target.closest("input[data-j]"); if (i) ui.dragging = Number(i.dataset.j); });
    window.addEventListener("pointerup", this._up = () => { ui.dragging = -1; });
    sl.addEventListener("input", e => { if (e.target.closest("input[data-j]")) sendTarget(ctx); });
    sl.addEventListener("keydown", e => { const i = e.target.closest("input[data-j]"); if (i) { ui.dragging = Number(i.dataset.j); clearTimeout(ui.kt); ui.kt = setTimeout(() => { ui.dragging = -1; }, 600); } });
  },

  unmount() {
    handView().detach();
    window.removeEventListener("pointerup", this._up);
    rootEl = null;
  },

  update(s, ctx) {
    if (!rootEl) return;
    handView().setSide(s.config.hand.side);
    if (!$("#hSliders", rootEl).__built) { $("#hSliders", rootEl).innerHTML = slidersHTML(s); $("#hSliders", rootEl).__built = true; }
    setHTML($("#hCtl", rootEl), ctlHTML(s));
    setHTML($("#hLib", rootEl), libHTML(s));
    setHTML($("#hPoses", rootEl), posesHTML(s));
    setHTML($("#hZero", rootEl), zeroHTML(s));
    const jog = s.control.owner === "jog";
    setHTML($("#hJogPill", rootEl), jog ? pill("ok", s.control.policy ? "policy drives" : "sliders drive") : s.control.owner !== "none" ? pill("warn", "locked · " + s.control.owner) : "");
    setClass($("#hJogCard", rootEl), "glow-ok", jog);
    $("#hJog", rootEl).disabled = !s.health.hand.ok || s.control.owner === "teleop" || s.control.owner === "script" || (s.hand_ctl && !s.hand_ctl.joint_cmd);
  },

  frame(tm, ctx) {
    if (!rootEl) return;
    const hv = handView();
    const h = tm.hand;
    const live = !!h && h.age < 0.5;
    hv.setLive(live);
    if (live) hv.setPose(h.pos);
    const cmdFresh = tm.cmd && tm.cmd.age < 0.5 && tm.cmd.pos.length >= 16;
    hv.setGhost(tm.jog.enabled && tm.jog.target.length >= 16 ? tm.jog.target : cmdFresh ? tm.cmd.pos : null);
    const zero = (ctx.tare && ctx.tare.fingers) || {};
    for (const f of FINGERS) {
      const t = tm.tac[f];
      hv.setTip(f, t && t.age < 0.5 && zero[f] ? Math.min(1, summary(delta(t.raw, zero[f])).max / 800) : 0);
    }
    setText($("#hHz", rootEl), live ? Math.round(h.hz) + " Hz" : "No data");
    const bars = $("#hBars", rootEl).children;
    for (let i = 0; i < 16; i++) bars[i].style.height = (live ? Math.min(100, 3 + Math.abs(h.eff[i] || 0) / 0.6 * 100) : 3) + "%";
    const last = tm.lib && tm.lib.last ? `<code>${esc(tm.lib.last)}</code> <span class="dim">${tm.lib.age !== null ? Math.round(tm.lib.age) + " s ago" : ""}</span>` : "none yet";
    setHTML($("#hLast", rootEl), last);
    for (const b of $$("#hLib .libbtn", rootEl)) b.classList.toggle("on", tm.lib && tm.lib.last === b.dataset.lib && tm.owner === "none" && b.dataset.lib !== "save");
    // sliders
    const on = !!tm.jog.enabled;
    const sw = $("#hJog", rootEl);
    if (!ui.jogBusy && sw.checked !== on) sw.checked = on;
    setText($("#hJogLab", rootEl), on ? "ON" : "OFF");
    const lim = ctx.state ? ctx.state.joint_limits : null;
    if (!lim) return;
    const policy = !!ctx.state.control.policy;          // a policy drives: the sliders follow, the hand is not theirs
    const mine = on && !policy;
    if ($("#hSpeed", rootEl).disabled !== policy) $("#hSpeed", rootEl).disabled = policy;
    for (let i = 0; i < 16; i++) {
      const inp = $(`input[data-j="${i}"]`, rootEl);
      if (!inp) return;
      if (inp.disabled !== !mine) inp.disabled = !mine;
      const [lo, hi] = lim[i];
      const pos = live ? h.pos[i] : null;
      const m = $("#hM-" + i, rootEl);
      if (pos !== null) {
        m.style.display = "";
        m.style.left = `calc(8px + ${Math.max(0, Math.min(1, (pos - lo) / (hi - lo))).toFixed(4)} * (100% - 16px))`;
        setText($("#hV-" + i, rootEl), fmtAngle(pos));
      } else { m.style.display = "none"; setText($("#hV-" + i, rootEl), "—"); }
      if (ui.dragging !== i && !ui.sending && performance.now() - ui.lastSent > 300) {
        const want = on && tm.jog.target.length >= 16 ? tm.jog.target[i] : pos;
        if (want !== null && want !== undefined && Math.abs(Number(inp.value) - want) > 0.004) inp.value = want;
      }
    }
    if (document.activeElement !== $("#hSpeed", rootEl) && Math.abs(Number($("#hSpeed", rootEl).value) - tm.jog.speed) > 0.026 && tm.jog.speed) {     // 0.026: half a step of the slider
      $("#hSpeed", rootEl).value = tm.jog.speed; setText($("#hSpeedV", rootEl), Number(tm.jog.speed).toFixed(2));
    }
  },

  keys(ev, ctx) {
    if (!ui.keys || !ctx.state || !ctx.state.health.hand.ok) return false;
    const k = ev.key === " " ? "Space" : ev.key.toUpperCase();
    const c = ctx.state.lib_commands.find(x => x.key === k);
    if (!c) return false;
    ctx.act("lib", { cmd: c.cmd });
    return true;
  },

  handlers: {
    envelop(el, ev, ctx) { return ctx.act("envelop_torque", { value: Number($("#hEnv", rootEl).value) }, { say: true }); },
    async poseSave(el, ev, ctx) {
      const inp = $("#hPoseName", rootEl);
      const r = await ctx.act("pose_save", { name: inp.value.trim() }, { say: true });
      if (r.ok) inp.value = "";
    },
    zeroCheck(el, ev, ctx) { return ctx.act("zero_check", { tolerance: Number($("#hTol", rootEl).value) }, { say: true }); },
  },
};

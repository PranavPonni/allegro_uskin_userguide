// Manus teleoperation: glove publisher (ROS 2) -> bridge -> teleop script -> hand.
import { $, $$, apiAttr, confirmDialog, dot, esc, icon, setClass, setHTML, setText, termBlock, FINGERS } from "../ui.js";
import { bindViewButtons, handView, view3dHTML } from "../hand3d.js";
import { delta, summary } from "../tactile.js";
import { unitActive, unitKind } from "../widgets.js";

let rootEl = null;
const ui = { script: null, args: null, raw: false, curlBusy: false };
const GF = ["Thumb", "Index", "Middle", "Ring", "Pinky"];
const SCRIPT_INFO = {
  "manusallegro.py": "All four fingers. Index, middle and ring move together as they curl (“self-touch” help); the glove vibrates on closing.",
  "manusallegro_wost.py": "All four fingers, each one tracked independently (no self-touch help).",
  "3manusallegro.py": "Thumb, index and middle only. The ring finger stays at home.",
  "3manusallegro_wost.py": "Thumb, index and middle only, tracked independently. Ring stays at home.",
  "2manusallegro.py": "One neighbouring pair of fingers (argument: index-middle or middle-ring). Everything else stays at home.",
};

function box(title, kind, text, buttons, active) {
  return `<div class="box"><div class="row nowrap top"><b class="grow wrap">${title}</b>${dot(kind, active)}</div>
    <div class="small muted txt">${text}</div><div class="row" style="gap:6px">${buttons}</div></div>`;
}
const arrow = on => `<div class="arrow ${on ? "on" : ""}">${icon("arrow")}</div>`;
const startStop = (u, name, ext) => (unitActive(u)
  ? `<button class="btn sm" ${apiAttr("unit_stop", { name })}>Stop</button>`
  : ext ? "" : `<button class="btn sm ok" ${apiAttr("unit_start", { name })}>Start</button>`)
  + `<button class="btn sm ghost" data-log="${name}">Log</button>`;

function chainHTML(s) {
  const h = s.health, u = s.units, ext = s.external;
  const hw = s.system ? s.system.hardware.manus : { count: 0, udev_rule: true };
  const pubText = h.manus.ok ? esc(h.manus.text) : unitActive(u.manus_pub) ? esc(u.manus_pub.health || "waiting for a glove …")
    : s.sim ? "simulated glove" : hw.count ? "dongle found — not started" : "USB dongle not plugged in";
  const teleRun = unitActive(u.teleop);
  return `<div class="chain">
      ${box("Glove publisher", h.manus.ok ? "ok" : unitKind(u.manus_pub), pubText, startStop(u.manus_pub, "manus_pub", ext.manus_pub), h.manus.ok)}
      ${arrow(h.manus.ok)}
      ${box("ROS bridge", h.bridge.ok ? "ok" : unitKind(u.bridge), esc(unitActive(u.bridge) && !h.bridge.ok ? (u.bridge.health || "connecting …") : h.bridge.text), startStop(u.bridge, "bridge", ext.bridge), false)}
      ${arrow(h.teleop.ok)}
      ${box("Teleop script", h.teleop.ok ? "ok" : unitKind(u.teleop), teleRun ? esc(h.teleop.ok ? h.teleop.text : (u.teleop.health || "starting …")) : "not running", `<button class="btn sm ghost" data-log="teleop">Log</button>`, h.teleop.ok)}
      ${arrow(h.teleop.ok && h.hand.ok)}
      ${box("Hand controller", h.hand.ok ? "ok" : unitKind(u.hand), esc(h.hand.text), `<button class="btn sm ghost" data-nav="hand">Hand</button>`, h.hand.ok)}
    </div>
    ${s.sequence.running ? `<div class="cap mt">${dot("busy", true)} ${esc(s.sequence.step)}</div>` : ""}
    ${!s.sim && !hw.udev_rule ? `<div class="hint warn mt">The udev rule of the Manus dongle (<code>/etc/udev/rules.d/70-manus-hid.rules</code>) is missing: the publisher cannot open the dongle. <button class="linkbtn" data-nav="guide" data-arg="05_MANUS_TELEOP.md">Fix</button></div>` : ""}
    ${!s.sim && !hw.count ? `<div class="hint mt">Plug in the Manus USB dongle and switch the glove on.</div>` : ""}`;
}

function controlHTML(s) {
  const u = s.units.teleop, h = s.health;
  const run = unitActive(u);
  const script = ui.script || s.config.manus.teleop_script;
  const args = ui.args !== null ? ui.args : (s.config.manus.teleop_args || "");
  const foreign = s.control.foreign || [];
  const jog = s.control.owner === "jog";          // the backend switches the sliders off by itself when the teleoperation starts
  const ready = h.hand.ok && h.bridge.ok && h.manus.ok && (s.control.owner === "none" || jog) && !foreign.length;
  const need = [];
  if (!h.hand.ok) need.push("the hand controller");
  if (!h.manus.ok) need.push("glove data");
  if (!h.bridge.ok) need.push("the bridge");
  if (s.control.owner === "script") need.push("the running lab script stopped (Tools page)");
  if (foreign.length) need.push("the other program that sends joint commands stopped (" + foreign.join(", ") + ")");
  let term = u ? u.terminal.slice() : [];
  if (term.length) term[term.length - 1] = "python3 " + script + (args ? " " + args : "");
  let html = "";
  if (run) {
    html += `<div class="row"><div class="grow"><h2 class="row">${dot(h.teleop.ok ? "ok" : "busy", true)}<span>${h.teleop.ok ? "The glove drives the hand" : "Starting …"}</span></h2>
        <div class="cap" style="margin-top:4px">${esc(u.title)} · ${esc(h.teleop.ok ? h.teleop.text : u.health || "")}</div></div>
        <button class="btn warn lg" ${apiAttr("teleop_stop", {}, { say: true })} title="Sends the straight home pose once more: the hand opens. For a limp stop use E-STOP (Esc).">Stop</button></div>`;
  } else {
    html += `<div class="grid g2">
        <label class="f"><span>Script</span><select id="tScript">${s.teleop_scripts.map(n => `<option value="${esc(n)}" ${n === script ? "selected" : ""}>${esc(n)}</option>`).join("")}</select></label>
        <label class="f"><span>Arguments</span>${script === "2manusallegro.py"
    ? `<select id="tArgs"><option value="index-middle" ${args !== "middle-ring" ? "selected" : ""}>index-middle</option><option value="middle-ring" ${args === "middle-ring" ? "selected" : ""}>middle-ring</option></select>`
    : `<input type="text" id="tArgs" class="mono" value="${esc(args)}" placeholder="none">`}</label></div>
      <div class="ep-note">${esc(SCRIPT_INFO[script] || "")}</div>
      <div class="row mt"><button class="btn primary xl" data-do="start" ${ready ? "" : "disabled"}>Start</button>
        <div class="small grow ${ready ? "c-ok" : "muted"}">${ready ? "Ready. Hold your gloved hand open and flat." : "Needs " + esc(need.join(", ") || "the other commander stopped") + "."}</div></div>`;
  }
  html += `<div class="mt">${termBlock(term)}</div>`;
  return html;
}

function gloveSkeleton() {
  return `<div class="glove" title="Bars from bottom to top: MCP, PIP, DIP. A full bar is 90° bent. The pinky is not used by the hand.">${GF.map(f => `<div class="gfinger"><b class="cap">${f}</b>
      <div class="seg3"><i><b id="g-${f}MCPStretch"></b></i><i><b id="g-${f}PIPStretch"></b></i><i><b id="g-${f}DIPStretch"></b></i></div>
      <div class="tiny dim">spread <span class="num" id="g-${f}Spread">—</span></div>
      <div class="tiny num muted" id="gv-${f}">— — —</div></div>`).join("")}</div>
    <div class="row mt"><span class="cap" id="gInfo">No glove data</span><span class="spacer"></span>
      <button class="btn sm ghost" data-do="vibrate" title="Short vibration on all five fingertips of the glove">Vibrate</button></div>`;
}

function simHTML(s) {
  const g = s.sim_ctl.glove;
  return `<div class="seg" id="tSimMode">${["wave", "open", "fist", "pinch", "manual"].map(m => `<button data-m="${m}" class="${g.mode === m ? "on" : ""}">${m}</button>`).join("")}</div>
    <div class="grid mt" style="grid-template-columns:repeat(auto-fit,minmax(96px,1fr))" ${g.mode === "manual" ? "" : `title="Choose “manual” to use the sliders"`}>${GF.map((f, i) => `<label class="f"><span>${f}</span><input type="range" data-curl="${i}" min="0" max="1" step="0.02" value="${g.curl[i]}" ${g.mode === "manual" ? "" : "disabled"}></label>`).join("")}</div>`;
}

export default {
  id: "teleop", title: "Glove",

  mount(root, ctx) {
    rootEl = root;
    root.innerHTML = `
      <div class="card mb"><header><h2>Chain</h2><span class="spacer"></span><span id="tChainBtn"></span></header><div id="tChain"></div></div>
      <div class="grid g-main">
        <div class="stack">
          <div class="card" id="tCtlCard"><header><h2>Teleoperation</h2></header><div id="tCtl"></div></div>
          <div class="card"><header><h2>Glove</h2><span class="spacer"></span><span class="cap num" id="gHz"></span></header>${gloveSkeleton()}</div>
          <div class="card ${ctx.sim ? "" : "hide"}"><header><h2>Practice glove</h2></header><div id="tSim"></div></div>
        </div>
        <div class="stack stick">
          ${view3dHTML("Amber = what the glove asks for")}
        </div>
      </div>`;
    handView().attach($(".view3d", root));
    bindViewButtons(root);
    root.addEventListener("change", e => {
      if (e.target.id === "tScript") { ui.script = e.target.value; ui.args = e.target.value === "2manusallegro.py" ? "index-middle" : ""; setHTML($("#tCtl", rootEl), controlHTML(ctx.state)); }
      if (e.target.id === "tArgs") ui.args = e.target.value.trim();
    });
    root.addEventListener("input", e => {
      if (e.target.id === "tArgs") ui.args = e.target.value.trim();
      const c = e.target.closest("input[data-curl]");
      if (c) {
        if (ui.curlBusy) return;
        ui.curlBusy = true;
        const curl = $$("input[data-curl]", rootEl).map(x => Number(x.value));
        ctx.act("sim_glove", { curl }, { quiet: true }).then(() => { ui.curlBusy = false; });
      }
    });
    root.addEventListener("click", e => {
      const b = e.target.closest("#tSimMode button");
      if (b) ctx.act("sim_glove", { mode: b.dataset.m }, { quiet: true });
    });
  },

  unmount() { handView().detach(); rootEl = null; },

  update(s) {
    if (!rootEl) return;
    handView().setSide(s.config.hand.side);
    setHTML($("#tChain", rootEl), chainHTML(s));
    setHTML($("#tChainBtn", rootEl), `<button class="btn sm" ${apiAttr("start_all", { what: "manus" })} ${s.sequence.running || (s.health.manus.ok && s.health.bridge.ok) ? "disabled" : ""} title="The glove publisher and the ROS bridge">Start publisher + bridge</button>`);
    // do not re-render the form while the user is typing in it
    const typing = document.activeElement && (document.activeElement.id === "tArgs" || document.activeElement.id === "tScript");
    if (!typing) setHTML($("#tCtl", rootEl), controlHTML(s));
    setClass($("#tCtlCard", rootEl), "glow-ok", s.health.teleop.ok);
    if (s.sim && s.sim_ctl) {
      const dragging = document.activeElement && document.activeElement.dataset && document.activeElement.dataset.curl !== undefined;
      if (!dragging) setHTML($("#tSim", rootEl), simHTML(s));
    }
  },

  frame(tm, ctx) {
    if (!rootEl) return;
    const hv = handView();
    const h = tm.hand, live = !!h && h.age < 0.5;
    hv.setLive(live);
    if (live) hv.setPose(h.pos);
    hv.setGhost(tm.cmd && tm.cmd.age < 0.5 && tm.cmd.pos.length >= 16 ? tm.cmd.pos : null);
    const zero = (ctx.tare && ctx.tare.fingers) || {};
    for (const f of FINGERS) {
      const t = tm.tac[f];
      hv.setTip(f, t && t.age < 0.5 && zero[f] ? Math.min(1, summary(delta(t.raw, zero[f])).max / 800) : 0);
    }
    const g = tm.glove;
    const ok = !!g && g.age < 1.0;
    setText($("#gHz", rootEl), ok ? Math.round(g.hz) + " Hz" : "");
    setText($("#gInfo", rootEl), ok ? `${g.side} glove · id ${g.glove_id} · /manus_glove_${g.idx}` : "No glove data");
    for (const f of GF) {
      const vals = [];
      for (const j of ["MCPStretch", "PIPStretch", "DIPStretch"]) {
        const v = ok ? g.erg[f + j] : undefined;
        const el = $("#g-" + f + j, rootEl);
        if (el) el.style.height = (v === undefined ? 0 : Math.max(0, Math.min(100, v / 90 * 100))).toFixed(0) + "%";
        vals.push(v === undefined ? "—" : Math.round(v) + "°");
      }
      const sp = ok ? g.erg[f === "Thumb" ? "ThumbMCPSpread" : f + "Spread"] : undefined;
      setText($("#g-" + f + "Spread", rootEl), sp === undefined ? "—" : Math.round(sp) + "°");
      setText($("#gv-" + f, rootEl), vals.join(" "));
    }
  },

  handlers: {
    async start(el, ev, ctx) {
      const s = ctx.state;
      const script = ui.script || s.config.manus.teleop_script;
      const args = ui.args !== null ? ui.args : (s.config.manus.teleop_args || "");
      const ok = await confirmDialog("Start the teleoperation?",
        `The hand first moves to its <b>straight home pose</b>, then follows your glove (<code>${esc(script)}${args ? " " + esc(args) : ""}</code>).${s.control.owner === "jog" ? " The joint sliders switch off by themselves." : ""}<br><br>Hold your gloved hand open and flat. Keep the robot hand clear. <b>E-STOP</b> or <kbd>Esc</kbd> lets it go limp at once.`,
        "Start — the hand will move", "primary");
      if (!ok) return;
      el.classList.add("busy");
      await ctx.act("teleop_start", { script, args }, { say: true });
      el.classList.remove("busy");
    },
    vibrate(el, ev, ctx) { return ctx.act("vibrate", { intensities: [0.7, 0.7, 0.7, 0.7, 0.7], duration: 0.4 }, { say: true }); },
  },
};

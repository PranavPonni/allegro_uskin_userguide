// Start-up: the guided start-up, step by step, beside a live map of the whole system.
import { $, apiAttr, esc, icon, pill, setClass, setHTML, setText, termBlock } from "../ui.js";
import { HAND_START_CONFIRM, canDialog, enabledFingers } from "../widgets.js";

const open = new Set();          // expanded steps

// ------------------------------------------------------------------ system map
const NODES = [
  // id, x, y, title, default subtitle, page / log, hardware?
  ["glove", 10, 22, "Manus glove", "glove + USB dongle", "nav:teleop", 1],
  ["pub", 178, 22, "Glove publisher", "manus_data_publisher", "nav:teleop", 0],
  ["teleop", 346, 22, "Teleop script", "manusallegro.py", "nav:teleop", 0],
  ["bridge", 514, 22, "ros1_bridge", "ROS 2 → ROS 1", "nav:teleop", 0],
  ["handctl", 682, 22, "Hand controller", "allegro_node_grasp", "nav:hand", 0],
  ["hand", 850, 22, "Allegro hand", "PCAN-USB", "nav:hand", 1],
  ["roscore", 514, 122, "roscore", "ROS 1 master", "log:roscore", 0],
  ["gui", 682, 122, "This GUI", "buttons · sliders", "nav:hand", 0],
  ["skin", 10, 222, "uSkin fingertips", "4 × uSCu", "nav:sensors", 1],
  ["can", 178, 222, "CAN bus", "can0 … can3", "nav:sensors", 0],
  ["xserver", 346, 222, "xela_server × 4", "reads the sensors", "nav:sensors", 0],
  ["xservice", 514, 222, "xela_service × 4", "/…_tip/xServTopic", "nav:sensors", 0],
  ["rec", 682, 222, "Recorder", "episodes", "nav:home", 0],
  ["cam", 850, 222, "Camera", "video", "nav:home", 1],
];
const LINKS = [
  ["glove-pub", "M142,49 H178", ""], ["pub-teleop", "M310,49 H346", "/manus_glove_0"],
  ["teleop-bridge", "M478,49 H514", "joint_cmd"], ["bridge-handctl", "M646,49 H682", "joint_cmd"],
  ["handctl-hand", "M814,49 H850", "CAN"],
  ["roscore-bridge", "M580,122 V76", ""], ["roscore-xservice", "M580,176 V222", ""],
  ["handctl-gui", "M748,76 V122", "joint_states"], ["gui-rec", "M748,176 V222", ""],
  ["skin-can", "M142,249 H178", ""], ["can-xserver", "M310,249 H346", ""],
  ["xserver-xservice", "M478,249 H514", "websocket"], ["xservice-rec", "M646,249 H682", ""],
  ["cam-rec", "M850,249 H814", ""],
];
function mapSVG() {
  let s = `<svg class="pipeline" viewBox="0 0 992 292" role="img" aria-label="System map">`;
  for (const [id, d, lbl] of LINKS) {
    s += `<path class="link" id="pl-${id}" d="${d}"/>`;
    if (lbl) {
      const m = /M(\d+),(\d+) (H|V)(\d+)/.exec(d);
      const x = m[3] === "H" ? (Number(m[1]) + Number(m[4])) / 2 : Number(m[1]) + 6;
      const y = m[3] === "H" ? Number(m[2]) - 35 : (Number(m[2]) + Number(m[4])) / 2 + 3;      // above the row of boxes
      s += `<text class="lbl" x="${x}" y="${y}" text-anchor="${m[3] === "H" ? "middle" : "start"}">${lbl}</text>`;
    }
  }
  for (const [id, x, y, title, sub, target, hw] of NODES) {
    const [kind, val] = target.split(":");
    const attr = kind === "nav" ? `data-nav="${val}"` : `data-log="${val}"`;
    s += `<g class="node${hw ? " hw" : ""}" id="pn-${id}" ${attr} style="cursor:pointer"><title>${esc(title)}</title>
      <rect x="${x}" y="${y}" width="132" height="54" rx="3"/>
      <text x="${x + 66}" y="${y + 23}" text-anchor="middle">${esc(title)}</text>
      <text class="s" id="ps-${id}" x="${x + 66}" y="${y + 39}" text-anchor="middle">${esc(sub)}</text></g>`;
  }
  return s + "</svg>";
}
function setNode(root, id, kind, sub) {
  const g = $("#pn-" + id, root);
  if (!g) return;
  for (const k of ["ok", "busy", "err"]) setClass(g, k, kind === k);
  if (sub !== undefined) setText($("#ps-" + id, root), sub);
}
const setLink = (root, id, on) => setClass($("#pl-" + id, root), "on", on);
const r10 = v => Math.round(v / 10) * 10;

function updateMap(root, s) {
  const h = s.health, u = s.units, tac = h.tactile || {};
  const en = enabledFingers(s);
  const nOk = en.filter(f => tac[f] && tac[f].ok).length;
  const nRun = en.filter(f => u["tactile_" + f] && u["tactile_" + f].state === "running").length + en.filter(f => s.external.tactile[f]).length;
  const nUp = en.filter(f => (s.can.find(c => c.name === s.sensors[f].channel) || {}).ok).length;
  const st = name => !u[name] ? "" : u[name].state === "failed" ? "err" : ["starting", "running", "stopping"].includes(u[name].state) ? "busy" : "";
  const glove = h.manus.ok, hand = h.hand.ok, tele = h.teleop.ok, bridge = h.bridge.ok;
  const g0 = Object.values(h.manus.gloves || {})[0];
  setNode(root, "glove", glove ? "ok" : "", glove && g0 ? g0.side + " glove" : (s.sim ? "simulated glove" : (s.system && s.system.hardware.manus.count ? "dongle found" : "dongle not plugged in")));
  setNode(root, "pub", glove ? "ok" : st("manus_pub"), glove && g0 ? "≈" + Math.round(g0.hz / 5) * 5 + " Hz" : "manus_data_publisher");
  setNode(root, "teleop", tele ? "ok" : st("teleop"), tele ? "≈" + Math.round(h.teleop.hz / 5) * 5 + " Hz" : s.config.manus.teleop_script);
  setNode(root, "bridge", bridge ? "ok" : st("bridge"), "ROS 2 → ROS 1");
  setNode(root, "handctl", hand ? "ok" : st("hand"), hand ? "≈" + r10(h.hand.hz) + " Hz" : "allegro_node_" + s.config.hand.controller);
  const peak = s.system && s.system.hardware.peak.count;
  setNode(root, "hand", hand ? "ok" : "", s.sim ? "simulated · " + s.config.hand.side : (s.config.hand.side + " hand · " + (peak ? "adapter found" : "adapter missing")));
  setNode(root, "roscore", h.roscore.ok ? "ok" : st("roscore"), "port " + s.master.port);
  const owner = { none: "buttons · sliders", jog: "sliders drive the hand", teleop: "watching", script: "watching" }[s.control.owner];
  setNode(root, "gui", s.hubs.ros1 ? "ok" : "", owner);
  setNode(root, "skin", nOk === en.length && en.length ? "ok" : nOk ? "busy" : "", nOk + "/" + en.length + " answering");
  setNode(root, "can", nUp === en.length && en.length ? "ok" : nUp ? "busy" : "", nUp + "/" + en.length + " up · 1 Mbit/s");
  const anyFail = en.some(f => u["tactile_" + f] && u["tactile_" + f].state === "failed");
  setNode(root, "xserver", nOk === en.length && en.length ? "ok" : anyFail ? "err" : nRun ? "busy" : "", nRun + "/" + en.length + " running");
  setNode(root, "xservice", nOk === en.length && en.length ? "ok" : anyFail ? "err" : nRun ? "busy" : "", nOk + "/" + en.length + " publishing");
  const rs = s.recorder.state;
  setNode(root, "rec", rs === "recording" ? "err" : rs === "armed" ? "ok" : "", rs === "recording" ? "● REC episode" + s.recorder.episode_index : rs === "armed" ? "armed" : "not armed");
  setNode(root, "cam", s.camera.opened ? "ok" : "", s.camera.opened ? Math.round(s.camera.fps) + " fps" : "closed");
  setLink(root, "glove-pub", glove);
  setLink(root, "pub-teleop", glove && u.teleop && u.teleop.state === "running");
  setLink(root, "teleop-bridge", tele);
  setLink(root, "bridge-handctl", tele);
  setLink(root, "handctl-hand", hand);
  setLink(root, "roscore-bridge", h.roscore.ok && bridge);
  setLink(root, "roscore-xservice", h.roscore.ok && nOk > 0);
  setLink(root, "handctl-gui", hand);
  setLink(root, "gui-rec", rs !== "idle" && hand);
  setLink(root, "skin-can", nOk > 0);
  setLink(root, "can-xserver", nOk > 0);
  setLink(root, "xserver-xservice", nOk > 0);
  setLink(root, "xservice-rec", rs !== "idle" && nOk > 0);
  setLink(root, "cam-rec", s.camera.opened && rs !== "idle");
}

// ------------------------------------------------------------------ steps
const STATUS_LABEL = { busy: "working …", warn: "check", error: "failed" };
function stepButtons(st, s) {
  const b = st.button;
  let html = "";
  if (b) {
    if (b.page) html += `<button class="btn sm ghost" data-nav="${b.page}">${esc(b.label)}</button>`;
    else if (st.status !== "ok" && st.status !== "busy") {
      if (b.action === "can_up") html += `<button class="btn sm primary" data-do="canUp">${esc(b.label)}</button>`;
      else html += `<button class="btn sm primary" ${apiAttr(b.action, b.args || {}, b.confirm ? { confirm: HAND_START_CONFIRM, title: "Start the hand controller?" } : {})}>${esc(b.label)}</button>`;
    }
  }
  if (st.unit && s.units[st.unit] && s.units[st.unit].log_seq > 0) html += `<button class="btn sm ghost" data-log="${st.unit}">Log</button>`;
  return html;
}
function stepsHTML(s) {
  const next = s.steps.find(x => x.status !== "ok" && !x.optional) || s.steps.find(x => x.status !== "ok");
  return s.steps.map(st => {
    const isOpen = open.has(st.id);
    const num = st.status === "ok" ? icon("check") : st.status === "error" ? icon("x") : st.status === "warn" ? icon("warn") : st.n;
    return `<div class="step ${st.status}${next && next.id === st.id ? " next" : ""}">
      <div class="n">${num}</div>
      <div class="body">
        <div class="head"><b>${esc(st.title)}</b>${STATUS_LABEL[st.status] ? pill(st.status, STATUS_LABEL[st.status]) : ""}${st.optional ? '<span class="pill">glove only</span>' : ""}
          <span class="spacer"></span>${stepButtons(st, s)}</div>
        <div class="detail">${esc(st.detail)} <button class="linkbtn" data-do="toggleStep" data-id="${st.id}">${isOpen ? "Less" : "More"}</button></div>
        ${isOpen ? `<div class="more"><div class="why">${esc(st.why)}</div>${(st.more || []).length ? `<div class="rows">${st.more.map(r => `<div>${esc(r)}</div>`).join("")}</div>` : ""}${termBlock(st.terminal, "Terminal", true)}</div>` : ""}
      </div></div>`;
  }).join("");
}

function seqButtons(s) {
  const off = s.sequence.running ? "disabled" : "";
  const conf = !s.sim ? { confirm: HAND_START_CONFIRM, title: "Start the hand controller?" } : {};
  return `<button class="btn sm primary" ${apiAttr("start_all", { what: "core" }, conf)} ${off} title="roscore, the hand controller and the tactile publishers, in this order. The CAN bus must be up first.">Start core</button>
    <button class="btn sm" ${apiAttr("start_all", { what: "manus" })} ${off} title="The glove publisher and the ROS bridge">Start glove</button>
    <button class="btn sm danger" ${apiAttr("stop_all", {}, { confirm: "Motors off, then every program the GUI started is stopped.", title: "Stop everything?", danger: true })} ${off}>Stop all</button>`;
}
/** the running sequence, or why the last one stopped */
function seqHTML(s) {
  const q = s.sequence;
  if (q.running) {
    return `<div class="scanbar"></div><div class="row" style="margin:8px 0 12px"><span class="cap grow wrap"><b>${esc(q.name)}</b> · ${esc(q.step)}</span>
      <button class="btn sm ghost" ${apiAttr("sequence_cancel")}>Cancel</button></div>`;
  }
  if (q.log.length && q.ok === false) return `<div class="hint err mb" id="mSeqLast"><b>${esc(q.name)}</b> stopped · ${esc(q.log[q.log.length - 1].text)}</div>`;
  return "";
}

/** only what needs attention */
function alertsHTML(s) {
  const sys = s.system;
  let html = "";
  if (s.config_error) html += `<div class="hint err">${esc(s.config_error)}</div>`;
  if (s.orphans && s.orphans.length) html += `<div class="hint warn">${s.orphans.length} left-over program${s.orphans.length > 1 ? "s" : ""} of an earlier session still running. <button class="linkbtn" data-nav="tools">Clean up</button></div>`;
  if (sys && sys.xela_log && sys.xela_log.exists && sys.xela_log.size > 1e9) html += `<div class="hint warn"><b>${esc(sys.xela_log.path)}</b> has grown to ${esc(sys.xela_log.human)}. <button class="linkbtn" data-nav="tools">Empty it</button></div>`;
  return html;
}

export default {
  id: "mission", title: "Start-up",

  mount(root) {
    root.innerHTML = `
      <div class="stack hide mb" id="mAlerts"></div>
      <div class="grid g-start">
        <div class="card"><header><h2>Steps</h2><span class="cap num" id="mDone"></span><span class="spacer"></span><span class="row" id="mSeqBtn"></span></header>
          <div id="mSeq"></div><div class="steps" id="mSteps"></div></div>
        <div class="card"><header><h2>System map</h2><span class="spacer"></span><button class="btn sm ghost" data-log="gui">Log</button></header>
          <div id="mMap" class="pipe-wrap">${mapSVG()}</div></div>
      </div>`;
  },

  update(s) {
    const alerts = alertsHTML(s);
    setHTML($("#mAlerts"), alerts);
    setClass($("#mAlerts"), "hide", !alerts);
    updateMap($("#mMap"), s);
    const must = s.steps.filter(x => !x.optional);
    setText($("#mDone"), must.filter(x => x.status === "ok").length + " / " + must.length);
    setHTML($("#mSeqBtn"), seqButtons(s));
    setHTML($("#mSeq"), seqHTML(s));
    setHTML($("#mSteps"), stepsHTML(s));
  },

  handlers: {
    toggleStep(el, ev, ctx) {
      const id = el.dataset.id;
      if (open.has(id)) open.delete(id); else open.add(id);
      setHTML($("#mSteps"), stepsHTML(ctx.state));
    },
    canUp(el, ev, ctx) { return canDialog(ctx, "up"); },
  },
};

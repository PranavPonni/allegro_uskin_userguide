// Tools: every program the GUI runs, ports, terminals, the lab scripts, system facts.
import {
  $, apiAttr, appendLog, dot, esc, fmtDur, pill, setHTML, setText, termBlock, tildePath, toast, confirmDialog, FINGERS,
} from "../ui.js";
import { HAND_START_CONFIRM, unitActive, unitRow } from "../widgets.js";

let rootEl = null;
let unsubLog = null;
let logFor = null;          // start time of the script run whose output is shown
let logReady = false;       // the first part of that output has been fetched
let logHeld = [];           // live lines that arrived before it was
let portResult = null;
let lastRows = 0;

const GROUPS = [["core", "ROS master"], ["hand", "Hand"], ["tactile", "Fingertip sensors"], ["manus", "Manus glove"], ["scripts", "Lab script"], ["gui", "Helpers of the GUI"]];
const ENV_NAME = { ros1: "ROS 1", ros2: "ROS 2", both: "ROS 1 + 2", plain: "no ROS" };
const TERMS = [
  ["ros1", "ROS 1 (Noetic)", "source /opt/ros/noetic/setup.bash + this folder's ros_ws. For rostopic, rosnode, the example scripts."],
  ["ros2", "ROS 2 (Foxy)", "source /opt/ros/foxy/setup.bash + manus_ros2_ws. For ros2 topic …, the glove."],
  ["bridge", "ROS 1 + ROS 2", "Both sourced, as the ros1_bridge needs it. Do not use it for anything else."],
  ["plain", "Plain", "No ROS at all, opened in this folder."],
];

function programsHTML(s) {
  const units = Object.values(s.units);
  const ext = s.external || {};
  let html = "";
  for (const [g, label] of GROUPS) {
    const list = units.filter(u => u.group === g);
    if (!list.length) continue;
    html += `<h3 style="margin:${html ? 16 : 0}px 0 6px">${esc(label)}</h3>`;
    for (const u of list) {
      const helper = u.name === "hub1" || u.name === "hub2";
      const external = !unitActive(u) && ((u.name === "roscore" && ext.roscore) || (u.name === "hand" && ext.hand) || (u.name === "manus_pub" && ext.manus_pub) ||
        (u.name === "bridge" && ext.bridge) || (u.name.startsWith("tactile_") && ext.tactile && ext.tactile[u.name.slice(8)]));
      const opts = { external: !!external };
      if (helper || u.name === "xela_conf") opts.noButtons = true;                 // the wizard has its own Cancel
      else if (u.name === "script" || u.name === "teleop") opts.noButtons = !unitActive(u);   // started from their own forms
      if (u.name === "hand" && !s.sim) { opts.confirm = HAND_START_CONFIRM; opts.confirmTitle = "Start the hand controller?"; }
      let row = unitRow(u, opts);
      const up = unitActive(u) && u.started_at ? fmtDur(s.time - u.started_at) : "";
      row = row.replace('<div class="acts">', `<div class="acts"><span class="tiny dim num" style="align-self:center;margin-right:4px">${u.pid && unitActive(u) ? "pid " + u.pid + " · " + up : ""}</span>`);
      html += row;
    }
  }
  return html;
}

function portsHTML(s) {
  const ports = s.system ? s.system.ports : {};
  const want = { [s.master.port]: "ROS master (roscore)" };
  for (const f of FINGERS) want[s.sensors[f].port] = "xela_server · " + f;
  const rows = Object.keys(ports).map(Number).sort((a, b) => a - b).map(p => {
    const e = ports[p];
    return `<tr><td class="num">${p}</td><td>${esc(want[p] || "")}</td><td>${e ? `${dot("ok")} <span class="mono">${esc(e.name || "?")}</span> <span class="dim">pid ${e.pid || "?"}</span>` : '<span class="dim">free</span>'}</td>
      <td class="right">${e ? `<button class="btn sm ghost" data-do="portLook" data-port="${p}">details</button>` : ""}</td></tr>`;
  }).join("");
  let res = "";
  if (portResult) {
    const e = portResult.entry;
    res = e ? `<div class="hint ${e.unit ? "" : "warn"} small mt"><b>Port ${portResult.port}</b> is held by <code>${esc(e.name || "?")}</code>, process id <b>${e.pid || "unknown"}</b>${e.unit ? ` — that is “${esc(e.title || e.unit)}” of this GUI` : " — not started by this GUI"}.
        ${e.cmd ? `<div class="mono tiny dim" style="margin-top:4px;overflow-wrap:anywhere">${esc(e.cmd)}</div>` : ""}
        ${e.pid ? `<div style="margin-top:8px"><button class="btn sm danger" data-do="portKill" data-port="${portResult.port}" data-pid="${e.pid}">End process ${e.pid}</button></div>` : `<div style="margin-top:6px">The process id is not visible (it belongs to another user). In a terminal: <code>sudo lsof -i :${portResult.port}</code></div>`}</div>`
      : `<div class="hint ok small mt">Nothing is listening on port ${portResult.port} — it is free.</div>`;
  }
  return `<div class="tscroll"><table class="t"><thead><tr><th class="num">Port</th><th>Used for</th><th>Now</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="row mt"><input type="number" id="tPort" min="1" max="65535" placeholder="Any port, e.g. 5000" style="width:190px"><button class="btn sm" data-do="portLook">Who is using it?</button></div>${res}`;
}

function scriptsHTML(s) {
  const u = s.units.script;
  const active = unitActive(u);
  const h = s.health;
  const have = { hand: h.hand.ok, tactile: FINGERS.some(f => h.tactile[f] && h.tactile[f].ok), manus: h.manus.ok };
  const rows = s.lab_scripts.map(x => {
    const need = x.needs.map(n => `<span class="pill ${have[n] ? "ok" : ""}" title="${have[n] ? "running" : "not running yet"}">${esc(n)}</span>`).join(" ");
    const running = active && u.title.endsWith(x.file);
    return `<tr class="${running ? "sel" : ""}"><td class="mono nowrap" title="Runs in: ${esc(ENV_NAME[x.env] || x.env)}">${esc(x.file)}</td><td class="small muted">${esc(x.desc)}</td><td class="nowrap">${need || '<span class="dim">—</span>'}</td>
      <td class="right nowrap">${!x.exists ? '<span class="c-err small">file missing</span>' : running ? `<button class="btn sm" ${apiAttr("script_stop")}>Stop</button>` :
        `<button class="btn sm ok" data-do="scriptRun" data-file="${esc(x.file)}" ${active ? "disabled" : ""}>Run</button>`}</td></tr>`;
  }).join("");
  return `<div style="overflow:auto"><table class="t"><thead><tr><th>Script</th><th>What it does</th><th>Needs</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="row mt small"><span class="muted">Arguments</span><input type="text" id="tArgs" class="mono" spellcheck="false" placeholder="none" style="width:260px"></div>`;
}

function scriptOutHTML(s) {
  const u = s.units.script;
  if (!u) return "";
  return `<div class="row mt"><h3>${esc(u.title)}</h3>${pill(u.state, u.state)}<span class="spacer"></span>
      ${unitActive(u) ? `<button class="btn sm" ${apiAttr("script_stop")}>Stop (Ctrl-C)</button>` : ""}<button class="btn sm ghost" data-log="script">Full log</button></div>
    <div class="mt">${termBlock(u.terminal)}</div>`;
}

function graphHTML(s) {
  const g = s.graph || {}, ext = s.external || {};
  const list = a => (a && a.length) ? a.map(n => `<code>${esc(n)}</code>`).join(" ") : '<span class="dim">none</span>';
  const gl = g.ros2_glove_publishers || {};
  const outside = [];
  if (ext.roscore) outside.push("ROS master");
  if (ext.hand) outside.push("hand controller (" + (ext.hand_nodes || []).join(", ") + ")");
  for (const f of FINGERS) if (ext.tactile && ext.tactile[f]) outside.push("tactile " + f);
  if (ext.manus_pub) outside.push("glove publisher");
  if (ext.bridge) outside.push("ros1_bridge");
  if (ext.commander) outside.push("a joint commander");
  return `<dl class="kv">
      <dt>ROS master</dt><dd><code>${esc(s.master.uri)}</code>${s.sim ? ` <span class="pill sim">practice master, not 11311</span>` : ""}</dd>
      <dt>ROS 1 nodes</dt><dd>${list(g.ros1_nodes)}</dd>
      <dt>ROS 2 nodes</dt><dd>${list(g.ros2_nodes)}</dd>
      <dt>Glove topics</dt><dd>${Object.keys(gl).map(i => `<span class="pill ${gl[i] ? "ok" : ""}">/manus_glove_${i}: ${gl[i]} publisher${gl[i] === 1 ? "" : "s"}</span>`).join(" ")}</dd>
      <dt>Joint commands</dt><dd>${(ext.cmd_publishers || []).length ? list(ext.cmd_publishers) + " publish on <code>joint_cmd</code>" : '<span class="dim">nobody is publishing joint commands</span>'}${g.ros2_cmd_publishers ? ` · ${g.ros2_cmd_publishers} on the ROS 2 side` : ""}</dd>
      <dt>Started outside the GUI</dt><dd>${outside.length ? outside.map(esc).join(", ") : '<span class="dim">nothing</span>'}</dd>
    </dl>
    ${s.control.foreign && s.control.foreign.length ? `<div class="hint err small mt"><b>Another program is commanding the hand:</b> ${s.control.foreign.map(esc).join(", ")}. Two commanders fight each other — stop one of them.</div>` : ""}`;
}

function systemHTML(s) {
  const sy = s.system;
  if (!sy) return `<div class="skeleton" style="height:120px"></div>`;
  const hw = sy.hardware, ws = sy.workspaces;
  const yes = (ok, t, f) => `<span class="${ok ? "c-ok" : "c-warn"}">${esc(ok ? t : f)}</span>`;
  const log = sy.xela_log || {};
  return `<dl class="kv">
      <dt>Hand adapter (PEAK)</dt><dd>${yes(hw.peak.count > 0, hw.peak.device_nodes.join(", ") || "found", "not found — plug in the USB cable of the hand")}</dd>
      <dt>Sensor adapters (esd)</dt><dd>${yes(hw.esd.count >= 4, `${hw.esd.count} found`, `${hw.esd.count} of 4 found`)} <span class="dim mono tiny">${esc(hw.esd.serials.join(" · "))}</span></dd>
      <dt>Manus dongle</dt><dd>${yes(hw.manus.count > 0, "plugged in", "not plugged in")} · udev rule ${yes(hw.manus.udev_rule, "installed", "missing")}</dd>
      <dt>Cameras</dt><dd>${hw.cameras.length ? hw.cameras.map(c => `<code>${esc(c)}</code>`).join(" ") : '<span class="dim">none</span>'}</dd>
      <dt>ROS</dt><dd>Noetic ${yes(ws.noetic, "✓", "missing")} · Foxy ${yes(ws.foxy, "✓", "missing")} · ros1_bridge ${yes(ws.bridge, "✓", "missing")}</dd>
      <dt>Workspaces</dt><dd><code>ros_ws</code> ${yes(ws.ros1_built, "built", "NOT built")} · <code>manus_ros2_ws</code> ${yes(ws.ros2_built, "built", "NOT built")} · XELA suite ${yes(ws.xela_suite, "✓", "missing")}</dd>
      <dt>This PC's addresses</dt><dd>${sy.ips.map(i => `<span class="mono tiny">${esc(i.ip)} <span class="dim">${esc(i.iface)}</span></span>`).join(" · ")}</dd>
      <dt>Tactile server address</dt><dd><code>${esc(s.tactile_ip.ip)}</code> <span class="dim small">(${esc(s.tactile_ip.reason)})</span></dd>
      <dt>Free disk space</dt><dd>${esc(sy.disk.human)}</dd>
      <dt>This folder</dt><dd class="mono tiny">${esc(tildePath(s.root))}</dd>
      <dt>Logs of this session</dt><dd class="mono tiny">${esc(tildePath(s.root))}/logs/${esc(s.session)}</dd>
    </dl>
    ${!ws.ros1_built || !ws.ros2_built ? `<div class="mt">${termBlock(["cd " + tildePath(s.root), "./scripts/build_all.sh"], "Build the workspaces", true)}</div>` : ""}
    ${log.exists && log.size > 1e9 ? `<div class="hint warn small mt"><b>${esc(log.path)}</b> has grown to ${esc(log.human)}. Every xela_server appends to it and nothing ever trims it. Emptying it is safe while no sensor program runs:
      <div class="mt">${termBlock(["sudo truncate -s 0 " + log.path], "Empty the XELA log", true)}</div></div>` : ""}`;
}

export default {
  id: "tools", title: "Tools",

  mount(root, ctx) {
    rootEl = root;
    portResult = null; logFor = null; lastRows = 0; logReady = false; logHeld = [];
    root.innerHTML = `
      <div class="grid g-main" style="align-items:start">
        <div class="stack">
          <div class="card"><header><h2>Programs</h2><span class="spacer"></span>
              <button class="btn sm ghost" data-log="gui">Log</button>
              <button class="btn sm danger" ${apiAttr("stop_all", {}, { confirm: "Motors off first, then every program the GUI started is stopped in the right order.", title: "Stop everything?", danger: true, say: true })}>Stop all</button></header>
            <div id="tProg"></div>
            <div id="tOrph"></div></div>
          <div class="card"><header><h2>Lab scripts</h2><span class="spacer"></span><span class="cap mono" id="tScrDir"></span></header>
            <div id="tScr"></div><div id="tScrOut"></div>
            <div id="tScrLogBox" class="hide"><div class="log short mt" id="tScrLog"></div>
              <div class="row mt"><input type="text" id="tIn" style="flex:1 1 220px;width:auto" class="mono" spellcheck="false" placeholder="Type a line for the script and press Enter"><button class="btn sm" data-do="send">Send</button></div></div></div>
        </div>
        <div class="stack">
          <div class="card"><header><h2>Ports</h2></header>
            <div id="tPorts"></div>
            <div class="mt">${termBlock(["sudo lsof -i :5000", "(read the PID column of the answer, for example 12345)", "sudo kill -9 12345"], "Free a port by hand")}</div></div>
          <div class="card"><header><h2>Terminals</h2></header>
            <div class="grid g2" style="gap:8px">${TERMS.map(([env, name, text]) => `<button class="libbtn" title="Opens a terminal window. ${esc(text)}" ${apiAttr("open_terminal", { env }, { say: true })}><span>${esc(name)}</span></button>`).join("")}</div></div>
          <div class="card"><header><h2>ROS network</h2></header><div id="tGraph"></div></div>
          <div class="card"><header><h2>This PC</h2></header><div id="tSys"></div></div>
        </div>
      </div>`;
    $("#tIn", root).addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); this.handlers.send(null, e, ctx); } });
    root.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.id === "tPort") { e.preventDefault(); this.handlers.portLook(e.target, e, ctx); } });
    unsubLog = ctx.onLog(rows => {
      if (!rootEl || !logFor) return;
      const mine = rows.filter(r => r.u === "script" && r.i > lastRows && r.t >= logFor - 1);
      if (!mine.length) return;
      if (!logReady) { logHeld = logHeld.concat(mine).slice(-600); return; }
      lastRows = mine[mine.length - 1].i;
      appendLog($("#tScrLog", rootEl), mine, 600);
    });
  },

  unmount() {
    if (unsubLog) unsubLog();
    unsubLog = null;
    rootEl = null;
  },

  update(s, ctx) {
    if (!rootEl) return;
    setHTML($("#tProg", rootEl), programsHTML(s));
    setHTML($("#tOrph", rootEl), s.orphans && s.orphans.length ? `<div class="hint warn small mt"><b>${s.orphans.length} left-over process${s.orphans.length > 1 ? "es" : ""}</b> of an earlier GUI session that was closed the hard way:
        <div class="mono tiny" style="margin:6px 0;max-height:90px;overflow:auto">${s.orphans.map(o => `pid ${o.pid} · ${esc(o.unit || "?")} · ${esc(String(o.cmd || "").slice(0, 110))}`).join("<br>")}</div>
        <button class="btn sm warn" ${apiAttr("orphans_kill", {}, { say: true })}>End them</button></div>` : "");
    // the port table is not redrawn while somebody types a port number
    if (document.activeElement !== $("#tPort", rootEl)) {
      const keep = $("#tPort", rootEl) ? $("#tPort", rootEl).value : "";
      if (setHTML($("#tPorts", rootEl), portsHTML(s)) && keep) $("#tPort", rootEl).value = keep;
    }
    setText($("#tScrDir", rootEl), tildePath(s.lab_script_dir || ""));
    if (document.activeElement !== $("#tArgs", rootEl)) {
      const keep = $("#tArgs", rootEl) ? $("#tArgs", rootEl).value : "";
      if (setHTML($("#tScr", rootEl), scriptsHTML(s)) && keep) $("#tArgs", rootEl).value = keep;
    }
    setHTML($("#tScrOut", rootEl), scriptOutHTML(s));
    setHTML($("#tGraph", rootEl), graphHTML(s));
    setHTML($("#tSys", rootEl), systemHTML(s));
    // inline output of the running / last script
    const u = s.units.script;
    const marker = u ? u.started_at : null;
    $("#tScrLogBox", rootEl).classList.toggle("hide", !u);
    if (u && marker !== logFor) {
      logFor = marker;
      lastRows = 0; logReady = false; logHeld = [];
      const el = $("#tScrLog", rootEl);
      el.innerHTML = "";
      ctx.get("/api/logs?name=script&limit=600").catch(() => ({ rows: [] })).then(r => {
        if (!rootEl || logFor !== marker) return;
        const rows = (r.rows || []).filter(x => x.t >= marker - 1);     // only this run
        if (rows.length) lastRows = rows[rows.length - 1].i;
        const late = logHeld.filter(x => x.i > lastRows);
        if (late.length) lastRows = late[late.length - 1].i;
        logHeld = []; logReady = true;
        appendLog(el, rows.concat(late), 600);
        el.scrollTop = el.scrollHeight;
      });
    }
    const inp = $("#tIn", rootEl);
    if (inp) inp.disabled = !(u && unitActive(u));
  },

  handlers: {
    async portLook(el, ev, ctx) {
      const v = (el && el.dataset && el.dataset.port) || $("#tPort", rootEl).value;
      const port = Number(v);
      if (!port || port < 1 || port > 65535) { toast("warn", "Type a port number between 1 and 65535."); return; }
      const r = await ctx.act("port_info", { port });
      if (r.ok && r.data) { portResult = r.data; if (ctx.state) { $("#tPorts", rootEl).__html = null; setHTML($("#tPorts", rootEl), portsHTML(ctx.state)); $("#tPort", rootEl).value = String(port); } }
    },
    async portKill(el, ev, ctx) {
      const port = Number(el.dataset.port), pid = Number(el.dataset.pid);
      const ok = await confirmDialog(`End process ${pid}?`, `Process <b>${pid}</b> holds port <b>${port}</b>. It gets a polite stop signal first and is killed if it does not react. Do this only when you know that this program is a left-over.`, "End it", "danger");
      if (!ok) return;
      const r = await ctx.act("kill_pid", { port, pid }, { say: true });
      if (r.ok) { portResult = null; if (ctx.state) setHTML($("#tPorts", rootEl), portsHTML(ctx.state)); }
    },
    async scriptRun(el, ev, ctx) {
      const file = el.dataset.file;
      const s = ctx.state;
      const meta = s.lab_scripts.find(x => x.file === file);
      const commands = ["teleop.py", "leader_datacollection.py"].includes(file);
      if (commands && !s.sim) {
        const ok = await confirmDialog("Run " + file + "?", "This script <b>sends joint commands to the real hand</b>. Keep fingers and objects clear, and keep a hand on the E-STOP (Esc).", "Run it", "danger");
        if (!ok) return;
      }
      el.classList.add("busy");
      const r = await ctx.act("script_start", { file, args: $("#tArgs", rootEl).value.trim() });
      el.classList.remove("busy");
      if (r.ok && meta) toast("ok", file + " started — its output appears below.");
    },
    async send(el, ev, ctx) {
      const inp = $("#tIn", rootEl);
      const r = await ctx.act("unit_input", { name: "script", text: inp.value });
      if (r.ok) inp.value = "";
    },
  },
};

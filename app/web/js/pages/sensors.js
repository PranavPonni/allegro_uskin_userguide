// Sensors: CAN bus -> sensor configuration (xela_conf rewrites the .ini) ->
// tactile publishers -> live fingertips, zero, touch test, resting data.
import {
  $, $$, apiAttr, appendLog, dot, esc, fingerTag, fmtDate, icon, modal, pill, setClass, setHTML, setText, termBlock,
  tildePath, toast, FINGERS, FINGER_COLOR,
} from "../ui.js";
import { delta, drawLegend, drawTip, summary } from "../tactile.js";
import { Strip } from "../charts.js";
import { canDialog, checkRow, enabledFingers, unitActive, unitRow } from "../widgets.js";

const view = { mode: "upright", fs: 800, numbers: false };
const tt = { active: false, order: [], idx: 0, hold: 0, wrongT: 0, wrong: null, pause: 0, done: [] };
let strip = null;
let wiz = null;
let lastT = 0;
let rootEl = null;

const ago = (t, now) => {
  if (!t) return "";
  const d = Math.max(0, now - t);
  if (d < 90) return "just now";
  if (d < 3600) return Math.round(d / 60) + " min ago";
  if (d < 86400 * 2) return Math.round(d / 3600) + " h ago";
  if (d < 86400 * 21) return Math.round(d / 86400) + " days ago";
  return Math.round(d / 86400 / 7) + " weeks ago";
};

// ------------------------------------------------------------------ 1 CAN
function canHTML(s) {
  const cans = s.can || [];
  const job = s.can_job || {};
  const byChan = {};
  for (const f of FINGERS) (byChan[s.sensors[f].channel] = byChan[s.sensors[f].channel] || []).push(f);
  const step = s.steps.find(x => x.id === "can") || {};
  let tiles = cans.map(c => {
    const errs = c.rx_errors + c.tx_errors;
    const odd = c.state && !/error-active/i.test(c.state) ? c.state : "";
    return `
    <div class="can-tile" title="${esc([c.driver, c.usb_serial, c.state].filter(Boolean).join(" · "))}">
      <div class="nm">${dot(c.ok ? "ok" : c.up ? "warn" : "", c.rx_rate > 0)}${esc(c.name)} ${pill(c.ok ? "ok" : c.up ? "warn" : "", c.up ? "UP" : "DOWN")}</div>
      <div class="small">${(byChan[c.name] || []).map(fingerTag).join(" ") || '<span class="dim">not used</span>'}</div>
      <div class="small muted num">${c.bitrate ? (c.bitrate / 1e6) + " Mbit/s" : "bit rate not set"} · ${Math.round(c.rx_rate || 0)} frames/s${odd ? ` · <span class="c-warn">${esc(odd)}</span>` : ""}${errs ? ` · <span class="c-warn">${errs} errors</span>` : ""}${c.bus_off ? ` · <span class="c-err">bus-off ${c.bus_off}</span>` : ""}</div>
    </div>`;
  }).join("");
  if (!cans.length) tiles = `<div class="empty" style="grid-column:1/-1"><div>No CAN interface found. Plug in the USB adapters of the fingertip sensors (esd CAN-USB/2).</div></div>`;
  const allUp = cans.length && FINGERS.filter(f => s.sensors[f].enable).every(f => (cans.find(c => c.name === s.sensors[f].channel) || {}).ok);
  return `<header><h2>CAN bus</h2>${pill(allUp ? "ok" : "warn", allUp ? "up" : "down")}
      <span class="spacer"></span>
      <button class="btn sm ${allUp ? "" : "primary"}" data-do="canUp" ${job.running ? "disabled" : ""} title="Linux leaves the interfaces down after every reboot and re-plug">Bring up</button>
      <button class="btn ghost sm" data-do="canReset" ${job.running ? "disabled" : ""} title="Down, set the bit rate again, up. Use it when an interface shows BUS-OFF or errors.">Reset</button>
      <button class="btn ghost sm" data-do="canDown" ${job.running ? "disabled" : ""}>Take down</button></header>
    <div class="grid g4">${tiles}</div>
    ${job.running ? `<div class="scanbar mt"></div>` : ""}
    <div class="mt">${termBlock(step.terminal)}</div>`;
}

// ------------------------------------------------------------------ 2 configuration files
function confHTML(s) {
  const x = (s.system && s.system.xela) || {};
  const step = s.steps.find(q => q.id === "sensor_config") || {};
  const rows = FINGERS.map(f => {
    const i = x[f], sen = s.sensors[f];
    if (!i) return `<tr><td>${fingerTag(f)}</td><td colspan="3"><div class="skeleton"></div></td></tr>`;
    const ids = (i.sensors || []).map(q => q.ctrl_id).join(", ") || "—";
    let status;
    if (!sen.enable) status = pill("", "disabled");
    else if (!i.exists) status = pill("error", "file missing");
    else if (i.error) status = pill("error", i.error);
    else if (!i.channel_ok) status = pill("warn", "channel " + ((i.can || {}).channel || "?") + ", expected " + i.expected_channel);
    else if (!i.model_ok) status = pill("warn", "model is not " + i.expected_model);
    else status = pill("ok", "valid");
    return `<tr>
      <td>${fingerTag(f)}</td>
      <td><code>${esc(tildePath(i.path))}</code><div class="small dim">${i.exists ? `written ${fmtDate(i.mtime)} · ${ago(i.mtime, s.time)} · ${esc((i.can || {}).channel || "?")} · ctrl_id ${esc(ids)}` : "does not exist yet"}</div></td>
      <td>${status}</td>
      <td class="acts nowrap"><button class="btn sm primary" data-do="wizard" data-finger="${f}">Configure</button>
        <button class="btn sm ghost" data-do="showFile" data-finger="${f}">File</button>
        <button class="btn sm ghost" data-do="backups" data-finger="${f}">Backups</button></td></tr>`;
  }).join("");
  const j = s.xela.job;
  const running = j && j.phase !== "done";
  return `<header><h2>Configuration</h2>
      ${running ? `<span class="pill busy">xela_conf · ${esc(j.finger)}</span><button class="btn sm" data-do="wizard" data-finger="${esc(j.finger)}">Show</button>` : ""}
      <span class="spacer"></span></header>
    <div class="tscroll"><table class="t"><thead><tr><th>Finger</th><th title="xela_conf rewrites the file only when the sensor answers. A fresh “written” time proves that the fingertip is alive.">File · written by xela_conf</th><th>Check</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="mt">${termBlock(step.terminal)}</div>`;
}

// ------------------------------------------------------------------ 3 publishers
function pubHTML(s) {
  const en = enabledFingers(s);
  const anyActive = en.some(f => unitActive(s.units["tactile_" + f]));
  const q = s.sequence;
  const step = s.steps.find(x => x.id === "tactile") || {};
  let rows = FINGERS.map(f => {
    const u = s.units["tactile_" + f];
    if (!s.sensors[f].enable) return `<div class="unit">${dot("")}<div><div class="t">${f}</div><div class="h">disabled in the settings</div></div><div></div></div>`;
    return unitRow(u, { external: s.external.tactile[f], title: f });
  }).join("");
  return `<header><h2>Publishers</h2><span class="spacer"></span>
      <button class="btn sm primary" ${apiAttr("start_all", { what: "tactile" })} ${q.running ? "disabled" : ""}>Start all</button>
      <button class="btn ghost sm" data-do="stopAllTactile" ${anyActive ? "" : "disabled"}>Stop all</button></header>
    <div class="units">${rows}</div>
    ${q.running && /tactile|core|everything/i.test(q.name) ? `<div class="cap mt">${dot("busy", true)} ${esc(q.step)}</div>` : ""}
    <div class="row mt"><span class="cap">xela_viz</span>${FINGERS.filter(f => s.sensors[f].enable).map(f => `<button class="btn sm ghost" ${apiAttr("unit_start", { name: "xela_viz_" + f })} title="Open XELA's viewer window (xela_viz) for this finger">${f}</button>`).join("")}</div>
    <div class="mt">${termBlock(step.terminal)}</div>`;
}

// ------------------------------------------------------------------ 5 resting data
function baseHTML(s) {
  const b = s.baseline || {};
  let html = "";
  if (b.running) html += `<div class="cap">Recording · keep your hands off the fingertips</div><div class="scanbar" style="margin-top:8px"><i style="width:${Math.round((b.progress || 0) * 100)}%"></i></div>`;
  const r = b.result;
  if (r) {
    const rows = Object.entries(r.fingers).map(([f, d]) => d.error ? `<tr><td>${fingerTag(f)}</td><td colspan="7" class="c-err">${esc(d.error)} (${d.samples} samples)</td></tr>` : `<tr>
      <td>${fingerTag(f)}</td><td class="num">${d.samples} <span class="dim">(${d.rate} Hz)</span></td>
      <td class="num">${d.mean.map(v => Math.round(v)).join(", ")}</td><td class="num">${d.noise.join(", ")}</td><td class="num">${d.noise_max}</td>
      <td class="num">${d.drift}</td><td class="num ${d.dead.length ? "c-err" : ""}">${d.dead.length ? d.dead.join(", ") : "none"}</td>
      <td class="num ${d.noisy.length ? "c-warn" : ""}">${d.noisy.length ? d.noisy.join(", ") : "none"}</td><td>${pill(d.ok ? "ok" : "warn", d.ok ? "healthy" : "check")}</td></tr>`).join("");
    html += `<div style="overflow:auto"><table class="t mt"><thead><tr><th>Finger</th><th class="num">Samples</th><th class="num">Mean raw x, y, z</th><th class="num">Noise σ x, y, z</th><th class="num">Worst taxel σ</th><th class="num">Drift</th><th class="num">Dead taxels</th><th class="num">Noisy taxels</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
      <div class="tiny dim mt wrap">${fmtDate(r.t)} · ${r.seconds} s${r.file ? ` · <code>${esc(tildePath(r.file))}</code>` : ""}${r.file_error ? ` · <span class="c-err">not saved: ${esc(r.file_error)}</span>` : ""}</div>`;
  }
  return html;
}

// ------------------------------------------------------------------ touch test banner
function touchHTML(s) {
  if (!tt.active) {
    const res = s.touch_test || {};
    const en = enabledFingers(s);
    const n = en.filter(f => res[f]).length;
    if (!n) return "";
    return `<div class="hint ${n === en.length ? "ok" : ""} mt">Touch test · ${en.map(f => `${res[f] ? "✓" : "○"} ${f}`).join(" &nbsp; ")} &nbsp; <button class="linkbtn" ${apiAttr("touch_test_set", { finger: "reset" })}>Reset</button></div>`;
  }
  const f = tt.order[tt.idx];
  const th = (s.health.tactile || {})[f] || {};
  let extra = "";
  if (!th.ok) extra = `<div class="c-warn small" style="margin-top:6px">The ${f} sensor gives no valid data right now (${esc(th.text || "no data")}).</div>`;
  if (tt.wrong) extra = `<div class="c-err" style="margin-top:6px"><b>The ${tt.wrong} picture reacts, not the ${f} one.</b> The configuration files (or the USB adapters) of these two fingers are swapped: the file named <code>${f}.ini</code> points at the sensor that sits on the ${tt.wrong} finger. Swap the two adapters, or run “Configure …” for both fingers.</div>`;
  return `<div class="card mt">
    <div class="row"><div class="grow"><div class="cap">Touch test · ${tt.idx + 1} / ${tt.order.length}</div>
      <h2 class="row" style="margin-top:4px"><span class="tag-finger f-${f}"></span>Press the ${f} fingertip</h2>
      <div class="muted small">Only its own map should light up.</div>${extra}</div>
      <button class="btn ghost" data-do="touchSkip">Skip</button><button class="btn ghost" data-do="touchStop">Stop</button></div></div>`;
}

// ------------------------------------------------------------------ wizard (xela_conf)
function diffLines(a, b) {
  const A = String(a || "").replace(/\n+$/, "").split("\n"), B = String(b || "").replace(/\n+$/, "").split("\n");
  const n = A.length, m = B.length;
  const L = Array.from({ length: n + 1 }, () => new Int32Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = A[i].trim() === B[j].trim() ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const oa = [], ob = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (A[i].trim() === B[j].trim()) { oa.push([A[i], ""]); ob.push([B[j], ""]); i++; j++; }
    else if (L[i + 1][j] >= L[i][j + 1]) { oa.push([A[i], "del"]); i++; }
    else { ob.push([B[j], "add"]); j++; }
  }
  while (i < n) oa.push([A[i++], "del"]);
  while (j < m) ob.push([B[j++], "add"]);
  const h = rows => rows.map(([t, k]) => k ? `<span class="${k}">${esc(t) || " "}</span>` : esc(t) + "\n").join("");
  return { a: h(oa), b: h(ob), changed: oa.some(r => r[1]) || ob.some(r => r[1]) };
}

function wizSteps(active) {
  const names = ["Prepare", "Scan", "Save", "Proof"];
  return names.map((n, k) => `<span class="${k === active ? "on" : k < active ? "done" : ""}">${n}</span>`).join("");
}

function wizPrepareHTML(s) {
  const f = wiz.finger, sen = s.sensors[f];
  const info = ((s.system && s.system.xela) || {})[f] || {};
  const scan = wiz.scan || sen.channel, store = wiz.store || sen.channel;
  const chans = Array.from(new Set([].concat(s.can.map(c => c.name), FINGERS.map(q => s.sensors[q].channel))));
  const scanIf = s.can.find(c => c.name === scan);
  const pubActive = unitActive(s.units["tactile_" + f]);
  const other = FINGERS.filter(o => o !== f && unitActive(s.units["tactile_" + o]) && s.sensors[o].channel === scan);
  const checks = [];
  checks.push([!!scanIf && scanIf.up, scanIf ? `CAN interface ${scan} is ${scanIf.up ? "UP" : "DOWN"}` : `CAN interface ${scan} does not exist (adapter unplugged?)`,
    scanIf && !scanIf.up ? `<button class="btn sm primary" data-do="canUp">Bring CAN up</button>` : ""]);
  checks.push([!pubActive, pubActive ? `The ${f} tactile publisher is running — xela_conf cannot share the CAN channel with it` : `The ${f} tactile publisher is stopped`,
    pubActive ? `<button class="btn sm" ${apiAttr("unit_stop", { name: "tactile_" + f })}>Stop it</button>` : ""]);
  if (other.length) checks.push([false, `Channel ${scan} is in use by the ${other.join(", ")} publisher`, `<button class="btn sm" ${apiAttr("unit_stop", { name: "tactile_" + other[0] })}>Stop it</button>`]);
  const ready = checks.every(c => c[0]);
  const cmd = ((s.xela.commands || {})[f] || []).map(l => l.replace(/-c \S+/, "-c " + scan)).concat(["y        (then Enter, when it asks “Save:”)"]);
  const opt = (v, cur) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(v)}${(s.can.find(c => c.name === v) || {}).up ? "  (up)" : "  (down)"}</option>`;
  return `
    <div class="grid g2">
      <div class="col">
        <p class="muted"><code>xela_conf</code> scans one CAN channel (about ${s.xela.scan_seconds} s). If a sensor answers it asks <b>“Save:”</b> — <b>y</b> rewrites the file. No answer, no rewrite.</p>
        <label class="f"><span>Finger</span><select data-wz="finger">${FINGERS.map(q => `<option value="${q}" ${q === f ? "selected" : ""}>${q}</option>`).join("")}</select></label>
        <div class="grid g2">
          <label class="f"><span>CAN channel to scan</span><select data-wz="scan">${chans.map(c => opt(c, scan)).join("")}</select></label>
          <label class="f"><span>Channel written into the file</span><select data-wz="store">${chans.map(c => opt(c, store)).join("")}</select></label>
        </div>
        <label class="switch small"><input type="checkbox" data-wz="dry" ${wiz.dry ? "checked" : ""}><i></i>Detect only — do not write the file</label>
        <div>${checks.map(c => `<div class="check ${c[0] ? "ok" : "error"}">${icon(c[0] ? "check" : "x")}<span>${esc(c[1])} ${c[2]}</span></div>`).join("")}</div>
        ${termBlock(cmd)}
      </div>
      <div class="col">
        <h3>Current file · ${esc(tildePath(info.path || sen.config))}</h3>
        <div class="small muted">${info.exists ? `written <b>${fmtDate(info.mtime)}</b> (${ago(info.mtime, s.time)})` : "does not exist yet — xela_conf will create it"}</div>
        <pre class="term" style="max-height:300px;overflow:auto">${esc(info.text || "(no file)")}</pre>
        <div class="small dim">A copy is kept in <code>${esc(tildePath(s.xela.backup_dir))}</code> before anything is written.</div>
      </div>
    </div>
    <div class="foot"><button class="btn ghost" data-do="wzClose">Close</button>
      <button class="btn primary lg" data-do="wzStart" ${ready ? "" : "disabled"}>${wiz.dry ? "Start the scan (detect only)" : "Start the scan"}</button></div>`;
}

function wizJobHTML(s, j) {
  const det = j.detected || {};
  const what = [det.ctrl_id !== undefined ? "controller ID " + det.ctrl_id : "", det.model ? "model reported “" + det.model + "”" : "", det.size ? "size " + det.size : ""].filter(Boolean).join(", ");
  if (j.phase === "scanning") {
    return `<h2 style="font-size:17px">${dot("busy", true)} Scanning <code>${esc(j.scan_channel)}</code> for the ${esc(j.finger)} sensor …</h2>
      <p class="muted">About ${s.xela.scan_seconds} seconds. Leave the cables alone.</p>
      <div class="scanbar"><i id="wzBar" style="width:2%"></i></div>
      ${j.found !== null && j.found !== undefined ? `<p class="mt">${j.found ? `<b class="c-ok">Found ${j.found} sensor(s)</b>${what ? " — " + esc(what) : ""}` : `<b class="c-err">No sensor answered so far.</b>`}</p>` : ""}
      <div class="foot"><button class="btn ghost" data-do="wzCancel">Cancel the scan</button></div>`;
  }
  if (j.phase === "prompt") {
    return `<div class="hint ok"><b style="font-size:15px">A sensor answered on ${esc(j.scan_channel)}.</b> ${j.found ? "xela_conf found " + j.found + " sensor(s)" : ""}${what ? ": " + esc(what) : ""}.</div>
      <p class="mt">xela_conf asks <code>Save:</code> — <b>y</b> rewrites <code>${esc(tildePath(j.target))}</code> (in a terminal: <kbd>y</kbd>, then <kbd>Enter</kbd>).</p>
      ${det.model && det.model !== j.expected_model ? `<p class="small dim">xela_conf reports the model as “${esc(det.model)}”. The fingertips are the curved <b>${esc(j.expected_model)}</b> model (30 taxels), so after saving the GUI sets <code>model = ${esc(j.expected_model)}</code> and <code>channel = ${esc(j.store_channel)}</code> — the same two lines that are otherwise corrected by hand.</p>` : ""}
      <div class="row mt" style="gap:14px"><button class="btn ok xl" data-do="wzAnswer" data-a="y">y — save: rewrite the file</button>
        <button class="btn xl" data-do="wzAnswer" data-a="n">n — do not save</button></div>`;
  }
  if (j.phase === "saving") {
    return `<h2 style="font-size:17px">${dot("busy", true)} ${j.answer === "y" ? "xela_conf is writing the file …" : "xela_conf is closing …"}</h2><div class="scanbar mt"><i style="width:100%;opacity:.4"></i></div>`;
  }
  // done
  const again = `<button class="btn" data-do="wzAgain">Run it again</button>`;
  const close = `<button class="btn ghost" data-do="wzClose">Close</button>`;
  if (j.result === "ok") {
    const d = diffLines(j.before.text, j.after.text);
    const pubBtn = `<button class="btn primary lg" data-do="wzStartPub" data-finger="${esc(j.finger)}">Start the ${esc(j.finger)} publisher</button>`;
    return `<div class="verdict"><div class="bigcheck">${icon("check")}</div><div><h2 style="font-size:19px">The file was rewritten — the ${esc(j.finger)} sensor is alive</h2>
        <div class="muted">${esc(j.message)}</div></div></div>
      <div class="proof mt">
        <div class="box"><h3>Before</h3><div class="small muted" style="margin:4px 0 8px">${j.before.exists ? "written " + fmtDate(j.before.mtime) : "the file did not exist"}</div><div class="diff">${j.before.exists ? d.a : ""}</div></div>
        <div class="arrow">${icon("arrow")}</div>
        <div class="box new"><h3 class="c-ok">Now</h3><div class="small" style="margin:4px 0 8px">written <b class="c-ok">${fmtDate(j.after.mtime)}</b></div><div class="diff">${d.b}</div></div>
      </div>
      ${!d.changed && j.before.exists ? `<div class="small muted mt">The contents are the same as before — the new “written” time is what proves that xela_conf detected the sensor just now.</div>` : ""}
      ${(j.corrections || []).length ? `<div class="hint small mt">After xela_conf saved the file, the GUI applied the usual manual corrections: ${j.corrections.map(c => `<code>${esc(c.key)} = ${esc(c.old)}</code> → <code>${esc(c.new)}</code> in ${esc(c.section)}`).join(", ")}.</div>` : ""}
      ${j.ctrl_id_changed ? `<div class="hint warn small mt">${icon("warn")} The controller ID is different from the one in the old file. That is normal after a sensor was replaced — otherwise check that the right adapter is plugged into this finger.</div>` : ""}
      ${j.backup ? `<div class="small dim mt">The previous file is kept as <code>${esc(tildePath(j.backup))}</code>.</div>` : ""}
      <div class="foot">${close}${again}${pubBtn}</div>`;
  }
  if (j.result === "detected") {
    return `<div class="verdict"><div class="bigcheck">${icon("check")}</div><div><h2 style="font-size:19px">Sensor detected (nothing written)</h2><div class="muted">${esc(j.message)}</div></div></div>
      <p class="mt muted">This was a detect-only run. Run it again without “Detect only” to rewrite the file.</p><div class="foot">${close}${again}</div>`;
  }
  const title = { not_found: "No sensor answered — the file was NOT rewritten", declined: "Not saved", cancelled: "Cancelled", error: "xela_conf did not finish properly" }[j.result] || "Finished";
  const tips = j.result === "not_found" ? `<div class="mt"><b>Work through this list, then run it again:</b>
      <div class="check info">${icon("info")}<span>Is the flat cable of the fingertip sensor seated at both ends, and is the small sensor board powered (its USB adapter plugged in)?</span></div>
      <div class="check info">${icon("info")}<span>Is <code>${esc(j.scan_channel)}</code> really the adapter of this finger? Try the other channels in “CAN channel to scan”.</span></div>
      <div class="check info">${icon("info")}<span>Reset the CAN bus (button “Reset” on the CAN bus card) — a channel in BUS-OFF state hears nothing.</span></div>
      <div class="check info">${icon("info")}<span>Nothing else may use the channel: stop the tactile publisher and any <code>xela_server</code> left over in a terminal.</span></div></div>`
    : j.can_failed ? `<div class="mt"><b>xela_conf could not open the CAN channel. Check, then run it again:</b>
      <div class="check info">${icon("info")}<span>Is <code>${esc(j.scan_channel)}</code> UP? Press “Bring up” in the CAN bus card, or “Reset” if it shows BUS-OFF.</span></div>
      <div class="check info">${icon("info")}<span>Is a <code>xela_server</code> still running on this channel — a tactile publisher here, or one started in a terminal? Stop it first; Tools → Ports shows who is using port 5000 / 5050 / 5100 / 5150.</span></div></div>` : "";
  return `<div class="verdict"><div class="bigcheck bad">${icon(j.result === "declined" || j.result === "cancelled" ? "info" : "x")}</div><div><h2 style="font-size:19px">${title}</h2><div class="muted">${esc(j.message)}</div></div></div>
    ${tips}<div class="foot">${close}${again}</div>`;
}

function renderWizard(ctx) {
  if (!wiz) return;
  const s = ctx.state;
  const body = wiz.m.body;
  const j = s.xela.job;
  if (j && j.phase !== "done" && !wiz.startedAt) wiz.startedAt = j.started;      // a run that is already going on
  const mine = !!(j && wiz.startedAt && j.started >= wiz.startedAt - 3);
  let active = 0, html;
  if (wiz.view === "prepare" && !(j && j.phase !== "done")) {
    html = wizPrepareHTML(s);
  } else if (!mine) {
    html = `<h2 style="font-size:17px">${dot("busy", true)} starting xela_conf …</h2>`;
    active = 1;
  } else {
    wiz.view = "job";
    wiz.finger = j.finger;
    if (!wiz.unsub) attachLog(ctx, j.log_from);
    html = wizJobHTML(s, j);
    active = j.phase === "scanning" ? 1 : j.phase === "prompt" ? 2 : 3;
    if (j.phase === "scanning" && wiz.scanT0 === undefined) wiz.scanT0 = performance.now() - Math.max(0, s.time - j.started) * 1000;
  }
  if (active === 3 && j && j.phase === "done") active = 4;                      // every step is behind us
  setHTML($("#wzSteps", body), wizSteps(active));
  setHTML($("#wzMain", body), html);
  setClass($("#wzLogBox", body), "hide", wiz.view !== "job");
}

function attachLog(ctx, after) {
  const el = $("#wzLog", wiz.m.body);
  el.innerHTML = "";
  let last = after || 0;
  const add = rows => {
    const mine = rows.filter(r => r.i > last);
    if (!mine.length) return;
    last = mine[mine.length - 1].i;
    appendLog(el, mine);
  };
  ctx.get(`/api/logs?name=xela_conf&after=${after || 0}&limit=800`).then(r => add(r.rows || [])).catch(() => { /* ignore */ });
  wiz.unsub = ctx.onLog(all => add(all.filter(r => r.u === "xela_conf")));
}

function openWizard(ctx, finger) {
  if (wiz) return;
  const body = document.createElement("div");
  body.innerHTML = `<div class="wiz-steps" id="wzSteps"></div><div id="wzMain"></div>
    <div id="wzLogBox" class="hide mt"><h3 style="margin-bottom:6px">Output of xela_conf</h3><div class="log short" id="wzLog"></div></div>`;
  const m = modal({
    title: "Sensor configuration — xela_conf", wide: true, body, buttons: [],
    onClose: () => { if (wiz) { if (wiz.unsub) wiz.unsub(); clearInterval(wiz.timer); } wiz = null; },
  });
  wiz = { finger, m, view: "prepare", scan: null, store: null, dry: false, unsub: null, startedAt: null };
  body.addEventListener("change", e => {
    const el = e.target.closest("[data-wz]");
    if (!el || !wiz) return;
    const k = el.dataset.wz;
    if (k === "finger") { wiz.finger = el.value; wiz.scan = null; wiz.store = null; }
    else if (k === "dry") wiz.dry = el.checked;
    else wiz[k] = el.value;
    renderWizard(ctx);
  });
  wiz.timer = setInterval(() => {
    if (!wiz || wiz.scanT0 === undefined) return;
    const bar = $("#wzBar", wiz.m.body);
    if (bar) bar.style.width = Math.min(96, 2 + (performance.now() - wiz.scanT0) / 10 / ctx.state.xela.scan_seconds) + "%";
  }, 200);
  renderWizard(ctx);
}

// ------------------------------------------------------------------ page
export default {
  id: "sensors", title: "Sensors",

  mount(root, ctx) {
    rootEl = root;
    root.innerHTML = `
      <div class="grid g-half">
       <div class="stack">
        <div class="card" id="sCan"></div>
        <div class="card" id="sConf"></div>
        <div class="card" id="sPub"></div>
       </div>
       <div class="stack">
        <div class="card">
          <header><h2>Live fingertips</h2><span class="spacer"></span>
            <button class="btn sm" ${apiAttr("tare", {}, { say: true })} title="Store the present readings as the zero of the maps. Do it while nothing touches the fingertips.">Zero</button>
            <button class="btn sm primary" data-do="touchStart" title="Press each fingertip in turn: only its own map may light up">Touch test</button></header>
          <div class="row" style="gap:10px 18px">
            <div class="seg" id="sMode"><button data-mode="upright" class="${view.mode === "upright" ? "on" : ""}" title="Fingertip up">Upright</button><button data-mode="xela" class="${view.mode === "xela" ? "on" : ""}" title="The 6 × 6 grid xela_server prints">XELA</button></div>
            <div class="ctl cap grow" style="flex-basis:230px"><span>Scale</span><input type="range" id="sFs" min="100" max="4000" step="50" value="${view.fs}" aria-label="Full scale in sensor counts"><b class="num" id="sFsV">${view.fs}</b></div>
            <canvas id="sLegend" style="width:90px;height:4px" title="Circle = one taxel · colour = change from the zero · arrow = shear"></canvas>
            <label class="switch cap"><input type="checkbox" id="sNum" ${view.numbers ? "checked" : ""}><i></i>Numbers</label>
          </div>
          <div id="sTouch"></div>
          <div class="tips4 mt" id="sTips">${FINGERS.map(f => `
            <div class="tip-card" data-finger="${f}">
              <div class="row nowrap">${fingerTag(f)}<span id="tipSt-${f}"></span><span class="spacer"></span><span class="tiny num dim nowrap" id="tipHz-${f}"></span></div>
              <canvas id="tip-${f}" style="margin-top:8px"></canvas>
              <div class="meta"><span class="cap">peak <b class="num" id="tipPk-${f}">0</b></span></div>
              <div class="meter"><i id="tipM-${f}"></i></div>
              <div class="row" style="margin-top:8px;min-height:26px" id="tipX-${f}"></div>
            </div>`).join("")}</div>
        </div>
        <div class="card"><header><h2>Contact strength</h2><span class="spacer"></span><span class="cap">12 s</span></header><canvas class="chart sm" id="sStrip"></canvas>
          <div class="legend">${FINGERS.map(f => `<span><i style="background:${FINGER_COLOR[f]}"></i>${f}</span>`).join("")}</div></div>
        <div class="card"><header><h2>Resting data</h2><span class="spacer"></span>
            <select id="sBaseSec" style="width:76px" aria-label="Seconds to record"><option value="2">2 s</option><option value="5" selected>5 s</option><option value="10">10 s</option><option value="30">30 s</option></select>
            <button class="btn sm" data-do="baseline" title="Records the untouched sensors and reports noise, drift, dead and noisy taxels">Record</button></header>
          <div id="sBase"></div></div>
       </div>
      </div>`;
    strip = new Strip($("#sStrip", root), { series: FINGERS.map(f => ({ name: f, color: FINGER_COLOR[f] })), seconds: 12, yMin: 0, yMax: 400, unit: "peak |Δ| (counts)" });
    $("#sMode", root).addEventListener("click", e => {
      const b = e.target.closest("button[data-mode]");
      if (!b) return;
      view.mode = b.dataset.mode;
      $$("#sMode button", root).forEach(x => x.classList.toggle("on", x === b));
    });
    $("#sFs", root).addEventListener("input", e => { view.fs = Number(e.target.value); setText($("#sFsV", root), view.fs); });
    $("#sNum", root).addEventListener("change", e => { view.numbers = e.target.checked; });
    drawLegend($("#sLegend", root));
    if (ctx.state && ctx.state.xela.job && ctx.state.xela.job.phase !== "done") openWizard(ctx, ctx.state.xela.job.finger);
  },

  unmount() {
    tt.active = false;
    strip = null;
    rootEl = null;
  },

  update(s, ctx) {
    if (!rootEl) return;
    setHTML($("#sCan", rootEl), canHTML(s));
    setHTML($("#sConf", rootEl), confHTML(s));
    setHTML($("#sPub", rootEl), pubHTML(s));
    setHTML($("#sBase", rootEl), baseHTML(s));
    setHTML($("#sTouch", rootEl), touchHTML(s));
    const res = s.touch_test || {};
    for (const f of FINGERS) {
      const h = (s.health.tactile || {})[f] || {};
      const sen = s.sensors[f];
      setHTML($("#tipSt-" + f, rootEl), !sen.enable ? pill("", "disabled") : h.ok ? "" : h.fresh ? pill("warn", "bad data") : pill("", "no data"));
      let x = res[f] ? `<span class="pill ok">✓ touch</span>` : "";
      if (s.sim) {
        const fault = s.sim_ctl && s.sim_ctl.fault[f];
        x += `<button class="btn sm" ${apiAttr("sim_touch", { finger: f, force: 0.9 })} title="Practice mode: press this simulated fingertip">Press</button>
          <button class="btn sm ghost" ${apiAttr("sim_fault", { finger: f, on: !fault }, { say: true })} title="Practice mode: a sensor that stops answering">${fault ? "Plug in" : "Unplug"}</button>`;
      }
      if (h.fresh && !h.ok) x += `<span class="small c-warn">${esc(h.text)}</span>`;
      setHTML($("#tipX-" + f, rootEl), x);
    }
    if (wiz) renderWizard(ctx);
  },

  frame(tm, ctx) {
    if (!rootEl) return;
    const dt = lastT ? Math.min(0.5, tm.now - lastT) : 0;
    lastT = tm.now;
    const zero = (ctx.tare && ctx.tare.fingers) || {};
    const maxes = {};
    const target = tt.active ? tt.order[tt.idx] : null;
    for (const f of FINGERS) {
      const t = tm.tac[f];
      const cv = $("#tip-" + f, rootEl);
      const stale = !t || t.age > 0.6;
      let d = null;
      if (t && zero[f]) d = delta(t.raw, zero[f]);
      const sm = summary(d);
      maxes[f] = stale || !d ? 0 : sm.max;
      drawTip(cv, f, d, t ? t.n : 30, {
        mode: view.mode, fullScale: view.fs, numbers: view.numbers, stale,
        message: !t ? "no data" : !zero[f] ? "zero …" : stale ? "stopped" : "",
        highlight: target === f ? FINGER_COLOR[f] : null,
      });
      setText($("#tipHz-" + f, rootEl), t && !stale ? Math.round(t.hz) + " Hz" : "");
      setText($("#tipPk-" + f, rootEl), Math.round(maxes[f]));
      const bar = $("#tipM-" + f, rootEl);
      if (bar) bar.style.width = Math.min(100, maxes[f] / view.fs * 100).toFixed(1) + "%";
    }
    if (strip) { strip.push(tm.now, FINGERS.map(f => maxes[f])); strip.draw(tm.now); }

    // touch test
    if (tt.active && target) {
      if (tt.pause > 0) { tt.pause -= dt; return; }
      const thr = Math.max(120, view.fs * 0.15);
      const mt = maxes[target] || 0;
      const others = FINGERS.filter(f => f !== target);
      const loud = others.reduce((b, f) => (maxes[f] > maxes[b] ? f : b), others[0]);
      if (mt > thr && others.every(f => maxes[f] < mt * 0.6)) { tt.hold += dt; tt.wrongT = 0; tt.wrong = null; }
      else {
        tt.hold = 0;
        if (maxes[loud] > thr && mt < thr * 0.5) { tt.wrongT += dt; if (tt.wrongT > 0.6 && tt.wrong !== loud) { tt.wrong = loud; setHTML($("#sTouch", rootEl), touchHTML(ctx.state)); } }
        else tt.wrongT = 0;
      }
      if (tt.hold > 0.25) {
        ctx.act("touch_test_set", { finger: target, passed: true }, { quiet: true });
        toast("ok", `${target}: touch test passed.`, 2200);
        tt.done.push(target);
        nextTouch(ctx);
      }
    }
  },

  handlers: {
    canUp(el, ev, ctx) { return canDialog(ctx, "up"); },
    canReset(el, ev, ctx) { return canDialog(ctx, "up", { force: true }); },
    canDown(el, ev, ctx) { return canDialog(ctx, "down"); },
    wizard(el, ev, ctx) { openWizard(ctx, el.dataset.finger); },
    async stopAllTactile(el, ev, ctx) {
      for (const f of FINGERS) if (unitActive(ctx.state.units["tactile_" + f])) await ctx.act("unit_stop", { name: "tactile_" + f });
    },
    showFile(el, ev, ctx) {
      const f = el.dataset.finger;
      const i = ((ctx.state.system && ctx.state.system.xela) || {})[f] || {};
      modal({
        title: `${f}.ini`, sub: esc(i.path || ""),
        body: `<div class="small muted mb">${i.exists ? `written <b>${fmtDate(i.mtime)}</b> · ${i.size} bytes` : "The file does not exist yet."}</div>
          <pre class="term">${esc(i.text || "")}</pre>
          <div class="mt">${[
            { ok: !!i.exists && !i.error, level: "error", text: i.exists ? (i.error ? "Not a valid sensor file: " + i.error : "The file can be read and has a [CAN] and a [sensor] section") : "The file is missing" },
            { ok: !!i.channel_ok, level: "warn", text: `[CAN] channel = ${(i.can || {}).channel || "?"} (expected ${i.expected_channel})` },
            { ok: !!i.model_ok, level: "warn", text: `[sensor] model = ${(i.sensors || []).map(q => q.model).join(", ") || "?"} (expected ${i.expected_model})` },
          ].map(checkRow).join("")}</div>
          <div class="small dim mt"><code>ctrl_id</code> is the CAN controller ID xela_conf found on the bus; <code>model = uSCu</code> is the curved 30-taxel fingertip; <code>channel</code> in [CAN] is the Linux interface (can0 … can3).</div>`,
        buttons: [{ label: "Fix channel / model lines", cls: "", onClick: async c => { await ctx.act("xela_fix", { finger: f }, { say: true }); c(); } }, { label: "Close", cls: "primary" }],
      });
    },
    backups(el, ev, ctx) {
      const f = el.dataset.finger;
      const list = (ctx.state.xela.backups || {})[f] || [];
      const row = b => `<tr><td><code>${esc(b.name)}</code></td><td>${fmtDate(b.mtime)}</td><td class="num">${esc(b.channel || "—")}</td>
        <td class="num">${esc((b.sensors || []).map(q => q.ctrl_id).join(", ") || "—")}</td>
        <td class="right"><button class="btn sm" ${apiAttr("xela_restore", { finger: f, name: b.name }, { confirm: "The current file is backed up first, then replaced by this copy.", title: "Restore " + b.name + "?", say: true })}>Restore</button></td></tr>`;
      modal({
        title: `Earlier versions of ${f}.ini`, wide: true,
        sub: `Every time the file is about to change, the GUI keeps a copy in <code>${esc(tildePath(ctx.state.xela.backup_dir))}</code>.`,
        body: (list.length ? `<table class="t"><thead><tr><th>Copy</th><th>Written</th><th class="num">CAN</th><th class="num">ctrl_id</th><th></th></tr></thead><tbody>${list.map(row).join("")}</tbody></table>` : `<div class="empty"><div>No copies yet — they appear after the first configuration run.</div></div>`) +
          (ctx.state.xela.reference[f] ? `<div class="hint small mt">There is also the lab's reference file <code>config/xela_reference/${f}.ini</code> (a copy of /etc/xela/${f}.ini taken when this folder was set up).
            <button class="btn sm" style="margin-left:8px" ${apiAttr("xela_restore", { finger: f, name: "reference" }, { confirm: "The current file is backed up first, then replaced by the lab reference copy.", title: "Restore the reference file?", say: true })}>Restore the reference</button></div>` : ""),
        buttons: [{ label: "Close", cls: "primary" }],
      });
    },
    baseline(el, ev, ctx) { return ctx.act("baseline_record", { seconds: Number($("#sBaseSec", rootEl).value) }, { say: true }); },

    // touch test
    touchStart(el, ev, ctx) {
      const s = ctx.state;
      const order = enabledFingers(s).filter(f => ((s.health.tactile || {})[f] || {}).ok);
      if (!order.length) { toast("warn", "No sensor is delivering data yet — start the tactile publishers first."); return; }
      Object.assign(tt, { active: true, order, idx: 0, hold: 0, wrongT: 0, wrong: null, pause: 0.4, done: [] });
      ctx.act("tare", {}, { quiet: true });
      setHTML($("#sTouch", rootEl), touchHTML(s));
      $("#sTouch", rootEl).scrollIntoView({ block: "nearest", behavior: "smooth" });
    },
    touchSkip(el, ev, ctx) { nextTouch(ctx); },
    touchStop(el, ev, ctx) { tt.active = false; setHTML($("#sTouch", rootEl), touchHTML(ctx.state)); },

    // wizard buttons
    wzClose() { if (wiz) wiz.m.close(); },
    async wzStart(el, ev, ctx) {
      if (!wiz) return;
      const s = ctx.state, sen = s.sensors[wiz.finger];
      el.classList.add("busy");
      wiz.startedAt = s.time;
      wiz.scanT0 = undefined;
      if (wiz.unsub) { wiz.unsub(); wiz.unsub = null; }
      const r = await ctx.act("xela_start", { finger: wiz.finger, scan_channel: wiz.scan || sen.channel, store_channel: wiz.store || sen.channel, dry_run: wiz.dry });
      el.classList.remove("busy");
      if (!wiz) return;
      if (r.ok) wiz.view = "job"; else wiz.startedAt = null;
      renderWizard(ctx);
    },
    wzAnswer(el, ev, ctx) { el.classList.add("busy"); return ctx.act("xela_answer", { text: el.dataset.a }); },
    wzCancel(el, ev, ctx) { return ctx.act("xela_cancel"); },
    wzAgain(el, ev, ctx) {
      if (!wiz) return;
      if (wiz.unsub) { wiz.unsub(); wiz.unsub = null; }
      Object.assign(wiz, { view: "prepare", startedAt: null, scanT0: undefined });
      renderWizard(ctx);
    },
    async wzStartPub(el, ev, ctx) {
      const r = await ctx.act("unit_start", { name: "tactile_" + el.dataset.finger }, { say: true });
      if (r.ok && wiz) wiz.m.close();
    },
  },
};

function nextTouch(ctx) {
  tt.idx += 1;
  tt.hold = 0; tt.wrongT = 0; tt.wrong = null; tt.pause = 0.7;
  if (tt.idx >= tt.order.length) {
    tt.active = false;
    const all = tt.done.length === tt.order.length;
    toast(all ? "ok" : "warn", all ? "Touch test finished: every fingertip lights up its own picture." : `Touch test finished: ${tt.done.length} of ${tt.order.length} fingertips confirmed.`, 6000);
  }
  if (rootEl) setHTML($("#sTouch", rootEl), touchHTML(ctx.state));
}

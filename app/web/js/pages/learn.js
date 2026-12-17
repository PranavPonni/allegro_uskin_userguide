// Learn: recordings -> data set -> trained policy -> the policy drives the hand.
// Every step is a `hu` command that the backend runs as a supervised program. This page starts
// them, shows their progress and their output, and asks before a policy may move the hand.
import {
  $, $$, appendLog, confirmDialog, esc, fmtDur, icon, modal, pill, setClass, setHTML, setText, termBlock, toast,
} from "../ui.js";

const POLICY = { act: "ACT", diffusion: "Diffusion", smolvla: "SmolVLA" };
const KINDS = ["act", "diffusion", "smolvla"];

let rootEl = null;
let ov = null;              // the lists: recorded folders, data sets, runs
let rev = -1;               // s.learn.rev the lists belong to
let loading = false;
let loadedAt = 0;
let unsubLog = null;
let logJob = 0;             // id of the job whose output is shown
let logReady = false;       // the output so far has been fetched; lines that arrive meanwhile wait in logWait
let logWait = [];
let lastRow = 0;
let confirmJob = 0;         // id of the job whose question is (or was) on the screen
let confirmDlg = null;
let seenDone = 0;           // id of the last finished job this page has reacted to
const ui = { policy: "act", src: "", ds: "", run: "", busy: false };

const num = id => { const v = $(id, rootEl).value.trim(); return v === "" ? null : Number(v); };
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

/** options of a <select> without losing what is chosen */
function fill(sel, items, want, empty) {
  const html = items.length ? items.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join("")
    : `<option value="">${esc(empty)}</option>`;
  if (sel.__opts !== html) { sel.__opts = html; sel.innerHTML = html; }
  sel.disabled = !items.length;
  const v = items.some(([x]) => x === want) ? want : (items.length ? items[0][0] : "");
  if (sel.value !== v) sel.value = v;
  return v;
}

function skeleton() {
  return `
    <div class="grid g-trio learn-grid">
      <div class="card lcard" id="lC1"><header><span class="step-no">01</span><h2>Data set</h2></header>
        <label class="f"><span>Recorded</span><select id="lSrc" aria-label="Recorded folder"></select></label>
        <div class="linfo mono" id="lSrcInfo"></div>
        <label class="f"><span>Task</span><input type="text" id="lTask" maxlength="200" title="What the hand does, in one sentence. SmolVLA reads it; ACT and Diffusion keep it as a label."></label>
        <details class="opts" id="lO1"><summary>Options</summary><div class="obody">
          <label class="f"><span>Name</span><input type="text" id="lDsName" maxlength="64" class="mono"></label>
          <label class="f"><span>Rate Hz</span><input type="number" id="lFps" min="1" max="200" step="1" placeholder="auto"></label>
          <label class="switch cap" title="Use the camera picture"><input type="checkbox" id="lVideo" checked><i></i>Camera</label>
          <label class="switch cap" title="Use the readings of every taxel"><input type="checkbox" id="lTac" checked><i></i>Tactile</label>
          <label class="switch cap" title="Leave out the still time before the first movement of every episode, so that the policy starts moving at once. Switch off only when waiting is part of the task."><input type="checkbox" id="lTrim" checked><i></i>Cut still start</label>
          <label class="switch cap" title="Add the mean reading of each fingertip to the joint state. This is how SmolVLA gets a sense of touch."><input type="checkbox" id="lTouch"><i></i>Touch in state</label>
          <label class="switch cap wide" title="Leave unusable episodes out instead of stopping"><input type="checkbox" id="lSkip"><i></i>Skip bad episodes</label>
        </div></details>
        <div class="fill"></div>
        <button class="btn primary block" id="lConvert" data-do="convert">Convert</button>
      </div>
      <div class="card lcard" id="lC2"><header><span class="step-no">02</span><h2>Train</h2></header>
        <div class="f"><span>Data set</span><div class="row nowrap"><select id="lDs" class="grow" aria-label="Data set"></select>
          <button class="btn ghost ico" id="lDelDs" data-do="delDs" aria-label="Delete this data set">${icon("trash")}</button></div></div>
        <div class="linfo" id="lDsInfo"></div>
        <div class="f"><span>Policy</span><div class="seg" id="lPol" role="group" aria-label="Policy">${KINDS.map(k =>
          `<button data-p="${k}">${POLICY[k]}</button>`).join("")}</div></div>
        <label class="f"><span>Steps</span><input type="number" id="lSteps" min="10" step="1000"></label>
        <details class="opts" id="lO2"><summary>Options</summary><div class="obody">
          <label class="f"><span>Batch</span><input type="number" id="lBatch" min="1" max="512" step="1"></label>
          <label class="f"><span>Name</span><input type="text" id="lRunName" maxlength="64" class="mono" placeholder="auto"></label>
          <label class="switch cap wide" title="Vary brightness, contrast and colour of the pictures a little; helps when the light changes"><input type="checkbox" id="lAug"><i></i>Vary the pictures</label>
        </div></details>
        <div class="hint warn hide" id="lFit"></div>
        <div class="fill"></div>
        <button class="btn primary block" id="lTrain" data-do="train">Train</button>
      </div>
      <div class="card lcard" id="lC3"><header><span class="step-no">03</span><h2>Policy</h2></header>
        <label class="f"><span>Run</span><select id="lRun" aria-label="Training run"></select></label>
        <div id="lRunInfo"></div>
        <div class="row" id="lRunActs"></div>
        <details class="opts" id="lO3"><summary>Options</summary><div class="obody">
          <label class="f"><span>Seconds</span><input type="number" id="lSec" min="0.5" max="600" step="0.5"></label>
          <label class="f"><span>Speed rad/s</span><input type="number" id="lSpeed" min="0.05" max="3" step="0.05"></label>
          <label class="f" title="The policy predicts several steps at once. It uses this many of them, then looks again and predicts anew: fewer reacts faster, more moves more smoothly."><span>Re-plan steps</span><input type="number" id="lReplan" min="1" step="1"></label>
          <label class="switch cap wide" title="First move slowly to the pose the recorded episodes start from"><input type="checkbox" id="lGoto"><i></i>Go to the start pose</label>
          <label class="switch cap wide" title="Use the tactile zero the GUI has instead of capturing a new one. For runs in which something already touches the fingertips at the start."><input type="checkbox" id="lKeep"><i></i>Keep the tactile zero</label>
          <label class="switch cap wide" id="lSmoothRow" title="Predict at every step and blend the overlapping predictions"><input type="checkbox" id="lSmooth"><i></i>Blend predictions</label>
          <label class="f wide" id="lRunTaskRow"><span>Task</span><input type="text" id="lRunTask" maxlength="200"></label>
        </div></details>
        <div class="fill"></div>
        <div class="row nowrap"><button class="btn" id="lDry" data-do="dry" title="The policy sees the live hand, sensors and camera and computes its actions. Nothing is sent.">Dry run</button>
          <button class="btn primary grow" id="lGo" data-do="go">Run</button></div>
      </div>
    </div>
    <div class="card hide" id="lOut"><header><h2>Output</h2><span class="cap wrap" id="lJobTitle"></span><span id="lJobPill"></span>
        <span class="spacer"></span><span class="cap num" id="lJobTime"></span>
        <button class="btn sm danger hide" id="lStop" data-do="stop">Stop</button></header>
      <div class="lprog hide" id="lProg"><div class="prog"><i></i></div>
        <div class="row cap"><span class="wrap" id="lProgText"></span><span class="spacer"></span><span class="num" id="lProgEta"></span></div></div>
      <div class="hint hide mb" id="lMsg"></div>
      <div id="lTerm"></div>
      <div class="log mt" id="lLog" role="log" aria-label="Output of the running step"></div>
    </div>`;
}

// ------------------------------------------------------------------ lists
function runInfo(r) {
  if (!r) return `<div class="empty">Train a policy first.</div>`;
  const e = r.eval;
  const head = e
    ? `<div class="lstat"><span class="big">${e.mae_deg.toFixed(2)}°</span><span class="cap">mean error · ${e.unseen ? "unseen episodes" : "training episodes"}</span></div>`
    : `<div class="lstat"><span class="big dim">—</span><span class="cap">${r.checkpoints.length ? "not evaluated yet" : "no checkpoint yet"}</span></div>`;
  const state = !r.checkpoints.length ? "" : r.finished ? pill("ok", "finished") : pill("warn", "not finished");
  return `${head}<dl class="kv mt">
    <dt>Policy</dt><dd>${esc(POLICY[r.policy] || r.policy || "?")} · ${esc(r.dataset || "?")} ${r.practice ? pill("sim", "practice") : ""}</dd>
    <dt>Trained</dt><dd>step ${r.step}${r.target ? " of " + r.target : ""} ${state}</dd></dl>`;
}

function runActs(r, busy) {
  if (!r) return "";
  const has = r.checkpoints.length > 0;
  const off = (cond) => (cond ? "" : "disabled");
  let s = `<button class="btn sm" data-do="evaluate" ${off(has && !busy)} title="Replay the set-aside episodes through the policy. The hand is not involved.">Evaluate</button>`;
  s += `<button class="btn sm" data-do="plots" ${off(r.eval && r.eval.plots.length)} title="Recorded command and policy command for the 16 joints">Plots</button>`;
  if (has && !r.finished) s += `<button class="btn sm" data-do="resume" ${off(!busy)} title="Continue the training from the last checkpoint">Continue</button>`;
  if (has && r.finished) s += `<button class="btn sm" data-do="longer" ${off(!busy)} title="Train this run on, up to a larger number of steps">Train longer</button>`;
  s += `<span class="spacer"></span><button class="btn sm ghost ico" data-do="delRun" ${off(!busy)} title="Delete this run (${esc(r.size || "")})" aria-label="Delete this run">${icon("trash")}</button>`;
  return s;
}

function drawLists(s) {
  if (!rootEl || !ov || !ov.ok) return;
  const sim = !!s.sim, busy = ui.busy;
  // ---- 01 recorded folders and converted data sets
  const rec = ov.recorded.slice().sort((a, b) => (a.practice === b.practice ? 0 : (a.practice === sim ? -1 : 1)));
  const recDir = s.recorder ? s.recorder.dataset_dir : "";
  const wantSrc = ui.src || (rec.find(r => r.path === recDir) || {}).path || "";
  const src = fill($("#lSrc", rootEl), rec.map(r => [r.path, `${r.name} · ${plural(r.episodes, "episode")}${r.practice ? " · practice" : ""}`]), wantSrc, "nothing recorded yet");
  const r0 = rec.find(r => r.path === src);
  if (rootEl.__src !== src) {                    // another folder: its own task sentence, name and rate
    rootEl.__src = src;
    $("#lTask", rootEl).value = r0 ? r0.task : "";
    $("#lDsName", rootEl).value = "";
    $("#lFps", rootEl).value = "";
    if (r0 && r0.fps === null) $("#lO1", rootEl).open = true;       // the files do not say the rate: the field is needed
  }
  setText($("#lSrcInfo", rootEl), r0 ? r0.where : "");
  $("#lDsName", rootEl).placeholder = r0 ? r0.name : "";
  $("#lTask", rootEl).placeholder = r0 ? r0.name.replace(/[_-]+/g, " ").trim() || "task" : "";
  $("#lFps", rootEl).placeholder = r0 && r0.fps ? String(Math.round(r0.fps)) : (r0 && r0.fps === null ? "e.g. 10" : "auto");
  $("#lConvert", rootEl).disabled = busy || !r0;

  // ---- 02 train
  const sets = ov.datasets.filter(d => !d.foreign);
  const dsName = fill($("#lDs", rootEl), sets.map(d => [d.name, `${d.name} · ${plural(d.episodes, "episode")} · ${d.fps} Hz`]), ui.ds, "convert a recording first");
  const ds = sets.find(d => d.name === dsName);
  setHTML($("#lDsInfo", rootEl), ds ? [`${ds.state_dim} joint values`, ds.tactile_dim ? `${ds.tactile_dim} tactile` : "",
    ds.camera ? `camera ${ds.camera[0]} × ${ds.camera[1]}` : "", ds.size].filter(Boolean).map(esc).join(" · ") + (ds.practice ? " " + pill("sim", "practice") : "") : "");
  const del = $("#lDelDs", rootEl);
  del.disabled = busy || !ds;
  del.title = ds ? `Delete this data set (${ds.size || ""})` : "";
  if (ds && ds.suits[ui.policy]) ui.policy = KINDS.find(k => !ds.suits[k]) || ui.policy;
  for (const b of $$("#lPol button", rootEl)) {
    const why = ds ? ds.suits[b.dataset.p] : "";
    b.disabled = !!why;
    b.title = why || "";
    b.classList.toggle("on", b.dataset.p === ui.policy);
  }
  const def = ov.defaults[ui.policy] || {};
  $("#lSteps", rootEl).placeholder = def.steps || "";
  $("#lBatch", rootEl).placeholder = def.batch_size || "";
  const unfit = ds ? ds.suits[ui.policy] : "";
  setClass($("#lFit", rootEl), "hide", !unfit);
  setText($("#lFit", rootEl), unfit || "");
  $("#lTrain", rootEl).disabled = busy || !ds || !!unfit;

  // ---- 03 policy
  const runName = fill($("#lRun", rootEl), ov.runs.map(r => [r.name, r.name]), ui.run, "train a policy first");
  const run = ov.runs.find(r => r.name === runName);
  setHTML($("#lRunInfo", rootEl), runInfo(run));
  setHTML($("#lRunActs", rootEl), runActs(run, busy));
  const has = !!run && run.checkpoints.length > 0;
  $("#lSec", rootEl).placeholder = run && run.seconds ? run.seconds.toFixed(1) : "auto";
  $("#lSpeed", rootEl).placeholder = run && run.speed ? run.speed.toFixed(2) : "auto";
  const rp = $("#lReplan", rootEl), blend = !!run && run.policy === "act" && $("#lSmooth", rootEl).checked;
  rp.placeholder = blend ? "1" : run && run.replan ? String(run.replan) : "auto";
  rp.max = run && run.replan_max ? run.replan_max : "";
  rp.disabled = blend;                              // blending predicts at every step
  setClass($("#lSmoothRow", rootEl), "hide", !run || run.policy !== "act");
  setClass($("#lRunTaskRow", rootEl), "hide", !run || run.policy !== "smolvla");
  $("#lRunTask", rootEl).placeholder = run && run.tasks && run.tasks.length ? run.tasks[0] : "";
  const hand = !!(s.health && s.health.hand && s.health.hand.ok);
  const practiceOnReal = !!run && run.practice && !sim;
  const go = $("#lGo", rootEl), dry = $("#lDry", rootEl);
  setText(go, sim ? "Run on the practice hand" : "Run on the hand");
  go.disabled = busy || !has || !hand || practiceOnReal;
  dry.disabled = busy || !has || !hand;
  go.title = !has ? "" : !hand ? "Start the system first (Home)" : practiceOnReal
    ? "Trained on practice recordings: this policy has never seen the real camera and sensors." : "The policy moves the hand. You are asked once more before it starts.";
}

async function load(ctx, wantRev) {
  if (loading) return;
  loading = true;
  try {
    const r = await ctx.get("/api/learn?fresh=1");
    if (!rootEl) return;
    ov = r.data;
    rev = wantRev;
    loadedAt = performance.now();
    if (ov && !ov.ok) setHTML($("#lUnavail", rootEl), `<div class="hint err">${esc(ov.msg || "The learning tools did not answer.")}</div>`);
    if (ctx.state) drawLists(ctx.state);
  } catch (e) {
    /* the backend is away: the overlay says so */
  } finally {
    loading = false;
  }
}

// ------------------------------------------------------------------ the job: status line, progress, output
const WAIT = {
  convert: "reading and checking the episodes", train: "starting the trainer", eval: "replaying the set-aside episodes",
  run: "loading the policy",
};

function progress(job, now) {
  const p = job.progress, ph = job.phase;
  if (job.kind === "run") {
    if (ph === "confirm") return { frac: 0, text: "waiting for your answer" };
    if (ph === "starting") return { frac: 0, text: "starting" };
    if (ph === "running" && job.running) {
      const t = Math.max(0, now - job.running.t), T = job.running.seconds || 1;
      return { frac: Math.min(1, t / T), text: job.dry ? "dry run · nothing is sent" : "the policy drives the hand", eta: `${Math.min(t, T).toFixed(1)} / ${T.toFixed(1)} s` };
    }
    return { frac: 0, text: WAIT.run };
  }
  if (job.kind === "train" && ph === "evaluate") return { frac: 1, text: "measuring the error on the set-aside episodes" };
  if (p && p.of) {
    if (job.kind === "train") {
      const left = p.eta_s !== null && p.eta_s !== undefined ? Math.max(0, p.eta_s - (now - p.t)) : null;
      let text = `step ${p.done} of ${p.of}`;
      if (p.loss !== null && p.loss !== undefined) text += ` · loss ${Number(p.loss).toFixed(3)}`;
      if (p.eval_loss !== null && p.eval_loss !== undefined) text += ` · on set-aside episodes ${Number(p.eval_loss).toFixed(4)}`;
      return { frac: p.done / p.of, text: p.done ? text : WAIT.train, eta: left !== null ? `about ${fmtDur(left)} left` : "" };
    }
    return { frac: p.done / p.of, text: `episode ${p.done} of ${p.of}` };
  }
  return { frac: 0, text: WAIT[job.kind] || "" };
}

function drawProgress(job, now) {
  const box = $("#lProg", rootEl);
  const show = !!job && job.active;
  setClass(box, "hide", !show);
  if (!show) return;
  const pr = progress(job, now);
  $(".prog i", box).style.width = (100 * Math.max(0, Math.min(1, pr.frac || 0))).toFixed(1) + "%";
  setText($("#lProgText", rootEl), job.stopping ? "stopping" : pr.text);
  setText($("#lProgEta", rootEl), job.stopping ? "" : pr.eta || "");
}

function drawJob(s) {
  const job = s.learn.job;
  const active = !!job && job.active;
  setClass($("#lOut", rootEl), "hide", !job);
  setText($("#lJobTitle", rootEl), job ? job.title : "");
  const kind = !job ? "" : active ? "busy" : job.state === "done" ? "ok" : job.state === "failed" ? "error" : "";
  const word = !job ? "" : active ? (job.stopping ? "stopping" : "running") : job.state === "done" ? "done" : job.state;
  setHTML($("#lJobPill", rootEl), job ? pill(kind, word) : "");
  setText($("#lJobTime", rootEl), job ? fmtDur((active ? s.time : (job.t1 || s.time)) - job.t0) : "");
  setClass($("#lStop", rootEl), "hide", !active);
  setClass($("#lStop", rootEl), "busy", !!(job && job.stopping));
  setClass($("#lOut", rootEl), "glow-ok", active && job.kind === "run" && job.phase === "running" && !job.dry);
  drawProgress(job, s.time);
  const msg = $("#lMsg", rootEl);
  const ended = !!job && !active && !!job.message;
  setClass(msg, "hide", !ended);
  if (ended) {
    msg.className = "hint mb " + (job.state === "done" ? "ok" : job.state === "failed" ? "err" : "");
    setText(msg, job.state === "failed" && job.error ? job.error : job.message);
  }
  setHTML($("#lTerm", rootEl), job ? termBlock(job.terminal) : "");
}

async function showLog(job, ctx) {
  const el = $("#lLog", rootEl);
  logJob = job ? job.id : 0;
  logReady = false;
  logWait = [];
  lastRow = job ? job.log_from : 0;
  el.innerHTML = "";
  if (!job) return;
  const id = job.id;
  let rows = [];
  try {
    const r = await ctx.get(`/api/logs?name=learn&after=${job.log_from}&limit=4000`);
    rows = r.rows || [];
  } catch (e) { /* the lines that arrive live are shown all the same */ }
  if (!rootEl || logJob !== id) return;
  rows = rows.concat(logWait.filter(x => !rows.length || x.i > rows[rows.length - 1].i));
  logWait = [];
  logReady = true;
  appendLog(el, rows, 4000);
  if (rows.length) lastRow = rows[rows.length - 1].i;
  el.scrollTop = el.scrollHeight;
}

function onLog(all) {
  if (!rootEl || !logJob) return;
  const mine = all.filter(r => r.u === "learn" && r.i > lastRow);
  if (!mine.length) return;
  if (!logReady) { logWait = logWait.concat(mine); return; }
  appendLog($("#lLog", rootEl), mine, 4000);
  lastRow = mine[mine.length - 1].i;
}

// ------------------------------------------------------------------ dialogs
function askConfirm(job, ctx) {
  const c = job.confirm;
  confirmJob = job.id;
  let answered = false;
  const send = yes => {
    if (answered) return;
    answered = true;
    ctx.act("learn_answer", { yes }, { quiet: true });
  };
  const facts = (c.facts || []).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
  const lines = (c.lines || []).map(l => `<li>${esc(l)}</li>`).join("");
  confirmDlg = modal({
    title: c.real ? "The real hand will move" : "The practice hand will move",
    body: `<dl class="kv">${facts}</dl><ul class="clist">${lines}</ul>`,
    buttons: [
      { label: "Cancel", cls: "ghost", onClick: close => { send(false); close(); } },
      { label: "Start — the hand will move", cls: c.real ? "danger" : "primary", id: "lConfirmYes", onClick: close => { send(true); close(); } },
    ],
    onClose: () => { confirmDlg = null; send(false); },       // closed in any other way = no
  });
  confirmDlg.settle = () => { answered = true; };
}

function askSteps(run) {
  return new Promise(resolve => {
    let done = false;
    const suggest = Math.max(run.step + 1000, Math.round(run.step * 1.5 / 1000) * 1000);
    const dlg = modal({
      title: "Train longer",
      body: `<label class="f"><span>Train up to step</span><input type="number" id="lMore" min="${run.step + 1}" step="1000" value="${suggest}"></label>
        <div class="muted small mt">The run is at step ${run.step}.</div>`,
      buttons: [
        { label: "Cancel", cls: "ghost", onClick: close => { done = true; resolve(null); close(); } },
        { label: "Train", cls: "primary", onClick: close => { done = true; resolve(Number($("#lMore", dlg.el).value)); close(); } },
      ],
      onClose: () => { if (!done) resolve(null); },
    });
  });
}

function showPlots(run) {
  const e = run.eval;
  const url = n => `/api/learn/plot?run=${encodeURIComponent(run.name)}&dir=${encodeURIComponent(e.dir)}&name=${encodeURIComponent(n)}`;
  const body = document.createElement("div");
  body.innerHTML = `<div class="row mb"><span class="cap">Episode</span><div class="seg" id="lPlotSeg">${e.plots.map((n, k) =>
    `<button data-k="${k}">${Number(n.replace(/\D/g, ""))}</button>`).join("")}</div></div>
    <div class="plot-view"><img alt="Recorded command and policy command for the 16 joints"></div>`;
  const img = $("img", body);
  const show = k => {
    img.src = url(e.plots[k]);
    for (const b of $$("#lPlotSeg button", body)) b.classList.toggle("on", Number(b.dataset.k) === k);
  };
  $("#lPlotSeg", body).addEventListener("click", ev => { const b = ev.target.closest("button[data-k]"); if (b) show(Number(b.dataset.k)); });
  modal({ title: "Recorded and predicted", sub: esc(`${run.name} · step ${e.step} · mean error ${e.mae_deg.toFixed(2)}°`), body, wide: true,
    buttons: [{ label: "Close", cls: "ghost" }] });
  show(0);
}

const theRun = () => (ov && ov.ok ? ov.runs.find(r => r.name === $("#lRun", rootEl).value) : null);

export default {
  id: "learn", title: "Learn",

  mount(root, ctx) {
    rootEl = root;
    ov = null; rev = -1; logJob = 0; confirmDlg = null;
    root.innerHTML = `<div id="lUnavail"></div><div id="lBody" class="stack">${skeleton()}</div>`;
    $("#lSrc", root).addEventListener("change", e => { ui.src = e.target.value; if (ctx.state) drawLists(ctx.state); });
    $("#lDs", root).addEventListener("change", e => { ui.ds = e.target.value; if (ctx.state) drawLists(ctx.state); });
    $("#lRun", root).addEventListener("change", e => { ui.run = e.target.value; if (ctx.state) drawLists(ctx.state); });
    $("#lPol", root).addEventListener("click", e => {
      const b = e.target.closest("button[data-p]");
      if (!b || b.disabled) return;
      ui.policy = b.dataset.p;
      if (ctx.state) drawLists(ctx.state);
    });
    $("#lSmooth", root).addEventListener("change", () => { if (ctx.state) drawLists(ctx.state); });
    unsubLog = ctx.onLog(onLog);
  },

  unmount() {
    if (unsubLog) unsubLog();
    unsubLog = null;
    rootEl = null;
    confirmDlg = null;
  },

  update(s, ctx) {
    if (!rootEl) return;
    const L = s.learn;
    const off = !L || !L.available;
    setClass($("#lBody", rootEl), "hide", off);
    if (off) {
      setHTML($("#lUnavail", rootEl), `<div class="card"><header><h2>Learn</h2></header><div class="hint warn">${esc(L ? L.missing : "Not available.")}</div></div>`);
      return;
    }
    if (!ov || ov.ok) setHTML($("#lUnavail", rootEl), "");
    const job = L.job;
    ui.busy = !!job && job.active;
    // the lists: when something changed, when the page opens, and now and then while a job writes files
    const age = performance.now() - loadedAt;
    if (L.rev !== rev || (ui.busy && age > 15000) || (ov && !ov.ok && age > 5000)) load(ctx, L.rev);
    if (job && !job.active && job.state === "done" && seenDone !== job.id) {       // show what the job has just made
      seenDone = job.id;
      if (job.kind === "convert" && job.result && job.result.name) ui.ds = job.result.name;
      if (job.kind === "train" && job.run) ui.run = job.run;
    }
    if ((job ? job.id : 0) !== logJob) showLog(job, ctx);
    drawJob(s);
    drawLists(s);
    // the question "may the policy move the hand?"
    if (job && job.active && job.confirm && confirmJob !== job.id) askConfirm(job, ctx);
    if (confirmDlg && !(job && job.active && job.confirm && job.id === confirmJob)) {   // answered in another window, or the job ended
      confirmDlg.settle();
      confirmDlg.close();
    }
  },

  frame(tm, ctx) {
    const s = ctx.state;
    if (!rootEl || !s || !s.learn || !s.learn.job) return;
    const job = s.learn.job;
    if (job.active && job.kind === "run" && job.phase === "running") drawProgress(job, tm.now);
  },

  handlers: {
    async convert(el, ev, ctx) {
      const p = {
        source: $("#lSrc", rootEl).value, task: $("#lTask", rootEl).value.trim(), name: $("#lDsName", rootEl).value.trim(),
        fps: num("#lFps"), video: $("#lVideo", rootEl).checked, tactile: $("#lTac", rootEl).checked,
        trim: $("#lTrim", rootEl).checked, touch_state: $("#lTouch", rootEl).checked, skip_bad: $("#lSkip", rootEl).checked,
      };
      let r = await ctx.act("learn_convert", p, { quiet: true });
      if (!r.ok && r.data && r.data.exists) {
        const ok = await confirmDialog("Replace the data set?", `A data set called <b>${esc(r.data.name)}</b> exists already. Converting again replaces it.`, "Replace", "danger");
        if (!ok) return;
        r = await ctx.act("learn_convert", Object.assign(p, { overwrite: true }), { quiet: true });
      }
      if (!r.ok) toast("error", r.msg || "failed");
    },
    train(el, ev, ctx) {
      return ctx.act("learn_train", {
        dataset: $("#lDs", rootEl).value, policy: ui.policy, steps: num("#lSteps"), batch_size: num("#lBatch"),
        name: $("#lRunName", rootEl).value.trim(), augment: $("#lAug", rootEl).checked,
      });
    },
    evaluate(el, ev, ctx) { const r = theRun(); return r ? ctx.act("learn_eval", { run: r.name }) : null; },
    resume(el, ev, ctx) { const r = theRun(); return r ? ctx.act("learn_resume", { run: r.name }) : null; },
    async longer(el, ev, ctx) {
      const r = theRun();
      if (!r) return;
      const steps = await askSteps(r);
      if (steps) await ctx.act("learn_resume", { run: r.name, steps });
    },
    plots() { const r = theRun(); if (r && r.eval && r.eval.plots.length) showPlots(r); },
    async delRun(el, ev, ctx) {
      const r = theRun();
      if (!r) return;
      const ok = await confirmDialog("Delete this run?", `<b>${esc(r.name)}</b> with its checkpoints, logs and reports (${esc(r.size || "?")}) is removed from the disk. This cannot be undone.`, "Delete", "danger");
      if (ok) await ctx.act("learn_delete", { what: "run", name: r.name }, { say: true });
    },
    async delDs(el, ev, ctx) {
      const name = $("#lDs", rootEl).value;
      const d = ov && ov.ok ? ov.datasets.find(x => x.name === name) : null;
      if (!d) return;
      const used = ov.runs.filter(r => r.dataset === name).length;
      const ok = await confirmDialog("Delete this data set?", `<b>${esc(name)}</b> (${esc(d.size || "?")}) is removed from the disk. Your recorded episodes stay.${used ? ` ${plural(used, "run")} trained on it can then no longer be evaluated or continued.` : ""}`, "Delete", "danger");
      if (ok) await ctx.act("learn_delete", { what: "dataset", name }, { say: true });
    },
    dry(el, ev, ctx) { return startRun(ctx, true); },
    go(el, ev, ctx) { return startRun(ctx, false); },
    stop(el, ev, ctx) { return ctx.act("learn_stop", {}); },
  },
};

function startRun(ctx, dry) {
  const r = theRun();
  if (!r) return null;
  return ctx.act("learn_run", {
    run: r.name, dry, seconds: num("#lSec"), speed: num("#lSpeed"), goto_start: $("#lGoto", rootEl).checked,
    keep_zero: $("#lKeep", rootEl).checked, smooth: r.policy === "act" && $("#lSmooth", rootEl).checked,
    replan: r.policy === "act" && $("#lSmooth", rootEl).checked ? null : num("#lReplan"),
    task: r.policy === "smolvla" ? $("#lRunTask", rootEl).value.trim() : "",
  });
}

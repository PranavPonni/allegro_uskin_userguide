// Building blocks shared by several pages.
import { $, apiAttr, closeModal, dot, esc, icon, modal, setHTML, termBlock, toast, FINGERS } from "./ui.js";

export function unitKind(u) {
  if (!u) return "";
  if (u.state === "failed") return "err";
  if (u.state === "starting" || u.state === "stopping") return "busy";
  if (u.state === "running") return u.ready ? "ok" : "busy";
  return "";
}
export const unitActive = u => !!u && ["starting", "running", "stopping"].includes(u.state);

/** one program: status dot, name, health text, Start/Stop and Log buttons */
export function unitRow(u, opts = {}) {
  if (!u) return "";
  const active = unitActive(u);
  const startAttr = opts.startAttr || apiAttr("unit_start", { name: u.name }, opts.confirm ? { confirm: opts.confirm, title: opts.confirmTitle || "Start " + u.title + "?" } : {});
  const text = u.state === "failed" ? (u.last_error || "stopped unexpectedly") :
    active ? (u.health || u.state) : (opts.external ? "running outside the GUI" : (u.state === "exited" ? "ended" : "not running"));
  let btn = "";
  if (!opts.noButtons) {
    if (active) btn = `<button class="btn sm" ${apiAttr("unit_stop", { name: u.name })}>Stop</button>`;
    else if (!opts.external) btn = `<button class="btn sm ok" ${startAttr}>Start</button>`;
  }
  const hint = active && !u.ready && u.hint ? `<div class="hintline" title="${esc(u.hint)}">${esc(u.hint)}</div>` : "";
  return `<div class="unit" data-unit="${esc(u.name)}">
    ${dot(opts.external ? "ok" : unitKind(u), active)}
    <div><div class="t">${esc(opts.title || u.title)}</div><div class="h ${u.state === "failed" ? "c-err" : ""}" title="${esc(text)}">${esc(text)}</div>${hint}</div>
    <div class="acts">${btn}<button class="btn sm ghost" data-log="${esc(u.name)}" title="Show the output of this program">Log</button></div>
  </div>`;
}

export function checkRow(c) {
  const kind = c.ok ? "ok" : (c.level === "error" ? "error" : c.level === "info" ? "info" : "warn");
  return `<div class="check ${kind}">${icon(c.ok ? "check" : kind === "error" ? "x" : kind === "info" ? "info" : "warn")}<span>${esc(c.text)}</span></div>`;
}

export const kbd = k => `<kbd>${esc(k)}</kbd>`;

/** enabled fingers of the current configuration */
export const enabledFingers = s => FINGERS.filter(f => s.sensors[f] && s.sensors[f].enable);

/** wait until fn(state) is true (checked on every state update), or the timeout */
export function waitState(ctx, fn, timeoutMs = 60000) {
  return new Promise(resolve => {
    const t0 = performance.now();
    const tick = () => {
      let ok = false;
      try { ok = fn(ctx.state); } catch (e) { ok = false; }
      if (ok) return resolve(true);
      if (performance.now() - t0 > timeoutMs) return resolve(false);
      setTimeout(tick, 150);
    };
    tick();
  });
}

// ------------------------------------------------------------------ CAN dialog
/**
 * Bring the sensor CAN interfaces up (or down). Shows the exact commands first.
 * Needs root: tries password-less sudo, then asks for the password (or the system dialog).
 * Resolves to true when the interfaces are in the wanted state afterwards, false when it
 * failed or was cancelled - so a caller can go on with the next step.
 */
export async function canDialog(ctx, action = "up", extra = {}) {
  const pre = await ctx.act("can_preview", Object.assign({ action }, extra));
  if (!pre.ok) return false;
  const d = pre.data || {};
  const params = Object.assign({}, extra);
  const run = async (p) => {
    const before = (ctx.state.can_job || {}).t;
    const r = await ctx.act(action === "up" ? "can_up" : "can_down", Object.assign({}, params, p), { quiet: true });
    if (!r.ok) return { ok: false, msg: r.msg, direct: true };
    await waitState(ctx, s => s.can_job && s.can_job.t !== before && !s.can_job.running, 200000);
    const j = ctx.state.can_job || {};
    return { ok: !!j.ok, msg: j.message || "", need: !!j.need_password };   // the result itself is announced by the backend
  };
  if (!d.lines || !d.lines.length) {
    toast("ok", action === "up" ? "Nothing to do - the CAN interfaces are already up at the right bit rate." : "Nothing to do - they are already down.");
    return true;
  }
  if (ctx.sim || d.sudo_ok) {
    const r = await run({});
    if (!r.ok && r.direct) toast("error", r.msg);
    return !!r.ok;
  }
  let finish = null, done = false;
  const result = new Promise(resolve => { finish = resolve; });
  const body = document.createElement("div");
  body.innerHTML = `
    <p class="muted">This needs administrator rights. The commands are the ones of the lab manual:</p>
    ${termBlock(d.lines, "Commands that will run", true)}
    ${d.skipped && d.skipped.length ? `<p class="small dim mt">Already fine: ${esc(d.skipped.join(", "))}</p>` : ""}
    <label class="f mt"><span>Your Linux password (for sudo)</span>
      <input type="password" id="canPw" autocomplete="off" spellcheck="false" placeholder="password"></label>
    <p class="tiny dim" style="margin-top:6px">It goes only to <code>sudo</code> on this PC and is not stored.</p>
    <div id="canMsg" class="hint err hide mt"></div>`;
  const pw = $("#canPw", body), msg = $("#canMsg", body);
  const fail = t => { msg.textContent = t; msg.classList.remove("hide"); };
  const go = async (close, btn, p) => {
    msg.classList.add("hide");
    btn.classList.add("busy");
    const r = await run(p);
    btn.classList.remove("busy");
    pw.value = "";
    if (r.ok) { done = true; finish(true); close(); return; }
    fail(r.msg || "It did not work.");
    pw.focus();
  };
  const buttons = [{ label: "Cancel", cls: "ghost" }];
  if (d.pkexec) buttons.push({ label: "Use the system password window", cls: "", onClick: (close, btn) => go(close, btn, { method: "pkexec" }) });
  buttons.push({
    label: action === "up" ? "Bring CAN up" : "Take CAN down", cls: "primary", id: "canGo",
    onClick: (close, btn) => { if (!pw.value) { fail("Type the password first (or use the system password window)."); pw.focus(); return; } go(close, btn, { password: pw.value, method: "sudo" }); },
  });
  const m = modal({
    title: action === "up" ? "Bring the CAN bus up" : "Take the CAN bus down", body, buttons,
    onClose: () => { if (!done) finish(false); },
  });
  pw.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); $("#canGo", m.el).click(); } });
  setTimeout(() => pw.focus(), 60);
  return result;
}

// ------------------------------------------------------------------ folder chooser
/**
 * Choose the folder the episodes are saved in. Lists folders through the back end (which checks
 * every path), can create a new one, and stores the choice. Resolves to true when a folder was chosen.
 */
export function folderDialog(ctx) {
  return new Promise(resolve => {
    let cur = null, done = false, m = null;
    const body = document.createElement("div");
    body.innerHTML = `
      <div class="crumbs" id="fdCrumbs"></div>
      <div class="row mt" id="fdShort"></div>
      <div class="fdir list mt" id="fdList"></div>
      <div class="pathrow mt"><input type="text" id="fdNew" class="mono" spellcheck="false" autocomplete="off" maxlength="64" placeholder="new folder" aria-label="Name of a new folder">
        <button class="btn" id="fdMk">${icon("plus")}Create</button></div>
      <div class="ep-note" id="fdMsg"></div>`;
    const el = id => $("#" + id, body);
    const crumbs = d => {
      // the path as buttons; in practice mode it starts at the practice folder, otherwise "~" stands for the home folder
      let base = "", first = "/", rest = d.path;
      const home = /^\/home\/[^/]+/.exec(d.path);
      if (d.root && (d.path === d.root || d.path.startsWith(d.root + "/"))) { base = d.root; first = "practice"; rest = d.path.slice(d.root.length); }
      else if (home) { base = home[0]; first = "~"; rest = d.path.slice(base.length); }
      let acc = base, html = `<button data-p="${esc(base || "/")}">${esc(first)}</button>`;
      for (const part of rest.split("/").filter(Boolean)) {
        acc += "/" + part;
        html += `<i>/</i><button data-p="${esc(acc)}">${esc(part)}</button>`;
      }
      return html;
    };
    const draw = () => {
      const d = cur;
      setHTML(el("fdCrumbs"), crumbs(d));
      setHTML(el("fdShort"), d.shortcuts.filter(x => x.path !== d.path).map(x => `<button class="btn sm" data-p="${esc(x.path)}">${esc(x.label)}</button>`).join(""));
      const up = d.parent ? `<button class="it" data-p="${esc(d.parent)}">${icon("up")}<span>..</span></button>` : "";
      const rows = d.dirs.map(x => `<button class="it" data-p="${esc(d.path.replace(/\/$/, "") + "/" + x.name)}">${icon("folder")}<span>${esc(x.name)}</span>` +
        `${x.episodes ? `<span class="c">${x.episodes} ep</span>` : ""}</button>`).join("");
      setHTML(el("fdList"), up + rows + (d.more ? `<div class="it dim">more folders are not shown</div>` : "") || `<div class="empty">Empty</div>`);
      el("fdList").scrollTop = 0;
      const msg = el("fdMsg");
      msg.className = "ep-note" + (d.error ? " c-warn" : "");
      msg.textContent = d.error || (d.episodes ? d.episodes + " episodes here. New ones are numbered after them." : "");
      el("fdMk").disabled = !d.writable;
      el("fdNew").disabled = !d.writable;
      if (m) $("#fdUse", m.el).disabled = !!d.error;
    };
    const load = async path => {
      const r = await ctx.act("fs_list", { path: path || "" });
      if (!r.ok || !r.data) return;
      cur = r.data;
      draw();
    };
    const create = async () => {
      const name = el("fdNew").value.trim();
      if (!name || !cur) { el("fdNew").focus(); return; }
      const r = await ctx.act("fs_mkdir", { path: cur.path, name });
      if (!r.ok) return;
      el("fdNew").value = "";
      await load(r.data.path);
    };
    body.addEventListener("click", e => {
      const b = e.target.closest("[data-p]");
      if (b) { load(b.dataset.p); return; }
      if (e.target.closest("#fdMk")) create();
    });
    el("fdNew").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); create(); } });
    m = modal({
      title: "Save episodes to", body,
      buttons: [
        { label: "Cancel", cls: "ghost" },
        { label: "Save here", cls: "primary", id: "fdUse", onClick: async (close, btn) => {
          if (!cur || cur.error) return;
          btn.classList.add("busy");
          const r = await ctx.act("rec_folder", { path: cur.path }, { say: true });
          btn.classList.remove("busy");
          if (r.ok) { done = true; resolve(true); close(); }
        } },
      ],
      onClose: () => { if (!done) resolve(false); },
    });
    $("#fdUse", m.el).disabled = true;
    load("");
  });
}

/** confirmation text used wherever the real hand controller is started */
export const HAND_START_CONFIRM = "This connects to the REAL hand. The motors stay OFF until you press a pose button, " +
  "but keep fingers and objects clear of the hand, and make sure its power supply is on.";

export function simOnly(ctx, html) { return ctx.sim ? html : ""; }
export { closeModal };

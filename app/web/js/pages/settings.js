// Settings: what the GUI passes to the programs it starts.
// config/system.yaml is the hand-written description of the lab set-up and is never
// rewritten; what is changed here is stored as an override next to it.
import { $, $$, apiAttr, esc, fingerTag, icon, setHTML, setText, tildePath, toast, FINGERS } from "../ui.js";
import { unitActive } from "../widgets.js";

let rootEl = null;
const QUIT = "Motors off, every program stopped, the GUI ends. You can then close this tab.";
const dirty = {};            // section -> the user has unsaved edits in that card

function field(el) {
  if (el.type === "checkbox") return el.checked;
  if (el.type === "number") return el.value === "" ? null : Number(el.value);
  return el.value;
}
function put(el, v) {
  if (el.type === "checkbox") el.checked = !!v;
  else el.value = v === null || v === undefined ? "" : String(v);
}
/** value of a dotted name ("sensors.thumb.port") inside one configuration section */
function dig(obj, path) {
  let o = obj;
  for (const k of path.split(".")) { if (o === null || o === undefined) return undefined; o = o[k]; }
  return o;
}
function same(a, b) {
  const ea = a === null || a === undefined || a === "", eb = b === null || b === undefined || b === "";
  if (ea || eb) return ea && eb;
  if (typeof a === "number" || typeof b === "number") return Number(a) === Number(b);
  return a === b;
}

/** the form controls of one section (a section may sit inside the card of another one) */
function fields(section) {
  return $$(`[data-sect="${section}"] [name]`, rootEl).filter(el => el.closest("[data-sect]").dataset.sect === section);
}

/** everything that differs from the running configuration, as a patch for settings_update */
function patchOf(section, cfg) {
  const patch = {};
  for (const el of fields(section)) {
    const v = field(el), old = dig(cfg[section], el.name);
    if (v === null || same(v, old)) continue;
    const parts = el.name.split(".");
    let o = patch;
    for (let i = 0; i < parts.length - 1; i++) o = o[parts[i]] = o[parts[i]] || {};
    o[parts[parts.length - 1]] = v;
  }
  return patch;
}

function sync(section, s) {
  if (dirty[section === "jog" ? "recorder" : section]) return;
  for (const el of fields(section)) {
    if (document.activeElement === el) continue;
    const v = dig(s.config[section], el.name);
    const cur = field(el);
    if (!same(cur, v)) put(el, v);
  }
}

function flat(obj, prefix = "") {
  let out = [];
  for (const [k, v] of Object.entries(obj || {})) {
    if (v && typeof v === "object" && !Array.isArray(v)) out = out.concat(flat(v, prefix + k + "."));
    else out.push([prefix + k, v]);
  }
  return out;
}

const sw = (name, label, title = "") => `<label class="switch cap" title="${esc(title)}"><input type="checkbox" name="${name}"><i></i>${label}</label>`;
const foot = (section) => `<div class="row mt"><span class="small c-warn hide" data-lock="${section}"></span><span class="spacer"></span>
  <button class="btn sm ghost hide" data-do="revert" data-section="${section}">Undo</button>
  <button class="btn sm primary" data-do="save" data-section="${section}" disabled>Save</button></div>`;

/** enable Save only when something really differs; show why a card is locked */
function buttons(s) {
  if (!rootEl || !s) return;
  const locks = {
    hand: unitActive(s.units.hand) ? "Stop the hand controller to change these." : "",
    tactile: FINGERS.some(f => unitActive(s.units["tactile_" + f])) ? "Stop the tactile publishers to change these." : "",
    manus: unitActive(s.units.manus_pub) || unitActive(s.units.teleop) ? "Stop the glove publisher and the teleoperation to change these." : "",
    recorder: "",
  };
  for (const sect of ["hand", "tactile", "manus", "recorder"]) {
    let n = Object.keys(patchOf(sect, s.config)).length;
    if (sect === "recorder") n += Object.keys(patchOf("jog", s.config)).length;
    if (!n) dirty[sect] = false;
    const save = $(`[data-do="save"][data-section="${sect}"]`, rootEl), rev = $(`[data-do="revert"][data-section="${sect}"]`, rootEl);
    save.disabled = !n || !!locks[sect];
    rev.classList.toggle("hide", !n);
    const lock = $(`[data-lock="${sect}"]`, rootEl);
    if (lock) { setText(lock, locks[sect]); lock.classList.toggle("hide", !locks[sect]); }
  }
}

/** which font of a list the browser really has: a text is measured with and without it */
function fontInUse(names) {
  const c = document.createElement("canvas").getContext("2d");
  const probe = "mmmmmmmmmmlliWW@#0123";
  const w = f => { c.font = "72px " + f; return c.measureText(probe).width; };
  const mono = w("monospace"), serif = w("serif");
  return names.find(n => w(`"${n}", monospace`) !== mono || w(`"${n}", serif`) !== serif) || null;
}
async function fontNote(ctx) {
  let d = null;
  try { d = (await ctx.get("/api/fonts")).data; } catch (e) { /* the note is not vital */ }
  try { await document.fonts.ready; } catch (e) { /* ignore */ }
  if (!rootEl || !d) return;
  const local = ["NHG Text Local", "NHG Display Local"];
  const used = fontInUse(local.concat(d.installed, d.candidates, d.stand_ins));
  const real = !!used && (local.includes(used) || /neue\s*haas/i.test(used));
  setHTML($("#sFont", rootEl), real
    ? `<div class="check ok">${icon("check")}<span><b>Neue Haas Grotesk</b>${local.includes(used) ? ` · ${d.files.length} file(s) in <code>app/web/fonts/</code>` : ` · installed as “${esc(used)}”`}</span></div>`
    : `<div class="check ok">${icon("check")}<span><b>${esc(used || "System sans-serif")}</b>${used === d.bundled ? " · bundled, open licence" : ""} · numbers in <b>${esc(d.bundled_mono)}</b></span></div>
       <div class="check info" title="Neue Haas Grotesk is a commercial typeface and cannot be shipped with this folder.">${icon("info")}<span>Own Neue Haas Grotesk? Copy its font files into <code>${esc(tildePath(d.folder))}</code> and reload.</span></div>`);
}

export default {
  id: "settings", title: "Settings",

  mount(root, ctx) {
    rootEl = root;
    for (const k of Object.keys(dirty)) delete dirty[k];
    root.innerHTML = `
      <div class="grid g2" style="align-items:start">
        <div class="stack">
          <div class="card" data-sect="hand"><header><h2>Hand</h2></header>
            <div class="grid g2">
              <label class="f" title="roslaunch argument HAND:= · the lab's hand is a left hand"><span>Hand</span><select name="side"><option value="left">left</option><option value="right">right</option></select></label>
              <label class="f" title="roslaunch argument CONTROLLER:="><span>Controller</span><select name="controller"><option value="grasp">grasp — all pose buttons (the normal choice)</option><option value="pd">pd — position control; only Home, Save, PD hold, Motors OFF</option><option value="velsat">velsat — like pd, with a velocity limit</option><option value="torque">torque — torque commands only; here only Motors OFF works</option></select></label>
              ${sw("rviz", "Open RViz too", "VISUALIZE:=true. The GUI has its own 3-D view, so this is optional.")}
            </div>
            <div id="sHandNote"></div>
            ${foot("hand")}</div>

          <div class="card" data-sect="tactile"><header><h2>Fingertip sensors</h2>${ctx.sim ? `<span class="pill sim" title="These are the values of the real system. Practice mode has its own ports, interfaces (sim0 … sim3) and sensor files.">real values</span>` : ""}</header>
            <div style="overflow:auto"><table class="t"><thead><tr><th>Finger</th><th>Use</th><th>CAN interface</th><th>TCP port</th><th>Sensor file</th></tr></thead><tbody>
              ${FINGERS.map(f => `<tr><td>${fingerTag(f)}</td><td><label class="switch"><input type="checkbox" name="sensors.${f}.enable"><i></i></label></td>
                <td><input type="text" class="mono" name="sensors.${f}.channel" style="width:84px" spellcheck="false"></td>
                <td><input type="number" name="sensors.${f}.port" min="1024" max="49151" style="width:96px"></td>
                <td><input type="text" class="mono" name="sensors.${f}.config" spellcheck="false" style="min-width:210px"></td></tr>`).join("")}
            </tbody></table></div>
            <div class="grid g2 mt">
              <label class="f"><span>Server address (--ip)</span><input type="text" class="mono" name="ip" spellcheck="false"></label>
              <label class="f"><span>Address mode</span><select name="ip_mode"><option value="auto">auto — use it only if this PC has it</option><option value="config">config — always use it</option><option value="localhost">localhost — always 127.0.0.1</option></select></label>
              <label class="f"><span>Pause between publishers (s)</span><input type="number" name="launch_stagger_sec" min="0" max="20" step="0.5"></label>
              <label class="f"><span>Model / taxels</span><div class="row nowrap"><input type="text" class="mono" name="expected_model" spellcheck="false" style="width:110px"><input type="number" name="expected_taxels" min="1" max="200" style="width:90px"></div></label>
            </div>
            <div class="ep-note" id="sIpNote"></div>
            ${foot("tactile")}</div>
        </div>

        <div class="stack">
          <div class="card" data-sect="manus"><header><h2>Manus glove</h2></header>
            <div class="grid g2">
              <label class="f" title="The teleop scripts have /manus_glove_0 and Left written inside. These two values only set what the GUI shows and records."><span>Glove topic</span><select name="topic">${[0, 1, 2, 3].map(i => `<option value="/manus_glove_${i}">/manus_glove_${i}</option>`).join("")}</select></label>
              <label class="f"><span>Glove side</span><select name="side_filter"><option value="Left">Left</option><option value="Right">Right</option><option value="">any side</option></select></label>
              <label class="f"><span>MANUS Core</span><select name="connection_mode"><option value="integrated">integrated — USB dongle on this PC</option><option value="local">local — MANUS Core on this PC</option><option value="remote">remote — MANUS Core on another PC</option></select></label>
              <label class="f"><span>Remote address</span><input type="text" class="mono" name="host_ip" spellcheck="false" placeholder="not used"></label>
              <label class="f"><span>Discovery time (s)</span><input type="number" name="host_discovery_seconds" min="1" max="60"></label>
              ${sw("auto_pair", "Pair automatically", "manus_data_publisher pairs an unpaired glove with the dongle by itself.")}
              <label class="f"><span>Default teleop script</span><select name="teleop_script" id="sScript"></select></label>
              <label class="f"><span>Arguments</span><input type="text" class="mono" name="teleop_args" spellcheck="false" placeholder="none"></label>
            </div>
            ${foot("manus")}</div>

          <div class="card" data-sect="recorder"><header><h2>Recorder and sliders</h2></header>
            <div class="grid g2">
              <label class="f"><span>Camera (/dev/videoN)</span><input type="number" name="camera_device" min="0" max="63"></label>
              <label class="f"><span>Camera 2 (/dev/videoN)</span><input type="number" name="camera2_device" min="0" max="63"></label>
              <label class="f"><span>Video fps</span><input type="number" name="video_fps" min="1" max="60"></label>
              ${sw("global_hotkeys", "S / Y / N work in every window", "As in the terminal collector: the keys are heard even when another window is in front - also while you type there. Off = only while the Home page is in front.")}
            </div>
            <div data-sect="jog" class="grid g2 mt"><label class="f"><span>Slider speed limit (rad/s)</span><input type="number" name="max_speed" min="0.05" max="3" step="0.05"></label></div>
            <div class="row mt"><span class="spacer"></span><button class="btn sm ghost hide" data-do="revert" data-section="recorder">Undo</button>
              <button class="btn sm primary" data-do="save" data-section="recorder" disabled>Save</button></div></div>

          <div class="card"><header><h2>Files</h2></header>
            <div id="sFiles"></div>
            <div class="row mt"><button class="btn sm" ${apiAttr("settings_reload", {}, { say: true })} title="After you edited config/system.yaml by hand">Reload system.yaml</button>
              <button class="btn sm ghost" id="sReset" ${apiAttr("settings_reset", {}, { confirm: "Everything that was changed on this page is dropped. The values of config/system.yaml apply again.", title: "Drop all changes made in the GUI?", say: true })}>Drop my changes</button></div></div>

          <div class="card"><header><h2>Typeface</h2></header><div id="sFont"><div class="skeleton"></div></div></div>
          <div class="card"><header><h2>Session</h2><span class="spacer"></span><span class="cap num" id="sVer"></span></header>
            <button class="btn danger" id="sQuit" ${apiAttr("shutdown", {}, { confirm: QUIT, title: "Quit the GUI?", danger: true })} title="Closing the tab stops nothing. Quit switches the motors off, stops every program and ends the GUI, the same as Ctrl+C in the terminal of start_gui.sh.">Quit the GUI</button></div>
        </div>
      </div>`;
    const mark = e => {
      const box = e.target.closest("[data-sect]");
      if (!box || !e.target.name) return;
      const sect = box.dataset.sect === "jog" ? "recorder" : box.dataset.sect;
      dirty[sect] = true;
      buttons(ctx.state);
    };
    root.addEventListener("input", mark);
    root.addEventListener("change", mark);
    fontNote(ctx);
  },

  unmount() { rootEl = null; },

  update(s) {
    if (!rootEl) return;
    const lj = s.learn && s.learn.job && s.learn.job.active ? s.learn.job : null;      // a job of the Learn page ends with the GUI
    $("#sQuit", rootEl).dataset.confirm = QUIT + (!lj ? "" : lj.kind === "train"
      ? " The training stops too. Continue on the Learn page picks it up again." : ` ${lj.title} stops too.`);
    const scr = $("#sScript", rootEl);
    setHTML(scr, s.teleop_scripts.map(x => `<option value="${esc(x)}">${esc(x)}</option>`).join(""));
    for (const sect of ["hand", "tactile", "manus", "recorder", "jog"]) sync(sect, s);
    buttons(s);
    const ws = s.system ? s.system.workspaces : null;
    setHTML($("#sHandNote", rootEl), ws && !ws.launch_has_joint_args ? `<div class="hint warn mt">The ring-finger offsets in <code>config/system.yaml</code> have no effect: the launch file does not pass them on. <a href="#/guide/08_KNOWN_ISSUES.md">Known issues</a></div>` : "");
    setHTML($("#sIpNote", rootEl), `Now: <code>--ip ${esc(s.tactile_ip.ip)}</code> · ${esc(s.tactile_ip.reason)}`);
    const ch = flat(s.config_files.changed);
    setHTML($("#sFiles", rootEl), `<dl class="kv"><dt title="Never changed by the GUI">Lab set-up</dt><dd><code>${esc(tildePath(s.config_files.system))}</code></dd>
        <dt title="${s.sim ? "Practice mode keeps its own file, so practising never changes the real settings" : "Delete this file to return to system.yaml"}">Changes made here</dt><dd><code>${esc(tildePath(s.config_files.overrides))}</code></dd></dl>
      ${s.config_error ? `<div class="hint err mt">${esc(s.config_error)}</div>` : ""}
      ${ch.length ? `<h3 class="mt">Differs from system.yaml</h3><div class="mono small" style="margin-top:6px;max-height:150px;overflow:auto">${ch.map(([k, v]) => `${esc(k)} = <b>${esc(JSON.stringify(v))}</b>`).join("<br>")}</div>` : ""}`);
    $("#sReset", rootEl).disabled = !ch.length;
    setText($("#sVer", rootEl), `v${s.version} · up ${Math.floor(s.uptime / 60)} min`);
  },

  handlers: {
    async save(el, ev, ctx) {
      const sect = el.dataset.section;
      const patch = {};
      const p = patchOf(sect, ctx.state.config);
      if (Object.keys(p).length) patch[sect] = p;
      if (sect === "recorder") { const j = patchOf("jog", ctx.state.config); if (Object.keys(j).length) patch.jog = j; }
      if (!Object.keys(patch).length) return;
      el.classList.add("busy");
      const r = await ctx.act("settings_update", { patch }, { say: true });
      el.classList.remove("busy");
      if (r.ok) dirty[sect] = false;
    },
    revert(el, ev, ctx) {
      const sect = el.dataset.section;
      dirty[sect] = false;
      sync(sect, ctx.state);
      if (sect === "recorder") sync("jog", ctx.state);
      buttons(ctx.state);
      toast("info", "Your edits in this card were undone.", 1800);
    },
  },
};

// Live 3-D view of the Allegro hand, drawn from the very URDF and STL files the
// controller uses (ros_ws/src/allegro_hand_packages/allegro_hand_description).
// One shared WebGL canvas is moved between the pages that show the hand.
import { M, compile, parseSTL } from "./gl.js";
import { FINGERS, FINGER_COLOR } from "./ui.js";

const VS = `
attribute vec3 aPos; attribute vec3 aNor;
uniform mat4 uProj, uView, uModel;
varying vec3 vN; varying vec3 vP;
void main() {
  vec4 vp = uView * (uModel * vec4(aPos, 1.0));
  vP = vp.xyz;
  vN = (uView * (uModel * vec4(aNor, 0.0))).xyz;
  gl_Position = uProj * vp;
}`;
const FS = `
precision mediump float;
varying vec3 vN; varying vec3 vP;
uniform vec3 uColor; uniform vec3 uEmis; uniform vec3 uRim; uniform float uGhost; uniform float uAlpha;
void main() {
  vec3 n = normalize(vN);
  vec3 v = normalize(-vP);
  if (dot(n, v) < 0.0) n = -n;
  float fres = pow(1.0 - max(dot(n, v), 0.0), 3.0);
  if (uGhost > 0.5) {
    float a = (0.05 + 0.95 * fres) * uAlpha;
    gl_FragColor = vec4(uColor * a, a);
    return;
  }
  // a dark body under a cool key light, with a cyan rim: reads as a projection, yet every link stays solid
  vec3 l1 = normalize(vec3(0.35, 0.62, 0.70));
  vec3 l2 = normalize(vec3(-0.65, 0.10, 0.40));
  float d1 = max(dot(n, l1), 0.0);
  float d2 = max(dot(n, l2), 0.0);
  float sp = pow(max(dot(n, normalize(l1 + v)), 0.0), 36.0);
  vec3 amb = mix(vec3(0.20, 0.25, 0.30), vec3(0.50, 0.58, 0.66), 0.5 + 0.5 * n.y);
  vec3 c = uColor * (amb + d1 * vec3(0.86, 0.95, 1.0) * 0.95 + d2 * vec3(0.35, 0.55, 0.7) * 0.5)
         + sp * vec3(0.30, 0.50, 0.60) + fres * uRim + uEmis * (0.55 + 0.45 * fres + 0.3 * d1);
  gl_FragColor = vec4(c, 1.0);
}`;
const VS_LINE = `
attribute vec3 aPos;
uniform mat4 uProj, uView;
varying float vD;
void main() { vD = length(aPos.xy); gl_Position = uProj * (uView * vec4(aPos, 1.0)); }`;
const FS_LINE = `
precision mediump float;
varying float vD; uniform vec3 uColor; uniform float uR; uniform float uA;
void main() { float a = (1.0 - smoothstep(uR * 0.25, uR, vD)) * uA; gl_FragColor = vec4(uColor * a, a); }`;

const TIP_FINGER = { "link_3.0_tip": "index", "link_7.0_tip": "middle", "link_11.0_tip": "ring", "link_15.0_tip": "thumb" };
const hex = h => [parseInt(h.slice(1, 3), 16) / 255, parseInt(h.slice(3, 5), 16) / 255, parseInt(h.slice(5, 7), 16) / 255];
const FCOL = Object.fromEntries(FINGERS.map(f => [f, hex(FINGER_COLOR[f])]));
const VIEWS = {
  iso: { az: -0.62, el: 0.30, dist: 0.52 },
  palm: { az: 0, el: 0.08, dist: 0.50 },
  back: { az: Math.PI, el: 0.08, dist: 0.50 },
  side: { az: -Math.PI / 2, el: 0.06, dist: 0.50 },
  top: { az: -0.3, el: 1.38, dist: 0.50 },
};

class HandView {
  constructor() {
    this.canvas = document.createElement("canvas");
    this.labels = document.createElement("div");
    this.labels.style.cssText = "position:absolute;inset:0;pointer-events:none;overflow:hidden";
    this.gl = null;
    this.model = null;
    this.loading = null;
    this.error = null;
    this.q = new Float32Array(16);        // shown pose (smoothed)
    this.qTarget = new Float32Array(16);
    this.ghost = null;                    // commanded pose or null
    this.ghostOn = true;
    this.tip = { thumb: 0, index: 0, middle: 0, ring: 0 };
    this.cam = Object.assign({ target: [0.012, 0, 0.028] }, VIEWS.iso);
    this.dirty = true;
    this.container = null;
    this.raf = 0;
    this.showLabels = false;              // names on top of the picture are off: the colour key under the view names the fingers
    this.live = false;                    // false -> the hand is drawn dimmed (no data)
    this._drag = null;
    this._bind();
  }

  // ---------------------------------------------------------------- lifecycle
  attach(container) {
    if (this.container === container) return this;
    this.detach();
    this.container = container;
    container.prepend(this.labels);
    container.prepend(this.canvas);
    this._ro = new ResizeObserver(() => { this.dirty = true; });
    this._ro.observe(container);
    this.dirty = true;
    if (!this.raf) this.raf = requestAnimationFrame(() => this._frame());
    this._ensure();
    return this;
  }
  detach() {
    if (this._ro) { this._ro.disconnect(); this._ro = null; }
    if (this.raf) { cancelAnimationFrame(this.raf); this.raf = 0; }
    this.canvas.remove();
    this.labels.remove();
    this.container = null;
  }
  async _ensure(side) {
    if (this.error && !side) return;
    if (this.model && (!side || this.model.side === side)) return;
    if (this.loading) return this.loading;
    this.loading = this._load().catch(e => { this.error = e.message || String(e); console.error(e); }).then(() => { this.loading = null; this.dirty = true; });
    return this.loading;
  }
  /** called with the configured hand side; reloads the model when it changed */
  setSide(side) {
    if (this.model && this.model.side !== side && !this.loading) { this.error = null; this._ensure(side); }
  }

  _initGL() {
    if (this.gl) return;
    const opts = { antialias: true, alpha: true, premultipliedAlpha: true, powerPreference: "high-performance" };
    const gl = this.canvas.getContext("webgl2", opts) || this.canvas.getContext("webgl", opts);
    if (!gl) throw new Error("WebGL is not available in this browser");
    this.gl = gl;
    this.prog = compile(gl, VS, FS);
    this.line = compile(gl, VS_LINE, FS_LINE);
    // floor: a faint grid, and on top of it rings with tick marks around the base of the hand
    const R = 0.30, step = 0.02, z = -0.0975, v = [];
    for (let x = -R; x <= R + 1e-9; x += step) { v.push(x, -R, z, x, R, z, -R, x, z, R, x, z); }
    const nGrid = v.length / 3;
    const arc = (r, a0, a1, seg) => {
      for (let i = 0; i < seg; i++) {
        const a = a0 + (a1 - a0) * i / seg, b = a0 + (a1 - a0) * (i + 1) / seg;
        v.push(r * Math.cos(a), r * Math.sin(a), z, r * Math.cos(b), r * Math.sin(b), z);
      }
    };
    arc(0.075, 0, Math.PI * 2, 72);
    arc(0.135, 0, Math.PI * 2, 96);
    for (let k = 0; k < 4; k++) arc(0.150, k * Math.PI / 2 + 0.25, (k + 1) * Math.PI / 2 - 0.25, 24);
    for (let k = 0; k < 72; k++) {
      const a = k * Math.PI / 36, r0 = 0.135, r1 = k % 6 === 0 ? 0.124 : 0.130;
      v.push(r0 * Math.cos(a), r0 * Math.sin(a), z, r1 * Math.cos(a), r1 * Math.sin(a), z);
    }
    this.grid = { buf: gl.createBuffer(), n: nGrid, rings: v.length / 3 - nGrid, r: R };
    gl.bindBuffer(gl.ARRAY_BUFFER, this.grid.buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(v), gl.STATIC_DRAW);
    this.canvas.addEventListener("webglcontextlost", e => { e.preventDefault(); this.gl = null; this.model = null; });
    this.canvas.addEventListener("webglcontextrestored", () => { this.error = null; this._ensure(); });
  }

  async _load() {
    this._initGL();
    const gl = this.gl;
    const r = await fetch("/api/urdf", { credentials: "same-origin" });
    if (!r.ok) throw new Error("the hand model could not be loaded");
    const urdf = await r.json();
    const meshes = {};
    await Promise.all(urdf.meshes.map(async name => {
      const mr = await fetch("/api/mesh/" + encodeURIComponent(name), { credentials: "same-origin" });
      if (!mr.ok) throw new Error("mesh " + name + " could not be loaded");
      const m = parseSTL(await mr.arrayBuffer());
      const pos = gl.createBuffer(), nor = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, pos); gl.bufferData(gl.ARRAY_BUFFER, m.pos, gl.STATIC_DRAW);
      gl.bindBuffer(gl.ARRAY_BUFFER, nor); gl.bufferData(gl.ARRAY_BUFFER, m.nor, gl.STATIC_DRAW);
      meshes[name] = { pos, nor, count: m.count };
    }));
    const children = {};
    for (const j of urdf.joints) {
      const mm = /^joint_(\d+)\.0$/.exec(j.name);
      j.q = (j.type === "revolute" && mm) ? parseInt(mm[1], 10) : -1;
      j.O = M.mul(M.trans(j.xyz[0], j.xyz[1], j.xyz[2]), M.rpy(j.rpy[0], j.rpy[1], j.rpy[2]));
      (children[j.parent] = children[j.parent] || []).push(j);
    }
    const draws = [];
    for (const [name, link] of Object.entries(urdf.links)) {
      for (const v of link.visuals || []) {
        if (!v.mesh || !meshes[v.mesh]) continue;
        const V = M.mul(M.mul(M.trans(v.xyz[0], v.xyz[1], v.xyz[2]), M.rpy(v.rpy[0], v.rpy[1], v.rpy[2])), M.scale(v.scale[0], v.scale[1], v.scale[2]));
        const n = /^link_(\d+)\.0/.exec(name);
        const finger = n ? ["index", "middle", "ring", "thumb"][Math.min(3, Math.floor(parseInt(n[1], 10) / 4))] : null;
        draws.push({ link: name, mesh: meshes[v.mesh], V, finger, tip: TIP_FINGER[name] || null });
      }
    }
    this.model = { side: urdf.side, root: urdf.root, children, draws };
    this.error = null;
  }

  // ---------------------------------------------------------------- inputs
  setPose(q) {
    if (!q || q.length < 16) return;
    for (let i = 0; i < 16; i++) this.qTarget[i] = q[i];
    this.dirty = true;
  }
  /** jump without smoothing (data explorer scrubbing) */
  snapPose(q) {
    if (!q || q.length < 16) return;
    for (let i = 0; i < 16; i++) { this.qTarget[i] = q[i]; this.q[i] = q[i]; }
    this.dirty = true;
  }
  setGhost(q) {
    this.ghost = (q && q.length >= 16) ? Float32Array.from(q.slice(0, 16)) : null;
    this.dirty = true;
  }
  setTip(finger, level) {
    level = Math.max(0, Math.min(1, level || 0));
    if (Math.abs(this.tip[finger] - level) > 0.004) { this.tip[finger] = level; this.dirty = true; }
  }
  setLive(on) { if (this.live !== !!on) { this.live = !!on; this.dirty = true; } }
  setView(name) { Object.assign(this.cam, VIEWS[name] || VIEWS.iso, { target: [0.012, 0, 0.028] }); this.dirty = true; }

  _bind() {
    const c = this.canvas;
    c.addEventListener("pointerdown", e => {
      c.setPointerCapture(e.pointerId);
      this._drag = { x: e.clientX, y: e.clientY, pan: e.shiftKey || e.button === 2 || e.button === 1 };
    });
    c.addEventListener("pointermove", e => {
      const d = this._drag;
      if (!d) return;
      const dx = e.clientX - d.x, dy = e.clientY - d.y;
      d.x = e.clientX; d.y = e.clientY;
      if (d.pan) {
        const k = this.cam.dist / Math.max(200, c.clientHeight) * 0.75;
        const az = this.cam.az;
        this.cam.target[0] += Math.sin(az) * dx * k;
        this.cam.target[1] -= Math.cos(az) * dx * k;
        this.cam.target[2] += dy * k;
      } else {
        this.cam.az -= dx * 0.008;
        this.cam.el = Math.max(-1.45, Math.min(1.5, this.cam.el + dy * 0.008));
      }
      this.dirty = true;
    });
    const end = e => { this._drag = null; try { c.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ } };
    c.addEventListener("pointerup", end);
    c.addEventListener("pointercancel", end);
    c.addEventListener("contextmenu", e => e.preventDefault());
    c.addEventListener("wheel", e => {
      e.preventDefault();
      this.cam.dist = Math.max(0.18, Math.min(1.4, this.cam.dist * Math.exp(e.deltaY * 0.0012)));
      this.dirty = true;
    }, { passive: false });
    c.addEventListener("dblclick", () => this.setView("iso"));
  }

  // ---------------------------------------------------------------- drawing
  _fk(q) {
    const world = {};
    const m = this.model;
    world[m.root] = M.ident();
    const stack = [m.root];
    while (stack.length) {
      const p = stack.pop();
      for (const j of m.children[p] || []) {
        let T = M.mul(world[p], j.O);
        if (j.q >= 0) T = M.mul(T, M.axisAngle(j.axis, q[j.q] || 0));
        world[j.child] = T;
        stack.push(j.child);
      }
    }
    return world;
  }

  _frame() {
    this.raf = requestAnimationFrame(() => this._frame());
    if (!this.container) return;
    // smooth towards the newest pose
    let moving = false;
    for (let i = 0; i < 16; i++) {
      const d = this.qTarget[i] - this.q[i];
      if (Math.abs(d) > 2e-4) { this.q[i] += d * 0.45; moving = true; } else this.q[i] = this.qTarget[i];
    }
    if (!moving && !this.dirty) return;
    this.dirty = false;
    try { this._draw(); } catch (e) { console.error(e); this.error = e.message; }
  }

  _draw() {
    const c = this.canvas;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const w = Math.max(2, Math.floor(c.clientWidth * dpr)), h = Math.max(2, Math.floor(c.clientHeight * dpr));
    if (!this.gl || !this.model) {
      this._label(this.error ? "3-D view: " + this.error : "loading the hand model …");
      return;
    }
    const gl = this.gl;
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const cam = this.cam;
    const dist = cam.dist * Math.max(1, 1.25 / (w / h));      // step back in a narrow view so the thumb stays inside
    const eye = [cam.target[0] + dist * Math.cos(cam.el) * Math.cos(cam.az), cam.target[1] + dist * Math.cos(cam.el) * Math.sin(cam.az), cam.target[2] + dist * Math.sin(cam.el)];
    const view = M.lookAt(eye, cam.target, [0, 0, 1]);
    const proj = M.perspective(34 * Math.PI / 180, w / h, 0.02, 5);

    // floor grid
    gl.disable(gl.DEPTH_TEST);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.useProgram(this.line.p);
    gl.uniformMatrix4fv(this.line.uni.uProj, false, proj);
    gl.uniformMatrix4fv(this.line.uni.uView, false, view);
    gl.uniform3f(this.line.uni.uColor, 0.25, 0.84, 1.0);
    gl.uniform1f(this.line.uni.uR, this.grid.r);
    gl.uniform1f(this.line.uni.uA, 0.13);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.grid.buf);
    gl.enableVertexAttribArray(this.line.att.aPos);
    gl.vertexAttribPointer(this.line.att.aPos, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.LINES, 0, this.grid.n);
    gl.uniform1f(this.line.uni.uA, this.live ? 0.6 : 0.3);
    gl.drawArrays(gl.LINES, this.grid.n, this.grid.rings);

    // solid hand
    const P = this.prog;
    gl.useProgram(P.p);
    gl.uniformMatrix4fv(P.uni.uProj, false, proj);
    gl.uniformMatrix4fv(P.uni.uView, false, view);
    gl.enable(gl.DEPTH_TEST);
    gl.depthFunc(gl.LEQUAL);
    gl.depthMask(true);
    gl.disable(gl.BLEND);
    gl.uniform1f(P.uni.uGhost, 0);
    gl.uniform1f(P.uni.uAlpha, 1);
    const world = this._fk(this.q);
    const dim = this.live ? 1 : 0.55;
    const rim = this.live ? 0.7 : 0.32;
    gl.uniform3f(P.uni.uRim, 0.25 * rim, 0.84 * rim, 1.0 * rim);
    const tipPos = {};
    for (const d of this.model.draws) {
      let col, emis = [0, 0, 0];
      if (d.tip) {
        const fc = FCOL[d.tip], lv = this.tip[d.tip];
        col = [0.30 + 0.60 * fc[0], 0.30 + 0.60 * fc[1], 0.30 + 0.60 * fc[2]];
        emis = [fc[0] * (0.16 + 1.5 * lv), fc[1] * (0.16 + 1.5 * lv), fc[2] * (0.16 + 1.5 * lv)];
        tipPos[d.tip] = M.point(M.mul(world[d.link], d.V), [0, 0, 0.012]);
      } else if (d.finger) col = [0.21, 0.29, 0.36];
      else col = [0.13, 0.19, 0.25];
      gl.uniform3f(P.uni.uColor, col[0] * dim, col[1] * dim, col[2] * dim);
      gl.uniform3f(P.uni.uEmis, emis[0], emis[1], emis[2]);
      this._mesh(d, M.mul(world[d.link], d.V));
    }

    // commanded pose as a hologram
    if (this.ghost && this.ghostOn) {
      let far = 0;
      for (let i = 0; i < 16; i++) far = Math.max(far, Math.abs(this.ghost[i] - this.q[i]));
      if (far > 0.035) {
        const gw = this._fk(this.ghost);
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.ONE, gl.ONE);
        gl.disable(gl.DEPTH_TEST);
        gl.depthMask(false);
        gl.uniform1f(P.uni.uGhost, 1);
        gl.uniform1f(P.uni.uAlpha, Math.min(0.34, 0.08 + far * 0.8));     // faint when the hand is nearly there: the solid hand must stay readable
        gl.uniform3f(P.uni.uColor, 1.0, 0.68, 0.14);                        // amber: where the hand is told to go
        gl.uniform3f(P.uni.uEmis, 0, 0, 0);
        for (const d of this.model.draws) if (d.finger) this._mesh(d, M.mul(gw[d.link], d.V));
        gl.depthMask(true);
      }
    }

    // finger name tags: each one above its fingertip, moved up (or down) until it touches no other tag
    if (this.showLabels) {
      const vp = M.mul(proj, view);
      const W = c.clientWidth, H = c.clientHeight, LH = 13, placed = [];
      const hits = (a, b) => a.l < b.l + b.w + 3 && b.l < a.l + a.w + 3 && a.t < b.t + LH + 1 && b.t < a.t + LH + 1;
      let html = "";
      for (const f of FINGERS) {
        const p = tipPos[f];
        if (!p) continue;
        const cpt = M.point(vp, p);
        if (cpt[3] <= 0) continue;
        const x = (cpt[0] / cpt[3] * 0.5 + 0.5) * W, y = (1 - (cpt[1] / cpt[3] * 0.5 + 0.5)) * H;
        const w = f.length * 6.6 + 6;                       // 12 px text
        if (W < w + 8 || H < LH * 3) continue;
        const box = { l: Math.max(3, Math.min(W - w - 3, x - w / 2)), t: y - 20 - LH, w };
        let ok = false;
        for (let step = 0; step < 12 && !ok; step++) {       // 6 places above the fingertip, then 6 below it
          box.t = step < 6 ? y - 20 - LH - step * (LH + 2) : y + 14 + (step - 6) * (LH + 2);
          ok = box.t >= 3 && box.t <= H - LH - 3 && !placed.some(o => hits(box, o));
        }
        if (!ok) continue;                                    // no free place: better no tag than one on top of another
        placed.push(box);
        html += `<span style="position:absolute;left:${box.l.toFixed(1)}px;top:${box.t.toFixed(1)}px;width:${w.toFixed(1)}px;height:${LH}px;overflow:hidden;white-space:nowrap;text-align:center;font:500 12px/${LH}px var(--sans);text-transform:capitalize;color:#e4f1f8;text-shadow:0 0 6px #000,0 0 2px #000">${f}</span>`;
      }
      if (this.labels.__h !== html) { this.labels.__h = html; this.labels.innerHTML = html; }
    } else if (this.labels.__h) { this.labels.__h = ""; this.labels.innerHTML = ""; }
  }

  _mesh(d, model) {
    const gl = this.gl, P = this.prog;
    gl.uniformMatrix4fv(P.uni.uModel, false, model);
    gl.bindBuffer(gl.ARRAY_BUFFER, d.mesh.pos);
    gl.enableVertexAttribArray(P.att.aPos);
    gl.vertexAttribPointer(P.att.aPos, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, d.mesh.nor);
    gl.enableVertexAttribArray(P.att.aNor);
    gl.vertexAttribPointer(P.att.aNor, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, d.mesh.count);
  }

  _label(text) {
    const html = `<span style="position:absolute;left:12px;right:12px;top:50%;transform:translateY(-50%);text-align:center;color:#64808f;font:500 10.5px/1.4 var(--sans);letter-spacing:.16em;text-transform:uppercase">${text}</span>`;
    if (this.labels.__h !== html) { this.labels.__h = html; this.labels.innerHTML = html; }
    this.dirty = true;       // keep trying until the model is there
  }
}

let shared = null;
export function handView() {
  if (!shared) shared = new HandView();
  return shared;
}

const MOUSE_HELP = "Drag to rotate · Shift-drag to move · wheel to zoom · double-click to reset";
/**
 * Markup of the standard view box; attach with handView().attach(root.querySelector(".view3d")).
 * The view buttons stand in a line under the picture, so nothing ever lies on top of the hand.
 * views = false leaves them out (the mouse still turns the hand).
 */
export function view3dHTML(note = "", views = true) {
  return `<div class="view3d" title="${MOUSE_HELP}"></div>` + (views || note ? `
  <div class="view-bar">${views ? `<div class="seg" data-views>
      <button data-view="iso" class="on">3-D</button><button data-view="palm">Palm</button><button data-view="back">Back</button>
      <button data-view="side">Side</button><button data-view="top">Top</button></div>` : ""}
    ${note ? `<span class="cap">${note}</span>` : ""}</div>` : "");
}
/** wire the view buttons of view3dHTML */
export function bindViewButtons(root) {
  const seg = root.querySelector("[data-views]");
  if (!seg) return;
  seg.addEventListener("click", e => {
    const b = e.target.closest("button[data-view]");
    if (!b) return;
    seg.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b));
    handView().setView(b.dataset.view);
  });
}

// Canvas charts: a static multi-line chart with a cursor (data explorer) and a
// rolling strip chart (live scopes).  No external libraries.
import { fitCanvas, hideTip, showTip, esc, uiFont, THEME } from "./ui.js";

const GRID = THEME.grid;
const AXIS = THEME.txt3;
const LABEL = () => uiFont(10.5);

function niceStep(span, target) {
  const raw = span / Math.max(1, target);
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  const m = raw / p;
  return (m < 1.5 ? 1 : m < 3.5 ? 2 : m < 7.5 ? 5 : 10) * p;
}
function fmt(v, step) {
  const d = step >= 1 ? 0 : Math.min(4, Math.ceil(-Math.log10(step)));
  return v.toFixed(d);
}

export class LineChart {
  /**
   * opts: {series:[{name,color,dash,width}], unit, yMin, yMax, xScale (x = index * xScale), xUnit,
   *        onPick(index), zeroLine}
   */
  constructor(canvas, opts = {}) {
    this.c = canvas;
    this.o = opts;
    this.ys = [];
    this.cursor = -1;
    this.hover = -1;
    this.hidden = new Set();
    this._down = false;
    const pick = e => {
      const i = this._index(e);
      if (i >= 0 && this.o.onPick) this.o.onPick(i);
    };
    canvas.addEventListener("pointerdown", e => { this._down = true; canvas.setPointerCapture(e.pointerId); pick(e); });
    canvas.addEventListener("pointerup", e => { this._down = false; try { canvas.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ } });
    canvas.addEventListener("pointermove", e => {
      const i = this._index(e);
      if (this._down) pick(e);
      if (i !== this.hover) { this.hover = i; this.draw(); }
      if (i >= 0) {
        const rows = (this.o.series || []).map((s, k) => this.hidden.has(k) || !this.ys[k] || this.ys[k][i] == null ? "" :
          `<div><span style="color:${s.color}">■</span> ${esc(s.name)}: <b>${Number(this.ys[k][i]).toFixed(3)}</b></div>`).join("");
        showTip(`<div class="dim">${this.o.xName || "timestep"} ${i}${this.o.xScale ? " · " + (i * this.o.xScale).toFixed(2) + " " + (this.o.xUnit || "s") : ""}</div>${rows}`, e.clientX, e.clientY);
      } else hideTip();
    });
    canvas.addEventListener("pointerleave", () => { this.hover = -1; hideTip(); this.draw(); });
    this._ro = new ResizeObserver(() => this.draw());
    this._ro.observe(canvas);
  }
  destroy() { this._ro.disconnect(); hideTip(); }
  setSeries(series) { this.o.series = series; this.hidden.clear(); }
  setData(ys) { this.ys = ys || []; this.n = this.ys.reduce((m, y) => Math.max(m, y ? y.length : 0), 0); this.draw(); }
  setCursor(i) { if (i !== this.cursor) { this.cursor = i; this.draw(); } }
  toggle(k) { if (this.hidden.has(k)) this.hidden.delete(k); else this.hidden.add(k); this.draw(); }
  _box(w, h) { return { l: 46, r: 10, t: 8, b: 20, pw: w - 56, ph: h - 28 }; }
  _index(e) {
    if (!this.n) return -1;
    const r = this.c.getBoundingClientRect();
    const b = this._box(r.width, r.height);
    const x = e.clientX - r.left - b.l;
    if (x < -4 || x > b.pw + 4) return -1;
    return Math.max(0, Math.min(this.n - 1, Math.round(x / b.pw * (this.n - 1))));
  }
  draw() {
    const { ctx, w, h } = fitCanvas(this.c);
    ctx.clearRect(0, 0, w, h);
    const b = this._box(w, h);
    const n = this.n || 0;
    let lo = Infinity, hi = -Infinity;
    this.ys.forEach((y, k) => {
      if (!y || this.hidden.has(k)) return;
      for (let i = 0; i < y.length; i++) { const v = y[i]; if (v == null || !isFinite(v)) continue; if (v < lo) lo = v; if (v > hi) hi = v; }
    });
    if (!isFinite(lo)) { lo = 0; hi = 1; }
    if (this.o.yMin !== undefined) lo = Math.min(lo, this.o.yMin);
    if (this.o.yMax !== undefined) hi = Math.max(hi, this.o.yMax);
    if (hi - lo < 1e-9) { hi += 0.5; lo -= 0.5; }
    const padY = (hi - lo) * 0.06; lo -= padY; hi += padY;
    const X = i => b.l + (n > 1 ? i / (n - 1) : 0.5) * b.pw;
    const Y = v => b.t + (1 - (v - lo) / (hi - lo)) * b.ph;
    // grid + y labels
    ctx.font = LABEL();
    ctx.textBaseline = "middle"; ctx.textAlign = "right";
    const step = niceStep(hi - lo, Math.max(2, Math.floor(b.ph / 34)));
    ctx.lineWidth = 1;
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-12; v += step) {
      const y = Math.round(Y(v)) + 0.5;
      ctx.strokeStyle = Math.abs(v) < step * 1e-6 ? THEME.gridStrong : GRID;
      ctx.beginPath(); ctx.moveTo(b.l, y); ctx.lineTo(b.l + b.pw, y); ctx.stroke();
      ctx.fillStyle = AXIS;
      ctx.fillText(fmt(v, step), b.l - 6, y);
    }
    // x labels
    ctx.textAlign = "center"; ctx.textBaseline = "top";
    if (n > 1) {
      const xs = niceStep(n - 1, Math.max(2, Math.floor(b.pw / 80)));
      for (let i = 0; i <= n - 1; i += Math.max(1, Math.round(xs))) {
        const x = Math.round(X(i)) + 0.5;
        ctx.strokeStyle = GRID;
        ctx.beginPath(); ctx.moveTo(x, b.t); ctx.lineTo(x, b.t + b.ph); ctx.stroke();
        ctx.fillStyle = AXIS;
        ctx.fillText(String(i), x, b.t + b.ph + 5);
      }
    }
    if (this.o.unit) { ctx.save(); ctx.fillStyle = AXIS; ctx.textAlign = "left"; ctx.textBaseline = "top"; ctx.fillText(this.o.unit, b.l + 4, b.t + 2); ctx.restore(); }
    // series
    ctx.save();
    ctx.beginPath(); ctx.rect(b.l, b.t - 2, b.pw, b.ph + 4); ctx.clip();
    (this.o.series || []).forEach((s, k) => {
      const y = this.ys[k];
      if (!y || this.hidden.has(k)) return;
      ctx.strokeStyle = s.color; ctx.lineWidth = s.width || 1.4; ctx.lineJoin = "round";
      ctx.setLineDash(s.dash || []);
      ctx.beginPath();
      let pen = false;
      for (let i = 0; i < y.length; i++) {
        const v = y[i];
        if (v == null || !isFinite(v)) { pen = false; continue; }
        if (pen) ctx.lineTo(X(i), Y(v)); else { ctx.moveTo(X(i), Y(v)); pen = true; }
      }
      ctx.stroke();
    });
    ctx.setLineDash([]);
    ctx.restore();
    const mark = (i, color, wd) => {
      if (i < 0 || i >= n) return;
      const x = Math.round(X(i)) + 0.5;
      ctx.strokeStyle = color; ctx.lineWidth = wd;
      ctx.beginPath(); ctx.moveTo(x, b.t); ctx.lineTo(x, b.t + b.ph); ctx.stroke();
    };
    mark(this.hover, THEME.hover, 1);
    mark(this.cursor, THEME.acc, 1.4);
    if (this.cursor >= 0 && this.cursor < n) {
      (this.o.series || []).forEach((s, k) => {
        const y = this.ys[k];
        if (!y || this.hidden.has(k) || y[this.cursor] == null) return;
        ctx.fillStyle = s.color;
        ctx.beginPath(); ctx.arc(X(this.cursor), Y(y[this.cursor]), 3, 0, Math.PI * 2); ctx.fill();
      });
    }
    if (!n) {
      ctx.fillStyle = THEME.txt3; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.font = uiFont(13);
      const note = String(this.o.empty || "no data");
      ctx.fillText(note.charAt(0).toUpperCase() + note.slice(1), w / 2, h / 2);
    }
  }
}

/** HTML legend with click-to-hide; returns the element's markup. Bind with bindLegend(). */
export function legendHTML(series) {
  return series.map((s, k) => `<span data-series="${k}" style="cursor:pointer" title="click to hide / show"><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("");
}
export function bindLegend(el, chart) {
  el.addEventListener("click", e => {
    const s = e.target.closest("[data-series]");
    if (!s) return;
    const k = Number(s.dataset.series);
    chart.toggle(k);
    s.style.opacity = chart.hidden.has(k) ? 0.35 : 1;
  });
}

export class Strip {
  /** opts: {series:[{name,color}], seconds, yMin, yMax, unit, fixed} */
  constructor(canvas, opts = {}) {
    this.c = canvas;
    this.o = Object.assign({ seconds: 10 }, opts);
    this.t = [];
    this.v = (this.o.series || []).map(() => []);
    this._last = 0;
  }
  push(t, values) {
    this.t.push(t);
    for (let k = 0; k < this.v.length; k++) this.v[k].push(values[k]);
    const cut = t - this.o.seconds - 0.5;
    let drop = 0;
    while (drop < this.t.length && this.t[drop] < cut) drop++;
    if (drop > 64) { this.t.splice(0, drop); for (const a of this.v) a.splice(0, drop); }
  }
  clear() { this.t = []; this.v = this.v.map(() => []); }
  draw(now) {
    const { ctx, w, h } = fitCanvas(this.c);
    ctx.clearRect(0, 0, w, h);
    const b = { l: 44, t: 8, pw: w - 52, ph: h - 16 };
    const t1 = now !== undefined ? now : (this.t.length ? this.t[this.t.length - 1] : 0), t0 = t1 - this.o.seconds;
    let lo = Infinity, hi = -Infinity;
    for (const a of this.v) for (let i = 0; i < a.length; i++) { if (this.t[i] < t0) continue; const v = a[i]; if (v == null) continue; if (v < lo) lo = v; if (v > hi) hi = v; }
    if (!isFinite(lo)) { lo = 0; hi = 1; }
    if (this.o.yMin !== undefined) lo = this.o.fixed ? this.o.yMin : Math.min(lo, this.o.yMin);
    if (this.o.yMax !== undefined) hi = this.o.fixed ? this.o.yMax : Math.max(hi, this.o.yMax);
    if (hi - lo < 1e-9) { hi += 0.5; lo -= 0.5; }
    const pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
    const X = t => b.l + (t - t0) / (t1 - t0) * b.pw, Y = v => b.t + (1 - (v - lo) / (hi - lo)) * b.ph;
    ctx.font = LABEL(); ctx.textAlign = "right"; ctx.textBaseline = "middle";
    const step = niceStep(hi - lo, Math.max(2, Math.floor(b.ph / 30)));
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-12; v += step) {
      const y = Math.round(Y(v)) + 0.5;
      ctx.strokeStyle = GRID; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(b.l, y); ctx.lineTo(b.l + b.pw, y); ctx.stroke();
      ctx.fillStyle = AXIS; ctx.fillText(fmt(v, step), b.l - 6, y);
    }
    if (this.o.unit) { ctx.textAlign = "left"; ctx.textBaseline = "top"; ctx.fillStyle = AXIS; ctx.fillText(this.o.unit, b.l + 4, b.t + 1); }
    ctx.save();
    ctx.beginPath(); ctx.rect(b.l, b.t - 2, b.pw, b.ph + 4); ctx.clip();
    (this.o.series || []).forEach((s, k) => {
      const a = this.v[k];
      ctx.strokeStyle = s.color; ctx.lineWidth = 1.4; ctx.lineJoin = "round";
      ctx.beginPath();
      let pen = false;
      for (let i = 0; i < a.length; i++) {
        if (this.t[i] < t0 - 0.2 || a[i] == null) { if (a[i] == null) pen = false; continue; }
        if (pen) ctx.lineTo(X(this.t[i]), Y(a[i])); else { ctx.moveTo(X(this.t[i]), Y(a[i])); pen = true; }
      }
      ctx.stroke();
    });
    ctx.restore();
  }
}

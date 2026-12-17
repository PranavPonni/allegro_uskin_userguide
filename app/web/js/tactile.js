// Fingertip pictures for the XELA uSkin sensors (model uSCu: 30 taxels x 3 axes).
//
// Two ways of laying the 30 taxels out on the screen:
//   "upright" : exactly as index_visualizer.py / thumb_visualizer.py plot them
//            (fingertip pointing up; the thumb has its own order in the last row)
//   "xela" : the 6 x 6 grid xela_server prints (row-major, fingertip to the left)
// Both show the same data; only the orientation differs.
import { TILE, fitCanvas, monoFont } from "./ui.js";

// (row, col) of every taxel index in the xela_server print-out.
export const USCU_CELLS = [].concat(
  [2, 3, 4, 5].map(c => [0, c]), [1, 2, 3, 4, 5].map(c => [1, c]),
  [0, 1, 2, 3, 4, 5].map(c => [2, c]), [0, 1, 2, 3, 4, 5].map(c => [3, c]),
  [1, 2, 3, 4, 5].map(c => [4, c]), [2, 3, 4, 5].map(c => [5, c]));

// (x, y) of every taxel index in the matplotlib plots (y points up).
const UPRIGHT_INDEX = [
  [5, 3], [5, 2], [5, 1], [5, 0],
  [4, 4], [4, 3], [4, 2], [4, 1], [4, 0],
  [3, 5], [3, 4], [3, 3], [3, 2], [3, 1], [3, 0],
  [2, 5], [2, 4], [2, 3], [2, 2], [2, 1], [2, 0],
  [1, 4], [1, 3], [1, 2], [1, 1], [1, 0],
  [0, 3], [0, 2], [0, 1], [0, 0]];
const UPRIGHT_THUMB = UPRIGHT_INDEX.slice(0, 26).concat([[0, 3], [0, 0], [0, 1], [0, 2]]);

/** grid position (gx to the right, gy downwards) of taxel i; grid size in .size */
export function layout(finger, n, mode) {
  const cells = [];
  let size = [6, 6];
  if (n === 30) {
    if (mode === "xela") for (const [r, c] of USCU_CELLS) cells.push([c, r]);
    else for (const [x, y] of (finger === "thumb" ? UPRIGHT_THUMB : UPRIGHT_INDEX)) cells.push([x, 5 - y]);
  } else {
    const cols = n === 24 ? 6 : Math.max(1, Math.round(Math.sqrt(n)));
    size = [cols, Math.ceil(n / cols)];
    for (let i = 0; i < n; i++) cells.push([i % cols, Math.floor(i / cols)]);
  }
  return { cells, size };
}

/** raw - zero for every taxel, or null when there is nothing to show */
export function delta(raw, zero) {
  if (!raw || !raw.length) return null;
  const n = raw.length;
  const d = new Float32Array(n * 3);
  const ok = zero && zero.length === n;
  for (let i = 0; i < n; i++) {
    const r = raw[i], z = ok ? zero[i] : null;
    d[i * 3] = r[0] - (z ? z[0] : 0); d[i * 3 + 1] = r[1] - (z ? z[1] : 0); d[i * 3 + 2] = r[2] - (z ? z[2] : 0);
  }
  d.zeroed = !!ok;
  return d;
}

/** {max, mean, sum:[x,y,z], peak: taxel index} of a delta array */
export function summary(d) {
  if (!d) return { max: 0, mean: 0, sum: [0, 0, 0], peak: -1 };
  let max = 0, tot = 0, peak = -1, sx = 0, sy = 0, sz = 0;
  const n = d.length / 3;
  for (let i = 0; i < n; i++) {
    const m = Math.hypot(d[i * 3], d[i * 3 + 1], d[i * 3 + 2]);
    if (m > max) { max = m; peak = i; }
    tot += m; sx += d[i * 3]; sy += d[i * 3 + 1]; sz += d[i * 3 + 2];
  }
  return { max, mean: n ? tot / n : 0, sum: [sx, sy, sz], peak };
}

// one hue: resting = nearly the tile, contact = the cyan of the GUI, very strong contact = white
const STOPS = [[0, [12, 29, 40]], [0.22, [10, 82, 112]], [0.5, [26, 160, 212]], [0.78, [126, 228, 255]], [1, [255, 255, 255]]];
export function heat(t) {
  t = Math.max(0, Math.min(1, t));
  for (let i = 1; i < STOPS.length; i++) {
    if (t <= STOPS[i][0]) {
      const [t0, a] = STOPS[i - 1], [t1, b] = STOPS[i];
      const k = (t - t0) / (t1 - t0);
      return [Math.round(a[0] + (b[0] - a[0]) * k), Math.round(a[1] + (b[1] - a[1]) * k), Math.round(a[2] + (b[2] - a[2]) * k)];
    }
  }
  return STOPS[STOPS.length - 1][1];
}

/**
 * Draw one fingertip.
 *   d     : delta array (Float32Array n*3) or null
 *   opts  : {mode, fullScale, numbers, stale, highlight, message}
 */
export function drawTip(canvas, finger, d, n, opts = {}) {
  const { ctx, w, h } = fitCanvas(canvas);
  const mode = opts.mode || "upright";
  const fs = opts.fullScale || 800;
  n = n || (d ? d.length / 3 : 30);
  const { cells, size } = layout(finger, n, mode);
  ctx.clearRect(0, 0, w, h);
  const pad = Math.min(w, h) * 0.07;
  const cell = Math.min((w - 2 * pad) / size[0], (h - 2 * pad) / size[1]);
  const ox = (w - cell * size[0]) / 2, oy = (h - cell * size[1]) / 2;

  // faint grid
  ctx.strokeStyle = TILE.grid;
  ctx.lineWidth = 1;
  for (let i = 0; i <= size[0]; i++) { ctx.beginPath(); ctx.moveTo(ox + i * cell, oy); ctx.lineTo(ox + i * cell, oy + size[1] * cell); ctx.stroke(); }
  for (let i = 0; i <= size[1]; i++) { ctx.beginPath(); ctx.moveTo(ox, oy + i * cell); ctx.lineTo(ox + size[0] * cell, oy + i * cell); ctx.stroke(); }

  const r0 = cell * 0.36;
  const live = !!d && !opts.stale;
  for (let i = 0; i < cells.length; i++) {
    const cx = ox + (cells[i][0] + 0.5) * cell, cy = oy + (cells[i][1] + 0.5) * cell;
    let t = 0, dx = 0, dy = 0;
    if (live) {
      dx = d[i * 3]; dy = d[i * 3 + 1];
      t = Math.pow(Math.min(1, Math.hypot(dx, dy, d[i * 3 + 2]) / fs), 0.75);
    }
    const c = heat(t);
    ctx.beginPath();
    ctx.arc(cx, cy, r0 * (1 + 0.22 * t), 0, Math.PI * 2);
    ctx.fillStyle = live ? `rgb(${c[0]},${c[1]},${c[2]})` : "rgba(120,205,255,0.03)";
    if (live && t > 0.3) { ctx.shadowColor = `rgba(63,214,255,${(0.9 * t).toFixed(2)})`; ctx.shadowBlur = cell * 0.5 * t; }
    ctx.fill();
    ctx.shadowBlur = 0;
    ctx.lineWidth = 1;
    ctx.strokeStyle = live ? (t > 0.5 ? "rgba(255,255,255,0.6)" : "rgba(120,205,255,0.42)") : TILE.ring;
    ctx.stroke();
    if (opts.numbers) {
      ctx.fillStyle = t > 0.6 ? "#02141c" : "rgba(228,241,248,0.86)";
      ctx.font = monoFont(Math.max(8, cell * 0.24), 500);
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(String(i), cx, cy);
    }
  }
  // shear arrows on top (convention: sensor x -> plot x, sensor y -> plot y (up))
  if (live) {
    ctx.strokeStyle = "rgba(255,255,255,0.95)";
    ctx.fillStyle = "rgba(255,255,255,0.95)";
    ctx.lineWidth = Math.max(1.2, cell * 0.045);
    ctx.lineCap = "round";
    for (let i = 0; i < cells.length; i++) {
      const sx = d[i * 3] / fs, sy = d[i * 3 + 1] / fs;
      let ax, ay;
      if (mode === "xela" && n === 30) { ax = -sy; ay = -sx; } else { ax = sx; ay = -sy; }
      let len = Math.hypot(ax, ay);
      if (len < 0.06) continue;
      if (len > 1.3) { ax *= 1.3 / len; ay *= 1.3 / len; len = 1.3; }
      const cx = ox + (cells[i][0] + 0.5) * cell, cy = oy + (cells[i][1] + 0.5) * cell;
      const ex = cx + ax * cell * 0.8, ey = cy + ay * cell * 0.8;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(ex, ey); ctx.stroke();
      const a = Math.atan2(ay, ax), hl = cell * 0.16;
      ctx.beginPath();
      ctx.moveTo(ex, ey);
      ctx.lineTo(ex - hl * Math.cos(a - 0.45), ey - hl * Math.sin(a - 0.45));
      ctx.lineTo(ex - hl * Math.cos(a + 0.45), ey - hl * Math.sin(a + 0.45));
      ctx.closePath(); ctx.fill();
    }
  }
  if (opts.highlight) {
    ctx.strokeStyle = opts.highlight;
    ctx.lineWidth = 2;
    ctx.setLineDash([6, 5]);
    ctx.strokeRect(3, 3, w - 6, h - 6);
    ctx.setLineDash([]);
  }
  // the note and the orientation mark are left out when the picture is too small for them,
  // so no text is ever cut or stacked
  const write = (text, x, y, align, size, colour, room) => {
    ctx.font = monoFont(size, 500);
    ctx.textAlign = align; ctx.textBaseline = "middle";
    if (ctx.measureText(text).width > room) return false;
    ctx.fillStyle = colour;
    ctx.fillText(text, x, y);
    return true;
  };
  if (!live) {
    // a dark band behind the note keeps it readable on top of the (empty) taxel rings
    const note = opts.message || (opts.stale ? "data stopped" : "no data");
    ctx.fillStyle = "rgba(2,6,10,0.86)";
    ctx.fillRect(0, h / 2 - 11, w, 22);
    write(note.toUpperCase(), w / 2, h / 2 + 0.5, "center", 10, TILE.txt2, w - 12);
  }
  // orientation mark in the free top-left corner of the 30-taxel layout: the words only where they fit
  // beside the first taxel of the top row, otherwise the arrow alone
  if (n === 30) {
    const arrow = mode === "xela" ? "\u25c0" : "\u25b2";
    const room = ox + 2 * cell - r0 - 10;
    if (!write(arrow + " TIP", 7, Math.max(9, oy * 0.5 + 7), "left", 9, TILE.txt3, room)) write(arrow, 7, Math.max(9, oy * 0.5 + 7), "left", 9, TILE.txt3, w);
  }
}

/** colour legend strip */
export function drawLegend(canvas, fullScale) {
  const { ctx, w, h } = fitCanvas(canvas);
  ctx.clearRect(0, 0, w, h);
  for (let x = 0; x < w; x++) {
    const c = heat(Math.pow(x / (w - 1), 0.75));
    ctx.fillStyle = `rgb(${c[0]},${c[1]},${c[2]})`;
    ctx.fillRect(x, 0, 1, h);
  }
}

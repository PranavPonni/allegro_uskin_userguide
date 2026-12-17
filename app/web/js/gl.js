// Small 4x4 matrix library (column-major, like WebGL) and an STL loader.
// No external libraries.

export const M = {
  ident() { return new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]); },
  /** a * b */
  mul(a, b) {
    const o = new Float32Array(16);
    for (let c = 0; c < 4; c++) {
      const b0 = b[c * 4], b1 = b[c * 4 + 1], b2 = b[c * 4 + 2], b3 = b[c * 4 + 3];
      o[c * 4] = a[0] * b0 + a[4] * b1 + a[8] * b2 + a[12] * b3;
      o[c * 4 + 1] = a[1] * b0 + a[5] * b1 + a[9] * b2 + a[13] * b3;
      o[c * 4 + 2] = a[2] * b0 + a[6] * b1 + a[10] * b2 + a[14] * b3;
      o[c * 4 + 3] = a[3] * b0 + a[7] * b1 + a[11] * b2 + a[15] * b3;
    }
    return o;
  },
  trans(x, y, z) { const m = M.ident(); m[12] = x; m[13] = y; m[14] = z; return m; },
  scale(x, y, z) { const m = M.ident(); m[0] = x; m[5] = y; m[10] = z; return m; },
  rotX(a) { const c = Math.cos(a), s = Math.sin(a); return new Float32Array([1, 0, 0, 0, 0, c, s, 0, 0, -s, c, 0, 0, 0, 0, 1]); },
  rotY(a) { const c = Math.cos(a), s = Math.sin(a); return new Float32Array([c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, 0, 0, 0, 1]); },
  rotZ(a) { const c = Math.cos(a), s = Math.sin(a); return new Float32Array([c, s, 0, 0, -s, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]); },
  /** URDF fixed-axis roll, pitch, yaw: R = Rz(yaw) * Ry(pitch) * Rx(roll) */
  rpy(r, p, y) { return M.mul(M.mul(M.rotZ(y), M.rotY(p)), M.rotX(r)); },
  axisAngle(ax, a) {
    let [x, y, z] = ax;
    const n = Math.hypot(x, y, z) || 1;
    x /= n; y /= n; z /= n;
    const c = Math.cos(a), s = Math.sin(a), t = 1 - c;
    return new Float32Array([
      t * x * x + c, t * x * y + s * z, t * x * z - s * y, 0,
      t * x * y - s * z, t * y * y + c, t * y * z + s * x, 0,
      t * x * z + s * y, t * y * z - s * x, t * z * z + c, 0,
      0, 0, 0, 1]);
  },
  perspective(fovy, aspect, near, far) {
    const f = 1 / Math.tan(fovy / 2);
    return new Float32Array([f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) / (near - far), -1, 0, 0, (2 * far * near) / (near - far), 0]);
  },
  lookAt(eye, center, up) {
    let zx = eye[0] - center[0], zy = eye[1] - center[1], zz = eye[2] - center[2];
    let n = Math.hypot(zx, zy, zz) || 1; zx /= n; zy /= n; zz /= n;
    let xx = up[1] * zz - up[2] * zy, xy = up[2] * zx - up[0] * zz, xz = up[0] * zy - up[1] * zx;
    n = Math.hypot(xx, xy, xz) || 1; xx /= n; xy /= n; xz /= n;
    const yx = zy * xz - zz * xy, yy = zz * xx - zx * xz, yz = zx * xy - zy * xx;
    return new Float32Array([xx, yx, zx, 0, xy, yy, zy, 0, xz, yz, zz, 0,
      -(xx * eye[0] + xy * eye[1] + xz * eye[2]), -(yx * eye[0] + yy * eye[1] + yz * eye[2]), -(zx * eye[0] + zy * eye[1] + zz * eye[2]), 1]);
  },
  /** transform a point (w = 1) */
  point(m, p) {
    return [m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12], m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13],
      m[2] * p[0] + m[6] * p[1] + m[10] * p[2] + m[14], m[3] * p[0] + m[7] * p[1] + m[11] * p[2] + m[15]];
  },
};

/**
 * Parse an STL file (binary, with an ASCII fallback) into flat triangle arrays
 * with smoothed normals (faces that meet at less than `crease` degrees share a normal).
 */
export function parseSTL(buf, crease = 38) {
  let tris = null;
  const dv = new DataView(buf);
  if (buf.byteLength >= 84) {
    const n = dv.getUint32(80, true);
    if (84 + n * 50 === buf.byteLength) {
      tris = new Float32Array(n * 9);
      let o = 84;
      for (let i = 0; i < n; i++) {
        o += 12;                                  // the stored normal is recomputed below
        for (let k = 0; k < 9; k++) { tris[i * 9 + k] = dv.getFloat32(o, true); o += 4; }
        o += 2;
      }
    }
  }
  if (!tris) {                                    // ASCII STL
    const text = new TextDecoder().decode(buf);
    const nums = [];
    const re = /vertex\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)/g;
    let m;
    while ((m = re.exec(text))) nums.push(parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]));
    tris = new Float32Array(nums.slice(0, Math.floor(nums.length / 9) * 9));
  }
  const n = tris.length / 9;
  const fn = new Float32Array(n * 3);             // area-weighted face normals
  const un = new Float32Array(n * 3);             // unit face normals
  for (let i = 0; i < n; i++) {
    const p = i * 9;
    const ax = tris[p + 3] - tris[p], ay = tris[p + 4] - tris[p + 1], az = tris[p + 5] - tris[p + 2];
    const bx = tris[p + 6] - tris[p], by = tris[p + 7] - tris[p + 1], bz = tris[p + 8] - tris[p + 2];
    const nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx;
    const l = Math.hypot(nx, ny, nz) || 1e-12;
    fn[i * 3] = nx; fn[i * 3 + 1] = ny; fn[i * 3 + 2] = nz;
    un[i * 3] = nx / l; un[i * 3 + 1] = ny / l; un[i * 3 + 2] = nz / l;
  }
  const map = new Map();
  const keyOf = v => Math.round(tris[v * 3] * 2e5) + "," + Math.round(tris[v * 3 + 1] * 2e5) + "," + Math.round(tris[v * 3 + 2] * 2e5);
  const keys = new Array(n * 3);
  for (let v = 0; v < n * 3; v++) {
    const k = keyOf(v);
    keys[v] = k;
    let list = map.get(k);
    if (!list) { list = []; map.set(k, list); }
    list.push((v / 3) | 0);
  }
  const cosC = Math.cos(crease * Math.PI / 180);
  const nor = new Float32Array(n * 9);
  for (let v = 0; v < n * 3; v++) {
    const f = (v / 3) | 0;
    const ux = un[f * 3], uy = un[f * 3 + 1], uz = un[f * 3 + 2];
    let sx = 0, sy = 0, sz = 0;
    for (const g of map.get(keys[v])) {
      if (ux * un[g * 3] + uy * un[g * 3 + 1] + uz * un[g * 3 + 2] >= cosC) { sx += fn[g * 3]; sy += fn[g * 3 + 1]; sz += fn[g * 3 + 2]; }
    }
    const l = Math.hypot(sx, sy, sz);
    if (l > 1e-12) { nor[v * 3] = sx / l; nor[v * 3 + 1] = sy / l; nor[v * 3 + 2] = sz / l; }
    else { nor[v * 3] = ux; nor[v * 3 + 1] = uy; nor[v * 3 + 2] = uz; }
  }
  return { pos: tris, nor, count: n * 3 };
}

export function compile(gl, vsrc, fsrc) {
  const mk = (type, src) => {
    const s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error("shader: " + gl.getShaderInfoLog(s));
    return s;
  };
  const p = gl.createProgram();
  gl.attachShader(p, mk(gl.VERTEX_SHADER, vsrc));
  gl.attachShader(p, mk(gl.FRAGMENT_SHADER, fsrc));
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error("program: " + gl.getProgramInfoLog(p));
  const uni = {}, att = {};
  const nu = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
  for (let i = 0; i < nu; i++) { const u = gl.getActiveUniform(p, i); uni[u.name] = gl.getUniformLocation(p, u.name); }
  const na = gl.getProgramParameter(p, gl.ACTIVE_ATTRIBUTES);
  for (let i = 0; i < na; i++) { const a = gl.getActiveAttrib(p, i); att[a.name] = gl.getAttribLocation(p, a.name); }
  return { p, uni, att };
}

/* Deck Lab Scanner — Pure TypedArray perspective geometry & RGBA resampling.
 * Shared by worker.js (ONNX inference preprocessing) and batch-export.js (Audit Batch crops). */

export const clamp = (v, lo, hi) => (!Number.isFinite(v) ? lo : v < lo ? lo : v > hi ? hi : v);

function det3x3(m) {
  const [a, b, c, d, e, f, g, h, i] = m;
  return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g);
}

export function computeHomography(srcQuad, dstQuad) {
  if (!Array.isArray(srcQuad) || !Array.isArray(dstQuad) || srcQuad.length !== 4 || dstQuad.length !== 4) return null;
  const a = Array.from({ length: 8 }, () => new Float64Array(9));
  for (let i = 0; i < 4; i++) {
    const [x, y] = srcQuad[i], [u, v] = dstQuad[i];
    if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(u) || !Number.isFinite(v)) return null;
    const r0 = a[2 * i], r1 = a[2 * i + 1];
    r0[0] = x; r0[1] = y; r0[2] = 1; r0[6] = -x * u; r0[7] = -y * u; r0[8] = u;
    r1[3] = x; r1[4] = y; r1[5] = 1; r1[6] = -x * v; r1[7] = -y * v; r1[8] = v;
  }
  for (let col = 0; col < 8; col++) {
    let pivot = col, best = Math.abs(a[col][col]);
    for (let r = col + 1; r < 8; r++) if (Math.abs(a[r][col]) > best) { best = Math.abs(a[r][col]); pivot = r; }
    if (!Number.isFinite(best) || best < 1e-12) return null;
    if (pivot !== col) { const t = a[col]; a[col] = a[pivot]; a[pivot] = t; }
    const pRow = a[col], div = pRow[col];
    for (let j = col; j <= 8; j++) pRow[j] /= div;
    for (let r = 0; r < 8; r++) {
      if (r === col || !a[r][col]) continue;
      const f = a[r][col];
      for (let j = col; j <= 8; j++) a[r][j] -= f * pRow[j];
    }
  }
  const h = new Float64Array([a[0][8], a[1][8], a[2][8], a[3][8], a[4][8], a[5][8], a[6][8], a[7][8], 1]);
  for (let i = 0; i < 9; i++) if (!Number.isFinite(h[i])) return null;
  const det = det3x3(h);
  if (!Number.isFinite(det) || Math.abs(det) < 1e-12) return null;
  return h;
}

export function invert3x3(m) {
  if (!m || m.length !== 9) return null;
  for (let idx = 0; idx < 9; idx++) if (!Number.isFinite(m[idx])) return null;
  const [a, b, c, d, e, f, g, h, i] = m;
  const c00 = e * i - f * h, c01 = -(d * i - f * g), c02 = d * h - e * g;
  const c10 = -(b * i - c * h), c11 = a * i - c * g, c12 = -(a * h - b * g);
  const c20 = b * f - c * e, c21 = -(a * f - c * d), c22 = a * e - b * d;
  const det = a * c00 + b * c01 + c * c02;
  if (!Number.isFinite(det) || Math.abs(det) < 1e-12) return null;
  const k = 1 / det;
  const inv = new Float64Array([c00 * k, c10 * k, c20 * k, c01 * k, c11 * k, c21 * k, c02 * k, c12 * k, c22 * k]);
  for (let idx = 0; idx < 9; idx++) if (!Number.isFinite(inv[idx])) return null;
  return inv;
}

export function applyHomography(h, x, y) {
  if (!h || !Number.isFinite(x) || !Number.isFinite(y)) return [0, 0];
  const d = h[6] * x + h[7] * y + h[8];
  if (!Number.isFinite(d) || Math.abs(d) < 1e-12) return [0, 0];
  const u = (h[0] * x + h[1] * y + h[2]) / d;
  const v = (h[3] * x + h[4] * y + h[5]) / d;
  return (Number.isFinite(u) && Number.isFinite(v)) ? [u, v] : [0, 0];
}

export function sampleRgbaAt(rgba, srcW, srcH, sx, sy, out, o, copyAlpha = false) {
  const maxX = srcW - 1, maxY = srcH - 1;
  sx = clamp(sx, 0, maxX); sy = clamp(sy, 0, maxY);
  const x0 = sx | 0, y0 = sy | 0, x1 = x0 < maxX ? x0 + 1 : maxX, y1 = y0 < maxY ? y0 + 1 : maxY;
  const fx = sx - x0, fy = sy - y0;
  const w00 = (1 - fx) * (1 - fy), w10 = fx * (1 - fy), w01 = (1 - fx) * fy, w11 = fx * fy;
  const i00 = (y0 * srcW + x0) * 4, i10 = (y0 * srcW + x1) * 4;
  const i01 = (y1 * srcW + x0) * 4, i11 = (y1 * srcW + x1) * 4;
  out[o] = (rgba[i00] * w00 + rgba[i10] * w10 + rgba[i01] * w01 + rgba[i11] * w11 + 0.5) | 0;
  out[o + 1] = (rgba[i00 + 1] * w00 + rgba[i10 + 1] * w10 + rgba[i01 + 1] * w01 + rgba[i11 + 1] * w11 + 0.5) | 0;
  out[o + 2] = (rgba[i00 + 2] * w00 + rgba[i10 + 2] * w10 + rgba[i01 + 2] * w01 + rgba[i11 + 2] * w11 + 0.5) | 0;
  out[o + 3] = copyAlpha ? ((rgba[i00 + 3] * w00 + rgba[i10 + 3] * w10 + rgba[i01 + 3] * w01 + rgba[i11 + 3] * w11 + 0.5) | 0) : 255;
}

export function warpPerspectiveRgba(rgba, srcW, srcH, dstToSrcH, dstW, dstH, borderReplicate = true, pixelCenter = false) {
  const out = new Uint8Array(dstW * dstH * 4);
  const [h0, h1, h2, h3, h4, h5, h6, h7, h8] = dstToSrcH;
  const maxX = srcW - 1, maxY = srcH - 1;
  const off = pixelCenter ? 0.5 : 0;
  for (let dy = 0; dy < dstH; dy++) {
    const py = dy + off;
    const rowOff = dy * dstW * 4, ay = h1 * py + h2, by = h4 * py + h5, cy = h7 * py + h8;
    for (let dx = 0; dx < dstW; dx++) {
      const px = dx + off;
      const denom = h6 * px + cy;
      if (!Number.isFinite(denom) || Math.abs(denom) < 1e-12) continue;
      const sx = (h0 * px + ay) / denom - off, sy = (h3 * px + by) / denom - off, o = rowOff + dx * 4;
      if (!Number.isFinite(sx) || !Number.isFinite(sy)) continue;
      if (!borderReplicate && (sx < 0 || sx > maxX || sy < 0 || sy > maxY)) { out[o + 3] = 255; continue; }
      sampleRgbaAt(rgba, srcW, srcH, sx, sy, out, o, false);
    }
  }
  return out;
}

export function resizeRgbaBilinear(rgba, srcW, srcH, dstW, dstH) {
  if (srcW === dstW && srcH === dstH) return rgba instanceof Uint8Array ? rgba : new Uint8Array(rgba);
  const out = new Uint8Array(dstW * dstH * 4);
  const xr = srcW / dstW, yr = srcH / dstH;
  for (let y = 0; y < dstH; y++) {
    const sy = (y + 0.5) * yr - 0.5, rowOff = y * dstW * 4;
    for (let x = 0; x < dstW; x++) sampleRgbaAt(rgba, srcW, srcH, (x + 0.5) * xr - 0.5, sy, out, rowOff + x * 4, false);
  }
  return out;
}

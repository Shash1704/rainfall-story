// Display smoothing for gridded layers. This is presentation only: every number the app
// states comes from the raw grid or a claim, never from these smoothed pixels.
//
// 1. NaN-aware Gaussian blur at native resolution (normalised convolution): each cell
//    becomes the weighted mean of the valid cells around it, and `cover` records the
//    share of kernel weight that fell on valid cells (≈1 inland, ≈0.5 at a coastline).
// 2. Bilinear upsampling by `factor`, interpolating the premultiplied sums so gaps never
//    bleed in as zeros.
// The coverage gives a soft, anti-aliased edge instead of a staircase of square cells.

import type { Grid } from "./grid";
import { rampRGB, type Ramp } from "./colors";

export type Field = Grid & { cover: Float32Array };

function kernel(sigma: number): Float32Array {
  const r = Math.max(1, Math.ceil(sigma * 2.5));
  const k = new Float32Array(2 * r + 1);
  let s = 0;
  for (let i = -r; i <= r; i++) s += k[i + r] = Math.exp(-(i * i) / (2 * sigma * sigma));
  for (let i = 0; i < k.length; i++) k[i] /= s;
  return k;
}

/** Separable blur of `num` (value·valid) and `den` (valid) in place-free buffers. */
function blur(g: Grid, sigma: number): { num: Float32Array; den: Float32Array } {
  const { nlat: h, nlon: w, values } = g;
  const n = w * h;
  const num0 = new Float32Array(n);
  const den0 = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const v = values[i];
    if (Number.isFinite(v)) {
      num0[i] = v;
      den0[i] = 1;
    }
  }
  if (sigma <= 0) return { num: num0, den: den0 };
  const k = kernel(sigma);
  const r = (k.length - 1) / 2;
  const numA = new Float32Array(n);
  const denA = new Float32Array(n);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      let a = 0;
      let b = 0;
      for (let t = -r; t <= r; t++) {
        const xx = x + t;
        if (xx < 0 || xx >= w) continue;
        const q = y * w + xx;
        a += k[t + r] * num0[q];
        b += k[t + r] * den0[q];
      }
      numA[y * w + x] = a;
      denA[y * w + x] = b;
    }
  const num = new Float32Array(n);
  const den = new Float32Array(n);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      let a = 0;
      let b = 0;
      for (let t = -r; t <= r; t++) {
        const yy = y + t;
        if (yy < 0 || yy >= h) continue;
        const q = yy * w + x;
        a += k[t + r] * numA[q];
        b += k[t + r] * denA[q];
      }
      num[y * w + x] = a;
      den[y * w + x] = b;
    }
  return { num, den };
}

const cache = new WeakMap<Grid, Map<string, Field>>();

/** Smoothed, upsampled copy of `g` covering exactly the same extent (cell edges). */
export function smoothGrid(g: Grid, factor = 4, sigma = 1.1): Field {
  const key = `${factor}:${sigma}`;
  const hit = cache.get(g)?.get(key);
  if (hit) return hit;
  const { num, den } = blur(g, sigma);
  const W = g.nlon * factor;
  const H = g.nlat * factor;
  const values = new Float32Array(W * H);
  const cover = new Float32Array(W * H);
  for (let oy = 0; oy < H; oy++) {
    const sy = Math.min(g.nlat - 1, Math.max(0, (oy + 0.5) / factor - 0.5));
    const y0 = Math.floor(sy);
    const y1 = Math.min(g.nlat - 1, y0 + 1);
    const fy = sy - y0;
    for (let ox = 0; ox < W; ox++) {
      const sx = Math.min(g.nlon - 1, Math.max(0, (ox + 0.5) / factor - 0.5));
      const x0 = Math.floor(sx);
      const x1 = Math.min(g.nlon - 1, x0 + 1);
      const fx = sx - x0;
      const w00 = (1 - fx) * (1 - fy);
      const w10 = fx * (1 - fy);
      const w01 = (1 - fx) * fy;
      const w11 = fx * fy;
      const a = w00 * num[y0 * g.nlon + x0] + w10 * num[y0 * g.nlon + x1] + w01 * num[y1 * g.nlon + x0] + w11 * num[y1 * g.nlon + x1];
      const b = w00 * den[y0 * g.nlon + x0] + w10 * den[y0 * g.nlon + x1] + w01 * den[y1 * g.nlon + x0] + w11 * den[y1 * g.nlon + x1];
      const o = oy * W + ox;
      cover[o] = b;
      values[o] = b > 1e-3 ? a / b : NaN;
    }
  }
  const out: Field = {
    nlat: H,
    nlon: W,
    dlat: g.dlat / factor,
    dlon: g.dlon / factor,
    lat0: g.lat0 - g.dlat / 2 + g.dlat / factor / 2,
    lon0: g.lon0 - g.dlon / 2 + g.dlon / factor / 2,
    values,
    cover,
  };
  if (!cache.has(g)) cache.set(g, new Map());
  cache.get(g)!.set(key, out);
  return out;
}

const smoothstep = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};

/** Soft coastline: coverage 0.2 → transparent, 0.55 → opaque. */
export const edgeAlpha = (cover: number) => smoothstep(0.2, 0.55, cover);

/** How strongly a value should tint: |v| for a ramp centred on 0, position for a sequential one. */
export function intensity(ramp: Ramp, v: number): number {
  const lo = ramp.stops[0];
  const hi = ramp.stops[ramp.stops.length - 1];
  if (lo < 0 && hi > 0) return Math.min(1, Math.abs(v) / Math.max(-lo, hi));
  return Math.min(1, Math.max(0, (v - lo) / (hi - lo)));
}

/** RGBA pixels for a field. `northUp` flips rows for canvas (row 0 = north). */
export function fieldRGBA(f: Field, ramp: Ramp, alpha: (v: number, cover: number) => number, northUp = false): Uint8ClampedArray<ArrayBuffer> {
  const px = new Uint8ClampedArray(f.nlat * f.nlon * 4);
  // 512-step colour lookup over the ramp's range (OKLab interpolation once, not per pixel)
  const N = 512;
  const lo = ramp.stops[0];
  const span = ramp.stops[ramp.stops.length - 1] - lo || 1;
  const lut = new Uint8Array(N * 3);
  for (let k = 0; k < N; k++) lut.set(rampRGB(ramp, lo + (span * k) / (N - 1)), k * 3);
  for (let y = 0; y < f.nlat; y++)
    for (let x = 0; x < f.nlon; x++) {
      const i = y * f.nlon + x;
      const v = f.values[i];
      if (!Number.isFinite(v)) continue;
      const a = alpha(v, f.cover[i]);
      if (a <= 0) continue;
      const k = Math.min(N - 1, Math.max(0, Math.round(((v - lo) / span) * (N - 1)))) * 3;
      const o = ((northUp ? f.nlat - 1 - y : y) * f.nlon + x) * 4;
      px[o] = lut[k];
      px[o + 1] = lut[k + 1];
      px[o + 2] = lut[k + 2];
      px[o + 3] = Math.round(a * 255);
    }
  return px;
}

const rampKey = (r: Ramp) => `${r.stops.join(",")}|${r.colors.join(",")}`;
const pixelCache = new WeakMap<Grid, Map<string, { f: Field; px: Uint8ClampedArray<ArrayBuffer> }>>();

/** Smoothed field + RGBA pixels for a layer, cached per (grid, ramp, style), so a re-render or a
 *  return to an earlier layer never recolours ~280k pixels again. */
export function layerPixels(
  g: Grid,
  ramp: Ramp,
  style: string,
  alpha: (v: number, cover: number) => number,
  opts: { factor?: number; sigma?: number; northUp?: boolean } = {},
): { f: Field; px: Uint8ClampedArray<ArrayBuffer> } {
  const { factor = 4, sigma = 1.1, northUp = false } = opts;
  const key = `${rampKey(ramp)}|${style}|${factor}|${sigma}|${northUp}`;
  let m = pixelCache.get(g);
  if (!m) pixelCache.set(g, (m = new Map()));
  let hit = m.get(key);
  if (!hit) {
    const f = smoothGrid(g, factor, sigma);
    hit = { f, px: fieldRGBA(f, ramp, alpha, northUp) };
    m.set(key, hit);
  }
  return hit;
}

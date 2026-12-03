// Colour ramps. Validated with the dataviz validator (ordinal arms, CVD-separated poles).
// Diverging = two hues + neutral grey midpoint; sequential = one hue light→dark.

import type { Category } from "./types";

export const INK = "#424242";
export const ACCENT = "#93b1c2";

export const CATEGORY_COLOR: Record<Category["code"], string> = {
  LE: "#2f6496",
  E: "#5a8db5",
  N: "#bfc5c9",
  D: "#d3a271",
  LD: "#b5763c",
  NR: "#8a4f22",
  ND: "#e4e8ea",
};

type RGB = [number, number, number];

function hexToRgb(h: string): RGB {
  const n = parseInt(h.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
const toLin = (c: number) => {
  c /= 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
};
const fromLin = (c: number) => {
  const v = c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055;
  return Math.round(Math.min(1, Math.max(0, v)) * 255);
};
function toOklab([r, g, b]: RGB): RGB {
  const [lr, lg, lb] = [toLin(r), toLin(g), toLin(b)];
  const l = Math.cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb);
  const m = Math.cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb);
  const s = Math.cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}
function fromOklab([L, a, b]: RGB): RGB {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    fromLin(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
    fromLin(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
    fromLin(-0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s),
  ];
}

export type Ramp = { stops: number[]; colors: string[] };

export function rampRGB(r: Ramp, v: number): RGB {
  const { stops, colors } = r;
  if (!Number.isFinite(v)) return [0, 0, 0];
  if (v <= stops[0]) return hexToRgb(colors[0]);
  if (v >= stops[stops.length - 1]) return hexToRgb(colors[colors.length - 1]);
  let i = 0;
  while (v > stops[i + 1]) i++;
  const t = (v - stops[i]) / (stops[i + 1] - stops[i]);
  const a = toOklab(hexToRgb(colors[i]));
  const b = toOklab(hexToRgb(colors[i + 1]));
  return fromOklab([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]);
}

export function rampCss(r: Ramp, v: number): string {
  const [R, G, B] = rampRGB(r, v);
  return `rgb(${R},${G},${B})`;
}

/** Departure from normal (%): dry browns ↔ neutral ↔ wet blues. */
export const DEPARTURE: Ramp = {
  stops: [-60, -35, -15, 0, 15, 35, 60],
  colors: ["#8a4f22", "#b5763c", "#d3a271", "#cdd2d5", "#93b1c2", "#5a8db5", "#2f6496"],
};

/** Agreement score 0–100: sequential slate-blue. */
export const AGREEMENT: Ramp = {
  stops: [0, 50, 75, 100],
  colors: ["#e7edf0", "#a9c1cf", "#5a8db5", "#2a4f75"],
};

/** Rain rate (mm/day) for the GPCP "rain clouds" layer — alpha only. */
export const RAIN_ALPHA = { lo: 3, hi: 15 };

export function divergingRampFor(maxAbs: number): Ramp {
  const s = DEPARTURE.stops.map((x) => (x / 60) * maxAbs);
  return { stops: s, colors: DEPARTURE.colors };
}

export function sequentialRamp(lo: number, hi: number): Ramp {
  return {
    stops: [lo, lo + (hi - lo) * 0.33, lo + (hi - lo) * 0.66, hi],
    colors: ["#e7edf0", "#a9c1cf", "#5a8db5", "#2a4f75"],
  };
}

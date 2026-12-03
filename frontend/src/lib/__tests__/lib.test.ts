import { describe, expect, it } from "vitest";
import { CATEGORY_COLOR, DEPARTURE, rampRGB } from "../colors";
import { fmt, signed } from "../format";
import { decodeGrid, gridValueAt } from "../grid";

function encode(values: number[][], lat0 = 6.5, lon0 = 66.5, d = 0.25): ArrayBuffer {
  // mirror of backend/rainfall/api/grid.py encode()
  const nlat = values.length;
  const nlon = values[0].length;
  const flat = values.flat();
  const finite = flat.filter((v) => Number.isFinite(v));
  const vmax = finite.length ? Math.max(...finite.map(Math.abs)) : 1;
  const scale = Math.max(vmax / 32000, 1e-6);
  const buf = new ArrayBuffer(40 + nlat * nlon * 2);
  const dv = new DataView(buf);
  "RGRD".split("").forEach((c, i) => dv.setUint8(i, c.charCodeAt(0)));
  dv.setUint32(4, 1, true);
  dv.setUint32(8, nlat, true);
  dv.setUint32(12, nlon, true);
  [lat0, lon0, d, d, scale, 0].forEach((v, i) => dv.setFloat32(16 + i * 4, v, true));
  flat.forEach((v, i) => dv.setInt16(40 + i * 2, Number.isFinite(v) ? Math.round(v / scale) : -32768, true));
  return buf;
}

describe("grid decoder", () => {
  it("round-trips values and no-data", () => {
    const g = decodeGrid(encode([[1.5, NaN], [-3, 100]]));
    expect(g.nlat).toBe(2);
    expect(g.values[0]).toBeCloseTo(1.5, 2);
    expect(Number.isNaN(g.values[1])).toBe(true);
    expect(g.values[3]).toBeCloseTo(100, 1);
    expect(gridValueAt(g, 6.75, 66.5)).toBeCloseTo(-3, 2);
    expect(Number.isNaN(gridValueAt(g, 40, 66.5))).toBe(true);
  });
  it("rejects a bad header", () => {
    expect(() => decodeGrid(new ArrayBuffer(48))).toThrow();
  });
});

describe("colour ramps", () => {
  it("diverging ramp ends on its poles and is grey in the middle", () => {
    expect(rampRGB(DEPARTURE, -500)).toEqual([0x8a, 0x4f, 0x22]);
    expect(rampRGB(DEPARTURE, 500)).toEqual([0x2f, 0x64, 0x96]);
    const [r, g, b] = rampRGB(DEPARTURE, 0);
    expect(Math.max(r, g, b) - Math.min(r, g, b)).toBeLessThan(12);
  });
  it("has a colour for every IMD category", () => {
    expect(Object.keys(CATEGORY_COLOR).sort()).toEqual(["D", "E", "LD", "LE", "N", "ND", "NR"]);
  });
});

describe("format", () => {
  it("never invents a number for missing values", () => {
    expect(fmt(null)).toBe("—");
    expect(fmt(NaN)).toBe("—");
    expect(signed(undefined)).toBe("—");
    expect(signed(-1.25, 1)).toBe("−1.3");
  });
});

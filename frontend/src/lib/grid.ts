// Decoder for the backend's RGRD binary grid format (backend/rainfall/api/grid.py).

export type Grid = {
  nlat: number;
  nlon: number;
  lat0: number;
  lon0: number;
  dlat: number;
  dlon: number;
  values: Float32Array; // row-major, lat ascending; NaN = no data
};

export function decodeGrid(buf: ArrayBuffer): Grid {
  const dv = new DataView(buf);
  const magic = String.fromCharCode(dv.getUint8(0), dv.getUint8(1), dv.getUint8(2), dv.getUint8(3));
  if (magic !== "RGRD") throw new Error("bad grid magic");
  const nlat = dv.getUint32(8, true);
  const nlon = dv.getUint32(12, true);
  const lat0 = dv.getFloat32(16, true);
  const lon0 = dv.getFloat32(20, true);
  const dlat = dv.getFloat32(24, true);
  const dlon = dv.getFloat32(28, true);
  const scale = dv.getFloat32(32, true);
  const offset = dv.getFloat32(36, true);
  const q = new Int16Array(buf.slice(40));
  const values = new Float32Array(q.length);
  for (let i = 0; i < q.length; i++) values[i] = q[i] === -32768 ? NaN : q[i] * scale + offset;
  return { nlat, nlon, lat0, lon0, dlat, dlon, values };
}

export function gridValueAt(g: Grid, lat: number, lon: number): number {
  const i = Math.round((lat - g.lat0) / g.dlat);
  let lon2 = lon;
  if (g.lon0 >= 0 && lon2 < 0) lon2 += 360;
  const j = Math.round((lon2 - g.lon0) / g.dlon);
  if (i < 0 || i >= g.nlat || j < 0 || j >= g.nlon) return NaN;
  return g.values[i * g.nlon + j];
}

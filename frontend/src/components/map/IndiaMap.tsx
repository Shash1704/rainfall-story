"use client";

import { geoContains, geoEquirectangular, geoPath, type GeoPermissibleObjects } from "d3-geo";
import { useEffect, useMemo, useRef, useState } from "react";
import { rampRGB, type Ramp } from "@/lib/colors";
import { fmt } from "@/lib/format";
import type { Grid } from "@/lib/grid";
import { gridValueAt } from "@/lib/grid";
import { useSize } from "@/components/charts/useSize";
import { Pill } from "@/components/charts/Tooltip";

export type Boundaries = { type: "FeatureCollection"; features: { id: string; properties: { id: string; name: string; kind: string }; geometry: unknown }[] };

/** Flat map: grid cells + state outlines. Click selects a state; hover reads the cell value. */
export function IndiaMap({
  grid,
  ramp,
  boundaries,
  selected,
  onSelect,
  units,
}: {
  grid: Grid | null;
  ramp: Ramp;
  boundaries: Boundaries | null;
  selected: string | null;
  onSelect: (id: string) => void;
  units: string;
}) {
  const [wrap, { width, height }] = useSize<HTMLDivElement>();
  const canvas = useRef<HTMLCanvasElement>(null);
  const [hover, setHover] = useState<{ x: number; y: number; text: string } | null>(null);
  const proj = useMemo(() => {
    const p = geoEquirectangular();
    const india = boundaries?.features.find((f) => f.id === "india");
    if (india && width && height) p.fitExtent([[24, 24], [width - 24, height - 24]], india as unknown as GeoPermissibleObjects);
    return p;
  }, [boundaries, width, height]);
  useEffect(() => {
    const c = canvas.current;
    if (!c || !width || !height) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = width * dpr;
    c.height = height * dpr;
    const ctx = c.getContext("2d")!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);
    if (grid) {
      for (let i = 0; i < grid.nlat; i++)
        for (let j = 0; j < grid.nlon; j++) {
          const v = grid.values[i * grid.nlon + j];
          if (!Number.isFinite(v)) continue;
          const lat = grid.lat0 + i * grid.dlat;
          const lon = grid.lon0 + j * grid.dlon;
          const a = proj([lon - grid.dlon / 2, lat + grid.dlat / 2]);
          const b = proj([lon + grid.dlon / 2, lat - grid.dlat / 2]);
          if (!a || !b) continue;
          const [r, g, bb] = rampRGB(ramp, v);
          ctx.fillStyle = `rgb(${r},${g},${bb})`;
          ctx.fillRect(a[0], a[1], b[0] - a[0] + 0.6, b[1] - a[1] + 0.6);
        }
    }
    if (boundaries) {
      const path = geoPath(proj, ctx);
      for (const f of boundaries.features) {
        ctx.beginPath();
        path(f as unknown as GeoPermissibleObjects);
        const isSel = f.id === selected;
        ctx.lineWidth = isSel ? 2 : f.properties.kind === "country" ? 1.2 : 0.6;
        ctx.strokeStyle = isSel ? "#424242" : "rgba(66,66,66,.45)";
        ctx.stroke();
      }
    }
  }, [grid, ramp, boundaries, proj, width, height, selected]);
  const pick = (e: React.MouseEvent) => {
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
    const ll = proj.invert?.([e.clientX - r.left, e.clientY - r.top]);
    return ll ? { lon: ll[0], lat: ll[1], x: e.clientX - r.left, y: e.clientY - r.top } : null;
  };
  return (
    <div ref={wrap} className="relative h-full w-full">
      <canvas
        ref={canvas}
        className="h-full w-full cursor-crosshair"
        role="img"
        aria-label="Map of India showing the selected layer by 0.25° cell, with state outlines"
        onMouseMove={(e) => {
          const p = pick(e);
          if (!p || !grid) return setHover(null);
          const v = gridValueAt(grid, p.lat, p.lon);
          const st = boundaries?.features.find((f) => f.properties.kind === "state" && geoContains(f as unknown as GeoPermissibleObjects, [p.lon, p.lat]));
          setHover(Number.isFinite(v) ? { x: p.x, y: p.y, text: `${st ? st.properties.name + " · " : ""}${p.lat.toFixed(2)}°N ${p.lon.toFixed(2)}°E: ${fmt(v, 1)} ${units}` } : null);
        }}
        onMouseLeave={() => setHover(null)}
        onClick={(e) => {
          const p = pick(e);
          if (!p || !boundaries) return;
          const st = boundaries.features.find((f) => f.properties.kind === "state" && geoContains(f as unknown as GeoPermissibleObjects, [p.lon, p.lat]));
          if (st) onSelect(st.id);
        }}
      />
      {hover ? <Pill x={hover.x} y={hover.y}>{hover.text}</Pill> : null}
    </div>
  );
}

"use client";

import { geoContains, geoEquirectangular, geoPath, type GeoPermissibleObjects } from "d3-geo";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Ramp } from "@/lib/colors";
import { fmt } from "@/lib/format";
import type { Grid } from "@/lib/grid";
import { gridValueAt } from "@/lib/grid";
import { edgeAlpha, layerPixels } from "@/lib/smooth";
import { useSize } from "@/components/charts/useSize";
import { Pill } from "@/components/charts/Tooltip";

export type Boundaries = { type: "FeatureCollection"; features: { id: string; properties: { id: string; name: string; kind: string }; geometry: unknown }[] };

const images = new WeakMap<Uint8ClampedArray, HTMLCanvasElement>();
/** The smoothed layer as an offscreen canvas, cached per (grid, ramp): selecting a state or
 *  resizing only redraws, it never recolours the pixels again. */
function layerImage(grid: Grid, ramp: Ramp): HTMLCanvasElement {
  const { f, px } = layerPixels(grid, ramp, "map", (_, c) => edgeAlpha(c), { northUp: true });
  let off = images.get(px);
  if (!off) {
    off = document.createElement("canvas");
    off.width = f.nlon;
    off.height = f.nlat;
    off.getContext("2d")!.putImageData(new ImageData(px, f.nlon, f.nlat), 0, 0);
    images.set(px, off);
  }
  return off;
}

type Feature = Boundaries["features"][number];
const bboxes = new WeakMap<Feature, [number, number, number, number]>();
/** Lon/lat bounding box of a feature (cached), to skip most point-in-polygon tests on hover. */
function bbox(f: Feature): [number, number, number, number] {
  let b = bboxes.get(f);
  if (!b) {
    b = [Infinity, Infinity, -Infinity, -Infinity];
    const walk = (c: unknown): void => {
      if (Array.isArray(c) && typeof c[0] === "number") {
        const [x, y] = c as number[];
        b![0] = Math.min(b![0], x); b![1] = Math.min(b![1], y); b![2] = Math.max(b![2], x); b![3] = Math.max(b![3], y);
      } else if (Array.isArray(c)) c.forEach(walk);
    };
    walk((f.geometry as { coordinates?: unknown }).coordinates);
    bboxes.set(f, b);
  }
  return b;
}
function stateAt(boundaries: Boundaries | null, lon: number, lat: number): Feature | undefined {
  return boundaries?.features.find((f) => {
    if (f.properties.kind !== "state") return false;
    const b = bbox(f);
    return lon >= b[0] && lon <= b[2] && lat >= b[1] && lat <= b[3] && geoContains(f as unknown as GeoPermissibleObjects, [lon, lat]);
  });
}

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
  const raf = useRef(0);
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
      // Smoothed image of the grid (display only; hover reads the raw cell below),
      // drawn into the grid's projected extent and clipped to India's outline.
      const off = layerImage(grid, ramp);
      const lonW = grid.lon0 - grid.dlon / 2;
      const latS = grid.lat0 - grid.dlat / 2;
      const a = proj([lonW, latS + grid.nlat * grid.dlat]);
      const b = proj([lonW + grid.nlon * grid.dlon, latS]);
      const india = boundaries?.features.find((x) => x.id === "india");
      if (a && b) {
        ctx.save();
        if (india) {
          ctx.beginPath();
          geoPath(proj, ctx)(india as unknown as GeoPermissibleObjects);
          ctx.clip();
        }
        ctx.imageSmoothingEnabled = true;
        ctx.imageSmoothingQuality = "high";
        ctx.drawImage(off, a[0], a[1], b[0] - a[0], b[1] - a[1]);
        ctx.restore();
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
          // at most one hover lookup per frame
          const p = pick(e);
          cancelAnimationFrame(raf.current);
          raf.current = requestAnimationFrame(() => {
            if (!p || !grid) return setHover(null);
            const v = gridValueAt(grid, p.lat, p.lon);
            const st = Number.isFinite(v) ? stateAt(boundaries, p.lon, p.lat) : undefined;
            setHover(Number.isFinite(v) ? { x: p.x, y: p.y, text: `${st ? st.properties.name + " · " : ""}${p.lat.toFixed(2)}°N ${p.lon.toFixed(2)}°E: ${fmt(v, 1)} ${units}` } : null);
          });
        }}
        onMouseLeave={() => {
          cancelAnimationFrame(raf.current);
          setHover(null);
        }}
        onClick={(e) => {
          const p = pick(e);
          if (!p || !boundaries) return;
          const st = stateAt(boundaries, p.lon, p.lat);
          if (st) onSelect(st.id);
        }}
      />
      {hover ? <Pill x={hover.x} y={hover.y}>{hover.text}</Pill> : null}
    </div>
  );
}

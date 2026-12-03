"use client";

import { useEffect, useRef } from "react";
import type { Ramp } from "@/lib/colors";
import { rampRGB } from "@/lib/colors";
import type { Grid } from "@/lib/grid";

/** Pixel thumbnail of an India-grid layer (one pixel per 0.25° cell, scaled). */
export function MiniMap({ grid, ramp, className, label }: { grid: Grid | null; ramp: Ramp; className?: string; label: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    if (!c || !grid) return;
    c.width = grid.nlon;
    c.height = grid.nlat;
    const ctx = c.getContext("2d")!;
    const img = ctx.createImageData(grid.nlon, grid.nlat);
    for (let i = 0; i < grid.nlat; i++)
      for (let j = 0; j < grid.nlon; j++) {
        const v = grid.values[i * grid.nlon + j];
        const k = ((grid.nlat - 1 - i) * grid.nlon + j) * 4; // flip: north up
        if (!Number.isFinite(v)) continue;
        const [r, g, b] = rampRGB(ramp, v);
        img.data.set([r, g, b, 255], k);
      }
    ctx.putImageData(img, 0, 0);
  }, [grid, ramp]);
  return <canvas ref={ref} role="img" aria-label={label} className={className} style={{ imageRendering: "pixelated" }} />;
}

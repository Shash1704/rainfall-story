"use client";

import { useEffect, useRef } from "react";
import type { Ramp } from "@/lib/colors";
import { edgeAlpha, fieldRGBA, smoothGrid } from "@/lib/smooth";
import type { Grid } from "@/lib/grid";

/** Smoothed thumbnail of an India-grid layer (display only). */
export function MiniMap({ grid, ramp, className, label }: { grid: Grid | null; ramp: Ramp; className?: string; label: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    if (!c || !grid) return;
    const f = smoothGrid(grid, 2, 0.9);
    c.width = f.nlon;
    c.height = f.nlat;
    c.getContext("2d")!.putImageData(new ImageData(fieldRGBA(f, ramp, (_, cv) => edgeAlpha(cv), true), f.nlon, f.nlat), 0, 0);
  }, [grid, ramp]);
  return <canvas ref={ref} role="img" aria-label={label} className={className} />;
}

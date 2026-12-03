"use client";

import { scaleLinear } from "@visx/scale";
import { useState } from "react";
import { fmt } from "@/lib/format";
import { Pill } from "./Tooltip";
import { useSize } from "./useSize";

/** Long-record line with soft area, optional reference line, highlighted point with a pill. */
export function LineArea({
  x: xs,
  y: ys,
  height = 70,
  highlight,
  reference,
  label,
  unit = "mm",
}: {
  x: number[];
  y: (number | null)[];
  height?: number;
  highlight?: { x: number; y: number; text: string };
  reference?: { y: number; label: string };
  label: string;
  unit?: string;
}) {
  const [ref, { width }] = useSize<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const vals = ys.filter((v): v is number => v !== null);
  const all = highlight ? [...vals, highlight.y] : vals;
  const xsc = scaleLinear({ domain: [Math.min(...xs, highlight?.x ?? Infinity), Math.max(...xs, highlight?.x ?? -Infinity)], range: [4, width - 4] });
  const ysc = scaleLinear({ domain: [Math.min(...all) * 0.95, Math.max(...all) * 1.03], range: [height - 6, 8] });
  const pts = xs.map((xv, i) => [xsc(xv), ys[i] === null ? null : ysc(ys[i] as number)] as const);
  let d = "";
  pts.forEach(([px, py], i) => {
    if (py === null) return;
    d += `${d && pts[i - 1]?.[1] !== null ? "L" : "M"}${px},${py}`;
  });
  const area = `${d}L${pts[pts.length - 1][0]},${height}L${pts[0][0]},${height}Z`;
  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const xv = xsc.invert(e.clientX - r.left);
    let best = 0;
    xs.forEach((v, i) => Math.abs(v - xv) < Math.abs(xs[best] - xv) && (best = i));
    setHover(best);
  };
  return (
    <div ref={ref} className="relative w-full" style={{ height }}>
      {width > 0 && vals.length ? (
        <svg width={width} height={height} role="img" aria-label={label} onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
          <defs>
            <linearGradient id="la-grad" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" stopColor="#93b1c2" stopOpacity={0.45} />
              <stop offset="1" stopColor="#93b1c2" stopOpacity={0} />
            </linearGradient>
          </defs>
          <path d={area} fill="url(#la-grad)" />
          {reference ? <line x1={0} x2={width} y1={ysc(reference.y)} y2={ysc(reference.y)} stroke="#8c9296" strokeDasharray="2 4" /> : null}
          <path d={d} fill="none" stroke="#7d97a6" strokeWidth={1.5} />
          {hover !== null && ys[hover] !== null ? (
            <>
              <line x1={xsc(xs[hover])} x2={xsc(xs[hover])} y1={0} y2={height} stroke="#424242" strokeOpacity={0.25} />
              <circle cx={xsc(xs[hover])} cy={ysc(ys[hover] as number)} r={4} fill="#424242" stroke="#fff" strokeWidth={2} />
            </>
          ) : null}
          {highlight ? <circle cx={xsc(highlight.x)} cy={ysc(highlight.y)} r={4.5} fill="#424242" stroke="#fff" strokeWidth={2} /> : null}
        </svg>
      ) : null}
      {width > 0 && hover !== null && ys[hover] !== null ? (
        <Pill x={xsc(xs[hover])} y={ysc(ys[hover] as number)}>
          {xs[hover]}: {fmt(ys[hover], 0)} {unit}
        </Pill>
      ) : width > 0 && highlight ? (
        <Pill x={Math.min(Math.max(xsc(highlight.x), 40), width - 40)} y={ysc(highlight.y)}>
          {highlight.text}
        </Pill>
      ) : null}
    </div>
  );
}

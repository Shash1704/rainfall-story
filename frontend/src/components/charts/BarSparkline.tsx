"use client";

import { scaleBand, scaleLinear } from "@visx/scale";
import { useMemo, useState } from "react";
import { dateLabel, fmt, MONTHS } from "@/lib/format";
import { Pill } from "./Tooltip";
import { useSize } from "./useSize";

/** Daily rainfall bars against the daily normal (line). Bars above normal are darker. */
export function BarSparkline({
  dates,
  values,
  normal,
  height = 96,
  label,
}: {
  dates: string[];
  values: (number | null)[];
  normal: number[];
  height?: number;
  label: string;
}) {
  const [ref, { width }] = useSize<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const padB = 18;
  const x = useMemo(() => scaleBand({ domain: dates.map((_, i) => i), range: [0, width], paddingInner: 0.35 }), [dates, width]);
  const max = Math.max(1, ...values.map((v) => v ?? 0), ...normal);
  const y = scaleLinear({ domain: [0, max], range: [height - padB, 4], nice: true });
  const bw = Math.max(1, x.bandwidth());
  const monthStarts = dates.map((d, i) => [d, i] as const).filter(([d]) => d.endsWith("-01") || d === dates[0]);
  const linePath = normal.map((v, i) => `${i ? "L" : "M"}${(x(i) ?? 0) + bw / 2},${y(v)}`).join("");
  return (
    <div ref={ref} className="relative w-full" style={{ height }}>
      {width > 0 ? (
        <svg width={width} height={height} role="img" aria-label={label} onMouseLeave={() => setHover(null)}>
          {values.map((v, i) => {
            if (v === null) return null;
            const above = v >= normal[i];
            const h = Math.max(1, height - padB - y(v));
            return (
              <rect
                key={i}
                x={x(i)}
                y={height - padB - h}
                width={bw}
                height={h}
                rx={Math.min(2, bw / 2)}
                fill={above ? "#5a8db5" : "#b9cdd8"}
                opacity={hover === null || hover === i ? 1 : 0.55}
              />
            );
          })}
          <path d={linePath} fill="none" stroke="#424242" strokeWidth={1.25} strokeDasharray="3 3" opacity={0.7} />
          {monthStarts.map(([d, i]) => (
            <text key={d} x={(x(i) ?? 0) + 1} y={height - 4} fontSize={10.5} fill="#8c9296">
              {MONTHS[Number(d.slice(5, 7)) - 1]}
            </text>
          ))}
          {/* hit targets wider than marks */}
          {values.map((_, i) => (
            <rect key={`h${i}`} x={(x(i) ?? 0) - 1} y={0} width={bw + 2} height={height - padB} fill="transparent" onMouseEnter={() => setHover(i)} />
          ))}
        </svg>
      ) : null}
      {hover !== null && values[hover] !== null ? (
        <Pill x={(x(hover) ?? 0) + bw / 2} y={y(Math.max(values[hover] ?? 0, normal[hover]))}>
          {dateLabel(dates[hover])}: {fmt(values[hover], 1)} mm · normal {fmt(normal[hover], 1)}
        </Pill>
      ) : null}
    </div>
  );
}

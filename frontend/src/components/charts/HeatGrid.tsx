"use client";

import { useState } from "react";
import { DEPARTURE, rampCss } from "@/lib/colors";
import { MONTHS, signed } from "@/lib/format";

/** Year × month departure grid (% of the 1991–2020 monthly normal). */
export function HeatGrid({
  years,
  values,
  provisional = [],
  label,
  baseline,
}: {
  years: number[];
  values: (number | null)[][];
  provisional?: string[];
  label: string;
  baseline: [number, number];
}) {
  const [hover, setHover] = useState<{ y: number; m: number } | null>(null);
  const cell = 9;
  const h = years.length * (cell + 1);
  return (
    <figure className="relative">
      <div className="overflow-x-auto">
        <svg width={12 * (cell + 3) + 34} height={h + 16} role="img" aria-label={label} onMouseLeave={() => setHover(null)}>
          {MONTHS.map((m, j) => (
            <text key={m} x={34 + j * (cell + 3) + cell / 2} y={10} fontSize={9} textAnchor="middle" fill="#8c9296">{m[0]}</text>
          ))}
          {years.map((y, i) =>
            values[i].map((v, j) => (
              <rect
                key={`${y}-${j}`}
                x={34 + j * (cell + 3)}
                y={14 + i * (cell + 1)}
                width={cell + 2}
                height={cell}
                rx={2}
                fill={v === null ? "#eef1f3" : rampCss(DEPARTURE, v)}
                stroke={provisional.includes(`${y}-${String(j + 1).padStart(2, "0")}`) ? "#b5763c" : "none"}
                onMouseEnter={() => setHover({ y: i, m: j })}
              />
            )),
          )}
          {years.filter((y) => y % 10 === 0).map((y) => (
            <text key={`l${y}`} x={0} y={14 + years.indexOf(y) * (cell + 1) + cell - 1} fontSize={9.5} fill="#8c9296">{y}</text>
          ))}
        </svg>
      </div>
      {hover ? (
        <figcaption className="mt-2 text-[12px] text-ink tabular" aria-live="polite">
          {MONTHS[hover.m]} {years[hover.y]}: {values[hover.y][hover.m] === null ? "no value" : `${signed(values[hover.y][hover.m], 0)}% vs normal`}
        </figcaption>
      ) : (
        <figcaption className="mt-2 text-[12px] text-ink-faint">Hover a cell · brown = drier, blue = wetter than the {baseline[0]}–{baseline[1]} normal</figcaption>
      )}
    </figure>
  );
}

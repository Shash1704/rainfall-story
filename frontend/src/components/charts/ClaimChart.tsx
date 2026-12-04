"use client";

import { scaleBand, scaleLinear } from "@visx/scale";
import { useState, type ReactNode } from "react";
import { apiUrl, useApi } from "@/lib/api";
import { fmt, signed } from "@/lib/format";
import type { Claim } from "@/lib/types";
import { Skeleton, SourceUnavailableNote } from "@/components/ui/primitives";
import { Pill } from "./Tooltip";
import { useSize } from "./useSize";

// Validated categorical slots (dataviz validator, all-pairs for the first three).
export const SOURCE_COLOR: Record<string, string> = {
  imd: "#2f6fb0",
  chirps_v3: "#c46f2a",
  merra2: "#1f9a86",
  gpcp: "#a33f6b",
};
const SOURCE_LABEL: Record<string, string> = { imd: "IMD", chirps_v3: "CHIRPS v3", merra2: "MERRA-2", gpcp: "GPCP v2.3" };
const MUTED = "#b9cdd8";
const STRONG = "#424242";

type Row = Record<string, number | string | boolean | null>;
const num = (v: unknown) => (typeof v === "number" ? v : v === null || v === undefined || v === "" ? null : Number(v));

function Frame({ height, children, label, onLeave }: { height: number; children: (w: number, h: number) => ReactNode; label: string; onLeave?: () => void }) {
  const [ref, { width }] = useSize<HTMLDivElement>();
  return (
    <div ref={ref} className="relative w-full" style={{ height }}>
      {width > 0 ? (
        <svg width={width} height={height} role="img" aria-label={label} onMouseLeave={onLeave} className="overflow-visible">
          {children(width, height)}
        </svg>
      ) : null}
    </div>
  );
}

function YearAxis({ x, years, h }: { x: (v: number) => number; years: number[]; h: number }) {
  const lo = Math.min(...years);
  const hi = Math.max(...years);
  const step = hi - lo > 80 ? 25 : hi - lo > 30 ? 10 : 5;
  const ticks = [];
  for (let y = Math.ceil(lo / step) * step; y <= hi; y += step) ticks.push(y);
  return (
    <g>
      {ticks.map((t) => (
        <text key={t} x={x(t)} y={h - 2} fontSize={10} textAnchor="middle" fill="#5b6064">
          {t}
        </text>
      ))}
    </g>
  );
}

function Bars({ rows, c, rank = false }: { rows: Row[]; c: Claim; rank?: boolean }) {
  const [hover, setHover] = useState<number | null>(null);
  const hl = num(c.chart.highlight);
  const ref = num(c.chart.reference);
  const data = rows.map((r) => ({ year: Number(r.year), v: num(r.jjas_total_mm) ?? 0, prov: !!r.provisional }));
  if (rank) data.sort((a, b) => a.v - b.v);
  const H = 170;
  return (
    <div className="relative">
      <Frame height={H} label={rank ? "Every season sorted from driest to wettest; this year highlighted" : "Season totals by year, baseline years and this year"} onLeave={() => setHover(null)}>
        {(w) => {
          const x = scaleBand({ domain: data.map((_, i) => i), range: [0, w], paddingInner: rank ? 0.15 : 0.3 });
          const y = scaleLinear({ domain: [0, Math.max(...data.map((d) => d.v), ref ?? 0) * 1.05], range: [H - 16, 6] });
          return (
            <g>
              {data.map((d, i) => (
                <rect
                  key={d.year}
                  x={x(i)}
                  y={y(d.v)}
                  width={x.bandwidth()}
                  height={Math.max(1, H - 16 - y(d.v))}
                  rx={Math.min(3, x.bandwidth() / 2)}
                  fill={d.year === hl ? STRONG : MUTED}
                  onMouseEnter={() => setHover(i)}
                />
              ))}
              {ref !== null ? <line x1={0} x2={w} y1={y(ref)} y2={y(ref)} stroke={STRONG} strokeDasharray="3 4" strokeOpacity={0.6} /> : null}
              {ref !== null ? (
                <text x={w} y={y(ref) - 4} fontSize={10.5} textAnchor="end" fill="#55595c">
                  normal
                </text>
              ) : null}
              {!rank ? (
                <>
                  <text x={x(0)} y={H - 2} fontSize={10} fill="#5b6064">{data[0]?.year}</text>
                  <text x={(x(data.length - 1) ?? 0) + x.bandwidth()} y={H - 2} fontSize={10} textAnchor="end" fill="#5b6064">{data[data.length - 1]?.year}</text>
                </>
              ) : (
                <>
                  <text x={0} y={H - 2} fontSize={10} fill="#5b6064">driest</text>
                  <text x={w} y={H - 2} fontSize={10} textAnchor="end" fill="#5b6064">wettest</text>
                </>
              )}
            </g>
          );
        }}
      </Frame>
      {hover !== null ? (
        <div className="mt-1 text-[12px] text-ink tabular" aria-live="polite">
          {data[hover].year}: {fmt(data[hover].v, 1)} mm{data[hover].prov ? " (provisional)" : ""}
        </div>
      ) : null}
    </div>
  );
}

function Lines({
  series,
  height = 170,
  fit,
  label,
  unit,
  refLine,
}: {
  series: { key: string; label: string; color: string; pts: { x: number; y: number | null }[] }[];
  height?: number;
  fit?: { slope_per_year: number; intercept: number };
  label: string;
  unit: string;
  refLine?: number;
}) {
  const [hx, setHx] = useState<number | null>(null);
  const xs = series.flatMap((s) => s.pts.map((p) => p.x));
  const ys = series.flatMap((s) => s.pts.map((p) => p.y).filter((v): v is number => v !== null));
  const [ref, { width }] = useSize<HTMLDivElement>();
  const H = height;
  const x = scaleLinear({ domain: [Math.min(...xs), Math.max(...xs)], range: [28, Math.max(30, width - 6)] });
  const lo = Math.min(...ys, refLine ?? Infinity);
  const hi = Math.max(...ys, refLine ?? -Infinity);
  const pad = (hi - lo) * 0.08 || 1;
  const y = scaleLinear({ domain: [lo - pad, hi + pad], range: [H - 18, 6], nice: true });
  const path = (pts: { x: number; y: number | null }[]) => {
    let d = "";
    let pen = false;
    for (const p of pts) {
      if (p.y === null) {
        pen = false;
        continue;
      }
      d += `${pen ? "L" : "M"}${x(p.x)},${y(p.y)}`;
      pen = true;
    }
    return d;
  };
  const yt = y.ticks(3);
  return (
    <div ref={ref} className="relative w-full" style={{ height: H }}>
      {width > 0 ? (
        <svg
          width={width}
          height={H}
          role="img"
          aria-label={label}
          onMouseMove={(e) => {
            const r = e.currentTarget.getBoundingClientRect();
            setHx(Math.round(x.invert(e.clientX - r.left)));
          }}
          onMouseLeave={() => setHx(null)}
        >
          {yt.map((t) => (
            <g key={t}>
              <line x1={28} x2={width} y1={y(t)} y2={y(t)} stroke="#424242" strokeOpacity={0.07} />
              <text x={0} y={y(t) + 3} fontSize={10} fill="#5b6064">{fmt(t, 0)}</text>
            </g>
          ))}
          {refLine !== undefined ? <line x1={28} x2={width} y1={y(refLine)} y2={y(refLine)} stroke="#424242" strokeOpacity={0.45} strokeDasharray="3 4" /> : null}
          {series.map((s) => (
            <path key={s.key} d={path(s.pts)} fill="none" stroke={s.color} strokeWidth={series.length > 1 ? 1.6 : 1.4} strokeOpacity={0.95} />
          ))}
          {fit ? (
            <line
              x1={x(Math.min(...xs))}
              x2={x(Math.max(...xs))}
              y1={y(fit.intercept + fit.slope_per_year * Math.min(...xs))}
              y2={y(fit.intercept + fit.slope_per_year * Math.max(...xs))}
              stroke={STRONG}
              strokeWidth={2}
            />
          ) : null}
          <YearAxis x={x} years={xs} h={H} />
          {hx !== null ? <line x1={x(hx)} x2={x(hx)} y1={0} y2={H - 16} stroke="#424242" strokeOpacity={0.25} /> : null}
        </svg>
      ) : null}
      {hx !== null && width > 0 ? (
        <Pill x={Math.min(Math.max(x(hx), 80), width - 80)} y={4}>
          {hx}:{" "}
          {series
            .map((s) => {
              const p = s.pts.find((q) => q.x === hx);
              return `${series.length > 1 ? s.label + " " : ""}${p && p.y !== null ? fmt(p.y, unit === "days" ? 0 : 1) : "—"}`;
            })
            .join(" · ")}{" "}
          {unit}
        </Pill>
      ) : null}
      {series.length > 1 ? (
        <div className="mt-1 flex flex-wrap gap-3 text-[11.5px] text-ink-soft">
          {series.map((s) => (
            <span key={s.key} className="inline-flex items-center gap-1.5">
              <span className="h-[3px] w-4 rounded-full" style={{ background: s.color }} />
              {s.label}
            </span>
          ))}
          {fit ? (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-[3px] w-4 rounded-full bg-ink" />
              Sen&apos;s slope
            </span>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function SourcesBars({ rows }: { rows: Row[] }) {
  const max = Math.max(150, ...rows.map((r) => num(r.pct_of_normal) ?? 0));
  return (
    <div className="space-y-2.5" role="list" aria-label="Percent of normal by dataset">
      {rows.map((r) => {
        const v = num(r.pct_of_normal) ?? 0;
        const s = String(r.source);
        return (
          <div key={s} role="listitem" className="grid grid-cols-[86px_1fr_56px] items-center gap-3 text-[12.5px]">
            <span className="inline-flex items-center gap-1.5 font-medium text-ink">
              <span className="h-2 w-2 rounded-full" style={{ background: SOURCE_COLOR[s] }} />
              {SOURCE_LABEL[s] ?? s}
            </span>
            <div className="relative h-3 rounded-full bg-surface-2">
              <div className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${(v / max) * 100}%`, background: SOURCE_COLOR[s] }} />
              <div className="absolute -top-1 bottom-[-4px] w-px bg-ink/50" style={{ left: `${(100 / max) * 100}%` }} title="normal" />
            </div>
            <span className="text-right text-ink tabular">{fmt(v, 1)}%</span>
          </div>
        );
      })}
      <div className="text-[11px] text-ink-faint">Line = normal (100%) for each dataset&apos;s own 1991–2020 mean.</div>
    </div>
  );
}

function Composite({ rows, c }: { rows: Row[]; c: Claim }) {
  const phase = String(c.values.phase);
  const [hover, setHover] = useState<Row | null>(null);
  const data = rows.map((r) => ({ year: Number(r.year), v: num(r.departure_pct) ?? 0, p: String(r.phase ?? "") }));
  const col = (p: string) => (p === phase ? "#2f6fb0" : p === "Neutral" ? "#9aa3a8" : "#d9dfe2");
  const H = 150;
  const groups = [phase, "Neutral"];
  return (
    <div>
      <Frame height={H} label={`Monsoon departure in ${phase} years compared with neutral years`} onLeave={() => setHover(null)}>
        {(w) => {
          const x = scaleBand({ domain: groups, range: [40, w - 10], paddingInner: 0.4 });
          const vs = data.map((d) => d.v);
          const y = scaleLinear({ domain: [Math.min(...vs) - 3, Math.max(...vs) + 3], range: [H - 18, 6] });
          return (
            <g>
              <line x1={40} x2={w} y1={y(0)} y2={y(0)} stroke="#424242" strokeOpacity={0.3} />
              <text x={0} y={y(0) + 3} fontSize={10} fill="#5b6064">normal</text>
              {groups.map((g) => {
                const pts = data.filter((d) => d.p === g);
                const mean = pts.reduce((a, b) => a + b.v, 0) / Math.max(1, pts.length);
                const x0 = x(g) ?? 0;
                return (
                  <g key={g}>
                    {pts.map((d, i) => (
                      <circle
                        key={d.year}
                        cx={x0 + ((i * 37) % 100) / 100 * x.bandwidth()}
                        cy={y(d.v)}
                        r={4.5}
                        fill={col(g)}
                        stroke="#fff"
                        strokeWidth={1.5}
                        onMouseEnter={() => setHover({ year: d.year, v: d.v, p: g })}
                      />
                    ))}
                    <line x1={x0 - 4} x2={x0 + x.bandwidth() + 4} y1={y(mean)} y2={y(mean)} stroke={STRONG} strokeWidth={2.5} />
                    <text x={x0 + x.bandwidth() / 2} y={H - 2} fontSize={11} textAnchor="middle" fill="#424242">{g} ({pts.length})</text>
                  </g>
                );
              })}
            </g>
          );
        }}
      </Frame>
      <div className="mt-1 text-[12px] text-ink-soft tabular" aria-live="polite">
        {hover ? `${hover.year} (${hover.p}): ${signed(Number(hover.v), 1)}% vs normal` : "Dots = seasons; bar = group mean. Hover a dot."}
      </div>
    </div>
  );
}

function SpiScale({ c }: { c: Claim }) {
  const v = Number(c.values.spi);
  const bands = [
    { lo: -3, hi: -2, label: "extremely dry", col: "#8a4f22" },
    { lo: -2, hi: -1.5, label: "severely dry", col: "#b5763c" },
    { lo: -1.5, hi: -1, label: "moderately dry", col: "#d3a271" },
    { lo: -1, hi: 1, label: "near normal", col: "#dfe3e5" },
    { lo: 1, hi: 1.5, label: "moderately wet", col: "#93b1c2" },
    { lo: 1.5, hi: 2, label: "very wet", col: "#5a8db5" },
    { lo: 2, hi: 3, label: "extremely wet", col: "#2f6496" },
  ];
  const pos = (x: number) => ((Math.max(-3, Math.min(3, x)) + 3) / 6) * 100;
  return (
    <div role="img" aria-label={`SPI ${c.formatted.spi} on the McKee scale: ${c.values.spi_class}`}>
      <div className="relative flex h-4 overflow-hidden rounded-full">
        {bands.map((b) => (
          <div key={b.label} style={{ width: `${((b.hi - b.lo) / 6) * 100}%`, background: b.col }} title={b.label} />
        ))}
      </div>
      <div className="relative h-8">
        <div className="absolute top-0 -translate-x-1/2 text-center" style={{ left: `${pos(v)}%` }}>
          <div className="mx-auto h-0 w-0 border-x-[6px] border-b-[8px] border-x-transparent border-b-ink" />
          <div className="mt-0.5 whitespace-nowrap rounded-[6px] bg-ink px-1.5 py-0.5 text-[11px] font-medium text-white">{c.formatted.spi}</div>
        </div>
      </div>
      <div className="flex justify-between text-[10.5px] text-ink-faint">
        <span>dry</span>
        <span>near normal</span>
        <span>wet</span>
      </div>
    </div>
  );
}

function ReturnChart({ rows, c }: { rows: Row[]; c: Claim }) {
  const ev = num(c.chart.event);
  const rl = ["rl2", "rl10", "rl25", "rl50", "rl100"].map((k) => [k, num(c.values[k])] as const).filter(([, v]) => v !== null) as [string, number][];
  const data = rows.map((r) => ({ year: Number(r.year), v: num(r.annual_max_mm) ?? 0 }));
  const [hover, setHover] = useState<number | null>(null);
  const H = 170;
  return (
    <div>
      <Frame height={H} label="Wettest day of each year, with return levels" onLeave={() => setHover(null)}>
        {(w) => {
          const x = scaleLinear({ domain: [Math.min(...data.map((d) => d.year)), Math.max(...data.map((d) => d.year))], range: [30, w - 50] });
          const y = scaleLinear({ domain: [0, Math.max(...data.map((d) => d.v), ev ?? 0, ...rl.map(([, v]) => v)) * 1.08], range: [H - 18, 6] });
          return (
            <g>
              {data.map((d, i) => (
                <circle key={d.year} cx={x(d.year)} cy={y(d.v)} r={hover === i ? 4.5 : 3} fill={MUTED} stroke="#5a7486" strokeWidth={0.8} onMouseEnter={() => setHover(i)} />
              ))}
              {ev !== null ? (
                <g>
                  <line x1={30} x2={w - 50} y1={y(ev)} y2={y(ev)} stroke={STRONG} strokeWidth={2} />
                  <text x={w - 46} y={y(ev) + 3} fontSize={10.5} fill={STRONG}>event</text>
                </g>
              ) : null}
              {rl.map(([k, v]) => (
                <g key={k}>
                  <line x1={30} x2={w - 50} y1={y(v)} y2={y(v)} stroke="#5a8db5" strokeDasharray="3 4" />
                  <text x={w - 46} y={y(v) + 3} fontSize={10} fill="#5a8db5">{k.slice(2)}-yr</text>
                </g>
              ))}
              <YearAxis x={x} years={data.map((d) => d.year)} h={H} />
            </g>
          );
        }}
      </Frame>
      <div className="mt-1 text-[12px] text-ink-soft tabular" aria-live="polite">
        {hover !== null ? `${data[hover].year}: wettest day ${fmt(data[hover].v, 1)} mm` : "Dots = wettest day of each year; lines = GEV return levels"}
      </div>
    </div>
  );
}

function Stations({ rows }: { rows: Row[] }) {
  const vs = rows.map((r) => num(r.bias_pct) ?? 0);
  const H = 70;
  return (
    <Frame height={H} label="Bias of the IMD cell against each rain gauge">
      {(w) => {
        const lo = Math.min(-40, ...vs);
        const hi = Math.max(40, ...vs);
        const x = scaleLinear({ domain: [lo, hi], range: [10, w - 10] });
        return (
          <g>
            <line x1={x(0)} x2={x(0)} y1={4} y2={H - 16} stroke="#424242" strokeOpacity={0.5} />
            {vs.map((v, i) => (
              <circle key={i} cx={x(v)} cy={14 + ((i * 53) % 34)} r={3} fill="#5a8db5" fillOpacity={0.65} />
            ))}
            <text x={x(0)} y={H - 2} fontSize={10} textAnchor="middle" fill="#5b6064">0% bias</text>
            <text x={10} y={H - 2} fontSize={10} fill="#5b6064">{fmt(lo, 0)}%</text>
            <text x={w - 10} y={H - 2} fontSize={10} textAnchor="end" fill="#5b6064">+{fmt(hi, 0)}%</text>
          </g>
        );
      }}
    </Frame>
  );
}

/** Chart for a claim, drawn from its exact input slice (/api/claims/{id}/data). */
export function ClaimChart({ claim }: { claim: Claim }) {
  const type = String(claim.chart.type ?? "");
  const need = type && type !== "spi";
  const { data, error, loading } = useApi<{ rows: Row[] }>(need ? apiUrl(`/claims/${claim.id}/data`) : null);
  if (type === "spi") return <SpiScale c={claim} />;
  if (!need) return null;
  if (loading) return <Skeleton className="h-40" />;
  if (error || !data) return <SourceUnavailableNote error={error} />;
  const rows = data.rows;
  switch (type) {
    case "bars":
      return <Bars rows={rows} c={claim} />;
    case "rank":
      return <Bars rows={rows} c={claim} rank />;
    case "trend":
      return (
        <Lines
          label="Season totals by year with the Sen's slope trend line"
          unit="mm"
          fit={claim.chart.fit as { slope_per_year: number; intercept: number }}
          series={[{ key: "tot", label: "JJAS total", color: "#7d97a6", pts: rows.map((r) => ({ x: Number(r.year), y: num(r.jjas_total_mm) })) }]}
        />
      );
    case "multi_line": {
      const srcs = [...new Set(rows.map((r) => String(r.source)))];
      return (
        <Lines
          label="Season totals by year for each dataset"
          unit="mm"
          series={srcs.map((s) => ({ key: s, label: SOURCE_LABEL[s] ?? s, color: SOURCE_COLOR[s] ?? STRONG, pts: rows.filter((r) => String(r.source) === s).map((r) => ({ x: Number(r.year), y: num(r.jjas_total_mm) })) }))}
        />
      );
    }
    case "dual_line":
      // two measures → two small multiples, never a dual axis
      return (
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <div className="mb-1 text-[11.5px] font-medium text-ink-soft">Rainy days (≥ {claim.formatted.wet_threshold ?? ""} mm) per year</div>
            <Lines height={120} label="Rainy days per year" unit="days" series={[{ key: "w", label: "Rainy days", color: "#2f6fb0", pts: rows.map((r) => ({ x: Number(r.year), y: num(r.WETDAYS) })) }]} />
          </div>
          <div>
            <div className="mb-1 text-[11.5px] font-medium text-ink-soft">Heavy-rain days (≥ {claim.formatted.heavy_threshold ?? ""} mm) per year</div>
            <Lines height={120} label="Heavy-rain days per year" unit="days" series={[{ key: "h", label: "Heavy-rain days", color: "#c46f2a", pts: rows.map((r) => ({ x: Number(r.year), y: num(r.R20mm) })) }]} />
          </div>
        </div>
      );
    case "range":
      return (
        <Lines
          label="Monsoon onset and withdrawal day of year"
          unit="day of year"
          series={[
            { key: "o", label: "Onset (day of year)", color: "#2f6fb0", pts: rows.map((r) => ({ x: Number(r.year), y: num(r.onset_doy) })) },
            { key: "w", label: "Withdrawal (day of year)", color: "#c46f2a", pts: rows.map((r) => ({ x: Number(r.year), y: num(r.withdrawal_doy) })) },
          ]}
        />
      );
    case "sources":
      return <SourcesBars rows={rows} />;
    case "composite":
      return <Composite rows={rows} c={claim} />;
    case "return":
    case "return_levels":
      return <ReturnChart rows={rows} c={claim} />;
    case "stations":
      return <Stations rows={rows} />;
    case "forecast": {
      // walk-forward backtest years + the forecast year: observed vs predicted before June
      const bt = rows.filter((r) => num(r.predicted_mm) !== null);
      return (
        <div>
          <Lines
            label="Observed monsoon total vs the model's pre-June forecast, by year"
            unit="mm"
            refLine={num(claim.values.normal_mm) ?? undefined}
            series={[
              { key: "obs", label: "Observed", color: STRONG, pts: bt.map((r) => ({ x: Number(r.year), y: num(r.jjas_total_mm) })) },
              { key: "pred", label: "Forecast (made before June)", color: SOURCE_COLOR.imd, pts: bt.map((r) => ({ x: Number(r.year), y: num(r.predicted_mm) })) },
            ]}
          />
          <div className="mt-7 text-[12px] text-ink-soft">
            Each blue point was predicted using only earlier years. Last point = {claim.formatted.year} forecast ({claim.formatted.pi_level}% interval {claim.formatted.lo_pct}–{claim.formatted.hi_pct}% of normal).
          </div>
        </div>
      );
    }
    default:
      return null;
  }
}

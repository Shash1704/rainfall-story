"use client";

import { useReducedMotion } from "framer-motion";
import { useEffect, useMemo, useState } from "react";
import { RampLegend } from "@/components/charts/RampLegend";
import { IndiaMap, type Boundaries } from "@/components/map/IndiaMap";
import { PageShell } from "@/components/pages/PageShell";
import { IconPause, IconPlay, IconTable } from "@/components/ui/icons";
import { Badge, Button, CardHeader, GlassCard, PillTabs, ProvisionalBadge, Skeleton, SourceUnavailableNote } from "@/components/ui/primitives";
import { apiUrl, prefetchJSON, useApi } from "@/lib/api";
import { DEPARTURE } from "@/lib/colors";
import { fmt, monthYearLabel, signed } from "@/lib/format";
import { prefetchLayer, useLayer } from "@/lib/useLayer";

type Timeline = {
  sources: Record<string, { label: string; first: string; last: string; provisional_months: string[]; per_cell: boolean }>;
  current_year: number;
  baseline: [number, number];
};
type MonthTable = {
  month: string;
  provisional: boolean;
  sources: string[];
  rows: ({ region_id: string; name: string } & Record<string, { total_mm: number | null; departure_pct: number | null } | string>)[];
};

function monthsBetween(a: string, b: string): string[] {
  const out: string[] = [];
  let [y, m] = a.split("-").map(Number);
  const [y1, m1] = b.split("-").map(Number);
  while (y < y1 || (y === y1 && m <= m1)) {
    out.push(`${y}-${String(m).padStart(2, "0")}`);
    m += 1;
    if (m > 12) {
      m = 1;
      y += 1;
    }
  }
  return out;
}

function Panel({ source, label, month, tl, boundaries, selected, onSelect }: { source: string; label: string; month: string; tl: Timeline; boundaries: Boundaries | null; selected: string | null; onSelect: (id: string) => void }) {
  const s = tl.sources[source];
  const inRange = month >= s.first && month <= s.last;
  const L = useLayer(inRange ? "month_departure" : null, { source, month });
  return (
    <GlassCard className="flex min-h-[460px] flex-col p-4">
      <CardHeader
        title={`${label} · ${monthYearLabel(month)}`}
        aside={L.meta?.provisional ? <ProvisionalBadge /> : <span className="text-[11px] text-ink-faint">{s.first} → {s.last}</span>}
      />
      <div className="relative mt-2 flex-1 overflow-hidden rounded-[14px] bg-[#eef2f4]">
        {!inRange ? (
          <div className="grid h-full place-items-center p-6 text-center text-[13px] text-ink-soft">
            <div>
              <p className="font-medium text-ink">Source unavailable for {monthYearLabel(month)}</p>
              <p className="mt-1">{label} covers {s.first} to {s.last}. Nothing is substituted.</p>
            </div>
          </div>
        ) : L.error ? (
          <SourceUnavailableNote error={L.error} className="m-4" />
        ) : L.grid ? (
          <IndiaMap grid={L.grid} ramp={DEPARTURE} boundaries={boundaries} selected={selected} onSelect={onSelect} units="% vs normal" />
        ) : (
          <Skeleton className="h-full w-full" />
        )}
      </div>
    </GlassCard>
  );
}

function Table({ month, a, b, labels, selected }: { month: string; a: string; b: string; labels: Record<string, string>; selected: string | null }) {
  const { data, error, loading } = useApi<MonthTable>(apiUrl("/month-table", { month }));
  if (loading) return <Skeleton className="h-64 w-full" />;
  if (error || !data) return <SourceUnavailableNote error={error} />;
  const cell = (r: MonthTable["rows"][number], s: string) => r[s] as { total_mm: number | null; departure_pct: number | null } | undefined;
  return (
    <div className="max-h-[520px] overflow-auto rounded-[14px] border border-ink/10 bg-white">
      <table className="w-full text-left text-[12.5px] tabular">
        <caption className="sr-only">
          Region monthly totals and departures from the 1991–2020 mean for {monthYearLabel(month)}, {labels[a]} and {labels[b]}
        </caption>
        <thead className="sticky top-0 bg-surface-2 text-[11.5px] text-ink-soft">
          <tr>
            <th scope="col" className="px-3 py-2 font-semibold">Region</th>
            {[a, b].map((s) => (
              <th key={s} scope="col" colSpan={2} className="px-3 py-2 font-semibold">{labels[s]}</th>
            ))}
            <th scope="col" className="px-3 py-2 font-semibold">Gap (pp)</th>
          </tr>
          <tr className="text-[11px] font-normal">
            <th />
            <th scope="col" className="px-3 pb-1.5 font-medium">mm</th>
            <th scope="col" className="px-3 pb-1.5 font-medium">% dep.</th>
            <th scope="col" className="px-3 pb-1.5 font-medium">mm</th>
            <th scope="col" className="px-3 pb-1.5 font-medium">% dep.</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {data.rows.map((r) => {
            const ca = cell(r, a);
            const cb = cell(r, b);
            const gap = ca?.departure_pct != null && cb?.departure_pct != null ? ca.departure_pct - cb.departure_pct : null;
            return (
              <tr key={r.region_id} className={r.region_id === selected ? "bg-accent/25" : "odd:bg-white even:bg-surface-2/35"}>
                <th scope="row" className="px-3 py-1.5 font-medium">{r.name}</th>
                <td className="px-3 py-1.5">{fmt(ca?.total_mm, 1)}</td>
                <td className="px-3 py-1.5">{ca?.departure_pct == null ? "—" : signed(ca.departure_pct, 0)}</td>
                <td className="px-3 py-1.5">{fmt(cb?.total_mm, 1)}</td>
                <td className="px-3 py-1.5">{cb?.departure_pct == null ? "—" : signed(cb.departure_pct, 0)}</td>
                <td className="px-3 py-1.5 text-ink-soft">{gap == null ? "—" : signed(gap, 0)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function Explore() {
  const tl = useApi<Timeline>(apiUrl("/timeline"));
  const boundaries = useApi<Boundaries>(apiUrl("/boundaries"));
  const reduce = useReducedMotion();
  const cellSources = useMemo(() => (tl.data ? Object.entries(tl.data.sources).filter(([, v]) => v.per_cell).map(([k]) => k) : []), [tl.data]);
  const [a, setA] = useState("imd");
  const [b, setB] = useState("chirps_v3");
  const [selected, setSelected] = useState<string | null>(null);
  const [showTable, setShowTable] = useState(false);
  const months = useMemo(() => {
    if (!tl.data) return [];
    const ss = cellSources.map((k) => tl.data!.sources[k]);
    const first = ss.map((s) => s.first).filter((f) => f >= "1981-01").sort()[0] ?? "1981-01";
    const last = ss.map((s) => s.last).sort().at(-1)!;
    return monthsBetween(first, last);
  }, [tl.data, cellSources]);
  const [idx, setIdx] = useState<number | null>(null);
  const defaultIdx = tl.data ? Math.max(0, months.indexOf(`${tl.data.current_year}-07`)) : 0;
  const i = idx ?? defaultIdx;
  const month = months[i];
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    if (!playing) return;
    const t = window.setInterval(() => {
      setIdx((cur) => {
        const n = (cur ?? defaultIdx) + 1;
        if (n >= months.length) {
          setPlaying(false);
          return cur;
        }
        return n;
      });
    }, reduce ? 2500 : 1200);
    return () => window.clearInterval(t);
  }, [playing, months.length, reduce, defaultIdx]);
  // Warm the next few months for both panels (and the table), so Play and → never wait.
  useEffect(() => {
    if (!tl.data) return;
    for (let k = 1; k <= (playing ? 4 : 2); k++) {
      const m = months[i + k];
      if (!m) break;
      for (const src of [a, b]) {
        const r = tl.data.sources[src];
        if (r && m >= r.first && m <= r.last) prefetchLayer("month_departure", { source: src, month: m });
      }
      if (k === 1) prefetchJSON(apiUrl("/month-table", { month: m }));
    }
  }, [i, a, b, playing, months, tl.data]);
  const labels = useMemo(() => Object.fromEntries(Object.entries(tl.data?.sources ?? {}).map(([k, v]) => [k, v.label])), [tl.data]);

  return (
    <PageShell
      wide
      kicker="Explore"
      title="Month by month, source by source"
      intro={
        <>
          Monthly rainfall departure from each source’s own 1991–2020 mean for that month, on the common 0.25° India grid. Drag
          the scrubber or use ←/→ on it; put two sources side by side to see where they agree. Cells with a normal below 5 mm
          are blank, and months a source does not cover say so rather than borrowing another source.
        </>
      }
    >
      {tl.error ? <SourceUnavailableNote error={tl.error} /> : null}
      {!tl.data || !month ? (
        <Skeleton className="h-[520px] w-full" />
      ) : (
        <div className="space-y-4">
          <GlassCard className="flex flex-wrap items-center gap-4 p-4">
            <Button
              variant="dark"
              onClick={() => {
                if (!playing && i >= months.length - 1) setIdx(0);
                setPlaying((p) => !p);
              }}
              aria-label={playing ? "Pause month animation" : "Play months forward"}
            >
              {playing ? <IconPause /> : <IconPlay />} {playing ? "Pause" : "Play"}
            </Button>
            <div className="min-w-[260px] flex-1">
              <label htmlFor="month" className="mb-1 flex items-center justify-between text-[12px] text-ink-soft">
                <span>Month</span>
                <span className="text-[15px] font-semibold text-ink tabular">{monthYearLabel(month)}</span>
              </label>
              <input
                id="month"
                type="range"
                min={0}
                max={months.length - 1}
                value={i}
                onChange={(e) => {
                  setPlaying(false);
                  setIdx(Number(e.target.value));
                }}
                aria-valuetext={monthYearLabel(month)}
                className="w-full accent-[#424242]"
              />
              <div className="flex justify-between text-[10.5px] text-ink-faint tabular">
                <span>{monthYearLabel(months[0])}</span>
                <span>{monthYearLabel(months.at(-1)!)}</span>
              </div>
            </div>
            <div className="flex gap-1">
              {[-12, -1, 1, 12].map((d) => (
                <button
                  key={d}
                  onClick={() => {
                    setPlaying(false);
                    setIdx(Math.min(months.length - 1, Math.max(0, i + d)));
                  }}
                  className="h-9 rounded-[10px] border border-ink/10 bg-white px-2.5 text-[12px] font-medium text-ink-soft hover:text-ink"
                  aria-label={`${d > 0 ? "Forward" : "Back"} ${Math.abs(d)} month${Math.abs(d) > 1 ? "s" : ""}`}
                >
                  {d > 0 ? "+" : "−"}
                  {Math.abs(d) === 12 ? "1y" : "1m"}
                </button>
              ))}
            </div>
            <RampLegend ramp={DEPARTURE} units="%" label="Departure from 1991–2020 mean" />
          </GlassCard>

          <div className="flex flex-wrap items-center gap-3">
            {[
              { v: a, set: setA, name: "Left map source" },
              { v: b, set: setB, name: "Right map source" },
            ].map((p) => (
              <PillTabs<string>
                key={p.name}
                label={p.name}
                value={p.v}
                onChange={p.set}
                size="sm"
                className="glass !rounded-[12px] !bg-white/70"
                options={cellSources.map((s) => ({ value: s, label: labels[s] }))}
              />
            ))}
            {selected ? (
              <Badge>
                selected: {boundaries.data?.features.find((f) => f.id === selected)?.properties.name ?? selected}
                <button className="ml-1 underline" onClick={() => setSelected(null)}>clear</button>
              </Badge>
            ) : (
              <span className="text-[12px] text-ink-faint">Click a state to outline it on both maps and highlight it in the table.</span>
            )}
            <Button className="ml-auto" onClick={() => setShowTable((v) => !v)} aria-expanded={showTable}>
              <IconTable /> {showTable ? "Hide" : "Show"} table
            </Button>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Panel source={a} label={labels[a]} month={month} tl={tl.data} boundaries={boundaries.data ?? null} selected={selected} onSelect={setSelected} />
            <Panel source={b} label={labels[b]} month={month} tl={tl.data} boundaries={boundaries.data ?? null} selected={selected} onSelect={setSelected} />
          </div>

          {showTable ? (
            <GlassCard className="p-4">
              <CardHeader title={`Regions · ${monthYearLabel(month)}`} aside={<span className="text-[11px] text-ink-faint">region-mean totals; gap = left − right departure</span>} />
              <div className="mt-2">
                <Table month={month} a={a} b={b} labels={labels} selected={selected} />
              </div>
            </GlassCard>
          ) : null}
        </div>
      )}
    </PageShell>
  );
}

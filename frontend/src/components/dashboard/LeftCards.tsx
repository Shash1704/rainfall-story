"use client";

import { BarSparkline } from "@/components/charts/BarSparkline";
import { CategoryBar } from "@/components/charts/CategoryBar";
import { LineArea } from "@/components/charts/LineArea";
import { SourceChip } from "@/components/claims/ClaimDrawer";
import { Badge, CardHeader, GlassCard, ProvisionalBadge, Skeleton, SourceUnavailableNote } from "@/components/ui/primitives";
import { apiUrl, useApi } from "@/lib/api";
import type { Daily, Dashboard } from "@/lib/types";

export function MetricCard({ d }: { d: Dashboard | undefined }) {
  const c = d?.metric.claim;
  const daily = useApi<Daily>(d ? apiUrl(`/daily/${d.region.id}`) : null, true);
  const season = daily.data
    ? (() => {
        const idx = daily.data.dates.map((x, i) => [x, i] as const).filter(([x]) => x >= `${x.slice(0, 4)}-06-01` && x <= `${x.slice(0, 4)}-09-30`).map(([, i]) => i);
        return {
          dates: idx.map((i) => daily.data!.dates[i]),
          values: idx.map((i) => daily.data!.pr_mm[i]),
          normal: idx.map((i) => daily.data!.normal_mm[i]),
        };
      })()
    : null;
  return (
    <GlassCard className="px-4 pb-3 pt-4" aria-labelledby="metric-h">
      {!c ? (
        <Skeleton className="h-[170px]" />
      ) : (
        <>
          <h2 id="metric-h" className="sr-only">Monsoon rainfall this season</h2>
          <div className="text-center">
            <div className="text-[34px] font-semibold leading-none tracking-tight text-ink tabular">
              {c.formatted.total}
              <span className="ml-1 text-[18px] font-medium text-ink-soft">mm</span>
            </div>
            <div className="mt-2 flex flex-wrap items-center justify-center gap-1.5">
              <Badge>{d!.region.name} · Jun–Sep {c.formatted.season_year}</Badge>
              <Badge>{c.formatted.pct_of_normal}% of normal</Badge>
              {c.category ? <Badge tone="dark">{c.category.name}</Badge> : null}
            </div>
          </div>
          <div className="mt-3">
            {daily.error ? (
              <SourceUnavailableNote error={daily.error} />
            ) : season ? (
              <BarSparkline
                dates={season.dates}
                values={season.values}
                normal={season.normal}
                label={`Daily rainfall over ${d!.region.name}, June to September, with the daily normal as a dashed line`}
              />
            ) : (
              <Skeleton className="h-24" />
            )}
          </div>
          <div className="mt-1 flex items-center justify-between gap-2">
            <span className="text-[11px] text-ink-faint">Daily mm · dashed = {c.formatted.baseline_start}–{c.formatted.baseline_end} daily normal</span>
            <span className="flex items-center gap-1.5">
              {c.provisional ? <ProvisionalBadge /> : null}
              <SourceChip claim={c} />
            </span>
          </div>
        </>
      )}
    </GlassCard>
  );
}

export function TrendCard({ d }: { d: Dashboard | undefined }) {
  const t = d?.trend.claim;
  const s = d?.trend.series;
  const st = d?.metric.claim;
  return (
    <GlassCard className="px-4 py-3" aria-labelledby="trend-h">
      {!t || !s || !st ? (
        <Skeleton className="h-[96px]" />
      ) : (
        <>
          <CardHeader id="trend-h" title={`Monsoon rain since ${t.formatted.start_year ?? s.year[0]}`} aside={<>trend p {String(t.values.p_value_text ?? "")}</>} />
          <div className="mt-2">
            <LineArea
              x={s.year}
              y={s.jjas_total_mm}
              highlight={{ x: Number(st.values.season_year), y: Number(st.values.total), text: `${st.formatted.season_year}: ${st.formatted.total} mm` }}
              reference={{ y: Number(st.values.normal), label: "normal" }}
              label={`June–September totals for ${d!.region.name} each year; the ${st.formatted.season_year} value is highlighted`}
            />
          </div>
          <div className="mt-1 flex items-center justify-between gap-2">
            <span className="truncate text-[11.5px] text-ink-soft">
              {t.formatted.slope} mm/decade ·{" "}
              {t.values.direction === "decreased" ? "significant decline" : t.values.direction === "increased" ? "significant rise" : "no significant trend"}
            </span>
            <SourceChip claim={t} />
          </div>
        </>
      )}
    </GlassCard>
  );
}

export function CategoryCard({ d, onPick }: { d: Dashboard | undefined; onPick?: (ids: string[]) => void }) {
  const cat = d?.categories;
  return (
    <GlassCard className="px-4 py-3" aria-labelledby="cat-h">
      {!cat ? (
        <Skeleton className="h-[72px]" />
      ) : (
        <>
          <CardHeader id="cat-h" title="States by rainfall category" aside={<>JJAS {cat.year}</>} />
          <div className="mt-2.5">
            <CategoryBar bins={cat.bins} total={cat.n_regions} onSelect={(b) => onPick?.(b.regions)} />
          </div>
          <p className="mt-2 text-[11px] leading-snug text-ink-faint">
            <a href={cat.source.url} target="_blank" rel="noreferrer" className="underline decoration-ink-faint/40 underline-offset-2 hover:text-ink">
              IMD category scheme
            </a>{" "}
            applied to our {d!.metric.claim?.formatted.baseline_start}–{d!.metric.claim?.formatted.baseline_end} normal{cat.provisional ? " · provisional" : ""}
          </p>
        </>
      )}
    </GlassCard>
  );
}

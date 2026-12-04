"use client";

import clsx from "clsx";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { HeatGrid } from "@/components/charts/HeatGrid";
import { RampLegend } from "@/components/charts/RampLegend";
import { useClaimDrawer } from "@/components/claims/ClaimDrawer";
import { MiniMap } from "@/components/map/MiniMap";
import { IndiaMap } from "@/components/map/IndiaMap";
import { IconNav } from "@/components/ui/IconNav";
import { IconDatabase, IconExport, IconFilter, IconFunction, IconPlus } from "@/components/ui/icons";
import { Badge, Button, Chip, GlassCard, PillTabs, Skeleton, SourceUnavailableNote } from "@/components/ui/primitives";
import { apiUrl, prefetchJSON, useApi } from "@/lib/api";
import { AGREEMENT, CATEGORY_COLOR, DEPARTURE, divergingRampFor, sequentialRamp, type Ramp } from "@/lib/colors";
import { useIdle } from "@/lib/useIdle";
import { prefetchLayer, useLayer } from "@/lib/useLayer";
import type { Dashboard as DashboardT, Region } from "@/lib/types";
import { CategoryCard, MetricCard, TrendCard } from "./LeftCards";
import { RegionList, type Tab } from "./RegionList";

const loadGlobe = () => import("@/components/globe/Globe");
const Globe = dynamic(loadGlobe, {
  ssr: false,
  loading: () => <div className="absolute inset-0 grid place-items-center text-sm text-ink-faint">Loading globe…</div>,
});

type LayerKey = "departure" | "agreement" | "trend" | "rl100";
type View = "globe" | "map" | "heatgrid";
const SOURCES = [
  { id: "imd", label: "IMD" },
  { id: "chirps_v3", label: "CHIRPS v3" },
  { id: "merra2", label: "MERRA-2" },
];

type Timeline = { sources: Record<string, { first: string; last: string; label: string }>; current_year: number; baseline: [number, number] };
type Health = { ok: boolean; data_version: string; cache: string };
type HeatgridT = { years: number[]; departure_pct: (number | null)[][]; provisional_months: string[] };
type FC = Parameters<typeof IndiaMap>[0]["boundaries"];

function layerSpec(k: LayerKey, source: string, year: number): { name: string; params: Record<string, string | number> } {
  switch (k) {
    case "departure":
      return { name: "season_departure", params: { source, year } };
    case "agreement":
      return { name: "consensus", params: { year } };
    case "trend":
      return { name: "map:jjas_trend_imd_1951_2025", params: {} };
    case "rl100":
      return { name: "map:rx1day_rl100", params: {} };
  }
}

function rampFor(k: LayerKey, stats?: { p02: number | null; p98: number | null }): Ramp {
  if (k === "departure") return DEPARTURE;
  if (k === "agreement") return AGREEMENT;
  if (k === "trend") return divergingRampFor(Math.max(10, Math.abs(stats?.p02 ?? 40), Math.abs(stats?.p98 ?? 40)));
  return sequentialRamp(stats?.p02 ?? 50, stats?.p98 ?? 400);
}

const LAYER_LABEL: Record<LayerKey, string> = {
  departure: "Departure",
  agreement: "Agreement",
  trend: "Trend since 1951",
  rl100: "100-year day",
};

function Thumb({ k, active, onClick, source, year }: { k: LayerKey; active: boolean; onClick: () => void; source: string; year: number }) {
  const spec = layerSpec(k, k === "departure" ? source : "imd", year);
  const L = useLayer(spec.name, spec.params);
  return (
    <button
      onClick={onClick}
      aria-pressed={active}
      className={clsx(
        "glass relative shrink-0 overflow-hidden text-left",
        // below xl: a compact label chip; xl+: map thumbnail with a label tag (reference style)
        "h-9 !rounded-[12px] px-3 xl:h-[92px] xl:w-[112px] xl:!rounded-[16px] xl:p-1.5 2xl:h-[112px] 2xl:w-[140px]",
        active ? "ring-2 ring-ink" : "hover:bg-white/80",
      )}
    >
      <div className="hidden h-full w-full place-items-center overflow-hidden rounded-[11px] bg-[#eef2f4] xl:grid">
        {L.grid ? (
          <MiniMap grid={L.grid} ramp={rampFor(k, L.meta?.stats)} className="h-full w-auto" label={`${LAYER_LABEL[k]} thumbnail`} />
        ) : L.error ? (
          <span className="px-2 text-center text-[11px] text-ink-faint">Source unavailable</span>
        ) : (
          <Skeleton className="h-full w-full" />
        )}
      </div>
      <span className="text-[12px] font-semibold text-ink xl:absolute xl:bottom-2 xl:left-2 xl:rounded-[8px] xl:bg-white/90 xl:px-2 xl:py-1 xl:text-[11px] xl:shadow-sm">
        {LAYER_LABEL[k]}
      </span>
    </button>
  );
}

export default function Dashboard() {
  const router = useRouter();
  const { open } = useClaimDrawer();
  const [selected, setSelected] = useState("india");
  const [tab, setTab] = useState<Tab>("overview");
  const [layer, setLayer] = useState<LayerKey>("departure");
  const [source, setSource] = useState("imd");
  const [view, setView] = useState<View>("globe");
  const [clouds, setClouds] = useState(true);
  const [highlight, setHighlight] = useState<string[] | null>(null);
  const [isWide, setWide] = useState(true);
  // Mount the WebGL globe once the page is idle, so hydration and GL start-up are separate tasks.
  const glReady = useIdle();
  // Download the globe's code (three.js) straight away; it is mounted once the page is idle.
  useEffect(() => {
    void loadGlobe();
  }, []);
  useEffect(() => {
    const m = window.matchMedia("(min-width: 1024px)");
    const f = () => setWide(m.matches);
    f();
    m.addEventListener("change", f);
    return () => m.removeEventListener("change", f);
  }, []);

  const regions = useApi<{ regions: Region[] }>(apiUrl("/regions"));
  const dash = useApi<DashboardT>(apiUrl(`/dashboard/${selected}`), true);
  const timeline = useApi<Timeline>(apiUrl("/timeline"));
  const health = useApi<Health>(apiUrl("/health"));
  const year = timeline.data?.current_year ?? null;
  const gpcpLast = timeline.data?.sources.gpcp?.last ?? null;
  const spec = year ? layerSpec(layer, source, year) : null;
  const L = useLayer(spec?.name ?? null, spec?.params ?? {}, true);
  const C = useLayer(clouds && gpcpLast && view === "globe" ? "gpcp_precip" : null, gpcpLast ? { month: gpcpLast } : {});
  const boundaries = useApi<FC>(view === "map" ? apiUrl("/boundaries") : null);
  const heat = useApi<HeatgridT>(view === "heatgrid" ? apiUrl(`/heatgrid/${selected}`, { start: 1951 }) : null);

  const regionList = regions.data?.regions;
  const sel = regionList?.find((r) => r.id === selected);
  const markers = useMemo(
    () =>
      (regionList ?? [])
        .filter((r) => r.kind === "state")
        .map((r) => ({
          id: r.id,
          name: r.name,
          lat: r.centroid[1],
          lon: r.centroid[0],
          color: r.season_status ? CATEGORY_COLOR[r.season_status.category.code] : CATEGORY_COLOR.ND,
          agreement: r.consensus?.score ?? null,
        })),
    [regionList],
  );
  const focus = sel ? { lat: sel.centroid[1] - (selected === "india" ? 4 : 0), lon: sel.centroid[0] + (selected === "india" ? 4 : 0), zoom: selected === "india" ? 3.1 : 2.4 } : { lat: 20, lon: 80, zoom: 3.1 };
  const ramp = rampFor(layer, L.meta?.stats);
  const headline = dash.data?.metric.claim;

  const overlay = L.grid ? { grid: L.grid, ramp, opacity: 0.88 } : null;
  // After first paint, warm what the next clicks need: every source's departure layer and
  // the heat grid / boundaries for the other views.
  useEffect(() => {
    if (!glReady || !year) return;
    for (const s of SOURCES) prefetchLayer("season_departure", { source: s.id, year });
    prefetchJSON(apiUrl("/boundaries"));
    prefetchJSON(apiUrl(`/heatgrid/${selected}`, { start: 1951 }));
  }, [glReady, year, selected]);

  return (
    <main id="main" className="relative h-dvh w-full overflow-hidden max-lg:flex max-lg:h-auto max-lg:min-h-dvh max-lg:flex-col">
      <h1 className="sr-only">Rainfall Story — monsoon dashboard</h1>

      {/* stage */}
      <div className={clsx("absolute inset-0 max-lg:relative max-lg:h-[56vh]", view !== "globe" && "pointer-events-none opacity-0")} aria-hidden={view !== "globe"}>
        {glReady && (view === "globe" || isWide) ? (
          <Globe
            markers={markers}
            selected={selected}
            onSelect={setSelected}
            actionHint="click to select"
            focus={focus}
            overlay={overlay}
            clouds={C.grid}
            texture={isWide ? "4k" : "2k"}
          />
        ) : null}
      </div>
      {view === "map" ? (
        <div className="absolute bottom-[176px] top-16 left-[380px] right-[400px] 2xl:bottom-[196px] max-lg:relative max-lg:inset-auto max-lg:h-[56vh]">
          {boundaries.error ? <SourceUnavailableNote error={boundaries.error} /> : <IndiaMap grid={L.grid} ramp={ramp} boundaries={boundaries.data ?? null} selected={selected} onSelect={setSelected} units={L.meta?.units ?? ""} />}
        </div>
      ) : null}
      {view === "heatgrid" ? (
        <div className="absolute bottom-[176px] top-16 left-[380px] right-[400px] 2xl:bottom-[196px] grid place-items-center max-lg:relative max-lg:inset-auto">
          <GlassCard className="max-h-full overflow-auto p-4">
            <h2 className="mb-2 text-[13px] font-semibold">{sel?.name}: monthly rain vs normal, since 1951 (IMD)</h2>
            {heat.data && timeline.data ? (
              <HeatGrid years={heat.data.years} values={heat.data.departure_pct} provisional={heat.data.provisional_months} baseline={timeline.data.baseline} label={`Monthly departure from normal for ${sel?.name}`} />
            ) : heat.error ? (
              <SourceUnavailableNote error={heat.error} />
            ) : (
              <Skeleton className="h-96 w-[460px]" />
            )}
          </GlassCard>
        </div>
      ) : null}

      {/* left column */}
      <div className="absolute left-5 top-5 z-10 flex max-h-[calc(100dvh-196px)] w-[340px] flex-col gap-3 overflow-y-auto overscroll-contain max-lg:max-h-none max-lg:overflow-visible max-lg:relative max-lg:left-0 max-lg:top-0 max-lg:order-first max-lg:w-full max-lg:p-3">
        <IconNav />
        {dash.error ? <SourceUnavailableNote error={dash.error} /> : null}
        <MetricCard d={dash.data} />
        <TrendCard d={dash.data} />
        <CategoryCard d={dash.data} onPick={(ids) => { setHighlight(ids); setTab("overview"); }} />
      </div>

      {/* right column */}
      <div className="absolute right-5 top-5 z-10 flex w-[372px] flex-col gap-3 max-lg:relative max-lg:right-0 max-lg:top-0 max-lg:w-full max-lg:p-3">
        <div className="grid grid-cols-2 gap-3">
          <Button
            variant="light"
            onClick={() => headline && open(headline.id)}
            disabled={!headline}
            title="Open the headline claim: sources, method and a reproduce bundle (.zip)"
          >
            <IconExport /> Export
          </Button>
          <Button variant="dark" onClick={() => router.push(`/story/${selected}`)} title={`Open the data story for ${sel?.name ?? "this region"}`}>
            <IconPlus /> New story
          </Button>
        </div>
        <GlassCard className="flex max-h-[calc(100dvh-330px)] min-h-[300px] flex-col p-3 max-lg:max-h-none">
          {highlight ? (
            <div className="mb-2 flex items-center justify-between rounded-[10px] bg-surface-2/70 px-2.5 py-1.5 text-[12px]">
              <span>Filtered by category · {highlight.length} states</span>
              <button className="font-medium underline" onClick={() => setHighlight(null)}>Clear</button>
            </div>
          ) : null}
          <RegionList
            onPrefetch={(id) => prefetchJSON(apiUrl(`/dashboard/${id}`))} regions={regionList} selected={selected} onSelect={setSelected} tab={tab} onTab={setTab} highlight={highlight} />
          {regions.error ? <SourceUnavailableNote error={regions.error} /> : null}
        </GlassCard>
      </div>

      {/* bottom band: [data card] [legend + view switch] [layers]. One grid, so nothing overlaps. */}
      <div className="absolute inset-x-5 bottom-5 z-10 grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-end gap-3 max-lg:relative max-lg:inset-auto max-lg:flex max-lg:flex-col max-lg:items-stretch max-lg:p-3">
        {/* left: data status + Sources / Methods */}
        <div className="flex min-w-0 items-stretch gap-2 justify-self-start max-lg:order-3">
          <GlassCard className="hidden items-center gap-3 px-3 py-2.5 xl:flex max-lg:flex">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-ink text-white" aria-hidden>
              <IconDatabase width={16} height={16} />
            </span>
            <div className="min-w-0 leading-tight">
              <div className="whitespace-nowrap text-[13px] font-semibold">{health.data ? `Data built ${health.data.data_version.slice(0, 10)}` : "Checking data…"}</div>
              <div className="whitespace-nowrap text-[11.5px] text-ink-faint">
                {health.error ? "API unreachable" : health.data ? `${health.data.ok ? "Ledger online" : "Ledger missing"} · cache ${health.data.cache}` : ""}
              </div>
            </div>
          </GlassCard>
          <Link href="/sources" aria-label="Sources" title="Sources" className="glass grid min-h-12 w-12 place-items-center !rounded-[14px] text-ink hover:bg-white">
            <IconDatabase />
          </Link>
          <Link href="/methods" aria-label="Methods" title="Methods" className="glass grid min-h-12 w-12 place-items-center !rounded-[14px] text-ink hover:bg-white">
            <IconFunction />
          </Link>
        </div>

        {/* centre: legend above the view switch, in one card */}
        <GlassCard className="w-[288px] p-2.5 max-lg:order-1 max-lg:w-full" aria-live="polite" title="Maps are smoothed for display; hover the Map view for exact 0.25° cell values">
          <div className="px-1 pb-2.5">
            {L.error ? (
              <p className="text-[12px] text-ink-soft">
                <strong className="text-ink">Source unavailable</strong> · {LAYER_LABEL[layer]}
                {layer === "departure" ? ` (${SOURCES.find((s) => s.id === source)?.label}, JJAS ${year})` : ""}
              </p>
            ) : L.meta ? (
              <RampLegend
                ramp={ramp}
                units={L.meta.units}
                className="w-full"
                label={`${LAYER_LABEL[layer]}${layer === "departure" ? ` · ${SOURCES.find((s) => s.id === source)?.label} JJAS ${year}` : layer === "agreement" ? ` · JJAS ${year}` : ""}`}
                // the banner at the top says "provisional" on large screens; repeat it here only when stacked
                note={L.meta.provisional ? <span className="text-[#7a4a1f] lg:hidden"> · provisional</span> : null}
              />
            ) : (
              <Skeleton className="h-[42px] w-full" />
            )}
          </div>
          <PillTabs<View>
            value={view}
            onChange={setView}
            label="View"
            size="sm"
            options={[
              { value: "globe", label: "Globe" },
              { value: "map", label: "Map" },
              { value: "heatgrid", label: "Heat grid" },
            ]}
          />
        </GlassCard>

        {/* right: dataset chips above layer thumbnails */}
        <div className="flex min-w-0 flex-col items-end gap-2 justify-self-end max-lg:order-2 max-lg:items-stretch">
          <div className="flex max-w-full flex-wrap items-center justify-end gap-2 xl:flex-nowrap max-lg:justify-start" role="group" aria-label="Dataset for the departure layer">
            <span className="glass hidden h-9 w-9 shrink-0 place-items-center !rounded-full text-ink-soft xl:grid" aria-hidden><IconFilter width={16} height={16} /></span>
            {SOURCES.map((s) => (
              <Chip key={s.id} className="shrink-0" selected={layer === "departure" && source === s.id} onClick={() => { setLayer("departure"); setSource(s.id); }}>
                {s.label}
              </Chip>
            ))}
            <Chip className="shrink-0" selected={clouds} onClick={() => setClouds((v) => !v)} title={`GPCP v2.3 monthly precipitation${gpcpLast ? `, ${gpcpLast}` : ""}`}>
              Rain clouds
            </Chip>
          </div>
          <div className="flex max-w-full flex-wrap justify-end gap-2 p-0.5 xl:flex-nowrap max-lg:justify-start" role="group" aria-label="Map layer">
            {year ? (["departure", "agreement", "trend", "rl100"] as LayerKey[]).map((k) => (
              <Thumb key={k} k={k} active={layer === k} onClick={() => setLayer(k)} source={source} year={year} />
            )) : null}
          </div>
        </div>
      </div>

      {sel && headline?.provisional ? (
        <div className="pointer-events-none absolute left-1/2 top-5 z-10 -translate-x-1/2 max-lg:hidden">
          <Badge tone="provisional">IMD {headline.formatted.season_year} values are provisional (real-time analysis)</Badge>
        </div>
      ) : null}
    </main>
  );
}

"use client";

import clsx from "clsx";
import { useEffect, useMemo, useState } from "react";
import { RangeTrack } from "@/components/charts/RangeTrack";
import { PillTabs, Skeleton, SourceUnavailableNote, StatusDot } from "@/components/ui/primitives";
import { apiUrl, prefetchJSON, useApi } from "@/lib/api";
import { CATEGORY_COLOR } from "@/lib/colors";
import type { Claim, Region } from "@/lib/types";

export type Tab = "overview" | "trends" | "extremes" | "teleconnections";
const TABS: { value: Tab; label: string }[] = [
  { value: "overview", label: "Overview" },
  { value: "trends", label: "Trends" },
  { value: "extremes", label: "Extremes" },
  { value: "teleconnections", label: "Teleconnections" },
];
const KIND: Record<Exclude<Tab, "overview">, string> = {
  trends: "trend",
  extremes: "extremes_trend",
  teleconnections: "enso_composite",
};

const WET = "#2f6496";
const DRY = "#b5763c";
const NEUTRAL = "#bfc5c9";

type Row = {
  id: string;
  name: string;
  status: { color: string; label: string };
  left: string;
  right: string;
  track: { value: number | null; max: number; reference: number; color: string; label: string };
};

function signColor(v: number, significant: boolean) {
  if (!significant) return NEUTRAL;
  return v > 0 ? WET : DRY;
}

function rowsFor(tab: Tab, regions: Region[], claims: Claim[] | undefined): Row[] {
  if (tab === "overview") {
    return regions.map((r) => {
      const s = r.season_status;
      return {
        id: r.id,
        name: r.name,
        status: s ? { color: CATEGORY_COLOR[s.category.code], label: s.category.name } : { color: CATEGORY_COLOR.ND, label: "No data" },
        left: s ? `${s.formatted.total} mm` : "—",
        right: s ? `${s.formatted.pct_of_normal}% of normal` : "—",
        track: { value: s?.pct_of_normal ?? null, max: 200, reference: 100, color: s ? CATEGORY_COLOR[s.category.code] : NEUTRAL, label: s ? `${s.formatted.pct_of_normal}% of normal on a 0 to 200% scale` : "no data" },
      };
    });
  }
  const by = new Map((claims ?? []).filter((c) => tab !== "teleconnections" || c.values.phase === "El Niño").map((c) => [c.region_id, c]));
  return regions.flatMap((r) => {
    const c = by.get(r.id);
    if (!c) return [];
    const f = c.formatted;
    if (tab === "trends") {
      const v = Number(c.values.slope);
      const sig = c.values.direction !== "shown no significant trend";
      const span = 60;
      return [{
        id: r.id, name: r.name,
        status: { color: signColor(v, sig), label: sig ? (v > 0 ? "Significant rise" : "Significant decline") : "No significant trend" },
        left: `${f.slope} mm/decade`, right: `p ${f.p_value_text}`,
        track: { value: Math.max(0, Math.min(2 * span, v + span)), max: 2 * span, reference: span, color: signColor(v, sig), label: `Sen's slope ${f.slope} mm per decade` },
      }];
    }
    if (tab === "extremes") {
      const v = Number(c.values.heavy_slope);
      const sig = Number(c.values.heavy_p) < 0.05;
      const span = 2;
      return [{
        id: r.id, name: r.name,
        status: { color: signColor(v, sig), label: sig ? (v > 0 ? "More heavy-rain days" : "Fewer heavy-rain days") : "No significant change" },
        left: `${f.heavy_slope} heavy days/decade`, right: `p ${f.heavy_p_text}`,
        track: { value: Math.max(0, Math.min(2 * span, v + span)), max: 2 * span, reference: span, color: signColor(v, sig), label: `${f.heavy_slope} heavy-rain days per decade` },
      }];
    }
    const v = Number(c.values.diff);
    const sig = Number(c.values.p_value) < 0.05;
    const span = 30;
    return [{
      id: r.id, name: r.name,
      status: { color: signColor(v, sig), label: sig ? (v > 0 ? "Wetter in El Niño" : "Drier in El Niño") : "No significant link" },
      left: `${f.diff} pp vs neutral`, right: `p ${f.p_value_text}`,
      track: { value: Math.max(0, Math.min(2 * span, v + span)), max: 2 * span, reference: span, color: signColor(v, sig), label: `El Niño composite ${f.diff} percentage points` },
    }];
  });
}

export function RegionList({
  regions,
  selected,
  onSelect,
  tab,
  onTab,
  highlight,
  onPrefetch,
}: {
  regions: Region[] | undefined;
  selected: string;
  onSelect: (id: string) => void;
  tab: Tab;
  onTab: (t: Tab) => void;
  highlight?: string[] | null;
  onPrefetch?: (id: string) => void;
}) {
  const [all, setAll] = useState(false);
  // The other lenses are small lists: fetch them shortly after load so switching tabs is instant.
  useEffect(() => {
    const t = window.setTimeout(() => Object.values(KIND).forEach((k) => prefetchJSON(apiUrl("/claims", { kind: k }))), 1200);
    return () => window.clearTimeout(t);
  }, []);
  const claims = useApi<{ claims: Claim[] }>(tab === "overview" ? null : apiUrl("/claims", { kind: KIND[tab] }));
  const rows = useMemo(() => {
    if (!regions) return [];
    const ordered = [...regions].sort((a, b) => (a.kind === "country" ? -1 : b.kind === "country" ? 1 : a.name.localeCompare(b.name)));
    let rs = rowsFor(tab, ordered, claims.data?.claims);
    if (highlight?.length) rs = rs.filter((r) => highlight.includes(r.id) || r.id === "india");
    return rs;
  }, [regions, tab, claims.data, highlight]);
  const shown = all ? rows : rows.slice(0, 8);
  return (
    <div className="flex min-h-0 flex-col">
      <PillTabs value={tab} options={TABS} onChange={onTab} label="Analysis lens" size="sm" />
      <div role="tabpanel" aria-label={TABS.find((t) => t.value === tab)?.label} className="mt-2 min-h-0 flex-1 overflow-y-auto pr-1">
        {!regions || (tab !== "overview" && claims.loading) ? (
          <div className="space-y-2 pt-2">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-11" />)}</div>
        ) : claims.error ? (
          <SourceUnavailableNote error={claims.error} />
        ) : (
          <ul aria-label="Regions">
            {shown.map((r) => (
              <li key={r.id}>
                <button
                  onClick={() => onSelect(r.id)}
                  onPointerEnter={() => onPrefetch?.(r.id)}
                  onFocus={() => onPrefetch?.(r.id)}
                  aria-current={r.id === selected ? "true" : undefined}
                  className={clsx(
                    "w-full rounded-[12px] px-2.5 py-2 text-left transition-colors",
                    r.id === selected ? "bg-white shadow-sm ring-1 ring-ink/10" : "hover:bg-white/70",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-[14px] font-semibold text-ink">{r.name}</span>
                    <StatusDot color={r.status.color} label={r.status.label} />
                  </div>
                  <div className="mt-1 grid grid-cols-[auto_1fr_auto] items-center gap-2.5 text-[12px] text-ink-soft tabular">
                    <span className="min-w-[64px]">{r.left}</span>
                    <RangeTrack {...r.track} />
                    <span className="min-w-[64px] text-right">{r.right}</span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      {rows.length > 8 ? (
        <button onClick={() => setAll((v) => !v)} className="mt-1 py-1.5 text-center text-[12px] text-ink-faint hover:text-ink">
          {all ? "Show fewer" : `See all ${rows.length}`}
        </button>
      ) : null}
    </div>
  );
}

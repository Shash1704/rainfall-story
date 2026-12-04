"use client";

import { useState } from "react";
import { AgreementRing } from "@/components/charts/AgreementRing";
import { ClaimChart } from "@/components/charts/ClaimChart";
import { SourceChip } from "@/components/claims/ClaimDrawer";
import { IconNav } from "@/components/ui/IconNav";
import { IconPin } from "@/components/ui/icons";
import { Badge, Button, CardHeader, Chip, GlassCard, ProvisionalBadge, Skeleton, SourceUnavailableNote } from "@/components/ui/primitives";
import { apiUrl, pollJob, SourceUnavailable, STATIC, snapError } from "@/lib/api";
import type { Claim } from "@/lib/types";

// Input presets only (place coordinates); every number shown comes from the API's claims.
const PRESETS: { name: string; lat: number; lon: number }[] = [
  { name: "Mumbai", lat: 19.08, lon: 72.88 },
  { name: "Chennai", lat: 13.08, lon: 80.27 },
  { name: "Sohra (Cherrapunji)", lat: 25.27, lon: 91.73 },
  { name: "Delhi", lat: 28.61, lon: 77.21 },
  { name: "Kolkata", lat: 22.57, lon: 88.36 },
  { name: "Jaipur", lat: 26.91, lon: 75.79 },
  { name: "Nairobi", lat: -1.29, lon: 36.82 },
  { name: "Jakarta", lat: -6.21, lon: 106.85 },
  { name: "London", lat: 51.51, lon: -0.13 },
];

type Result = { lat: number; lon: number; domain: "imd_grid" | "global"; claims: Claim[] };

function PercentileStrip({ c }: { c: Claim }) {
  const p = Number(c.values.percentile);
  return (
    <div role="img" aria-label={`Percentile ${c.formatted.percentile} of the record`}>
      <div className="relative h-3 rounded-full" style={{ background: "linear-gradient(90deg,#b5763c,#d3a271 30%,#cdd2d5 50%,#93b1c2 70%,#2f6496)" }}>
        <div className="absolute top-1/2 h-5 w-5 -translate-x-1/2 -translate-y-1/2 rounded-full border-[3px] border-white bg-ink shadow" style={{ left: `${p}%` }} />
      </div>
      <div className="mt-1 flex justify-between text-[11px] text-ink-faint">
        <span>driest on record</span>
        <span>wettest on record</span>
      </div>
    </div>
  );
}

export default function Location() {
  const [lat, setLat] = useState("19.08");
  const [lon, setLon] = useState("72.88");
  const [place, setPlace] = useState("Mumbai");
  const [state, setState] = useState<{ loading: boolean; note?: string; error?: Error; result?: Result }>({ loading: false });

  async function run(la: number, lo: number, name: string) {
    setPlace(name);
    setState({ loading: true, note: "Computing claims…" });
    try {
      const r = await fetch(apiUrl("/location", { lat: la, lon: lo }));
      if (r.status === 503) throw new SourceUnavailable("location", "source unavailable");
      if (STATIC && r.status === 404)
        throw new Error("This snapshot only has the preset places. Searching any point needs the live server (see the README).");
      if (!r.ok) throw new Error(`${r.status}`);
      const j = await r.json();
      const se = STATIC ? snapError(j) : null;
      if (se) throw se;
      if (j.status === "complete") return setState({ loading: false, result: j.result });
      setState({ loading: true, note: "Outside the IMD grid: fetching MERRA-2 daily (NASA POWER) and GPCP…" });
      const res = await pollJob<Result>(j.job_id);
      setState({ loading: false, result: res });
    } catch (e) {
      setState({ loading: false, error: e as Error });
    }
  }

  const res = state.result;
  const by = (k: string) => res?.claims.find((c) => c.kind === k);
  const status = by("location_status");
  const rank = by("location_rank");
  const cons = by("location_consensus");
  const ext = by("location_extremes");
  const rl = by("location_return_levels");

  return (
    <main id="main" className="mx-auto max-w-[1180px] px-5 pb-16 pt-5">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <IconNav className="w-[340px]" />
        <Badge tone="dark">Your place in the record</Badge>
      </div>
      <h1 className="text-[34px] font-semibold tracking-tight">How does this year compare where you are?</h1>
      <p className="mt-1 max-w-2xl text-[14.5px] text-ink-soft">
        Pick a place. Inside India we use the IMD 0.25° grid cell (with CHIRPS and MERRA-2 for agreement); anywhere else we fetch MERRA-2 daily from NASA POWER and use GPCP. Every number is a claim you can open and reproduce.
      </p>

      <GlassCard className="mt-5 p-4">
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            const la = Number(lat);
            const lo = Number(lon);
            if (Number.isFinite(la) && Number.isFinite(lo)) run(la, lo, `${la.toFixed(2)}, ${lo.toFixed(2)}`);
          }}
        >
          <label className="text-[12px] text-ink-soft">
            Latitude
            <input value={lat} onChange={(e) => setLat(e.target.value)} inputMode="decimal" className="mt-1 block h-10 w-32 rounded-[10px] border border-ink/15 bg-white px-3 text-[14px] text-ink" />
          </label>
          <label className="text-[12px] text-ink-soft">
            Longitude
            <input value={lon} onChange={(e) => setLon(e.target.value)} inputMode="decimal" className="mt-1 block h-10 w-32 rounded-[10px] border border-ink/15 bg-white px-3 text-[14px] text-ink" />
          </label>
          <Button variant="dark" type="submit" disabled={state.loading}>Analyse</Button>
          <Button
            type="button"
            variant="light"
            onClick={() =>
              navigator.geolocation?.getCurrentPosition(
                (p) => {
                  setLat(p.coords.latitude.toFixed(3));
                  setLon(p.coords.longitude.toFixed(3));
                  run(p.coords.latitude, p.coords.longitude, "your location");
                },
                () => setState({ loading: false, error: new Error("Location permission denied") }),
              )
            }
          >
            <IconPin /> Use my location
          </Button>
        </form>
        <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Example places">
          {PRESETS.map((p) => (
            <Chip
              key={p.name}
              selected={place === p.name}
              onClick={() => {
                setLat(String(p.lat));
                setLon(String(p.lon));
                run(p.lat, p.lon, p.name);
              }}
            >
              {p.name}
            </Chip>
          ))}
        </div>
        <p className="mt-2 text-[11.5px] text-ink-faint">Your location is sent only to this app&apos;s API to pick the grid cell; it is not stored with your identity.</p>
      </GlassCard>

      <div aria-live="polite" className="mt-5">
        {state.loading ? (
          <div className="grid gap-4 md:grid-cols-2">
            <p className="col-span-full text-[13px] text-ink-soft">{state.note}</p>
            <Skeleton className="h-48" />
            <Skeleton className="h-48" />
          </div>
        ) : state.error ? (
          <SourceUnavailableNote error={state.error} />
        ) : res ? (
          <>
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <h2 className="text-[20px] font-semibold">{place}</h2>
              <Badge>{status?.extent.region_name ?? `${res.lat}, ${res.lon}`}</Badge>
              <Badge>{res.domain === "imd_grid" ? "IMD 0.25° cell · JJAS" : "MERRA-2 cell · calendar year"}</Badge>
              {status?.provisional ? <ProvisionalBadge /> : null}
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              {status ? (
                <GlassCard className="p-4">
                  <CardHeader title="This season" aside={<SourceChip claim={status} />} />
                  <div className="mt-2 text-[40px] font-semibold leading-none tracking-tight tabular">
                    {status.formatted.pct_of_normal}
                    <span className="ml-1 text-[16px] font-medium text-ink-soft">% of normal</span>
                  </div>
                  <p className="mt-2 text-[14px] leading-relaxed">{status.statement}</p>
                  <div className="mt-3"><ClaimChart claim={status} /></div>
                </GlassCard>
              ) : null}
              <div className="flex flex-col gap-4">
                {rank ? (
                  <GlassCard className="p-4">
                    <CardHeader title="Your place in the record" aside={<SourceChip claim={rank} />} />
                    <div className="mt-2 text-[28px] font-semibold tabular">
                      {rank.formatted.rank}
                      {String(rank.values.rank_suffix)} {String(rank.values.which)}
                      <span className="ml-1 text-[14px] font-medium text-ink-soft">of {rank.formatted.n_years}</span>
                    </div>
                    <div className="mt-3"><PercentileStrip c={rank} /></div>
                    <p className="mt-3 text-[13.5px] leading-relaxed text-ink-soft">{rank.statement}</p>
                  </GlassCard>
                ) : null}
                {cons ? (
                  <GlassCard className="p-4">
                    <CardHeader title="Do the datasets agree?" aside={<SourceChip claim={cons} />} />
                    <div className="mt-2">
                      <AgreementRing score={cons.agreement?.score ?? null} label={cons.agreement?.label ?? ""} sources={cons.agreement?.sources_compared} />
                    </div>
                    <p className="mt-2 text-[13.5px] leading-relaxed text-ink-soft">{cons.statement}</p>
                    <div className="mt-3"><ClaimChart claim={cons} /></div>
                  </GlassCard>
                ) : (
                  <GlassCard className="p-4 text-[13px] text-ink-soft">Agreement needs at least two datasets for this period: Source unavailable.</GlassCard>
                )}
              </div>
              {ext ? (
                <GlassCard className="p-4 md:col-span-2">
                  <CardHeader title="Rainy days vs heavy-rain days" aside={<SourceChip claim={ext} />} />
                  <p className="mt-2 text-[14px] leading-relaxed">{ext.statement}</p>
                  <div className="mt-3"><ClaimChart claim={ext} /></div>
                </GlassCard>
              ) : null}
              {rl ? (
                <GlassCard className="p-4 md:col-span-2">
                  <CardHeader title="How heavy can a day get? (return periods)" aside={<SourceChip claim={rl} />} />
                  <p className="mt-2 text-[14px] leading-relaxed">{rl.statement}</p>
                  <div className="mt-3"><ClaimChart claim={rl} /></div>
                </GlassCard>
              ) : null}
            </div>
          </>
        ) : (
          <p className="text-[13px] text-ink-faint">Choose a place to begin.</p>
        )}
      </div>
    </main>
  );
}

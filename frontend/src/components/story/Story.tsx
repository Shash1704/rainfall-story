"use client";

import clsx from "clsx";
import { motion, useReducedMotion } from "framer-motion";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { ClaimChart } from "@/components/charts/ClaimChart";
import { SourceChip } from "@/components/claims/ClaimDrawer";
import { IconNav } from "@/components/ui/IconNav";
import { Badge, GlassCard, ProvisionalBadge, Skeleton, SourceUnavailableNote } from "@/components/ui/primitives";
import { apiUrl, useApi } from "@/lib/api";
import { AGREEMENT, CATEGORY_COLOR, DEPARTURE, divergingRampFor, sequentialRamp, type Ramp } from "@/lib/colors";
import { useIdle } from "@/lib/useIdle";
import { prefetchLayer, useLayer } from "@/lib/useLayer";
import type { Region, Story as StoryT } from "@/lib/types";

const loadGlobe = () => import("@/components/globe/Globe");
const Globe = dynamic(loadGlobe, { ssr: false });

function layerFor(kind: string, claim: StoryT["claims"][string] | undefined, year: number): { name: string; params: Record<string, string | number>; ramp: (s?: { p02: number | null; p98: number | null }) => Ramp; label: string } | null {
  switch (kind) {
    case "season_status":
    case "spi":
      return { name: "season_departure", params: { source: "imd", year }, ramp: () => DEPARTURE, label: `IMD departure, JJAS ${year} (% of normal)` };
    case "trend":
    case "trend_consensus":
      return { name: "map:jjas_trend_imd_1951_2025", params: {}, ramp: (s) => divergingRampFor(Math.max(10, Math.abs(s?.p02 ?? 40), Math.abs(s?.p98 ?? 40))), label: "JJAS trend since 1951 (mm/decade, IMD)" };
    case "enso_composite":
      return { name: `map:composite_${claim?.values.phase === "La Niña" ? "lanina" : "elnino"}`, params: {}, ramp: () => divergingRampFor(30), label: `${String(claim?.values.phase ?? "ENSO")} minus neutral (percentage points)` };
    case "iod_composite":
      return { name: `map:composite_${claim?.values.phase === "Negative IOD" ? "iodneg" : "iodpos"}`, params: {}, ramp: () => divergingRampFor(30), label: `${String(claim?.values.phase ?? "IOD")} minus neutral (percentage points)` };
    case "extremes_trend":
    case "extreme_event":
      return { name: "map:rx1day_rl100", params: {}, ramp: (s) => sequentialRamp(s?.p02 ?? 50, s?.p98 ?? 400), label: "100-year wettest day (mm, GEV)" };
    case "season_consensus":
      return { name: "consensus", params: { year }, ramp: () => AGREEMENT, label: `Agreement score, JJAS ${year}` };
    default:
      return null;
  }
}

export default function Story({ initial = null }: { initial?: StoryT | null }) {
  const { region } = useParams<{ region: string }>();
  const reduce = useReducedMotion();
  const fetched = useApi<StoryT>(initial ? null : apiUrl(`/stories/${region}-monsoon`));
  const story = initial ? { data: initial, error: undefined, loading: false } : fetched;
  const regions = useApi<{ regions: Region[] }>(apiUrl("/regions"));
  const [active, setActive] = useState(0);
  const refs = useRef<(HTMLElement | null)[]>([]);
  const s = story.data;
  const ch = s?.chapters[active];
  const lead = ch ? s?.claims[ch.big_number.claim_id] : undefined;
  const year = Number(s?.claims[s.title_claim_ids[0]]?.values.season_year ?? 0);
  const spec = ch && year ? layerFor(ch.kind, lead, year) : null;
  const L = useLayer(spec?.name ?? null, spec?.params ?? {}, true);
  // Start the WebGL globe (and its large chunk) only after the story text is on screen.
  const idle = useIdle();
  const glReady = idle && !!s;
  useEffect(() => {
    void loadGlobe();
  }, []);
  // Warm every chapter's map layer once the page is idle, so scrolling never waits on the network.
  useEffect(() => {
    if (!idle || !s || !year) return;
    for (const c of s.chapters) {
      const sp = layerFor(c.kind, s.claims[c.big_number.claim_id], year);
      if (sp) prefetchLayer(sp.name, sp.params);
    }
  }, [idle, s, year]);

  useEffect(() => {
    if (!s) return;
    const io = new IntersectionObserver(
      (es) => {
        const vis = es.filter((e) => e.isIntersecting).sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
        if (vis) setActive(Number((vis.target as HTMLElement).dataset.idx));
      },
      { rootMargin: "-35% 0px -35% 0px", threshold: [0, 0.25, 0.5, 1] },
    );
    refs.current.forEach((el) => el && io.observe(el));
    return () => io.disconnect();
  }, [s]);

  const markers = useMemo(
    () =>
      (regions.data?.regions ?? [])
        .filter((r) => r.kind === "state")
        .map((r) => ({ id: r.id, name: r.name, lat: r.centroid[1], lon: r.centroid[0], color: r.season_status ? CATEGORY_COLOR[r.season_status.category.code] : CATEGORY_COLOR.ND, agreement: r.consensus?.score ?? null })),
    [regions.data],
  );
  const focus = ch ? { lat: ch.camera.lat - (region === "india" ? 3 : 0), lon: ch.camera.lon, zoom: region === "india" ? 2.9 : 2.3 } : { lat: 20, lon: 80, zoom: 3.1 };
  const ramp = spec ? spec.ramp(L.meta?.stats) : DEPARTURE;
  const router = useRouter();
  // Clicking a state's marker opens that state's story (its own page is the current one).
  const openStory = (id: string) => {
    if (id !== region) router.push(`/story/${id}`);
  };

  if (story.error) {
    return (
      <main id="main" className="mx-auto max-w-xl p-8">
        <IconNav className="mb-6" />
        <SourceUnavailableNote error={story.error} />
        <p className="mt-3 text-sm text-ink-soft">No story is available for “{region}”. <Link className="underline" href="/">Back to the dashboard</Link>.</p>
      </main>
    );
  }

  return (
    <main id="main" className="relative">
      <div className="sticky top-0 z-0 h-[52dvh] w-full lg:fixed lg:h-dvh lg:inset-y-0 lg:left-0 lg:w-[58%]">
        {glReady ? <Globe markers={markers} selected={region} onSelect={openStory} actionHint="click to open its story" focus={focus} overlay={L.grid ? { grid: L.grid, ramp, opacity: 0.9 } : null} interactive={false} /> : null}
        {spec ? (
          <div className="glass absolute bottom-6 left-6 px-3 py-2 text-[12px] text-ink-soft max-lg:bottom-3 max-lg:left-3">
            {spec.label}
            {L.meta?.provisional ? <ProvisionalBadge className="ml-2" /> : null}
          </div>
        ) : null}
      </div>
      <div className="absolute left-5 top-5 z-20 w-[340px] max-sm:w-[calc(100%-2.5rem)]">
        <IconNav />
      </div>
      <div className="relative z-10 ml-auto w-full px-5 pb-[40vh] lg:w-[42%] lg:pr-8">
        <header className="flex flex-col justify-end pb-12 pt-6 lg:min-h-[80vh] lg:pt-28">
          {s ? (
            <>
              <Badge tone="dark" className="self-start">Data story</Badge>
              <h1 className="mt-3 text-[32px] font-semibold lg:text-[40px] leading-[1.05] tracking-tight text-ink">{s.title}</h1>
              <p className="mt-3 text-[15px] text-ink-soft">{s.subtitle}</p>
              <p className="mt-4 text-[12.5px] text-ink-faint">
                {s.chapters.length} chapters · {Object.keys(s.claims).length} claims · every number checked by the story validator · scroll ↓
              </p>
            </>
          ) : (
            <Skeleton className="h-40" />
          )}
        </header>
        {s?.chapters.map((c, i) => (
          <motion.section
            key={c.id}
            ref={(el) => {
              refs.current[i] = el;
            }}
            data-idx={i}
            aria-labelledby={`h-${c.id}`}
            className="mb-[28vh]"
            initial={reduce ? false : { opacity: 0, y: 24 }}
            whileInView={reduce ? undefined : { opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.2 }}
            transition={{ duration: 0.5 }}
          >
            <GlassCard as="article" className={clsx("p-5 transition-shadow", i === active && "ring-1 ring-ink/10")}>
              <div className="flex items-center justify-between gap-2">
                <h2 id={`h-${c.id}`} className="text-[13px] font-semibold uppercase tracking-wide text-ink-faint">{c.heading}</h2>
                {c.provisional ? <ProvisionalBadge /> : null}
              </div>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="text-[44px] font-semibold leading-none tracking-tight text-ink tabular">{c.big_number.text}</span>
                <span className="text-[14px] text-ink-soft">{c.big_number.unit}</span>
              </div>
              <div className="mt-4 space-y-3">
                {c.claim_ids.map((id, j) => {
                  const cl = s.claims[id];
                  return (
                    <p key={id} className="text-[15px] leading-relaxed text-ink">
                      {c.text[j]} {cl ? <SourceChip claim={cl} className="ml-1 align-middle" /> : null}
                    </p>
                  );
                })}
              </div>
              {s.claims[c.chart.claim_id] ? (
                <div className="mt-5 rounded-[14px] bg-white/60 p-3">
                  <ClaimChart claim={s.claims[c.chart.claim_id]} />
                </div>
              ) : null}
            </GlassCard>
          </motion.section>
        ))}
        {s ? (
          <footer className="glass p-5 text-[13px] text-ink-soft">
            Built from {Object.keys(s.claims).length} claims. Open any chip to see the dataset, method, parameters and a reproduce bundle.{" "}
            <Link href="/methods" className="underline">Methods</Link> · <Link href="/sources" className="underline">Sources</Link> ·{" "}
            <Link href="/" className="underline">Dashboard</Link>
          </footer>
        ) : null}
      </div>
    </main>
  );
}

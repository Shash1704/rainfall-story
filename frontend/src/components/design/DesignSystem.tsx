"use client";

import { useState, type ReactNode } from "react";
import { AgreementRing } from "@/components/charts/AgreementRing";
import { SOURCE_COLOR } from "@/components/charts/ClaimChart";
import { RampLegend } from "@/components/charts/RampLegend";
import { CategoryCard, MetricCard, TrendCard } from "@/components/dashboard/LeftCards";
import { PageShell } from "@/components/pages/PageShell";
import { IconExport, IconPlus } from "@/components/ui/icons";
import { Badge, Button, CardHeader, Chip, GlassCard, PillTabs, ProvisionalBadge, Skeleton, SourceUnavailableNote, StatusDot } from "@/components/ui/primitives";
import { apiUrl, useApi } from "@/lib/api";
import { AGREEMENT, CATEGORY_COLOR, DEPARTURE } from "@/lib/colors";
import type { Dashboard } from "@/lib/types";

const BRAND = [
  { name: "Ink", hex: "#424242", use: "Text, active tabs, primary buttons" },
  { name: "Surface", hex: "#D5DEE3", use: "Page background, glass tint" },
  { name: "Accent", hex: "#93B1C2", use: "Highlights, selection, the wet side of the departure ramp" },
  { name: "Card", hex: "#FFFFFF", use: "Cards, chips, light buttons" },
];
const SOURCE_LABEL: Record<string, string> = { imd: "IMD", chirps_v3: "CHIRPS v3", merra2: "MERRA-2", gpcp: "GPCP v2.3" };

function lum(hex: string) {
  const n = parseInt(hex.slice(1), 16);
  const ch = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
}
/** WCAG 2 contrast ratio, computed live from the hex values below. */
function contrast(a: string, b: string) {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

function Section({ id, title, note, children }: { id: string; title: string; note?: ReactNode; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="mt-10 first:mt-0">
      <h2 id={id} className="text-[20px] font-semibold tracking-tight">{title}</h2>
      {note ? <p className="mt-1 max-w-3xl text-[13px] leading-relaxed text-ink-soft">{note}</p> : null}
      <div className="mt-4">{children}</div>
    </section>
  );
}

function Swatch({ hex, name, sub }: { hex: string; name: string; sub: ReactNode }) {
  return (
    <div className="overflow-hidden rounded-[16px] border border-ink/10 bg-white">
      <div className="h-20" style={{ background: hex }} />
      <div className="p-3 text-[12px]">
        <div className="flex items-baseline justify-between">
          <span className="font-semibold text-ink">{name}</span>
          <code className="text-ink-soft">{hex.toLowerCase()}</code>
        </div>
        <div className="mt-1 text-ink-soft">{sub}</div>
      </div>
    </div>
  );
}

export function DesignSystem() {
  const d = useApi<Dashboard>(apiUrl("/dashboard/india"));
  const [tab, setTab] = useState<"a" | "b" | "c">("a");
  const [chip, setChip] = useState("India");
  return (
    <PageShell
      wide
      kicker="Design system"
      title="Rainfall Story design system"
      intro="Gantari on a cool grey-blue glass surface. Colour does one job at a time: identity (sources), polarity (departure) or magnitude (agreement). Every data palette here was run through a colour-vision check; the live charts below draw from the API, not sample data."
    >
      <Section id="ds-brand" title="Brand palette" note="Contrast ratios are computed on this page from the hex values (WCAG 2).">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {BRAND.map((b) => (
            <Swatch
              key={b.hex}
              hex={b.hex}
              name={b.name}
              sub={
                <>
                  {b.use}
                  <div className="mt-1 tabular text-ink-faint">
                    vs ink {contrast(b.hex, "#424242").toFixed(2)}:1 · vs white {contrast(b.hex, "#ffffff").toFixed(2)}:1
                  </div>
                </>
              }
            />
          ))}
        </div>
      </Section>

      <Section id="ds-type" title="Type" note="Gantari (Google Fonts), tabular numerals for every figure.">
        <GlassCard className="space-y-3 p-5">
          <div className="text-[44px] font-semibold leading-none tracking-tight tabular">Aa Gg 0123456789</div>
          <p className="text-[11px] text-ink-faint">Hero number · 44/600, tabular figures. A glyph specimen, not data: live values are in the cards below.</p>
          <div className="text-[34px] font-semibold tracking-tight">Page title · 34/600</div>
          <div className="text-[20px] font-semibold">Section · 20/600</div>
          <div className="text-[14.5px] text-ink-soft">Body · 14.5/400 — narrative sentences are built only from claims.</div>
          <div className="text-[12px] text-ink-faint">Caption · 12/400 — sources, methods, footnotes.</div>
        </GlassCard>
      </Section>

      <Section
        id="ds-data"
        title="Data colour"
        note={
          <>
            Diverging departure ramp: brown (dry) and blue (wet) poles with a neutral grey midpoint, interpolated in OKLab. Agreement is a single-hue
            sequential ramp. Rainfall categories follow IMD’s bands and reuse the departure hues so a map and its category bar read the same way.
          </>
        }
      >
        <div className="grid gap-4 lg:grid-cols-3">
          <GlassCard className="p-4">
            <CardHeader title="Departure (diverging)" />
            <RampLegend ramp={DEPARTURE} units="%" label="Departure from 1991–2020 mean" className="mt-3 w-full" />
          </GlassCard>
          <GlassCard className="p-4">
            <CardHeader title="Agreement (sequential)" />
            <RampLegend ramp={AGREEMENT} units="score" label="Agreement score" className="mt-3 w-full" />
          </GlassCard>
          <GlassCard className="p-4">
            <CardHeader title="IMD categories" />
            <ul className="mt-3 grid grid-cols-2 gap-1.5 text-[12px]">
              {(["LE", "E", "N", "D", "LD", "NR", "ND"] as const).map((k) => (
                <li key={k} className="flex items-center gap-2">
                  <span className="h-3 w-5 rounded-[4px] border border-ink/10" style={{ background: CATEGORY_COLOR[k] }} aria-hidden />
                  <span className="font-medium">{k}</span>
                  <code className="text-ink-faint">{CATEGORY_COLOR[k]}</code>
                </li>
              ))}
            </ul>
          </GlassCard>
        </div>
        <GlassCard className="mt-4 p-4">
          <CardHeader title="Source identity (categorical, fixed order)" />
          <div className="mt-3 flex flex-wrap gap-4">
            {Object.entries(SOURCE_COLOR).map(([k, c]) => (
              <StatusDot key={k} color={c} label={`${SOURCE_LABEL[k] ?? k} · ${c}`} />
            ))}
          </div>
          <p className="mt-3 text-[12px] leading-relaxed text-ink-soft">
            Checked 2026-12-03 with the dataviz palette validator, all pairs, light surface: lightness band, chroma floor, colour-vision separation
            (worst pair ΔE 9.0 tritan / 9.2 deutan), normal-vision floor (worst ΔE 16.0) and 3:1 contrast all pass. Series are always direct-labelled or
            in a legend as well, so identity never rests on colour alone.
          </p>
        </GlassCard>
      </Section>

      <Section id="ds-comp" title="Components">
        <div className="grid gap-4 lg:grid-cols-2">
          <GlassCard className="space-y-4 p-5">
            <div className="flex flex-wrap gap-2">
              <Button><IconExport /> Export</Button>
              <Button variant="dark"><IconPlus /> New story</Button>
              <Button variant="ghost">Ghost</Button>
            </div>
            <PillTabs<"a" | "b" | "c">
              label="Example tabs"
              value={tab}
              onChange={setTab}
              options={[
                { value: "a", label: "Overview" },
                { value: "b", label: "Trends" },
                { value: "c", label: "Extremes" },
              ]}
            />
            <div className="flex flex-wrap gap-2">
              {["India", "Kerala", "Rajasthan"].map((c) => (
                <Chip key={c} selected={chip === c} onClick={() => setChip(c)}>{c}</Chip>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge>plain</Badge>
              <Badge tone="dark">dark</Badge>
              <ProvisionalBadge />
            </div>
          </GlassCard>
          <GlassCard className="space-y-4 p-5">
            <SourceUnavailableNote error={new Error("Source unavailable")} />
            <Skeleton className="h-10 w-full" />
            <p className="text-[12px] text-ink-soft">
              Loading skeletons and the “Source unavailable” note are the only placeholders the app ever shows. A failed source is never replaced with
              another source or with sample numbers.
            </p>
          </GlassCard>
        </div>
      </Section>

      <Section id="ds-live" title="Live charts" note="Rendered from /api/dashboard/india. Every value opens its claim in the ledger drawer.">
        {d.error ? <SourceUnavailableNote error={d.error} /> : null}
        <div className="grid gap-4 lg:grid-cols-3">
          <MetricCard d={d.data} />
          <TrendCard d={d.data} />
          <CategoryCard d={d.data} />
        </div>
        {d.data?.consensus?.agreement ? (
          <GlassCard className="mt-4 flex items-center gap-4 p-4">
            <AgreementRing score={d.data.consensus.agreement.score ?? null} label={d.data.consensus.agreement.label} sources={d.data.consensus.agreement.sources_compared} />
            <p className="text-[12.5px] text-ink-soft">Agreement ring: the arc length is the agreement score; the centre label names the band.</p>
          </GlassCard>
        ) : null}
      </Section>
    </PageShell>
  );
}

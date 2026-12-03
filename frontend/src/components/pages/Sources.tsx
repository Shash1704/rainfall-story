"use client";

import { GlassCard, Badge, Skeleton, SourceUnavailableNote } from "@/components/ui/primitives";
import { IconExternal } from "@/components/ui/icons";
import { apiUrl, useApi } from "@/lib/api";

type Src = {
  id: string; name: string; role: string; version: string; doi_or_url: string; citation: string; licence: string;
  spatial_resolution: string; temporal_resolution: string; coverage: string; access: string; verified_on: string;
  caveats: string[]; to_confirm: string[]; files: number; bytes: number; last_accessed: string | null; ingested: boolean;
};

export default function Sources() {
  const { data, error } = useApi<{ sources: Src[] }>(apiUrl("/sources"));
  const cats = useApi<{ source: { name: string; url: string; verified_on: string; note: string } }>(apiUrl("/categories"));
  if (error) return <SourceUnavailableNote error={error} />;
  if (!data) return <div className="grid gap-4 md:grid-cols-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-64" />)}</div>;
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {data.sources.map((s) => (
        <GlassCard key={s.id} as="article" className="p-5" aria-labelledby={`s-${s.id}`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id={`s-${s.id}`} className="text-[17px] font-semibold">{s.name}</h2>
            {s.ingested ? <Badge tone="dark">ingested</Badge> : <Badge>not ingested</Badge>}
          </div>
          <div className="mt-0.5 text-[12.5px] text-ink-faint">{s.role}</div>
          <dl className="mt-3 grid grid-cols-[110px_1fr] gap-x-3 gap-y-1.5 text-[12.5px]">
            <dt className="text-ink-faint">Version</dt><dd>{s.version}</dd>
            <dt className="text-ink-faint">Resolution</dt><dd>{s.spatial_resolution} · {s.temporal_resolution}</dd>
            <dt className="text-ink-faint">Coverage</dt><dd>{s.coverage}</dd>
            <dt className="text-ink-faint">Access</dt><dd className="break-words">{s.access}</dd>
            <dt className="text-ink-faint">Licence</dt><dd>{s.licence}</dd>
            <dt className="text-ink-faint">Link</dt>
            <dd><a className="inline-flex items-center gap-1 break-all text-accent-deep hover:underline" href={s.doi_or_url} target="_blank" rel="noreferrer">{s.doi_or_url} <IconExternal width={12} height={12} /></a></dd>
            <dt className="text-ink-faint">Verified</dt><dd>{s.verified_on}</dd>
            <dt className="text-ink-faint">Local files</dt>
            <dd className="tabular">{s.files ? `${s.files.toLocaleString("en-IN")} files · ${(s.bytes / 1e6).toLocaleString("en-IN", { maximumFractionDigits: 1 })} MB · last fetched ${s.last_accessed?.slice(0, 10)}` : "none"}</dd>
          </dl>
          <p className="mt-3 text-[12px] leading-snug text-ink-soft"><span className="font-semibold text-ink">Cite: </span>{s.citation}</p>
          {s.caveats.length ? (
            <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[12px] text-ink-soft">{s.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
          ) : null}
          {s.to_confirm.length ? (
            <div className="mt-2 rounded-[10px] border border-dashed border-[#b5763c]/50 bg-[#fbf3ea] p-2 text-[12px] text-[#7a4a1f]">
              <strong>To confirm:</strong> {s.to_confirm.join("; ")}
            </div>
          ) : null}
        </GlassCard>
      ))}
      {cats.data ? (
        <GlassCard as="article" className="p-5">
          <h2 className="text-[17px] font-semibold">IMD rainfall categories</h2>
          <p className="mt-2 text-[12.5px] text-ink-soft">{cats.data.source.note}</p>
          <a className="mt-2 inline-flex items-center gap-1 break-all text-[12.5px] text-accent-deep hover:underline" href={cats.data.source.url} target="_blank" rel="noreferrer">
            {cats.data.source.name} <IconExternal width={12} height={12} />
          </a>
          <div className="mt-1 text-[12px] text-ink-faint">Verified {cats.data.source.verified_on}</div>
        </GlassCard>
      ) : null}
    </div>
  );
}

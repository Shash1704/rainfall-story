"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { GlassCard, Skeleton, SourceUnavailableNote } from "@/components/ui/primitives";
import { apiUrl, useApi } from "@/lib/api";

export default function Methods() {
  const { data, error } = useApi<{ markdown: string | null; methods: { name: string; references: string[] }[] }>(apiUrl("/methods"));
  const val = useApi<{ markdown: string | null }>(apiUrl("/validation"));
  if (error) return <SourceUnavailableNote error={error} />;
  if (!data) return <Skeleton className="h-96" />;
  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_300px]">
      <GlassCard as="article" className="prose-rs p-6">
        <ReactMarkdown remarkPlugins={[remarkGfm]}>{(data.markdown ?? "").replace(/^# .*\n/, "")}</ReactMarkdown>
        {val.data?.markdown ? (
          <>
            <hr className="my-6 border-ink/10" />
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{val.data.markdown}</ReactMarkdown>
          </>
        ) : null}
      </GlassCard>
      <aside>
        <GlassCard className="sticky top-5 p-4">
          <h2 className="text-[13px] font-semibold">Methods used by claims</h2>
          <ul className="mt-2 space-y-2 text-[12.5px]">
            {data.methods.map((m) => (
              <li key={m.name}>
                <code className="rounded bg-surface-2 px-1.5 py-0.5 text-[11.5px]">{m.name}</code>
                {m.references.length ? <div className="mt-0.5 text-[11.5px] text-ink-faint">{m.references.join("; ")}</div> : null}
              </li>
            ))}
          </ul>
        </GlassCard>
      </aside>
    </div>
  );
}

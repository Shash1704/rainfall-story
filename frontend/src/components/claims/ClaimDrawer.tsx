"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { apiUrl, useApi } from "@/lib/api";
import type { Claim } from "@/lib/types";
import { Badge, ProvisionalBadge, SourceUnavailableNote } from "@/components/ui/primitives";
import { IconClose, IconDownload, IconExternal, IconInfo, IconTable } from "@/components/ui/icons";

const SHORT: Record<string, string> = {
  imd: "IMD",
  chirps_v3: "CHIRPS v3",
  merra2: "MERRA-2",
  gpcp: "GPCP",
  oni: "ONI",
  dmi: "DMI",
  ghcn: "GHCN",
  era5: "ERA5",
};
export const shortSource = (id: string) => SHORT[id] ?? id;

type Ctx = { open: (id: string) => void };
const ClaimCtx = createContext<Ctx>({ open: () => {} });
export const useClaimDrawer = () => useContext(ClaimCtx);

export function ClaimDrawerProvider({ children }: { children: ReactNode }) {
  const [id, setId] = useState<string | null>(null);
  const opener = useRef<HTMLElement | null>(null);
  const open = useCallback((cid: string) => {
    opener.current = document.activeElement as HTMLElement | null;
    setId(cid);
  }, []);
  const close = useCallback(() => {
    setId(null);
    opener.current?.focus();
  }, []);
  return (
    <ClaimCtx.Provider value={{ open }}>
      {children}
      <ClaimDrawer id={id} onClose={close} />
    </ClaimCtx.Provider>
  );
}

/** Small chip naming the datasets behind a claim; opens the Claim Ledger drawer. */
export function SourceChip({ claim, className }: { claim: Pick<Claim, "id" | "sources" | "provisional">; className?: string }) {
  const { open } = useClaimDrawer();
  const names = [...new Set(claim.sources.map((s) => shortSource(s.source_id)))].join(" · ");
  return (
    <button
      onClick={() => open(claim.id)}
      className={
        "inline-flex items-center gap-1 rounded-[7px] border border-ink/10 bg-white/70 px-1.5 py-0.5 text-[11px] font-medium text-ink-soft hover:border-ink/30 hover:text-ink " +
        (className ?? "")
      }
      aria-label={`Sources and method: ${names}. Open claim details`}
    >
      <IconInfo width={12} height={12} />
      {names}
    </button>
  );
}

function Row({ k, children }: { k: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[110px_1fr] gap-3 border-t border-ink/5 py-2 text-[12.5px]">
      <dt className="text-ink-faint">{k}</dt>
      <dd className="min-w-0 break-words text-ink">{children}</dd>
    </div>
  );
}

function DataTable({ id }: { id: string }) {
  const { data, error, loading } = useApi<{ rows: Record<string, unknown>[] }>(apiUrl(`/claims/${id}/data`));
  if (loading) return <p className="text-[12px] text-ink-faint">Loading data…</p>;
  if (error || !data) return <SourceUnavailableNote error={error} />;
  const cols = Object.keys(data.rows[0] ?? {});
  return (
    <div className="max-h-72 overflow-auto rounded-[10px] border border-ink/10">
      <table className="w-full text-left text-[11.5px] tabular">
        <caption className="sr-only">Input data slice for this claim</caption>
        <thead className="sticky top-0 bg-surface-2">
          <tr>{cols.map((c) => <th key={c} scope="col" className="px-2 py-1 font-semibold">{c}</th>)}</tr>
        </thead>
        <tbody>
          {data.rows.map((r, i) => (
            <tr key={i} className="odd:bg-white even:bg-surface-2/40">
              {cols.map((c) => (
                <td key={c} className="px-2 py-0.5">
                  {typeof r[c] === "number" ? Number(r[c]).toLocaleString("en-IN", { maximumFractionDigits: 3 }) : String(r[c] ?? "")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ClaimBody({ id }: { id: string }) {
  const { data: c, error, loading } = useApi<Claim>(apiUrl(`/claims/${id}`));
  const [showData, setShowData] = useState(false);
  if (loading) return <p className="text-sm text-ink-faint">Loading claim…</p>;
  if (error || !c) return <SourceUnavailableNote error={error} />;
  const m = c.method;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="dark">{c.kind.replaceAll("_", " ")}</Badge>
        {c.provisional ? <ProvisionalBadge /> : null}
        {c.agreement ? <Badge>agreement {c.agreement.score ?? "—"} · {c.agreement.label}</Badge> : null}
      </div>
      <p className="text-[15px] leading-relaxed text-ink">{c.statement}</p>
      <dl>
        <Row k="Method">
          <span className="font-medium">{m.name}</span>
          {m.p_value !== null ? <> · p = {m.p_value < 0.001 ? "< 0.001" : m.p_value.toFixed(3)}</> : null}
          {m.ci ? <> · CI [{m.ci.map((x) => x.toLocaleString("en-IN", { maximumFractionDigits: 2 })).join(", ")}]</> : null}
          <pre className="mt-1 whitespace-pre-wrap rounded-[8px] bg-surface-2/70 p-2 text-[11px] text-ink-soft">{JSON.stringify(m.params, null, 1)}</pre>
          {m.references.length ? <div className="mt-1 text-[11.5px] text-ink-soft">{m.references.join("; ")}</div> : null}
        </Row>
        <Row k="Sources">
          <ul className="space-y-1">
            {c.sources.map((s) => (
              <li key={s.source_id}>
                <span className="font-medium">{s.dataset}</span> <span className="text-ink-soft">({s.version})</span>
                {s.provisional ? <> <ProvisionalBadge /></> : null}
                <br />
                <a className="inline-flex items-center gap-1 text-accent-deep underline-offset-2 hover:underline" href={s.doi_or_url} target="_blank" rel="noreferrer">
                  {s.doi_or_url.replace(/^https?:\/\//, "").slice(0, 60)} <IconExternal width={12} height={12} />
                </a>{" "}
                <span className="text-ink-faint">· accessed {s.accessed}</span>
              </li>
            ))}
          </ul>
        </Row>
        <Row k="Extent">
          {c.extent.region_name} · {c.extent.time[0]} → {c.extent.time[1]}
          {c.extent.season ? ` · ${c.extent.season}` : ""}
          <div className="text-[11.5px] text-ink-faint">bbox {c.extent.bbox.map((x) => x.toFixed(2)).join(", ")}</div>
        </Row>
        {c.agreement ? (
          <Row k="Agreement">
            {c.agreement.sign_agreement} sources in the same category ({c.agreement.sources_compared.join(", ")}) · {c.agreement.version}
          </Row>
        ) : null}
        {c.caveats.length ? (
          <Row k="Caveats">
            <ul className="list-disc space-y-0.5 pl-4">{c.caveats.map((x) => <li key={x}>{x}</li>)}</ul>
          </Row>
        ) : null}
        <Row k="Computed">
          {c.computed_at.slice(0, 19).replace("T", " ")} UTC · code {c.code_version}
          <div className="text-[11px] text-ink-faint">claim {c.id}</div>
        </Row>
      </dl>
      <div className="flex flex-wrap gap-2">
        <a
          href={apiUrl(`/claims/${c.id}/reproduce`)}
          className="inline-flex h-9 items-center gap-2 rounded-[10px] bg-ink px-3 text-[12.5px] font-medium text-white hover:bg-[#2f2f2f]"
        >
          <IconDownload width={15} height={15} /> Reproduce (.zip)
        </a>
        <button
          onClick={() => setShowData((v) => !v)}
          aria-expanded={showData}
          className="inline-flex h-9 items-center gap-2 rounded-[10px] border border-ink/15 bg-white px-3 text-[12.5px] font-medium text-ink hover:border-ink/30"
        >
          <IconTable width={15} height={15} /> {showData ? "Hide" : "Show"} data slice
        </button>
      </div>
      {showData ? <DataTable id={c.id} /> : null}
      <p className="text-[11.5px] leading-snug text-ink-faint">
        The zip holds claim.json, the exact input slice, the region mask, raw-file pointers with SHA-256 and a standalone
        <code> reproduce.py</code> that recomputes every value above.
      </p>
    </div>
  );
}

function ClaimDrawer({ id, onClose }: { id: string | null; onClose: () => void }) {
  const reduce = useReducedMotion();
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!id) return;
    panel.current?.focus();
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [id, onClose]);
  return (
    <AnimatePresence>
      {id ? (
        <div className="fixed inset-0 z-50">
          <motion.div
            className="absolute inset-0 bg-[#2a3238]/25"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
          />
          <motion.div
            ref={panel}
            tabIndex={-1}
            role="dialog"
            aria-modal="true"
            aria-label="Claim details"
            className="glass absolute bottom-0 right-0 top-0 w-full max-w-[460px] overflow-y-auto !rounded-none !rounded-l-[22px] bg-white/90 p-5 outline-none sm:bottom-3 sm:right-3 sm:top-3 sm:!rounded-[22px]"
            initial={reduce ? { opacity: 0 } : { x: 480 }}
            animate={reduce ? { opacity: 1 } : { x: 0 }}
            exit={reduce ? { opacity: 0 } : { x: 480 }}
            transition={{ type: "spring", damping: 30, stiffness: 260 }}
          >
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-[13px] font-semibold uppercase tracking-wide text-ink-faint">Claim ledger</h2>
              <button onClick={onClose} aria-label="Close claim details" className="grid h-8 w-8 place-items-center rounded-full hover:bg-surface-2">
                <IconClose />
              </button>
            </div>
            <ClaimBody id={id} />
          </motion.div>
        </div>
      ) : null}
    </AnimatePresence>
  );
}

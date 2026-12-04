"use client";

import { useEffect, useState } from "react";

/** Error raised when the backend reports a source as unavailable (HTTP 503). */
export class SourceUnavailable extends Error {
  source: string;
  reason: string;
  constructor(source: string, reason: string) {
    super(`Source unavailable: ${source} (${reason})`);
    this.source = source;
    this.reason = reason;
  }
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, msg: string) {
    super(msg);
    this.status = status;
  }
}

const memo = new Map<string, Promise<unknown>>();

/** Static snapshot build (GitHub Pages): API responses are pre-saved files. */
export const STATIC = process.env.NEXT_PUBLIC_STATIC === "1";
export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

/** Two 32-bit FNV-1a hashes -> 16 hex chars. Mirrored in backend/bin/snapshot.py. */
export function snapKey(url: string) {
  const h = (seed: number) => {
    let x = seed >>> 0;
    for (let i = 0; i < url.length; i++) x = Math.imul(x ^ url.charCodeAt(i), 16777619) >>> 0;
    return x.toString(16).padStart(8, "0");
  };
  return h(2166136261) + h(3735928559);
}

export function apiUrl(path: string, params?: Record<string, string | number | undefined | null>) {
  const q = new URLSearchParams();
  for (const k of Object.keys(params ?? {}).sort()) {
    const v = params![k];
    if (v !== undefined && v !== null) q.set(k, String(v));
  }
  const s = q.toString();
  const u = `/api${path}${s ? `?${s}` : ""}`;
  if (!STATIC) return u;
  return `${BASE_PATH}/snap/${snapKey(u)}${path.endsWith("/reproduce") ? ".zip" : ""}`;
}

/** In a snapshot, a non-200 API answer is saved as {"__status": code, ...body}. */
export function snapError(j: unknown): Error | null {
  const o = j as { __status?: number; source?: string; reason?: string; error?: string } | null;
  if (!o || typeof o !== "object" || !o.__status) return null;
  if (o.__status === 503) return new SourceUnavailable(o.source ?? "unknown", o.reason ?? o.error ?? "unavailable");
  return new ApiError(o.__status, `${o.__status}`);
}

async function check(r: Response) {
  if (r.status === 503) {
    const j = await r.json().catch(() => ({}));
    throw new SourceUnavailable(j.source ?? "unknown", j.reason ?? "unavailable");
  }
  if (!r.ok) throw new ApiError(r.status, `${r.status} ${r.statusText}`);
  return r;
}

export function getJSON<T>(url: string): Promise<T> {
  if (!memo.has(url)) {
    const p = fetch(url)
      .then(check)
      .then((r) => r.json())
      .then((j) => {
        const e = STATIC ? snapError(j) : null;
        if (e) throw e;
        return j;
      });
    p.catch(() => memo.delete(url));
    memo.set(url, p);
  }
  return memo.get(url) as Promise<T>;
}

export function getBinary(url: string): Promise<ArrayBuffer> {
  const k = `bin:${url}`;
  if (!memo.has(k)) {
    const p = fetch(url)
      .then(check)
      .then((r) => r.arrayBuffer())
      .then((b) => {
        if (STATIC && new Uint8Array(b)[0] === 0x7b) {
          const e = snapError(JSON.parse(new TextDecoder().decode(b)));
          if (e) throw e;
        }
        return b;
      });
    p.catch(() => memo.delete(k));
    memo.set(k, p);
  }
  return memo.get(k) as Promise<ArrayBuffer>;
}

export type Loadable<T> = { data: T | undefined; error: Error | undefined; loading: boolean };

/** Fetch JSON when `url` changes. `null` url = don't fetch. */
export function useApi<T>(url: string | null): Loadable<T> {
  const [res, setRes] = useState<{ url: string; data?: T; error?: Error } | null>(null);
  useEffect(() => {
    if (!url) return;
    let live = true;
    getJSON<T>(url).then(
      (data) => live && setRes({ url, data }),
      (error: Error) => live && setRes({ url, error }),
    );
    return () => {
      live = false;
    };
  }, [url]);
  const cur = res && res.url === url ? res : null;
  return { data: cur?.data, error: cur?.error, loading: !!url && !cur };
}

/** Poll a job endpoint until complete/failed. */
export async function pollJob<T>(jobId: string, onTick?: () => void, maxSeconds = 180): Promise<T> {
  const t0 = Date.now();
  for (;;) {
    if (STATIC) throw new ApiError(404, "job polling needs the live server");
    const r = await fetch(apiUrl(`/jobs/${encodeURIComponent(jobId)}`));
    if (r.status === 503) {
      const j = await r.json().catch(() => ({}));
      throw new SourceUnavailable("location", j.error ?? "job failed");
    }
    const j = await r.json();
    if (j.status === "complete") return j.result as T;
    if ((Date.now() - t0) / 1000 > maxSeconds) throw new ApiError(504, "job timed out");
    onTick?.();
    await new Promise((res) => setTimeout(res, 1200));
  }
}

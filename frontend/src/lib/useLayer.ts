"use client";

import { useEffect, useState } from "react";
import { apiUrl, getBinary, getJSON } from "./api";
import { decodeGrid, type Grid } from "./grid";
import type { LayerMeta } from "./types";

export type LayerState = { grid: Grid | null; meta: LayerMeta | null; error: Error | null; loading: boolean };

type Loaded = { grid: Grid; meta: LayerMeta };
const ready = new Map<string, Loaded>(); // key -> decoded layer (synchronous cache hits)
const pending = new Map<string, Promise<Loaded>>();

function load(name: string, params: Record<string, string | number>): Promise<Loaded> {
  const key = apiUrl(`/grid/${name}`, params);
  const hit = ready.get(key);
  if (hit) return Promise.resolve(hit);
  let p = pending.get(key);
  if (!p) {
    p = Promise.all([getBinary(apiUrl(`/grid/${name}.bin`, params)), getJSON<LayerMeta>(apiUrl(`/grid/${name}/meta`, params))]).then(
      ([buf, meta]) => {
        const l = { grid: decodeGrid(buf), meta };
        ready.set(key, l);
        pending.delete(key);
        return l;
      },
      (e) => {
        pending.delete(key);
        throw e;
      },
    );
    pending.set(key, p);
  }
  return p;
}

/** Warm the cache for a layer the user is likely to open next (errors are ignored here and
 *  reported by useLayer when the layer is actually shown). */
export function prefetchLayer(name: string, params: Record<string, string | number> = {}): void {
  load(name, params).catch(() => {});
}

/** Load a grid layer. A cached layer is returned in the same render (no blank frame).
 *  With `keepPrevious`, the last layer stays on screen while the next one loads; an error
 *  still clears it, so a missing source is never shown as another layer's data. */
export function useLayer(name: string | null, params: Record<string, string | number> = {}, keepPrevious = false): LayerState {
  const key = name ? apiUrl(`/grid/${name}`, params) : null;
  // `res` is the last settled layer (any key); it doubles as "previous" for keepPrevious.
  const [res, setRes] = useState<{ key: string; grid: Grid | null; meta: LayerMeta | null; error: Error | null } | null>(null);
  const sync = key ? ready.get(key) : undefined;
  if (sync && res?.key !== key) setRes({ key: key!, grid: sync.grid, meta: sync.meta, error: null });
  useEffect(() => {
    if (!name || !key || ready.has(key)) return;
    let live = true;
    load(name, params).then(
      (l) => live && setRes({ key, grid: l.grid, meta: l.meta, error: null }),
      (e: Error) => live && setRes({ key, grid: null, meta: null, error: e }),
    );
    return () => {
      live = false;
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  if (sync) return { grid: sync.grid, meta: sync.meta, error: null, loading: false };
  if (res && res.key === key) return { grid: res.grid, meta: res.meta, error: res.error, loading: false };
  if (keepPrevious && key && res?.grid) return { grid: res.grid, meta: res.meta, error: null, loading: true };
  return { grid: null, meta: null, error: null, loading: !!key };
}

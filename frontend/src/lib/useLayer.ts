"use client";

import { useEffect, useState } from "react";
import { apiUrl, getBinary, getJSON } from "./api";
import { decodeGrid, type Grid } from "./grid";
import type { LayerMeta } from "./types";

export type LayerState = { grid: Grid | null; meta: LayerMeta | null; error: Error | null; loading: boolean };

const decoded = new Map<string, Grid>();

export function useLayer(name: string | null, params: Record<string, string | number> = {}): LayerState {
  const key = name ? apiUrl(`/grid/${name}`, params) : null;
  const [res, setRes] = useState<{ key: string; grid: Grid | null; meta: LayerMeta | null; error: Error | null } | null>(null);
  useEffect(() => {
    if (!name || !key) return;
    let live = true;
    const bin = apiUrl(`/grid/${name}.bin`, params);
    const meta = apiUrl(`/grid/${name}/meta`, params);
    Promise.all([getBinary(bin), getJSON<LayerMeta>(meta)]).then(
      ([buf, m]) => {
        if (!decoded.has(bin)) decoded.set(bin, decodeGrid(buf));
        if (live) setRes({ key, grid: decoded.get(bin)!, meta: m, error: null });
      },
      (e: Error) => live && setRes({ key, grid: null, meta: null, error: e }),
    );
    return () => {
      live = false;
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const cur = res && res.key === key ? res : null;
  return { grid: cur?.grid ?? null, meta: cur?.meta ?? null, error: cur?.error ?? null, loading: !!key && !cur };
}

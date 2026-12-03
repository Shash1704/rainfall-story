"use client";

import { CATEGORY_COLOR } from "@/lib/colors";
import type { CategoryBin } from "@/lib/types";

/** Reference "status bar": one column per category, label + count above a coloured bar. */
export function CategoryBar({ bins, total, onSelect }: { bins: CategoryBin[]; total: number; onSelect?: (b: CategoryBin) => void }) {
  const shown = bins.filter((b) => b.n > 0);
  return (
    <div className="flex w-full gap-[3px]" role="list" aria-label="States and union territories by rainfall category">
      {shown.map((b) => (
        <button
          role="listitem"
          key={b.code}
          onClick={() => onSelect?.(b)}
          className="group min-w-[44px] text-left"
          style={{ flexGrow: b.n, flexBasis: 0 }}
          aria-label={`${b.name}: ${b.n} of ${total}`}
          title={b.regions.join(", ")}
        >
          <div className="truncate text-[11.5px] text-ink">{b.name}</div>
          <div className="mb-1 text-[11px] text-ink-faint tabular">{b.n}</div>
          <div
            className={`h-[5px] rounded-full transition-opacity group-hover:opacity-80 ${b.code === "ND" ? "hatch" : ""}`}
            style={{ background: b.code === "ND" ? undefined : CATEGORY_COLOR[b.code] }}
          />
        </button>
      ))}
    </div>
  );
}

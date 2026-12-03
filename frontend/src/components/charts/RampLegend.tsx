import type { ReactNode } from "react";
import type { Ramp } from "@/lib/colors";

/** Continuous colour legend for a ramp (labels in text ink, never the ramp colour). */
export function RampLegend({ ramp, units, label, note, className }: { ramp: Ramp; units: string; label: string; note?: ReactNode; className?: string }) {
  const stops = ramp.stops;
  const span = stops[stops.length - 1] - stops[0];
  const grad = ramp.colors.map((c, i) => `${c} ${((stops[i] - stops[0]) / span) * 100}%`).join(",");
  return (
    <div className={className ?? "w-[220px]"} role="img" aria-label={`Legend: ${label}, ${Math.round(stops[0])} to ${Math.round(stops[stops.length - 1])} ${units}`}>
      <div className="mb-1 flex items-baseline justify-between gap-2 text-[11px] text-ink-soft">
        <span className="min-w-0">
          {label}
          {note}
        </span>
        <span className="shrink-0 text-ink-faint">{units}</span>
      </div>
      <div className="h-2 rounded-full" style={{ background: `linear-gradient(90deg, ${grad})` }} />
      <div className="mt-0.5 flex justify-between text-[10.5px] text-ink-faint tabular">
        <span>≤{Math.round(stops[0])}</span>
        <span>{Math.round(stops[Math.floor(stops.length / 2)])}</span>
        <span>≥{Math.round(stops[stops.length - 1])}</span>
      </div>
    </div>
  );
}
